"""Management insights learned from the sheet's own history (never from SQL): revenue forecast, the most popular items,
sevas worth promoting, items devotees book together, devotees due for a renewal call, and the busiest days ahead.

Plain Python, no extra packages: a temple's data is small, and every number can be explained on the page.

  * forecast        damped-trend exponential smoothing (Holt); alpha and beta are fitted by trying a grid and keeping
                    the pair with the smallest one-step error; the range is +-1.28 x the typical error (about 80%).
  * back-test       the same method is run on the history without its last 3 months and compared with what happened.
  * promote         an item whose bookings rose in the same month last year (needs a year of history), or else one whose
                    last 2 months beat the 2 before.
  * pairs           devotees who booked A also booked B: support (devotees), confidence and lift; only pairs seen for at
                    least `minSupport` different devotees are kept, so no single person can be read from them.
  * renewals        named viewers only: booked this month last year, nothing since.

`train()` builds the stored model; the dashboard reads it. It is rebuilt when a transfer brings new data or an admin
presses Refresh/Retrain.
"""
from __future__ import annotations

import datetime as dt
import itertools
import math
import statistics
from dataclasses import dataclass


# ------------------------------------------------------------ small helpers

def month_key(value: str) -> str:
    """'2026-11-05' -> '2026-11' (the sheet writes dates as yyyy-mm-dd)."""
    v = (value or "").strip()
    return v[:7] if len(v) >= 7 and v[4] == "-" and v[:4].isdigit() and v[5:7].isdigit() else ""


def add_months(m: str, n: int) -> str:
    y, mo = int(m[:4]), int(m[5:7])
    t = y * 12 + (mo - 1) + n
    return f"{t // 12:04d}-{t % 12 + 1:02d}"


def months_between(a: str, b: str) -> int:
    return (int(b[:4]) - int(a[:4])) * 12 + int(b[5:7]) - int(a[5:7])


def pct_change(now: float, before: float) -> float | None:
    return None if not before else (now - before) / before * 100


def to_num(v) -> float | None:
    try:
        return float(str(v).replace(",", "").strip())
    except ValueError:
        return None


# ------------------------------------------------------------ forecast

@dataclass
class Forecast:
    values: list[float]
    low: list[float]
    high: list[float]
    error: float                 # typical one-step error (same unit as the series)


def _holt(series: list[float], alpha: float, beta: float, phi: float) -> tuple[float, float, float]:
    """Run damped Holt over the series: returns (level, trend, sum of squared one-step errors)."""
    level, trend, sse = series[0], (series[1] - series[0]) if len(series) > 1 else 0.0, 0.0
    for y in series[1:]:
        pred = level + phi * trend
        sse += (y - pred) ** 2
        new_level = alpha * y + (1 - alpha) * pred
        trend = beta * (new_level - level) + (1 - beta) * phi * trend
        level = new_level
    return level, trend, sse


def forecast(series: list[float], steps: int, phi: float = 0.9) -> Forecast | None:
    """Next `steps` values after the series, with a likely range. Needs at least 4 points."""
    if len(series) < 4 or steps < 1:
        return None
    best = None
    for alpha in (0.2, 0.4, 0.6, 0.8):
        for beta in (0.1, 0.3, 0.5):
            level, trend, sse = _holt(series, alpha, beta, phi)
            if best is None or sse < best[0]:
                best = (sse, level, trend)
    sse, level, trend = best
    err = math.sqrt(sse / (len(series) - 1))
    out, low, high = [], [], []
    damp = 0.0
    for h in range(1, steps + 1):
        damp += phi ** h
        v = max(0.0, level + damp * trend)
        spread = 1.28 * err * math.sqrt(h)
        out.append(v)
        low.append(max(0.0, v - spread))
        high.append(v + spread)
    return Forecast(out, low, high, err)


def backtest(series: list[float], hold: int = 3) -> dict | None:
    """Predict the last `hold` months from the months before them; the average miss in percent (MAPE)."""
    if len(series) < hold + 5:
        return None
    f = forecast(series[:-hold], hold)
    if f is None:
        return None
    actual = series[-hold:]
    misses = [abs(p - a) / a * 100 for p, a in zip(f.values, actual) if a]
    return {"months": hold, "mape": round(statistics.mean(misses), 1)} if misses else None


# ------------------------------------------------------------ the stored model

def train(rows: list[dict], cfg, calendar: list[dict] | None = None) -> dict:
    """rows: the main tab as dicts (column -> text). cfg: the dashboard's `insights` block (see dashboard_config.Insights)."""
    monthly: dict[str, list[float]] = {}                     # month -> [bookings, amount]
    items: dict[str, dict[str, float]] = {}                  # item -> month -> bookings
    item_amount: dict[str, dict[str, float]] = {}            # item -> month -> amount
    item_group: dict[str, str] = {}
    by_person: dict[str, set[str]] = {}
    weekday_days: dict[str, dict[str, int]] = {}             # weekday -> date -> bookings
    for r in rows:
        m = month_key(r.get(cfg.date, ""))
        if not m:
            continue
        amount = to_num(r.get(cfg.amount, "")) or 0.0
        cell = monthly.setdefault(m, [0.0, 0.0])
        cell[0] += 1
        cell[1] += amount
        item = (r.get(cfg.item, "") or "").strip()
        if item:
            items.setdefault(item, {})
            items[item][m] = items[item].get(m, 0) + 1
            item_amount.setdefault(item, {})
            item_amount[item][m] = item_amount[item].get(m, 0) + amount
            if cfg.group and r.get(cfg.group, "").strip():
                item_group.setdefault(item, r[cfg.group].strip())
            who = (r.get(cfg.person, "") or "").strip()
            if who:
                by_person.setdefault(who, set()).add(item)
    # pairs: devotees who booked A also booked B
    n_people = len(by_person)
    item_people: dict[str, int] = {}
    for its in by_person.values():
        for i in its:
            item_people[i] = item_people.get(i, 0) + 1
    pair_count: dict[tuple[str, str], int] = {}
    for its in by_person.values():
        for a, b in itertools.combinations(sorted(its), 2):
            pair_count[(a, b)] = pair_count.get((a, b), 0) + 1
    pairs = []
    for (a, b), n in pair_count.items():
        if n < cfg.min_support or not n_people:
            continue
        for first, second in ((a, b), (b, a)):
            conf = n / item_people[first]
            lift = conf / (item_people[second] / n_people)
            pairs.append({"a": first, "b": second, "support": n, "confidence": round(conf * 100), "lift": round(lift, 1)})
    pairs.sort(key=lambda p: (-p["lift"], -p["support"], p["a"]))
    # how busy each weekday is, from the calendar tab (seva days) when there is one
    weekday_avg: dict[str, float] = {}
    for r in calendar or []:
        d = (r.get(cfg.calendar_date, "") or "").strip()[:10]
        try:
            day = dt.date.fromisoformat(d)
        except ValueError:
            continue
        weekday_days.setdefault(day.strftime("%A"), {})
        weekday_days[day.strftime("%A")][d] = weekday_days[day.strftime("%A")].get(d, 0) + 1
    for w, days in weekday_days.items():
        weekday_avg[w] = round(sum(days.values()) / len(days), 1)
    months = sorted(monthly)
    series = [monthly[m][1] for m in months]
    return {
        "trained_at": dt.datetime.now().isoformat(timespec="seconds"),
        "rows": len(rows), "first_month": months[0] if months else "", "last_month": months[-1] if months else "",
        "monthly": {m: monthly[m] for m in months},
        "items": {i: {"group": item_group.get(i, ""), "bookings": items[i], "amount": item_amount.get(i, {})} for i in items},
        "pairs": pairs[:40], "people": n_people, "weekday_avg": weekday_avg,
        "backtest": backtest(series), "min_support": cfg.min_support,
    }


# ------------------------------------------------------------ what the model says

def revenue_series(model: dict, upto: str = "", last: int = 24) -> tuple[list[str], list[float], list[float]]:
    months = [m for m in model["monthly"] if not upto or m <= upto][-last:]
    return months, [model["monthly"][m][1] for m in months], [model["monthly"][m][0] for m in months]


def growth(model: dict, month: str, fy_start: int = 4) -> list[dict]:
    """Rows for the 'Revenue growth' table, anchored at `month`: vs last month, vs the same month last year, and the
    financial year so far against the same stretch of last year."""
    mo = model["monthly"]
    cur_amt = mo.get(month, [0, 0.0])[1]
    cur_n = mo.get(month, [0, 0.0])[0]
    rows = []

    def row(label: str, now_amt: float, before_amt: float | None, now_n: float, before_n: float | None, basis: str):
        rows.append({"label": label, "now": now_amt, "before": before_amt, "change": pct_change(now_amt, before_amt) if before_amt else None,
                     "now_n": now_n, "before_n": before_n, "basis": basis})
    prev = add_months(month, -1)
    row("This month vs last month", cur_amt, mo[prev][1] if prev in mo else None, cur_n, mo[prev][0] if prev in mo else None, prev)
    yoy = add_months(month, -12)
    row("This month vs same month last year", cur_amt, mo[yoy][1] if yoy in mo else None, cur_n, mo[yoy][0] if yoy in mo else None, yoy)
    y, mm = int(month[:4]), int(month[5:7])
    fy_year = y if mm >= fy_start else y - 1
    start = f"{fy_year:04d}-{fy_start:02d}"
    span = months_between(start, month)
    this_fy = [m for m in (add_months(start, k) for k in range(span + 1)) if m in mo]
    last_fy = [m for m in (add_months(add_months(start, -12), k) for k in range(span + 1)) if m in mo]
    now_amt = sum(mo[m][1] for m in this_fy)
    now_n = sum(mo[m][0] for m in this_fy)
    before_amt = sum(mo[m][1] for m in last_fy) if last_fy else None
    row("Financial year so far vs last year", now_amt, before_amt, now_n, sum(mo[m][0] for m in last_fy) if last_fy else None,
        add_months(start, -12))
    return rows


def popular(model: dict, month: str, limit: int = 3, by: str = "bookings") -> list[dict]:
    """The `limit` most booked items in `month`, each with how it moved against last month and the same month last year."""
    out = []
    for item, d in model["items"].items():
        now = d[by].get(month, 0)
        if not now:
            continue
        prev = d[by].get(add_months(month, -1), 0)
        yoy = d[by].get(add_months(month, -12), 0)
        out.append({"item": item, "group": d["group"], "bookings": d["bookings"].get(month, 0), "amount": d["amount"].get(month, 0.0),
                    "vs_prev": pct_change(now, prev) if prev else None, "vs_year": pct_change(now, yoy) if yoy else None, "value": now})
    out.sort(key=lambda x: (-x["value"], x["item"]))
    return out[:limit]


def promote(model: dict, month: str, limit: int = 8) -> list[dict]:
    """Items to push in the month after `month`: same-month-last-year strength when there is a year of history, else momentum."""
    nxt = add_months(month, 1)
    last_year = add_months(nxt, -12)
    out = []
    for item, d in model["items"].items():
        b = d["bookings"]
        if not b:
            continue
        typical = sum(b.values()) / max(1, len(b))
        recent_pair = sum(b.get(add_months(month, -k), 0) for k in (0, 1))
        fading = recent_pair < typical            # the last 2 months are under one usual month: it has faded since last year
        if last_year in b and b[last_year] > typical * 1.15 and not fading:
            out.append({"item": item, "group": d["group"], "score": b[last_year] / typical,
                        "why": f"{int(b[last_year])} bookings in {last_year} against about {typical:.0f} in a usual month"})
            continue
        recent = sum(b.get(add_months(month, -k), 0) for k in (0, 1))
        before = sum(b.get(add_months(month, -k), 0) for k in (2, 3))
        if before and recent > before * 1.2 and recent >= 4:
            out.append({"item": item, "group": d["group"], "score": recent / before,
                        "why": f"{int(recent)} bookings in the last 2 months, up from {int(before)} in the 2 before"})
    out.sort(key=lambda x: (-x["score"], x["item"]))
    return out[:limit]


def renewals(rows: list[dict], cfg, month: str, limit: int = 40) -> list[dict]:
    """Devotees who booked in `month` a year ago and have booked nothing since. For named viewers only."""
    last_year = add_months(month, -12)
    since = add_months(last_year, 1)
    last_seen: dict[str, str] = {}
    booked: dict[str, dict] = {}
    for r in rows:
        m, who = month_key(r.get(cfg.date, "")), (r.get(cfg.person, "") or "").strip()
        if not m or not who:
            continue
        if m > last_seen.get(who, ""):
            last_seen[who] = m
        if m == last_year:
            booked.setdefault(who, {"name": r.get(cfg.name, ""), "phone": r.get(cfg.phone, ""), "item": r.get(cfg.item, ""),
                                    "date": r.get(cfg.date, "")[:10]})
    out = [dict(v, who=who) for who, v in booked.items() if last_seen.get(who, "") < since]
    out.sort(key=lambda v: (v["date"], v["name"]))
    return out[:limit]


def staffing(model: dict, calendar: list[dict], cfg, today: dt.date, days: int = 28, limit: int = 10) -> list[dict]:
    """The busiest days in the next `days` days: seva days already booked, with what that weekday usually has."""
    per_day: dict[str, int] = {}
    for r in calendar:
        d = (r.get(cfg.calendar_date, "") or "").strip()[:10]
        try:
            day = dt.date.fromisoformat(d)
        except ValueError:
            continue
        if 0 <= (day - today).days < days:
            per_day[d] = per_day.get(d, 0) + 1
    out = [{"date": d, "weekday": dt.date.fromisoformat(d).strftime("%A"), "booked": n,
            "usual": model["weekday_avg"].get(dt.date.fromisoformat(d).strftime("%A"), 0.0)} for d, n in per_day.items()]
    out.sort(key=lambda x: (-x["booked"], x["date"]))
    return out[:limit]
