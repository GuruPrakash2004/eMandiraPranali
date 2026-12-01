from __future__ import annotations

import pytest

from app.core.config import get_settings
import app.core.security as sec
from app.core.security import SESSION_COOKIE, create_session, destroy_session


from ._routes import UNSAFE_TO_CALL, endpoints

PREFIX = get_settings().api_prefix
PROTECTED = [e for e in endpoints(PREFIX) if e.requires_auth and not e.path.startswith(UNSAFE_TO_CALL)]


@pytest.mark.parametrize("ep", PROTECTED, ids=lambda e: e.id)
def test_rejects_request_without_token(client, ep):
    body = {} if ep.method in ("POST", "PUT") else None
    r = client.request(ep.method, ep.url(PREFIX), json=body)
    assert r.status_code == 401, f"{ep.id} -> {r.status_code}: {r.text[:120]}"


@pytest.mark.parametrize("ep", PROTECTED[::12], ids=lambda e: e.id)
def test_rejects_unknown_session_id(client, ep):
    r = client.request(ep.method, ep.url(PREFIX), headers={"Cookie": f"{SESSION_COOKIE}=not-a-real-session"})
    assert r.status_code == 401


def _me(client, sid):
    return client.get(f"{PREFIX}/auth/me", headers={"Cookie": f"{SESSION_COOKIE}={sid}"})


def test_rejects_expired_session(client, db_ready):
    sid = create_session(1, None)
    sec._sessions[sid]["expires"] = 0  # already past
    assert _me(client, sid).status_code == 401


def test_rejects_destroyed_session(client, db_ready):
    sid = create_session(1, None)
    destroy_session(sid)
    assert _me(client, sid).status_code == 401


def test_rejects_session_for_unknown_user(client, db_ready):
    assert _me(client, create_session(99999999, None)).status_code == 401
