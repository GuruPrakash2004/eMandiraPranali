"""Sign-in through a signed link from the host application (no second password).

The host, where the user is already signed in, builds a short-lived token with the shared secret
(secrets/link-secret) and sends the browser to  <base_path>/auth?t=<token>&next=<page>.
Token = a standard JWT, HS256: {"sub": user id, "name": display name, "roles": [...], "exp": unix time,
"jti": random id, optional "theme": {"mode": "light|dark", "palette": "...", "font": "..."}}.
Each token works once and for a few minutes. The module then keeps its own signed, HttpOnly session cookie.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import time
from dataclasses import dataclass, field

from . import store

COOKIE = "md_session"
_THEME_MODES = {"light", "dark"}


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _unb64(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def sign_token(payload: dict, secret: bytes) -> str:
    """What the host snippets do (also used by the tests and the 'make-link' command)."""
    head = _b64(json.dumps({"alg": "HS256", "typ": "JWT"}, separators=(",", ":")).encode())
    body = _b64(json.dumps(payload, separators=(",", ":")).encode())
    sig = _b64(hmac.new(secret, f"{head}.{body}".encode("ascii"), hashlib.sha256).digest())
    return f"{head}.{body}.{sig}"


class LinkError(Exception):
    pass


@dataclass
class User:
    id: str
    name: str
    roles: set[str] = field(default_factory=set)
    theme: dict = field(default_factory=dict)
    expires: int = 0

    def has_any(self, roles: set[str]) -> bool:
        return bool(self.roles & roles)


def _clean_theme(raw) -> dict:
    if not isinstance(raw, dict):
        return {}
    out = {}
    if raw.get("mode") in _THEME_MODES:
        out["mode"] = raw["mode"]
    for k in ("palette", "font"):
        v = str(raw.get(k, ""))
        if v.isalnum() and len(v) <= 20:
            out[k] = v
    return out


def read_link_token(token: str, secret: bytes, max_minutes: int) -> User:
    try:
        head, body, sig = token.split(".")
        expected = _b64(hmac.new(secret, f"{head}.{body}".encode("ascii"), hashlib.sha256).digest())
        if not hmac.compare_digest(sig, expected):
            raise LinkError("The link's signature is wrong.")
        if json.loads(_unb64(head)).get("alg") != "HS256":
            raise LinkError("The link uses an unsupported signature.")
        p = json.loads(_unb64(body))
    except LinkError:
        raise
    except (ValueError, TypeError) as e:
        raise LinkError("The link is damaged.") from e
    now = int(time.time())
    exp = int(p.get("exp", 0))
    if exp < now:
        raise LinkError("The link has expired. Open the page again from the application.")
    if exp > now + max_minutes * 60 + 30:
        raise LinkError("The link is valid for too long; the host must use a short expiry.")
    jti, sub = str(p.get("jti", "")), str(p.get("sub", "")).strip()
    if len(jti) < 16 or not sub:
        raise LinkError("The link is missing its user or one-time id.")
    if not store.use_token_once(jti, exp):
        raise LinkError("This link was already used. Open the page again from the application.")
    roles = p.get("roles", [])
    return User(id=sub, name=str(p.get("name", sub))[:100],
                roles={str(r).upper() for r in (roles if isinstance(roles, list) else [roles])},
                theme=_clean_theme(p.get("theme")))


# ------------------------------------------------------------ session cookie

def _session_key(secret: bytes) -> bytes:
    return hmac.new(secret, b"md-session-cookie", hashlib.sha256).digest()


def make_session(user: User, secret: bytes, hours: int) -> str:
    data = {"id": user.id, "name": user.name, "roles": sorted(user.roles), "theme": user.theme,
            "exp": int(time.time()) + hours * 3600}
    body = _b64(json.dumps(data, separators=(",", ":")).encode())
    return body + "." + _b64(hmac.new(_session_key(secret), body.encode("ascii"), hashlib.sha256).digest())


def read_session(cookie: str | None, secret: bytes) -> User | None:
    if not cookie or "." not in cookie:
        return None
    body, sig = cookie.rsplit(".", 1)
    expected = _b64(hmac.new(_session_key(secret), body.encode("ascii"), hashlib.sha256).digest())
    if not hmac.compare_digest(sig, expected):
        return None
    try:
        d = json.loads(_unb64(body))
    except ValueError:
        return None
    if int(d.get("exp", 0)) < time.time():
        return None
    return User(id=d["id"], name=d["name"], roles=set(d.get("roles", [])), theme=d.get("theme", {}), expires=d["exp"])
