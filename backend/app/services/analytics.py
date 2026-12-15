"""Seva Analytics inside the main app (formerly the separate sidecar in backend/analytics_service/).

Copies this temple's database to a Google Sheet (transfer) and draws the dashboard from that sheet only. The engine lives
in `app/analytics/`; this module is the glue: who the signed-in user is for the engine (id, name, roles from the app's own
login and MstRole), fresh settings per call, and the dashboard screen. No sign-in link, no second cookie, no second service.
The engine's own state (run history, PINs, requests, audit) stays in `app/analytics/data/module.db`; the temple database is
only ever read, with the SELECTs written in `app/analytics/config/datasets.json`.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from sqlalchemy import text
from sqlalchemy.engine import Connection

from app.analytics import dashboard_config, scheduler, sheetdata, store
from app.analytics.cipher import SensitiveCipher
from app.analytics.config import Settings, load_datasets, load_settings
from app.analytics.dashboard import Query, Screen, Viewer
from app.analytics.engine import cell_context, key_of
from app.core import capabilities
from app.core.security import CurrentUser

_ROLE_COLUMNS = ("RoleName", "RoleCode", "ROLE")  # the first one this temple's MstRole has
NOT_ALLOWED = "Only the Admin, or a role allowed to transfer data, can use this."


@dataclass
class AUser:
    """The engine's view of the signed-in user."""
    id: str
    name: str
    roles: set[str] = field(default_factory=set)

    def has_any(self, roles: set[str]) -> bool:
        return bool(self.roles & roles)


def is_admin_code(user: CurrentUser) -> bool:
    return user.user_code.strip().upper() == "ADMIN"


def role_name(conn: Connection, role_id: int) -> str:
    for col in _ROLE_COLUMNS:
        if capabilities.has_col("MstRole", col):
            row = conn.execute(text(f"SELECT {col} FROM MstRole WHERE RoleID = :r"), {"r": role_id}).first()
            if row and str(row[0] or "").strip():
                return str(row[0]).strip().upper()
    return f"ROLE{role_id}"


def make_user(conn: Connection, user: CurrentUser) -> AUser:
    if is_admin_code(user):                       # ADMIN: no extra database round trips
        return AUser(str(user.user_id), user.user_code, {"ADMIN"})
    row = conn.execute(text("SELECT UserName FROM MstUser WHERE UserID = :id"), {"id": user.user_id}).first()
    name = str((row[0] if row and row[0] else user.user_code) or user.user_code).strip()
    return AUser(str(user.user_id), name, {role_name(conn, user.role_id)})


def fresh_settings() -> Settings:
    """Re-read each time, so a changed config file or a saved setting needs no restart."""
    return load_settings()


def is_admin(s: Settings, u: AUser) -> bool:
    return u.has_any(s.admin_roles)


def can_transfer(s: Settings, u: AUser) -> bool:
    return u.has_any(s.admin_roles | s.transfer_roles)


def load_dashboard():
    """(settings, config, datasets) or a {"Error_": ...} answer."""
    fresh = fresh_settings()
    if not fresh.spreadsheet_id or not fresh.google_key.exists():
        return {"Error_": "The Google Sheet is not set up yet. Ask the administrator to finish the settings."}
    try:
        datasets = load_datasets(fresh.datasets_file) if fresh.datasets_file.exists() else []
        cfg = dashboard_config.load(fresh.dashboard_file, {d.tab: d.secret for d in datasets})
    except dashboard_config.DashboardConfigError as e:
        return {"Error_": str(e)}
    except ValueError as e:
        return {"Error_": f"datasets.json: {e}"}
    return fresh, cfg, datasets


def build_screen(view: str, filters: dict[str, str], user: AUser, refresh: bool = False, reveal: str = ""):
    loaded = load_dashboard()
    if isinstance(loaded, dict):
        return loaded
    fresh, cfg, datasets = loaded
    admin = is_admin(fresh, user)
    try:
        from app.analytics import sheets
        minutes = fresh.cache_minutes if fresh.cache_minutes is not None else cfg.cache_minutes
        snap = sheetdata.load(fresh.instance, dashboard_config.used_tabs(cfg), minutes,
                              lambda: sheets.GoogleSheetStore(fresh.spreadsheet_id, fresh.google_key, fresh.header_color),
                              force=refresh and admin)
    except Exception as e:                       # noqa: BLE001 - shown on the page
        return {"Error_": f"The Google Sheet could not be read: {e}"}
    if not any(t.rows for t in snap.tabs.values()):
        # a new or cleared sheet: the page says what to do instead of drawing empty charts
        return {"Error_": "", "Empty": True, "CanTransfer": can_transfer(fresh, user)}
    decrypt = None
    if reveal and fresh.encryption_key.exists():
        cipher = SensitiveCipher.load(fresh.encryption_key)
        by_tab = {d.tab.lower(): d for d in datasets}

        def decrypt(tab: str, column: str, row: list):
            d, t = by_tab.get(tab.lower()), snap.tabs.get(tab.lower())
            if d is None or t is None or any(k not in t.index for k in d.key):
                return None
            return cipher.try_decrypt(row[t.index[column]], cell_context(d.tab, column, key_of(row, [t.index[k] for k in d.key])))
    viewer = Viewer(roles=user.roles, admin=admin, grants=store.grants(user.id),
                    secrets={d.tab.lower(): {c.lower() for c in d.secret} for d in datasets} if fresh.encrypt else {},
                    reveal=reveal, decrypt=decrypt)
    q = Query(view=view, filters=dict(filters))
    return Screen(cfg, snap, q, user.roles, can_refresh=admin, viewer=viewer, instance=fresh.instance,
                  retrain=refresh and admin).build()


def approver(s: Settings, user: AUser, cfg) -> bool:
    return is_admin(s, user) or user.has_any(cfg.access.approvers)


def start_background() -> None:
    """Called once from the app's start-up: interrupted runs are marked, and the daily transfer clock starts."""
    store.mark_interrupted()
    scheduler.start(fresh_settings)
