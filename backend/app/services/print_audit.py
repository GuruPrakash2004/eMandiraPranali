"""
Reprint-fraud control, step 3: tell management in plain sentences, not a raw log table.

Feeds the ADMIN-only Reprint Monitor page (Administration menu). Everything here reads WebPrintLog
(app/core/web_schema.py); nothing here writes to it - that is app/print/print_log.py.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta

from sqlalchemy import text
from sqlalchemy.engine import Connection

from app.core import capabilities
from app.services import print_audit_settings


def _window(from_date: date | None, to_date: date | None) -> tuple[datetime, datetime]:
    from_date = from_date or (date.today() - timedelta(days=7))
    to_date = to_date or date.today()
    start = datetime.combine(from_date, datetime.min.time())
    end_exclusive = datetime.combine(to_date, datetime.min.time()) + timedelta(days=1)
    return start, end_exclusive


def _fmt_amount(v) -> str:
    try:
        return f"₹{float(v):,.0f}"
    except (TypeError, ValueError):
        return ""


def _fmt_time(v) -> str:
    try:
        return v.strftime("%I:%M %p").lstrip("0")
    except AttributeError:
        return ""


def _fmt_date(v) -> str:
    try:
        return v.strftime("%d %b")
    except AttributeError:
        return ""


def available() -> bool:
    return capabilities.has_table("WebPrintLog")


def summary(conn: Connection, from_date: date | None, to_date: date | None) -> dict:
    settings = print_audit_settings.get()
    if not settings["enabled"]:
        return {"enabled": False, "available": available(), "attention": [], "sentences": [], "by_user": []}
    if not available():
        return {"enabled": True, "available": False, "attention": [], "sentences": [], "by_user": []}

    start, end = _window(from_date, to_date)
    attention_copies = settings["attention_copies"]

    # "last printed by" is kept out of the GROUP BY aggregate (SQL Server rejects an aggregate whose expression itself
    # contains another aggregate/subquery) - a ROW_NUMBER CTE joined back onto the grouped totals instead.
    rows = conn.execute(
        text(
            """
            WITH Agg AS (
                SELECT DocID, RecordID, MAX(BillNo) AS BillNo, MAX(PartyName) AS PartyName, MAX(Amount) AS Amount,
                       MAX(BillDate) AS BillDate, MAX(CopyNo) AS Copies, MIN(AtLocal) AS FirstAt, MAX(AtLocal) AS LastAt
                FROM WebPrintLog
                WHERE AtLocal >= :start AND AtLocal < :end
                GROUP BY DocID, RecordID
                HAVING MAX(CopyNo) >= :att
            ),
            Last AS (
                SELECT DocID, RecordID, UserCode, ROW_NUMBER() OVER (PARTITION BY DocID, RecordID ORDER BY PrintID DESC) AS rn
                FROM WebPrintLog
            )
            SELECT a.DocID, a.RecordID, a.BillNo, a.PartyName, a.Amount, a.BillDate, a.Copies, a.FirstAt, a.LastAt, l.UserCode AS LastBy
            FROM Agg a
            LEFT JOIN Last l ON l.DocID = a.DocID AND l.RecordID = a.RecordID AND l.rn = 1
            ORDER BY a.Copies DESC, a.LastAt DESC
            """
        ),
        {"start": start, "end": end, "att": attention_copies},
    ).mappings().all()

    attention = []
    sentences = []
    for r in rows:
        extra = int(r["Copies"]) - 1
        who = (r["LastBy"] or "").strip().upper() or "an unknown user"
        bill = r["BillNo"] or f"record {r['RecordID']}"
        party = r["PartyName"] or "unknown party"
        amount = _fmt_amount(r["Amount"])
        when = _fmt_date(r["BillDate"])
        attention.append(
            {
                "doc_id": r["DocID"], "record_id": r["RecordID"], "bill_no": r["BillNo"], "party_name": r["PartyName"],
                "amount": r["Amount"], "copies": int(r["Copies"]), "extra_copies": extra, "last_by": r["LastBy"],
                "first_at": r["FirstAt"], "last_at": r["LastAt"],
            }
        )
        pieces = [f"Bill {bill}"]
        if party or amount or when:
            pieces.append(f"({', '.join(p for p in (party, amount, (f'on {when}' if when else None)) if p)})")
        sentences.append(
            f"{' '.join(pieces)} was printed **{r['Copies']} times** — first {_fmt_time(r['FirstAt'])}, "
            f"latest {_fmt_time(r['LastAt'])}, by {who}. {extra} extra cop{'y' if extra == 1 else 'ies'}."
        )

    # per-cashier: how many distinct bills printed vs how many slips actually came off the printer
    by_user_rows = conn.execute(
        text(
            """
            SELECT UserCode, COUNT(DISTINCT CONCAT(DocID, '-', RecordID)) AS Bills, SUM(1) AS Slips,
                   SUM(CASE WHEN CopyNo > 1 THEN 1 ELSE 0 END) AS Extra
            FROM WebPrintLog
            WHERE AtLocal >= :start AND AtLocal < :end AND Kind IN ('PRINT', 'BROWSER')
            GROUP BY UserCode
            ORDER BY Extra DESC
            """
        ),
        {"start": start, "end": end},
    ).mappings().all()
    by_user = []
    for r in by_user_rows:
        who = (r["UserCode"] or "").strip().upper() or "Unknown"
        extra = int(r["Extra"] or 0)
        by_user.append({"user_code": r["UserCode"], "bills": int(r["Bills"]), "slips": int(r["Slips"]), "extra_copies": extra})
        if extra > 0:
            sentences.append(f"{who} printed {int(r['Slips'])} slips for {int(r['Bills'])} bills today — **{extra} extra cop{'y' if extra == 1 else 'ies'}**.")

    return {"enabled": True, "available": True, "attention": attention, "sentences": sentences, "by_user": by_user}


def bill_history(conn: Connection, doc_id: int, record_id: int) -> list[dict]:
    if not available():
        return []
    rows = conn.execute(
        text(
            "SELECT PrintID, AtLocal, UserCode, Kind, CopyNo, Channel, Watermarked, OptionName "
            "FROM WebPrintLog WHERE DocID = :d AND RecordID = :r ORDER BY PrintID"
        ),
        {"d": doc_id, "r": record_id},
    ).mappings().all()
    return [
        {
            "at": r["AtLocal"], "user_code": r["UserCode"], "kind": r["Kind"], "copy_no": r["CopyNo"],
            "channel": r["Channel"], "watermarked": r["Watermarked"] == "Y", "option_name": r["OptionName"],
        }
        for r in rows
    ]
