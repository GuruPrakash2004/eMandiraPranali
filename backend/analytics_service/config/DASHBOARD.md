# Writing `dashboard.json`

The dashboard reads **only the Google Sheet** that the transfer fills. Every tab and column named here is a tab and a column header **in the sheet**, so they match `datasets.json`. Two complete examples:

- `dashboard.example.json`: customers and orders.
- `examples/softpay/dashboard.json`: softpay2030 payroll, with headcount, net pay, earnings and deductions make-up, pay bands, leave and record completeness.

Columns marked `secret` in `datasets.json` (encrypted) can never be used. The dashboard refuses to start if one is named.

## Top level

| Key | Meaning | Default |
|---|---|---|
| `title`, `subtitle` | page heading | "Analytical Dashboard" |
| `cacheMinutes` | how long the sheet is kept in memory before it is read again (an admin's **Refresh** reads it now) | 10 |
| `currency` | sign for `"format": "money"` | ₹ |
| `numberStyle` | `indian` (12,34,567 · L · Cr) or `international` (1,234,567 · K · M · B) | indian |
| `filters`, `wheel`, `views` | see below | |

## Filters

These are the drop-downs above the dashboard. A filter applies to **every tab that has its column**, and is ignored for tabs that don't.

```json
{ "id": "region", "label": "Region", "column": "region" }
{ "id": "dept",   "label": "Department", "columns": { "employees": "DEPARTMENT", "payslips": "DEPT_NAME" } }
{ "id": "month",  "label": "Month", "type": "month", "columns": { "orders": "order_date" }, "default": "latest" }
```

- A **value** filter lists every value found in the sheet. Clicking a bar, ring slice, wedge or tile for that column sets it, which is the click-to-filter.
- A **month** filter (at most one) reads `yyyy-mm…` dates. Trends end at the chosen month. `"default": "latest"` starts on the newest month.

## The wheel (optional)

The softpay headcount wheel. One wedge per group, up to 12. Choosing a wedge filters the dashboard, and the other wedges stay visible.

```json
"wheel": { "title": "Headcount by department", "note": "...", "tab": "employees", "groupBy": "DEPARTMENT", "measure": "count", "views": ["overview"] }
```

## Views, cards and charts

Each **view** is one tab button. `roles` hides a view, card or chart from anyone without one of the roles. Roles come from the host's sign-in link.

```json
{ "key": "overview", "name": "Overview", "roles": [], "cards": [ ... ], "charts": [ ... ] }
```

**Measure**: one of `"count"`, `{"sum": "col"}`, `{"avg": "col"}`, `{"min": "col"}`, `{"max": "col"}` or `{"distinct": "col"}`.

**Format**: `"format": "number" | "money" | "percent"`, with `"decimals": 0`.

**Where** (optional, on cards and charts): `"where": [{"column": "status", "op": "!=", "value": "cancelled"}]`. The ops are `= != > >= < <= in "not in" empty "not empty"`.

### Cards

```json
{ "label": "Net pay", "tab": "payslips", "measure": { "sum": "NETPAY" }, "format": "money", "note": "this month", "trend": "Net pay by month" }
```

With `trend`, the card shows a sparkline and a "▲ 3.2% on Oct 26" chip, and clicking it opens the big trend chart with 3M/6M/12M. This needs the month filter to cover the card's tab.

### Charts

| `kind` | Draws (same as softpay) | Needs |
|---|---|---|
| `bars` | gradient bars, largest first; click to filter | `groupBy` |
| `share` | ring with legend | `groupBy`; `unit` = word under the total |
| `columns` | columns per month, or per group | `"byMonth": true` or `groupBy` |
| `line` | smooth area line per month, with crosshair | month filter on the tab |
| `stacked` | make-up ring for a month, plus a month-by-month split bar | `parts` (`[{"label": "Basic", "sum": "BASICAMT"}, ...]`) or `series` (a column; the top 5 values plus "Other") |
| `heat` | tile board: a block per `groupBy` value, a tile per `across` value | `groupBy`, `across`; `unit` = word for the tiles, e.g. "departments" |
| `bands` | how many rows fall in each band of a number | `column`, `bins` (edges, smallest first) |
| `quality` | completeness rings: the share of rows where each field is filled (blank, 0, -, NA count as missing) | `fields` |
| `insights` | management tables learned from past data: `show` is a list of `growth`, `promote`, `pairs`, `renewals`, `staffing` (needs the top-level `insights` section, below) | `show` |
| `table` | sortable table | `fields`; optional `sort` (biggest first), `top` (rows, default 50), `formats` (`{"amount": "money"}`) |

Add `"forecast": 3` (1-6) to a `line` chart to project the next months: a dashed line with a shaded range (about 80%), and a back-test note ("about N% off on the last 3 months"). A month still in progress is left out of the fit. It needs at least 4 months.

Other keys: `title`, `heading` (groups charts under a heading), `note`, `top` (groups shown, default 12), `wide` (full width).

Every chart has **Show as table**.

## Top 3 cards (`"top"`, optional)

The softpay "Employee of the Month" folder: a frosted folder that opens onto the top three people, each with a photo, medal, score ring and ticked reasons. A short "What stands out" sentence is added above it.

```json
"top": [{
  "kind": "Employee of the Month", "tab": "attendance", "subject": "EMPID", "name": "EMPNAME", "code": "EMPCODE",
  "department": "DEPARTMENT", "designation": "DESIGNATION", "photo": "/EmpPhotos/{code}.jpg",
  "limit": 3, "minPeople": 5, "views": ["overview"],
  "where": [{ "column": "EMPCODE", "op": "not in", "value": ["SV99001"] }],
  "points": [{ "label": "Attendance", "weight": 100, "where": [{ "column": "AttStatus", "op": "=", "value": "P" }],
               "reason": "Present {good} of {total} recorded days" }]
}]
```

- Each person's score is the sum, over `points`, of `weight` x (their rows in the month that pass the point's `where` / all their rows in the month). Weights are normally 100 in total, so the score reads out of 100. Ties go to the first point's count, then name.
- The month is the month filter's choice; when none is chosen, the newest month in that tab. Value filters apply too.
- `where` leaves rows (people) out, such as admin staff. `minPeople` (default 5) stops a "winner" among a handful of people. `limit` is 1 to 3.
- `photo` is an address on your own site (it must start with `/`; `{code}` is replaced by the person's `code`). Without a photo the initials show.
- Only a viewer who sees the tab **by name** (admin, or `"named"` access) gets the cards. Totals-only viewers get none, and can ask for access.

## Top 3 sevas (`"top"` with `"subjectKind": "item"`)

The same folder, but for things instead of people: `{"kind": "Top 3 Sevas of the Month", "tab": "seva", "subject": "SEVA", "subjectKind": "item", "rankBy": "count", "department": "SANNIDHI"}`. `rankBy` is `"count"` or a measure such as `{"sum": "TotalAmt"}`. Each card says how the item moved against last month and the same month last year. No `points` are needed, and every viewer sees it (it counts the viewer's own allowed rows).

## Management insights (`"insights"`)

Names the columns the learned tables read: `{"tab": "seva", "date": "SEVADate", "item": "SEVA", "group": "SANNIDHI", "amount": "TotalAmt", "person": "DEVOTEE_KEY", "name": "KNAME", "phone": "MOBNUM", "calendarTab": "seva_dates", "calendarDate": "PDate", "minSupport": 5, "fyStartMonth": 4}`.

- **growth**: this month vs last month, vs the same month last year, and the financial year so far vs last year.
- **promote**: items to push next month: strong in the same month last year (needs a year of history) and not fading, or rising over the last 2 months.
- **pairs**: items the same devotees book together (support, chance, lift). Only pairs seen for at least `minSupport` different devotees are listed.
- **renewals** (named viewers only): booked this month last year and nothing since. The phone follows the `columns` rules.
- **staffing**: the busiest seva days in the next 4 weeks against what that weekday usually has.

The model is learned from the sheet and kept in `data/module.db`; it is learned again when a transfer brings new data, or when an administrator presses Refresh. For a viewer without names it is learned from the rows the privacy guard allows, never from everyone, and is not stored. The Settings page can run a transfer automatically every day at a set time (so the figures, forecast and recommendations stay current).

`"default": "latest"` on the month filter opens on the newest month of the **first tab** listed in its `columns` (so seva days booked into next year do not make the page open on an empty future month).

## Access and privacy (`"access"`)

Roles come from the host's sign-in link. Admin roles (`[roles] admin` in `settings.toml`) always see everything.

```json
"access": {
  "minGroup": 3,
  "subjects": { "payslips": "EMPID", "employees": "EMPID" },
  "dimensions": { "payslips": ["BRANCH", "DEPARTMENT"], "employees": ["BRANCH", "DEPARTMENT"] },
  "levels": {
    "HR":       { "*": "named" },
    "MANAGER":  { "employees": "named", "*": "totals" },
    "EMPLOYEE": { "payslips": "none", "*": "totals" }
  },
  "defaultLevel": "totals",
  "columns": { "employees": { "MOBNO": { "default": "mask", "HR": "allow" } } },
  "confidential": { "roles": ["HR"], "seconds": 120 },
  "approvers": ["HR"],
  "requests": true
}
```

**Levels per tab.** `"*"` means every other tab. When a person has several roles, the highest level wins.

| Level | What it shows |
|---|---|
| `named` | Everything, including tables of single records. |
| `totals` | Figures only. Tables, `bands` charts and `min`/`max` measures are held back. On a tab listed in `subjects`, the privacy guard applies. |
| `none` | Nothing from that tab, including its cards, charts and the wheel. |

**The privacy guard.** It is the generic form of softpay's `TotalsGuard`.

- `subjects` names the column that identifies the person on each tab.
- For a `totals` viewer, people are grouped by how they look in **every** way the dashboard can slice that tab: each filter, the month, each `groupBy`, `across` and `series`, and each `where`.
- Anyone in a group smaller than `minGroup` is left out of **all** of that tab's figures, on every view and with every filter. So no total, and no difference between totals, can show one or two people.
- The page says how many people were left out.
- `"dimensions": { "payslips": ["BRANCH", "DEPARTMENT"] }` limits the ways a totals viewer may slice a person tab.
  - Only those columns and the month count towards the groups, so far fewer people are left out.
  - Charts and `where` tests on other columns are held back for totals viewers, and filters on other columns don't apply to that tab (the page says so).
  - Without `dimensions`, every slice the dashboard uses counts. That is very strict when a person's rows differ a lot, such as orders with different statuses.

**Columns** (tables only): `allow`, `mask` (only the last 4 characters show) or `deny` (the column is removed). Rules can be set per role, with `"default"` for everyone else.

**Confidential details.** Encrypted (`secret`) columns may be listed **only** in a table's `fields`.

- They show as `••••`.
- People with a `confidential` role, an approved request, or an admin role can unlock them with their own 4-digit PIN for `seconds`. They create the PIN the first time.
- Five wrong PINs lock the user for 15 minutes.
- A forgotten PIN is reset with `uv run python -m app.cli reset-pin USER_ID`.

**Requests.** When something is held back, the page offers "Need more access?" with a reason and a duration (1 hour to 3 days).

- `approvers` (and admins) see the waiting requests at the top of the dashboard.
- Nobody decides their own request.
- Approved access ends by itself.

**Audit log.** Transfers, PIN changes and wrong PINs, confidential details shown or refused, requests and decisions are all recorded. Read it with `uv run python -m app.cli audit` (or `POST <base>/api/audit` as an admin). It never holds a PIN or a confidential value.
