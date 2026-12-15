"""Daily automatic transfer: at the time an administrator sets on the Settings page ("Transfer every day at"), the module
runs the normal transfer by itself, so the dashboard, the forecast and the recommendations stay current without anyone
pressing a button. The model is retrained from the new data on the next dashboard request (see Screen.model).

One check every 30 seconds; a day is recorded as done when its transfer was started, so it never runs twice in a day.
"""
from __future__ import annotations

import datetime as dt
import re
import threading
import time

from . import store, transfer

HHMM = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")
CHECK_SECONDS = 30


def valid_time(value: str) -> bool:
    return bool(HHMM.match(value or ""))


def due(overrides: dict[str, str], now: dt.datetime) -> bool:
    at = overrides.get("daily_at", "")
    return valid_time(at) and now.strftime("%H:%M") >= at and overrides.get("auto_last_day", "") != now.strftime("%Y-%m-%d")


def tick(fresh_settings, now: dt.datetime | None = None) -> str:
    """One look at the clock. Returns what it did ('' = nothing), for the tests and the log."""
    now = now or dt.datetime.now()
    if not due(store.setting_overrides(), now):
        return ""
    settings = fresh_settings()
    store.save_settings({"auto_last_day": now.strftime("%Y-%m-%d")}, "scheduler")
    blocking = [p for p in settings.problems]
    if blocking:
        why = " ".join(blocking)
    else:
        why = transfer.start(settings, False, False, "Scheduler")
    store.audit("scheduler", "Scheduler", "Daily transfer started" if not why else "Daily transfer not started", why)
    return why or "started"


def start(fresh_settings) -> threading.Thread:
    def loop():
        while True:
            try:
                tick(fresh_settings)
            except Exception:                               # noqa: BLE001 - a bad tick must never stop the clock
                pass
            time.sleep(CHECK_SECONDS)
    t = threading.Thread(target=loop, name="daily-transfer", daemon=True)
    t.start()
    return t
