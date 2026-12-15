"""
Crystal's PDF export does not shape Indic scripts: it drops each glyph where the font's raw advance puts it, so a Tamil
vowel sign that belongs LEFT of its consonant (ே in சேவா) lands after it and merges with the next sign (சவோ). The text
inside the PDF is correct Unicode, only the drawn glyphs are wrong - the Windows EXE looks right because the printer
driver shapes the text. This module re-draws every Tamil/Kannada/Devanagari/... span of a finished PDF with proper
shaping (MuPDF's HarfBuzz via insert_htmlbox) in Windows' own Nirmala UI, at the same place, size and colour.

Any failure (no font on this machine, odd PDF) returns the original bytes untouched, so printing never breaks.
"""
from __future__ import annotations

import logging
import os
from pathlib import Path

import fitz  # PyMuPDF

log = logging.getLogger(__name__)

_FONT_FILE = "Nirmala.ttc"  # Windows ships one Nirmala UI file with every Indic script (no separate bold)
_FAUX_BOLD_DX = 0.3  # pt; a bold span is drawn twice, this far apart, because Nirmala has no bold file here


def _font_dir() -> Path | None:
    d = Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts"
    return d if (d / _FONT_FILE).exists() else None


def _is_indic(text: str) -> bool:
    return any(0x0900 <= ord(c) <= 0x0DFF for c in text)


def reshape_indic(pdf: bytes) -> bytes:
    fonts = _font_dir()
    if fonts is None:
        return pdf
    try:
        with fitz.open(stream=pdf, filetype="pdf") as doc:
            changed = False
            archive = fitz.Archive(str(fonts))
            for page in doc:
                spans = [
                    s
                    for b in page.get_text("dict")["blocks"]
                    for ln in b.get("lines", [])
                    for s in ln["spans"]
                    if s["text"].strip() and _is_indic(s["text"])
                ]
                if not spans:
                    continue
                for s in spans:
                    page.add_redact_annot(fitz.Rect(s["bbox"]))
                page.apply_redactions(images=fitz.PDF_REDACT_IMAGE_NONE, graphics=fitz.PDF_REDACT_LINE_ART_NONE)
                for s in spans:
                    x0, y0, x1, y1 = s["bbox"]
                    bold = bool(s["flags"] & 16) or "bold" in s["font"].lower()
                    centred = abs((x0 + x1) / 2 - page.rect.width / 2) < 4
                    r, g, b = ((s["color"] >> 16) & 255) / 255, ((s["color"] >> 8) & 255) / 255, (s["color"] & 255) / 255
                    css = (
                        f"@font-face{{font-family:vtn;src:url({_FONT_FILE});}}"
                        f"body{{font-family:vtn;font-size:{s['size']}pt;margin:0;padding:0;line-height:1.1;"
                        f"color:rgb({round(r * 255)},{round(g * 255)},{round(b * 255)});text-align:{'center' if centred else 'left'};}}"
                    )
                    pad = 20 if centred else 0
                    for dx in ((0.0, _FAUX_BOLD_DX) if bold else (0.0,)):
                        box = fitz.Rect(x0 - pad + dx, y0 + 2.5, x1 + pad + 40 * (not centred) + dx, y1 + 8)
                        page.insert_htmlbox(box, s["text"], css=css, archive=archive)
                changed = True
            if not changed:
                return pdf
            doc.subset_fonts()  # embed only the glyphs used, not the whole 1.6 MB font file
            return doc.tobytes(garbage=3, deflate=True)
    except Exception:  # noqa: BLE001 - printing must never fail because of this cosmetic repair
        log.exception("indic reshape skipped")
        return pdf
