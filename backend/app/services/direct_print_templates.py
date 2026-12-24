"""
Direct Print templates (Seva Entry > Direct Print, Global Settings > Other Settings > Direct Print): a short list of
saved presets (Sannidhi + Seva + Payment + ...) a cashier names once, then fires with a single click for every
walk-in devotee of that kind afterwards — "fast printing", no form each time.

Stored in the self-provisioning `WebDirectPrintTemplate` table (app/core/web_schema.py). `FieldsJson` holds the
Designer fields exactly as Seva Entry's own save does (minus the devotee-identity codes, which Direct Print never
collects); `SannidhiText` / `SevaText` are resolved once at save time, purely for display in the template list.
"""
from __future__ import annotations

import json
from datetime import date

from fastapi import HTTPException, status
from sqlalchemy import text
from sqlalchemy.engine import Connection

from app.core import capabilities
from app.core.fy import FinancialYear
from app.services import seva as seva_service

TABLE = "WebDirectPrintTemplate"


def _available(conn: Connection) -> bool:
    return capabilities.has_table(TABLE)


def _label(conn: Connection, sql: str, id_: int) -> str:
    if not id_:
        return ""
    return str(conn.execute(text(sql), {"id": id_}).scalar() or "").strip()


def list_templates(conn: Connection) -> list[dict]:
    if not _available(conn):
        return []
    rows = conn.execute(
        text(f"SELECT TemplateID, Name, FieldsJson, Rate, SannidhiText, SevaText, IsDefault FROM {TABLE} ORDER BY SortOrder, Name")
    ).mappings()
    return [
        {
            "id": r["TemplateID"],
            "name": r["Name"],
            "fields": json.loads(r["FieldsJson"]),  # so the Edit icon can prefill the form with no extra round trip
            "rate": float(r["Rate"]) if r["Rate"] is not None else None,
            "sannidhi_text": r["SannidhiText"] or "",
            "seva_text": r["SevaText"] or "",
            "is_default": str(r["IsDefault"] or "N").strip().upper() == "Y",
        }
        for r in rows
    ]


def create_template(conn: Connection, *, name: str, fields: dict, rate: float | None, user_code: str) -> dict:
    if not _available(conn):
        raise HTTPException(status.HTTP_409_CONFLICT, "Direct Print templates are not available on this database")
    name = (name or "").strip()
    if not name:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Give the template a name")
    sannidhi_text = _label(conn, "SELECT SANNIDHINAME FROM MstSANNIDHI WHERE SANNIDHIID = :id", int(fields.get("SANNIDHIID") or 0))
    seva_text = _label(conn, "SELECT SVANAME FROM MstSVA WHERE SVAID = :id", int(fields.get("SVAID") or 0))
    row = conn.execute(
        text(
            f"""INSERT INTO {TABLE} (Name, FieldsJson, Rate, SannidhiText, SevaText, CreatedBy)
                OUTPUT INSERTED.TemplateID, INSERTED.Name, INSERTED.Rate, INSERTED.SannidhiText, INSERTED.SevaText
                VALUES (:name, :fields, :rate, :sann, :seva, :by)"""
        ),
        {"name": name, "fields": json.dumps(fields), "rate": rate, "sann": sannidhi_text, "seva": seva_text, "by": user_code},
    ).mappings().first()
    return {
        "id": row["TemplateID"],
        "name": row["Name"],
        "rate": float(row["Rate"]) if row["Rate"] is not None else None,
        "sannidhi_text": row["SannidhiText"] or "",
        "seva_text": row["SevaText"] or "",
        "is_default": False,
    }


def update_template(conn: Connection, template_id: int, *, name: str, fields: dict, rate: float | None) -> dict:
    if not _available(conn):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Template not found")
    name = (name or "").strip()
    if not name:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Give the template a name")
    sannidhi_text = _label(conn, "SELECT SANNIDHINAME FROM MstSANNIDHI WHERE SANNIDHIID = :id", int(fields.get("SANNIDHIID") or 0))
    seva_text = _label(conn, "SELECT SVANAME FROM MstSVA WHERE SVAID = :id", int(fields.get("SVAID") or 0))
    row = conn.execute(
        text(
            f"""UPDATE {TABLE} SET Name = :name, FieldsJson = :fields, Rate = :rate, SannidhiText = :sann, SevaText = :seva
                OUTPUT INSERTED.TemplateID, INSERTED.Name, INSERTED.Rate, INSERTED.SannidhiText, INSERTED.SevaText, INSERTED.IsDefault
                WHERE TemplateID = :id"""
        ),
        {"name": name, "fields": json.dumps(fields), "rate": rate, "sann": sannidhi_text, "seva": seva_text, "id": template_id},
    ).mappings().first()
    if not row:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Template not found")
    return {
        "id": row["TemplateID"],
        "name": row["Name"],
        "rate": float(row["Rate"]) if row["Rate"] is not None else None,
        "sannidhi_text": row["SannidhiText"] or "",
        "seva_text": row["SevaText"] or "",
        "is_default": str(row["IsDefault"] or "N").strip().upper() == "Y",
    }


def set_default_template(conn: Connection, template_id: int) -> None:
    """Exactly one template is ever the default: this one, the Seva Entry header pill fires with no modal at all."""
    if not _available(conn):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Template not found")
    if not conn.execute(text(f"SELECT 1 FROM {TABLE} WHERE TemplateID = :id"), {"id": template_id}).scalar():
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Template not found")
    conn.execute(text(f"UPDATE {TABLE} SET IsDefault = CASE WHEN TemplateID = :id THEN 'Y' ELSE 'N' END"), {"id": template_id})


def clear_default_template(conn: Connection, template_id: int) -> None:
    """Un-defaults this template (if it was); leaves no default set at all."""
    if not _available(conn):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Template not found")
    if not conn.execute(text(f"UPDATE {TABLE} SET IsDefault = 'N' WHERE TemplateID = :id"), {"id": template_id}).rowcount:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Template not found")


def delete_template(conn: Connection, template_id: int) -> None:
    if not _available(conn):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Template not found")
    if not conn.execute(text(f"DELETE FROM {TABLE} WHERE TemplateID = :id"), {"id": template_id}).rowcount:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Template not found")


def use_template(conn: Connection, template_id: int, *, fy: FinancialYear, user_code: str) -> dict:
    """Fast print: create today's Seva bill straight from a saved template - no form, same as Direct Print's own Save."""
    if not _available(conn):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Template not found")
    row = conn.execute(text(f"SELECT FieldsJson, Rate FROM {TABLE} WHERE TemplateID = :id"), {"id": template_id}).mappings().first()
    if not row:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Template not found")
    fields = json.loads(row["FieldsJson"])
    today = date.today()
    data = seva_service.SevaInput(
        fields=fields,
        dates=[seva_service.SevaDate(perform_date=today, remarks="")],
        doc_date=today,
        rate=float(row["Rate"]) if row["Rate"] is not None else None,
        extra_skip=seva_service.DIRECT_PRINT_SKIP_CODES,
    )
    return seva_service.create(conn, data=data, fy=fy, user_code=user_code)
