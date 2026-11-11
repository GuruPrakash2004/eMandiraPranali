"""
Customer / Supplier Ledger — port of legacy FrmRptPartyLedger (menus "Customer Ledger" / "Supplier Ledger").

Per party (customers = LedType C; suppliers = S and J): an opening line ('.OP', everything posted before the From date, shown on the
Debit side when it is a debit balance and on the Credit side when a credit balance), then every posting in the period (TrnHdrAcc /
TrnDtlAcc) with Doc Type, Doc No, Doc Ref, Doc Date, Due Date, Debit, Credit and a running Dr/Cr balance per party.
The legacy grid then subtotals Debit and Credit per party and in a grand total; those lines are returned here as `subtotals` / `totals`.

Two deliberate differences from the EXE (it is a report, nothing is written):
  * the EXE keeps the opening only when it is a debit (`having sum(DrAmt - CrAmt) > 0`) although its own code handles a credit opening;
    a supplier's usual credit opening would be dropped and every running balance wrong, so credit openings are kept here;
  * the EXE's Narration column is empty outside one client database; the posting's narration (TrnHdrAcc.Narrn) is shown.
"""
from __future__ import annotations

from datetime import date

from fastapi import HTTPException, status
from sqlalchemy import text
from sqlalchemy.engine import Connection

from app.services import party_reports

_TYPES = {"customer": ("C",), "supplier": ("S", "J")}
_KIND = {"customer": "receivable", "supplier": "payable"}


def _money(v) -> float:
    return round(float(v or 0), 2)


def groups(conn: Connection, kind: str) -> list[dict]:
    """Party groups for 'Select Customer/Supplier Group' (legacy: Mst<sh>Group, active, name not '-' or blank)."""
    if kind not in _KIND:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Unknown party kind")
    ctx = party_reports._kind(conn, _KIND[kind])
    if "missing" in ctx or not ctx.get("group"):
        return []
    g = ctx["group"]
    rows = conn.execute(text(f"SELECT {g['id']} AS id, {g['name']} AS name FROM {g['table']} WHERE {g['id']} > 0 AND {g['name']} NOT IN ('-', '') ORDER BY {g['name']}")).mappings().all()
    return [{"id": int(r["id"]), "name": (r["name"] or "").strip()} for r in rows]


def ledger(conn: Connection, *, kind: str, d1: date, d2: date, ac_ids: list[int] | None = None, group_ids: list[int] | None = None) -> dict:
    types = _TYPES.get(kind)
    if not types:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Unknown party kind")
    if d2 < d1:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Invalid Date Range!")
    params: dict = {"d1": d1, "d2": d2}
    tnames = []
    for i, t in enumerate(types):
        params[f"t{i}"] = t
        tnames.append(f":t{i}")
    tin = ", ".join(tnames)

    flt = ""
    if ac_ids:
        names = []
        for i, v in enumerate(ac_ids):
            params[f"p{i}"] = int(v)
            names.append(f":p{i}")
        flt += f" AND a.AcLedID IN ({', '.join(names)})"
    if group_ids:
        ctx = party_reports._kind(conn, _KIND[kind])
        if "missing" not in ctx and ctx.get("group"):
            names = []
            for i, v in enumerate(group_ids):
                params[f"g{i}"] = int(v)
                names.append(f":g{i}")
            flt += (
                f" AND a.LedMstID IN (SELECT {ctx['id']} FROM {ctx['table']} WHERE {ctx['group_col']} IN ({', '.join(names)}))"
                " AND a.LedType = 'S'"
            )

    opening = conn.execute(
        text(
            "SELECT a.PartyCode, a.PartyName, a.AcLedID, SUM(d.DrAmt - d.CrAmt) AS Net FROM TrnHdrAcc h JOIN TrnDtlAcc d ON h.AccID = d.AccID "
            f"JOIN vwAcLed a ON d.AcLedID = a.AcLedID WHERE a.LedType IN ({tin}) AND h.TrnDate < :d1{flt} "
            "GROUP BY a.PartyCode, a.PartyName, a.AcLedID HAVING SUM(d.DrAmt - d.CrAmt) <> 0"
        ),
        params,
    ).mappings().all()
    moves = conn.execute(
        text(
            "SELECT a.PartyCode, a.PartyName, a.AcLedID, h.AccID, h.DocType, h.TrnID, h.TrnNo AS DocNo, h.DocRef, h.Narrn, h.TrnDate, h.DueDate, d.DrAmt, d.CrAmt "
            f"FROM TrnHdrAcc h JOIN TrnDtlAcc d ON h.AccID = d.AccID JOIN vwAcLed a ON d.AcLedID = a.AcLedID WHERE a.LedType IN ({tin}) "
            f"AND h.TrnDate BETWEEN :d1 AND :d2{flt} ORDER BY a.PartyCode, a.PartyName, h.TrnDate, h.DocType, h.AccID"
        ),
        params,
    ).mappings().all()

    parties: dict[str, dict] = {}
    for r in opening:
        parties.setdefault(r["PartyCode"], {"code": r["PartyCode"], "name": r["PartyName"], "ac_led_id": int(r["AcLedID"]), "open": 0.0, "lines": []})["open"] += _money(r["Net"])
    for r in moves:
        parties.setdefault(r["PartyCode"], {"code": r["PartyCode"], "name": r["PartyName"], "ac_led_id": int(r["AcLedID"]), "open": 0.0, "lines": []})["lines"].append(r)

    rows: list[dict] = []
    tot_dr = tot_cr = 0.0
    for code in sorted(parties, key=lambda c: (c or "", parties[c]["name"] or "")):
        p = parties[code]
        bal = 0.0
        dr_sum = cr_sum = 0.0
        head = {"code": p["code"], "name": p["name"], "ac_led_id": p["ac_led_id"]}
        if abs(p["open"]) > 0.004:
            dr, cr = (p["open"], 0.0) if p["open"] > 0 else (0.0, -p["open"])
            bal += dr - cr
            dr_sum += dr
            cr_sum += cr
            rows.append({**head, "kind": "line", "doc_type": ".OP", "doc_no": "", "doc_ref": "", "narration": "", "doc_date": d1, "due_date": None, "doc_id": 0, "debit": dr, "credit": cr, "balance": round(bal, 2)})
        for r in p["lines"]:
            dr, cr = _money(r["DrAmt"]), _money(r["CrAmt"])
            bal += dr - cr
            dr_sum += dr
            cr_sum += cr
            rows.append(
                {**head, "kind": "line", "doc_type": (r["DocType"] or "").strip(), "doc_no": (r["DocNo"] or "").strip(), "doc_ref": (r["DocRef"] or "").strip(), "narration": (r["Narrn"] or "").strip(),
                 "doc_date": r["TrnDate"], "due_date": r["DueDate"], "doc_id": int(r["TrnID"] or 0), "debit": dr, "credit": cr, "balance": round(bal, 2)}
            )
        rows.append({**head, "kind": "subtotal", "debit": round(dr_sum, 2), "credit": round(cr_sum, 2), "balance": round(bal, 2)})
        tot_dr += dr_sum
        tot_cr += cr_sum
    return {"rows": rows, "totals": {"debit": round(tot_dr, 2), "credit": round(tot_cr, 2), "balance": round(tot_dr - tot_cr, 2)}, "count": sum(1 for r in rows if r["kind"] == "line")}


def doc_link(conn: Connection, *, doc_type: str, trn_id: int = 0, trn_no: str = "") -> dict:
    """What the report's double-click opens (legacy vsfView_DoubleClick): the document behind a posting, found by its short form."""
    dt = (doc_type or "").strip()
    row = conn.execute(text("SELECT DocID, DocName, DocType FROM UtlTransactions WHERE DocShForm = :s"), {"s": dt}).mappings().first()
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Invalid Document....")
    rec = int(trn_id or 0)
    if rec <= 0 and trn_no:
        if not dt.replace("_", "").isalnum():
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Invalid Doc Name....")
        rec = int(conn.execute(text(f"SELECT [{dt}ID] FROM [TrnHdr{dt}] WHERE [{dt}NO] = :n"), {"n": trn_no.strip()}).scalar() or 0)
    if rec <= 0:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Invalid Transaction ID....")
    return {"doc_id": int(row["DocID"]), "doc_name": (row["DocName"] or "").strip(), "is_voucher": (row["DocType"] or "").strip() == "Voucher", "record_id": rec}
