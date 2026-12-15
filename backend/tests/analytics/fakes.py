"""An in-memory sheet that behaves like Google Sheets where it matters to the engine."""
from __future__ import annotations

import copy

from app.analytics.engine import RowUpdate


def _as_google(v):
    """Google returns whole numbers as JSON integers, blank cells as nothing."""
    if isinstance(v, float) and v.is_integer():
        return int(v)
    return v


class FakeStore:
    def __init__(self):
        self.tabs: dict[str, list[list]] = {}
        self.calls: list[str] = []
        self.fail_delta = False
        self.header_styled: set[str] = set()
        self.protected: set[str] = set()

    def title(self):
        return "Fake sheet"

    def test_write_access(self):
        self.calls.append("access-test")

    def read_tab(self, tab):
        if tab not in self.tabs:
            return None
        out = []
        for r in self.tabs[tab]:
            row = [_as_google(v) for v in r]
            while row and row[-1] in ("", None):      # Google trims trailing blank cells
                row.pop()
            out.append(row)
        while out and not out[-1]:
            out.pop()
        return copy.deepcopy(out)

    def read_tabs(self, tabs):
        return {t: self.read_tab(t) for t in tabs if t in self.tabs}

    def write_new_tab(self, tab, rows, columns):
        self.calls.append(f"write:{tab}")
        self.tabs[tab] = [list(r) for r in rows]

    def swap_in(self, staging, live):
        self.calls.append(f"swap:{live}")
        self.tabs[live] = self.tabs.pop(staging)
        self.header_styled.add(live)

    def apply_delta(self, tab, updates: list[RowUpdate], deletes, appends, columns):
        self.calls.append(f"delta:{tab}")
        if self.fail_delta:
            raise RuntimeError("simulated failure")
        rows = self.tabs[tab]
        for u in updates:
            rows[u.data_index + 1] = list(u.cells)
        for i in sorted(deletes, reverse=True):
            del rows[i + 1]
        rows.extend(list(r) for r in appends)

    def delete_tab(self, tab):
        self.tabs.pop(tab, None)

    # finishing touches used by the job
    def protect(self, tabs):
        self.protected.update(tabs)

    def style_headers(self, tabs):
        self.header_styled.update(tabs)

    def remove_empty_default_tabs(self, keep):
        kept = {k.lower() for k in keep}
        for t in [t for t in self.tabs if t.lower() not in kept and t.lower().startswith("sheet")]:
            if all(v in ("", None) for r in self.tabs[t] for v in r) and len(self.tabs) > 1:
                del self.tabs[t]
