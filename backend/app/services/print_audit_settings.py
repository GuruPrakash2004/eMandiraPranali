"""
Reprint-fraud monitoring: the on/off switch (Global Settings > Other Settings > Reprint Monitoring, ADMIN only).

No DB table: the switch lives in backend/print_audit.json, next to welcome.json / alertify_settings.json - same idea,
so nothing touches the legacy schema and the feature works even before WebPrintLog can be created. Off by default:
an upgrade must not suddenly start writing to every print.

When this is off: nothing is logged, nothing is stamped (app/print/print_log.py reads `enabled()` first), and the
Reprint Monitor page says so instead of showing empty data.
"""
from __future__ import annotations

import json
import os
import threading
from pathlib import Path

STATE_PATH = Path(__file__).resolve().parents[2] / "print_audit.json"
_lock = threading.Lock()


def _default() -> dict:
    return {"enabled": False, "attention_copies": 3}


def _read() -> dict:
    try:
        raw = json.loads(STATE_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raw = {}
    st = {**_default(), **(raw if isinstance(raw, dict) else {})}
    st["enabled"] = bool(st.get("enabled"))
    try:
        st["attention_copies"] = max(2, int(st.get("attention_copies", 3)))
    except (TypeError, ValueError):
        st["attention_copies"] = 3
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
        if "attention_copies" in values:
            try:
                st["attention_copies"] = max(2, int(values["attention_copies"]))
            except (TypeError, ValueError):
                pass
        _write(st)
        return st


def enabled() -> bool:
    """Cheap check for the print hot path - still a file read, but a tiny JSON file, not a query."""
    return get()["enabled"]
