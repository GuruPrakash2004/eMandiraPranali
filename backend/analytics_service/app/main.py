"""The module's web service. Run:  uv run python -m app   (listens on settings host:port, under settings base_path).

The host app's web server forwards <base_path>/ to it, so pages and the host share one origin."""
from __future__ import annotations

import html
import re
from pathlib import Path

from fastapi import APIRouter, Depends, FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse, Response
from pydantic import BaseModel

from . import dashboard_config, pins, scheduler, sheetdata, store, transfer
from .cipher import SensitiveCipher
from .engine import cell_context, key_of
from .auth import COOKIE, LinkError, User, make_session, read_link_token, read_session
from .config import ROOT, Settings, load_datasets, load_settings, parse_sheet
from .dashboard import Query, Screen, Viewer

WEB = ROOT / "web"
STATIC_TYPES = {".css": "text/css; charset=utf-8", ".js": "text/javascript; charset=utf-8", ".svg": "image/svg+xml",
                ".png": "image/png", ".woff2": "font/woff2"}
NOT_ALLOWED = "Only the Admin, or a role allowed to transfer data, can use this."
CSP = ("default-src 'self'; script-src 'self'; style-src 'self' https://fonts.googleapis.com; "
       "font-src https://fonts.gstatic.com; img-src 'self' data:; connect-src 'self'; frame-ancestors 'self'; "
       "base-uri 'none'; form-action 'self'")


class ScreenQuery(BaseModel):
    View: str = ""
    Filters: dict[str, str] = {}


class ScreenArgs(BaseModel):
    query: ScreenQuery = ScreenQuery()
    refresh: bool = False


class RevealArgs(BaseModel):
    query: ScreenQuery = ScreenQuery()
    key: str = ""                    # the table: "<view key>:<chart number>"
    pin: str = ""


class PinArgs(BaseModel):
    current: str = ""
    pin: str = ""
    confirm: str = ""


class AskArgs(BaseModel):
    permission: str = ""
    reason: str = ""
    hours: int = 4


class DecideArgs(BaseModel):
    requestId: int = 0
    approve: bool = False
    note: str = ""


REQUEST_HOURS = (1, 4, 8, 24, 72)


class SettingsArgs(BaseModel):
    sheet: str = ""
    encrypt: bool = True
    cacheMinutes: int = 10
    headerColor: str = ""
    dailyAt: str | None = None          # None = leave the daily transfer time as it is


class StartArgs(BaseModel):
    force: bool = False
    checkOnly: bool = False


def create_app(settings: Settings | None = None, reload_settings=None) -> FastAPI:
    """reload_settings: how fresh settings are read for each transfer (default: re-read the files, so config changes
    need no restart). Tests pass their own."""
    s = settings or load_settings()
    fresh_settings = reload_settings or load_settings
    app = FastAPI(title="Migration and dashboard", docs_url=None, redoc_url=None, openapi_url=None)
    app.state.settings = s
    store.mark_interrupted()
    r = APIRouter(prefix=s.base_path)

    # ------------------------------------------------------------ helpers

    def secret() -> bytes:
        try:
            return s.link_secret()
        except OSError:
            raise HTTPException(503, "The link secret is missing: run  uv run python -m app.cli new-link-secret")

    def current_user(request: Request) -> User | None:
        try:
            return read_session(request.cookies.get(COOKIE), s.link_secret())
        except OSError:
            return None

    def need_user(request: Request) -> User:
        user = current_user(request)
        if user is None:
            raise HTTPException(401, "Your session has ended. Open the page again from the application.")
        return user

    def need_post(request: Request) -> None:
        # a page of this module always sends this header; a form or link on another site cannot
        if request.headers.get("x-md-request") != "1":
            raise HTTPException(403, "Request refused.")

    def can_transfer(user: User) -> bool:
        return user.has_any(s.admin_roles | s.transfer_roles)

    def embedded(request: Request | None) -> bool:
        """?embed=1: the page sits inside e-Mandira's own page, which already has the header and the menu."""
        return request is not None and request.query_params.get("embed") == "1"

    def page(name: str, title: str, user: User | None, extra: dict | None = None, embed: bool = False) -> HTMLResponse:
        theme = {"mode": s.theme, "palette": s.palette, "font": s.font, **(user.theme if user else {})}
        body = (WEB / name).read_text(encoding="utf-8")
        values = {"TITLE": title, "APP": s.name, "BASE": s.base_path, "BACK": (s.base_path + "/?embed=1") if embed else s.back_url,
                  "HOME": s.home_url, "EMBED": "1" if embed else "0",
                  "THEME": theme["mode"], "PALETTE": theme["palette"], "FONT": theme["font"],
                  "USER": user.name if user else "", **(extra or {})}
        for k, v in values.items():
            body = body.replace("{{" + k + "}}", html.escape(str(v), quote=True))
        return HTMLResponse(body, headers={"Content-Security-Policy": CSP, "Cache-Control": "no-store",
                                           "X-Content-Type-Options": "nosniff", "Referrer-Policy": "same-origin"})

    def signed_out(reason: str = "Open this page from the application's menu.") -> HTMLResponse:
        return page("signed-out.html", "Sign in from the application", None, {"REASON": reason})

    # ------------------------------------------------------------ sign-in

    @r.get("/auth")
    def auth(request: Request, t: str = "", next: str = ""):
        try:
            user = read_link_token(t, secret(), s.token_minutes)
        except LinkError as e:
            resp = signed_out(str(e))
            resp.status_code = 401
            return resp
        # only a page of this module: never an outside address
        target = next if next.startswith(s.base_path + "/") and "//" not in next and "\\" not in next else s.base_path + "/"
        resp = RedirectResponse(target, status_code=303)
        resp.set_cookie(COOKIE, make_session(user, secret(), s.session_hours), max_age=s.session_hours * 3600,
                        path=s.base_path or "/", httponly=True, samesite="lax",
                        secure=request.url.scheme == "https" or request.headers.get("x-forwarded-proto") == "https")
        return resp

    @r.get("/signout")
    def signout():
        resp = RedirectResponse(s.back_url, status_code=303)
        resp.delete_cookie(COOKIE, path=s.base_path or "/")
        return resp

    # ------------------------------------------------------------ pages

    @r.get("/")
    def dashboard_page(request: Request):
        user = current_user(request)
        if user is None:
            return signed_out()
        return page("dashboard.html", "Analytical Dashboard", user, {"TRANSFER_HIDDEN": "" if can_transfer(user) else "hidden",
                                                                    "SETTINGS_HIDDEN": "" if user.has_any(s.admin_roles) else "hidden"},
                    embed=embedded(request))

    @r.get("/transfer")
    def transfer_page(request: Request):
        user = current_user(request)
        if user is None:
            return signed_out()
        return page("transfer.html", "Transfer Data to Google Sheets", user, embed=embedded(request))

    @r.get("/settings")
    def settings_page(request: Request):
        user = current_user(request)
        if user is None:
            return signed_out()
        if not user.has_any(s.admin_roles):
            return signed_out("Only the administrator can open the settings.")
        return page("settings.html", "Settings", user, embed=embedded(request))

    @r.get("/static/{name}")
    def static(name: str):
        f = (WEB / name).resolve()
        if f.parent != WEB.resolve() or not f.is_file() or f.suffix not in STATIC_TYPES:
            raise HTTPException(404)
        # explicit types: Windows can map .js to text/plain, which browsers refuse to run
        return FileResponse(f, media_type=STATIC_TYPES[f.suffix],
                            headers={"Cache-Control": "no-cache", "X-Content-Type-Options": "nosniff"})

    @r.get("/health")
    def health():
        # no secrets: when the sheet was last filled and when the insights model was last trained
        try:
            fresh = fresh_settings()
            return {"ok": True, "lastRun": store.last_run(), "model": store.model_info(fresh.instance),
                    "dailyAt": store.setting_overrides().get("daily_at", "")}
        except Exception:                           # noqa: BLE001 - health must answer even when the settings are broken
            return {"ok": True}

    # ------------------------------------------------------------ transfer API

    @r.post("/api/transfer/state", dependencies=[Depends(need_post)])
    def transfer_state(user: User = Depends(need_user)):
        if not can_transfer(user):
            return {"Error_": NOT_ALLOWED}
        fresh = fresh_settings()         # picks up config changes without a restart
        return {"Error_": "", "Database": fresh.name, "Instance": fresh.instance,
                "Setup": {"Problems": fresh.problems, "CanManage": user.has_any(s.admin_roles)},
                "ServiceAccountEmail": fresh.service_account_email(),
                "LastRun": store.last_run_text(fresh.instance), "SheetUrl": fresh.sheet_url,
                "DashboardUrl": s.base_path + "/", "Job": transfer.current()}

    @r.post("/api/transfer/progress", dependencies=[Depends(need_post)])
    def transfer_progress(user: User = Depends(need_user)):
        if not can_transfer(user):
            raise HTTPException(403, NOT_ALLOWED)
        return transfer.current()

    @r.post("/api/transfer/start", dependencies=[Depends(need_post)])
    def transfer_start(args: StartArgs, user: User = Depends(need_user)):
        if not can_transfer(user):
            return {"Ok": False, "Message": NOT_ALLOWED}
        fresh = fresh_settings()
        # a database-only check needs only the database settings
        blocking = [p for p in fresh.problems if not args.checkOnly or "[database]" in p or "datasets" in p.lower()]
        if blocking:
            return {"Ok": False, "Message": " ".join(blocking)}
        why = transfer.start(fresh, args.force and not args.checkOnly, args.checkOnly, user.name)
        if not why:
            store.audit(user.id, user.name, "Database check started" if args.checkOnly else
                        ("Full transfer started" if args.force else "Transfer started"))
        return {"Ok": why == "", "Message": why}

    # ------------------------------------------------------------ dashboard API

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

    def build_screen(query: ScreenQuery, user: User, refresh: bool = False, reveal: str = ""):
        loaded = load_dashboard()
        if isinstance(loaded, dict):
            return loaded
        fresh, cfg, datasets = loaded
        is_admin = user.has_any(s.admin_roles)
        try:
            from . import sheets
            minutes = fresh.cache_minutes if fresh.cache_minutes is not None else cfg.cache_minutes
            snap = sheetdata.load(fresh.instance, dashboard_config.used_tabs(cfg), minutes,
                                  lambda: sheets.GoogleSheetStore(fresh.spreadsheet_id, fresh.google_key, fresh.header_color),
                                  force=refresh and is_admin)
        except Exception as e:                       # noqa: BLE001 - shown on the page
            return {"Error_": f"The Google Sheet could not be read: {e}"}
        decrypt = None
        if reveal and fresh.encryption_key.exists():
            cipher = SensitiveCipher.load(fresh.encryption_key)
            by_tab = {d.tab.lower(): d for d in datasets}

            def decrypt(tab: str, column: str, row: list):
                d, t = by_tab.get(tab.lower()), snap.tabs.get(tab.lower())
                if d is None or t is None or any(k not in t.index for k in d.key):
                    return None
                return cipher.try_decrypt(row[t.index[column]], cell_context(d.tab, column, key_of(row, [t.index[k] for k in d.key])))
        viewer = Viewer(roles=user.roles, admin=is_admin, grants=store.grants(user.id),
                        secrets={d.tab.lower(): {c.lower() for c in d.secret} for d in datasets} if fresh.encrypt else {},
                        reveal=reveal, decrypt=decrypt)
        q = Query(view=query.View, filters=dict(query.Filters))
        return Screen(cfg, snap, q, user.roles, can_refresh=is_admin, viewer=viewer, instance=fresh.instance,
                      retrain=refresh and is_admin).build()

    @r.post("/api/dashboard/screen", dependencies=[Depends(need_post)])
    def dashboard_screen(args: ScreenArgs, user: User = Depends(need_user)):
        return build_screen(args.query, user, refresh=args.refresh)

    # ------------------------------------------------------------ confidential details (PIN)

    @r.post("/api/pin/status", dependencies=[Depends(need_post)])
    def pin_status(user: User = Depends(need_user)):
        return {"Ok": True, **pins.status(user.id)}

    @r.post("/api/pin/set", dependencies=[Depends(need_post)])
    def pin_set(args: PinArgs, user: User = Depends(need_user)):
        out = pins.set_pin(user.id, args.current, args.pin, args.confirm)
        store.audit(user.id, user.name, "PIN set" if out.ok else "PIN set refused", "" if out.ok else out.message)
        return {"Ok": out.ok, "Message": out.message}

    @r.post("/api/confidential/reveal", dependencies=[Depends(need_post)])
    def reveal(args: RevealArgs, user: User = Depends(need_user)):
        out = pins.check(user.id, args.pin)
        if not out.ok:
            store.audit(user.id, user.name, "PIN wrong", out.message)
            return {"Ok": False, "Message": out.message}
        screen = build_screen(args.query, user, reveal=args.key)
        grid = next((g for g in screen.get("Grids", []) if g.get("Key") == args.key), None)
        if screen.get("Error_") or grid is None or not grid["CanUnlock"]:
            store.audit(user.id, user.name, "Confidential refused", args.key)
            return {"Ok": False, "Message": screen.get("Error_") or "You may not unlock these details."}
        store.audit(user.id, user.name, "Confidential shown",
                    f"{grid['Title']}: {', '.join(grid['Confidential'])} for {len(grid['Rows'])} rows")
        return {"Ok": True, "Seconds": screen.get("PinSeconds", 120), "Grid": grid}

    # ------------------------------------------------------------ access requests

    def approver(user: User, cfg) -> bool:
        return user.has_any(s.admin_roles) or user.has_any(cfg.access.approvers)

    @r.post("/api/requests/ask", dependencies=[Depends(need_post)])
    def ask(args: AskArgs, user: User = Depends(need_user)):
        loaded = load_dashboard()
        if isinstance(loaded, dict):
            return {"Ok": False, "Message": loaded["Error_"]}
        _, cfg, _ = loaded
        if not cfg.access.requests:
            return {"Ok": False, "Message": "Requests are switched off."}
        tabs = {t.lower() for t in dashboard_config.used_tabs(cfg)}
        if not (args.permission == "confidential" or (args.permission.startswith("named:") and args.permission[6:] in tabs)):
            return {"Ok": False, "Message": "That is not something you can ask for."}
        reason = " ".join(args.reason.split())[:500]
        if len(reason) < 5:
            return {"Ok": False, "Message": "Please say why you need it."}
        if args.hours not in REQUEST_HOURS:
            return {"Ok": False, "Message": "Choose how long you need it."}
        if store.has_open_request(user.id, args.permission):
            return {"Ok": False, "Message": "You already asked for this, or already have it."}
        store.add_request(user.id, user.name, args.permission, reason, args.hours)
        store.audit(user.id, user.name, "Access requested", f"{args.permission} for {args.hours} h")
        return {"Ok": True, "Message": "Sent. Someone who approves requests will decide."}

    @r.post("/api/requests/mine", dependencies=[Depends(need_post)])
    def mine(user: User = Depends(need_user)):
        return {"Items": store.my_requests(user.id)}

    @r.post("/api/requests/pending", dependencies=[Depends(need_post)])
    def pending(user: User = Depends(need_user)):
        loaded = load_dashboard()
        if isinstance(loaded, dict) or not approver(user, loaded[1]):
            return {"Items": [], "Error_": "Only approvers can see requests."}
        # nobody decides their own request
        return {"Items": [i for i in store.pending_requests() if i["UserId"] != user.id], "Error_": ""}

    @r.post("/api/requests/decide", dependencies=[Depends(need_post)])
    def decide(args: DecideArgs, user: User = Depends(need_user)):
        loaded = load_dashboard()
        if isinstance(loaded, dict) or not approver(user, loaded[1]):
            return {"Ok": False, "Message": "Only approvers can decide requests."}
        req = store.get_request(args.requestId)
        if req is None or req["Status"] != "PENDING":
            return {"Ok": False, "Message": "That request is already decided."}
        if req["UserId"] == user.id:
            return {"Ok": False, "Message": "You cannot decide your own request."}
        if not store.decide_request(args.requestId, args.approve, user.name, " ".join(args.note.split())):
            return {"Ok": False, "Message": "That request is already decided."}
        store.audit(user.id, user.name, "Request approved" if args.approve else "Request rejected",
                    f"#{req['RequestID']} {req['Permission']} for {req['Requester']}")
        return {"Ok": True, "Message": "Done."}

    # ------------------------------------------------------------ settings page (admin)

    def need_admin(user: User) -> None:
        if not user.has_any(s.admin_roles):
            raise HTTPException(403, "Only the administrator can change the settings.")

    @r.post("/api/settings/get", dependencies=[Depends(need_post)])
    def settings_get(user: User = Depends(need_user)):
        need_admin(user)
        fresh = fresh_settings()
        cache = fresh.cache_minutes
        if cache is None:
            loaded = load_dashboard()
            cache = loaded[1].cache_minutes if not isinstance(loaded, dict) else 10
        return {"Error_": "", "Database": fresh.name, "Instance": fresh.instance,
                "Sheet": {"SpreadsheetId": fresh.spreadsheet_id, "Encrypt": fresh.encrypt,
                          "ServiceAccountEmail": fresh.service_account_email(), "Problems": fresh.problems,
                          "CanCreateKey": fresh.encrypt and not fresh.encryption_key.exists()},
                "CacheMinutes": cache, "HeaderColor": fresh.header_color,
                "DailyAt": store.setting_overrides().get("daily_at", ""), "Model": store.model_info(fresh.instance)}

    @r.post("/api/settings/save", dependencies=[Depends(need_post)])
    def settings_save(args: SettingsArgs, user: User = Depends(need_user)):
        need_admin(user)
        sheet = parse_sheet(args.sheet) if args.sheet.strip() else ""
        if args.sheet.strip() and not sheet:
            return {"Ok": False, "Message": "That is not a Google Sheet link or ID."}
        if not 1 <= args.cacheMinutes <= 1440:
            return {"Ok": False, "Message": "Minutes must be between 1 and 1440."}
        if args.headerColor and not re.fullmatch(r"#[0-9a-fA-F]{6}", args.headerColor):
            return {"Ok": False, "Message": "The header colour must look like #b45309."}
        if args.dailyAt and not scheduler.valid_time(args.dailyAt):
            return {"Ok": False, "Message": "The daily transfer time must look like 02:30 (24-hour clock), or be empty to switch it off."}
        before = fresh_settings()
        old_daily = store.setting_overrides().get("daily_at", "")
        values = {"spreadsheet": sheet, "encrypt": "1" if args.encrypt else "0", "cache_minutes": str(args.cacheMinutes)}
        if args.dailyAt is not None:
            values["daily_at"] = args.dailyAt
        if args.headerColor:
            values["header_color"] = args.headerColor.lower()
        store.save_settings(values, user.name)
        sheetdata.mark_old(before.instance)
        changes = []
        if sheet != before.spreadsheet_id:
            changes.append(f"sheet {'set to ' + sheet if sheet else 'disconnected'}")
        if args.encrypt != before.encrypt:
            changes.append("encryption " + ("on" if args.encrypt else "OFF"))
        if args.dailyAt is not None and args.dailyAt != old_daily:
            changes.append("daily transfer " + (f"at {args.dailyAt}" if args.dailyAt else "off"))
        store.audit(user.id, user.name, "Settings saved", "; ".join(changes) or "no change to the sheet or encryption")
        return {"Ok": True, "Message": "Saved." + (" Run Transfer to Google Sheets to fill the new sheet." if sheet and sheet != before.spreadsheet_id else "")}

    @r.post("/api/settings/test", dependencies=[Depends(need_post)])
    def settings_test(args: SettingsArgs, user: User = Depends(need_user)):
        need_admin(user)
        fresh = fresh_settings()
        sheet = parse_sheet(args.sheet)
        if not sheet:
            return {"Ok": False, "Message": "Paste the sheet's link or ID first."}
        if not fresh.google_key.exists():
            return {"Ok": False, "Message": "The Google service account key is missing (secrets/google-sa.json)."}
        try:
            from . import sheets
            book = sheets.GoogleSheetStore(sheet, fresh.google_key, fresh.header_color)
            title = book.title()
            book.test_write_access()
        except Exception as e:                       # noqa: BLE001 - shown on the page
            text_ = str(e)
            if "403" in text_ or "PERMISSION_DENIED" in text_:
                return {"Ok": False, "Message": f"No access. Share the sheet with {fresh.service_account_email()} as Editor."}
            if "404" in text_:
                return {"Ok": False, "Message": "No sheet with that ID was found."}
            return {"Ok": False, "Message": f"The sheet could not be reached: {text_[:300]}"}
        return {"Ok": True, "Message": f"Connected to \"{title}\". The service account can read and edit it."}

    @r.post("/api/settings/create-key", dependencies=[Depends(need_post)])
    def settings_create_key(user: User = Depends(need_user)):
        need_admin(user)
        fresh = fresh_settings()
        if fresh.encryption_key.exists():
            return {"Ok": False, "Message": "An encryption key already exists; it was not changed."}
        fresh.encryption_key.parent.mkdir(exist_ok=True)
        SensitiveCipher.create_key_file(fresh.encryption_key)
        store.audit(user.id, user.name, "Encryption key created", fresh.encryption_key.name)
        return {"Ok": True, "Message": "Encryption key created. Keep a backup of secrets/encryption.key: encrypted cells cannot be read without it."}

    # ------------------------------------------------------------ audit log

    @r.post("/api/audit", dependencies=[Depends(need_post)])
    def audit_log(user: User = Depends(need_user)):
        if not user.has_any(s.admin_roles):
            raise HTTPException(403, "Only the administrator can see the audit log.")
        return {"Items": store.audit_recent()}

    @r.post("/api/me", dependencies=[Depends(need_post)])
    def me(user: User = Depends(need_user)):
        return {"Name": user.name, "CanTransfer": can_transfer(user), "IsAdmin": user.has_any(s.admin_roles)}

    app.include_router(r)

    if s.base_path:
        @app.get(s.base_path, include_in_schema=False)
        def base_without_slash():
            return RedirectResponse(s.base_path + "/", status_code=308)

    @app.exception_handler(HTTPException)
    def http_error(request: Request, exc: HTTPException):
        return JSONResponse({"detail": exc.detail}, status_code=exc.status_code)

    return app
