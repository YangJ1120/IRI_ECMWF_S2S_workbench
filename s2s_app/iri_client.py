"""IRI login, date discovery and original NetCDF downloading."""
from __future__ import annotations

import datetime as dt
import os
import threading
from pathlib import Path
from typing import Callable, Optional
from urllib.parse import quote

import requests

from .config import FORECAST_BASE, IRI_BASE, MODEL_X, MODEL_Y

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124 Safari/537.36"
)
MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
CHINA_LAT = (15, 55)
CHINA_LON = (70, 140)


class IRIError(RuntimeError):
    """Base class for expected, user-presentable IRI errors."""


class IRIAuthenticationError(IRIError):
    pass


class IRINetworkError(IRIError):
    pass


class IRIDownloadCancelled(IRIError):
    pass


def _stamp(date: dt.date) -> str:
    return f"0000 {date.day:02d} {MONTHS[date.month - 1]} {date.year}"


def _ylat_filters() -> str:
    yf = quote(f"({CHINA_LAT[0]:g}N)({CHINA_LAT[1]:g}N)RANGEEDGES", safe="")
    return yf


def _xlon_filter() -> str:
    return quote(f"({CHINA_LON[0]:g}E)({CHINA_LON[1]:g}E)RANGEEDGES", safe="")


def build_forecast_url(date: dt.date, kind: str, domain: str) -> str:
    """Path-only IRI URL. Identical China filters to the calibrated workflow."""
    if kind not in ("control", "perturbed"):
        raise ValueError(f"unknown kind: {kind}")
    if domain not in ("china", "world"):
        raise ValueError(f"unknown domain: {domain}")
    root = f"{FORECAST_BASE}/.{kind}/.2m_above_ground/.2t"
    sf = quote(f"({_stamp(date)})VALUES", safe="")
    if domain == "china":
        root += f"/Y/{_ylat_filters()}/S/{sf}"
        if kind == "perturbed":
            root += "/M/1/100/RANGE"
        root += f"/X/{_xlon_filter()}/data.nc"
    else:
        root += f"/S/{sf}"
        if kind == "perturbed":
            root += "/M/1/100/RANGE"
        root += "/data.nc"
    return root


def _is_login_page(response: requests.Response) -> bool:
    ctype = response.headers.get("Content-Type", "").lower()
    if "text/html" not in ctype and "text/plain" not in ctype:
        # IRI sign-in redirects are HTML; don't try to decode a binary body.
        return "/auth/login" in response.url and response.status_code == 200
    text = response.text[:5000] if response.content else ""
    return "/auth/login" in response.url or "Please sign in" in text


class IRIClient:
    """One in-memory authenticated session. Credentials/cookies are never saved."""

    def __init__(self, timeout: tuple[float, float] = (15.0, 90.0)) -> None:
        self.timeout = timeout
        self.session = requests.Session()
        self.session.headers["User-Agent"] = USER_AGENT
        self.logged_in = False

    # ------------------------------------------------------------------ auth
    def login(self, email: str, password: str) -> None:
        email = email.strip()
        if not email or not password:
            raise IRIAuthenticationError("请输入 IRI 注册邮箱和密码。")
        try:
            self.session.get(IRI_BASE + "/auth/login", timeout=self.timeout)
            response = self.session.post(
                IRI_BASE + "/auth/login/local/submit/login",
                data={"email": email, "password": password, "redirect": "/"},
                timeout=self.timeout,
                allow_redirects=True,
            )
        except requests.RequestException as exc:
            raise IRINetworkError(f"连接 IRI 失败：{exc}") from exc
        still_login = (
            response.status_code >= 400
            or "/auth/login" in response.url
            or "Please sign in" in response.text[:5000]
        )
        if still_login:
            self.logged_in = False
            raise IRIAuthenticationError("IRI 登录失败，请检查邮箱和密码后重试。")
        self.logged_in = True

    def _request(self, url_or_path: str, *, stream: bool = False, timeout=None) -> requests.Response:
        url = url_or_path if url_or_path.startswith("http") else IRI_BASE + url_or_path
        try:
            response = self.session.get(
                url, stream=stream, timeout=timeout or self.timeout,
                allow_redirects=True,
            )
        except requests.RequestException as exc:
            raise IRINetworkError(f"网络请求失败：{exc}") from exc
        if response.status_code in (401, 403) or (
            "text/html" in response.headers.get("Content-Type", "").lower()
            and "/auth/login" in response.url
        ):
            response.close()
            raise IRIAuthenticationError("IRI 登录状态无效或未登录，请到“账号”页登录 IRI。")
        return response

    # ----------------------------------------------------------- date check
    def probe_date(self, date: dt.date, kind: str = "control") -> bool:
        """True iff IRI returns a NetCDF file for this init date (tiny China probe)."""
        url = build_forecast_url(date, kind, "china")
        response = self._request(url, stream=True, timeout=(10.0, 45.0))
        try:
            if response.status_code == 404:
                return False
            if response.status_code != 200:
                if response.status_code >= 500:
                    raise IRINetworkError(f"IRI 服务暂时异常（HTTP {response.status_code}）。")
                return False
            ctype = response.headers.get("Content-Type", "").lower()
            if "text/html" in ctype:
                text = response.text[:5000] if not response.content else ""
                if "Please sign in" in text:
                    raise IRIAuthenticationError("IRI 登录状态无效或未登录，请重新登录。")
                return False
            iterator = response.iter_content(chunk_size=256)
            first = next(iterator, b"")
            return first[:3] == b"CDF"
        except requests.RequestException as exc:
            raise IRINetworkError(f"探测 IRI 日期失败：{exc}") from exc
        finally:
            response.close()

    def find_latest_available(
        self,
        max_lookback_days: int = 45,
        today: Optional[dt.date] = None,
        log_cb: Optional[Callable[[str], None]] = None,
        stop_event: Optional[threading.Event] = None,
    ) -> dt.date:
        """Probe backwards from today (UTC) — or from ``today`` — for the latest file."""
        if today is None:
            today = dt.datetime.now(dt.timezone.utc).date()
        for back in range(max_lookback_days + 1):
            if stop_event is not None and stop_event.is_set():
                raise IRIDownloadCancelled("已取消。")
            day = today - dt.timedelta(days=back)
            if log_cb:
                log_cb(f"探测 IRI 最新可用日期：{day:%Y-%m-%d} …")
            if self.probe_date(day):
                return day
        raise IRIError(f"近 {max_lookback_days} 天没有找到可用的 IRI 预报起报日期。")

    # -------------------------------------------------------------- download
    def download(
        self,
        date: dt.date,
        kind: str,
        domain: str,
        dest: Path,
        progress_cb: Optional[Callable[[int, Optional[int]], None]] = None,
        stop_event: Optional[threading.Event] = None,
        chunk_size: int = 1 << 20,
    ) -> Path:
        """Stream one original NetCDF file to dest (via .part), checking CDF magic."""
        dest = Path(dest)
        dest.parent.mkdir(parents=True, exist_ok=True)
        if dest.exists() and has_cdf_header(dest):
            if progress_cb:
                size = dest.stat().st_size
                progress_cb(size, size)
            return dest
        url = IRI_BASE + build_forecast_url(date, kind, domain)
        response = self._request(url, stream=True, timeout=(15.0, 240.0))
        part = dest.with_suffix(dest.suffix + ".part")
        try:
            if response.status_code != 200:
                if response.status_code == 404:
                    raise IRIError(f"IRI 没有 {date:%Y-%m-%d} 的 {kind} 文件（HTTP 404）。")
                raise IRIError(f"下载失败：HTTP {response.status_code}。")
            ctype = response.headers.get("Content-Type", "").lower()
            if "text/html" in ctype:
                response.encoding = "utf-8"
                if "Please sign in" in response.text[:5000]:
                    raise IRIAuthenticationError("IRI 登录已失效，请重新登录。")
                raise IRIError("IRI 返回了网页而不是 NetCDF 文件。")
            total_raw = response.headers.get("Content-Length")
            total: Optional[int] = int(total_raw) if total_raw and total_raw.isdigit() else None
            got = 0
            first = True
            with open(part, "wb") as handle:
                for chunk in response.iter_content(chunk_size=chunk_size):
                    if stop_event is not None and stop_event.is_set():
                        raise IRIDownloadCancelled("已取消。")
                    if not chunk:
                        continue
                    if first:
                        first = False
                        if chunk[:3] != b"CDF":
                            raise IRIError(
                                "IRI 返回的内容不是 NetCDF（该日期可能未开放或服务报错）。"
                            )
                    handle.write(chunk)
                    got += len(chunk)
                    if progress_cb:
                        progress_cb(got, total)
            if got < 3 or not has_cdf_header(part):
                raise IRIError("下载内容为空或不是 NetCDF，已丢弃。")
            if total is not None and got != total:
                raise IRIError(f"下载不完整：收到 {got} / {total} 字节，请重试。")
            os.replace(part, dest)
            return dest
        except requests.RequestException as exc:
            raise IRINetworkError(f"下载中断：{exc}") from exc
        finally:
            response.close()
            try:
                if part.exists():
                    part.unlink()
            except OSError:
                pass


def has_cdf_header(path: Path) -> bool:
    try:
        with open(path, "rb") as handle:
            return handle.read(3) == b"CDF"
    except OSError:
        return False
