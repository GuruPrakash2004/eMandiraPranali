# Seva Analytics (`backend/app/analytics/`)

Part of the main app (it began as a separate sidecar service, `backend/analytics_service/`, folded in on 2026-12-04; that folder and its HTML pages are gone). It:

1. **copies** this temple's database to a **Google Sheet** (Transfer), and
2. draws the **analytical dashboard** from **only that sheet**.

```
React pages (features/analytics/)  ──/api/v1/analytics/*──>  api/v1/analytics.py (thin)  ──>  services/analytics.py (user + settings glue)
                                                                                                     └──> app/analytics/*  (engine)
engine ──SELECT only (the app's own get_engine())──> temple DB          engine ──Sheets API──> Google Sheet (service account)
```

No second service, no proxy, no sign-in link, no second cookie: the app's own login decides who the user is (`services/analytics.make_user`: ADMIN, else the `MstRole` name as the role). The engine's own state (run history, PINs, access requests, audit, saved settings, insights model) is SQLite in `data/module.db`; nothing is written to the temple database.

## Files
| File | What |
|---|---|
| `config.py` | reads `config/settings.toml` + `datasets.json`; problems are collected as sentences, never stack traces |
| `engine.py` / `sheets.py` / `source.py` / `cipher.py` / `transfer.py` | transfer engine (unchanged / delta / full refresh via a staging tab, every cell verified), Google Sheets store, SELECT-only source, AES-256-CBC+HMAC per cell, background job + run history |
| `dashboard_config.py` / `dashboard.py` / `sheetdata.py` / `insights.py` | `dashboard.json` reader, the screen builder (privacy guard, access levels), cached sheet reader, forecast / recommendations |
| `pins.py` / `store.py` / `scheduler.py` | per-user 4-digit PIN (PBKDF2, 5 tries then 15-min lock), SQLite state, daily automatic transfer |
| `config/` | `*.example.*`, `examples/temple/` (e-Mandira's seva, seva_dates, seva_cancelled, donations, halls), `DASHBOARD.md` (how to write `dashboard.json`) |
| `secrets/` | `google-sa.json`, `encryption.key`. Git-ignored, never served, never printed |
| `data/` | `module.db`. Git-ignored |

Tests: `backend/tests/analytics/` (`pytest tests/analytics -q`; SQLite host DB + in-memory sheet, the real router with the signed-in user overridden). The React side: `frontend/src/features/analytics/` (`TransferPanel`, `dashboard/*`), settings in `features/settings/AnalyticsSettingsDialog.jsx` (Global Settings > Google Sheet Settings, ADMIN).

## Rules
- Every permission is checked on the server (`api/v1/analytics.py`). Settings and audit are ADMIN only (`[roles] admin` in `settings.toml`); Transfer is ADMIN or `[roles] transfer`.
- All SQL comes from config files, never from the browser; only SELECTs run. Use a read-only DB login where possible.
- Secrets only in `secrets/`. Sheet values are written RAW; key columns are never encrypted; the `_meta` tab records the `instance`, so a sheet that belongs to another app is refused.
- Dashboard figures come from the **sheet only**, never SQL. Totals hide groups of fewer than 3 people and resist differencing (`access.minGroup`, `access.dimensions`); confidential columns need permission **and** the viewer's PIN.
- UI follows the maroon/gold theme through the CSS variables in `theme/global.css` (`--vt-*`); charts use `analytics.css` colour slots `--an-s0..5`. Check both light and dark.
- Daily transfer time, sheet link, encryption, cache minutes and header colour are saved in `module.db` and win over `settings.toml` (only those).
- Not ported from the sidecar: the payslip-specific "checks" drawing's extras and the employee person view (the temple data has neither).
