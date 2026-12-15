"""The dashboard: config checks, every chart kind, filters, drill-down, roles, the cache, and that figures come from the
sheet (and never show encrypted cells). Uses the same SQLite source + in-memory sheet as test_app."""
import json
from pathlib import Path

import pytest

from app.analytics import dashboard_config, sheetdata
from app.analytics.dashboard import fmt, month_label, singular
from app.analytics.dashboard_config import DashboardConfig, DashboardConfigError

from tests.analytics.test_app import HDR, env, sign_in, wait  # noqa: F401 - env is a fixture

CFG = str(Path(__file__).resolve().parents[2] / "app" / "analytics" / "config")
EXAMPLE = json.loads(open(CFG + "/dashboard.example.json", encoding="utf-8").read())


@pytest.fixture()
def dash(env):  # noqa: F811
    s, client, sheet = env
    s.dashboard_file.write_text(json.dumps(EXAMPLE), encoding="utf-8")
    sheetdata._cache.clear()
    sign_in(client)
    assert client.post("/api/v1/analytics/transfer/start", json={}).json()["Ok"]
    assert wait(client)["Ok"]
    return s, client, sheet


def screen(client, view="", refresh=False, **filters):
    r = client.post("/api/v1/analytics/dashboard/screen", json={"view": view, "filters": filters, "refresh": refresh})
    assert r.status_code == 200
    return r.json()


def orders(sheet):
    rows = sheet.tabs["orders"]
    h = rows[0]
    return [dict(zip(h, r)) for r in rows[1:]]


# ------------------------------------------------------------ config

def test_example_configs_are_valid():
    dashboard_config.parse(EXAMPLE)
    soft = json.loads(open(CFG + "/examples/softpay/dashboard.json", encoding="utf-8").read())
    secrets = {d["tab"]: d["secret"] for d in json.loads(open(CFG + "/examples/softpay/datasets.json", encoding="utf-8").read())}
    cfg = dashboard_config.parse(soft)
    used = dashboard_config.used_columns(cfg)
    for tab, cols in used.items():
        assert not cols & {c.lower() for c in secrets.get(tab, [])}, tab


def test_secret_columns_are_refused(tmp_path):
    bad = dict(EXAMPLE, views=[{"key": "v", "name": "V", "charts": [
        {"title": "Phones", "kind": "bars", "tab": "customers", "groupBy": "phone"}]}])
    f = tmp_path / "d.json"
    f.write_text(json.dumps(bad), encoding="utf-8")
    with pytest.raises(DashboardConfigError, match="secret"):
        dashboard_config.load(f, {"customers": ["phone"]})


@pytest.mark.parametrize("chart,words", [
    ({"title": "x", "kind": "pie", "tab": "t"}, "kind must be"),
    ({"title": "x", "kind": "bars", "tab": "t"}, "groupBy"),
    ({"title": "x", "kind": "heat", "tab": "t", "groupBy": "a"}, "across"),
    ({"title": "x", "kind": "bands", "tab": "t", "column": "a", "bins": [5, 1]}, "bins"),
    ({"title": "x", "kind": "bars", "tab": "t", "groupBy": "a", "measure": {"median": "a"}}, "measure"),
])
def test_config_mistakes_name_the_entry(chart, words):
    with pytest.raises(DashboardConfigError, match=words):
        dashboard_config.parse({"views": [{"key": "v", "charts": [chart]}]})


def test_number_formats():
    cfg = DashboardConfig()
    assert fmt(1234567.0, "number", 0, cfg) == "12,34,567"
    assert fmt(1234567.891, "money", 2, cfg) == "₹12,34,567.89"
    assert fmt(-500.0, "number", 0, cfg) == "-500"
    cfg.number_style = "international"
    assert fmt(1234567.0, "number", 0, cfg) == "1,234,567"
    assert fmt(None, "number", 0, cfg) == "-"
    assert month_label("2026-11") == "Nov 26"
    assert [singular(w) for w in ("departments", "categories", "statuses", "branches", "groups", "class")] ==         ["department", "category", "status", "branch", "group", "class"]


# ------------------------------------------------------------ the screen

def test_overview_figures_match_the_sheet(dash):
    _, client, sheet = dash
    r = screen(client)
    assert r["Error_"] == "" and r["View"] == "overview"
    cards = {c["Label"]: c for c in r["Cards"]}
    rows = orders(sheet)
    assert cards["Customers"]["Value"] == "20"
    assert cards["Orders"]["Value"] == str(len(rows))
    total = sum(o["amount"] for o in rows)
    assert cards["Order value"]["Value"] == fmt(total, "money", 0, DashboardConfig())
    trend = cards["Orders"]["Trend"]
    assert [p["Label"] for p in trend] == ["Sep 26", "Oct 26", "Nov 26"]
    assert sum(p["Value"] for p in trend) == len(rows)
    assert r["AsOf"]                                         # from the _meta tab
    assert {v["Key"] for v in r["Views"]} == {"overview", "sales", "quality"}


def test_value_filter_and_drill(dash):
    _, client, sheet = dash
    r = screen(client)
    bars = next(c for c in r["Charts"] if c["Title"] == "Order value by region")
    north = next(p for p in bars["Points"] if p["Label"] == "North")
    assert north["Drill"] == {"region": "North"}
    only = screen(client, region="North")
    rows = [o for o in orders(sheet) if o["region"] == "North"]
    cards = {c["Label"]: c for c in only["Cards"]}
    assert cards["Orders"]["Value"] == str(len(rows))
    assert cards["Customers"]["Value"] == "10"              # the filter applies to every tab with that column
    assert "Region: North" in only["Subtitle"]
    assert screen(client, region="Nowhere")["Filters"][1]["Value"] == ""   # unknown values are ignored


def test_month_filter(dash):
    _, client, sheet = dash
    r = screen(client, month="2026-10")
    rows = [o for o in orders(sheet) if o["order_date"].startswith("2026-10")]
    cards = {c["Label"]: c for c in r["Cards"]}
    assert cards["Orders"]["Value"] == str(len(rows))
    assert [p["Label"] for p in cards["Orders"]["Trend"]] == ["Sep 26", "Oct 26"]   # the trend ends at the chosen month
    month = next(f for f in r["Filters"] if f["Id"] == "month")
    assert [o[0] for o in month["Options"]] == ["2026-11", "2026-10", "2026-09"]


def test_every_chart_kind_draws(dash):
    _, client, _ = dash
    sales = screen(client, view="sales")
    kinds = {c["Title"]: c for c in sales["Charts"]}
    line = kinds["Order value by month"]
    assert line["Kind"] == "line" and len(line["Points"]) == 3
    stacked = kinds["Orders by month and status"]
    assert stacked["Kind"] == "stacked" and set(stacked["Series"]) == {"open", "closed"}
    assert all(abs(sum(p["Parts"]) - p["Value"]) < 1e-9 for p in stacked["Points"])
    bands = kinds["Orders by size"]
    assert bands["Style"] == "bands" and sum(p["Value"] for p in bands["Points"]) == 19
    assert sales["Grids"][0]["Columns"] == ["id", "order_date", "region", "status", "amount"]
    amounts = [float(r[4].replace("₹", "").replace(",", "")) for r in sales["Grids"][0]["Rows"]]
    assert sales["Grids"][0]["Rows"][0][4].startswith("₹")
    assert amounts == sorted(amounts, reverse=True)
    heat = next(c for c in screen(client)["Charts"] if c["Kind"] == "heat")
    assert heat["HeatColumns"] == ["closed", "open"] and heat["HeatRows"][0]["Cells"][0]["Drill"]["region"]
    quality = screen(client, view="quality")["Charts"][0]
    assert quality["Style"] == "quality" and all(p["Value"] == 100 for p in quality["Points"])


def test_wheel_and_selected_wedge(dash):
    _, client, _ = dash
    w = screen(client)["Wheel"]
    assert {p["Label"] for p in w["Points"]} == {"North", "South"} and w["Selected"] == ""
    south = screen(client, region="South")["Wheel"]
    assert south["Selected"] == "South" and len(south["Points"]) == 2      # every wedge stays, the chosen one is lit
    assert screen(client, view="sales")["Wheel"] is None    # the wheel is only on the overview


def test_roles_hide_charts_and_views(dash):
    s, client, _ = dash
    sign_in(client, roles=("EMPLOYEE",))
    sales = screen(client, view="sales")
    assert sales["Grids"] == [] and sales["CanRefresh"] is False
    cfg = dict(EXAMPLE, views=[dict(EXAMPLE["views"][0], roles=["MANAGER"])])
    s.dashboard_file.write_text(json.dumps(cfg), encoding="utf-8")
    assert "no dashboard view" in screen(client)["Error_"]


def test_encrypted_cells_never_reach_the_page(dash):
    s, client, _ = dash
    cfg = dict(EXAMPLE, views=[{"key": "t", "name": "T", "charts": [
        {"title": "All", "kind": "table", "tab": "customers", "fields": ["id", "name"]}]}])
    s.dashboard_file.write_text(json.dumps(cfg), encoding="utf-8")
    body = json.dumps(screen(client))
    assert "enc1:" not in body and "98400" not in body


def test_cache_and_refresh(dash):
    s, client, sheet = dash
    screen(client)
    sheet.tabs["orders"].append([999.0, 1.0, "2026-11-05", "open", 5.0, "North"])     # someone edits the sheet
    before = {c["Label"]: c["Value"] for c in screen(client)["Cards"]}["Orders"]
    after = {c["Label"]: c["Value"] for c in screen(client, refresh=True)["Cards"]}["Orders"]
    assert int(after) == int(before) + 1                  # an admin's Refresh reads the sheet again


def test_missing_tab_is_explained(dash):
    s, client, sheet = dash
    del sheet.tabs["orders"]
    sheetdata._cache.clear()
    r = screen(client)
    assert any("no tab orders" in w for w in r["Warnings"])


def test_dashboard_needs_setup(env):  # noqa: F811
    s, client, _ = env
    sign_in(client)
    s.dashboard_file.write_text("{not json", encoding="utf-8")
    assert "not valid JSON" in screen(client)["Error_"]


# ------------------------------------------------------------ top 3 (Employee of the Month)

def _top_screen(rows, **top):
    from app.analytics.dashboard import Query, Screen
    from app.analytics.sheetdata import Snapshot, Tab
    head = ["EMPID", "NAME", "CODE", "DAY", "STATUS"]
    raw = {"views": [{"key": "v", "name": "V"}], "filters": [{"id": "month", "label": "Month", "type": "month", "columns": {"att": "DAY"}, "default": "latest"}],
           "top": [dict({"kind": "Employee of the Month", "tab": "att", "subject": "EMPID", "name": "NAME", "code": "CODE", "photo": "/p/{code}.jpg",
                         "points": [{"label": "Attendance", "weight": 100, "where": [{"column": "STATUS", "op": "=", "value": "P"}],
                                     "reason": "Present {good} of {total} days"}]}, **top)]}
    cfg = dashboard_config.parse(raw)
    snap = Snapshot({"att": Tab(head, rows)}, "", 0)
    return Screen(cfg, snap, Query("v", {}), set(), True).build()


def _people(days):
    rows = []
    for n, absent in enumerate(days):
        for d in range(1, 21):
            rows.append([n, f"P{n}", f"C{n}", f"2026-11-{d:02d}", "A" if d <= absent else "P"])
    return rows


def test_top_three_ranked_with_photo_and_reasons():
    s = _top_screen(_people([3, 0, 1, 5, 2, 4]))
    w = s["Winners"]
    assert [x["Name"] for x in w] == ["P1", "P2", "P4"]
    assert [x["Rank"] for x in w] == [1, 2, 3] and w[0]["Score"] == "100" and w[1]["Score"] == "95"
    assert w[0]["Photo"] == "/p/C1.jpg" and w[0]["Achievements"] == ["Present 20 of 20 days"] and w[0]["Period"] == "Nov 26"
    assert s["Summary"] == ["Employee of the Month for Nov 26: P1 (score 100)."]


def test_top_needs_enough_people_and_excludes_by_where():
    assert _top_screen(_people([0, 1, 2]))["Winners"] == []
    s = _top_screen(_people([0, 1, 2, 3, 4, 5]), where=[{"column": "CODE", "op": "not in", "value": ["C0"]}])
    assert "P0" not in [x["Name"] for x in s["Winners"]]


def test_top_tie_is_noted_and_viewer_without_names_gets_none():
    s = _top_screen(_people([0, 0, 0, 3, 4, 5]))
    assert s["Winners"][0]["Note"].startswith("Tied on 100 with 2 others")
    from app.analytics.dashboard import Query, Screen
    from app.analytics.sheetdata import Snapshot, Tab
    cfg = dashboard_config.parse({"views": [{"key": "v", "name": "V"}], "top": [{"kind": "K", "tab": "att", "subject": "EMPID", "name": "NAME",
        "points": [{"label": "A", "weight": 1, "where": [{"column": "STATUS", "op": "=", "value": "P"}]}]}],
        "access": {"defaultLevel": "totals"}})
    snap = Snapshot({"att": Tab(["EMPID", "NAME", "STATUS"], [[i, f"N{i}", "P"] for i in range(9)])}, "", 0)
    assert Screen(cfg, snap, Query("v", {}), {"STAFF"}, False).build()["Winners"] == []


def test_top_config_mistakes():
    for bad, words in [({"kind": "K", "tab": "t", "subject": "s", "name": "n", "points": []}, "points"),
                       ({"kind": "K", "tab": "t", "subject": "s", "name": "n", "photo": "http://x/{code}",
                         "points": [{"label": "a", "weight": 1, "where": [{"column": "c", "op": "="}]}]}, "photo")]:
        with pytest.raises(DashboardConfigError, match=words):
            dashboard_config.parse({"views": [{"key": "v", "name": "V"}], "top": [bad]})
