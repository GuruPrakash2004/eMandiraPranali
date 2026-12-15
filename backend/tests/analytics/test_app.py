"""API rules and a whole transfer run, with a SQLite host database and the in-memory sheet.

The real router is mounted on a bare app; the signed-in user is replaced by `sign_in` (roles + id), because sign-in itself
belongs to the main app."""
import json
import sqlite3
import time

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine

from app.analytics import store, transfer
from app.analytics.cipher import SensitiveCipher
from app.analytics.config import Settings
from app.api.v1 import analytics as api
from app.services import analytics as svc

from tests.analytics.fakes import FakeStore

HDR = {}          # the main app's own login/CSRF rules apply now; kept so the tests read the same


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
    (tmp_path / "google-sa.json").write_text('{"client_email": "robot@test.iam.gserviceaccount.com"}', encoding="utf-8")
    s = Settings(name="Test App", instance="test-1", datasets_file=tmp_path / "datasets.json",
                 spreadsheet_id="x" * 40, encryption_key=key,
                 google_key=tmp_path / "google-sa.json", dashboard_file=tmp_path / "dashboard.json")
    sheet = FakeStore()
    sheet.tabs["Sheet1"] = []
    monkeypatch.setattr("app.analytics.sheets.GoogleSheetStore", lambda *a, **k: sheet)
    host = create_engine(f"sqlite:///{db}")
    monkeypatch.setattr(transfer, "get_engine", lambda: host)       # the host database the transfer reads
    monkeypatch.setattr(svc, "fresh_settings", lambda: s)
    app = FastAPI()
    app.state.user = svc.AUser("u1", "Test User", {"ADMIN"})
    app.dependency_overrides[api.auser] = lambda: app.state.user
    app.include_router(api.router, prefix="/api/v1")
    return s, TestClient(app), sheet


def sign_in(client, roles=("ADMIN",), sub="u1"):
    """Who the next requests come from (the main app's login is not under test here)."""
    client.app.state.user = svc.AUser(sub, "Test User", {r.upper() for r in roles})


def wait(client):
    for _ in range(200):
        job = client.post("/api/v1/analytics/transfer/progress").json()
        if job and job["Status"] != "running":
            return job
        time.sleep(0.05)
    raise AssertionError("transfer did not finish")


def test_non_admin_cannot_transfer(env):
    _, client, _ = env
    sign_in(client, roles=("EMPLOYEE",))
    assert client.post("/api/v1/analytics/transfer/state").json()["Error_"]
    r = client.post("/api/v1/analytics/transfer/start", json={"force": False, "checkOnly": False}).json()
    assert r["Ok"] is False


# ------------------------------------------------------------ a whole run

def test_check_data_sends_nothing(env):
    _, client, sheet = env
    sign_in(client)
    assert client.post("/api/v1/analytics/transfer/start", json={"checkOnly": True}).json()["Ok"]
    job = wait(client)
    assert job["CheckOnly"] and job["Ok"] and "Nothing was sent" in job["Message"]
    assert list(sheet.tabs) == ["Sheet1"]
    skipped = [r for r in job["Results"] if r["Skipped"]]
    assert [r["Tab"] for r in skipped] == ["missing"]


def test_transfer_then_rerun(env):
    s, client, sheet = env
    sign_in(client)
    assert client.post("/api/v1/analytics/transfer/start", json={}).json()["Ok"]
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

    state = client.post("/api/v1/analytics/transfer/state").json()
    assert state["SheetUrl"].endswith("/edit") and "(passed)" in state["LastRun"]

    assert client.post("/api/v1/analytics/transfer/start", json={}).json()["Ok"]
    again = wait(client)
    assert again["Ok"] and all(r["Mode"] == "unchanged" for r in again["Results"] if not r["Skipped"])


def test_sheet_of_another_instance_is_refused(env):
    _, client, sheet = env
    sheet.tabs["_meta"] = [["instance", "someone-else"]]
    sign_in(client)
    client.post("/api/v1/analytics/transfer/start", json={})
    job = wait(client)
    assert not job["Ok"] and "someone-else" in job["Message"]
    assert "customers" not in sheet.tabs
