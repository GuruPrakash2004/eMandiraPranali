"""
Direct Print (Seva Entry): the on/off switch for the quick-entry button used for walk-in devotees who give no
name, gothra, nakshatra or rashi (Global Settings > Other Settings > Direct Print, ADMIN only to change; any
signed-in user may read it, since it decides whether their Seva Entry screen shows the button).

No DB table: the switch lives in backend/direct_print.json, next to print_audit.json / welcome.json - same idea,
so nothing touches the legacy schema. Off by default: an upgrade must not suddenly show a new button unannounced.
"""
from __future__ import annotations

import json
import os
import threading
from pathlib import Path

STATE_PATH = Path(__file__).resolve().parents[2] / "direct_print.json"
_lock = threading.Lock()


def _default() -> dict:
    return {"enabled": False}


def _read() -> dict:
    try:
        raw = json.loads(STATE_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raw = {}
    st = {**_default(), **(raw if isinstance(raw, dict) else {})}
    st["enabled"] = bool(st.get("enabled"))
    return st


def _write(st: dict) -> None:
    STATE_PATH.parent.mkdir(parents=True, exist_ok=True)
    tmp = STATE_PATH.with_suffix(".tmp")
    tmp.write_text(json.dumps(st, indent=1), encoding="utf-8")
    os.replace(tmp, STATE_PATH)


def get() -> dict:
    with _lock:
        return _read()


def save(values: dict) -> dict:
    with _lock:
        st = _read()
        if "enabled" in values:
            st["enabled"] = bool(values["enabled"])
        _write(st)
        return st
