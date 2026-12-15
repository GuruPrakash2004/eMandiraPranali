"""Same-origin reverse proxy: /analytics/* -> the Seva Analytics sidecar (ANALYTICS_URL).

Production here has no IIS/nginx in front, so the backend forwards the one path itself. The module's own sign-in and cookie
(path=/analytics) pass through untouched. Mounted at the app root, before the SPA catch-all route.
"""
from __future__ import annotations

import httpx
from fastapi import APIRouter, Request, Response
from fastapi.responses import JSONResponse

from app.core.config import get_settings

router = APIRouter(include_in_schema=False)

_HOP = {"connection", "keep-alive", "proxy-authenticate", "proxy-authorization", "te", "trailers", "transfer-encoding", "upgrade", "host", "content-length", "content-encoding"}
_METHODS = ["GET", "HEAD", "POST", "PUT", "DELETE"]
_client: httpx.AsyncClient | None = None


def _get_client() -> httpx.AsyncClient:
    global _client
    if _client is None:
        _client = httpx.AsyncClient(timeout=httpx.Timeout(120.0, connect=3.0), follow_redirects=False)
    return _client


@router.api_route("/analytics", methods=_METHODS)
@router.api_route("/analytics/{path:path}", methods=_METHODS)
async def forward(request: Request, path: str = ""):
    target = get_settings().analytics_url.rstrip("/") + "/analytics" + ("/" + path if path else "/")
    headers = {k: v for k, v in request.headers.items() if k.lower() not in _HOP and k.lower() != "accept-encoding"}
    headers["x-forwarded-proto"] = request.url.scheme
    headers["x-forwarded-host"] = request.headers.get("host", "")
    try:
        up = await _get_client().request(request.method, target, params=request.query_params, content=await request.body(), headers=headers)
    except httpx.HTTPError:
        return JSONResponse(status_code=503, content={"detail": "Seva Analytics is not running. Ask an administrator to start the analytics service.", "code": "ANALYTICS_DOWN"})
    out = Response(content=up.content, status_code=up.status_code)
    for k, v in up.headers.multi_items():
        if k.lower() in _HOP:
            continue
        if k.lower() == "set-cookie":
            out.headers.append("set-cookie", v)
        else:
            out.headers[k] = v
    return out
