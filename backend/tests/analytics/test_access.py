"""Phase 3: access levels, the privacy guard, column rules, PINs, confidential details, requests and the audit log.
Same SQLite source + in-memory sheet as test_app (20 customers in North/South, orders over Sep-Nov)."""
import itertools
import json
import time

import pytest

from app import pins, sheetdata, store

from tests.test_app import HDR, env, sign_in, wait  # noqa: F401 - env is a fixture

BASE_VIEW = {"key": "o", "name": "Orders", "cards": [
    {"label": "Order value", "tab": "orders", "measure": {"sum": "amount"}, "trend": "by month"},
    {"label": "Orders", "tab": "orders", "measure": "count"}],
    "charts": [
        {"title": "By region", "kind": "bars", "tab": "orders", "groupBy": "region", "measure": {"sum": "amount"}},
        {"title": "By status", "kind": "share", "tab": "orders", "groupBy": "status", "measure": {"sum": "amount"}},
        {"title": "Region x status", "kind": "heat", "tab": "orders", "groupBy": "region", "across": "status", "measure": {"sum": "amount"}},
        {"title": "Largest order", "kind": "bars", "tab": "orders", "groupBy": "region", "measure": {"max": "amount"}},
        {"title": "Order sizes", "kind": "bands", "tab": "orders", "column": "amount", "bins": [0, 1000, 3000]},
        {"title": "Orders", "kind": "table", "tab": "orders", "fields": ["id", "region", "amount"]},
    ]}
PEOPLE_VIEW = {"key": "c", "name": "Customers", "charts": [
    {"title": "Customers", "kind": "table", "tab": "customers", "fields": ["id", "name", "phone", "region"]}]}


def config(access, views=None):
    return {"filters": [{"id": "month", "label": "Month", "type": "month", "columns": {"orders": "order_date"}},
                        {"id": "region", "label": "Region", "column": "region"},
                        {"id": "status", "label": "Status", "columns": {"orders": "status"}}],
            "views": views or [BASE_VIEW, PEOPLE_VIEW], "access": access}


ACCESS = {"minGroup": 3, "subjects": {"orders": "customer_id", "customers": "id"},
          "levels": {"MANAGER": {"*": "named"}, "VIEWER": {"*": "totals"}, "GUEST": {"orders": "none", "*": "totals"}},
          "defaultLevel": "totals",
          "columns": {"customers": {"name": {"default": "mask", "MANAGER": "allow"}, "region": {"GUEST": "deny"}}},
          "confidential": {"roles": ["MANAGER"], "seconds": 60}, "approvers": ["MANAGER"]}


@pytest.fixture()
def acc(env):  # noqa: F811
    s, client, sheet = env
    s.dashboard_file.write_text(json.dumps(config(ACCESS)), encoding="utf-8")
    sheetdata._cache.clear()
    sign_in(client)
    assert client.post("/analytics/api/transfer/start", headers=HDR, json={}).json()["Ok"]
    assert wait(client)["Ok"]
    return s, client, sheet


def as_role(client, *roles, sub="u-" + "x"):
    sign_in_as(client, list(roles), sub)


def sign_in_as(client, roles, sub):
    from tests.test_app import link
    r = client.get("/analytics/auth", params={"t": link(roles, sub=sub)}, follow_redirects=False)
    assert r.status_code == 303


def screen(client, view="o", **filters):
    return client.post("/analytics/api/dashboard/screen", headers=HDR, json={"query": {"View": view, "Filters": filters}}).json()


def post(client, path, **body):
    return client.post("/analytics/api" + path, headers=HDR, json=body).json()


# ------------------------------------------------------------ PIN rules

def test_pin_rules(env):  # noqa: F811
    assert pins.problem("12a4") and pins.problem("123") and pins.problem("1111") and pins.problem("1234")
    assert pins.problem("9876") and pins.problem("1212") and pins.problem("1122") and pins.problem("8901")
    assert pins.problem("4719") == ""
    assert not pins.check("p1", "4719").ok                         # no PIN yet
    assert pins.set_pin("p1", "", "4719", "4719").ok
    assert pins.check("p1", "4719").ok
    assert not pins.set_pin("p1", "0000", "5820", "5820").ok         # changing needs the current PIN
    assert pins.set_pin("p1", "4719", "5820", "5820").ok
    messages = [pins.check("p1", "1357").message for _ in range(5)]
    assert messages[0].endswith("4 tries left.") and messages[3].endswith("1 try left.") and "Locked for 15 minutes" in messages[4]
    out = pins.check("p1", "5820")
    assert not out.ok and "Try again in" in out.message              # locked, even with the right PIN
    assert pins.status("p1")["LockedMinutes"] > 0
    assert pins.reset("p1") and not pins.status("p1")["HasPin"]


# ------------------------------------------------------------ levels

def test_admin_and_named_see_everything(acc):
    _, client, _ = acc
    r = screen(client)
    assert {c["Title"] for c in r["Charts"]} >= {"Largest order", "Order sizes"} and r["Grids"]
    assert r["Requestable"] == [] and r["CanApprove"]


def test_totals_level_hides_records_and_single_figures(acc):
    _, client, _ = acc
    as_role(client, "VIEWER")
    r = screen(client)
    titles = {c["Title"] for c in r["Charts"]}
    assert "Largest order" not in titles and "Order sizes" not in titles and r["Grids"] == []
    assert {"By region", "By status"} <= titles
    assert {x["Value"] for x in r["Requestable"]} == {"named:orders"}
    assert r["CanApprove"] is False


def test_none_level_hides_the_tab(acc):
    _, client, _ = acc
    as_role(client, "GUEST")
    r = screen(client)
    assert r["Cards"] == [] and r["Charts"] == []


# ------------------------------------------------------------ the privacy guard

def every_screen(client):
    """Everything a totals viewer can see, over every filter combination."""
    out = []
    for month, region, status in itertools.product(["", "2026-09", "2026-10", "2026-11"], ["", "North", "South"], ["", "open", "closed"]):
        r = screen(client, month=month, region=region, status=status)
        out.append(json.dumps({k: r[k] for k in ("Cards", "Charts", "Wheel")}, sort_keys=True))
    return out


def test_small_groups_never_reach_any_total(acc):
    s, client, sheet = acc
    as_role(client, "VIEWER")
    before = every_screen(client)
    assert any("left out of the orders figures" in n for n in screen(client)["Notes"])
    # find a customer the guard left out: changing their orders must change nothing a VIEWER can see
    rows = sheet.tabs["orders"]
    h = rows[0]
    from app.dashboard import Screen, Query, Viewer
    from app.dashboard_config import parse
    from app.sheetdata import _cache
    snap = next(iter(_cache.values()))
    sc = Screen(parse(config(ACCESS)), snap, Query("o", {}), {"VIEWER"}, False, Viewer({"VIEWER"}))
    kept = {str(r[h.index("customer_id")]) for r in sc.base("orders")}
    left = sorted({str(int(r[h.index("customer_id")])) for r in rows[1:]} - {k.split(".")[0] for k in kept})
    assert left, "the test data should have someone in a small group"
    for r in rows[1:]:
        if str(int(r[h.index("customer_id")])) == left[0]:
            r[h.index("amount")] = 987654.0
    sheetdata._cache.clear()
    assert every_screen(client) == before
    # ... but for a manager the change shows
    as_role(client, "MANAGER", sub="m1")
    assert "987654" in json.dumps(screen(client))


def test_groups_of_three_are_counted(acc):
    _, client, _ = acc
    as_role(client, "VIEWER")
    total_viewer = screen(client)["Cards"][1]["Value"]
    sign_in(client)
    total_admin = screen(client)["Cards"][1]["Value"]
    assert 0 < int(total_viewer) <= int(total_admin)


# ------------------------------------------------------------ columns and confidential details

def test_column_rules_and_locked_cells(acc):
    _, client, _ = acc
    as_role(client, "MANAGER", sub="m1")
    g = screen(client, view="c")["Grids"][0]
    assert g["Confidential"] == ["phone"] and g["CanUnlock"]
    phone = g["Columns"].index("phone")
    assert all(r[phone] == "••••" for r in g["Rows"])
    assert "enc1:" not in json.dumps(g)
    # a role with only named access through a grant: name masked, no unlock
    as_role(client, "VIEWER", sub="v1")
    store.add_request("v1", "V", "named:customers", "testing", 4)
    rid = store.pending_requests()[0]["RequestID"]
    store.decide_request(rid, True, "admin", "")
    g = screen(client, view="c")["Grids"][0]
    name = g["Columns"].index("name")
    assert all(r[name].startswith("••••") for r in g["Rows"]) and not g["CanUnlock"]
    assert "region" in g["Columns"]
    as_role(client, "GUEST", sub="g1")
    store.add_request("g1", "G", "named:customers", "testing", 4)
    store.decide_request(store.pending_requests()[0]["RequestID"], True, "admin", "")
    assert "region" not in screen(client, view="c")["Grids"][0]["Columns"]      # denied column is removed


def test_pin_unlocks_confidential_columns(acc):
    _, client, _ = acc
    as_role(client, "MANAGER", sub="m1")
    q = {"View": "c", "Filters": {}}
    first = post(client, "/confidential/reveal", query=q, key="c:0", pin="4719")
    assert not first["Ok"] and "Create your PIN" in first["Message"]
    assert post(client, "/pin/set", pin="4719", confirm="4719")["Ok"]
    wrong = post(client, "/confidential/reveal", query=q, key="c:0", pin="1357")
    assert not wrong["Ok"] and "tries left" in wrong["Message"]
    ok = post(client, "/confidential/reveal", query=q, key="c:0", pin="4719")
    assert ok["Ok"] and ok["Seconds"] == 60
    phone = ok["Grid"]["Columns"].index("phone")
    assert all(r[phone].startswith("98400") for r in ok["Grid"]["Rows"])
    assert "98400" not in json.dumps(screen(client, view="c"))             # the normal screen stays locked
    actions = [e["Action"] for e in store.audit_recent()]
    assert "Confidential shown" in actions and "PIN wrong" in actions


def test_confidential_needs_permission_even_with_pin(acc):
    _, client, _ = acc
    as_role(client, "VIEWER", sub="v2")
    store.add_request("v2", "V", "named:customers", "testing", 4)
    store.decide_request(store.pending_requests()[0]["RequestID"], True, "admin", "")
    assert post(client, "/pin/set", pin="4719", confirm="4719")["Ok"]
    r = post(client, "/confidential/reveal", query={"View": "c", "Filters": {}}, key="c:0", pin="4719")
    assert not r["Ok"] and "98400" not in json.dumps(r)
    assert {x["Value"] for x in screen(client, view="c")["Requestable"]} == {"confidential"}


# ------------------------------------------------------------ requests

def test_request_and_approval(acc):
    _, client, _ = acc
    as_role(client, "VIEWER", sub="v3")
    assert not post(client, "/requests/ask", permission="named:secret_tab", reason="because", hours=4)["Ok"]
    assert not post(client, "/requests/ask", permission="named:orders", reason="x", hours=4)["Ok"]       # no reason
    assert not post(client, "/requests/ask", permission="named:orders", reason="monthly review", hours=5)["Ok"]
    assert post(client, "/requests/ask", permission="named:orders", reason="monthly review", hours=4)["Ok"]
    assert not post(client, "/requests/ask", permission="named:orders", reason="monthly review", hours=4)["Ok"]  # twice
    assert post(client, "/requests/pending")["Items"] == []                  # not an approver
    assert not post(client, "/requests/decide", requestId=1, approve=True)["Ok"]
    mine = post(client, "/requests/mine")["Items"]
    assert mine[0]["Status"] == "PENDING" and mine[0]["PermissionName"] == "Names and details in orders"

    as_role(client, "MANAGER", sub="m9")
    items = post(client, "/requests/pending")["Items"]
    assert [i["Requester"] for i in items] == ["Test User"]
    assert post(client, "/requests/decide", requestId=items[0]["RequestID"], approve=True, note="ok")["Ok"]
    assert not post(client, "/requests/decide", requestId=items[0]["RequestID"], approve=False)["Ok"]    # already decided

    as_role(client, "VIEWER", sub="v3")
    r = screen(client)
    assert r["Grids"] and "Largest order" in {c["Title"] for c in r["Charts"]}


def test_nobody_decides_their_own_request(acc):
    _, client, _ = acc
    as_role(client, "MANAGER", sub="m5")
    assert post(client, "/requests/ask", permission="confidential", reason="audit check", hours=1)["Ok"]
    assert post(client, "/requests/pending")["Items"] == []
    rid = store.my_requests("m5")[0]["RequestID"]
    assert "own request" in post(client, "/requests/decide", requestId=rid, approve=True)["Message"]


def test_grants_run_out(acc):
    _, client, _ = acc
    store.add_request("v7", "V", "named:orders", "testing", 1)
    rid = store.pending_requests()[0]["RequestID"]
    store.decide_request(rid, True, "admin", "")
    assert store.grants("v7") == {"named:orders"}
    with store.connect() as c:
        c.execute("UPDATE requests SET expires = ? WHERE id = ?", (int(time.time()) - 1, rid))
    assert store.grants("v7") == set()


def test_audit_is_admin_only(acc):
    _, client, _ = acc
    assert post(client, "/audit")["Items"][-1]["Action"] in ("Transfer started",)
    as_role(client, "MANAGER", sub="m1")
    assert client.post("/analytics/api/audit", headers=HDR, json={}).status_code == 403


def test_access_config_mistakes():
    from app.dashboard_config import DashboardConfigError, parse
    with pytest.raises(DashboardConfigError, match="defaultLevel"):
        parse(config({"defaultLevel": "all"}))
    with pytest.raises(DashboardConfigError, match="levels"):
        parse(config({"levels": {"X": {"*": "everything"}}}))
    with pytest.raises(DashboardConfigError, match="columns"):
        parse(config({"columns": {"t": {"c": {"X": "hide"}}}}))


def test_safe_dimensions_keep_more_people_and_stay_safe(acc):
    s, client, sheet = acc
    strict = None
    as_role(client, "VIEWER", sub="v8")
    strict = screen(client)["Notes"]
    cfg = config(dict(ACCESS, dimensions={"orders": ["region"]}))
    s.dashboard_file.write_text(json.dumps(cfg), encoding="utf-8")
    r = screen(client, status="open")
    titles = {c["Title"] for c in r["Charts"]}
    assert "By region" in titles and "By status" not in titles and "Region x status" not in titles
    assert any("Status does not apply" in n for n in r["Notes"])

    def left(notes):
        n = next((x for x in notes if "left out of the orders" in x), "0 people")
        return int(n.split(", ")[1].split()[0]) if ", " in n else 0
    assert left(screen(client)["Notes"]) < left(strict)
    # the differencing check again, with the looser grouping
    before = every_screen(client)
    from app.dashboard import Screen, Query, Viewer
    from app.dashboard_config import parse
    from app.sheetdata import _cache
    snap = next(iter(_cache.values()))
    sc = Screen(parse(cfg), snap, Query("o", {}), {"VIEWER"}, False, Viewer({"VIEWER"}))
    rows = sheet.tabs["orders"]
    h = rows[0]
    kept = {int(r[h.index("customer_id")]) for r in sc.base("orders")}
    gone = sorted({int(r[h.index("customer_id")]) for r in rows[1:]} - kept)
    if gone:
        for r in rows[1:]:
            if int(r[h.index("customer_id")]) == gone[0]:
                r[h.index("amount")] = 555555.0
        sheetdata._cache.clear()
        assert every_screen(client) == before
