"""Plain-text, non-secret UI preferences (stored outside the portable folder)."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .paths import APP_DIR, SETTINGS_PATH, default_output_root

DEFAULTS: dict[str, Any] = {
    "output_root": "",  # empty -> default_output_root() (resolved at load)
    "domain": "china",
    "member_mode": "all",
    "auto_date": True,
    "lead_start": 1,
    "lead_end": 14,
}


def load_settings() -> dict[str, Any]:
    settings = dict(DEFAULTS)
    try:
        raw = json.loads(SETTINGS_PATH.read_text(encoding="utf-8"))
        if isinstance(raw, dict):
            for key in DEFAULTS:
                if key in raw:
                    settings[key] = raw[key]
    except (OSError, ValueError, TypeError):
        pass
    if not settings.get("output_root"):
        settings["output_root"] = str(default_output_root())
    else:
        p = Path(str(settings["output_root"]))
        if not p.is_absolute():
            settings["output_root"] = str((APP_DIR / p).resolve())
    if settings.get("domain") not in ("china", "world"):
        settings["domain"] = "china"
    if settings.get("member_mode") not in ("all", "control"):
        settings["member_mode"] = "all"
    try:
        settings["lead_start"] = max(1, min(46, int(settings["lead_start"])))
        settings["lead_end"] = max(1, min(46, int(settings["lead_end"])))
    except (TypeError, ValueError):
        settings["lead_start"], settings["lead_end"] = 1, 14
    if settings["lead_start"] > settings["lead_end"]:
        settings["lead_start"], settings["lead_end"] = 1, 14
    settings["auto_date"] = bool(settings["auto_date"])
    return settings


def save_settings(settings: dict[str, Any]) -> None:
    try:
        SETTINGS_PATH.parent.mkdir(parents=True, exist_ok=True)
        clean = {k: settings.get(k, DEFAULTS[k]) for k in DEFAULTS}
        SETTINGS_PATH.write_text(
            json.dumps(clean, ensure_ascii=False, indent=2), encoding="utf-8"
        )
    except OSError:
        # Preferences are a convenience; never let them break the workflow.
        pass
