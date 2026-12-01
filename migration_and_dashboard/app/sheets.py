"""SheetStore on the Google Sheets API, signed in as the service account (port of softpay2030 GoogleSheetStore.vb).
Values are written RAW / as typed cell values, so long numbers stay text and nothing is ever treated as a formula."""
from __future__ import annotations

import json
import re
import time
from pathlib import Path

from google.oauth2 import service_account
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError

from .engine import RowUpdate, text

MAX_CELLS_PER_WRITE = 100_000
PROTECTION_TEXT = "Managed by the migration module - read only"
SCOPES = ["https://www.googleapis.com/auth/spreadsheets"]


def _a1(tab: str) -> str:
    return "'" + tab.replace("'", "''") + "'"


def _color(hex_color: str) -> dict:
    h = hex_color.lstrip("#")
    return {"red": int(h[0:2], 16) / 255, "green": int(h[2:4], 16) / 255, "blue": int(h[4:6], 16) / 255}


def _attempt(call):
    """Google limits requests per minute: wait and try again on "too many requests" and server errors."""
    wait = 2.0
    for _ in range(5):
        try:
            return call()
        except HttpError as e:
            if e.resp.status != 429 and e.resp.status < 500:
                raise
        except (ConnectionError, TimeoutError):
            pass
        time.sleep(wait)
        wait *= 2
    return call()


def _to_cell(v) -> dict:
    if isinstance(v, float):
        return {"userEnteredValue": {"numberValue": v}}
    s = text(v)
    return {"userEnteredValue": {"stringValue": s}} if s else {}


class GoogleSheetStore:
    def __init__(self, spreadsheet_id: str, key_file: Path, header_color: str = "#b45309"):
        info = json.loads(key_file.read_text(encoding="utf-8"))
        creds = service_account.Credentials.from_service_account_info(info, scopes=SCOPES)
        self.account_email = info.get("client_email", "")
        self.id = spreadsheet_id
        self.header_color = header_color
        self._api = build("sheets", "v4", credentials=creds, cache_discovery=False).spreadsheets()
        self._book: dict | None = None      # tab list, re-read after any change to the tabs

    # ------------------------------------------------------------ book

    def _get_book(self) -> dict:
        if self._book is None:
            self._book = _attempt(lambda: self._api.get(
                spreadsheetId=self.id,
                fields="properties(title),sheets(properties(sheetId,title,gridProperties),protectedRanges(protectedRangeId,description))",
            ).execute())
        return self._book

    def title(self) -> str:
        return self._get_book()["properties"]["title"]

    def _sheets(self) -> list[dict]:
        return self._get_book().get("sheets", [])

    def _find(self, tab: str) -> dict | None:
        return next((s for s in self._sheets() if s["properties"]["title"].lower() == tab.lower()), None)

    def _batch(self, requests: list[dict]) -> None:
        if not requests:
            return
        self._book = None
        _attempt(lambda: self._api.batchUpdate(spreadsheetId=self.id, body={"requests": requests}).execute())
        self._book = None

    def test_write_access(self) -> None:
        """Confirms the service account can both read and edit the spreadsheet (adds and removes an empty tab in one request)."""
        probe = 912830001
        self._batch([{"addSheet": {"properties": {"sheetId": probe, "title": "__access_test"}}},
                     {"deleteSheet": {"sheetId": probe}}])

    # ------------------------------------------------------------ read

    def read_tab(self, tab: str) -> list[list] | None:
        if self._find(tab) is None:
            return None
        res = _attempt(lambda: self._api.values().get(
            spreadsheetId=self.id, range=_a1(tab), valueRenderOption="UNFORMATTED_VALUE").execute())
        return [list(r) for r in res.get("values", [])]

    def read_tabs(self, tabs: list[str]) -> dict[str, list[list]]:
        """Several tabs in one request; a tab that does not exist is left out of the answer."""
        present = [t for t in tabs if self._find(t) is not None]
        if not present:
            return {}
        res = _attempt(lambda: self._api.values().batchGet(
            spreadsheetId=self.id, ranges=[_a1(t) for t in present], valueRenderOption="UNFORMATTED_VALUE").execute())
        # the answers come in the order of the ranges asked for
        return {t: [list(r) for r in vr.get("values", [])] for t, vr in zip(present, res.get("valueRanges", []))}

    # ------------------------------------------------------------ write

    def write_new_tab(self, tab: str, rows: list[list], columns: int) -> None:
        self.delete_tab(tab)
        self._batch([{"addSheet": {"properties": {"title": tab, "gridProperties": {
            "rowCount": max(len(rows), 2), "columnCount": columns}}}}])
        per_write = max(1, MAX_CELLS_PER_WRITE // columns)
        for offset in range(0, len(rows), per_write):
            part = [[("" if v is None else v) for v in r] for r in rows[offset:offset + per_write]]
            rng = f"{_a1(tab)}!A{offset + 1}"
            _attempt(lambda: self._api.values().update(
                spreadsheetId=self.id, range=rng, valueInputOption="RAW", body={"values": part}).execute())

    def swap_in(self, staging: str, live_tab: str) -> None:
        stg = self._find(staging)
        if stg is None:
            raise LookupError("The staging tab is missing.")
        live = self._find(live_tab)
        grid = stg["properties"]["gridProperties"]
        rows, cols = grid["rowCount"], grid["columnCount"]
        stg_id = stg["properties"]["sheetId"]
        live_id = stg_id if live is None else live["properties"]["sheetId"]
        requests: list[dict] = []
        if live is None:
            requests.append({"updateSheetProperties": {
                "properties": {"sheetId": live_id, "title": live_tab, "gridProperties": {"frozenRowCount": 1}},
                "fields": "title,gridProperties.frozenRowCount"}})
        else:
            # the live tab keeps its id, so charts and links that point at it keep working
            requests += [
                {"updateSheetProperties": {
                    "properties": {"sheetId": live_id, "gridProperties": {"rowCount": rows, "columnCount": cols, "frozenRowCount": 1}},
                    "fields": "gridProperties.rowCount,gridProperties.columnCount,gridProperties.frozenRowCount"}},
                {"updateCells": {"range": {"sheetId": live_id}, "fields": "userEnteredValue"}},
                {"copyPaste": {
                    "source": {"sheetId": stg_id, "startRowIndex": 0, "endRowIndex": rows, "startColumnIndex": 0, "endColumnIndex": cols},
                    "destination": {"sheetId": live_id, "startRowIndex": 0, "endRowIndex": rows, "startColumnIndex": 0, "endColumnIndex": cols},
                    "pasteType": "PASTE_NORMAL"}},
                {"deleteSheet": {"sheetId": stg_id}},
            ]
        requests.append(self._header_style(live_id))
        self._batch(requests)

    def apply_delta(self, tab: str, updates: list[RowUpdate], deletes: list[int], appends: list[list], columns: int) -> None:
        sheet = self._find(tab)
        if sheet is None:
            raise LookupError("The tab is missing.")
        sid = sheet["properties"]["sheetId"]
        requests: list[dict] = [{"updateCells": {
            "start": {"sheetId": sid, "rowIndex": u.data_index + 1, "columnIndex": 0},
            "rows": [{"values": [_to_cell(v) for v in u.cells]}], "fields": "userEnteredValue"}} for u in updates]
        for i in sorted(deletes, reverse=True):          # bottom-up keeps the other positions valid
            requests.append({"deleteDimension": {"range": {"sheetId": sid, "dimension": "ROWS", "startIndex": i + 1, "endIndex": i + 2}}})
        if appends:
            requests.append({"appendCells": {"sheetId": sid, "rows": [{"values": [_to_cell(v) for v in r]} for r in appends],
                                             "fields": "userEnteredValue"}})
        self._batch(requests)

    def delete_tab(self, tab: str) -> None:
        sheet = self._find(tab)
        if sheet is not None:
            self._batch([{"deleteSheet": {"sheetId": sheet["properties"]["sheetId"]}}])

    # ------------------------------------------------------------ finishing touches

    def _header_style(self, sheet_id: int) -> dict:
        """Colours the first row of a tab (formatting only; the values are not touched)."""
        return {"repeatCell": {
            "range": {"sheetId": sheet_id, "startRowIndex": 0, "endRowIndex": 1},
            "cell": {"userEnteredFormat": {"backgroundColor": _color(self.header_color), "verticalAlignment": "MIDDLE",
                                           "textFormat": {"bold": True, "foregroundColor": {"red": 1, "green": 1, "blue": 1}}}},
            "fields": "userEnteredFormat(backgroundColor,verticalAlignment,textFormat.bold,textFormat.foregroundColor)"}}

    def style_headers(self, tabs: list[str]) -> None:
        """Runs after every transfer, so tabs that only received changed rows get the colour too."""
        self._batch([self._header_style(s["properties"]["sheetId"]) for t in tabs if (s := self._find(t))])

    def remove_empty_default_tabs(self, keep: list[str]) -> None:
        """Deletes Google's empty starting tabs ("Sheet1", "Sheet2", ...). A tab with any value in it, a tab with another
        name and the tabs in keep are never touched, and at least one tab always remains."""
        kept = {k.lower() for k in keep}
        sheets = self._sheets()
        candidates = [s["properties"]["title"] for s in sheets
                      if s["properties"]["title"].lower() not in kept and re.fullmatch(r"sheet\d+", s["properties"]["title"], re.I)]
        if not candidates:
            return
        values = self.read_tabs(candidates)
        empty = [t for t, rows in values.items() if all(text(c) == "" for r in rows for c in r)]
        if len(empty) >= len(sheets):
            empty.pop()                  # Google needs one tab left
        self._batch([{"deleteSheet": {"sheetId": self._find(t)["properties"]["sheetId"]}} for t in empty])

    def protect(self, tabs: list[str]) -> None:
        """Locks these tabs so only the service account (and the sheet's owner, whom Google never locks out) can edit."""
        requests = []
        for t in tabs:
            s = self._find(t)
            if s is None or any(p.get("description") == PROTECTION_TEXT for p in s.get("protectedRanges", [])):
                continue
            requests.append({"addProtectedRange": {"protectedRange": {
                "range": {"sheetId": s["properties"]["sheetId"]}, "description": PROTECTION_TEXT,
                "editors": {"users": [self.account_email]}}}})
        self._batch(requests)
