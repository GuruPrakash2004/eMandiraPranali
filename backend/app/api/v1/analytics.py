"""Seva Analytics API: Google Sheet transfer, dashboard screen, PIN-locked details, settings, audit.

Everything the old sidecar's pages called, now served by this app under /api/v1/analytics with the app's own login (no
sign-in link). Permissions are decided here, on the server, from the signed-in user and the engine's `[roles]` setting.
"""
from __future__ import annotations

import re

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.engine import Connection

from app.analytics import pins, scheduler, sheetdata, store, transfer
from app.analytics.cipher import SensitiveCipher
from app.analytics.config import parse_sheet
from app.core.db import get_conn
from app.core.security import CurrentUser, get_current_user
from app.services import analytics as svc

router = APIRouter(prefix="/analytics", tags=["analytics"])


class ScreenArgs(BaseModel):
    view: str = ""
    filters: dict[str, str] = {}
    refresh: bool = False


class RevealArgs(BaseModel):
    view: str = ""
    filters: dict[str, str] = {}
    key: str = ""                    # the table: "<view key>:<chart number>"
    pin: str = ""


class PinArgs(BaseModel):
    current: str = ""
    pin: str = ""
    confirm: str = ""


class SettingsArgs(BaseModel):
    sheet: str = ""
    encrypt: bool = True
    cacheMinutes: int = 10
    headerColor: str = ""
    dailyAt: str | None = None          # None = leave the daily transfer time as it is


class StartArgs(BaseModel):
    force: bool = False
    checkOnly: bool = False


def auser(conn: Connection = Depends(get_conn), user: CurrentUser = Depends(get_current_user)) -> svc.AUser:
    return svc.make_user(conn, user)


def need_admin(u: svc.AUser = Depends(auser)) -> svc.AUser:
    if not svc.is_admin(svc.fresh_settings(), u):
        raise HTTPException(403, "Only the administrator can change the settings.")
    return u


# ------------------------------------------------------------------ who am I / is it ready

@router.get("/me")
def me(u: svc.AUser = Depends(auser)):
    s = svc.fresh_settings()
    cfg = svc.load_dashboard()
    return {"name": u.name, "isAdmin": svc.is_admin(s, u), "canTransfer": svc.can_transfer(s, u),
            "ready": not isinstance(cfg, dict), "notReady": cfg["Error_"] if isinstance(cfg, dict) else "",
            "lastRun": store.last_run(), "model": store.model_info(s.instance), "dailyAt": store.setting_overrides().get("daily_at", "")}


# ------------------------------------------------------------------ transfer

@router.post("/transfer/state")
def transfer_state(u: svc.AUser = Depends(auser)):
    s = svc.fresh_settings()
    if not svc.can_transfer(s, u):
        return {"Error_": svc.NOT_ALLOWED}
    return {"Error_": "", "Database": s.name, "Instance": s.instance,
            "Setup": {"Problems": s.problems, "CanManage": svc.is_admin(s, u)},
            "ServiceAccountEmail": s.service_account_email(),
            "LastRun": store.last_run_text(s.instance), "SheetUrl": s.sheet_url, "Job": transfer.current()}


@router.post("/transfer/progress")
def transfer_progress(u: svc.AUser = Depends(auser)):
    if not svc.can_transfer(svc.fresh_settings(), u):
        raise HTTPException(403, svc.NOT_ALLOWED)
    return transfer.current()


@router.post("/transfer/start")
def transfer_start(args: StartArgs, u: svc.AUser = Depends(auser)):
    s = svc.fresh_settings()
    if not svc.can_transfer(s, u):
        return {"Ok": False, "Message": svc.NOT_ALLOWED}
    # a database-only check needs only the datasets
    blocking = [p for p in s.problems if not args.checkOnly or "datasets" in p.lower()]
    if blocking:
        return {"Ok": False, "Message": " ".join(blocking)}
    why = transfer.start(s, args.force and not args.checkOnly, args.checkOnly, u.name)
    if not why:
        store.audit(u.id, u.name, "Database check started" if args.checkOnly else
                    ("Full transfer started" if args.force else "Transfer started"))
    return {"Ok": why == "", "Message": why}


# ------------------------------------------------------------------ dashboard

@router.post("/dashboard/screen")
def dashboard_screen(args: ScreenArgs, u: svc.AUser = Depends(auser)):
    return svc.build_screen(args.view, args.filters, u, refresh=args.refresh)


# ------------------------------------------------------------------ confidential details (PIN)

@router.post("/pin/status")
def pin_status(u: svc.AUser = Depends(auser)):
    return {"Ok": True, **pins.status(u.id)}


@router.post("/pin/set")
def pin_set(args: PinArgs, u: svc.AUser = Depends(auser)):
    out = pins.set_pin(u.id, args.current, args.pin, args.confirm)
    store.audit(u.id, u.name, "PIN set" if out.ok else "PIN set refused", "" if out.ok else out.message)
    return {"Ok": out.ok, "Message": out.message}


@router.post("/confidential/reveal")
def reveal(args: RevealArgs, u: svc.AUser = Depends(auser)):
    out = pins.check(u.id, args.pin)
    if not out.ok:
        store.audit(u.id, u.name, "PIN wrong", out.message)
        return {"Ok": False, "Message": out.message}
    screen = svc.build_screen(args.view, args.filters, u, reveal=args.key)
    grid = next((g for g in screen.get("Grids", []) if g.get("Key") == args.key), None)
    if screen.get("Error_") or grid is None or not grid["CanUnlock"]:
        store.audit(u.id, u.name, "Confidential refused", args.key)
        return {"Ok": False, "Message": screen.get("Error_") or "You may not unlock these details."}
    store.audit(u.id, u.name, "Confidential shown",
                f"{grid['Title']}: {', '.join(grid['Confidential'])} for {len(grid['Rows'])} rows")
    return {"Ok": True, "Seconds": screen.get("PinSeconds", 120), "Grid": grid}


# ------------------------------------------------------------------ settings (admin)

@router.post("/settings/get")
def settings_get(_: svc.AUser = Depends(need_admin)):
    s = svc.fresh_settings()
    title = ""
    if s.spreadsheet_id and s.google_key.exists():
        try:
            from app.analytics import sheets
            title = sheets.GoogleSheetStore(s.spreadsheet_id, s.google_key).title()
        except Exception:        # the name is only a label; the settings still open
            title = ""
    cache = s.cache_minutes
    if cache is None:
        loaded = svc.load_dashboard()
        cache = loaded[1].cache_minutes if not isinstance(loaded, dict) else 10
    return {"Error_": "", "Database": s.name, "Instance": s.instance,
            "Sheet": {"SpreadsheetId": s.spreadsheet_id, "Title": title, "Encrypt": s.encrypt,
                      "ServiceAccountEmail": s.service_account_email(), "Problems": s.problems,
                      "CanCreateKey": s.encrypt and not s.encryption_key.exists()},
            "CacheMinutes": cache, "HeaderColor": s.header_color,
            "DailyAt": store.setting_overrides().get("daily_at", ""), "Model": store.model_info(s.instance)}


@router.post("/settings/save")
def settings_save(args: SettingsArgs, u: svc.AUser = Depends(need_admin)):
    sheet = parse_sheet(args.sheet) if args.sheet.strip() else ""
    if args.sheet.strip() and not sheet:
        return {"Ok": False, "Message": "That is not a Google Sheet link or ID."}
    if not 1 <= args.cacheMinutes <= 1440:
        return {"Ok": False, "Message": "Minutes must be between 1 and 1440."}
    if args.headerColor and not re.fullmatch(r"#[0-9a-fA-F]{6}", args.headerColor):
        return {"Ok": False, "Message": "The header colour must look like #7a1f1f."}
    if args.dailyAt and not scheduler.valid_time(args.dailyAt):
        return {"Ok": False, "Message": "The daily transfer time must look like 02:30 (24-hour clock), or be empty to switch it off."}
    before = svc.fresh_settings()
    old_daily = store.setting_overrides().get("daily_at", "")
    values = {"spreadsheet": sheet, "encrypt": "1" if args.encrypt else "0", "cache_minutes": str(args.cacheMinutes)}
    if args.dailyAt is not None:
        values["daily_at"] = args.dailyAt
    if args.headerColor:
        values["header_color"] = args.headerColor.lower()
    store.save_settings(values, u.name)
    sheetdata.mark_old(before.instance)
    changes = []
    if sheet != before.spreadsheet_id:
        changes.append(f"sheet {'set to ' + sheet if sheet else 'disconnected'}")
    if args.encrypt != before.encrypt:
        changes.append("encryption " + ("on" if args.encrypt else "OFF"))
    if args.dailyAt is not None and args.dailyAt != old_daily:
        changes.append("daily transfer " + (f"at {args.dailyAt}" if args.dailyAt else "off"))
    store.audit(u.id, u.name, "Settings saved", "; ".join(changes) or "no change to the sheet or encryption")
    return {"Ok": True, "Message": "Saved." + (" Run the transfer to fill the new sheet." if sheet and sheet != before.spreadsheet_id else "")}


@router.post("/settings/test")
def settings_test(args: SettingsArgs, _: svc.AUser = Depends(need_admin)):
    s = svc.fresh_settings()
    sheet = parse_sheet(args.sheet)
    if not sheet:
        return {"Ok": False, "Message": "Paste the sheet's link or ID first."}
    if not s.google_key.exists():
        return {"Ok": False, "Message": "The Google service account key is missing (app/analytics/secrets/google-sa.json)."}
    try:
        from app.analytics import sheets
        book = sheets.GoogleSheetStore(sheet, s.google_key, s.header_color)
        title = book.title()
        book.test_write_access()
    except Exception as e:                       # noqa: BLE001 - shown on the page
        msg = str(e)
        if "403" in msg or "PERMISSION_DENIED" in msg:
            return {"Ok": False, "Message": f"No access. Share the sheet with {s.service_account_email()} as Editor."}
        if "404" in msg:
            return {"Ok": False, "Message": "No sheet with that ID was found."}
        return {"Ok": False, "Message": f"The sheet could not be reached: {msg[:300]}"}
    return {"Ok": True, "Message": f"Connected to \"{title}\". The service account can read and edit it."}


@router.post("/settings/create-key")
def settings_create_key(u: svc.AUser = Depends(need_admin)):
    s = svc.fresh_settings()
    if s.encryption_key.exists():
        return {"Ok": False, "Message": "An encryption key already exists; it was not changed."}
    s.encryption_key.parent.mkdir(exist_ok=True)
    SensitiveCipher.create_key_file(s.encryption_key)
    store.audit(u.id, u.name, "Encryption key created", s.encryption_key.name)
    return {"Ok": True, "Message": "Encryption key created. Keep a backup of app/analytics/secrets/encryption.key: encrypted cells cannot be read without it."}


@router.post("/audit")
def audit_log(_: svc.AUser = Depends(need_admin)):
    return {"Items": store.audit_recent()}
