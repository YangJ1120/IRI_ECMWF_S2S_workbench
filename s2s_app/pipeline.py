"""Orchestration: available-date lookup -> raw download -> calibration -> figures."""
from __future__ import annotations

import datetime as dt
import json
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Optional

from .config import RUN_MODE_SUFFIX
from .iri_client import IRIClient, IRIError, has_cdf_header
from .preprocessing import run_preprocess


def utc_today() -> dt.date:
    return dt.datetime.now(dt.timezone.utc).date()


def resolve_search_start(auto_date: bool, selected_date: Optional[dt.date]) -> dt.date:
    """Auto = UTC today; manual = chosen day, capped at today (no future forecasts)."""
    today = utc_today()
    if auto_date or selected_date is None:
        return today
    return min(selected_date, today)


def resolve_init_date(
    client: IRIClient,
    auto_date: bool,
    selected_date: Optional[dt.date],
    log_cb: Optional[Callable[[str], None]] = None,
    stop_event: Optional[threading.Event] = None,
) -> dt.date:
    """Return the nearest actual IRI init date on or before the requested starting day."""
    start = resolve_search_start(auto_date, selected_date)
    if log_cb:
        if auto_date or selected_date is None:
            log_cb("未指定日期：从今天（UTC）向前探测 IRI 最新可用起报日 …")
        else:
            log_cb(f"按所选日期向前查找 IRI 最近可用起报日（不晚于 {start:%Y-%m-%d}）…")
    return client.find_latest_available(
        max_lookback_days=45, today=start, log_cb=log_cb, stop_event=stop_event
    )


@dataclass
class RunPaths:
    output_root: Path
    init_date: dt.date
    domain: str
    member_mode: str

    @property
    def run_dir(self) -> Path:
        return self.output_root / f"{self.init_date:%Y%m%d}_{RUN_MODE_SUFFIX[self.member_mode]}"

    @property
    def raw_dir(self) -> Path:
        return self.run_dir / "raw"

    @property
    def preprocess_dir(self) -> Path:
        return self.run_dir / "preprocess"

    @property
    def figures_dir(self) -> Path:
        return self.run_dir / "figures"

    def raw_path(self, kind: str, domain: Optional[str] = None) -> Path:
        dom = domain or self.domain
        return self.raw_dir / f"ecmwf_s2s_cy49_2t_{dom}_{kind}_{self.init_date:%Y%m%d}.nc"

    @property
    def npz_path(self) -> Path:
        return self.preprocess_dir / ("calibrated_101_members.npz" if self.member_mode == "all" else "calibrated_control_member.npz")


def _write_run_manifest(paths: RunPaths, extra: dict) -> Path:
    paths.run_dir.mkdir(parents=True, exist_ok=True)
    manifest_path = paths.run_dir / "run_manifest.json"
    payload = {
        "updated_local": dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "init_date": paths.init_date.isoformat(),
        "domain": paths.domain,
        "member_mode": paths.member_mode,
        "run_dir": str(paths.run_dir),
        "raw_control": str(paths.raw_path("control")),
        "raw_perturbed": str(paths.raw_path("perturbed")) if paths.member_mode == "all" else None,
        "preprocess_npz": str(paths.npz_path),
        "preprocess_summary": str(paths.preprocess_dir / "preprocess_summary.json"),
        "plot_manifest": str(paths.figures_dir / "plot_manifest.json"),
    }
    payload.update(extra)
    manifest_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return manifest_path


def download_stage(
    client: IRIClient,
    output_root: Path,
    domain: str,
    member_mode: str,
    auto_date: bool,
    selected_date: Optional[dt.date],
    log_cb: Optional[Callable[[str], None]] = None,
    progress_cb: Optional[Callable[[str, int, Optional[int]], None]] = None,
    stop_event: Optional[threading.Event] = None,
) -> dict:
    """Resolve the init date, download raw control (and perturbed) NetCDF files."""
    def log(msg: str) -> None:
        if log_cb:
            log_cb(msg)

    init_date = resolve_init_date(client, auto_date, selected_date, log_cb, stop_event)
    if selected_date is not None and not auto_date and init_date != selected_date:
        log(f"所选日期 {selected_date:%Y-%m-%d} 不可用或尚未发布，已匹配到最近可用日 {init_date:%Y-%m-%d}。")
    paths = RunPaths(Path(output_root), init_date, domain, member_mode)
    paths.raw_dir.mkdir(parents=True, exist_ok=True)
    all_mode = member_mode == "all"
    kinds = ["control", "perturbed"] if all_mode else ["control"]
    out: dict = {"paths": paths, "init_date": init_date, "files": {}}
    for kind in kinds:
        dest = paths.raw_path(kind)
        if dest.exists() and has_cdf_header(dest):
            log(f"[{kind}] 已存在有效的原始文件，直接复用：{dest.name}（{dest.stat().st_size / 1e6:.1f} MB）")
            out["files"][kind] = str(dest)
            if progress_cb:
                progress_cb(kind, dest.stat().st_size, dest.stat().st_size)
            continue
        log(f"[{kind}] 下载 {init_date:%Y-%m-%d}（{domain}）…")
        client.download(
            init_date, kind, domain, dest,
            progress_cb=(lambda got, total, k=kind: progress_cb(k, got, total)) if progress_cb else None,
            stop_event=stop_event,
        )
        log(f"[{kind}] 下载完成：{dest.name}（{dest.stat().st_size / 1e6:.1f} MB）")
        out["files"][kind] = str(dest)
    out["manifest"] = _write_run_manifest(paths, {"downloaded": out["files"], "stage": "download"})
    return out


def _locate_raw(paths: RunPaths, kind: str) -> Path:
    preferred = paths.raw_path(kind)
    if preferred.exists():
        return preferred
    other_domain = "world" if paths.domain == "china" else "china"
    alternate = paths.raw_path(kind, other_domain)
    if alternate.exists():
        return alternate
    raise FileNotFoundError(f"找不到 {kind} 原始文件：{preferred.name}。请先运行下载步骤。")


def preprocess_stage(
    output_root: Path,
    init_date: dt.date,
    domain: str,
    member_mode: str,
    log_cb: Optional[Callable[[str], None]] = None,
) -> dict:
    """Calibrate existing raw files for a run directory. No network needed."""
    paths = RunPaths(Path(output_root), init_date, domain, member_mode)
    control_path = _locate_raw(paths, "control")
    perturbed_path = _locate_raw(paths, "perturbed") if member_mode == "all" else None
    result = run_preprocess(control_path, perturbed_path, paths.preprocess_dir, member_mode, log_cb)
    result["paths"] = paths
    _write_run_manifest(paths, {"stage": "preprocess", "npz": str(result["npz_path"]), "xlsx": str(result["xlsx_path"])})
    return result


def plot_stage(
    output_root: Path,
    init_date: dt.date,
    member_mode: str,
    lead_start: int,
    lead_end: int,
    domain: str = "china",
    log_cb: Optional[Callable[[str], None]] = None,
) -> dict:
    """Create the two figures from an already calibrated NPZ."""
    from .plotting import plot_figures

    paths = RunPaths(Path(output_root), init_date, domain, member_mode)
    if not paths.npz_path.exists():
        raise FileNotFoundError("尚未找到该起报日的订正结果（NPZ）。请先运行预处理。")
    manifest = plot_figures(paths.npz_path, paths.figures_dir, lead_start, lead_end, log_cb=log_cb)
    manifest["paths"] = paths
    return manifest


def latest_local_init_date(
    output_root: Path,
    member_mode: str,
    require_npz: bool = False,
) -> Optional[dt.date]:
    """Newest local run for this member mode; lets stage buttons resume without the web."""
    root = Path(output_root)
    if not root.is_dir():
        return None
    suffix = RUN_MODE_SUFFIX[member_mode]
    found: list[dt.date] = []
    for child in root.iterdir():
        if not child.is_dir() or not child.name.endswith("_" + suffix):
            continue
        try:
            date = dt.datetime.strptime(child.name[:8], "%Y%m%d").date()
        except ValueError:
            continue
        if require_npz:
            run = RunPaths(root, date, "china", member_mode)
            if not run.npz_path.exists():
                continue
        found.append(date)
    return max(found) if found else None


def run_all(
    client: IRIClient,
    output_root: Path,
    domain: str,
    member_mode: str,
    auto_date: bool,
    selected_date: Optional[dt.date],
    lead_start: int = 1,
    lead_end: int = 14,
    log_cb: Optional[Callable[[str], None]] = None,
    progress_cb: Optional[Callable[[str, int, Optional[int]], None]] = None,
    stop_event: Optional[threading.Event] = None,
    stage_cb: Optional[Callable[[str], None]] = None,
) -> dict:
    """One-click full workflow: download -> preprocess -> two figures."""
    result: dict = {}
    if stage_cb:
        stage_cb("download")
    dl = download_stage(
        client, output_root, domain, member_mode, auto_date, selected_date,
        log_cb, progress_cb, stop_event,
    )
    paths: RunPaths = dl["paths"]
    result.update({"init_date": paths.init_date, "paths": paths, "download": dl})
    if stop_event is not None and stop_event.is_set():
        raise IRIError("已取消。")
    if stage_cb:
        stage_cb("preprocess")
    prep = preprocess_stage(output_root, paths.init_date, domain, member_mode, log_cb)
    result["preprocess"] = prep
    if stop_event is not None and stop_event.is_set():
        raise IRIError("已取消。")
    if stage_cb:
        stage_cb("plot")
    plot = plot_stage(
        output_root, paths.init_date, member_mode, lead_start, lead_end,
        domain=domain, log_cb=log_cb,
    )
    result["plot"] = plot
    _write_run_manifest(paths, {
        "stage": "complete",
        "npz": str(prep["npz_path"]), "xlsx": str(prep["xlsx_path"]),
        "plot_manifest": str(plot["manifest_path"]),
        "lead_start": lead_start, "lead_end": lead_end,
    })
    return result
