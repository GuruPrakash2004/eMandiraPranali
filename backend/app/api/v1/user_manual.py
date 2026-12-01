"""User manuals shown in Global Settings > User Manual.

The PDFs are kept on the server in backend/user_manuals/ (no DB tables). A manual is just a PDF dropped into that folder: the list is
read from the folder, the id is the file name without ".pdf", and the file is only ever looked up in that list, never from a path the
caller sends. Any signed-in user can read them.
"""
from __future__ import annotations

import re
from pathlib import Path

import os

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile, status
from fastapi.responses import FileResponse

from app.core.security import CurrentUser, get_current_user

router = APIRouter(prefix="/user-manual", tags=["user-manual"])

MANUAL_DIR = Path(__file__).resolve().parents[3] / "user_manuals"
MAX_BYTES = 40 * 1024 * 1024  # 40 MB


def _slug(stem: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", stem.lower()).strip("-")


def _manuals() -> dict[str, Path]:
    if not MANUAL_DIR.is_dir():
        return {}
    return {_slug(p.stem): p for p in sorted(MANUAL_DIR.glob("*.pdf")) if p.is_file()}


@router.get("")
def list_manuals(_: CurrentUser = Depends(get_current_user)):
    return [
        {"id": mid, "title": p.stem, "file_name": p.name, "size": p.stat().st_size, "updated": int(p.stat().st_mtime)}
        for mid, p in _manuals().items()
    ]


@router.get("/{manual_id}/file")
def get_manual(manual_id: str, download: bool = False, _: CurrentUser = Depends(get_current_user)):
    path = _manuals().get(manual_id)
    if not path:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Manual not found")
    return FileResponse(path, media_type="application/pdf", filename=path.name,
                        content_disposition_type="attachment" if download else "inline")


@router.post("")
async def upload_manual(file: UploadFile = File(...), user: CurrentUser = Depends(get_current_user)):
    """ADMIN adds a manual or updates one: a PDF with the same name replaces the old file."""
    if user.user_code.upper() != "ADMIN":
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only ADMIN can update the user manual")
    stem = re.sub(r"[^\w .()-]+", "", Path(file.filename or "").stem, flags=re.UNICODE).strip(" .")[:120]
    if not stem:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Give the PDF a file name")
    data = await file.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise HTTPException(status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, "The PDF is larger than 40 MB")
    if not data.startswith(b"%PDF-"):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "That file is not a PDF")
    MANUAL_DIR.mkdir(parents=True, exist_ok=True)
    existing = _manuals().get(_slug(stem))
    target = existing or (MANUAL_DIR / f"{stem}.pdf")
    tmp = target.with_suffix(".tmp")
    tmp.write_bytes(data)
    os.replace(tmp, target)
    return {"id": _slug(target.stem), "title": target.stem, "replaced": existing is not None}


@router.delete("/{manual_id}")
def delete_manual(manual_id: str, user: CurrentUser = Depends(get_current_user)):
    if user.user_code.upper() != "ADMIN":
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only ADMIN can delete a user manual")
    path = _manuals().get(manual_id)
    if not path:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Manual not found")
    path.unlink()
    return {"deleted": manual_id}
