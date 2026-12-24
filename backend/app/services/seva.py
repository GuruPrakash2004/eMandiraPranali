"""
Seva Entry service — port of `frmTrnSeva` (doc 07 §5.3 / §6.1).

DocID 1263. Header table TrnHdrSEVA, detail table TrnDtlSevaDates.
Auto-creates a Receipt Voucher + GL posting when UtlGSettings
[COMPANY/AutoRcptFromSeva] = 'Y' (matches legacy `SaveRcptVch`).

Cancel behaviour (see CLAUDE.md §2 rule 9 / doc 09 addendum, and the fix
agreed for this build — D-06): the legacy app leaves the receipt & GL entry
untouched when a Seva is Cancelled (only Delete reverses them). We keep the
SAME `Cancelled` Y/N column and semantics, but ALSO void the linked receipt
and post a reversing GL entry on cancel, so the books stay correct. This is
an intentional, documented behaviour change — everything else is byte-for-
byte parity with the legacy write-set.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime

from fastapi import HTTPException, status
from sqlalchemy import bindparam, text
from sqlalchemy.engine import Connection

from app.core import audit, capabilities
from app.core.fy import FinancialYear, assert_date_in_fy
from app.legacy.tables import insert_row, table, update_row
from app.utils.text_norm import normalise_name
from app.meta import doc_rules, edit_rules, numbering
from app.services import receipt as receipt_service
from app.services import split_payment
from app.utils.amount_in_words import amount_in_words

DOC_ID = 1263
TABLE = "TrnHdrSEVA"
NO_COLUMN = "SEVANO"


@dataclass
class SevaDate:
    perform_date: date
    remarks: str = ""


@dataclass
class SevaInput:
    """What the entry screen submits: the Designer fields keyed by FldCode (the screen is rendered from
    UtlDocDsgrFlds, so which fields exist is the temple's choice), the performance dates and the document date."""

    fields: dict
    dates: list[SevaDate]
    doc_date: date
    group_id: int = 0  # TrnHdrGRPSEVA id when this seva is generated from a Group Seva
    regular: bool = False  # "Regular Devotee" tick (TrnHdrSEVA.RegularD): the devotee shows up in Select Sevakartharu
    days_text: str = ""  # the Date Text of the Dates Selection dialog (printed on the receipt, TrnHdrSEVA.DaysPrintText)
    rate: float | None = None  # the Rate box (TrnHdrSEVA.SevaRate): defaults to the Seva master's amount
    split: list | None = None  # split payment: [split_payment.SplitPart, ...] - the bill is paid in parts by different modes
    bill_seq: int | None = None  # the number typed in the bill-number box (new entry only): this save gets it, later ones continue from it
    amount: float | None = None  # the Amount box, typed instead of Rate x days (open-rate sevas have a master amount of 0; the legacy then stores SevaRate 0 and the typed TotalAmt)
    extra_skip: tuple = ()  # Direct Print: devotee-identity codes (KNAME/GOTHRAID/NAKSHATRAID/RASHIID) the Designer's mandatory check must not enforce


# Codes this service owns: whatever the browser sends for them is ignored.
SYSTEM_CODES = ("ISSUEDBY", "GRPSEVAID")
BOOKS = ("Cash", "Bank", "Card")
# Direct Print (walk-in devotee, Global Settings > Other Settings > Direct Print): its quick form only ever asks for
# Sannidhi, Seva and Doner Group - none of these are collected, so the Designer's "mandatory" rule on them must not
# block the save (Payment still gets its Designer default, e.g. Cash, same as any other blank-but-not-mandatory field).
DIRECT_PRINT_SKIP_CODES = ("KNAME", "GOTHRAID", "NAKSHATRAID", "RASHIID", "SECKNAME", "SECNAKSHATRAID", "SECRASHIID", "MOBNUM", "RMKS", "PAYMENT", "REFNO", "GRPSEVAID")


def _auto_receipt_enabled(conn: Connection) -> bool:
    row = conn.execute(
        text("SELECT SetValue FROM UtlGSettings WHERE SetGroup = 'COMPANY' AND SetName = 'AutoRcptFromSeva'")
    ).scalar()
    return (row or "N").strip().upper() == "Y"


def _get_sannidhi_prefix(conn: Connection, sannidhi_id: int) -> str:
    code = conn.execute(text("SELECT SANNIDHICODE FROM MstSANNIDHI WHERE SANNIDHIID = :id"), {"id": sannidhi_id}).scalar()
    if not code:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Invalid Sannidhi")
    prefixes = numbering.resolve_prefix(conn, doc_id=DOC_ID, field_values={"SANNIDHIID": code})
    if not prefixes:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, f"No document-number prefix configured for Sannidhi {code}")
    return prefixes[0]


def validate(data: SevaInput, fy: FinancialYear, rows: list[dict], values: dict) -> None:
    assert_date_in_fy(data.doc_date, fy)
    if not data.dates:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Please add at least one date!!")
    seen = set()
    for d in data.dates:
        if d.perform_date in seen:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, f"Duplicate date {d.perform_date:%d-%b-%Y}")
        seen.add(d.perform_date)
    # Mandatory / list / width rules are the temple's own, read from UtlDocDsgrFlds (e.g. REFNO mandatory for UPI,
    # MOBNUM mandatory for non-Cash payment) — nothing is hard-coded per field here. Direct Print adds the devotee-
    # identity codes to skip (Name included otherwise: blank only when the Designer says it is not mandatory).
    doc_rules.validate(rows, values, skip=SYSTEM_CODES + tuple(data.extra_skip), fy=fy)


def lookup_devotee(conn: Connection, *, mobile: str, name: str | None = None) -> dict | None:
    """Port of `SevaDetails()`: last non-cancelled seva for this mobile (+name if given)."""
    from app.core.db import limit_clause

    T = "TrnHdrSEVA"
    if not capabilities.has_col(T, "MOBNUM"):  # this temple's seva form has no mobile field: nothing to look up by
        return None
    nk, ra, sra = (capabilities.sel(T, "h", c) for c in ("NAMEINKAN", "RASHIID", "SECRASHIID"))
    rashi = f"(SELECT RASHICODE FROM MstRASHI k WHERE k.RASHIID = {ra})" if capabilities.has_table("MstRASHI") else "NULL"
    sql = f"""
        SELECT h.KNAME, n1.NAKSHATRACODE AS Nak1, h.NAKSHATRAID,
               (SELECT GOTHRACODE FROM MstGOTHRA k WHERE k.GOTHRAID = h.GOTHRAID) AS Gothra, h.GOTHRAID,
               h.SECKNAME, n2.NAKSHATRACODE AS Nak2, h.SECNAKSHATRAID,
               COALESCE({nk}, '') AS NAMEINKAN,
               {rashi} AS Rashi, {ra} AS RASHIID,
               {sra} AS SECRASHIID
        FROM TrnHdrSEVA h
        LEFT JOIN MstNAKSHATRA n1 ON n1.NAKSHATRAID = h.NAKSHATRAID
        LEFT JOIN MstNAKSHATRA n2 ON n2.NAKSHATRAID = h.SECNAKSHATRAID
        WHERE h.Cancelled = 'N' AND h.MOBNUM = :mobile
    """
    params: dict = {"mobile": mobile}
    if name:
        sql += " AND h.KNAME = :name"
        params["name"] = name
    sql += f" ORDER BY h.SEVAID DESC {limit_clause(1)}"
    row = conn.execute(text(sql), params).mappings().first()
    return dict(row) if row else None


@dataclass
class _Prepared:
    values: dict
    sannidhi_id: int
    prefix: str
    total_amt: float
    cols: dict


def _prepare(conn: Connection, data: SevaInput, fy: FinancialYear) -> _Prepared:
    """Everything a save needs that does not depend on the document number: Designer rules, rate, totals, header columns."""
    rows = doc_rules.load_fields(conn, DOC_ID)
    if not rows:
        raise HTTPException(status.HTTP_409_CONFLICT, "Seva Entry has no fields configured in the Doc Designer")
    values = doc_rules.effective_values(rows, {k: v for k, v in data.fields.items() if k not in SYSTEM_CODES})
    validate(data, fy, rows, values)

    sannidhi_id = int(values.get("SANNIDHIID") or 0)
    seva_id_value = int(values.get("SVAID") or 0)
    prefix = _get_sannidhi_prefix(conn, sannidhi_id)
    # Legacy txtRate / txtAmt (frmTrnSeva): Rate starts as the Seva master's amount (MstSVA.AMT), Amount is Rate x days until the counter types
    # one. The save refuses an empty amount and one below the master's price ("Amount should not be Empty!!" /
    # "Amount cannot be less than actual price of seva !!"). Open-rate sevas (master amount 0): the legacy stores SevaRate 0 + the typed TotalAmt.
    master_rate = float(conn.execute(text("SELECT AMT FROM MstSVA WHERE SVAID = :id"), {"id": seva_id_value}).scalar() or 0)
    rate = float(data.rate) if data.rate is not None and float(data.rate) >= 0 else master_rate
    typed = float(data.amount) if data.amount is not None and float(data.amount) > 0 else None
    total_amt = round(typed if typed is not None else rate * len(data.dates), 2)
    if total_amt <= 0:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Please Enter Amount Greater than 0")
    if total_amt < master_rate:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Amount cannot be less than actual price of seva !!")
    # what the Dates Selection dialog left in Date Text; with a single date, or when it was not used, the legacy defaults
    days_print_text = (data.days_text or "").strip()[:250] or (data.dates[0].perform_date.strftime("%d/%m/%Y") if len(data.dates) == 1 else "Assorted Dates")

    cols = doc_rules.column_values(rows, values, table(TABLE))
    cols.update(
        {
            "SEVADate": data.doc_date,
            "SvaID": seva_id_value,  # ID 0 = "none" like the legacy app: the receipt .rpt joins these masters, and a NULL drops the whole row
            "SevaRate": rate,
            "NoOfdays": len(data.dates),
            "TotalAmt": total_amt,
            "AMTINWRDS": amount_in_words(total_amt, "Rupees", "Paise", raw=True),  # uncleaned, like the EXE
            "DaysPrintText": days_print_text,
            "KNAME": normalise_name(str(values.get("KNAME") or "")),
            "SECKNAME": normalise_name(str(values.get("SECKNAME") or "")),
            "RegularD": "Y" if data.regular else "N",
        }
    )
    if "PRASADA" not in cols or not cols["PRASADA"]:
        cols["PRASADA"] = "No"
    # The EXE stores a single space for a blank text column (DATALENGTH 1 on every legacy row: ADDRES, BANKNAME, CHQNO,
    # REFNO, RMKS, MOBNUM...), except MOBNO, which it never fills (empty string; the mobile lives in MOBNUM), and
    # CHQDATE, which it writes as NULL when there is no cheque (omitting it would give the column default 1900-01-01).
    keep_empty = {"MOBNO", "NAMEINKAN", "CHQDATE"}  # NAMEINKAN is stored as '' by the EXE; CHQDATE is a date column
    for k, v in list(cols.items()):
        if isinstance(v, str) and v == "" and k.upper() not in keep_empty:
            cols[k] = " "
    cols["MOBNO"] = ""
    if not str(cols.get("NAMEINKAN") or "").strip():
        cols["NAMEINKAN"] = ""  # stored as '' by the EXE (Kannada N'' path)
    if not str(cols.get("CHQDATE") or "").strip() or str(cols["CHQDATE"]).startswith("1900-01-01"):
        cols["CHQDATE"] = None
    return _Prepared(values, sannidhi_id, prefix, total_amt, cols)


def _post_receipt(conn: Connection, *, p: _Prepared, data: SevaInput, fy: FinancialYear, doc_no: str, user_code: str) -> str | None:
    """Auto receipt + GL (legacy SaveRcptVch) when the temple has AutoRcptFromSeva on; returns the receipt number."""
    if not _auto_receipt_enabled(conn):
        return None
    vch_type = str(p.values.get("VCHTYP") or "").strip().title()
    income, cash_bank = int(p.values.get("LEDGER") or 0), int(p.values.get("LEDID") or 0)
    if not (income and cash_bank and vch_type in BOOKS):
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_ENTITY,
            "Auto-receipt is on, so the Ledger, Cash/Bank account and Voucher Type are needed — add them to the Seva form in the Doc Designer",
        )
    r = receipt_service.create_receipt(
        conn,
        fy=fy,
        prefix=p.prefix,
        receipt_date=data.doc_date,
        amount=p.total_amt,
        vch_type=vch_type,
        narration=doc_no,
        cr_led_id=income,
        dr_led_id=cash_bank,
        user_code=user_code,
        dr_parts=split_payment.dr_parts(data.split),  # one debit line per payment part (None = the usual single cash / bank line)
    )
    return r.receipt_no


def preview_no(conn: Connection, *, sannidhi_id: int, fy: FinancialYear) -> dict:
    """The bill no the next save for this Sannidhi would get (nothing is reserved; see numbering.peek_doc_no)."""
    if sannidhi_id:
        prefix = _get_sannidhi_prefix(conn, sannidhi_id)
    else:  # no Sannidhi chosen yet: show the document's first prefix; the number updates once a Sannidhi is picked
        prefixes = numbering.resolve_prefix(conn, doc_id=DOC_ID, field_values={})
        if not prefixes:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "No document-number prefix configured")
        prefix = prefixes[0]
    doc_no = numbering.peek_doc_no(conn, table_name=TABLE, no_column=NO_COLUMN, prefix=prefix, fy_start_year=fy.start_year)
    print_no = numbering.print_doc_no(conn, doc_id=DOC_ID, doc_no=doc_no, prefix=prefix, fy_start_year=fy.start_year, fy_end_year=fy.end_year)
    return {"seva_no": doc_no, "print_no": print_no}


def create(conn: Connection, *, data: SevaInput, fy: FinancialYear, user_code: str) -> dict:
    if not edit_rules.doc_date_editable(conn, DOC_ID):
        data.doc_date = date.today()  # AllowEditDocDate = 'N': the legacy form locks the date to the system date
    if data.split:  # the header carries the main part (largest amount) so the legacy EXE sees one ordinary payment
        split_payment.apply_main(conn, "SEVA", data.split, data.fields)
    p = _prepare(conn, data, fy)
    if data.split:
        data.split = split_payment.validate(conn, "SEVA", data.split, p.total_amt, int(p.values.get("LEDGER") or 0))

    doc_no = numbering.next_doc_no(
        conn,
        table_name=TABLE,
        no_column=NO_COLUMN,
        prefix=p.prefix,
        fy_start_year=fy.start_year,
        fy_start_date=fy.start_date.isoformat(),
        fy_end_date=fy.end_date.isoformat(),
        start_no=data.bill_seq,
    )
    print_no = numbering.print_doc_no(conn, doc_id=DOC_ID, doc_no=doc_no, prefix=p.prefix, fy_start_year=fy.start_year, fy_end_year=fy.end_year)

    cols = dict(p.cols)
    cols.update(
        {
            NO_COLUMN: doc_no,
            "Prefix": p.prefix,
            "PrintSEVANO": print_no,
            "Authorised": edit_rules.authorised_on_save(conn, DOC_ID),
            "Cancelled": "N",
            "AddedBy": user_code,
            "AddedOn": datetime.now(),
            "Add1": "",
            "Add2": "",
            "Add3": "",
            "Add4": "",
            "ISSUEDBY": " ",  # the EXE leaves it blank (550/550 legacy rows)
            "GRPSEVAID": data.group_id or 0,
        }
    )
    seva_id = insert_row(conn, TABLE, cols, returning="SEVAID")

    for d in data.dates:
        insert_row(conn, "TrnDtlSevaDates", {"SevaID": seva_id, "PDate": d.perform_date, "PRemarks": d.remarks})

    if data.split:
        split_payment.save(conn, "SEVA", seva_id, data.split, user_code)
    receipt_no = _post_receipt(conn, p=p, data=data, fy=fy, doc_no=doc_no, user_code=user_code)

    audit.record(conn, entity="Seva Entry", entity_id=seva_id, action="A", user_code=user_code, details=doc_no)

    return {"seva_id": seva_id, "seva_no": doc_no, "print_no": print_no, "total_amt": p.total_amt, "receipt_no": receipt_no}


def create_many(conn: Connection, *, data: SevaInput, extra_seva_ids: list[int], fy: FinancialYear, user_code: str) -> list[dict]:
    """
    Several sevas for the same devotee / Sannidhi in one save: the Seva on the form plus every extra one, each its own
    ordinary Seva Entry (own bill no, receipt and GL posting) sharing the devotee, dates, payment and accounts entered
    on the form. Same pattern as `generate_group`; the caller's transaction makes it all-or-nothing.
    """
    from dataclasses import replace

    main_id = int(data.fields.get("SVAID") or 0)
    ids = list(dict.fromkeys([main_id, *[int(i) for i in extra_seva_ids]]))
    if not main_id:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Choose the Seva on the form first, then add the other sevas")
    names = {
        int(r["SVAID"]): (r["SVANAME"] or "").strip()
        for r in conn.execute(text("SELECT SVAID, SVANAME FROM MstSVA WHERE SVAID IN :ids").bindparams(bindparam("ids", expanding=True)), {"ids": ids}).mappings()
    }
    missing = [i for i in ids if i not in names]
    if missing:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, f"Seva {missing[0]} was not found")
    # one payment for all the bills: share its parts out bill by bill (a bill paid by one mode is an ordinary bill, by two or more a split)
    shares: list | None = None
    if data.split:
        masters = {
            int(r["SVAID"]): float(r["AMT"] or 0)
            for r in conn.execute(text("SELECT SVAID, AMT FROM MstSVA WHERE SVAID IN :ids").bindparams(bindparam("ids", expanding=True)), {"ids": ids}).mappings()
        }
        totals = []
        for sid in ids:
            mine = sid == main_id
            rate = float(data.rate) if mine and data.rate is not None and float(data.rate) >= 0 else masters[sid]
            typed = float(data.amount) if mine and data.amount is not None and float(data.amount) > 0 else None
            totals.append(round(typed if typed is not None else rate * len(data.dates), 2))
        shares = split_payment.allocate(data.split, totals)
    created = []
    for n, sid in enumerate(ids):
        fields = {**data.fields, "SVAID": sid}
        part = shares[n] if shares else None
        if part and len(part) == 1:
            split_payment.apply_main(conn, "SEVA", part, fields)  # one mode: the header carries it, no split rows
            part = None
        try:
            created.append({**create(conn, data=replace(data, fields=fields, split=part, bill_seq=data.bill_seq if n == 0 else None, rate=data.rate if sid == main_id else None, amount=data.amount if sid == main_id else None), fy=fy, user_code=user_code), "seva_name": names[sid]})
        except HTTPException as exc:
            raise HTTPException(exc.status_code, f"{names[sid]}: {exc.detail}")
    return created


def siblings(conn: Connection, seva_id: int, include_cancelled: bool = True) -> list[dict]:
    """
    The other bills saved together with this one ("More sevas for this devotee"). Nothing links the bills of one save in the
    database, so they are recognised: same devotee / Sannidhi / bill date / performance dates, added by the same user within
    a few seconds of this bill (the bills of one Save are created one right after the other). Each comes with what the screen shows: seva, dates, how it was paid, receipt no and status.
    """
    me = conn.execute(text("SELECT * FROM TrnHdrSEVA WHERE SEVAID = :id"), {"id": seva_id}).mappings().first()
    if me is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Seva not found")
    has_mob = capabilities.has_col(TABLE, "MOBNUM")
    pay = capabilities.sel(TABLE, "h", "PAYMENT", "''")
    sql = f"""
        SELECT h.SEVAID, h.PrintSEVANO, h.SEVANO, h.SvaID, ISNULL(m.SVANAME, '') AS SEVANAME, h.TotalAmt, h.NoOfdays,
               h.Cancelled, h.Authorised, {pay} AS PAYMENT
        FROM TrnHdrSEVA h LEFT JOIN MstSVA m ON m.SVAID = h.SvaID
        WHERE h.SEVAID <> :id AND h.SANNIDHIID = :sann AND h.KNAME = :kname
          AND h.SEVADate = :sdate AND h.AddedBy = :by AND ABS(DATEDIFF(SECOND, h.AddedOn, :added)) <= 10
    """
    if not include_cancelled:
        sql += " AND h.Cancelled = 'N'"
    params = {"id": seva_id, "sann": me["SANNIDHIID"], "kname": me["KNAME"], "sdate": me["SEVADate"], "by": me["AddedBy"], "added": me["AddedOn"]}
    if has_mob:
        sql += " AND h.MOBNUM = :mob"
        params["mob"] = me["MOBNUM"]
    cands = conn.execute(text(sql + " ORDER BY h.SEVAID"), params).mappings().all()

    def dates_of(i: int) -> list:
        return [r[0] for r in conn.execute(text("SELECT PDate FROM TrnDtlSevaDates WHERE SevaID = :id ORDER BY PDate"), {"id": i}).all()]

    mine = dates_of(seva_id)
    auth_req = edit_rules.auth_required(conn, DOC_ID)
    out = []
    for c in cands:
        d = dates_of(c["SEVAID"])
        if d != mine:
            continue
        row = dict(c)
        row["PAYMENT"] = (row.get("PAYMENT") or "").strip()
        parts = split_payment.load(conn, "SEVA", c["SEVAID"])
        row["SplitModes"] = " + ".join(dict.fromkeys(p["mode"] for p in parts)) if len(parts) > 1 else ""
        row["ReceiptNo"] = conn.execute(text("SELECT TOP 1 PrintRCPTVCHNO FROM TrnHdrRCPTVCH WHERE NARR = :n"), {"n": c["SEVANO"]}).scalar() or ""
        row["FirstDate"], row["LastDate"] = d[0], d[-1]
        row["auth_req"] = auth_req
        out.append(row)
    return out


def add_more(conn: Connection, *, seva_id: int, extra_seva_ids: list[int], fy: FinancialYear, user_code: str) -> list[dict]:
    """
    Add more sevas for the devotee of a saved bill: every chosen seva becomes a NEW bill (own bill no, receipt and GL) with
    the devotee, dates and payment of this bill. The saved bill itself is not changed.
    """
    from dataclasses import replace

    row = conn.execute(text("SELECT * FROM TrnHdrSEVA WHERE SEVAID = :id"), {"id": seva_id}).mappings().first()
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Seva not found")
    if (row["Cancelled"] or "N").upper() == "Y":
        raise HTTPException(status.HTTP_409_CONFLICT, "Current record is cancelled. Cannot add sevas to it!")
    if split_payment.load(conn, "SEVA", seva_id):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "A split payment cannot be combined with extra sevas on one entry")
    taken = {int(row["SvaID"] or 0), *[int(s["SvaID"] or 0) for s in siblings(conn, seva_id, include_cancelled=False)]}
    ids = [i for i in dict.fromkeys(int(i) for i in extra_seva_ids) if i not in taken]
    if not ids:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Those sevas are already on this devotee's bills")

    designer = doc_rules.load_fields(conn, DOC_ID)
    fields = {}
    for r in designer:
        code = str(r.get("FldCode") or "").strip()
        if code and code not in SYSTEM_CODES and code in row and row[code] is not None:
            v = row[code]
            fields[code] = v.strip() if isinstance(v, str) else v
    dates = [
        SevaDate(perform_date=d["PDate"].date() if isinstance(d["PDate"], datetime) else d["PDate"], remarks=(d["PRemarks"] or "").strip())
        for d in conn.execute(text("SELECT PDate, PRemarks FROM TrnDtlSevaDates WHERE SevaID = :id ORDER BY PDate"), {"id": seva_id}).mappings()
    ]
    sdate = row["SEVADate"].date() if isinstance(row["SEVADate"], datetime) else row["SEVADate"]
    base = SevaInput(fields=fields, dates=dates, doc_date=sdate, regular=(row["RegularD"] or "N").upper() == "Y", days_text=(row["DaysPrintText"] or "").strip())

    names = {
        int(r["SVAID"]): (r["SVANAME"] or "").strip()
        for r in conn.execute(text("SELECT SVAID, SVANAME FROM MstSVA WHERE SVAID IN :ids").bindparams(bindparam("ids", expanding=True)), {"ids": ids}).mappings()
    }
    created = []
    for sid in ids:
        if sid not in names:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, f"Seva {sid} was not found")
        try:
            created.append({**create(conn, data=replace(base, fields={**fields, "SVAID": sid}), fy=fy, user_code=user_code), "seva_name": names[sid]})
        except HTTPException as exc:
            raise HTTPException(exc.status_code, f"{names[sid]}: {exc.detail}")
    return created


def update(conn: Connection, *, seva_id: int, data: SevaInput, fy: FinancialYear, user_code: str) -> dict:
    """
    Edit a saved seva. The bill number (SEVANO / Prefix / PrintSEVANO) and who/when it was added stay as they are; the
    header, the performance dates and - when auto-receipt is on - the receipt + GL are rewritten for the new values.
    """
    old = conn.execute(
        text("SELECT SEVANO, PrintSEVANO, Cancelled, SANNIDHIID, SEVADate, Authorised FROM TrnHdrSEVA WHERE SEVAID = :id"), {"id": seva_id}
    ).mappings().first()
    if old is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Seva not found")
    if (old["Cancelled"] or "N").upper() == "Y":
        raise HTTPException(status.HTTP_409_CONFLICT, "Current record is cancelled. Cannot edit!")
    edit_rules.assert_editable(conn, DOC_ID, doc_date=old["SEVADate"], authorised=old["Authorised"])
    if not edit_rules.doc_date_editable(conn, DOC_ID):
        data.doc_date = old["SEVADate"].date() if isinstance(old["SEVADate"], datetime) else old["SEVADate"]  # date stays as saved

    if data.split:
        split_payment.apply_main(conn, "SEVA", data.split, data.fields)
    p = _prepare(conn, data, fy)
    if data.split:
        data.split = split_payment.validate(conn, "SEVA", data.split, p.total_amt, int(p.values.get("LEDGER") or 0))
    if p.sannidhi_id != int(old["SANNIDHIID"] or 0):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "The Sannidhi cannot be changed after the bill number is issued")
    doc_no = old["SEVANO"]

    cols = dict(p.cols)
    cols.update({"ChangedBy": user_code, "ChangedOn": datetime.now()})
    if edit_rules.auth_required(conn, DOC_ID):
        cols["Authorised"] = "N"  # an edited document goes back for authorisation (legacy: Authorised = 'N' on edit)
    update_row(conn, TABLE, "SEVAID", seva_id, cols)  # columns this database does not have are skipped by update_row

    conn.execute(text("DELETE FROM TrnDtlSevaDates WHERE SevaID = :id"), {"id": seva_id})
    for d in data.dates:
        insert_row(conn, "TrnDtlSevaDates", {"SevaID": seva_id, "PDate": d.perform_date, "PRemarks": d.remarks})

    if data.split:
        split_payment.save(conn, "SEVA", seva_id, data.split, user_code)
    else:
        split_payment.delete(conn, "SEVA", seva_id)  # the clerk turned the split off
    receipt_no = None
    if _auto_receipt_enabled(conn):
        receipt_service.delete_receipt_by_narr(conn, doc_no)  # reverses the old GL posting; the new one is posted below
        receipt_no = _post_receipt(conn, p=p, data=data, fy=fy, doc_no=doc_no, user_code=user_code)

    audit.record(conn, entity="Seva Entry", entity_id=seva_id, action="E", user_code=user_code, details=doc_no)
    return {"seva_id": seva_id, "seva_no": doc_no, "print_no": old["PrintSEVANO"] or doc_no, "total_amt": p.total_amt, "receipt_no": receipt_no}


def get(conn: Connection, seva_id: int) -> dict:
    row = conn.execute(text("SELECT * FROM TrnHdrSEVA WHERE SEVAID = :id"), {"id": seva_id}).mappings().first()
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Seva not found")
    dates = conn.execute(
        text("SELECT PDate, PRemarks FROM TrnDtlSevaDates WHERE SevaID = :id ORDER BY PDate"), {"id": seva_id}
    ).mappings().all()
    result = dict(row)
    result["PrintSEVANO"] = numbering.printed_no_if_blank(conn, doc_id=DOC_ID, print_no=row.get("PrintSEVANO"), doc_no=row["SEVANO"], prefix=row.get("Prefix"), on_date=row.get("SEVADate"))
    result["dates"] = [dict(d) for d in dates]
    result["split_payments"] = split_payment.load(conn, "SEVA", seva_id)
    result["auth_req"] = edit_rules.auth_required(conn, DOC_ID)  # the screen shows AUTHORISED / NOT AUTHORISED only when the document needs it
    return result


def list_recent(conn: Connection, *, fy: FinancialYear, search: str = "", top: int = 50) -> list[dict]:
    from app.core.db import limit_clause

    mob = capabilities.sel("TrnHdrSEVA", "h", "MOBNUM", "' '")  # older temples have no mobile field
    sql = f"""
        SELECT h.SEVAID, h.SEVANO, h.PrintSEVANO, h.SEVADate, h.KNAME, {mob} AS MOBNUM, h.TotalAmt, h.Cancelled
        FROM TrnHdrSEVA h
        WHERE h.SEVADate BETWEEN :fs AND :fe
    """
    params: dict = {"fs": fy.start_date, "fe": fy.end_date}
    if search:
        sql += f" AND (h.SEVANO LIKE :q OR h.KNAME LIKE :q{' OR h.MOBNUM LIKE :q' if capabilities.has_col('TrnHdrSEVA', 'MOBNUM') else ''})"
        params["q"] = f"%{search}%"
    sql += f" ORDER BY h.SEVAID DESC {limit_clause(top)}"
    rows = conn.execute(text(sql), params).mappings().all()
    return [dict(r) for r in rows]


def cancel(conn: Connection, *, seva_id: int, reason: str, user_code: str) -> None:
    row = conn.execute(text("SELECT SEVANO, Cancelled FROM TrnHdrSEVA WHERE SEVAID = :id"), {"id": seva_id}).mappings().first()
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Seva not found")
    if (row["Cancelled"] or "N").upper() == "Y":
        raise HTTPException(status.HTTP_409_CONFLICT, "Document is already cancelled")

    update_row(conn, "TrnHdrSEVA", "SEVAID", seva_id, {"Cancelled": "Y"})
    # Fixed behaviour (D-06): void the linked receipt and reverse its GL entry
    # instead of leaving income overstated — see module docstring.
    receipt_service.void_receipt_by_narr(conn, row["SEVANO"], reverse_ledger=True)
    audit.record(conn, entity="Seva Entry", entity_id=seva_id, action="C", user_code=user_code, details=reason)


def delete(conn: Connection, *, seva_id: int, user_code: str) -> None:
    row = conn.execute(text("SELECT SEVANO, SEVADate, Authorised FROM TrnHdrSEVA WHERE SEVAID = :id"), {"id": seva_id}).mappings().first()
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Seva not found")
    edit_rules.assert_editable(conn, DOC_ID, doc_date=row["SEVADate"], authorised=row["Authorised"])
    receipt_service.delete_receipt_by_narr(conn, row["SEVANO"])
    split_payment.delete(conn, "SEVA", seva_id)
    conn.execute(text("DELETE FROM TrnDtlSevaDates WHERE SevaID = :id"), {"id": seva_id})
    conn.execute(text("DELETE FROM TrnHdrSEVA WHERE SEVAID = :id"), {"id": seva_id})
    audit.record(conn, entity="Seva Entry", entity_id=seva_id, action="D", user_code=user_code)


def regular_devotees(conn: Connection, *, name: str = "", top: int = 0) -> list[dict]:
    """
    Select Sevakartharu (frmTrnSeva.btnLoadSevaDtls_Click): earlier sevas of regular devotees (RegularD='Y', not
    cancelled), newest first, optionally narrowed to names containing `name` and limited to the newest `top`.
    """
    from app.core.db import limit_clause

    T = "TrnHdrSEVA"
    nk, ra, sra = (capabilities.sel(T, "h", c) for c in ("NAMEINKAN", "RASHIID", "SECRASHIID"))
    mob = capabilities.sel(T, "h", "MOBNUM", capabilities.sel(T, "h", "MOBNO"))  # the mobile lives in MOBNUM (MOBNO stays blank)
    has_rashi = capabilities.has_table("MstRASHI")
    r1c, r2c = ("r1.RASHICODE", "r2.RASHICODE") if has_rashi else ("NULL", "NULL")
    r1j = f"LEFT JOIN MstRASHI r1 ON {ra} = r1.RASHIID" if has_rashi else ""
    r2j = f"LEFT JOIN MstRASHI r2 ON {sra} = r2.RASHIID" if has_rashi else ""
    sql = f"""
        SELECT h.SEVAID, h.SEVANO, h.PrintSEVANO, h.SVAID, h.KNAME, {mob} AS MOBNO, {nk} AS NAMEINKAN,
               g.GOTHRACODE AS GothraName, h.GOTHRAID, n1.NAKSHATRACODE AS NakshatraName, h.NAKSHATRAID,
               h.SECKNAME, n2.NAKSHATRACODE AS NakshatraName2, h.SECNAKSHATRAID,
               {r1c} AS Rashi1, {ra} AS RASHIID, {r2c} AS Rashi2, {sra} AS SECRASHIID,
               h.Add1, h.Add2, h.Add3, h.Add4
        FROM TrnHdrSEVA h
        JOIN MstSVA e ON h.SVAID = e.SVAID
        LEFT JOIN MstNAKSHATRA n1 ON h.NAKSHATRAID = n1.NAKSHATRAID
        LEFT JOIN MstNAKSHATRA n2 ON h.SECNAKSHATRAID = n2.NAKSHATRAID
        LEFT JOIN MstGOTHRA g ON h.GOTHRAID = g.GOTHRAID
        {r1j}
        {r2j}
        WHERE h.Cancelled = 'N' AND h.RegularD = 'Y'
    """
    params: dict = {}
    if name.strip():
        sql += " AND h.KNAME LIKE :q"
        params["q"] = f"%{name.strip()}%"
    sql += f" ORDER BY h.SEVAID DESC {limit_clause(top if top > 0 else 500)}"
    return [dict(r) for r in conn.execute(text(sql), params).mappings().all()]


def last_entry(conn: Connection) -> dict | None:
    """F6 in Add mode (frmTrnSeva): load the most recent seva (max SEVAID) so it can be re-entered."""
    last = conn.execute(text("SELECT MAX(SEVAID) FROM TrnHdrSEVA")).scalar()
    return get(conn, int(last)) if last else None


# ---------------------------------------------------------------- Group Seva (frmTrnSeva: Group Seva button)


def group_sevas(conn: Connection) -> list[dict]:
    """The saved groups (TrnHdrGRPSEVA) with the Sevas their members are booked for - what the legacy 'Load' dialog lists."""
    disp = capabilities.sel("TrnHdrGRPSEVA", "h", "GRPSEVADISPNAME", "h.NAME")
    mob = capabilities.sel("TrnHdrGRPSEVA", "h", "MOBNO", "' '")
    # a literal cannot be grouped, so only the real columns go into GROUP BY
    grp = "".join(f", {x}" for x in (disp, mob) if x.startswith("h.") and x != "h.NAME")
    rows = conn.execute(
        text(
            f"""
            SELECT h.GRPSEVAID, h.NAME, {disp} AS GRPSEVADISPNAME, {mob} AS MOBNO, d.SVAID, i.SVANAME,
                   COUNT(*) AS members
            FROM TrnHdrGRPSEVA h
            JOIN TrnDtlGrpSeva d ON h.GRPSEVAID = d.GRPSEVAID
            JOIN MstSVA i ON d.SVAID = i.SVAID
            WHERE h.Cancelled = 'N'
            GROUP BY h.GRPSEVAID, h.NAME{grp}, d.SVAID, i.SVANAME
            ORDER BY h.NAME, i.SVANAME
            """
        )
    ).mappings().all()
    return [dict(r) for r in rows]


def group_members(conn: Connection, *, grp_id: int, seva_id: int) -> list[dict]:
    rows = conn.execute(
        text(
            """
            SELECT d.GRPSEVADtlID, s.SANNIDHICODE AS sannidhi, d.SANNIDHIID, i.SVANAME AS seva, d.SVAID, i.AMT AS rate,
                   d.SEVAKARTHRU AS name, n1.NAKSHATRACODE AS nakshatra, d.NAKSHATRAID,
                   g.GOTHRACODE AS gothra, d.GOTRAID, d.SEVAKARTHRU2 AS name2, n2.NAKSHATRACODE AS nakshatra2, d.NAKSH2ID,
                   r.RASHICODE AS rashi, d.RASHI AS rashi_id
            FROM TrnDtlGrpSeva d
            JOIN MstSVA i ON d.SVAID = i.SVAID
            JOIN MstSANNIDHI s ON d.SANNIDHIID = s.SANNIDHIID
            LEFT JOIN MstGOTHRA g ON d.GOTRAID = g.GOTHRAID
            LEFT JOIN MstNAKSHATRA n1 ON d.NAKSHATRAID = n1.NAKSHATRAID
            LEFT JOIN MstNAKSHATRA n2 ON d.NAKSH2ID = n2.NAKSHATRAID
            LEFT JOIN MstRASHI r ON d.RASHI = r.RASHIID
            WHERE d.GRPSEVAID = :g AND d.SVAID = :v
            ORDER BY d.GRPSEVADtlID
            """
        ),
        {"g": grp_id, "v": seva_id},
    ).mappings().all()
    return [dict(r) for r in rows]


def generate_group(
    conn: Connection, *, grp_id: int, seva_id: int, member_ids: list[int], template: SevaInput, fy: FinancialYear, user_code: str
) -> list[dict]:
    """
    btnGenInv_Click: one Seva Entry per ticked member, each with that member's own details and the Seva's rate, and the
    payment, days, dates and ledgers entered on the form. All entries (and their receipts) save together or not at all.
    """
    from dataclasses import replace

    grp = conn.execute(text("SELECT NAME, MOBNO FROM TrnHdrGRPSEVA WHERE GRPSEVAID = :g"), {"g": grp_id}).mappings().first()
    if grp is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Group Seva not found")
    members = {m["GRPSEVADtlID"]: m for m in group_members(conn, grp_id=grp_id, seva_id=seva_id)}
    picked = [members[i] for i in dict.fromkeys(member_ids) if i in members]
    if not picked:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Tick at least one member")
    created = []
    for m in picked:
        member_values = {
            "SANNIDHIID": m["SANNIDHIID"],
            "SVAID": m["SVAID"],
            "MOBNUM": (grp["MOBNO"] or "").strip(),
            "KNAME": m["name"] or "",
            "SECKNAME": m["name2"] or "",
            "GOTHRAID": m["GOTRAID"],
            "NAKSHATRAID": m["NAKSHATRAID"],
            "SECNAKSHATRAID": m["NAKSH2ID"],
            "RASHIID": m["rashi_id"],
        }
        data = replace(template, fields={**template.fields, **member_values}, group_id=grp_id)
        created.append(create(conn, data=data, fy=fy, user_code=user_code))
    return created
