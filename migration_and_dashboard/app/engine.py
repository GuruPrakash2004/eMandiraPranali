"""Database -> Google Sheet transfer engine (port of softpay2030 Sheets/TransferEngine.vb).

It knows nothing about databases, Google or the web: it takes the source rows of one table and a SheetStore,
and makes the tab match the rows exactly.

Per tab: read the live tab, compare it with the source row by row and cell by cell, then
unchanged / delta (only new, changed and removed rows, in one all-or-nothing request) / full refresh
(write a staging tab, verify it, swap it in with one all-or-nothing request). Every run reads the tab back and
compares every cell. Nothing is kept between runs, so edits made in the sheet are found and repaired.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Protocol

STAGING_PREFIX = "__stg_"
DELTA_MAX_CHANGES = 500          # more changes than this -> full refresh
DELTA_MAX_FRACTION = 0.25        # more than 25% of rows -> full refresh
SEP = "\x1f"


@dataclass
class SheetTable:
    header: list[str]
    kinds: list[str]                                   # n = number, s = text, d = date (held as text)
    rows: list[list] = field(default_factory=list)     # cells are float or str; "" = blank


@dataclass
class RowUpdate:
    data_index: int                                    # 0 = first row under the header
    cells: list


class SheetStore(Protocol):
    def read_tab(self, tab: str) -> list[list] | None: ...
    def write_new_tab(self, tab: str, rows: list[list], columns: int) -> None: ...
    def swap_in(self, staging: str, live: str) -> None: ...
    def apply_delta(self, tab: str, updates: list[RowUpdate], deletes: list[int], appends: list[list], columns: int) -> None: ...
    def delete_tab(self, tab: str) -> None: ...


class CellCipher(Protocol):
    def encrypt(self, plain: str, context: str) -> str: ...
    def try_decrypt(self, text: str, context: str) -> str | None: ...


@dataclass
class Check:
    name: str
    ok: bool
    detail: str = ""


@dataclass
class TabResult:
    tab: str
    ok: bool = True
    skipped: bool = False
    mode: str = ""                  # unchanged | delta | full | ""
    reason: str = ""
    added: int = 0
    changed: int = 0
    removed: int = 0
    rows: int = 0
    seconds: float = 0.0
    checks: list[Check] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)    # data quality findings: shown, they do not stop the copy

    def check(self, name: str, passed: bool, detail: str = "") -> None:
        self.checks.append(Check(name, passed, detail))
        if not passed:
            self.ok = False

    def to_json(self) -> dict:
        return {"Tab": self.tab, "Ok": self.ok, "Skipped": self.skipped, "Mode": self.mode, "Reason": self.reason,
                "Added": self.added, "Changed": self.changed, "Removed": self.removed, "Rows": self.rows,
                "Seconds": round(self.seconds, 1),
                "Checks": [{"Name": c.name, "Ok": c.ok, "Detail": c.detail} for c in self.checks],
                "Warnings": list(self.warnings)}


def text(v) -> str:
    if v is None:
        return ""
    if isinstance(v, float):
        if v.is_integer() and abs(v) < 1e15:
            return str(int(v))
        return repr(v)
    return str(v)


def key_of(row: list, key_idx: list[int]) -> str:
    return SEP.join(text(row[i]) for i in key_idx)


def cell_context(tab: str, column: str, key: str) -> str:
    """What an encrypted cell is bound to: its tab, column and row key."""
    return tab + SEP + column + SEP + key


def _normalise(v, kind: str):
    """A cell as read from the sheet. A value of the wrong type stays as it is, so it shows up as a difference."""
    if v is None:
        return ""
    if isinstance(v, str):
        return v
    if kind == "n" and isinstance(v, (bool, int, float)):
        return float(v)
    return v


def same_cell(a, b) -> bool:
    if a is None or b is None:
        return False
    if isinstance(a, float) and isinstance(b, float):
        return math.isclose(a, b, rel_tol=0, abs_tol=1e-9 * max(1.0, abs(a)))
    if isinstance(a, str) and isinstance(b, str):
        return a == b
    return False


def _same_row(a: list, b: list) -> bool:
    return all(same_cell(x, y) for x, y in zip(a, b))


@dataclass
class _Work:
    tab: str
    source: SheetTable
    key_idx: list[int]
    secret: list[bool]
    keys: list[str] = field(default_factory=list)
    by_key: dict[str, list] = field(default_factory=dict)


@dataclass
class _Live:
    header_matches: bool
    rows: list[list] = field(default_factory=list)     # decoded; a cell that could not be decoded is None
    keys: list[str] = field(default_factory=list)
    duplicate_keys: int = 0


@dataclass
class _Diff:
    added: list[str] = field(default_factory=list)
    changed: list[str] = field(default_factory=list)
    removed: list[str] = field(default_factory=list)

    @property
    def count(self) -> int:
        return len(self.added) + len(self.changed) + len(self.removed)


class TransferEngine:
    def __init__(self, store: SheetStore, cipher: CellCipher | None, secret_columns: dict[str, list[str]] | None = None):
        """secret_columns: tab -> column names to encrypt. cipher None = write every column as plain text."""
        self.store = store
        self.cipher = cipher
        self.secret_columns = {t.lower(): {c.lower() for c in cols} for t, cols in (secret_columns or {}).items()}

    def sync(self, tab: str, key_columns: list[str], source: SheetTable, expected_rows: int, force: bool) -> TabResult:
        res = TabResult(tab=tab, rows=len(source.rows))
        w = self._prepare(tab, key_columns, source, res)
        if w is None:
            return res
        res.check("rows read = database COUNT(*)", len(source.rows) == expected_rows, f"{len(source.rows)} vs {expected_rows}")
        if not res.ok:
            return res          # the live tab is left as it was

        values = self.store.read_tab(tab)
        live = None if values is None else self._decode(w, values)
        d = None
        why = ""
        if force:
            why = "forced full refresh"
        elif live is None:
            why = "first run (the tab does not exist)"
        elif not live.header_matches:
            why = "columns changed"
        elif live.duplicate_keys > 0:
            why = "repeated rows in the sheet"
        else:
            d = self._compare(w, live)
            res.added, res.changed, res.removed = len(d.added), len(d.changed), len(d.removed)
            if d.count == 0:
                res.mode = "unchanged"
                self._verify(res, w, live)
                return res
            if d.count > DELTA_MAX_CHANGES or d.count > DELTA_MAX_FRACTION * max(1, len(w.keys)):
                why = f"many changes ({d.count})"

        if not why:
            try:
                self._apply_delta(w, live, d)
                after = self._read_decoded(w, tab)
                failure = self._mismatch(w, after)
                if not failure:
                    res.mode = "delta"
                    self._verify(res, w, after)
                    return res
                why = f"delta check failed ({failure}), rebuilt in full"
            except Exception as e:      # noqa: BLE001 - any failure falls back to the safe full refresh
                why = f"delta failed ({e}), rebuilt in full"

        res.mode = "full"
        res.reason = why
        self._full_refresh(w, res)
        return res

    # ------------------------------------------------------------ source preparation

    def _prepare(self, tab, key_columns, source: SheetTable, res: TabResult) -> _Work | None:
        n = len(source.header)
        lowered = [h.lower() for h in source.header]
        res.check("no repeated column names", len(set(lowered)) == n, f"{n} columns")
        key_idx = [lowered.index(k.lower()) if k.lower() in lowered else -1 for k in key_columns]
        res.check("key columns present", all(i >= 0 for i in key_idx), "+".join(key_columns))
        if not res.ok:
            return None
        wanted = self.secret_columns.get(tab.lower(), set())
        # encrypted columns are held and compared as text (keys are never encrypted: rows are matched by them)
        secret = [self.cipher is not None and lowered[c] in wanted and c not in key_idx for c in range(n)]
        kinds = ["s" if secret[c] else source.kinds[c] for c in range(n)]
        w = _Work(tab, SheetTable(list(source.header), kinds), key_idx, secret)
        duplicates = 0
        for r in source.rows:
            row = [text(v) if secret[c] else v for c, v in enumerate(r)]
            w.source.rows.append(row)
            k = key_of(row, key_idx)
            if k in w.by_key:
                duplicates += 1
            else:
                w.by_key[k] = row
                w.keys.append(k)
        res.check(f"key ({'+'.join(key_columns)}) unique in the database", duplicates == 0, f"{duplicates} duplicates")
        return w if res.ok else None

    # ------------------------------------------------------------ encrypt / decrypt

    def _encode(self, w: _Work, row: list) -> list:
        out = list(row)
        k = key_of(row, w.key_idx)
        for c, v in enumerate(out):
            if w.secret[c] and text(v) != "":
                out[c] = self.cipher.encrypt(text(v), cell_context(w.tab, w.source.header[c], k))
        return out

    def _decode(self, w: _Work, values: list[list]) -> _Live:
        n = len(w.source.header)
        head = values[0] if values else []
        live = _Live(header_matches=len(head) == n and all(text(head[i]) == w.source.header[i] for i in range(n)))
        if not live.header_matches:
            return live
        seen: set[str] = set()
        for raw in values[1:]:
            row = [_normalise(raw[c] if c < len(raw) else None, w.source.kinds[c]) for c in range(n)]
            k = key_of(row, w.key_idx)
            for c in range(n):
                if w.secret[c] and text(row[c]) != "":
                    plain = self.cipher.try_decrypt(row[c], cell_context(w.tab, w.source.header[c], k)) if isinstance(row[c], str) else None
                    row[c] = plain
            if k in seen:
                live.duplicate_keys += 1
            seen.add(k)
            live.rows.append(row)
            live.keys.append(k)
        return live

    # ------------------------------------------------------------ compare, delta, full refresh

    @staticmethod
    def _compare(w: _Work, live: _Live) -> _Diff:
        d = _Diff()
        in_sheet = set(live.keys)
        for k, row in zip(live.keys, live.rows):
            src = w.by_key.get(k)
            if src is None:
                d.removed.append(k)
            elif not _same_row(src, row):
                d.changed.append(k)
        d.added = [k for k in w.keys if k not in in_sheet]
        return d

    def _apply_delta(self, w: _Work, live: _Live, d: _Diff) -> None:
        position = {k: i for i, k in enumerate(live.keys)}
        updates = [RowUpdate(position[k], self._encode(w, w.by_key[k])) for k in d.changed]
        deletes = sorted((position[k] for k in d.removed), reverse=True)
        appends = [self._encode(w, w.by_key[k]) for k in d.added]
        self.store.apply_delta(w.tab, updates, deletes, appends, len(w.source.header))

    def _read_decoded(self, w: _Work, tab: str) -> _Live | None:
        values = self.store.read_tab(tab)
        return None if values is None else self._decode(w, values)

    def _mismatch(self, w: _Work, live: _Live | None) -> str:
        """"" when the tab holds exactly the source rows (in any order). Never quotes cell values."""
        if live is None:
            return "the tab is missing"
        if not live.header_matches:
            return "header differs from the database columns"
        if len(live.rows) != len(w.keys):
            return f"row count {len(live.rows)} vs {len(w.keys)}"
        if live.duplicate_keys:
            return f"{live.duplicate_keys} repeated rows"
        d = self._compare(w, live)
        if d.count == 0:
            return ""
        columns: set[str] = set()
        for k, row in zip(live.keys, live.rows):
            src = w.by_key.get(k)
            if src is not None:
                columns.update(w.source.header[c] for c in range(len(src)) if not same_cell(src[c], row[c]))
        cols = ", ".join(sorted(columns)[:5])
        return f"{d.count} rows differ" + (f" in {cols}" if cols else "")

    def _verify(self, res: TabResult, w: _Work, live: _Live | None) -> None:
        failure = self._mismatch(w, live)
        res.check("every row and cell in the sheet matches the database", not failure,
                  failure or f"{len(w.keys)} rows, {len(w.source.header)} columns")

    def _full_refresh(self, w: _Work, res: TabResult) -> None:
        n = len(w.source.header)
        staging = STAGING_PREFIX + w.tab
        rows = [list(w.source.header)] + [self._encode(w, r) for r in w.source.rows]
        try:
            self.store.write_new_tab(staging, rows, n)
            staging_failure = self._mismatch(w, self._read_decoded(w, staging))
            res.check("staging copy matches the database", not staging_failure, staging_failure)
            if staging_failure:
                return          # the live tab is left as it was
            self.store.swap_in(staging, w.tab)
            self._verify(res, w, self._read_decoded(w, w.tab))
        finally:
            try:
                self.store.delete_tab(staging)       # does nothing after a successful swap
            except Exception:                       # noqa: BLE001 - a leftover staging tab is replaced next run
                pass
