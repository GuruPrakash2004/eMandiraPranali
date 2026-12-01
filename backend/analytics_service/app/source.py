"""Reads the transfer tables from the host's database (any database SQLAlchemy supports). It only ever SELECTs, and
only the SQL written in config/datasets.json: nothing from the browser."""
from __future__ import annotations

import datetime as dt
import decimal
import re

from sqlalchemy import create_engine, inspect, text as sql_text
from sqlalchemy.engine import Connection, Engine

from .engine import SheetTable

TIMEOUT_SECONDS = 300
# {columns:schema.table:alias} or {columns:table:alias} = every column of that table, with that alias
COLUMNS_TOKEN = re.compile(r"\{columns:([A-Za-z0-9_.]+):([A-Za-z0-9_]+)\}")
SKIPPED_TYPES = ("BINARY", "VARBINARY", "IMAGE", "BLOB", "BYTEA", "TIMESTAMP_ROWVERSION", "ROWVERSION", "XML",
                 "GEOGRAPHY", "GEOMETRY", "HIERARCHYID", "SQL_VARIANT", "LARGEBINARY")


def make_engine(url: str) -> Engine:
    return create_engine(url, pool_pre_ping=True, future=True)


def _is_skipped(col_type) -> bool:
    name = type(col_type).__name__.upper()
    if name == "TIMESTAMP" and "mssql" in type(col_type).__module__:
        return True                          # SQL Server TIMESTAMP is a row version, not a date
    return any(t == name or name.endswith(t) for t in SKIPPED_TYPES)


def expand_sql(conn: Connection, sql: str) -> str:
    def columns(m: re.Match) -> str:
        table, alias = m.group(1), m.group(2)
        schema, _, name = table.rpartition(".")
        cols = inspect(conn).get_columns(name, schema=schema or None)
        quote = conn.dialect.identifier_preparer.quote
        parts = [f"{alias}.{quote(c['name'])}" for c in cols if not _is_skipped(c["type"])]
        if not parts:
            raise LookupError(f"Table {table} was not found.")
        return ", ".join(parts)
    return COLUMNS_TOKEN.sub(columns, sql)


def count(conn: Connection, sql: str) -> int:
    return int(conn.execute(sql_text(sql)).scalar() or 0)


def _kind(values) -> str:
    for v in values:
        if v is None:
            continue
        if isinstance(v, (dt.date, dt.datetime)):
            return "d"
        if isinstance(v, (bool, int, float, decimal.Decimal)):
            return "n"
        return "s"
    return "s"


def _cell(v, kind: str, as_text: bool):
    if v is None:
        return ""
    if kind == "n" and not as_text:
        return float(v)
    if kind == "n":                       # a number that must keep every digit (an ID or account number)
        d = decimal.Decimal(v)
        return str(d.quantize(decimal.Decimal(1))) if d == d.to_integral_value() else str(d)
    if kind == "d":
        if isinstance(v, dt.datetime):
            return v.strftime("%Y-%m-%d") if v.time() == dt.time(0) else v.strftime("%Y-%m-%d %H:%M:%S")
        return v.isoformat()
    if isinstance(v, (bytes, bytearray, memoryview)):
        return ""                         # pictures and other binary data do not go to a sheet
    return str(v).strip(" ")


def read_table(conn: Connection, expanded_sql: str, as_text: list[str] | None = None) -> SheetTable:
    result = conn.execute(sql_text(expanded_sql))
    header = list(result.keys())
    rows = result.fetchall()
    keep_text = {c.lower() for c in (as_text or [])}
    raw_kinds = [_kind(r[c] for r in rows) for c in range(len(header))]
    text_cols = [h.lower() in keep_text for h in header]
    table = SheetTable(header, ["s" if text_cols[c] else k for c, k in enumerate(raw_kinds)])
    for r in rows:
        table.rows.append([_cell(r[c], raw_kinds[c], text_cols[c]) for c in range(len(header))])
    return table
