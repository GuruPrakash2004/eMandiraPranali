"""
Reprint-fraud control, step 1: count and log every print.

The fraud this closes: a cashier opens an already-saved bill from "Recent" and reprints it,
handing the duplicate slip to a different devotee as if it were their own bill - no new
transaction, so the cash never shows up in the books. Today print and reprint are the same
code path with zero logging; this module is the only place that changes.

Gated on two independent switches, either of which turns this into a no-op:
  * print_audit_settings.enabled() - the Global Settings > Other Settings > Reprint Monitoring switch (off by default)
  * capabilities.has_table("WebPrintLog") - a login without CREATE rights, or provisioning that hasn't run yet

A logging failure must NEVER fail a print: every DB error here is caught and logged, not raised.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import bindparam, text
from sqlalchemy.engine import Connection

from app.core import capabilities
from app.core.config import get_settings
from app.print.rpt_print import PrintJob

log = logging.getLogger(__name__)

# Best-effort party/amount column per document - schemas vary (seva: KNAME/TotalAmt, donation: DONOR/TOTAMT...);
# never guessed into raw SQL (capabilities.has_col gates every name first, same discipline as rpt_print._parameter_value).
_PARTY_CANDIDATES = ("KNAME", "DONOR", "NMEOFFUNC", "PARTYNAME", "CUSTNAME", "NAME")
_AMOUNT_CANDIDATES = ("TotalAmt", "TOTAMT", "NETAMT", "GrossAmt", "Amount", "NetAmt")


@dataclass(frozen=True)
class Mark:
    copy_no: int
    at_local: datetime
    user_code: str
    bill_no: str


def _sh_form(conn: Connection, doc_id: int) -> str | None:
    sh = conn.execute(text("SELECT DocShForm, HdrTblName FROM UtlTransactions WHERE DocID = :d"), {"d": doc_id}).first()
    return sh


def _bill_facts(conn: Connection, doc_id: int, record_id: int) -> dict:
    """Best-effort BillNo/PartyName/Amount/BillDate/EnteredBy for one record - denormalised into WebPrintLog so the
    report still reads correctly after the bill is edited or cancelled. Never raises: missing facts are just NULL."""
    out = {"doc_name": None, "bill_no": None, "party_name": None, "amount": None, "bill_date": None, "entered_by": None}
    try:
        row = _sh_form(conn, doc_id)
        if not row:
            return out
        sh, table = row
        sh = (sh or "").strip()
        table = (table or "").strip()
        if not sh or not table or not capabilities.has_table(table):
            return out
        out["doc_name"] = sh
        party_col = next((c for c in _PARTY_CANDIDATES if capabilities.has_col(table, c)), None)
        amount_col = next((c for c in _AMOUNT_CANDIDATES if capabilities.has_col(table, c)), None)
        no_col = f"Print{sh}NO" if capabilities.has_col(table, f"Print{sh}NO") else f"{sh}NO"
        date_col = f"{sh}Date" if capabilities.has_col(table, f"{sh}Date") else None
        id_col = f"{sh}ID"
        if not capabilities.has_col(table, no_col) or not capabilities.has_col(table, id_col):
            return out
        select = [f"[{no_col}] AS BillNo", "[AddedBy] AS EnteredBy" if capabilities.has_col(table, "AddedBy") else "NULL AS EnteredBy"]
        select.append(f"[{party_col}] AS PartyName" if party_col else "NULL AS PartyName")
        select.append(f"[{amount_col}] AS Amount" if amount_col else "NULL AS Amount")
        select.append(f"[{date_col}] AS BillDate" if date_col else "NULL AS BillDate")
        r = conn.execute(text(f"SELECT {', '.join(select)} FROM [{table}] WHERE [{id_col}] = :id"), {"id": record_id}).mappings().first()
        if r:
            out.update(bill_no=r["BillNo"], party_name=r["PartyName"], amount=r["Amount"], bill_date=r["BillDate"], entered_by=r["EnteredBy"])
    except Exception as exc:  # noqa: BLE001 - facts are a nice-to-have, never block the print or the count
        log.warning("print_log: could not resolve bill facts for doc %s record %s (%s)", doc_id, record_id, exc)
    return out


def record(
    conn: Connection,
    *,
    doc_id: int,
    record_id: int,
    option_name: str | None,
    user_code: str,
    kind: str,
    channel: str | None = None,
    client_info: str | None = None,
) -> Mark | None:
    """Logs one print/preview and returns its copy number, or None when monitoring is off or unavailable here."""
    from app.services import print_audit_settings

    if not print_audit_settings.enabled() or not capabilities.has_table("WebPrintLog"):
        return None
    try:
        facts = _bill_facts(conn, doc_id, record_id)
        win = max(1, int(get_settings().print_cache_ttl_seconds or 45))
        row = conn.execute(
            text(
                """
                INSERT INTO WebPrintLog (UserCode, DocID, DocName, RecordID, BillNo, PartyName, Amount, BillDate,
                                          EnteredBy, OptionName, Kind, CopyNo, Channel, ClientInfo)
                OUTPUT INSERTED.CopyNo, INSERTED.AtLocal
                SELECT :u, :d, :dn, :r, :bn, :pn, :am, :bd, :eb, :opt, :k,
                       COALESCE(
                           (SELECT TOP 1 CopyNo FROM WebPrintLog
                              WHERE DocID = :d AND RecordID = :r AND UserCode = :u
                                AND AtUtc > DATEADD(second, -:win, SYSUTCDATETIME())
                              ORDER BY PrintID DESC),
                           (SELECT MAX(CopyNo) + 1 FROM WebPrintLog WITH (UPDLOCK, HOLDLOCK) WHERE DocID = :d AND RecordID = :r),
                           1
                       ), :ch, :ci
                """
            ),
            {
                "u": user_code, "d": doc_id, "dn": facts["doc_name"], "r": record_id, "bn": facts["bill_no"],
                "pn": facts["party_name"], "am": facts["amount"], "bd": facts["bill_date"], "eb": facts["entered_by"],
                "opt": option_name, "k": kind, "win": win, "ch": channel, "ci": (client_info or "")[:200] or None,
            },
        ).first()
        if row is None:
            return None
        return Mark(copy_no=int(row[0]), at_local=row[1], user_code=user_code, bill_no=facts["bill_no"] or "")
    except Exception as exc:  # noqa: BLE001 - logging must never fail a print
        log.warning("print_log: could not record a print for doc %s record %s (%s)", doc_id, record_id, exc)
        return None


def mark_watermarked(conn: Connection, mark: Mark, doc_id: int, record_id: int) -> None:
    """Flags the row `record()` just inserted as stamped (SQL Server has no ORDER BY on UPDATE TOP, hence the subselect)."""
    try:
        conn.execute(
            text(
                "UPDATE WebPrintLog SET Watermarked = 'Y' "
                "WHERE PrintID = (SELECT MAX(PrintID) FROM WebPrintLog WHERE DocID = :d AND RecordID = :r AND CopyNo = :c)"
            ),
            {"d": doc_id, "r": record_id, "c": mark.copy_no},
        )
    except Exception as exc:  # noqa: BLE001
        log.warning("print_log: could not flag watermark for doc %s record %s copy %s (%s)", doc_id, record_id, mark.copy_no, exc)


def counts(conn: Connection, doc_id: int, record_ids: list[int]) -> dict[int, int]:
    """{record_id: how many times it has been printed} - feeds the "printed N×" badge. Empty/unavailable -> {}."""
    if not record_ids or not capabilities.has_table("WebPrintLog"):
        return {}
    try:
        rows = conn.execute(
            text("SELECT RecordID, MAX(CopyNo) FROM WebPrintLog WHERE DocID = :d AND RecordID IN :ids GROUP BY RecordID")
            .bindparams(bindparam("ids", expanding=True)),
            {"d": doc_id, "ids": record_ids},
        ).all()
        return {int(r[0]): int(r[1]) for r in rows}
    except Exception as exc:  # noqa: BLE001
        log.warning("print_log: could not read counts for doc %s (%s)", doc_id, exc)
        return {}
