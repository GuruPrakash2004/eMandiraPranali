# Migration and dashboard module

A drop-in folder for any web application, whatever its language (PHP, Node, Python, .NET...) and whatever its database. It:

1. **copies** the host application's database to a **Google Sheet** (the data migration tool), and
2. shows an **analytical dashboard** that reads **only from that sheet**.

It began as the softpay2030 features (VB.NET WebForms, `D:\Guru\svtProjects\softpay2030`): Tools > Transfer Data to Google Sheets, and the Analytical Dashboard. It reuses their rules and their **exact design**. softpay2030 itself is not changed and does not use this folder (copy only).

## How it works

```
 host app (any stack)                         this folder (Python service on 127.0.0.1:<port>)
 ─────────────────────                        ────────────────────────────────────────────────
 user signed in ── menu click ──> builds a signed one-time link (host-snippets/)
                  browser ──> https://host/analytics/auth?t=...  ──reverse proxy──>  /auth: checks link, sets cookie
                  browser ──> /analytics/transfer, /analytics/  ──reverse proxy──>  pages + API
                                                              module ──SELECT only──> host database (read-only login)
                                                              module ──Sheets API───> Google Sheet (service account)
```

- **The module runs as its own small web service.** The host's web server (IIS, Apache or nginx) forwards one path to it, `base_path`, default `/analytics`, so the host and the module share one origin. See `INSTALL.md`.
- **Sign-in:** a signed link from the host. It is an HS256 token with the user's id, name, roles and optional theme, it lasts at most 5 minutes, and it works once. The module then keeps its own HttpOnly cookie. There is no second password. The snippets for each language are in `host-snippets/`.
- **What gets copied** is set in `config/datasets.json`: tab, key columns, SQL, expected-row-count SQL, rule checks, `secret` columns (encrypted) and `asText` columns (numbers kept as text).
- **Its own state** lives in `data/module.db` (SQLite): run history and used links. Nothing is written to the host database.

## Folder

| Path | What |
|---|---|
| `app/config.py` | reads `config/settings.toml` (or the `MD_SETTINGS` file) and `datasets.json`; collects problems as sentences |
| `app/engine.py` | transfer engine (port of `Sheets/TransferEngine.vb`): unchanged / delta / full refresh through a staging tab, every cell verified |
| `app/source.py` | reads the host database with SQLAlchemy; `{columns:schema.table:alias}` expands to all columns except binary ones |
| `app/sheets.py` | Google Sheets store (port of `GoogleSheetStore.vb`): retries, staging swap, protect tabs, coloured header row, removes the empty "Sheet1" |
| `app/cipher.py` | AES-256-CBC + HMAC-SHA256 per cell, bound to tab/column/row; **the same format as softpay's `SensitiveCipher.vb`** |
| `app/transfer.py` | background job, progress, `_meta` tab, run history (port of `TransferJobs.vb`) |
| `app/auth.py` | signed-link check, one-time use, session cookie |
| `app/main.py` | FastAPI routes: `/auth`, `/signout`, `/`, `/transfer`, `/static/*`, `/api/transfer/{state,progress,start}`, `/api/me`, `/health` |
| `app/cli.py` | `new-link-secret`, `new-encryption-key`, `make-link`, `check`, `reset-pin`, `audit` |
| `app/dashboard_config.py` | reads and checks `config/dashboard.json` (views, filters, cards, charts, wheel); refuses secret columns |
| `app/sheetdata.py` | the dashboard's only data source: reads the sheet's tabs in one request, cached `cacheMinutes`; a transfer or an admin's Refresh re-reads |
| `app/pins.py` | each user's own 4-digit PIN: PBKDF2 hash, 5 tries then 15-minute lock, counted before checking |
| `app/insights.py` | forecast (damped Holt + back-test), growth, popular / promote items, pairs, renewals, staffing; the stored model |
| `app/scheduler.py` | the daily automatic transfer (time set on the Settings page, once a day) |
| `app/dashboard.py` | builds one "screen" in the shape softpay's dashboard script draws (Cards + Trend, Wheel, Winners + Summary, Charts with Points, Grids) |
| `web/` | pages and assets. `theme.css`, `transfer.*`, `dashboard.css`, `wheel.js`, `looks.js` and `dashboard.js` are softpay's files (see Design) |
| `config/DASHBOARD.md` | how to write `dashboard.json`, including `access` |
| `web/settings.*` | Settings page (admin): Connection + Access log tabs; port of softpay `RestrictionSettings.js` / `.css` (CSS unchanged) |
| `install-service.ps1`, `uninstall-service.ps1`, `install-service.sh` | keep it running: a Windows startup task (SYSTEM or current user) / a Linux systemd unit; `-Settings` for a second instance |
| `config/` | `*.example.*` to copy; `examples/softpay/` is softpay's real datasets as a worked example; `examples/temple/` is e-Mandira Pranali's (seva, seva_dates, seva_cancelled, donations, halls; plain copy, palette `temple`; SQL checked on vTempleThimmaraya 2026-12-01) |
| `secrets/` | `google-sa.json`, `encryption.key`, `link-secret`. Never served, never committed, never printed |
| `host-snippets/` | make the sign-in link: PHP, Node, Python, VB.NET, C# |
| `tests/` | pytest: engine, cipher, sign-in, API rules, a whole run (SQLite + in-memory sheet) |

## Design (e-Mandira Pranali look since 2026-12-01; softpay's files stay as they were)

**The user changed the rule on 2026-12-01: inside e-Mandira Pranali the module uses e-Mandira's theme and layout** (logo palette: maroon, gold, ivory; Marcellus headings over Noto Sans; dark = maroon-brown, never black or blue), not softpay's. The softpay layout of the charts, folder and loader is unchanged; only colours, fonts, header and framing follow e-Mandira.

- Softpay's `dashboard.css`, `transfer.css`, `settings.css` stay **exactly as copied** (so a later softpay change can still be copied across). `uv run python tools/retheme.py` writes `*.themed.css` from them (blue/teal/purple hues become gold or maroon at the same lightness); the pages load the `.themed.css` files, then `web/emandira.css`, which maps the module's variables to e-Mandira's tokens (the values in `frontend/src/theme/theme.js` and `global.css`), restyles buttons, cards, the table header and the header bar, and re-colours the people / top-3 cards. A test fails when a `.themed.css` is out of date.
- `web/theme-sync.js` follows e-Mandira's light/dark choice (Mantine's `mantine-color-scheme-value` in localStorage, same origin), live.
- **Embedded:** e-Mandira's Seva Analytics page (`frontend/src/features/analytics/AnalyticsHubPage.jsx`) shows the module inside its own header and menu, in a frame with Dashboard / Transfer / Settings tabs. The sign-in link carries `embed=1` and the module pages then hide their own header (`data-embed="1"`) and keep `?embed=1` on their links.
- **Back to e-Mandira:** the dashboard and Settings header bars have "Back to e-Mandira Pranali dashboard" (`[app] home_url`, default `/`, `target="_top"` so it also leaves the frame). The Transfer popup has no such link (removed 2026-12-01 at the user's request); inside e-Mandira's page, closing it posts `md-closed` to the page, whose tab goes back to Dashboard.
- Palettes `cyan ... amber` in `theme.css` are softpay's and no longer used here; `temple` is the one.

(Below: how each file relates to softpay's.)

- `web/theme.css` is copied from softpay `css/Style.css` and `css/Theme.css`: the `--bg-body`, `--card-bg`, `--text-main`, `--border-color` and `--accent-*` variables, `data-theme` light/dark, `data-palette` (cyan, sapphire, emerald, indigo, amber, and `temple` = e-Mandira maroon/gold, added 2026-12-01) and `data-font` (jakarta, inter, outfit, roboto). The default is light + amber, as the user's softpay uses.
- `web/transfer.css` is softpay `css/SheetTransfer.css` **unchanged**.
- `web/transfer.js` is softpay `js/SheetTransfer.js`, changed only where it has to be: API paths, an SVG icon instead of Font Awesome, opens on page load, and the close button returns to the host.
- Dashboard files:
  - `web/dashboard.css` is softpay `css/AnalyticsDashboard.css` **unchanged**.
  - `web/wheel.js` is softpay `js/AnalyticsWheel.js` **unchanged**.
  - `web/looks.js` is `js/AnalyticsLooks.js`. Only the click-to-filter changed (it uses a point's `Drill` = {filter: value} instead of branch/department ids), plus the generic words "total" and "groups".
  - `web/dashboard.js` is `js/AnalyticsDashboard.js`. The drawing code is kept. The frame is generic: filters from `dashboard.json`, breadcrumbs of the chosen filters, `Drill`, an Indian or international number style, and a `line` chart that reuses softpay's area chart.
  - Synced with softpay on 2026-11-30: `dashboard.css` is softpay's current file (Employee of the Month folder and printed cards, 5-row tables with "Show all", phone layout, the date line under the title on phones). `dashboard.js` got the same drawing code: `winners()` / `folder()` (a screen's optional `Winners`: Kind, Period, Rank 1-3, Name, Code, Designation, Department, Score, Achievements, Note, Photo), `summary()` (a screen's optional `Summary` sentences), the 5-row collapse in `grid()` and an optional `Photo` address on `avatar()`. The module's server now produces them from the optional `top` setting in `dashboard.json` (`Screen.winners()`, see `config/DASHBOARD.md`); without `top` they draw nothing. Not ported: softpay's people search list, retention and what-if boxes, CSV download (they need softpay's payroll data).
  - `web/dashboard-page.css` is the only new styling: a slim top bar and margins, which softpay's master page provides.
  - `web/pin.js` is `js/AnalyticsPin.js`: the same glass PIN cells and vault. Changed: no starting PIN, changing a PIN needs the current PIN (the module has no login password), and unlocked values go into the table.
  - `web/requests.js` is `js/AnalyticsRequests.js`: the same ask and approve panels. Changed: you ask for a tab or for confidential details instead of a person's record.
  - Not ported: softpay's person view.
- **Don't redesign.** When softpay's look changes, copy the change across.

## Rules

- **Security**
  - Every permission is checked on the server.
  - All SQL comes from config files, never from the browser, and only SELECTs run. Use a read-only database login.
  - Secrets live only in `secrets/`. The folder ships `web.config` (IIS) and `.htaccess` (Apache) so nothing in it is served directly.
  - The page's Content-Security-Policy allows no inline scripts or styles. Set styles from JS through `element.style`, never with `style=` attributes in HTML.
  - Every POST must carry the `X-MD-Request: 1` header, which blocks cross-site form posts.
  - A sign-in link's `next` may only point inside `base_path`.
- **Sheet data**
  - Values are written RAW, so long numbers stay text and nothing is treated as a formula.
  - Key columns are never encrypted, because rows are matched by them.
  - The `_meta` tab records the `instance`, so a sheet that belongs to another app or company is refused.
- **Dashboard (phases 2–3)**
  - Figures come from the **sheet only**, never from SQL.
  - Totals hide groups of fewer than 3 people and resist differencing (port of `Analytics/TotalsGuard.vb`).
  - Confidential columns need permission **and** a 4-digit PIN.
- **Testing gotcha (Claude in Chrome):** when the tab group is recreated, an older tab can stay open and still receive clicks and typing. On 2026-11-30 that caused a stray approval and stray PIN attempts in the demo. Close old tabs, and prefer script clicks for actions that matter.
- **Windows gotcha:** Python can map `.js` to `text/plain`, so `main.py` sets the content types explicitly. Without this the browser refuses to run the script and logs no console error.

## Plan and status

Approved 2026-11-28. Build in phases and **stop after each one for the user to check**.

| Phase | Scope | Status |
|---|---|---|
| 1 | Skeleton, config, signed-link sign-in, host snippets, transfer engine + page (same popup and loader, Check data, Transfer, Force full refresh, "See Google Sheet" / "Open Analytical Dashboard", coloured header row, Sheet1 removal) | **Built.** 22 tests pass. A database-only check on softpay's live database (vSSPLHR2026) matched softpay: 7 tables, 7,238 rows, 2 warnings. The page was checked in Chrome. **Not yet run against a real Google Sheet.** |
| 2 | Generic dashboard from `config/dashboard.json`: cards with sparkline, change chip and trend panel; wheel; bars, share ring, columns, line, stacked make-up, heat board, bands, quality rings, tables; value and month filters, click-to-filter, breadcrumbs, "show as table", Refresh, roles per view/card/chart; light/dark; reads only from the sheet (cached) | **Built.** 40 tests pass. Checked in Chrome on a demo (the real module with an in-memory sheet filled by a real transfer), light and dark, with no console errors. **Not yet run against a real Google Sheet; not checked at phone width.** Privacy guard (groups under 3, differencing) is phase 3, so until then give the dashboard only to roles that may see every figure. |
| 3 | Access + privacy: levels per role and tab (named / totals / none) incl. approved requests; privacy guard (people in groups under minGroup across every dashboard slice are left out of totals); column allow/mask/deny; secret columns locked in tables and unlocked with the viewer's own PIN (port of `PinStore.vb` + `AnalyticsPin.js`, no shared starting PIN); requests + approvals (port of `AnalyticsRequests.js`); audit log (`cli audit`, `/api/audit`) | **Built 2026-11-30.** 55 tests pass, including a differencing test: changing a left-out person's amounts changes nothing a totals viewer can see across 36 filter combinations. Checked in Chrome on the demo: locked column + PIN create/unlock/lock, totals view with notes, ask panel, approve panel. Added `access.dimensions` (safe slices for totals viewers) after the demo showed the guard leaving out most people on order-like data. Not yet run against a real Google Sheet. |
| 4 | Settings page (sheet link + Test connection, encryption, cache minutes, header colour, create key; values saved in `data/module.db` win over `settings.toml` (only those four); Access log tab); service install scripts for Windows and Linux; proxy behaviour; final docs | **Built 2026-11-30.** 59 tests pass. Settings page checked in Chrome. Module behind a local reverse proxy tested (redirects, `/analytics` cookie path, Secure flag from `X-Forwarded-Proto`). **Not done on this PC:** the service scripts were only syntax-checked (installing them changes system settings), the IIS rule is untested (full IIS here has no URL Rewrite or ARR, and IIS Express has neither), and nothing has run against a real Google Sheet yet. |
| 5 (insights) | Management insights: top 3 items of the month (`top` + `subjectKind: item`), forecast on line charts, revenue growth, promote / pairs / renewals / staffing tables, daily auto-transfer, model kept in `data/module.db` | **Built 2026-12-01.** 83 tests pass. Run on the live temple data (vTmplSLV): works; the forecast is only a rough guide there (8 months of history, back-test about 114% off, shown on the page). Found and fixed while testing: a "latest" month that opened on a future month, and insights leaking the left-out people's totals to totals viewers. Not yet run against a real Google Sheet. |

## Commands

```
uv sync --extra mssql                 # or mysql / postgres; SQLite needs none
uv run pytest -q                      # tests
uv run python -m app                  # start (or start.ps1 / start.sh)
uv run python -m app.cli check        # what is still missing in the settings
uv run python -m app.cli make-link u1 "Admin" ADMIN /transfer   # test sign-in link (Git Bash: prefix MSYS_NO_PATHCONV=1)
uv run python -m app.cli reset-pin USER_ID     # forgotten PIN
uv run python -m app.cli audit 50              # the last 50 audit entries
install-service.ps1 [-CurrentUser] / install-service.sh   # run as a service
MD_SETTINGS=path/to/settings.toml     # run with another settings file (one per instance)
```
