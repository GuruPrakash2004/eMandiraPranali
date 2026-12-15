"""The dashboard's only data source: the Google Sheet the transfer fills (never the host database).

Tabs are read in one request and kept in memory for cacheMinutes; a finished transfer or the Refresh button makes the
next request read the sheet again."""
from __future__ import annotations

import threading
import time
from dataclasses import dataclass, field

from .engine import text

META_TAB = "_meta"


@dataclass
class Tab:
    header: list[str]
    rows: list[list]                 # every row padded to the header's length; blank = ""
    index: dict[str, int] = field(default_factory=dict)

    def __post_init__(self):
        self.index = {h: i for i, h in enumerate(self.header)}


@dataclass
class Snapshot:
    tabs: dict[str, Tab]             # lower-case tab name -> tab
    as_of: str                       # when the transfer that wrote the sheet finished
    read_at: float


_lock = threading.Lock()
_cache: dict[str, Snapshot] = {}
_old: set[str] = set()


def mark_old(instance: str) -> None:
    """Called when a transfer finishes: the next dashboard request reads the sheet again."""
    with _lock:
        _old.add(instance)


def _to_tab(values: list[list]) -> Tab:
    if not values:
        return Tab([], [])
    header = [text(h) for h in values[0]]
    n = len(header)
    return Tab(header, [list(r[:n]) + [""] * (n - len(r)) for r in values[1:]])


def load(instance: str, tabs: list[str], cache_minutes: int, open_store, force: bool = False) -> Snapshot:
    """open_store() returns a store with read_tabs([...]) (the Google store, or a fake in tests)."""
    with _lock:
        snap = _cache.get(instance)
        fresh = (snap is not None and not force and instance not in _old
                 and time.time() - snap.read_at < cache_minutes * 60
                 and all(t.lower() in snap.tabs for t in tabs))
        if fresh:
            return snap
    store = open_store()
    wanted = sorted({t for t in tabs} | {META_TAB})
    raw = store.read_tabs(wanted)
    found = {t.lower(): _to_tab(v) for t, v in raw.items()}
    as_of = ""
    meta = found.get(META_TAB)
    if meta is not None:
        rows = [meta.header] + meta.rows
        row = next((r for r in rows if r and text(r[0]) == "last_run_finished"), None)
        if row is not None and len(row) > 1:
            as_of = text(row[1])
    snap = Snapshot({k: v for k, v in found.items() if k != META_TAB}, as_of, time.time())
    with _lock:
        _cache[instance] = snap
        _old.discard(instance)
    return snap
