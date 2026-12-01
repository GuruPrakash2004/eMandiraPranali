"""Seva Analytics: status for the hub page and the one-time sign-in link to the sidecar (see services/analytics_link.py)."""
from __future__ import annotations

import httpx
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, status

from app.core import audit
from app.core.config import get_settings
from app.core.db import get_engine, with_transaction
from app.core.security import CurrentUser, get_current_user
from app.services import analytics_link as svc

router = APIRouter(prefix="/analytics", tags=["analytics"])


def _module_health() -> dict:
    try:
        r = httpx.get(get_settings().analytics_url.rstrip("/") + "/analytics/health", timeout=2.0)
        ok = r.status_code == 200
        info = r.json() if ok and r.headers.get("content-type", "").startswith("application/json") else {}
        return {"reachable": ok, "info": info}
    except Exception:  # noqa: BLE001 - "down" is a normal state, shown on the hub
        return {"reachable": False, "info": {}}


@router.get("/status")
def get_status(user: CurrentUser = Depends(get_current_user)):
    h = _module_health()
    return {"configured": svc.configured(), "reachable": h["reachable"], "is_admin": svc.is_admin(user), "info": h["info"]}


@router.get("/link")
def get_link(
    background: BackgroundTasks,
    page: str = Query("/"),
    theme: str | None = Query(None),
    embed: bool = Query(False),
    user: CurrentUser = Depends(get_current_user),
):
    if page not in svc.PAGES:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Unknown page")
    if page != "/" and not svc.is_admin(user):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only ADMIN can open the transfer and settings pages")
    if not svc.configured():
        raise HTTPException(status.HTTP_409_CONFLICT, "Seva Analytics is not set up: MD_LINK_SECRET is empty in backend/.env")
    if svc.is_admin(user):
        url = svc.build_link(None, user, page, theme, embed)
    else:
        with get_engine().connect() as conn:         # a role name has to be looked up
            url = svc.build_link(conn, user, page, theme, embed)
    background.add_task(_audit, user.user_code, page)
    return {"url": url}


def _audit(user_code: str, page: str) -> None:
    """Written after the link has been returned, so a slow database never keeps the user waiting."""
    try:
        with with_transaction() as conn:
            audit.record(conn, entity="SevaAnalytics", entity_id=page, action="V", user_code=user_code, details="opened Seva Analytics")
    except Exception:  # noqa: BLE001 - the audit trail must not break opening the page
        pass
