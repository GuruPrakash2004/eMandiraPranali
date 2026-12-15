"""Management insights: the forecast and its back-test, growth, popular and promotable items, pairs, renewals, who may see
what, and the daily-transfer clock. Synthetic data with known answers; the screen tests run the real Screen on a fake sheet."""
import datetime as dt

from app.analytics import dashboard_config, insights as ins, scheduler
from app.analytics.dashboard import Query, Screen, Viewer
from app.analytics.dashboard_config import Insights
from app.analytics.sheetdata import Snapshot, Tab

CFG = Insights(tab="seva", date="SEVADate", item="SEVA", amount="TotalAmt", person="DEVOTEE_KEY", group="SANNIDHI", name="KNAME",
               phone="MOBNUM", calendar_tab="seva_dates", calendar_date="PDate", min_support=5)


# ------------------------------------------------------------ the maths

def test_forecast_follows_a_steady_rise_and_keeps_a_range():
    series = [100 + 10 * i for i in range(12)]            # 100 .. 210
    f = ins.forecast(series, 3)
    assert f is not None and len(f.values) == 3
    for got, want in zip(f.values, (220, 230, 240)):
        assert abs(got - want) / want < 0.06              # damped trend lags a little behind a perfect line
    assert all(lo <= v <= hi for lo, v, hi in zip(f.low, f.values, f.high))
    assert f.values[0] < f.values[1] < f.values[2]


def test_forecast_needs_history_and_never_goes_negative():
    assert ins.forecast([5, 6, 7], 3) is None
    f = ins.forecast([50, 40, 30, 20, 10, 5, 1], 4)
    assert all(v >= 0 and lo >= 0 for v, lo in zip(f.values, f.low))


def test_backtest_reports_how_far_off_the_method_was():
    assert ins.backtest([1, 2, 3, 4, 5]) is None          # too short to hold anything back
    bt = ins.backtest([100 + 10 * i for i in range(12)])
    assert bt["months"] == 3 and bt["mape"] < 10


def test_month_helpers():
    assert ins.add_months("2026-11", 3) == "2027-02" and ins.add_months("2026-01", -1) == "2025-12"
    assert ins.months_between("2025-04", "2026-11") == 19
    assert ins.month_key("2026-11-05") == "2026-11" and ins.month_key("junk") == ""


# ------------------------------------------------------------ the model on known bookings

def rows():
    """Dec 2025 .. Nov 2026. Seva A rises, B is flat, C falls. Devotees d1..d8 book A and B together."""
    out = []
    months = [ins.add_months("2025-12", k) for k in range(12)]
    for k, m in enumerate(months):
        for n in range(2 + k):                                           # A: 2, 3, ... 13 bookings
            out.append(dict(SEVADate=f"{m}-05", SEVA="A", SANNIDHI="Main", TotalAmt="100", DEVOTEE_KEY=f"a{k}-{n}", KNAME=f"Devotee a{k}-{n}", MOBNUM="9000000000"))
        for n in range(5):                                               # B: 5 every month
            out.append(dict(SEVADate=f"{m}-10", SEVA="B", SANNIDHI="Main", TotalAmt="200", DEVOTEE_KEY=f"b{k}-{n}", KNAME=f"Devotee b{k}-{n}", MOBNUM="9000000001"))
        for n in range(max(0, 8 - k)):                                   # C: 8, 7, ... 0
            out.append(dict(SEVADate=f"{m}-15", SEVA="C", SANNIDHI="Side", TotalAmt="50", DEVOTEE_KEY=f"c{k}-{n}", KNAME=f"Devotee c{k}-{n}", MOBNUM=""))
    for d in range(1, 9):                                                # 8 devotees booked both A and B in November
        for item in ("A", "B"):
            out.append(dict(SEVADate="2026-11-20", SEVA=item, SANNIDHI="Main", TotalAmt="100", DEVOTEE_KEY=f"both{d}", KNAME=f"Both {d}", MOBNUM="9111111111"))
    for d in range(1, 4):                                                # only 3 devotees booked A and C: below minSupport
        for item in ("A", "C"):
            out.append(dict(SEVADate="2026-11-21", SEVA=item, SANNIDHI="Main", TotalAmt="100", DEVOTEE_KEY=f"few{d}", KNAME=f"Few {d}", MOBNUM=""))
    return out


def pair_rows():
    """8 devotees book A and B, 2 only A, 2 only B, 10 only C; and 3 who book A and C (below minSupport)."""
    out = []
    def add(who, item):
        out.append(dict(SEVADate="2026-11-05", SEVA=item, SANNIDHI="Main", TotalAmt="100", DEVOTEE_KEY=who, KNAME=who, MOBNUM=""))
    for d in range(8):
        add(f"ab{d}", "A"); add(f"ab{d}", "B")
    for d in range(2):
        add(f"a{d}", "A"); add(f"b{d}", "B")
    for d in range(10):
        add(f"c{d}", "C")
    for d in range(3):
        add(f"ac{d}", "A"); add(f"ac{d}", "C")
    return out


def test_pairs_need_enough_different_devotees_and_show_lift():
    model = ins.train(pair_rows(), CFG)
    pairs = {(p["a"], p["b"]) for p in model["pairs"]}
    assert ("A", "B") in pairs and ("B", "A") in pairs
    assert ("A", "C") not in pairs and ("C", "A") not in pairs         # 3 devotees < minSupport 5
    ab = next(p for p in model["pairs"] if (p["a"], p["b"]) == ("A", "B"))
    assert ab["support"] == 8 and ab["lift"] > 1


def test_popular_ranks_by_bookings_and_says_how_each_moved():
    model = ins.train(rows(), CFG)
    top = ins.popular(model, "2026-11", limit=3)
    assert [t["item"] for t in top][0] == "A"
    a = top[0]
    assert a["vs_prev"] is not None and a["vs_prev"] > 0               # A rose on October
    assert a["vs_year"] is None                                         # no booking in Nov 2025: nothing to compare with


def test_promote_picks_the_riser_and_ignores_the_faller():
    model = ins.train(rows(), CFG)
    names = [p["item"] for p in ins.promote(model, "2026-11")]
    assert "A" in names and "C" not in names


def test_growth_rows_compare_month_year_and_financial_year():
    model = ins.train(rows(), CFG)
    g = {r["label"]: r for r in ins.growth(model, "2026-11", fy_start=4)}
    mom = g["This month vs last month"]
    assert mom["now"] > mom["before"] and mom["change"] > 0
    yoy = g["This month vs same month last year"]
    assert yoy["before"] is None and yoy["change"] is None            # nothing in Nov 2025
    fy = g["Financial year so far vs last year"]
    assert fy["now"] > 0 and fy["before"] is None                      # history starts in Dec 2025: Apr-Nov 2025 is not there


def test_renewals_are_those_who_booked_a_year_ago_and_nothing_since():
    data = [
        dict(SEVADate="2025-11-12", SEVA="A", DEVOTEE_KEY="x", KNAME="Lapsed", MOBNUM="9", TotalAmt="1"),
        dict(SEVADate="2025-11-13", SEVA="A", DEVOTEE_KEY="y", KNAME="Returned", MOBNUM="8", TotalAmt="1"),
        dict(SEVADate="2026-03-01", SEVA="B", DEVOTEE_KEY="y", KNAME="Returned", MOBNUM="8", TotalAmt="1"),
    ]
    got = ins.renewals(data, CFG, "2026-11")
    assert [r["name"] for r in got] == ["Lapsed"]


def test_staffing_lists_the_busiest_coming_days():
    model = ins.train(rows(), CFG)
    today = dt.date(2026, 12, 1)
    cal = [dict(PDate="2026-12-05")] * 3 + [dict(PDate="2026-12-06")] + [dict(PDate="2027-02-01")]
    got = ins.staffing(model, cal, CFG, today)
    assert [(d["date"], d["booked"]) for d in got] == [("2026-12-05", 3), ("2026-12-06", 1)]


# ------------------------------------------------------------ the screen

def snapshot():
    data = rows()
    header = list(data[0])
    tab = Tab(header, [[r[h] for h in header] for r in data])
    cal = Tab(["PDate", "SEVA"], [["2026-12-05", "A"], ["2026-12-05", "B"]])
    return Snapshot({"seva": tab, "seva_dates": cal}, "test-1", 0.0)


def config():
    return dashboard_config.parse({
        "filters": [{"id": "month", "label": "Month", "type": "month", "columns": {"seva": "SEVADate"}, "default": "latest"}],
        "views": [{"key": "insights", "name": "Insights", "charts": [
            {"title": "Growth", "kind": "insights", "tab": "seva", "show": ["growth", "promote", "pairs", "renewals", "staffing"]},
            {"title": "Income", "kind": "line", "tab": "seva", "measure": {"sum": "TotalAmt"}, "format": "money", "forecast": 3}]}],
        "insights": {"tab": "seva", "date": "SEVADate", "item": "SEVA", "group": "SANNIDHI", "amount": "TotalAmt", "person": "DEVOTEE_KEY",
                     "name": "KNAME", "phone": "MOBNUM", "calendarTab": "seva_dates", "calendarDate": "PDate", "minSupport": 5},
        "top": [{"kind": "Top 3 Sevas", "tab": "seva", "subject": "SEVA", "subjectKind": "item", "rankBy": "count", "department": "SANNIDHI", "minPeople": 3}],
        "access": {"subjects": {"seva": "DEVOTEE_KEY"}, "levels": {"ADMIN": {"*": "named"}}, "defaultLevel": "totals", "minGroup": 1}})


def build(admin: bool):
    roles = {"ADMIN"} if admin else {"VIEWER"}
    return Screen(config(), snapshot(), Query("insights", {}), roles, can_refresh=admin, viewer=Viewer(roles=roles, admin=admin)).build()


def test_screen_shows_top_sevas_forecast_and_tables():
    out = build(admin=True)
    assert not out["Error_"], out.get("Error_")
    names = [w["Name"] for w in out["Winners"]]
    assert names[0] == "A" and len(names) == 3
    assert any("▲" in a for a in out["Winners"][0]["Achievements"])
    line = next(c for c in out["Charts"] if c["Kind"] == "line")
    fut = [p for p in line["Points"] if p.get("Forecast")]
    assert len(fut) == 3 and all(p["Low"] <= p["Value"] <= p["High"] for p in fut)
    assert "Dashed" in line["Note"]
    titles = [g["Title"] for g in out["Grids"]]
    assert any(t.startswith("Revenue growth") for t in titles)
    assert any(t.startswith("Booked together") for t in titles) and any(t.startswith("Busiest days") for t in titles)


def test_only_a_named_viewer_gets_the_renewal_call_list():
    admin = [g["Title"] for g in build(admin=True)["Grids"]]
    viewer = build(admin=False)
    assert any(t.startswith("Due for a renewal") for t in admin)
    assert not any(t.startswith("Due for a renewal") for t in [g["Title"] for g in viewer["Grids"]])
    assert any(t.startswith("Booked together") for t in [g["Title"] for g in viewer["Grids"]])      # aggregates are for everyone
    assert not any("Devotee a" in str(g["Rows"]) for g in viewer["Grids"])                            # no names for a totals viewer


# ------------------------------------------------------------ the daily clock

def test_the_daily_transfer_runs_once_a_day_at_or_after_its_time():
    at = {"daily_at": "02:30"}
    morning = dt.datetime(2026, 12, 2, 2, 29)
    assert not scheduler.due(at, morning)
    assert scheduler.due(at, dt.datetime(2026, 12, 2, 2, 30))
    assert scheduler.due(at, dt.datetime(2026, 12, 2, 9, 0))                       # late start still runs it
    assert not scheduler.due({**at, "auto_last_day": "2026-12-02"}, dt.datetime(2026, 12, 2, 9, 0))
    assert scheduler.due({**at, "auto_last_day": "2026-12-01"}, dt.datetime(2026, 12, 2, 2, 30))
    assert not scheduler.due({}, dt.datetime(2026, 12, 2, 9, 0)) and not scheduler.due({"daily_at": "25:99"}, dt.datetime(2026, 12, 2, 9, 0))


# ------------------------------------------------------------ the month it opens on, and a month still in progress

def _month_cfg(extra_tab_column: bool):
    cols = {"seva": "SEVADate", **({"seva_dates": "PDate"} if extra_tab_column else {})}
    return dashboard_config.parse({
        "filters": [{"id": "month", "label": "Month", "type": "month", "columns": cols, "default": "latest"}],
        "views": [{"key": "v", "name": "V", "cards": [{"label": "Sevas", "tab": "seva", "measure": "count"}]}]})


def test_latest_month_is_the_main_tabs_not_a_future_one_from_booked_ahead_dates():
    cal = Tab(["PDate", "SEVA"], [["2027-01-10", "A"], ["2026-12-05", "A"]])          # seva days booked into next year
    snap = Snapshot({"seva": snapshot().tabs["seva"], "seva_dates": cal}, "t", 0.0)
    out = Screen(_month_cfg(True), snap, Query("v", {}), {"ADMIN"}, can_refresh=True, viewer=Viewer(roles={"ADMIN"}, admin=True)).build()
    month = next(f for f in out["Filters"] if f["Id"] == "month")
    assert month["Value"] == "2026-11"                                                 # not 2027-01
    assert ["2027-01", "Jan 27"] in month["Options"]                                   # the future month can still be picked


def test_a_month_in_progress_is_left_out_of_the_forecast():
    today = dt.date.today()
    this_month = today.strftime("%Y-%m")
    rows_ = []
    for k in range(8, -1, -1):                                                          # 9 months ending this month
        m = ins.add_months(this_month, -k)
        n = 10 if k else 2                                                              # this month has only 2 so far
        rows_ += [dict(SEVADate=f"{m}-03", SEVA="A", SANNIDHI="Main", TotalAmt="100", DEVOTEE_KEY=f"p{k}-{i}", KNAME="x", MOBNUM="") for i in range(n)]
    header = list(rows_[0])
    snap = Snapshot({"seva": Tab(header, [[r[h] for h in header] for r in rows_]), "seva_dates": Tab(["PDate"], [])}, "t", 0.0)
    cfg = dashboard_config.parse({
        "filters": [{"id": "month", "label": "Month", "type": "month", "columns": {"seva": "SEVADate"}, "default": "latest"}],
        "views": [{"key": "v", "name": "V", "charts": [{"title": "Sevas", "kind": "line", "tab": "seva", "measure": "count", "forecast": 2}]}]})
    out = Screen(cfg, snap, Query("v", {}), {"ADMIN"}, can_refresh=True, viewer=Viewer(roles={"ADMIN"}, admin=True)).build()
    line = out["Charts"][0]
    fut = [p for p in line["Points"] if p.get("Forecast")]
    assert [p["Label"] for p in fut][0] != line["Points"][len(line["Points"]) - len(fut) - 1]["Label"]
    assert len(fut) == 2 and "still in progress" in line["Note"]
    assert all(p["Value"] > 5 for p in fut)                                             # about 10 a month, not dragged down to 2


# ------------------------------------------------------------ the privacy guard reaches the insights too

def test_a_totals_viewer_cannot_get_the_left_out_peoples_figures_by_subtraction():
    """The growth table and the chart must agree for a viewer who does not see names: both use only the rows the privacy
    guard allows. If the table used everyone, table minus chart would be exactly the people the guard hides."""
    cfg = dashboard_config.parse({
        "filters": [{"id": "month", "label": "Month", "type": "month", "columns": {"seva": "SEVADate"}, "default": "latest"}],
        "views": [{"key": "v", "name": "V", "charts": [
            {"title": "Growth", "kind": "insights", "tab": "seva", "show": ["growth"]},
            {"title": "Income", "kind": "line", "tab": "seva", "measure": {"sum": "TotalAmt"}, "format": "money"}]}],
        "insights": {"tab": "seva", "date": "SEVADate", "item": "SEVA", "amount": "TotalAmt", "person": "DEVOTEE_KEY"},
        "access": {"minGroup": 40, "subjects": {"seva": "DEVOTEE_KEY"}, "dimensions": {"seva": ["SEVA"]}, "defaultLevel": "totals"}})
    snap = snapshot()
    guarded = Screen(cfg, snap, Query("v", {}), {"VIEWER"}, can_refresh=False, viewer=Viewer(roles={"VIEWER"})).build()
    everyone = Screen(cfg, snap, Query("v", {}), {"ADMIN"}, can_refresh=True, viewer=Viewer(roles={"ADMIN"}, admin=True)).build()
    assert any("left out" in n for n in guarded["Notes"])                       # the guard really did hide someone here
    chart_nov = next(p for p in next(c for c in guarded["Charts"] if c["Kind"] == "line")["Points"] if p["Label"] == "Nov 26")["Text"]
    table_nov = guarded["Grids"][0]["Rows"][0][1]
    assert table_nov == chart_nov                                               # same people behind both numbers
    full_nov = everyone["Grids"][0]["Rows"][0][1]
    assert full_nov != table_nov                                                # and not the everyone-total
