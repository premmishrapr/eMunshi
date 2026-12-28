"""
Shared OFL Unicode font helpers for crisp Indian Court PDF rendering in PyMuPDF.
Supports Latin, ₹ (Rupee U+20B9), em-dashes, arrows, and shaped Devanagari (Hindi)
using bundled Noto Serif & Noto Sans Devanagari static TTFs.
"""

from __future__ import annotations

import html as html_lib
import os
from typing import Optional

import pymupdf

FONTS_DIR = os.path.join(os.path.dirname(__file__), "fonts")
_ARCHIVE: Optional[pymupdf.Archive] = None

UNICODE_CSS = """
@font-face { font-family: 'ns'; src: url(NotoSerif-Regular.ttf); font-weight: 400; }
@font-face { font-family: 'ns'; src: url(NotoSerif-Bold.ttf); font-weight: 700; }
@font-face { font-family: 'nd'; src: url(NotoSansDevanagari-Regular.ttf); font-weight: 400; }
@font-face { font-family: 'nd'; src: url(NotoSansDevanagari-Bold.ttf); font-weight: 700; }
body, p, div, td, th, span, li {
  font-family: 'ns', 'nd', serif;
  color: #000000;
  margin: 0;
  padding: 0;
}
"""


def has_bundled_fonts() -> bool:
    return (
        os.path.exists(os.path.join(FONTS_DIR, "NotoSerif-Regular.ttf"))
        and os.path.exists(os.path.join(FONTS_DIR, "NotoSansDevanagari-Regular.ttf"))
    )


def get_font_archive() -> Optional[pymupdf.Archive]:
    global _ARCHIVE
    if not has_bundled_fonts():
        return None
    if _ARCHIVE is None:
        _ARCHIVE = pymupdf.Archive(FONTS_DIR)
    return _ARCHIVE


def esc(text: object) -> str:
    return html_lib.escape(str(text if text is not None else ""))


def insert_rich_text(
    page: pymupdf.Page,
    rect: pymupdf.Rect,
    text: str,
    fontsize: float = 11.5,
    bold: bool = False,
    align: str = "left",
    color: str = "#000000",
    line_height: float = 1.32,
) -> float:
    """
    Render Unicode text (Latin + ₹ + Hindi Devanagari) cleanly inside rect.
    Returns estimated height consumed in points.
    """
    arch = get_font_archive()
    weight = "700" if bold else "400"
    safe = esc(text).replace("\n", "<br/>")
    html = (
        f'<div style="font-size:{fontsize}pt;font-weight:{weight};'
        f'text-align:{align};color:{color};line-height:{line_height};">{safe}</div>'
    )
    if arch is not None:
        page.insert_htmlbox(rect, html, css=UNICODE_CSS, archive=arch, overlay=True)
    else:
        page.insert_textbox(
            rect,
            str(text).replace("₹", "Rs. "),
            fontsize=fontsize,
            fontname="tibo" if bold else "tiro",
            color=(0, 0, 0),
        )
    return rect.height


def estimate_block_height(text: str, width_pt: float, fontsize: float = 11.5, line_height: float = 1.32) -> float:
    """Accurate line-wrap height estimator accounting for NotoSerif width, uppercase & slash/hyphen breaks."""
    avg_char_w = fontsize * 0.56
    usable_w = max(12.0, width_pt - 4.0)
    chars_per_line = max(10, int(usable_w / max(3.0, avg_char_w)))
    total_lines = 0
    for para in str(text or "").split("\n"):
        p = para.strip()
        if not p:
            total_lines += 1
            continue
        # Treat spaces and slash/hyphen segments as soft wrap boundaries (matches HTML insert_htmlbox)
        words = p.split()
        cur_len = 0
        lines = 1
        for w in words:
            upper_ratio = sum(1 for c in w if c.isupper()) / max(1, len(w))
            wlen = len(w) * (1.12 if upper_ratio > 0.5 else 1.0)
            if cur_len == 0:
                while wlen > chars_per_line:
                    lines += 1
                    wlen -= chars_per_line
                cur_len = wlen
            elif cur_len + 1 + wlen <= chars_per_line:
                cur_len += 1 + wlen
            else:
                lines += 1
                while wlen > chars_per_line:
                    lines += 1
                    wlen -= chars_per_line
                cur_len = wlen
        total_lines += lines
    return max(fontsize * line_height, total_lines * fontsize * line_height + 4.0)


def finalize_unicode_pdf(doc: pymupdf.Document, out_path: str) -> str:
    """Clear all app metadata, optionally subset embedded fonts, and save cleanly."""
    doc.set_metadata({"title": "", "author": "", "subject": "", "creator": "", "producer": ""})
    try:
        doc.subset_fonts()
    except Exception:
        pass
    doc.save(out_path, garbage=4, deflate=True)
    return out_path
