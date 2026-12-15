"""Reads and checks config/dashboard.json: the views (tabs), filters, cards and charts of the dashboard.

Everything is described by tab and column of the Google Sheet. Problems are reported as sentences that name the
entry, so a mistake in the file is easy to find. Columns that datasets.json marks "secret" can never be used."""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

CHART_KINDS = ("columns", "line", "bars", "share", "stacked", "heat", "bands", "quality", "table", "insights")
INSIGHT_PARTS = ("growth", "promote", "pairs", "renewals", "staffing")
MEASURES = ("count", "sum", "avg", "min", "max", "distinct")
FORMATS = ("number", "money", "percent")
OPS = ("=", "!=", ">", ">=", "<", "<=", "in", "not in", "empty", "not empty")


class DashboardConfigError(ValueError):
    pass


@dataclass
class Measure:
    kind: str = "count"          # count | sum | avg | min | max | distinct
    column: str = ""             # not used by count

    @property
    def label(self) -> str:
        return "Rows" if self.kind == "count" else f"{self.kind} of {self.column}"


@dataclass
class Condition:
    column: str
    op: str
    value: object = None


@dataclass
class Filter:
    id: str
    label: str
    type: str                    # value | month
    columns: dict[str, str]      # tab -> column ("*" = any tab with this column)
    default: str = ""            # month filters: "latest" or "" (all)

    def column_for(self, tab: str, header: list[str]) -> str | None:
        col = self.columns.get(tab.lower(), self.columns.get("*"))
        return col if col and col in header else None


@dataclass
class Card:
    label: str
    tab: str
    measure: Measure
    where: list[Condition] = field(default_factory=list)
    note: str = ""
    format: str = "number"
    decimals: int = 0
    trend_title: str = ""        # set = the card shows a monthly trend (needs a month filter on its tab)
    roles: set[str] = field(default_factory=set)


@dataclass
class Chart:
    title: str
    kind: str
    tab: str
    measure: Measure
    group_by: str = ""           # bars, share, columns (by group), heat rows
    by_month: bool = False       # columns / line / stacked: one point per month
    columns_by: str = ""         # heat: the column across
    series: str = ""             # stacked: a column whose values are the parts
    parts: list[tuple[str, Measure]] = field(default_factory=list)   # stacked: named measures as parts
    bins: list[float] = field(default_factory=list)                  # bands: the band edges
    column: str = ""                                                 # bands: the numeric column put into bands
    fields: list[str] = field(default_factory=list)                  # quality / table columns
    formats: dict[str, str] = field(default_factory=dict)            # table: column -> number | money | percent
    where: list[Condition] = field(default_factory=list)
    heading: str = ""
    note: str = ""
    format: str = "number"
    decimals: int = 0
    top: int = 0                 # 0 = the kind's default (12 groups, 50 table rows)
    sort: str = ""               # table: column to sort by (descending)
    unit: str = ""               # share ring: word under the total, e.g. "customers"
    wide: bool = False
    roles: set[str] = field(default_factory=set)
    forecast: int = 0            # line: extra months to project (0 = none, at most 6)
    show: list[str] = field(default_factory=list)   # insights: which tables (growth, promote, pairs, renewals, staffing)


@dataclass
class View:
    key: str
    name: str
    cards: list[Card] = field(default_factory=list)
    charts: list[Chart] = field(default_factory=list)
    roles: set[str] = field(default_factory=set)       # empty = every signed-in user


@dataclass
class Wheel:
    title: str
    tab: str
    group_by: str
    measure: Measure
    note: str = ""
    views: set[str] = field(default_factory=set)       # empty = every view


@dataclass
class Point:
    """One part of a winner's score: weight x the share of that person's rows (in the month) that pass `where`."""
    label: str
    weight: float
    where: list[Condition]
    reason: str = ""             # e.g. "Present {good} of {total} days"


@dataclass
class TopList:
    """"Top 3 of the month" cards (softpay's Employee of the Month): everyone in `tab` is scored from their rows."""
    kind: str                    # card title, e.g. "Employee of the Month"
    tab: str
    subject: str                 # column that identifies the person
    name: str
    code: str = ""
    department: str = ""
    designation: str = ""
    photo: str = ""              # address with {code}, e.g. "/EmpPhotos/{code}.jpg"
    points: list[Point] = field(default_factory=list)
    where: list[Condition] = field(default_factory=list)   # rows that count at all (leave people out with "not in")
    limit: int = 3
    min_people: int = 5
    views: set[str] = field(default_factory=set)           # empty = every view
    rank_by: "Measure | None" = None   # set: rank the subjects (e.g. sevas) by this measure in the month instead of scoring people
    item: bool = False                 # subjectKind "item": the subject is a thing (a seva), not a person


LEVELS = ("named", "totals", "none")
COLUMN_RULES = ("allow", "mask", "deny")


@dataclass
class Access:
    """Who may see what (the "access" section). Admin roles from settings.toml always see everything ("named").

    level per tab: named = everything, including tables with names; totals = figures only, with the privacy guard on
    the tabs listed in subjects (no tables, bands, min or max); none = nothing from that tab."""
    min_group: int = 3
    subjects: dict[str, str] = field(default_factory=dict)            # tab -> column naming the person, e.g. EMPID
    dimensions: dict[str, set[str]] = field(default_factory=dict)     # tab -> the only columns a totals viewer may slice it by
    levels: dict[str, dict[str, str]] = field(default_factory=dict)   # ROLE -> {tab or "*": level}
    default_level: str = "totals"                                     # for roles not listed
    columns: dict[str, dict[str, dict[str, str]]] = field(default_factory=dict)   # tab -> column -> {ROLE or "default": rule}
    confidential_roles: set[str] = field(default_factory=set)        # may unlock secret columns with their PIN
    confidential_seconds: int = 120
    approvers: set[str] = field(default_factory=set)                 # decide access requests (admins always may)
    requests: bool = True                                            # users may ask for more access

    def level_for(self, roles: set[str], tab: str) -> str:
        order = {"none": 0, "totals": 1, "named": 2}
        best = None
        for role in roles:
            rules = self.levels.get(role)
            if rules is None:
                continue
            lvl = rules.get(tab.lower(), rules.get("*"))
            if lvl and (best is None or order[lvl] > order[best]):
                best = lvl
        return best or self.default_level

    def column_rule(self, roles: set[str], tab: str, column: str) -> str:
        rules = self.columns.get(tab.lower(), {}).get(column.lower())
        if not rules:
            return "allow"
        order = {"deny": 0, "mask": 1, "allow": 2}
        found = [rules[r] for r in roles if r in rules]
        return max(found, key=order.get) if found else rules.get("DEFAULT", "allow")


@dataclass
class Insights:
    """Where the management insights find their columns (the "insights" section)."""
    tab: str
    date: str
    item: str
    amount: str
    person: str
    group: str = ""
    name: str = ""
    phone: str = ""
    calendar_tab: str = ""
    calendar_date: str = ""
    min_support: int = 5
    fy_start_month: int = 4


@dataclass
class DashboardConfig:
    title: str = "Analytical Dashboard"
    subtitle: str = ""
    cache_minutes: int = 10
    currency: str = "₹"
    number_style: str = "indian"                        # indian (1,23,456 / L / Cr) | international (123,456 / K / M / B)
    filters: list[Filter] = field(default_factory=list)
    views: list[View] = field(default_factory=list)
    wheel: Wheel | None = None
    top: list[TopList] = field(default_factory=list)
    insights: Insights | None = None
    access: Access = field(default_factory=Access)


# ------------------------------------------------------------ parsing

def _roles(d: dict) -> set[str]:
    return {str(r).upper() for r in d.get("roles", [])}


def _measure(raw, where: str) -> Measure:
    if raw in (None, "count"):
        return Measure("count")
    if isinstance(raw, dict) and len(raw) == 1:
        kind, column = next(iter(raw.items()))
        if kind in MEASURES and kind != "count" and isinstance(column, str) and column:
            return Measure(kind, column)
    raise DashboardConfigError(f"{where}: measure must be \"count\" or one of "
                               f"{{\"sum\": col}}, {{\"avg\": col}}, {{\"min\": col}}, {{\"max\": col}}, {{\"distinct\": col}}.")


def _where(raw, where: str) -> list[Condition]:
    out = []
    for c in raw or []:
        op = str(c.get("op", "="))
        if op not in OPS or not c.get("column"):
            raise DashboardConfigError(f"{where}: each \"where\" needs a column and an op ({', '.join(OPS)}).")
        out.append(Condition(str(c["column"]), op, c.get("value")))
    return out


def _format(d: dict, where: str) -> tuple[str, int]:
    fmt = str(d.get("format", "number"))
    if fmt not in FORMATS:
        raise DashboardConfigError(f"{where}: format must be one of {', '.join(FORMATS)}.")
    return fmt, int(d.get("decimals", 0))


def parse(raw: dict) -> DashboardConfig:
    cfg = DashboardConfig(title=str(raw.get("title", "Analytical Dashboard")), subtitle=str(raw.get("subtitle", "")),
                          cache_minutes=max(0, int(raw.get("cacheMinutes", 10))), currency=str(raw.get("currency", "₹")),
                          number_style="international" if raw.get("numberStyle") == "international" else "indian")
    ids: set[str] = set()
    for i, f in enumerate(raw.get("filters", []), 1):
        where = f"filters #{i}"
        fid = str(f.get("id", "")).strip()
        if not fid.isidentifier() or fid in ids:
            raise DashboardConfigError(f"{where}: id must be a unique simple name.")
        ids.add(fid)
        ftype = str(f.get("type", "value"))
        if ftype not in ("value", "month"):
            raise DashboardConfigError(f"{where}: type must be \"value\" or \"month\".")
        if isinstance(f.get("columns"), dict):
            columns = {str(t).lower(): str(c) for t, c in f["columns"].items()}
        elif f.get("column"):
            columns = {"*": str(f["column"])}
        else:
            raise DashboardConfigError(f"{where}: give \"column\" (same name in every tab) or \"columns\" ({{tab: column}}).")
        cfg.filters.append(Filter(fid, str(f.get("label", fid)), ftype, columns,
                                  "latest" if f.get("default") == "latest" else ""))
    if sum(1 for f in cfg.filters if f.type == "month") > 1:
        raise DashboardConfigError("filters: only one month filter is allowed.")

    keys: set[str] = set()
    for vi, v in enumerate(raw.get("views", []), 1):
        vwhere = f"views #{vi}"
        key = str(v.get("key", "")).strip()
        if not key.isidentifier() or key in keys:
            raise DashboardConfigError(f"{vwhere}: key must be a unique simple name.")
        keys.add(key)
        view = View(key, str(v.get("name", key)), roles=_roles(v))
        for ci, c in enumerate(v.get("cards", []), 1):
            where = f"{vwhere} ({key}) card #{ci}"
            if not c.get("tab") or not c.get("label"):
                raise DashboardConfigError(f"{where}: needs \"label\" and \"tab\".")
            fmt, dec = _format(c, where)
            view.cards.append(Card(str(c["label"]), str(c["tab"]), _measure(c.get("measure"), where), _where(c.get("where"), where),
                                   str(c.get("note", "")), fmt, dec, str(c.get("trend", "")), _roles(c)))
        for ci, c in enumerate(v.get("charts", []), 1):
            where = f"{vwhere} ({key}) chart #{ci}"
            kind = str(c.get("kind", ""))
            if kind not in CHART_KINDS:
                raise DashboardConfigError(f"{where}: kind must be one of {', '.join(CHART_KINDS)}.")
            if not c.get("tab") or not c.get("title"):
                raise DashboardConfigError(f"{where}: needs \"title\" and \"tab\".")
            fmt, dec = _format(c, where)
            ch = Chart(str(c["title"]), kind, str(c["tab"]), _measure(c.get("measure"), where),
                       group_by=str(c.get("groupBy", "")), by_month=bool(c.get("byMonth", kind in ("line", "stacked"))),
                       columns_by=str(c.get("across", "")), series=str(c.get("series", "")),
                       parts=[(str(p["label"]), _measure({k: v for k, v in p.items() if k != "label"} or "count", where))
                              for p in c.get("parts", [])],
                       bins=[float(b) for b in c.get("bins", [])], column=str(c.get("column", "")), fields=[str(x) for x in c.get("fields", [])],
                       formats={str(k): str(v) for k, v in c.get("formats", {}).items() if v in FORMATS},
                       where=_where(c.get("where"), where), heading=str(c.get("heading", "")), note=str(c.get("note", "")),
                       format=fmt, decimals=dec, top=max(0, int(c.get("top", 0))), sort=str(c.get("sort", "")),
                       unit=str(c.get("unit", "")), wide=bool(c.get("wide", False)), roles=_roles(c),
                       forecast=max(0, min(6, int(c.get("forecast", 0)))), show=[str(x) for x in c.get("show", [])])
            _check_chart(ch, where)
            view.charts.append(ch)
        cfg.views.append(view)
    if not cfg.views:
        raise DashboardConfigError("views: at least one view is needed.")

    if raw.get("wheel"):
        w = raw["wheel"]
        if not w.get("tab") or not w.get("groupBy"):
            raise DashboardConfigError("wheel: needs \"tab\" and \"groupBy\".")
        cfg.wheel = Wheel(str(w.get("title", "")), str(w["tab"]), str(w["groupBy"]), _measure(w.get("measure"), "wheel"),
                          str(w.get("note", "")), {str(x) for x in w.get("views", [])})
    for ti, t in enumerate(raw.get("top", []), 1):
        where = f"top #{ti}"
        item = str(t.get("subjectKind", "person")) == "item"
        if item and not t.get("name"):
            t = dict(t, name=t.get("subject"))
        for need in ("kind", "tab", "subject", "name"):
            if not t.get(need):
                raise DashboardConfigError(f'{where}: needs "{need}".')
        if item and not t.get("rankBy"):
            raise DashboardConfigError(f'{where}: a subjectKind "item" list needs "rankBy" (count or a measure such as {{"sum": "Amount"}}).')
        pts = []
        for pi, p in enumerate(t.get("points", []), 1):
            if not p.get("label") or float(p.get("weight", 0)) <= 0 or not p.get("where"):
                raise DashboardConfigError(f'{where} point #{pi}: needs a "label", a "weight" above 0 and a "where" test.')
            pts.append(Point(str(p["label"]), float(p["weight"]), _where(p["where"], f"{where} point #{pi}"), str(p.get("reason", ""))))
        if not pts and not item:
            raise DashboardConfigError(f'{where}: needs at least one entry in "points".')
        photo = str(t.get("photo", ""))
        if photo and not (photo.startswith("/") and ".." not in photo and "//" not in photo):
            raise DashboardConfigError(f"{where}: photo must be an address on this site starting with / (use {{code}} for the person).")
        cfg.top.append(TopList(str(t["kind"]), str(t["tab"]), str(t["subject"]), str(t["name"]), str(t.get("code", "")),
                               str(t.get("department", "")), str(t.get("designation", "")), photo, pts, _where(t.get("where"), where),
                               min(3, max(1, int(t.get("limit", 3)))), max(1, int(t.get("minPeople", 3 if item else 5))),
                               {str(x) for x in t.get("views", [])},
                               _measure(t["rankBy"], where) if item else None, item))
    if raw.get("insights"):
        i = raw["insights"]
        for need in ("tab", "date", "item", "amount", "person"):
            if not i.get(need):
                raise DashboardConfigError(f'insights: needs "{need}".')
        cfg.insights = Insights(str(i["tab"]), str(i["date"]), str(i["item"]), str(i["amount"]), str(i["person"]),
                                str(i.get("group", "")), str(i.get("name", "")), str(i.get("phone", "")),
                                str(i.get("calendarTab", "")), str(i.get("calendarDate", "")),
                                max(2, int(i.get("minSupport", 5))), min(12, max(1, int(i.get("fyStartMonth", 4)))))
    cfg.access = _access(raw.get("access", {}))
    return cfg


def _access(a: dict) -> Access:
    where = "access"
    acc = Access(min_group=max(2, int(a.get("minGroup", 3))),
                 subjects={str(t).lower(): str(c) for t, c in a.get("subjects", {}).items()},
                 dimensions={str(t).lower(): {str(c) for c in cols} for t, cols in a.get("dimensions", {}).items()},
                 default_level=str(a.get("defaultLevel", "totals")),
                 confidential_roles={str(r).upper() for r in a.get("confidential", {}).get("roles", [])},
                 confidential_seconds=max(30, min(900, int(a.get("confidential", {}).get("seconds", 120)))),
                 approvers={str(r).upper() for r in a.get("approvers", [])},
                 requests=bool(a.get("requests", True)))
    if acc.default_level not in LEVELS:
        raise DashboardConfigError(f"{where}: defaultLevel must be one of {', '.join(LEVELS)}.")
    for role, rules in a.get("levels", {}).items():
        if not isinstance(rules, dict) or any(v not in LEVELS for v in rules.values()):
            raise DashboardConfigError(f"{where}: levels.{role} must map tabs (or \"*\") to {', '.join(LEVELS)}.")
        acc.levels[str(role).upper()] = {str(t).lower(): str(v) for t, v in rules.items()}
    for tab, cols in a.get("columns", {}).items():
        for col, rules in cols.items():
            if not isinstance(rules, dict) or any(v not in COLUMN_RULES for v in rules.values()):
                raise DashboardConfigError(f"{where}: columns.{tab}.{col} must map roles (or \"default\") to {', '.join(COLUMN_RULES)}.")
            acc.columns.setdefault(str(tab).lower(), {})[str(col).lower()] = {str(r).upper(): str(v) for r, v in rules.items()}
    return acc


def _check_chart(c: Chart, where: str) -> None:
    need = {"bars": "group_by", "share": "group_by", "heat": "group_by"}
    if c.kind in need and not c.group_by:
        raise DashboardConfigError(f"{where}: a {c.kind} chart needs \"groupBy\".")
    if c.kind == "heat" and not c.columns_by:
        raise DashboardConfigError(f"{where}: a heat chart needs \"across\" (the column across the board).")
    if c.kind in ("columns",) and not (c.by_month or c.group_by):
        raise DashboardConfigError(f"{where}: a columns chart needs \"byMonth\": true or \"groupBy\".")
    if c.kind == "stacked" and not (c.series or c.parts):
        raise DashboardConfigError(f"{where}: a stacked chart needs \"series\" (a column) or \"parts\" (named measures).")
    if c.kind == "bands" and (len(c.bins) < 2 or not c.column or sorted(c.bins) != c.bins):
        raise DashboardConfigError(f"{where}: a bands chart needs \"column\" and \"bins\" (at least 2 edges, smallest first).")
    if c.kind == "insights" and (not c.show or any(x not in INSIGHT_PARTS for x in c.show)):
        raise DashboardConfigError(f"{where}: an insights chart needs \"show\", a list of: {', '.join(INSIGHT_PARTS)}.")
    if c.forecast and c.kind != "line":
        raise DashboardConfigError(f"{where}: \"forecast\" only works on a line chart.")
    if c.kind in ("quality", "table") and not c.fields:
        raise DashboardConfigError(f"{where}: a {c.kind} chart needs \"fields\" (the columns).")


def used_columns(cfg: DashboardConfig, tables_may_hold_secrets: bool = False) -> dict[str, set[str]]:
    """tab -> every column the dashboard reads (to refuse secret ones). With tables_may_hold_secrets, the fields of
    table charts are left out: a secret column may be listed there, and is shown locked until a PIN unlocks it."""
    out: dict[str, set[str]] = {}

    def use(tab, *cols):
        out.setdefault(tab.lower(), set()).update(c.lower() for c in cols if c)

    def use_where(tab, conds):
        use(tab, *[c.column for c in conds])
    for v in cfg.views:
        for c in v.cards:
            use(c.tab, c.measure.column)
            use_where(c.tab, c.where)
        for c in v.charts:
            use(c.tab, c.measure.column, c.group_by, c.columns_by, c.series, c.column, *[m.column for _, m in c.parts])
            if c.kind != "table" or not tables_may_hold_secrets:
                use(c.tab, *c.fields)
            use_where(c.tab, c.where)
    if cfg.wheel:
        use(cfg.wheel.tab, cfg.wheel.group_by, cfg.wheel.measure.column)
    if cfg.insights:
        i = cfg.insights
        use(i.tab, i.date, i.item, i.amount, i.person, i.group, i.name, i.phone)
        if i.calendar_tab:
            use(i.calendar_tab, i.calendar_date)
    for t in cfg.top:
        use(t.tab, t.subject, t.name, t.code, t.department, t.designation)
        if t.rank_by:
            use(t.tab, t.rank_by.column)
        use_where(t.tab, t.where)
        for p in t.points:
            use_where(t.tab, p.where)
    return out


def used_tabs(cfg: DashboardConfig) -> list[str]:
    tabs = {c.tab for v in cfg.views for c in v.cards + v.charts}
    if cfg.wheel:
        tabs.add(cfg.wheel.tab)
    tabs.update(t.tab for t in cfg.top)
    if cfg.insights:
        tabs.add(cfg.insights.tab)
        if cfg.insights.calendar_tab:
            tabs.add(cfg.insights.calendar_tab)
    return sorted(tabs)


def load(file: Path, secret_columns: dict[str, list[str]]) -> DashboardConfig:
    try:
        raw = json.loads(file.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise DashboardConfigError(f"{file.name} is missing: copy config/dashboard.example.json and fill it in.") from None
    except ValueError as e:
        raise DashboardConfigError(f"{file.name} is not valid JSON: {e}") from None
    cfg = parse(raw)
    secrets = {t.lower(): {c.lower() for c in cols} for t, cols in secret_columns.items()}
    for tab, cols in used_columns(cfg, tables_may_hold_secrets=True).items():
        bad = cols & secrets.get(tab, set())
        if bad:
            raise DashboardConfigError(f"dashboard.json uses encrypted (secret) columns of {tab}: {', '.join(sorted(bad))}. "
                                       "Secret columns may only be listed in a table's fields, where they stay locked "
                                       "until an allowed user unlocks them with their PIN.")
    return cfg
