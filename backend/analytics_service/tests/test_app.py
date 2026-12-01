"""Sign-in, API rules and a whole transfer run, with a SQLite source database and the in-memory sheet."""
import json
import secrets
import sqlite3
import time

import pytest
from fastapi.testclient import TestClient

from app import store, transfer
from app.auth import sign_token
from app.cipher import SensitiveCipher
from app.config import Settings

from tests.fakes import FakeStore

SECRET = b"test-link-secret-0123456789"
HDR = {"X-MD-Request": "1"}


@pytest.fixture()
def env(tmp_path, monkeypatch):
    monkeypatch.setattr(store, "DB_FILE", tmp_path / "module.db")
    db = tmp_path / "host.db"
    c = sqlite3.connect(db)
    c.executescript("""
        CREATE TABLE regions (id INTEGER PRIMARY KEY, name TEXT);
        CREATE TABLE customers (id INTEGER PRIMARY KEY, name TEXT, phone TEXT, region_id INTEGER, joined DATE, photo BLOB);
        CREATE TABLE orders (id INTEGER PRIMARY KEY, customer_id INTEGER, order_date TEXT, status TEXT, amount REAL, cancelled INTEGER);
        INSERT INTO regions VALUES (1, 'North'), (2, 'South');
    """)
    for i in range(1, 21):
        c.execute("INSERT INTO customers VALUES (?, ?, ?, ?, ?, ?)", (i, f"Customer {i}", f"98400{i:05d}", 1 + i % 2, "2026-01-15", b"\x00\x01"))
        c.execute("INSERT INTO orders VALUES (?, ?, ?, ?, ?, ?)",
                  (i, i, f"2026-{9 + i % 3:02d}-{1 + i % 27:02d}", "open" if i % 4 else "closed", 100.0 * i, 1 if i == 20 else 0))
    c.commit()
    c.close()
    (tmp_path / "datasets.json").write_text(json.dumps([
        {"tab": "customers", "key": ["id"], "secret": ["phone"],
         "sql": "SELECT {columns:customers:c}, r.name AS region FROM customers c LEFT JOIN regions r ON r.id = c.region_id",
         "expectRows": "SELECT COUNT(*) FROM customers",
         "rules": [{"name": "customer has a name", "sql": "SELECT COUNT(*) FROM customers WHERE name IS NULL"}]},
        {"tab": "orders", "key": ["id"],
         "sql": "SELECT o.id, o.customer_id, o.order_date, o.status, o.amount, r.name AS region FROM orders o "
                "JOIN customers c ON c.id = o.customer_id LEFT JOIN regions r ON r.id = c.region_id WHERE o.cancelled = 0",
         "expectRows": "SELECT COUNT(*) FROM orders WHERE cancelled = 0",
         "rules": [{"name": "big orders", "sql": "SELECT COUNT(*) FROM orders WHERE amount > 1500"}]},
        {"tab": "missing", "key": ["id"], "sql": "SELECT * FROM no_such_table", "expectRows": "SELECT COUNT(*) FROM no_such_table"},
    ]), encoding="utf-8")
    key = tmp_path / "encryption.key"
    SensitiveCipher.create_key_file(key)
    (tmp_path / "link-secret").write_text(SECRET.decode(), encoding="ascii")
    (tmp_path / "google-sa.json").write_text('{"client_email": "robot@test.iam.gserviceaccount.com"}', encoding="utf-8")
    s = Settings(name="Test App", instance="test-1", database_url=f"sqlite:///{db}", datasets_file=tmp_path / "datasets.json",
                 spreadsheet_id="x" * 40, encryption_key=key, link_secret_file=tmp_path / "link-secret",
                 google_key=tmp_path / "google-sa.json", dashboard_file=tmp_path / "dashboard.json")
    sheet = FakeStore()
    sheet.tabs["Sheet1"] = []
    monkeypatch.setattr("app.sheets.GoogleSheetStore", lambda *a, **k: sheet)
    from app.main import create_app
    client = TestClient(create_app(s, reload_settings=lambda: s))
    return s, client, sheet


def link(roles, sub="u1", **extra):
    payload = {"sub": sub, "name": "Test User", "roles": roles, "exp": int(time.time()) + 120, "jti": secrets.token_hex(16), **extra}
    return sign_token(payload, SECRET)


def sign_in(client, roles=("ADMIN",)):
    r = client.get("/analytics/auth", params={"t": link(list(roles)), "next": "/analytics/transfer"}, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/analytics/transfer"
    return r


def wait(client):
    for _ in range(200):
        job = client.post("/analytics/api/transfer/progress", headers=HDR).json()
        if job and job["Status"] != "running":
            return job
        time.sleep(0.05)
    raise AssertionError("transfer did not finish")


# ------------------------------------------------------------ sign-in

def test_link_signs_in_once(env):
    _, client, _ = env
    t = link(["ADMIN"])
    assert client.get("/analytics/auth", params={"t": t}, follow_redirects=False).status_code == 303
    again = client.get("/analytics/auth", params={"t": t}, follow_redirects=False)
    assert again.status_code == 401 and b"already used" in again.content


def test_bad_expired_and_long_links_are_refused(env):
    _, client, _ = env
    good = link(["ADMIN"])
    bad_sig = good[:-2] + ("AA" if not good.endswith("AA") else "BB")
    assert client.get("/analytics/auth", params={"t": bad_sig}).status_code == 401
    expired = sign_token({"sub": "u", "roles": [], "exp": int(time.time()) - 5, "jti": secrets.token_hex(16)}, SECRET)
    assert b"expired" in client.get("/analytics/auth", params={"t": expired}).content
    too_long = sign_token({"sub": "u", "roles": [], "exp": int(time.time()) + 3600, "jti": secrets.token_hex(16)}, SECRET)
    assert b"too long" in client.get("/analytics/auth", params={"t": too_long}).content
    wrong_key = sign_token({"sub": "u", "roles": [], "exp": int(time.time()) + 60, "jti": secrets.token_hex(16)}, b"other")
    assert client.get("/analytics/auth", params={"t": wrong_key}).status_code == 401


def test_next_cannot_leave_the_module(env):
    _, client, _ = env
    for bad in ("https://evil.example/", "//evil.example/x", "/analytics/..//evil", "/other/page"):
        r = client.get("/analytics/auth", params={"t": link(["ADMIN"]), "next": bad}, follow_redirects=False)
        assert r.headers["location"] == "/analytics/"


def test_pages_need_sign_in(env):
    _, client, _ = env
    r = client.get("/analytics/transfer")
    assert b"Open this page from" in r.content
    assert client.post("/analytics/api/transfer/state", headers=HDR).status_code == 401


def test_post_without_module_header_is_refused(env):
    _, client, _ = env
    sign_in(client)
    assert client.post("/analytics/api/transfer/state").status_code == 403


def test_non_admin_cannot_transfer(env):
    _, client, _ = env
    sign_in(client, roles=("EMPLOYEE",))
    assert client.post("/analytics/api/transfer/state", headers=HDR).json()["Error_"]
    r = client.post("/analytics/api/transfer/start", headers=HDR, json={"force": False, "checkOnly": False}).json()
    assert r["Ok"] is False


def test_theme_from_link_is_used_and_cleaned(env):
    _, client, _ = env
    t = link(["ADMIN"], theme={"mode": "dark", "palette": "emerald", "font": "<script>"})
    client.get("/analytics/auth", params={"t": t}, follow_redirects=False)
    page = client.get("/analytics/transfer").text
    assert 'data-theme="dark"' in page and 'data-palette="emerald"' in page and "<script>\"" not in page
    assert 'data-font="jakarta"' in page
    assert "Content-Security-Policy" in client.get("/analytics/transfer").headers


def test_static_files_cannot_escape(env):
    _, client, _ = env
    js = client.get("/analytics/static/transfer.js")
    assert js.status_code == 200 and js.headers["content-type"].startswith("text/javascript")
    assert client.get("/analytics/static/..%2Fconfig%2Fsettings.example.toml").status_code == 404
    assert client.get("/analytics/static/transfer.html").status_code == 404


# ------------------------------------------------------------ a whole run

def test_check_data_sends_nothing(env):
    _, client, sheet = env
    sign_in(client)
    assert client.post("/analytics/api/transfer/start", headers=HDR, json={"checkOnly": True}).json()["Ok"]
    job = wait(client)
    assert job["CheckOnly"] and job["Ok"] and "Nothing was sent" in job["Message"]
    assert list(sheet.tabs) == ["Sheet1"]
    skipped = [r for r in job["Results"] if r["Skipped"]]
    assert [r["Tab"] for r in skipped] == ["missing"]


def test_transfer_then_rerun(env):
    s, client, sheet = env
    sign_in(client)
    assert client.post("/analytics/api/transfer/start", headers=HDR, json={}).json()["Ok"]
    job = wait(client)
    assert job["Ok"], job["Message"]
    assert "Sheet1" not in sheet.tabs                        # the empty default tab is removed
    assert {"customers", "orders", "_meta"} <= set(sheet.tabs)
    cust = sheet.tabs["customers"]
    assert "photo" not in cust[0] and "region" in cust[0]   # binary column left out, join added
    phone = cust[0].index("phone")
    assert all(str(r[phone]).startswith("enc1:") for r in cust[1:])
    assert len(sheet.tabs["orders"]) == 20                   # header + 19 not cancelled
    assert {"customers", "orders"} <= sheet.header_styled and "_meta" in sheet.protected
    orders = next(r for r in job["Results"] if r["Tab"] == "orders")
    assert any("big orders" in w for w in orders["Warnings"])

    state = client.post("/analytics/api/transfer/state", headers=HDR).json()
    assert state["SheetUrl"].endswith("/edit") and "(passed)" in state["LastRun"]

    assert client.post("/analytics/api/transfer/start", headers=HDR, json={}).json()["Ok"]
    again = wait(client)
    assert again["Ok"] and all(r["Mode"] == "unchanged" for r in again["Results"] if not r["Skipped"])


def test_sheet_of_another_instance_is_refused(env):
    _, client, sheet = env
    sheet.tabs["_meta"] = [["instance", "someone-else"]]
    sign_in(client)
    client.post("/analytics/api/transfer/start", headers=HDR, json={})
    job = wait(client)
    assert not job["Ok"] and "someone-else" in job["Message"]
    assert "customers" not in sheet.tabs
