"""Loads config/settings.toml and config/datasets.json. Problems are collected as plain sentences, so the pages can
show what still has to be filled in instead of failing with a stack trace."""
from __future__ import annotations

import json
import os
import re
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent          # the module folder
# MD_SETTINGS lets one copy of the module run several instances (one settings file each)
SETTINGS_FILE = Path(os.environ.get("MD_SETTINGS") or ROOT / "config" / "settings.toml")


def path_in_module(value: str) -> Path:
    p = Path(value)
    return p if p.is_absolute() else ROOT / p


@dataclass
class NamedSql:
    name: str
    sql: str


@dataclass
class Dataset:
    tab: str
    key: list[str]
    sql: str
    expect_rows: str
    secret: list[str] = field(default_factory=list)      # encrypted in the sheet
    as_text: list[str] = field(default_factory=list)     # numbers sent as text so no digit is lost (IDs, account numbers)
    rules: list[NamedSql] = field(default_factory=list)
    notes: list[NamedSql] = field(default_factory=list)


@dataclass
class Settings:
    name: str = "Application"
    instance: str = ""
    host: str = "127.0.0.1"
    port: int = 8765
    base_path: str = "/analytics"
    theme: str = "light"
    palette: str = "amber"
    font: str = "jakarta"
    back_url: str = "/"
    home_url: str = "/"                 # the host application's own dashboard: the "Back to ... dashboard" links
    session_hours: int = 8
    database_url: str = ""
    datasets_file: Path = ROOT / "config" / "datasets.json"
    dashboard_file: Path = ROOT / "config" / "dashboard.json"
    spreadsheet_id: str = ""
    google_key: Path = ROOT / "secrets" / "google-sa.json"
    encrypt: bool = True
    encryption_key: Path = ROOT / "secrets" / "encryption.key"
    header_color: str = "#b45309"
    cache_minutes: int | None = None    # set on the settings page; else dashboard.json cacheMinutes
    link_secret_file: Path = ROOT / "secrets" / "link-secret"
    token_minutes: int = 5
    admin_roles: set[str] = field(default_factory=lambda: {"ADMIN", "SUPERADMIN"})
    transfer_roles: set[str] = field(default_factory=set)
    problems: list[str] = field(default_factory=list)     # what still stops a transfer

    @property
    def sheet_url(self) -> str:
        return f"https://docs.google.com/spreadsheets/d/{self.spreadsheet_id}/edit" if self.spreadsheet_id else ""

    def link_secret(self) -> bytes:
        return self.link_secret_file.read_text(encoding="ascii").strip().encode("ascii")

    def service_account_email(self) -> str:
        try:
            return json.loads(self.google_key.read_text(encoding="utf-8")).get("client_email", "")
        except (OSError, ValueError):
            return ""


PALETTES = ("cyan", "sapphire", "emerald", "indigo", "amber", "temple")
FONTS = ("jakarta", "inter", "outfit", "roboto")

_SHEET_ID = re.compile(r"/spreadsheets/d/([A-Za-z0-9_-]{20,})")


def parse_sheet(value: str) -> str:
    """Accepts the sheet's link or its ID."""
    value = (value or "").strip()
    m = _SHEET_ID.search(value)
    if m:
        return m.group(1)
    return value if re.fullmatch(r"[A-Za-z0-9_-]{20,}", value) else ""


def _hex(value: str, default: str) -> str:
    return value if re.fullmatch(r"#[0-9a-fA-F]{6}", value or "") else default


def load_settings(file: Path = SETTINGS_FILE) -> Settings:
    s = Settings()
    if not file.exists():
        s.problems.append(f"config/settings.toml is missing: copy config/settings.example.toml and fill it in.")
        return s
    try:
        raw = tomllib.loads(file.read_text(encoding="utf-8"))
    except tomllib.TOMLDecodeError as e:
        s.problems.append(f"config/settings.toml cannot be read: {e}")
        return s
    app, db, sheet, auth, roles = (raw.get(k, {}) for k in ("app", "database", "sheet", "auth", "roles"))

    s.name = str(app.get("name", s.name))
    s.instance = str(app.get("instance", "")).strip()
    s.host = str(app.get("host", s.host))
    s.port = int(app.get("port", s.port))
    base = "/" + str(app.get("base_path", s.base_path)).strip("/")
    s.base_path = "" if base == "/" else base
    s.theme = str(app.get("theme", s.theme)) if app.get("theme") in ("light", "dark") else s.theme
    s.palette = str(app.get("palette", s.palette)) if app.get("palette") in PALETTES else s.palette
    s.font = str(app.get("font", s.font)) if app.get("font") in FONTS else s.font
    s.back_url = str(app.get("back_url", s.back_url))
    s.home_url = str(app.get("home_url", s.home_url))
    s.session_hours = int(app.get("session_hours", s.session_hours))

    s.database_url = os.environ.get("MD_DATABASE_URL") or str(db.get("url", "")).strip()
    s.datasets_file = path_in_module(str(db.get("datasets", "config/datasets.json")))
    s.dashboard_file = path_in_module(str(raw.get("dashboard", {}).get("file", "config/dashboard.json")))

    s.spreadsheet_id = parse_sheet(str(sheet.get("spreadsheet", "")))
    s.google_key = path_in_module(str(sheet.get("google_key", "secrets/google-sa.json")))
    s.encrypt = bool(sheet.get("encrypt", True))
    s.encryption_key = path_in_module(str(sheet.get("encryption_key", "secrets/encryption.key")))
    s.header_color = _hex(str(sheet.get("header_color", "")), s.header_color)

    # what an administrator saved on the settings page wins over the file
    from . import store
    saved = store.setting_overrides()
    if "spreadsheet" in saved:
        s.spreadsheet_id = parse_sheet(saved["spreadsheet"])
    if "encrypt" in saved:
        s.encrypt = saved["encrypt"] == "1"
    if "header_color" in saved:
        s.header_color = _hex(saved["header_color"], s.header_color)
    if saved.get("cache_minutes", "").isdigit():
        s.cache_minutes = int(saved["cache_minutes"])

    s.link_secret_file = path_in_module(str(auth.get("link_secret", "secrets/link-secret")))
    s.token_minutes = max(1, min(30, int(auth.get("token_minutes", s.token_minutes))))

    s.admin_roles = {str(r).upper() for r in roles.get("admin", ["ADMIN", "SUPERADMIN"])}
    s.transfer_roles = {str(r).upper() for r in roles.get("transfer", [])}

    if not s.instance:
        s.problems.append("[app] instance is empty: give this application/company a short unique name.")
    if not s.database_url:
        s.problems.append("[database] url is empty (or set MD_DATABASE_URL).")
    if not s.datasets_file.exists():
        s.problems.append(f"{s.datasets_file.name} is missing: copy config/datasets.example.json and fill it in.")
    if not s.spreadsheet_id:
        s.problems.append("[sheet] spreadsheet is empty or not a Google Sheet link.")
    if not s.google_key.exists():
        s.problems.append("The Google service account key is missing (secrets/google-sa.json).")
    elif not s.service_account_email():
        s.problems.append("The Google key file is not a service account key.")
    if s.encrypt and not s.encryption_key.exists():
        s.problems.append("The encryption key is missing: run  uv run python -m app.cli new-encryption-key")
    if not s.link_secret_file.exists():
        s.problems.append("The link secret is missing: run  uv run python -m app.cli new-link-secret")
    return s


def load_datasets(file: Path) -> list[Dataset]:
    raw = json.loads(file.read_text(encoding="utf-8"))
    if not isinstance(raw, list):
        raise ValueError("datasets.json must be a list of tables.")
    out: list[Dataset] = []
    seen: set[str] = set()
    for i, d in enumerate(raw, 1):
        missing = [k for k in ("tab", "key", "sql", "expectRows") if not d.get(k)]
        if missing:
            raise ValueError(f"datasets.json entry {i}: {', '.join(missing)} missing.")
        tab = str(d["tab"])
        if tab.lower() in seen or tab.startswith("_"):
            raise ValueError(f"datasets.json: tab name '{tab}' is repeated or starts with '_' (reserved).")
        seen.add(tab.lower())
        out.append(Dataset(
            tab=tab,
            key=[str(k) for k in d["key"]],
            sql=str(d["sql"]),
            expect_rows=str(d["expectRows"]),
            secret=[str(c) for c in d.get("secret", [])],
            as_text=[str(c) for c in d.get("asText", [])],
            rules=[NamedSql(str(r["name"]), str(r["sql"])) for r in d.get("rules", [])],
            notes=[NamedSql(str(r["name"]), str(r["sql"])) for r in d.get("notes", [])],
        ))
    return out
