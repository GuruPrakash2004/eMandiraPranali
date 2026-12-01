"""The module's own small database (data/module.db, SQLite): run history, used sign-in links, PINs, access requests
and the audit log. Nothing is written to the host's database."""
from __future__ import annotations

import sqlite3
import threading
import time
from contextlib import contextmanager

from .config import ROOT

DB_FILE = ROOT / "data" / "module.db"
_lock = threading.Lock()

SCHEMA = """
CREATE TABLE IF NOT EXISTS runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    instance TEXT NOT NULL,
    started_on TEXT NOT NULL,
    finished_on TEXT,
    status TEXT NOT NULL DEFAULT 'running',
    started_by TEXT,
    summary TEXT
);
CREATE TABLE IF NOT EXISTS used_tokens (
    jti TEXT PRIMARY KEY,
    expires INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS pins (
    user_id TEXT PRIMARY KEY,
    salt BLOB,
    hash BLOB,
    iterations INTEGER,
    fail_count INTEGER NOT NULL DEFAULT 0,
    locked_until INTEGER,
    set_on TEXT
);
CREATE TABLE IF NOT EXISTS requests (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id TEXT NOT NULL,
    user_name TEXT NOT NULL,
    permission TEXT NOT NULL,
    reason TEXT NOT NULL,
    hours INTEGER NOT NULL,
    status TEXT NOT NULL DEFAULT 'PENDING',
    requested_on TEXT NOT NULL,
    decided_by TEXT,
    decided_on TEXT,
    note TEXT,
    expires INTEGER
);
CREATE TABLE IF NOT EXISTS app_settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL,
    changed_on TEXT NOT NULL,
    changed_by TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS insights_model (
    instance TEXT PRIMARY KEY,
    as_of TEXT NOT NULL,
    trained_on TEXT NOT NULL,
    body TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS audit (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    at TEXT NOT NULL,
    user_id TEXT NOT NULL,
    user_name TEXT NOT NULL,
    action TEXT NOT NULL,
    detail TEXT NOT NULL DEFAULT ''
);
"""


@contextmanager
def connect():
    DB_FILE.parent.mkdir(exist_ok=True)
    with _lock:
        conn = sqlite3.connect(DB_FILE)
        try:
            conn.executescript(SCHEMA)
            yield conn
            conn.commit()
        finally:
            conn.close()


def now_text() -> str:
    return time.strftime("%Y-%m-%d %H:%M:%S")


def add_run(instance: str, started_by: str) -> int:
    with connect() as c:
        return c.execute("INSERT INTO runs (instance, started_on, started_by) VALUES (?, ?, ?)",
                         (instance, now_text(), started_by)).lastrowid


def end_run(run_id: int, status: str, summary: str) -> None:
    with connect() as c:
        c.execute("UPDATE runs SET finished_on = ?, status = ?, summary = ? WHERE id = ?", (now_text(), status, summary, run_id))


def last_run_text(instance: str) -> str:
    with connect() as c:
        # a run left "running" by a restart is shown as interrupted
        row = c.execute("SELECT started_on, status FROM runs WHERE instance = ? ORDER BY id DESC LIMIT 1", (instance,)).fetchone()
    if not row:
        return ""
    started, status = row
    return time.strftime("%d-%b-%Y %H:%M", time.strptime(started, "%Y-%m-%d %H:%M:%S")) + f" ({status})"


def mark_interrupted() -> None:
    """At start-up: a run still marked running was stopped by a restart."""
    with connect() as c:
        c.execute("UPDATE runs SET status = 'interrupted', finished_on = ? WHERE status = 'running'", (now_text(),))


def audit(user_id: str, user_name: str, action: str, detail: str = "") -> None:
    """Who did what: transfers, PIN changes and failures, confidential details shown, requests and decisions.
    Never holds a PIN or a confidential value."""
    with connect() as c:
        c.execute("INSERT INTO audit (at, user_id, user_name, action, detail) VALUES (?, ?, ?, ?, ?)",
                  (now_text(), user_id, user_name, action, detail[:1000]))


def audit_recent(limit: int = 200) -> list[dict]:
    with connect() as c:
        rows = c.execute("SELECT at, user_id, user_name, action, detail FROM audit ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
    return [{"At": r[0], "UserId": r[1], "User": r[2], "Action": r[3], "Detail": r[4]} for r in rows]


# ------------------------------------------------------------ settings page

EDITABLE = ("spreadsheet", "encrypt", "cache_minutes", "header_color", "daily_at", "auto_last_day")


def setting_overrides() -> dict[str, str]:
    """Values saved on the settings page; they win over config/settings.toml."""
    if not DB_FILE.exists():
        return {}
    with connect() as c:
        return dict(c.execute("SELECT key, value FROM app_settings").fetchall())


def save_settings(values: dict[str, str], by: str) -> None:
    with connect() as c:
        for k, v in values.items():
            if k in EDITABLE:
                c.execute("INSERT INTO app_settings (key, value, changed_on, changed_by) VALUES (?, ?, ?, ?) "
                          "ON CONFLICT(key) DO UPDATE SET value = excluded.value, changed_on = excluded.changed_on, "
                          "changed_by = excluded.changed_by", (k, str(v), now_text(), by))


# ------------------------------------------------------------ access requests

def add_request(user_id: str, user_name: str, permission: str, reason: str, hours: int) -> int:
    with connect() as c:
        return c.execute("INSERT INTO requests (user_id, user_name, permission, reason, hours, requested_on) VALUES (?, ?, ?, ?, ?, ?)",
                         (user_id, user_name, permission, reason, hours, now_text())).lastrowid


def has_open_request(user_id: str, permission: str) -> bool:
    with connect() as c:
        return c.execute("SELECT COUNT(*) FROM requests WHERE user_id = ? AND permission = ? AND (status = 'PENDING' OR "
                         "(status = 'APPROVED' AND expires > ?))", (user_id, permission, int(time.time()))).fetchone()[0] > 0


def permission_name(permission: str) -> str:
    if permission == "confidential":
        return "Confidential details"
    return f"Names and details in {permission[6:]}" if permission.startswith("named:") else permission


def _request_row(r) -> dict:
    return {"RequestID": r[0], "UserId": r[1], "Requester": r[2], "Permission": r[3], "PermissionName": permission_name(r[3]),
            "Reason": r[4], "Hours": r[5],
            "Status": r[6], "RequestedOn": r[7][:16], "DecidedBy": r[8] or "", "Note": r[9] or ""}


_REQUEST_COLUMNS = "id, user_id, user_name, permission, reason, hours, status, requested_on, decided_by, note"


def my_requests(user_id: str, limit: int = 20) -> list[dict]:
    with connect() as c:
        rows = c.execute(f"SELECT {_REQUEST_COLUMNS} FROM requests WHERE user_id = ? ORDER BY id DESC LIMIT ?", (user_id, limit)).fetchall()
    return [_request_row(r) for r in rows]


def pending_requests() -> list[dict]:
    with connect() as c:
        rows = c.execute(f"SELECT {_REQUEST_COLUMNS} FROM requests WHERE status = 'PENDING' ORDER BY id").fetchall()
    return [_request_row(r) for r in rows]


def get_request(request_id: int) -> dict | None:
    with connect() as c:
        r = c.execute(f"SELECT {_REQUEST_COLUMNS} FROM requests WHERE id = ?", (request_id,)).fetchone()
    return _request_row(r) if r else None


def decide_request(request_id: int, approve: bool, decided_by: str, note: str) -> bool:
    """False when it was already decided. An approved request runs from now for its hours."""
    with connect() as c:
        hours = c.execute("SELECT hours FROM requests WHERE id = ? AND status = 'PENDING'", (request_id,)).fetchone()
        if not hours:
            return False
        c.execute("UPDATE requests SET status = ?, decided_by = ?, decided_on = ?, note = ?, expires = ? WHERE id = ?",
                  ("APPROVED" if approve else "REJECTED", decided_by, now_text(), note[:500],
                   int(time.time()) + hours[0] * 3600 if approve else None, request_id))
        return True


def grants(user_id: str) -> set[str]:
    """Permissions from approved requests that have not run out."""
    with connect() as c:
        rows = c.execute("SELECT permission FROM requests WHERE user_id = ? AND status = 'APPROVED' AND expires > ?",
                         (user_id, int(time.time()))).fetchall()
    return {r[0] for r in rows}


def use_token_once(jti: str, expires: int) -> bool:
    """False when this sign-in link was used before."""
    with connect() as c:
        c.execute("DELETE FROM used_tokens WHERE expires < ?", (int(time.time()),))
        try:
            c.execute("INSERT INTO used_tokens (jti, expires) VALUES (?, ?)", (jti, expires))
            return True
        except sqlite3.IntegrityError:
            return False


# ------------------------------------------------------------ management insights (trained model)

def get_model(instance: str) -> dict | None:
    import json
    with connect() as c:
        row = c.execute("SELECT body FROM insights_model WHERE instance = ?", (instance,)).fetchone()
    try:
        return json.loads(row[0]) if row else None
    except ValueError:
        return None


def save_model(instance: str, model: dict) -> None:
    import json
    with connect() as c:
        c.execute("INSERT INTO insights_model (instance, as_of, trained_on, body) VALUES (?, ?, ?, ?) "
                  "ON CONFLICT(instance) DO UPDATE SET as_of = excluded.as_of, trained_on = excluded.trained_on, body = excluded.body",
                  (instance, str(model.get("as_of", "")), model.get("trained_at", now_text()), json.dumps(model)))


def model_info(instance: str) -> dict:
    """What the status page shows: when the model was last trained and from how many rows."""
    m = get_model(instance)
    return {} if not m else {"trained_at": m.get("trained_at", ""), "rows": m.get("rows", 0), "first_month": m.get("first_month", ""),
                             "last_month": m.get("last_month", ""), "backtest": m.get("backtest")}


def last_run() -> dict:
    with connect() as c:
        row = c.execute("SELECT started_on, finished_on, status FROM runs ORDER BY id DESC LIMIT 1").fetchone()
    return {} if not row else {"started_on": row[0], "finished_on": row[1], "status": row[2]}
