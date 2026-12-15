"""Build a one-time sign-in link to the migration/dashboard module (standard library only).

    return redirect(module_link(user.id, user.name, user.roles, "/transfer"))
"""
import base64
import hashlib
import hmac
import json
import os
import secrets
import time
from urllib.parse import quote


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def module_link(user_id, name, roles, page="/", theme=None, secret=None, base="/analytics"):
    """secret: the contents of secrets/link-secret (default: environment variable MD_LINK_SECRET).
    base: base_path in config/settings.toml."""
    key = (secret or os.environ["MD_LINK_SECRET"]).encode()
    payload = {"sub": str(user_id), "name": name, "roles": list(roles),
               "exp": int(time.time()) + 120, "jti": secrets.token_hex(16)}
    if theme:
        payload["theme"] = theme
    head = _b64(json.dumps({"alg": "HS256", "typ": "JWT"}).encode())
    body = _b64(json.dumps(payload).encode())
    sig = _b64(hmac.new(key, f"{head}.{body}".encode(), hashlib.sha256).digest())
    return f"{base}/auth?t={head}.{body}.{sig}&next={quote(base + page, safe='')}"
