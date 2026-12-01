"""
Split payment for Seva Entry and Donation Receipt: one bill paid in parts by different modes (2000 = 1200 CASH + 800 UPI).

* A part is a mode, an amount and a remark: its cash / bank ledger is resolved here (`resolve_account`), never chosen in the UI.
* The parts live in the NEW table `WebSplitPayment` (tools/create_split_payment.sql); no existing table or column changes.
* The bill header keeps one real mode so the legacy EXE and the original .rpt receipts keep working: the main part (the
  largest amount; the first on a tie) supplies Payment / Cash-or-Bank account / Voucher type / Reference no (and the cheque
  fields for a cheque).
* The auto receipt voucher gets one debit line per part (each part's cash / bank ledger) and one credit line for the income
  ledger, so the books are exact per mode (`receipt.create_receipt(dr_parts=...)`).
* Where the table does not exist, the feature is simply unavailable (`available()`), nothing is created by the app.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime

from fastapi import HTTPException, status
from sqlalchemy import text
from sqlalchemy.engine import Connection

from app.core import capabilities

TABLE = "WebSplitPayment"
MIN_PARTS = 2

# document type -> where its payment lives
DOCS = {
    "SEVA": {"doc_id": 1263, "hdr": "TrnHdrSEVA", "mode": "PAYMENT", "cheque": ("CHQNO", "CHQDATE", "BANKNAME"), "vch": "VCHTYP"},
    "DONREC": {"doc_id": 1261, "hdr": "TrnHdrDONREC", "mode": "PAYMNTMODE", "cheque": ("CHEQUENO", "CHEQUEDATE", "BANKNAME"), "vch": None},
}
_VCH_FALLBACK = {"CASH": "Cash", "UPI": "Bank", "CARD": "Card", "CHEQUE": "Bank"}


@dataclass
class SplitPart:
    mode: str
    amount: float
    led_id: int  # MstLed.LEDID of the cash / bank account debited for this part
    ref_no: str = ""
    chq_date: date | None = None
    bank_name: str = ""


def available() -> bool:
    return capabilities.has_table(TABLE)


def _cfg(doc_type: str) -> dict:
    if doc_type not in DOCS:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Unknown document type for split payment")
    return DOCS[doc_type]


def designer_modes(conn: Connection, doc_type: str) -> list[str]:
    """The payment modes the document's Designer offers (`CASH|CARD|CHEQUE|UPI`), exactly as the temple wrote them."""
    cfg = _cfg(doc_type)
    raw = conn.execute(
        text("SELECT FldNumStringListContent FROM UtlDocDsgrFlds WHERE DocID = :d AND FldCode = :c"), {"d": cfg["doc_id"], "c": cfg["mode"]}
    ).scalar()
    return [m.strip() for m in str(raw or "").split("|") if m.strip()]


def _canonical_mode(conn: Connection, doc_type: str, mode: str) -> str:
    for m in designer_modes(conn, doc_type):
        if m.upper() == (mode or "").strip().upper():
            return m
    raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, f"'{mode}' is not a payment mode of this document")


def defaults(conn: Connection, doc_type: str) -> dict:
    """Per payment mode: the cash / bank account most often used with it in this temple's own bills (what the clerk would pick)."""
    cfg = _cfg(doc_type)
    out: dict = {}
    for mode in designer_modes(conn, doc_type):
        row = conn.execute(
            text(
                f"SELECT TOP 1 h.LEDID, l.LEDNAME FROM {cfg['hdr']} h JOIN MstLed l ON l.LEDID = h.LEDID "
                f"WHERE UPPER({cfg['mode']}) = :m AND h.LEDID > 0 GROUP BY h.LEDID, l.LEDNAME ORDER BY COUNT(*) DESC"
            ),
            {"m": mode.upper()},
        ).first()
        if row is None and mode.upper() == "CASH":
            # no bill has used Cash yet: the ledger the temple calls "Cash" (active) is the obvious account
            row = conn.execute(text("SELECT TOP 1 LEDID, LEDNAME FROM MstLed WHERE UPPER(LTRIM(RTRIM(LEDNAME))) = 'CASH' AND ISNULL(InActive, 'N') <> 'Y' ORDER BY LEDID")).first()
        out[mode] = {"led_id": int(row[0]), "label": str(row[1])} if row else None
    return out


def accounts(conn: Connection, doc_type: str, q: str = "", top: int = 100) -> list[dict]:
    """
    The Cash / Bank accounts a part can be paid into. The document's own "Cash or Bank Account" list (Designer field LEDID)
    when its form has one; otherwise - a Designer without that field - every active ledger of a Cash or Bank group.
    """
    from app.meta import lookups

    cfg = _cfg(doc_type)
    try:
        found = lookups.resolve_lookup(conn, doc_id=cfg["doc_id"], field_code="LEDID", search=q, top=top)
        if found:
            return [{"value": r["value"], "label": r["label"]} for r in found]
    except HTTPException:
        pass  # this form has no LEDID lookup
    rows = conn.execute(
        text(
            f"SELECT TOP {int(top)} l.LEDID, l.LEDNAME FROM MstLed l JOIN MstLedgroup g ON g.LEDGROUPID = l.LEDGROUPID "
            "WHERE ISNULL(l.InActive, 'N') <> 'Y' AND (g.LEDGROUPNAME LIKE '%Cash%' OR g.LEDGROUPNAME LIKE '%Bank%') AND l.LEDNAME LIKE :q "
            "ORDER BY CASE WHEN g.LEDGROUPNAME LIKE '%Cash%' THEN 0 ELSE 1 END, l.LEDNAME"
        ),
        {"q": f"%{(q or '').strip()}%"},
    ).all()
    return [{"value": int(r[0]), "label": str(r[1]).strip()} for r in rows]


def resolve_account(conn: Connection, doc_type: str, mode: str, income_led_id: int = 0) -> int:
    """
    The cash / bank ledger a part is posted to when the screen does not ask for one (this temple has no bank accounts; a part is
    only a record of how the bill was paid). First hit wins: the ledger the temple's own bills already use for that mode, the
    ledger it uses for Cash, then the first active ledger of a Cash / Bank group. Never the income ledger itself.
    """
    d = defaults(conn, doc_type)
    mode_up = (mode or "").strip().upper()
    for key, hit in list(d.items()):
        if key.upper() == mode_up and hit and int(hit["led_id"]) != int(income_led_id):
            return int(hit["led_id"])
    for key, hit in list(d.items()):
        if key.upper() == "CASH" and hit and int(hit["led_id"]) != int(income_led_id):
            return int(hit["led_id"])
    for a in accounts(conn, doc_type, "", top=50):
        if int(a["value"]) != int(income_led_id):
            return int(a["value"])
    raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "No Cash or Bank ledger is set up for this payment. Ask the administrator to add one.")


def vch_type_for(conn: Connection, doc_type: str, mode: str) -> str:
    """The Voucher type (Cash / Bank / Card) the temple uses for that mode, from its own bills; a sensible default otherwise."""
    cfg = _cfg(doc_type)
    if cfg["vch"] and capabilities.has_col(cfg["hdr"], cfg["vch"]):
        row = conn.execute(
            text(f"SELECT TOP 1 {cfg['vch']} FROM {cfg['hdr']} WHERE UPPER({cfg['mode']}) = :m AND {cfg['vch']} IS NOT NULL GROUP BY {cfg['vch']} ORDER BY COUNT(*) DESC"),
            {"m": mode.upper()},
        ).scalar()
        if row and str(row).strip().title() in ("Cash", "Bank", "Card"):
            return str(row).strip().title()
    return _VCH_FALLBACK.get(mode.upper(), "Cash")


def validate(conn: Connection, doc_type: str, parts: list[SplitPart], total: float, income_led_id: int) -> list[SplitPart]:
    """Check the parts against the bill and return them with the mode spelled the way the Designer lists it."""
    if not available():
        raise HTTPException(status.HTTP_409_CONFLICT, "Split payment is not available in this database")
    if len(parts) < MIN_PARTS:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "A split payment needs at least two parts")
    out: list[SplitPart] = []
    for i, p in enumerate(parts, start=1):
        if round(float(p.amount), 2) <= 0:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, f"Split part {i}: Please Enter Amount Greater than 0")
        if not p.led_id:  # the screen no longer asks for an account: it is resolved here
            p.led_id = resolve_account(conn, doc_type, p.mode, income_led_id)
        if conn.execute(text("SELECT 1 FROM MstLed WHERE LEDID = :i AND ISNULL(InActive, 'N') <> 'Y'"), {"i": p.led_id}).first() is None:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, f"Split part {i}: choose an active Cash or Bank Account")
        if int(p.led_id) == int(income_led_id):
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_ENTITY,
                f"Split part {i}: the Ledger Name (income) and the Cash or Bank Account are the same ledger - choose a different Cash or Bank Account.",
            )
        out.append(SplitPart(_canonical_mode(conn, doc_type, p.mode), round(float(p.amount), 2), int(p.led_id), (p.ref_no or "").strip(), p.chq_date, (p.bank_name or "").strip()))
    paid = round(sum(p.amount for p in out), 2)
    if abs(paid - round(float(total), 2)) > 0.005:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, f"The split amounts ({paid:,.2f}) must add up to the bill total ({round(float(total), 2):,.2f})")
    return out


def allocate(parts: list[SplitPart], totals: list[float]) -> list[list[SplitPart]]:
    """
    Share the parts of one payment between several bills, in order: the first part pays bill 1, then bill 2 ..., and a part
    that runs past a bill's total carries over to the next bill. The parts must add up to the bills' grand total.
    """
    cents = [round(float(t) * 100) for t in totals]
    paid = sum(round(float(p.amount) * 100) for p in parts)
    if paid != sum(cents):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, f"The split amounts ({paid / 100:,.2f}) must add up to the total of all the bills ({sum(cents) / 100:,.2f})")
    left = [round(float(p.amount) * 100) for p in parts]
    out: list[list[SplitPart]] = []
    i = 0
    for need in cents:
        bill: list[SplitPart] = []
        while need > 0:
            while left[i] == 0:
                i += 1
            take = min(need, left[i])
            src = parts[i]
            bill.append(SplitPart(src.mode, take / 100, src.led_id, src.ref_no, src.chq_date, src.bank_name))
            left[i] -= take
            need -= take
        out.append(bill)
    return out


def main_part(parts: list[SplitPart]) -> SplitPart:
    return max(parts, key=lambda p: p.amount)  # max() keeps the first of equal amounts


def apply_main(conn: Connection, doc_type: str, parts: list[SplitPart], fields: dict) -> None:
    """Let the bill header carry the main part, so the legacy EXE and the original receipt see one ordinary payment."""
    cfg = _cfg(doc_type)
    main = main_part(parts)
    mode = _canonical_mode(conn, doc_type, main.mode)
    if not main.led_id:  # the screen sends no account: resolve it now, the header needs one (validate() resolves the other parts)
        main.led_id = resolve_account(conn, doc_type, mode, int(fields.get("LEDGER") or 0))
    fields[cfg["mode"]] = mode
    fields["LEDID"] = main.led_id
    if cfg["vch"]:
        fields[cfg["vch"]] = vch_type_for(conn, doc_type, mode)
    fields["REFNO"] = main.ref_no
    no, dt_, bank = cfg["cheque"]
    if mode.upper() == "CHEQUE":
        fields[no], fields[bank] = main.ref_no, main.bank_name
        if main.chq_date:
            fields[dt_] = main.chq_date.isoformat()
    # a split bill is not entered through the single-payment fields: drop whatever the form had in the other mode's boxes
    elif mode.upper() != "CHEQUE":
        for k in (no, dt_, bank):
            fields.pop(k, None)


def save(conn: Connection, doc_type: str, doc_id: int, parts: list[SplitPart], user_code: str) -> None:
    delete(conn, doc_type, doc_id)
    for i, p in enumerate(parts, start=1):
        conn.execute(
            text(
                f"INSERT INTO {TABLE} (DocType, DocID, SlNo, PayMode, Amount, CashBankLedID, RefNo, ChqDate, BankName, AddedBy, AddedOn) "
                "VALUES (:t, :d, :n, :m, :a, :l, :r, :c, :b, :u, :now)"
            ),
            {"t": doc_type, "d": doc_id, "n": i, "m": p.mode, "a": p.amount, "l": p.led_id, "r": p.ref_no or None, "c": p.chq_date, "b": p.bank_name or None, "u": user_code, "now": datetime.now()},
        )


def load(conn: Connection, doc_type: str, doc_id: int) -> list[dict]:
    if not available():
        return []
    rows = conn.execute(
        text(
            f"SELECT s.SlNo, s.PayMode, s.Amount, s.CashBankLedID, l.LEDNAME, s.RefNo, s.ChqDate, s.BankName FROM {TABLE} s "
            "LEFT JOIN MstLed l ON l.LEDID = s.CashBankLedID WHERE s.DocType = :t AND s.DocID = :d ORDER BY s.SlNo"
        ),
        {"t": doc_type, "d": doc_id},
    ).mappings().all()
    return [
        {"mode": r["PayMode"], "amount": float(r["Amount"]), "led_id": int(r["CashBankLedID"]), "led_label": r["LEDNAME"] or "",
         "ref_no": r["RefNo"] or "", "chq_date": r["ChqDate"].date().isoformat() if r["ChqDate"] else None, "bank_name": r["BankName"] or ""}
        for r in rows
    ]


def delete(conn: Connection, doc_type: str, doc_id: int) -> None:
    if available():
        conn.execute(text(f"DELETE FROM {TABLE} WHERE DocType = :t AND DocID = :d"), {"t": doc_type, "d": doc_id})


def dr_parts(parts: list[SplitPart] | None) -> list[tuple[int, float]] | None:
    return [(p.led_id, p.amount) for p in parts] if parts else None
