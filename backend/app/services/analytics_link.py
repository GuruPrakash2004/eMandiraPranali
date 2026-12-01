"""One-time sign-in link to the Seva Analytics sidecar (backend/analytics_service/, port of host-snippets/python.py).

The module trusts a short HS256 token from this app: user id, name, roles, expiry, one-time id. The secret is MD_LINK_SECRET
in .env (the same text as the module's secrets/link-secret). Nothing here touches the temple database except reading names.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
import time
from urllib.parse import quote

from sqlalchemy import text
from sqlalchemy.engine import Connection

from app.core import capabilities
from app.core.config import get_settings
from app.core.security import CurrentUser

BASE = "/analytics"
PAGES = {"/", "/transfer", "/settings"}  # where a link may land; /transfer and /settings are admin-only inside the module
_ROLE_COLUMNS = ("RoleName", "RoleCode", "ROLE")  # fixed list: the first one this temple's MstRole has


def configured() -> bool:
    return bool(get_settings().md_link_secret.strip())


def is_admin(user: CurrentUser) -> bool:
    return user.user_code.strip().upper() == "ADMIN"


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def role_name(conn: Connection, role_id: int) -> str:
    """The user's role name from MstRole (column varies by temple); ROLE<id> when none is found."""
    for col in _ROLE_COLUMNS:
        if capabilities.has_col("MstRole", col):
            row = conn.execute(text(f"SELECT {col} FROM MstRole WHERE RoleID = :r"), {"r": role_id}).first()
            if row and str(row[0] or "").strip():
                return str(row[0]).strip().upper()
    return f"ROLE{role_id}"


def build_link(conn: Connection | None, user: CurrentUser, page: str = "/", theme: str | None = None, embed: bool = False) -> str:
    if not configured():
        raise RuntimeError("MD_LINK_SECRET is not set")
    if page not in PAGES:
        page = "/"
    if conn is None:                       # ADMIN: no database round trip (the host's database is a network hop away)
        name, roles = user.user_code, ["ADMIN"]
    else:
        row = conn.execute(text("SELECT UserName FROM MstUser WHERE UserID = :id"), {"id": user.user_id}).first()
        name = (row[0] if row and row[0] else user.user_code) or user.user_code
        roles = ["ADMIN"] if is_admin(user) else [role_name(conn, user.role_id)]
    payload = {"sub": str(user.user_id), "name": str(name).strip(), "roles": roles, "exp": int(time.time()) + 120, "jti": secrets.token_hex(16)}
    payload["theme"] = {"palette": "temple", **({"mode": theme} if theme in ("light", "dark") else {})}  # the module's own e-Mandira maroon/gold palette
    head = _b64(json.dumps({"alg": "HS256", "typ": "JWT"}).encode())
    body = _b64(json.dumps(payload).encode())
    sig = _b64(hmac.new(get_settings().md_link_secret.strip().encode(), f"{head}.{body}".encode(), hashlib.sha256).digest())
    target = BASE + page + ("?embed=1" if embed else "")   # embed: shown inside e-Mandira's own page (no second header)
    return f"{BASE}/auth?t={head}.{body}.{sig}&next={quote(target, safe='')}"
