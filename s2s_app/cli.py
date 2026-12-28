"""Command-line interface for the IRI S2S workbench.

Run ``python -m s2s_app --cli --help`` from the project directory.  The GUI
does not need this module; it exists for reproducible batch runs and debugging.
"""
from __future__ import annotations

import argparse
import datetime as dt
import sys
import time
from pathlib import Path
from typing import Optional

from .credentials import load_credentials
from .iri_client import IRIClient, IRIError
from .paths import APP_DIR
from .pipeline import (
    download_stage,
    latest_local_init_date,
    plot_stage,
    preprocess_stage,
    run_all,
)
from .preprocessing import PreprocessingError
from .settings import load_settings

_APP_ERRORS = (IRIError, PreprocessingError, FileNotFoundError, ValueError)


def _date(text: str) -> dt.date:
    try:
        return dt.datetime.strptime(text, "%Y-%m-%d").date()
    except ValueError as exc:
        raise argparse.ArgumentTypeError("日期格式应为 YYYY-MM-DD，例如 2026-12-23") from exc


def _credentials(args: argparse.Namespace) -> tuple[str, str]:
    if getattr(args, "credentials_file", None):
        lines = Path(args.credentials_file).read_text(encoding="utf-8-sig").splitlines()
        if len(lines) < 2 or not lines[0].strip() or not lines[1].strip():
            raise ValueError("凭据文件格式不正确：第一行应为邮箱，第二行应为密码。")
        return lines[0].strip(), lines[1].strip()
    stored = load_credentials()
    if stored:
        return stored["email"], stored["password"]
    raise IRIError(
        "未找到已保存的 IRI 账号。请先在图形界面中保存账号，或用 "
        "--credentials-file 指定两行凭据文件（第一行邮箱、第二行密码）。"
    )


def _print_progress(kind: str, got: int, total: Optional[int]) -> None:
    state = _print_progress.__dict__
    now = time.time()
    if total and got and (got >= total or now - state.get("last", 0.0) >= 1.0):
        print(f"  [{kind}] {got / 1e6:.1f} / {total / 1e6:.1f} MB ({got / total * 100:.0f}%)", flush=True)
        state["last"] = now


def _output_root(value: Optional[str], settings: dict) -> Path:
    text = value or settings["output_root"]
    path = Path(text).expanduser()
    if not path.is_absolute():
        path = APP_DIR / path
    return path.resolve()


def build_parser(settings: dict) -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="s2s_app --cli",
        description="IRI S2S 2026 单机工作台：下载 → 固定参数订正 → 绘制两张图。",
    )
    parser.add_argument(
        "--output",
        default=None,
        help=f"输出根目录（默认使用设置或 {settings.get('output_root', '')}）",
    )
    parser.add_argument(
        "--domain",
        choices=("china", "world"),
        default=settings.get("domain", "china"),
        help="下载范围：china=中国区域，world=全球；只影响下载。",
    )
    parser.add_argument(
        "--members",
        choices=("all", "control"),
        default=settings.get("member_mode", "all"),
        help="all=控制+100个扰动成员（101张表），control=仅控制预报。",
    )
    parser.add_argument(
        "--credentials-file",
        default=None,
        help="两行文本文件：第一行邮箱、第二行密码。省略时使用图形界面保存的凭据。",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    def add_date(p: argparse.ArgumentParser, required: bool = False) -> None:
        p.add_argument(
            "--date",
            type=_date,
            required=required,
            default=None,
            help="起报日 YYYY-MM-DD；省略时取当前 UTC 向前最近的可用起报日。",
        )

    def add_leads(p: argparse.ArgumentParser) -> None:
        p.add_argument("--lead-start", type=int, default=int(settings.get("lead_start", 1)))
        p.add_argument("--lead-end", type=int, default=int(settings.get("lead_end", 14)))

    p = sub.add_parser("run", help="一键运行：下载、订正、出图。")
    add_date(p)
    add_leads(p)

    p = sub.add_parser("download", help="只下载原始 NetCDF（已存在且有效则复用）。")
    add_date(p)

    p = sub.add_parser("preprocess", help="只做订正与 Excel（不联网，需要已有原始 NC）。")
    add_date(p, required=True)

    p = sub.add_parser("plot", help="只用已有订正结果出图（不联网）。")
    add_date(p, required=True)
    add_leads(p)
    return parser


def main(argv: Optional[list[str]] = None) -> int:
    settings = load_settings()
    parser = build_parser(settings)
    args = parser.parse_args(argv)
    out_root = _output_root(args.output, settings)

    try:
        if args.command == "run":
            if not (1 <= args.lead_start <= args.lead_end <= 46):
                raise ValueError("预报时效范围无效：要求 1 ≤ 起始日 ≤ 结束日 ≤ 46。")
            email, password = _credentials(args)
            print(f"[输出目录] {out_root}", flush=True)
            client = IRIClient()
            print("[登录] 正在登录 IRI …", flush=True)
            client.login(email, password)
            print("[登录] 成功。", flush=True)
            result = run_all(
                client, out_root, args.domain, args.members,
                auto_date=args.date is None, selected_date=args.date,
                lead_start=args.lead_start, lead_end=args.lead_end,
                log_cb=lambda m: print(f"[信息] {m}", flush=True),
                progress_cb=_print_progress,
            )
            print(f"\n完成。起报日：{result['init_date']:%Y-%m-%d}", flush=True)
            print(f"原始数据：{result['download']['paths'].raw_dir}", flush=True)
            print(f"订正结果：{result['preprocess']['npz_path']}", flush=True)
            print(f"成员表  ：{result['preprocess']['xlsx_path']}", flush=True)
            print(f"图件目录：{result['paths'].figures_dir}", flush=True)
            return 0
        if args.command == "download":
            email, password = _credentials(args)
            client = IRIClient()
            print("[登录] 正在登录 IRI …", flush=True)
            client.login(email, password)
            result = download_stage(
                client, out_root, args.domain, args.members,
                auto_date=args.date is None, selected_date=args.date,
                log_cb=lambda m: print(f"[信息] {m}", flush=True),
                progress_cb=_print_progress,
            )
            print(f"\n下载完成。起报日：{result['init_date']:%Y-%m-%d}", flush=True)
            print(f"原始数据：{result['paths'].raw_dir}", flush=True)
            return 0
        if args.command == "preprocess":
            result = preprocess_stage(
                out_root, args.date, args.domain, args.members,
                log_cb=lambda m: print(f"[信息] {m}", flush=True),
            )
            print(f"\n订正完成。起报日：{args.date:%Y-%m-%d}", flush=True)
            print(f"NPZ：{result['npz_path']}", flush=True)
            print(f"Excel：{result['xlsx_path']}", flush=True)
            return 0
        if args.command == "plot":
            if not (1 <= args.lead_start <= args.lead_end <= 46):
                raise ValueError("预报时效范围无效：要求 1 ≤ 起始日 ≤ 结束日 ≤ 46。")
            manifest = plot_stage(
                out_root, args.date, args.members, args.lead_start, args.lead_end,
                domain=args.domain, log_cb=lambda m: print(f"[信息] {m}", flush=True),
            )
            print(f"\n出图完成。目录：{manifest['paths'].figures_dir}", flush=True)
            return 0
        parser.print_help()
        return 1
    except _APP_ERRORS as exc:
        print(f"\n[失败] {exc}", file=sys.stderr, flush=True)
        return 2
    except KeyboardInterrupt:
        print("\n已中断。", file=sys.stderr, flush=True)
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
