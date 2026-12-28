"""Unified launcher: GUI by default, CLI with a leading ``--cli`` flag."""
from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Optional


def _setup_frozen_runtime() -> None:
    """Make bundled native GIS libraries discoverable in the onedir build.

    PyInstaller places ``*.libs`` DLL folders beside the bundled package
    directories instead of on PATH.  pyogrio needs its GDAL directory both on
    PATH (its own import probe) and as an explicit DLL directory.
    """
    if not getattr(sys, "frozen", False):
        return
    try:
        base = Path(getattr(sys, "_MEIPASS", Path(sys.executable).resolve().parent))
        for subdir in ("pyogrio.libs", "pyproj.libs", "Shapely.libs"):
            d = base / subdir
            if not d.is_dir():
                continue
            try:
                os.add_dll_directory(str(d))
            except (AttributeError, OSError):
                pass
            os.environ["PATH"] = str(d) + os.pathsep + os.environ.get("PATH", "")
        for env_name, rel in (
            ("GDAL_DATA", Path("pyogrio") / "gdal_data"),
            ("PROJ_DATA", Path("pyogrio") / "proj_data"),
        ):
            d = base / rel
            if d.is_dir():
                os.environ.setdefault(env_name, str(d))
    except Exception:
        pass


def _ensure_cli_streams() -> None:
    """Give the windowed PyInstaller build usable stdout/stderr for CLI use.

    A GUI-subsystem executable has no console streams by default.  In source
    runs this function does nothing.  In a windowed frozen build it first
    tries to reopen the inherited standard handles (so shell redirection can
    capture output), then falls back to attaching/allocating a console.
    """
    if sys.stdout is not None and sys.stderr is not None:
        return
    if sys.platform != "win32":
        return
    try:
        import ctypes
        import msvcrt

        kernel32 = ctypes.windll.kernel32

        def reopen(handle_id: int, mode: str):
            handle = kernel32.GetStdHandle(handle_id)
            if handle in (None, 0, -1, 0xFFFFFFFF):
                return None
            try:
                fd = msvcrt.open_osfhandle(int(handle), os.O_WRONLY | os.O_TEXT)
                return os.fdopen(fd, mode, encoding="utf-8", errors="replace", buffering=1)
            except Exception:
                return None

        out = reopen(-11, "w")
        err = reopen(-12, "w")
        if out is not None:
            sys.stdout = out
        if err is not None:
            sys.stderr = err
        if sys.stdout is None or sys.stderr is None:
            attached = bool(kernel32.AttachConsole(-1))
            if not attached:
                kernel32.AllocConsole()
            if sys.stdout is None:
                sys.stdout = open("CONOUT$", "w", encoding="utf-8", errors="replace", buffering=1)
            if sys.stderr is None:
                sys.stderr = open("CONOUT$", "w", encoding="utf-8", errors="replace", buffering=1)
    except Exception:
        # CLI diagnostics must never prevent the GUI from launching.
        pass


def main(argv: Optional[list[str]] = None) -> int:
    _setup_frozen_runtime()
    args = list(sys.argv[1:] if argv is None else argv)
    if args and args[0] == "--cli":
        _ensure_cli_streams()
        from .cli import main as cli_main
        return cli_main(args[1:])
    if args and args[0] in ("-h", "--help"):
        _ensure_cli_streams()
        print(
            "IRI S2S 工作台\n"
            "  图形界面：直接运行（不带参数）\n"
            "  命令行示例：python -m s2s_app --cli run --domain china\n"
            "              python -m s2s_app --cli --help"
        )
        return 0
    from .gui import main as gui_main
    return gui_main([sys.argv[0], *args])


if __name__ == "__main__":
    raise SystemExit(main())
