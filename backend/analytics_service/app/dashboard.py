"""Builds one dashboard "screen" from the sheet and config/dashboard.json, in the shape softpay's dashboard script
draws (Cards with Trend, Wheel, Charts with Points, Grids). Every figure comes from the Google Sheet."""
from __future__ import annotations

import math
import re
from collections import Counter
from dataclasses import dataclass, field

import datetime as dt

from . import insights as ins
from .dashboard_config import Card, Chart, Condition, DashboardConfig, Filter, Measure, TopList, View
from .engine import text
from .sheetdata import Snapshot, Tab

MONTH = re.compile(r"^(\d{4})-(\d{2})")
MONTH_NAMES = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()
MISSING = {"", "0", "-", "na", "n/a", "null", "none", "nil"}
TREND_MONTHS = 12
MAX_PARTS = 6
LOCKED = "••••"          # a secret cell before a PIN unlocks it
NEEDS_NAMES = ("table", "bands")             # kinds that show single records or single people's figures


# ------------------------------------------------------------ values

def num(v) -> float | None:
    if isinstance(v, bool):
        return float(v)
    if isinstance(v, (int, float)):
        return float(v) if math.isfinite(v) else None
    s = text(v).strip().replace(",", "")
    try:
        return float(s) if s else None
    except ValueError:
        return None


def month_of(v) -> str:
    m = MONTH.match(text(v))
    return f"{m.group(1)}-{m.group(2)}" if m else ""


def month_label(m: str) -> str:
    """"2026-11" -> "Nov 26" (the form softpay's table sorting understands)."""
    return f"{MONTH_NAMES[int(m[5:7]) - 1]} {m[2:4]}" if MONTH.match(m) else m


def _group(n: str, style: str) -> str:
    if style == "international" or len(n) <= 3:
        return f"{int(n):,}"
    head, tail = n[:-3], n[-3:]
    parts = []
    while len(head) > 2:
        parts.insert(0, head[-2:])
        head = head[:-2]
    if head:
        parts.insert(0, head)
    return ",".join(parts) + "," + tail


def fmt(value: float | None, kind: str, decimals: int, cfg: DashboardConfig) -> str:
    if value is None:
        return "-"
    sign = "-" if value < 0 else ""
    v = round(abs(value), decimals)
    whole, _, frac = f"{v:.{decimals}f}".partition(".")
    body = _group(whole, cfg.number_style) + (f".{frac}" if frac else "")
    if kind == "money":
        return f"{sign}{cfg.currency}{body}"
    if kind == "percent":
        return f"{sign}{body}%"
    return sign + body


def singular(word: str) -> str:
    """"departments" -> "department", "categories" -> "category", "statuses" -> "status"."""
    if word.endswith("ies"):
        return word[:-3] + "y"
    if word.endswith(("ses", "xes", "ches", "shes")):
        return word[:-2]
    return word[:-1] if word.endswith("s") and not word.endswith("ss") else word


def cell_text(v) -> str:
    t = text(v)
    return "Hidden" if t.startswith("enc1:") else t


# ------------------------------------------------------------ query

@dataclass
class Query:
    view: str
    filters: dict[str, str]          # filter id -> chosen value ("" = all)


@dataclass
class Viewer:
    """Who is looking. grants: approved requests still running ("named:<tab>", "confidential")."""
    roles: set[str]
    admin: bool = False
    grants: set[str] = field(default_factory=set)
    secrets: dict[str, set[str]] = field(default_factory=dict)   # tab -> secret (encrypted) columns, lower case
    reveal: str = ""                 # "<view key>:<chart number>": the table whose secret cells may be decrypted
    decrypt: object = None           # callable(tab, column, row) -> plain text or None


def mask(value: str) -> str:
    """Shows only the last 4 characters: 9840012345 -> ••••2345."""
    v = value.strip()
    return LOCKED + v[-4:] if len(v) > 6 else (LOCKED if v else "")


class Screen:
    """Works out one answer. Rows are filtered per tab: a filter applies to a tab only when that tab has its column."""

    def __init__(self, cfg: DashboardConfig, snap: Snapshot, query: Query, roles: set[str], can_refresh: bool,
                 viewer: Viewer | None = None, instance: str = "", retrain: bool = False):
        self.cfg, self.snap, self.roles, self.can_refresh = cfg, snap, roles, can_refresh
        self.instance, self._retrain, self._model_cache = instance, retrain, None
        self.viewer = viewer or Viewer(roles=set(roles), admin=can_refresh)
        self.access = cfg.access
        self.warnings: list[str] = []
        self.needs: dict[str, str] = {}          # what was held back -> what the user could ask for
        self._base: dict[str, list[list]] = {}   # tab -> the rows this viewer's figures may use
        self.left_out: dict[str, int] = {}       # tab -> people left out of totals by the privacy guard
        self.ignored: set[str] = set()           # filters not applied for this viewer
        self.month_filter = next((f for f in cfg.filters if f.type == "month"), None)
        self.views = [v for v in cfg.views if self._allowed(v.roles)]
        self.view = next((v for v in self.views if v.key == query.view), self.views[0] if self.views else None)
        self.options = {f.id: self._options(f) for f in cfg.filters}
        self.chosen: dict[str, str] = {}
        for f in cfg.filters:
            want = str(query.filters.get(f.id, "") if query.filters.get(f.id) is not None else "")
            values = [o[0] for o in self.options[f.id]]
            if f.id not in query.filters and f.type == "month" and f.default == "latest" and values:
                want = self._latest_month(f, values)
            self.chosen[f.id] = want if want in values else ""

    def _latest_month(self, f: Filter, values: list[str]) -> str:
        """The month a "latest" filter opens on: the newest month of the first tab it names. Looking at every tab would
        pick a future month as soon as one tab holds upcoming dates (e.g. seva days booked ahead)."""
        for name in f.columns:
            t = self.snap.tabs.get(name.lower())
            col = f.column_for(name, t.header) if t is not None else None
            if col is not None:
                newest = max((month_of(r[t.index[col]]) for r in t.rows), default="")
                if newest in values:
                    return newest
        return values[0]

    def _allowed(self, roles: set[str]) -> bool:
        return not roles or bool(roles & self.roles)

    # ---- access

    def level(self, tab: str) -> str:
        """named | totals | none for this viewer on this tab."""
        if self.viewer.admin or f"named:{tab.lower()}" in self.viewer.grants:
            return "named"
        return self.access.level_for(self.viewer.roles, tab)

    def may_unlock(self) -> bool:
        return self.viewer.admin or bool(self.viewer.roles & self.access.confidential_roles) or "confidential" in self.viewer.grants

    def safe_columns(self, tab: str) -> set[str] | None:
        """For a totals viewer of a person tab with access.dimensions: the only columns it may be sliced by."""
        if self.level(tab) != "totals" or tab.lower() not in self.access.subjects:
            return None
        return self.access.dimensions.get(tab.lower())

    def held_back(self, tab: str, kind: str = "", measures: tuple = (), slices: tuple = ()) -> bool:
        """True when this card or chart is not shown to this viewer (and notes what they could ask for)."""
        lvl = self.level(tab)
        if lvl == "named":
            return False
        safe = self.safe_columns(tab)
        sliced_safely = safe is None or all(c in safe for c in slices if c)
        if lvl == "totals" and kind not in NEEDS_NAMES and not any(m.kind in ("min", "max") for m in measures) and sliced_safely:
            return False
        self.needs[f"named:{tab.lower()}"] = f"Names and details in {tab}"
        return True

    def _dimensions(self, tab: str, t: Tab) -> list:
        """Every way the dashboard can slice this tab: filter columns, the month, group-by columns and where tests.
        People who look the same in all of them can only ever be counted together."""
        cols: set[str] = set()
        tests = []
        safe = self.access.dimensions.get(tab.lower())
        month_col = self.month_filter.column_for(tab, t.header) if self.month_filter else None
        if safe is not None:
            # only the listed columns (and the month); everything else is held back for totals viewers
            cols = {c for c in safe if c in t.index} | ({month_col} if month_col else set())
            return [(lambda r, i=t.index[c]: month_of(r[i])) if c == month_col else (lambda r, i=t.index[c]: cell_text(r[i]).strip())
                    for c in sorted(cols)]
        for f in self.cfg.filters:
            c = f.column_for(tab, t.header)
            if c:
                cols.add(c)
        w = self.cfg.wheel
        if w and w.tab.lower() == tab.lower():
            cols.add(w.group_by)
        for v in self.cfg.views:
            for item in v.cards + v.charts:
                if item.tab.lower() != tab.lower():
                    continue
                cols.update(x for x in (getattr(item, "group_by", ""), getattr(item, "columns_by", ""), getattr(item, "series", "")) if x)
                for cond in item.where:
                    if cond.column in t.index:
                        tests.append(_condition(t.index[cond.column], cond))
        getters = []
        for c in sorted(cols):
            if c in t.index:
                i = t.index[c]
                getters.append((lambda r, i=i: month_of(r[i])) if c == month_col else (lambda r, i=i: cell_text(r[i]).strip()))
        return getters + tests

    def base(self, tab_name: str) -> list[list] | None:
        """The rows this viewer's figures may use. On a person tab at "totals" level, people whose group (everyone
        who looks the same in every way the dashboard can slice the tab) is smaller than minGroup are left out of
        every figure. So no total, and no difference between totals, can show one or two people."""
        key = tab_name.lower()
        if key in self._base:
            return self._base[key]
        t = self.tab(tab_name)
        if t is None:
            return None
        rows = t.rows
        subject = self.access.subjects.get(key)
        if subject and self.level(tab_name) == "totals":
            if subject not in t.index:
                self.warnings.append(f"Tab {tab_name} has no column {subject} (access.subjects), so its figures are hidden.")
                rows = []
            else:
                si = t.index[subject]
                dims = self._dimensions(tab_name, t)
                signature: dict[str, set] = {}
                for r in rows:
                    signature.setdefault(cell_text(r[si]).strip(), set()).add(tuple(d(r) for d in dims))
                frozen = {p: frozenset(sig) for p, sig in signature.items()}
                size = Counter(frozen.values())
                small = {p for p, sig in frozen.items() if size[sig] < self.access.min_group or not p}
                if small:
                    self.left_out[tab_name] = len(small)
                    rows = [r for r in rows if cell_text(r[si]).strip() not in small]
        self._base[key] = rows
        return rows

    # ---- data access

    def tab(self, name: str) -> Tab | None:
        return self.snap.tabs.get(name.lower())

    def _options(self, f: Filter) -> list[tuple[str, str]]:
        seen: set[str] = set()
        for name, t in self.snap.tabs.items():
            col = f.column_for(name, t.header)
            if col is None:
                continue
            i = t.index[col]
            for r in t.rows:
                v = month_of(r[i]) if f.type == "month" else cell_text(r[i]).strip()
                if v and v != "Hidden":
                    seen.add(v)
        if f.type == "month":
            return [(m, month_label(m)) for m in sorted(seen, reverse=True)]
        return [(v, v) for v in sorted(seen, key=lambda s: (num(s) is None, num(s) or 0, s.lower()))]

    def rows(self, tab_name: str, where: list[Condition], skip_month: bool = False, only_month: str = "",
             ignore: set[str] = frozenset()) -> list[list] | None:
        t = self.tab(tab_name)
        if t is None:
            return None
        base = self.base(tab_name)
        safe = self.safe_columns(tab_name)
        tests = []
        for f in self.cfg.filters:
            col = f.column_for(tab_name, t.header)
            if col is None or f.id in ignore:
                continue
            if safe is not None and f.type == "value" and col not in safe:
                if self.chosen[f.id]:
                    self.ignored.add(f"{f.label} does not apply to the {tab_name} figures at your access level.")
                continue
            i = t.index[col]
            if f.type == "month":
                value = only_month or ("" if skip_month else self.chosen[f.id])
                if value:
                    tests.append(lambda r, i=i, value=value: month_of(r[i]) == value)
            elif self.chosen[f.id]:
                tests.append(lambda r, i=i, value=self.chosen[f.id]: cell_text(r[i]).strip() == value)
        for c in where:
            if c.column not in t.index:
                self.warnings.append(f"Column {c.column} is not in tab {tab_name}.")
                return []
            tests.append(_condition(t.index[c.column], c))
        return [r for r in base if all(test(r) for test in tests)]

    def col(self, tab_name: str, column: str) -> int | None:
        t = self.tab(tab_name)
        if t is None or column not in t.index:
            if t is not None:
                self.warnings.append(f"Column {column} is not in tab {tab_name}: check dashboard.json or run the transfer.")
            return None
        return t.index[column]

    def measure(self, tab_name: str, rows: list[list], m: Measure) -> float | None:
        if m.kind == "count":
            return float(len(rows))
        i = self.col(tab_name, m.column)
        if i is None:
            return None
        if m.kind == "distinct":
            return float(len({cell_text(r[i]).strip() for r in rows} - {""}))
        values = [v for r in rows if (v := num(r[i])) is not None]
        if not values:
            return 0.0 if m.kind == "sum" else None
        return {"sum": sum(values), "avg": sum(values) / len(values), "min": min(values), "max": max(values)}[m.kind]

    def months_for(self, tab_name: str) -> list[str]:
        """Months of this tab's month column, oldest first, ending at the chosen month, at most TREND_MONTHS."""
        f = self.month_filter
        t = self.tab(tab_name)
        if f is None or t is None:
            return []
        col = f.column_for(tab_name, t.header)
        if col is None:
            return []
        i = t.index[col]
        months = sorted({m for r in t.rows if (m := month_of(r[i]))})
        if self.chosen[f.id]:
            months = [m for m in months if m <= self.chosen[f.id]]
        return months[-TREND_MONTHS:]

    def drill_for(self, tab_name: str, column: str, value: str) -> dict | None:
        """The filter a click on this group would set, when one filters this column."""
        t = self.tab(tab_name)
        for f in self.cfg.filters:
            if f.type == "value" and t is not None and f.column_for(tab_name, t.header) == column:
                return {f.id: value}
        return None

    def groups(self, tab_name: str, rows: list[list], column: str, m: Measure) -> list[tuple[str, float]]:
        i = self.col(tab_name, column)
        if i is None:
            return []
        buckets: dict[str, list[list]] = {}
        for r in rows:
            buckets.setdefault(cell_text(r[i]).strip() or "(blank)", []).append(r)
        out = [(k, self.measure(tab_name, v, m)) for k, v in buckets.items()]
        return [(k, v) for k, v in out if v is not None]

    # ---- the answer

    def build(self) -> dict:
        if self.view is None:
            return {"Error_": "You have no dashboard view. Ask the administrator for access."}
        filters = [{"Id": f.id, "Label": f.label, "Type": f.type, "Value": self.chosen[f.id],
                    "Options": [list(o) for o in self.options[f.id]]} for f in self.cfg.filters]
        cards = [self.card(c) for c in self.view.cards
                 if self._allowed(c.roles) and not self.held_back(c.tab, "card", (c.measure,), tuple(w.column for w in c.where))]
        charts, grids = [], []
        for n, c in enumerate(self.view.charts):
            slices = (c.group_by, c.columns_by, c.series, *[w.column for w in c.where])
            if not self._allowed(c.roles) or self.held_back(c.tab, c.kind, (c.measure, *[m for _, m in c.parts]), slices):
                continue
            if c.kind == "insights":
                grids.extend(self.insight_grids(c, f"{self.view.key}:{n}"))
            elif c.kind == "table":
                grids.append(self.table(c, f"{self.view.key}:{n}"))
            else:
                charts.append(self.chart(c))
        wheel = self.wheel()
        winners, summary = self.winners()
        held = len(self.needs)
        active = [f"{f.label}: {month_label(self.chosen[f.id]) if f.type == 'month' else self.chosen[f.id]}"
                  for f in self.cfg.filters if self.chosen[f.id]]
        missing = sorted({x.tab for x in self.view.cards + self.view.charts if self.tab(x.tab) is None})
        if missing:
            self.warnings.insert(0, "The sheet has no tab " + ", ".join(missing) + " yet. Run Transfer to Google Sheets.")
        notes = []
        for tab, n in self.left_out.items():
            notes.append(f"To protect individuals, {n} {'person' if n == 1 else 'people'} in groups smaller than "
                         f"{self.access.min_group} {'is' if n == 1 else 'are'} left out of the {tab} figures.")
        if held:
            notes.append("Some charts need more access and are not shown.")
        notes.extend(sorted(self.ignored))
        requestable = [] if not self.access.requests else [{"Value": k, "Label": v} for k, v in self.needs.items()]
        return {
            "Error_": "", "Title": self.cfg.title,
            "Subtitle": self.view.name + (" · " + " · ".join(active) if active else "") + (" · " + self.cfg.subtitle if self.cfg.subtitle else ""),
            "AsOf": self.snap.as_of, "View": self.view.key, "Views": [{"Key": v.key, "Name": v.name} for v in self.views],
            "Filters": filters, "CanRefresh": self.can_refresh, "NumberStyle": self.cfg.number_style,
            "Cards": cards, "Wheel": wheel, "Winners": winners, "Summary": summary, "Charts": charts, "Grids": grids, "Notes": notes,
            "Warnings": list(dict.fromkeys(self.warnings)), "Requestable": requestable,
            "CanApprove": self.viewer.admin or bool(self.viewer.roles & self.access.approvers),
            "PinSeconds": self.access.confidential_seconds,
        }

    def winners(self) -> tuple[list[dict], list[str]]:
        """Top 3 of each "top" list (softpay's Employee of the Month). Only for a viewer who sees the tab by name."""
        out: list[dict] = []
        lines: list[str] = []
        for t in self.cfg.top:
            if (t.views and self.view.key not in t.views) or self.tab(t.tab) is None:
                continue
            if t.item:
                got, said = self._top_items(t)
                out.extend(got)
                lines.extend(said)
                continue
            if self.level(t.tab) != "named":
                self.needs[f"named:{t.tab.lower()}"] = f"Names and details in {t.tab}"
                continue
            tab = self.tab(t.tab)
            cols = [t.subject, t.name, *[c for c in (t.code, t.department, t.designation) if c]]
            if any(c not in tab.index for c in cols) or any(c.column not in tab.index for p in t.points for c in p.where):
                self.warnings.append(f"{t.kind}: a column is not in tab {t.tab}: check dashboard.json.")
                continue
            month = self.chosen[self.month_filter.id] if self.month_filter else ""
            mcol = self.month_filter.column_for(t.tab, tab.header) if self.month_filter else None
            if mcol and not month:
                month = max((month_of(r[tab.index[mcol]]) for r in tab.rows), default="")
            rows = self.rows(t.tab, t.where, only_month=month if mcol else "") or []
            si = tab.index[t.subject]
            by: dict[str, list[list]] = {}
            for r in rows:
                by.setdefault(cell_text(r[si]).strip(), []).append(r)
            by.pop("", None)
            tests = [[_condition(tab.index[c.column], c) for c in p.where] for p in t.points]
            scored = []
            for who, rs in by.items():
                total = len(rs)
                good = [sum(1 for r in rs if all(f(r) for f in fs)) for fs in tests]
                score = sum(p.weight * g / total for p, g in zip(t.points, good))
                scored.append((-round(score, 4), -good[0], cell_text(rs[0][tab.index[t.name]]).lower(), rs, good, total))
            period = month_label(month) if month and mcol else ""
            if len(scored) < t.min_people:
                lines.append(f"{t.kind}: not enough people to choose from yet (needs {t.min_people}).")
                continue
            scored.sort(key=lambda x: x[:3])
            weights = sum(p.weight for p in t.points)
            top = scored[0][0]
            tied = sum(1 for x in scored if x[0] == top)
            first = scored[:t.limit]
            start = len(out)
            for rank, (neg, _, _, rs, good, total) in enumerate(first, 1):
                def get(c, r0=rs[0]):
                    return cell_text(r0[tab.index[c]]).strip() if c else ""
                code = get(t.code)
                out.append({"Kind": t.kind, "Rank": rank, "Period": period, "EmpId": 0, "Code": code, "Name": get(t.name),
                            "Department": get(t.department), "Designation": get(t.designation),
                            "Score": f"{-neg * 100 / weights:.0f}",
                            "Achievements": [(p.reason or "{label}: {good} of {total}").format(label=p.label, good=g, total=total)
                                             for p, g in zip(t.points, good)],
                            "Note": (f"Tied on {-top * 100 / weights:.0f} with {tied - 1} {'other' if tied == 2 else 'others'}. "
                                     "Ranked by the first score part, then name.") if rank == 1 and tied > 1 else "",
                            "Photo": t.photo.replace("{code}", code) if t.photo and code else ""})
            lines.append(f"{t.kind}{' for ' + period if period else ''}: {out[start]['Name']} (score {out[start]['Score']}).")
        return out, lines

    # ---- management insights (see insights.py)

    def _dicts(self, tab_name: str) -> list[dict]:
        t = self.tab(tab_name)
        return [dict(zip(t.header, r)) for r in t.rows] if t is not None else []

    def _viewer_dicts(self, tab_name: str) -> list[dict]:
        """Every row this viewer's figures may use, whatever the filters (filters narrow a chart, not what is learned).
        A viewer who does not see the tab by name gets the privacy guard's rows, so nothing learned from the people the
        guard leaves out can reach them (subtracting it from a chart would reveal those people's totals)."""
        t = self.tab(tab_name)
        if t is None:
            return []
        if self.level(tab_name) == "named":
            return self._dicts(tab_name)
        rows = self.rows(tab_name, [], ignore={f.id for f in self.cfg.filters}) or []
        return [dict(zip(t.header, r)) for r in rows]

    def model(self) -> dict | None:
        """The stored model, trained again when a transfer brought new data (or an admin pressed Refresh)."""
        i = self.cfg.insights
        if i is None or self.tab(i.tab) is None:
            return None
        if self._model_cache is not None:
            return self._model_cache
        from . import store
        calendar = self._viewer_dicts(i.calendar_tab) if i.calendar_tab and self.tab(i.calendar_tab) else None
        if self.level(i.tab) != "named":
            # learned from this viewer's rows only, and never stored or shared with anyone else
            m = ins.train(self._viewer_dicts(i.tab), i, calendar)
            m["as_of"] = self.snap.as_of
            self._model_cache = m
            return m
        m = None if (self._retrain or not self.instance) else store.get_model(self.instance)
        if m is None or m.get("as_of") != self.snap.as_of:
            m = ins.train(self._dicts(i.tab), i, calendar)
            m["as_of"] = self.snap.as_of
            if self.instance:
                store.save_model(self.instance, m)
        self._model_cache = m
        return m

    def _month_choice(self, tab_name: str, fallback: str = "") -> str:
        """The month filter's choice, else the newest month of this tab."""
        f = self.month_filter
        if f is not None and self.chosen.get(f.id):
            return self.chosen[f.id]
        t = self.tab(tab_name)
        col = f.column_for(tab_name, t.header) if (f is not None and t is not None) else None
        if col is None:
            return fallback
        return max((month_of(r[t.index[col]]) for r in t.rows), default=fallback)

    def _add_forecast(self, c: Chart, out: dict, months: list[str], f) -> None:
        values = [p["Value"] for p in out["Points"]]
        today = dt.date.today().strftime("%Y-%m")
        partial = months[-1] == today                  # this month is still in progress: its total is not comparable yet
        base = values[:-1] if partial else values
        ahead = c.forecast + (1 if partial else 0)
        fc = ins.forecast(base, ahead)
        if fc is None:
            out["Note"] = (out["Note"] + " " if out["Note"] else "") + "Forecast needs at least 4 months of history."
            return
        skip = 1 if partial else 0                     # the in-progress month is not forecast, only the months after it
        for k in range(skip, ahead):
            m = ins.add_months(months[-1], k + 1 - skip)
            out["Points"].append({"Label": month_label(m), "Value": fc.values[k], "Text": f(fc.values[k]) + " (forecast)", "Hidden": False,
                                  "Forecast": True, "Low": fc.low[k], "High": fc.high[k]})
        bt = ins.backtest(base)
        note = "Dashed = forecast, the shaded band is the likely range (about 80%)."
        if partial:
            note += " This month is still in progress, so it is left out of the forecast."
        if bt:
            note += f" Back-test: the same method was about {bt['mape']:.0f}% off on the last {bt['months']} months."
            if bt["mape"] > 50:
                note += " That is a rough guide only: the monthly figures swing too much to predict well yet."
        out["Note"] = (out["Note"] + " " if out["Note"] else "") + note

    def _top_items(self, t: TopList) -> tuple[list[dict], list[str]]:
        """"Top 3 sevas of the month": rank the subjects (not people) by a measure, with how each moved."""
        tab = self.tab(t.tab)
        si = self.col(t.tab, t.subject)
        if si is None:
            return [], []
        mcol = self.month_filter.column_for(t.tab, tab.header) if self.month_filter else None
        month = self._month_choice(t.tab) if mcol else ""
        amount_col = self.cfg.insights.amount if self.cfg.insights and self.cfg.insights.tab.lower() == t.tab.lower() else ""

        def by_item(m: str) -> dict[str, list[list]]:
            buckets: dict[str, list[list]] = {}
            for r in self.rows(t.tab, t.where, only_month=m) or []:
                k = cell_text(r[si]).strip()
                if k:
                    buckets.setdefault(k, []).append(r)
            return buckets
        now = by_item(month)
        prev = by_item(ins.add_months(month, -1)) if month else {}
        year = by_item(ins.add_months(month, -12)) if month else {}
        score = {k: (self.measure(t.tab, v, t.rank_by) or 0.0) for k, v in now.items()}
        period = month_label(month) if month else ""
        if len(score) < t.min_people:
            return [], [f"{t.kind}: not enough different items to choose from yet (needs {t.min_people})."]
        ranked = sorted(score, key=lambda k: (-score[k], k.lower()))[:t.limit]
        top = score[ranked[0]] or 1.0
        out = []
        for rank, k in enumerate(ranked, 1):
            rows_k = now[k]
            facts = [f"{len(rows_k)} booking{'s' if len(rows_k) != 1 else ''}"]
            for label, other in (("on " + month_label(ins.add_months(month, -1)), prev), ("on the same month last year", year)):
                before = len(other.get(k, [])) if month else 0
                change = ins.pct_change(len(rows_k), before) if before else None
                if change is not None:
                    facts.append(f"{'▲' if change >= 0 else '▼'} {abs(change):.0f}% {label}")
            if amount_col:
                total = self.measure(t.tab, rows_k, Measure("sum", amount_col))
                facts.append(f"{fmt(total, 'money', 0, self.cfg)} income")
            r0 = rows_k[0]
            out.append({"Kind": t.kind, "Rank": rank, "Period": period, "EmpId": 0, "Code": "", "Name": k,
                        "Department": cell_text(r0[tab.index[t.department]]).strip() if t.department and t.department in tab.index else "",
                        "Designation": "", "Score": f"{score[k] * 100 / top:.0f}", "Achievements": facts, "Note": "", "Photo": ""})
        return out, [f"{t.kind}{' for ' + period if period else ''}: {ranked[0]} ({len(now[ranked[0]])} bookings)."]

    def insight_grids(self, c: Chart, key: str) -> list[dict]:
        i, model = self.cfg.insights, self.model()
        grids: list[dict] = []
        if i is None or model is None:
            self.warnings.append("insights: add an \"insights\" section to dashboard.json and run the transfer.")
            return grids

        def grid(part: str, title: str, columns: list[str], rows: list[list], numeric: list[int], note: str = "") -> None:
            grids.append({"Title": title, "Columns": columns, "Rows": rows, "Numeric": numeric, "EmpIds": [], "Note": note,
                          "Key": f"{key}:{part}", "Confidential": [], "CanUnlock": False})
        month = self._month_choice(i.tab, model["last_month"]) or model["last_month"]
        money = lambda v: "" if v is None else fmt(v, "money", 0, self.cfg)   # noqa: E731
        for part in c.show:
            if part == "growth":
                rows = []
                for g in ins.growth(model, month, i.fy_start_month):
                    change = "no earlier data" if g["change"] is None else f"{'▲' if g['change'] >= 0 else '▼'} {abs(g['change']):.1f}%"
                    rows.append([g["label"], money(g["now"]), money(g["before"]) if g["before"] is not None else "–", change])
                bt = model.get("backtest")
                grid("growth", f"Revenue growth · {month_label(month)}", ["Compare", "Now", "Before", "Change"], rows, [1, 2],
                     f"Amounts are {i.amount} from {i.tab}. " + (f"Back-test: next-months forecast was about {bt['mape']:.0f}% off on the last {bt['months']} months." if bt else
                                                                  "Back-test needs about 8 months of history."))
            elif part == "promote":
                rows = [[p["item"], p["group"], p["why"]] for p in ins.promote(model, month)]
                grid("promote", f"Worth promoting in {month_label(ins.add_months(month, 1))}", ["Item", "Where", "Why"], rows, [],
                     "" if rows else "Nothing stands out yet: this needs a year of history (same month last year) or two months of rising bookings.")
            elif part == "pairs":
                rows = [[p["a"], p["b"], str(p["support"]), f"{p['confidence']}%", f"{p['lift']:.1f}x"] for p in model["pairs"][:12]]
                grid("pairs", "Booked together", ["Devotees who booked", "Often also book", "Devotees", "Chance", "Lift"], rows, [2, 3, 4],
                     f"Only pairs seen for at least {model['min_support']} different devotees are listed. Lift above 1 means more often than chance."
                     if rows else f"No pair has been booked by {model['min_support']} different devotees yet.")
            elif part == "renewals":
                if self.level(i.tab) != "named":
                    self.needs[f"named:{i.tab.lower()}"] = f"Names and details in {i.tab}"
                    continue
                rows = []
                phone_rule = "allow" if self.viewer.admin else self.access.column_rule(self.viewer.roles, i.tab, i.phone) if i.phone else "allow"
                for r in ins.renewals(self._dicts(i.tab), i, month):
                    phone = "" if phone_rule == "deny" else mask(cell_text(r["phone"])) if phone_rule == "mask" else cell_text(r["phone"])
                    rows.append([r["name"] or r["who"], phone, r["item"], r["date"]])
                grid("renewals", f"Due for a renewal call · booked in {month_label(ins.add_months(month, -12))}",
                     ["Devotee", "Mobile", "Seva", "Booked on"], rows, [],
                     "" if rows else "No one yet: this needs bookings from the same month last year.")
            elif part == "staffing":
                if not i.calendar_tab or self.tab(i.calendar_tab) is None:
                    self.warnings.append("insights: staffing needs calendarTab and calendarDate.")
                    continue
                rows = [[d["date"], d["weekday"], str(d["booked"]), f"{d['usual']:.1f}"]
                        for d in ins.staffing(model, self._viewer_dicts(i.calendar_tab), i, dt.date.today())]
                grid("staffing", "Busiest days in the next 4 weeks", ["Date", "Weekday", "Seva days booked", "Usual for this weekday"], rows, [2, 3],
                     "" if rows else "No seva days are booked in the next 4 weeks.")
        return grids

    def card(self, c: Card) -> dict:
        rows = self.rows(c.tab, c.where)
        value = None if rows is None else self.measure(c.tab, rows, c.measure)
        out = {"Label": c.label, "Value": fmt(value, c.format, c.decimals, self.cfg), "Note": c.note, "Trend": None, "TrendTitle": c.trend_title}
        if c.trend_title and rows is not None:
            pts = []
            for m in self.months_for(c.tab):
                v = self.measure(c.tab, self.rows(c.tab, c.where, only_month=m), c.measure)
                pts.append({"Label": month_label(m), "Value": v or 0, "Text": fmt(v, c.format, c.decimals, self.cfg), "Hidden": False})
            out["Trend"] = pts if len(pts) > 1 else None
        return out

    def wheel(self) -> dict | None:
        w = self.cfg.wheel
        if w is None or (w.views and self.view.key not in w.views) or self.held_back(w.tab, "wheel", (w.measure,), (w.group_by,)):
            return None
        # like softpay: the wheel keeps every wedge when one is chosen, and lights the chosen one
        drill = self.drill_for(w.tab, w.group_by, "")
        own = set(drill) if drill else set()
        rows = self.rows(w.tab, [], ignore=own)
        if not rows:
            return None
        groups = sorted(self.groups(w.tab, rows, w.group_by, w.measure), key=lambda g: -g[1])[:12]
        if len(groups) < 2:
            return None                   # one wedge would be a whole circle: nothing to compare
        pts = [{"Label": k, "Value": v, "Text": fmt(v, "number", 0, self.cfg), "Drill": self.drill_for(w.tab, w.group_by, k)} for k, v in groups]
        selected = self.chosen[next(iter(drill))] if drill else ""
        return {"Title": w.title, "Note": w.note, "Points": pts, "Selected": selected}

    def chart(self, c: Chart) -> dict:
        out = {"Title": c.title, "Heading": c.heading, "Note": c.note, "Kind": c.kind, "Style": "", "Points": [],
               "Unit": c.unit, "Wide": c.wide}
        if self.tab(c.tab) is None:
            out["Note"] = f"The sheet has no tab {c.tab} yet."
            return out
        f = lambda v: fmt(v, c.format, c.decimals, self.cfg)   # noqa: E731

        if c.by_month and c.kind in ("columns", "line", "stacked"):
            months = self.months_for(c.tab)
            if not months:
                out["Note"] = (c.note + " " if c.note else "") + "This chart needs a month filter that covers tab " + c.tab + "."
            if c.kind == "stacked":
                return self._stacked(c, out, months, f)
            for m in months:
                v = self.measure(c.tab, self.rows(c.tab, c.where, only_month=m), c.measure)
                out["Points"].append({"Label": month_label(m), "Value": v or 0, "Text": f(v), "Hidden": False})
            if c.kind == "line":
                out["Kind"] = "line"
                if c.forecast and months:
                    self._add_forecast(c, out, months, f)
            return out

        rows = self.rows(c.tab, c.where) or []
        if c.kind in ("columns", "bars", "share"):
            groups = self.groups(c.tab, rows, c.group_by, c.measure)
            top = c.top or 12
            groups.sort(key=lambda g: -g[1])
            if len(groups) > top:
                out["Note"] = (c.note + " " if c.note else "") + f"The top {top} of {len(groups)} are shown."
                groups = groups[:top]
            if c.kind == "columns":            # columns read left to right in the groups' own order
                groups.sort(key=lambda g: (num(g[0]) is None, num(g[0]) or 0, g[0].lower()))
            out["Points"] = [{"Label": k, "Value": v, "Text": f(v), "Hidden": False, "Drill": self.drill_for(c.tab, c.group_by, k)}
                             for k, v in groups]
            if c.kind == "share":
                out["Kind"], out["Style"] = "bars", "share"
            return out
        if c.kind == "heat":
            return self._heat(c, out, rows)
        if c.kind == "bands":
            i = self.col(c.tab, c.column)
            values = [v for r in rows if i is not None and (v := num(r[i])) is not None]
            edges = c.bins
            for k in range(len(edges) - 1):
                lo, hi = edges[k], edges[k + 1]
                last = k == len(edges) - 2
                n = sum(1 for v in values if lo <= v < hi or (last and v == hi))
                out["Points"].append({"Label": f"{fmt(lo, c.format, 0, self.cfg)}–{fmt(hi, c.format, 0, self.cfg)}",
                                      "Value": n, "Text": str(n), "Hidden": False})
            outside = sum(1 for v in values if v < edges[0] or v > edges[-1])
            out["Kind"], out["Style"] = "columns", "bands"
            out["Tiles"] = [{"Label": "Counted", "Value": str(len(values) - outside), "Note": "in these bands"},
                            {"Label": "Outside", "Value": str(outside), "Note": "below or above"},
                            {"Label": "Blank", "Value": str(len(rows) - len(values)), "Note": "no number"}]
            return out
        if c.kind == "quality":
            total = len(rows)
            for name in c.fields:
                i = self.col(c.tab, name)
                if i is None:
                    continue
                filled = sum(1 for r in rows if cell_text(r[i]).strip().lower() not in MISSING)
                share = round(filled / total * 100) if total else 0
                out["Points"].append({"Label": name, "Value": share, "Text": f"{share}%", "Of_": total, "Hidden": False})
            out["Points"].sort(key=lambda p: p["Value"])
            out["Kind"], out["Style"] = "columns", "quality"
            return out
        return out

    def _stacked(self, c: Chart, out: dict, months: list[str], f) -> dict:
        if c.parts:
            parts = c.parts
            series = [label for label, _ in parts]
        else:
            # the biggest values of the series column over these months become parts; the rest is "Other"
            i = self.col(c.tab, c.series)
            all_rows = [r for m in months for r in (self.rows(c.tab, c.where, only_month=m) or [])]
            totals = sorted(self.groups(c.tab, all_rows, c.series, c.measure), key=lambda g: -g[1]) if i is not None else []
            keep = [k for k, _ in totals[:MAX_PARTS - 1]] if len(totals) > MAX_PARTS else [k for k, _ in totals]
            series = keep + (["Other"] if len(totals) > len(keep) else [])
        for m in months:
            rows = self.rows(c.tab, c.where, only_month=m) or []
            if c.parts:
                values = [self.measure(c.tab, rows, pm) or 0.0 for _, pm in parts]
            else:
                by = dict(self.groups(c.tab, rows, c.series, c.measure))
                values = [by.get(k, 0.0) for k in series[:len(keep)]]
                if len(series) > len(keep):
                    values.append(sum(v for k, v in by.items() if k not in keep))
            total = sum(values)
            out["Points"].append({"Label": month_label(m), "Value": total, "Text": f(total), "Hidden": False,
                                  "Parts": values, "PartTexts": [f(v) for v in values]})
        out["Series"] = series
        return out

    def _heat(self, c: Chart, out: dict, rows: list[list]) -> dict:
        ri, ci = self.col(c.tab, c.group_by), self.col(c.tab, c.columns_by)
        if ri is None or ci is None:
            return out
        across = sorted({cell_text(r[ci]).strip() or "(blank)" for r in rows})
        heat_rows = []
        for label in sorted({cell_text(r[ri]).strip() or "(blank)" for r in rows}):
            mine = [r for r in rows if (cell_text(r[ri]).strip() or "(blank)") == label]
            cells = []
            for a in across:
                part = [r for r in mine if (cell_text(r[ci]).strip() or "(blank)") == a]
                v = self.measure(c.tab, part, c.measure) or 0
                drill = {**(self.drill_for(c.tab, c.group_by, label) or {}), **(self.drill_for(c.tab, c.columns_by, a) or {})}
                cells.append({"Value": round(v, 2), "Drill": drill or None})
            heat_rows.append({"Label": label, "Cells": cells})
        out["Kind"], out["HeatRows"], out["HeatColumns"] = "heat", heat_rows, across
        many = c.unit or "groups"                     # the word for the tiles in a block, e.g. "departments"
        out["AcrossMany"], out["AcrossOne"] = many, singular(many)
        out["Points"] = [{"Label": "", "Value": 0}]           # the board draws from HeatRows
        return out

    def table(self, c: Chart, key: str) -> dict:
        rows = self.rows(c.tab, c.where)
        out = {"Title": c.title, "Columns": [], "Rows": [], "Numeric": [], "EmpIds": [], "Note": c.note,
               "Key": key, "Confidential": [], "CanUnlock": False}
        if rows is None:
            out["Note"] = f"The sheet has no tab {c.tab} yet."
            return out
        secret = self.viewer.secrets.get(c.tab.lower(), set())
        rules = {name: self.access.column_rule(self.viewer.roles, c.tab, name) if not self.viewer.admin else "allow" for name in c.fields}
        idx = [(name, i) for name in c.fields if rules[name] != "deny" and (i := self.col(c.tab, name)) is not None]
        locked = {name for name, _ in idx if name.lower() in secret}
        unlocked = bool(locked) and self.viewer.reveal == key and self.may_unlock() and self.viewer.decrypt is not None
        out["Confidential"] = [n for n, _ in idx if n in locked]
        out["CanUnlock"] = bool(locked) and self.may_unlock()
        if locked and not self.may_unlock() and self.access.requests:
            self.needs["confidential"] = "Confidential details"
        if c.sort and (si := self.col(c.tab, c.sort)) is not None:
            rows = sorted(rows, key=lambda r: (num(r[si]) is None, -(num(r[si]) or 0), cell_text(r[si])))
        shown = rows[:c.top or 50]
        out["Columns"] = [n for n, _ in idx]
        def show(name, v, row):
            if name in locked:
                if not unlocked or text(v) == "":
                    return LOCKED if text(v) else ""
                plain = self.viewer.decrypt(c.tab, name, row)
                return "Cannot be read" if plain is None else plain
            if rules[name] == "mask":
                return mask(cell_text(v))
            kind = c.formats.get(name)
            n = num(v) if kind else None
            if n is None:
                return cell_text(v)
            return fmt(n, kind, 0 if kind == "number" and n.is_integer() else 2, self.cfg)
        out["Rows"] = [[show(name, r[i], r) for name, i in idx] for r in shown]
        out["Numeric"] = [k for k, (name, i) in enumerate(idx) if shown and name not in locked and rules[name] != "mask"
                          and all(num(r[i]) is not None for r in shown if text(r[i]) != "")]
        if len(rows) > len(shown):
            out["Note"] = (c.note + " " if c.note else "") + f"The first {len(shown)} of {len(rows)} rows are shown."
        return out


def _condition(i: int, c: Condition):
    op, want = c.op, c.value
    if op == "empty":
        return lambda r: cell_text(r[i]).strip() == ""
    if op == "not empty":
        return lambda r: cell_text(r[i]).strip() != ""
    if op in ("in", "not in"):
        values = {str(v) for v in (want if isinstance(want, list) else [want])}
        return (lambda r: cell_text(r[i]).strip() in values) if op == "in" else (lambda r: cell_text(r[i]).strip() not in values)
    w_num = num(want)
    if op in (">", ">=", "<", "<="):
        cmp = {">": lambda a: a > w_num, ">=": lambda a: a >= w_num, "<": lambda a: a < w_num, "<=": lambda a: a <= w_num}[op]
        return lambda r: (v := num(r[i])) is not None and w_num is not None and cmp(v)
    def equal(r):
        v = num(r[i])
        return (v == w_num) if (v is not None and w_num is not None) else cell_text(r[i]).strip() == str(want)
    return equal if op == "=" else (lambda r: not equal(r))
