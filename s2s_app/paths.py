"""Application paths (source checkout and PyInstaller onedir build)."""
from __future__ import annotations

import os
import sys
from pathlib import Path


def _app_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


def _resource_dir() -> Path:
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        return Path(getattr(sys, "_MEIPASS")).resolve()
    return _app_dir()


APP_DIR = _app_dir()
RESOURCE_DIR = _resource_dir()
ASSETS_DIR = RESOURCE_DIR / "assets"


def _state_dir() -> Path:
    base = os.environ.get("LOCALAPPDATA")
    if base:
        return Path(base) / "IRI_S2S_Workbench"
    return Path.home() / ".iri_s2s_workbench"


STATE_DIR = _state_dir()
SETTINGS_PATH = STATE_DIR / "settings.json"
CREDENTIALS_PATH = STATE_DIR / "credentials.bin"


def default_output_root() -> Path:
    return APP_DIR / "outputs"


def asset_path(*parts: str) -> Path:
    return ASSETS_DIR.joinpath(*parts)


def ensure_state_dir() -> Path:
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    return STATE_DIR
