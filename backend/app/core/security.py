from __future__ import annotations

import secrets
import threading
import time
from dataclasses import dataclass

from fastapi import Depends, HTTPException, Request, Response, status
from sqlalchemy import text
from sqlalchemy.engine import Connection

from app.core import capabilities
from app.core.config import get_settings
from app.core.db import get_conn
from app.meta import menu as meta_menu

SESSION_COOKIE = "vt_session"


@dataclass
class CurrentUser:
    user_id: int
    user_code: str
    role_id: int
    fin_year_id: int | None


# Server-side sessions: random id -> {user_id, fy, expires}. Held in memory (no DB table may be created for this),
# so a backend restart signs everyone out and the app must run as a single worker process.
_sessions: dict[str, dict] = {}
_lock = threading.Lock()


def _ttl() -> float:
    return get_settings().session_minutes * 60.0


def create_session(user_id: int, fy_id: int | None) -> str:
    sid = secrets.token_urlsafe(32)
    now = time.monotonic()
    with _lock:
        for k in [k for k, v in _sessions.items() if v["expires"] <= now]:  # sweep expired
            del _sessions[k]
        _sessions[sid] = {"user_id": user_id, "fy": fy_id, "expires": now + _ttl()}
    return sid


def destroy_session(sid: str | None) -> None:
    if sid:
        with _lock:
            _sessions.pop(sid, None)


def set_session_fy(sid: str | None, fy_id: int) -> None:
    with _lock:
        if sid and sid in _sessions:
            _sessions[sid]["fy"] = fy_id


def _lookup(sid: str | None) -> dict | None:
    """Return the live session (sliding expiry: each request extends it), or None."""
    if not sid:
        return None
    now = time.monotonic()
    with _lock:
        sess = _sessions.get(sid)
        if sess is None or sess["expires"] <= now:
            _sessions.pop(sid, None)
            return None
        sess["expires"] = now + _ttl()
        return dict(sess)


def set_session_cookie(response: Response, request: Request, sid: str) -> None:
    response.set_cookie(
        SESSION_COOKIE, sid, httponly=True, samesite="lax", path="/",
        secure=request.url.scheme == "https",  # plain-http LAN installs must still work
    )


def clear_session_cookie(response: Response) -> None:
    response.delete_cookie(SESSION_COOKIE, path="/")


def get_current_user(request: Request, conn: Connection = Depends(get_conn)) -> CurrentUser:
    sess = _lookup(request.cookies.get(SESSION_COOKIE))
    if sess is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Not authenticated")
    row = conn.execute(
        text("SELECT UserID, UserCode, RoleID, Inactive FROM MstUser WHERE UserID = :id"),
        {"id": sess["user_id"]},
    ).mappings().first()
    if row is None or (row["Inactive"] or "N").strip().upper() == "Y":
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "User not found or inactive")
    return CurrentUser(
        user_id=row["UserID"],
        user_code=row["UserCode"],
        role_id=row["RoleID"] or 0,
        fin_year_id=sess["fy"],
    )


def _check_right(conn: Connection, user: CurrentUser, doc_id: int, position: int) -> CurrentUser:
    if not capabilities.doc_available(doc_id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not available in this database")
    menu_item_id = meta_menu.resolve_menu_item_id(conn, doc_id)
    if menu_item_id is None:
        # No menu entry (e.g. an internal doc) — allow, rights are enforced
        # at the owning screen's menu item instead.
        return user
    rights = meta_menu.get_rights_string(
        conn, user_id=user.user_id, role_id=user.role_id, user_code=user.user_code, menu_item_id=menu_item_id
    )
    if not meta_menu.has_right(rights, position):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Access Denied")
    return user


def check_right(conn: Connection, user: CurrentUser, doc_id: int, position: int) -> CurrentUser:
    """Inline form of `require_right` for routes whose DocID arrives in the body or query."""
    return _check_right(conn, user, doc_id, position)


def require_right(doc_id: int, position: int):
    """
    Dependency factory for screens with a FIXED DocID (Seva=1263, Hall=1281,
    Payment Voucher=1224, ...): 403s unless the current user's rights string
    has '1' at `position` for the menu item that owns `doc_id` (see
    meta/menu.py for the 12 legacy positions — RIGHT_ADD, RIGHT_EDIT, ...
    RIGHT_OPT5). `doc_id` is a plain int baked in at route-registration time.
    """

    def _dep(user: CurrentUser = Depends(get_current_user), conn: Connection = Depends(get_conn)) -> CurrentUser:
        return _check_right(conn, user, doc_id, position)

    return _dep


def require_right_for_form(form_key: str, position: int, *, by: str = "form"):
    """Like `require_right`, for screens that have no DocID: the menu item is found by its legacy form name (MstMenu.FrmName),
    or by caption (`by="caption"`) for the few legacy rows that carry no form name."""

    def _dep(user: CurrentUser = Depends(get_current_user), conn: Connection = Depends(get_conn)) -> CurrentUser:
        menu_item_id = meta_menu.resolve_menu_item_by_caption(conn, form_key) if by == "caption" else meta_menu.resolve_menu_item_by_form(conn, form_key)
        if menu_item_id is None:
            return user  # no menu entry for it in this database
        rights = meta_menu.get_rights_string(conn, user_id=user.user_id, role_id=user.role_id, user_code=user.user_code, menu_item_id=menu_item_id)
        if not meta_menu.has_right(rights, position):
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Access Denied")
        return user

    return _dep


def require_right_from_path(position: int):
    """
    Same check as `require_right`, but for routes where the DocID is itself a
    path parameter (the generic masters endpoints, `/masters/{doc_id}/...`).
    FastAPI fills `doc_id` here from the enclosing route's path parameter of
    the same name — this dependency must only be used on routes that declare
    `doc_id` in their path.
    """

    def _dep(doc_id: int, user: CurrentUser = Depends(get_current_user), conn: Connection = Depends(get_conn)) -> CurrentUser:
        return _check_right(conn, user, doc_id, position)

    return _dep
