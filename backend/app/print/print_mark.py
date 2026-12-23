"""
Reprint-fraud control, step 2: stamp every copy beyond the first.

Copy #1 of a bill is returned byte-for-byte unchanged - this module is never called for it, so a normal first print
cannot regress. From copy #2 onward the PDF gets a solid black "DUPLICATE COPY #n" strip at the foot of the last page
(legible on an 80mm thermal roll as much as on A4; survives the bilevel raster path print_agent.pdf_to_pages takes for
custom paper sizes) plus, on paper wide enough to be a named size (A4...), a faint diagonal "DUPLICATE" watermark.

Never touches a .rpt file: this draws on the PDF the bridge already rendered, at the one point the backend holds the
bytes (app/api/v1/print.py:_render_fitted). Applied on a local variable inside the endpoint, never inside the render
cache - a cached render must never carry one request's copy number into another's.
"""
from __future__ import annotations

import logging

import fitz  # PyMuPDF

from app.print.page_fit import Page
from app.print.print_log import Mark

log = logging.getLogger(__name__)

_STRIP_PT = 34.0
_NAMED_WIDTH_PT = 300.0  # wider than any thermal roll this app prints (80mm receipt ~= 227pt): treat as A4-like


def _strip_text(mark: "Mark") -> str:
    when = mark.at_local.strftime("%d-%b-%Y %H:%M")
    who = (mark.user_code or "").strip().upper() or "UNKNOWN"
    return f"DUPLICATE COPY #{mark.copy_no}  ·  printed {when}  ·  by {who}"


def stamp(pdf: bytes, mark: "Mark", page: Page) -> tuple[bytes, Page]:
    """Only called when mark.copy_no > 1 - the caller in print.py gates that."""
    try:
        with fitz.open(stream=pdf, filetype="pdf") as doc:
            if doc.page_count == 0:
                return pdf, page
            out = fitz.open()
            if doc.page_count > 1:
                out.insert_pdf(doc, to_page=doc.page_count - 2)  # every page but the last, untouched
            last = doc[-1]
            width, height = last.rect.width, last.rect.height
            target = out.new_page(width=width, height=height + _STRIP_PT)
            target.show_pdf_page(fitz.Rect(0, 0, width, height), doc, last.number)

            strip = fitz.Rect(0, height, width, height + _STRIP_PT)
            target.draw_rect(strip, color=(0, 0, 0), fill=(0, 0, 0))
            font_size = 9.0 if width < _NAMED_WIDTH_PT else 11.0
            inset = fitz.Rect(strip.x0 + 4, strip.y0 + 4, strip.x1 - 4, strip.y1 - 4)
            target.insert_textbox(inset, _strip_text(mark), fontsize=font_size, fontname="helv", color=(1, 1, 1), align=1)

            if width >= _NAMED_WIDTH_PT:  # a named (A4-like) page: also a faint diagonal watermark across the body
                target.insert_text(
                    (width / 2 - 90, height / 2),
                    "DUPLICATE",
                    fontsize=46,
                    fontname="helv",
                    color=(0.6, 0.6, 0.6),
                    fill_opacity=0.18,
                    morph=(fitz.Point(width / 2, height / 2), fitz.Matrix(45)),
                )

            data = out.tobytes(garbage=3, deflate=True)
            out.close()
            return data, Page(round(width, 2), round(height + _STRIP_PT, 2), True)
    except Exception as exc:  # noqa: BLE001 - a stamping failure must still hand back a printable PDF
        log.warning("print_mark: could not stamp copy #%s (%s)", getattr(mark, "copy_no", "?"), exc)
        return pdf, page
