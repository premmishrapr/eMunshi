"""
eMunshi — General-Purpose Indian Legal Filing & Auto-Indexing Engine
Works for ANY court, tribunal, or commission bundle (Civil Suit, Criminal/Bail,
Writ Petition, Consumer, Family, NI Act 138, Arbitration, PGC, RTI Appeal, Revenue, etc.)
with zero hardcoded case-specific rules.

Architecture:
  Step 1: Universal PDF/image extraction (PyMuPDF text + pure-Pillow dhash for scans)
  Step 2: Generic role classification (single batched Gemini call + rule fallback)
  Step 3: Multi-page logical grouping & exact/near-duplicate detection
  Step 4: Index-First Sorting (Mode A) OR Expert Hierarchy Sorting (Mode B)
  Step 5: Court-ready A4 INDEX generation, lossless merge, Page X of N, exact TOC bookmarks
"""

from __future__ import annotations

import base64
from dataclasses import dataclass, field
from datetime import datetime
import hashlib
import io
import json
import logging
import os
import re
from typing import Any, Dict, List, Optional, Sequence, Tuple

from PIL import Image, ImageOps, ImageStat
import pymupdf as fitz  # PyMuPDF

from .court_taxonomy import (
    CASE_TYPE_PROFILES,
    CORE_PLEADING_ROLES,
    DOCUMENT_CATALOG,
    FILING_SEQUENCE_ORDER,
    LEGAL_ROLES,
    ROLE_DISPLAY_LABELS,
    ROLE_HIERARCHY_RANK,
    check_bundle_against_profile,
    detect_case_type,
    detect_document_subtype_key,
    list_case_type_profiles_public,
)
from .gemini_client import generate_content_with_fallback
from .pdf_fonts import estimate_block_height, finalize_unicode_pdf, insert_rich_text
from .processor import COURT_PRESETS, check_tesseract_status

try:
    from google import genai
    from google.genai import types
    HAS_GENAI = True
except Exception:
    genai = None
    types = None
    HAS_GENAI = False

try:
    import pytesseract
    HAS_PYTESSERACT = True
except Exception:
    pytesseract = None
    HAS_PYTESSERACT = False

logger = logging.getLogger("emunshi.legal_sorter")

A4_WIDTH_PT = 595.28
A4_HEIGHT_PT = 841.89
SCANNED_TEXT_THRESHOLD = 40
DHASH_MAX_HAMMING = 6
MAX_AI_THUMBS = 12
THUMB_WIDTH_PX = 420

_STOPWORDS = {
    "the", "and", "for", "with", "from", "that", "this", "of", "in", "on", "to",
    "at", "by", "as", "an", "a", "is", "are", "was", "were", "be", "copy", "true",
    "dated", "dt", "no", "number", "page", "pages", "pdf", "doc", "file", "scan",
    "annexure", "exhibit", "document", "between", "versus", "vs",
}

_ANNEXURE_RE = re.compile(
    r"\bANNEX(?:URE)?[\s\.\-:]*((?:[PARCD][\s\-]?)?\d{1,3}[A-Z]?|[A-Z](?![a-z]))\b",
    re.IGNORECASE,
)

_ID_PATTERNS: Tuple[Tuple[str, re.Pattern[str]], ...] = (
    ("FIR", re.compile(r"\bFIR\s*(?:No\.?|#)?\s*[:\-]?\s*([A-Za-z0-9/\-]{2,24})", re.I)),
    ("RTI", re.compile(r"\bRTI(?:\s*(?:App(?:lication)?|Request|Appeal))?\s*(?:No\.?|#)?\s*[:\-]?\s*([A-Za-z0-9/\-]{3,28})", re.I)),
    ("ARN", re.compile(r"\bARN\s*[:\-#]?\s*([A-Za-z0-9/\-]{4,28})", re.I)),
    ("GRV", re.compile(r"\b(?:Grievance|Complaint|Ticket|Token|Diary)\s*(?:No\.?|Code|ID|#)?\s*[:\-]?\s*([A-Za-z0-9/\-]{3,28})", re.I)),
    ("INV", re.compile(r"\bInvoice\s*(?:No\.?|#)?\s*[:\-]?\s*([A-Za-z0-9/\-]{3,24})", re.I)),
    ("TRK", re.compile(r"\b(?:Consignment|Tracking)\s*(?:No\.?|ID|#)?\s*[:\-]?\s*([A-Z]{2}\d{9}[A-Z]{2}|[A-Za-z0-9\-]{6,24})", re.I)),
    ("CASE", re.compile(r"\b(?:Case|Suit|C\.?S\.?|W\.?P\.?|Crl\.?\s*M\.?C\.?|SLP|CC|OA|MA)\s*(?:No\.?)?\s*[:\-]?\s*([A-Za-z0-9()/\-]{3,24})", re.I)),
    ("REF", re.compile(r"\b(?:Ref(?:erence)?|UTR|CRN|TXN|Receipt)\s*(?:No\.?|Number|Code|ID|#)?\s*[:\-]?\s*([A-Za-z0-9/\-]{4,28})", re.I)),
)

# Universal slash-code or long numeric/alphanumeric record identifiers (OCR whitespace normalized)
_RECORD_TOKEN_RE = re.compile(r"\b([A-Z]{2,8}/[A-Z0-9/\-]{4,28}|\d{11,18})\b")
_POSTAL_TRACK_RE = re.compile(r"\b([A-Z]{2})[\s\-]*(\d{3})[\s\-]*(\d{3})[\s\-]*(\d{3})[\s\-]*([A-Z]{2})\b", re.I)
_CNR_RE = re.compile(r"\b([A-Z]{4}\d{12})\b")
_CIN_RE = re.compile(r"\b([UL]\d{5}[A-Z]{2}\d{4}[A-Z]{3}\d{6})\b")
_LABELED_MULTILINE_ID_RE = re.compile(
    r"\b(?:CRN|CNR|CIN|UTR|ARN|REF(?:ERENCE)?|TXN|TRANSACTION|DIARY|RECEIPT|FIR|RTI|GRIEVANCE|COMPLAINT|INVOICE|TRACKING|CONSIGNMENT|TOKEN|TICKET|CASE|SUIT|WP|CS|CC|SLP|OA)"
    r"\s*(?:NO\.?|NUMBER|CODE|ID|#)?[\s:.\-\n\r]{1,10}([A-Z0-9][A-Z0-9/\-]{4,26})(?![A-Z0-9/\-])",
    re.I,
)
_REF_STOP_TOKENS = {"NUMBER", "DATED", "STATUS", "DETAILS", "HISTORY", "REPORT", "APPLICATION", "REQUEST", "APPEAL", "RECEIPT", "COPY", "PAGE", "NAME", "ADDRESS", "AMOUNT", "OFFICE"}

_PORTAL_HEADER_RE = re.compile(
    r"^\s*(?:to\s*,|before\s+the\s+hon'?ble|in\s+the\s+(?:court|high\s+court|supreme\s+court)|"
    r"action\s+history\s+of\b|online\s+rti\b|rti\s+online\b|complaint\s+code\b|"
    r"grievance\s+(?:no|code|id)\b|details\s+of\s+application\s+status\b|date\s*/\s*time\s*:|"
    r"home\s*$|measure\s*$|govt\.?\s+of\b|government\s+of\b|office\s+of\s+the\b|"
    r"department\s+of\b|directorate\b|ministry\s+of\b|municipal\b|"
    r"supporting\s+affidavit\b|vakalatnama\b|memo\s+of\s+parties\b|speed\s+post\b|india\s+post\b)",
    re.I | re.M,
)

# Universal multi-line govt/statutory letterhead detection (top 2 lines of a page)
_LETTERHEAD_RE = re.compile(
    r"(?:^\s*office\s+of\s+the\b|\bgovt\.?\s+of\b|\bgovernment\s+of\b|"
    r"^\s*ministry\s+of\b|^\s*department\s+of\b|^\s*directorate\s+of\b)",
    re.I | re.M,
)

_DATE_RE = re.compile(
    r"\b(\d{1,2}[./\-]\d{1,2}[./\-]\d{2,4}"
    r"|\d{4}-\d{2}-\d{2}"
    r"|\d{1,2}(?:st|nd|rd|th)?\s+"
    r"(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|"
    r"Jul(?:y)?|Aug(?:ust)?|Sep(?:t(?:ember)?)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)"
    r",?\s+\d{4})\b",
    re.IGNORECASE,
)


# -------------------- Data Structures --------------------

@dataclass
class ExtractedPage:
    page_uid: str
    file_id: str
    source_path: str
    source_name: str
    source_page_index: int  # 0-based within file
    is_pdf: bool
    width_pt: float
    height_pt: float
    text: str = ""
    text_hash: str = ""
    is_scanned: bool = False
    dhash: Optional[int] = None
    thumb_jpeg: Optional[bytes] = None
    is_duplicate: bool = False
    duplicate_of: Optional[str] = None
    duplicate_reason: Optional[str] = None
    extracted_index_rows: List[Dict[str, Any]] = field(default_factory=list)
    source_size_bytes: int = 0
    rotation_deg: int = 0
    is_blank: bool = False
    has_ocr_text: bool = False


@dataclass
class DocumentGroup:
    group_id: str
    role: str = "MISC_UNCLASSIFIED"
    title: str = "Document"
    annexure_label: str = ""
    date_iso: str = ""
    date_display: str = ""
    group_key: str = ""
    pages: List[ExtractedPage] = field(default_factory=list)
    source_names: List[str] = field(default_factory=list)
    detected_ids: List[str] = field(default_factory=list)
    matched_index_row: Optional[int] = None
    index_row_order: Optional[float] = None
    index_raw_prefix: str = ""
    index_particulars: str = ""
    index_annexure: str = ""
    index_has_numbering: bool = False
    is_extra: bool = False
    confidence: float = 0.6
    subtype: str = ""


# -------------------- Hashing, Dates & Generic Helpers --------------------

def _normalize_text_for_hash(text: str) -> str:
    cleaned_lines = []
    for ln in (text or "").splitlines():
        s = " ".join(ln.split()).strip().lower()
        if not s:
            continue
        # Ignore standalone pagination artifacts like "Page 1 of 4" or "2"
        if re.fullmatch(r"(?:page\s*)?\d+(?:\s*(?:of|/)\s*\d+)?", s):
            continue
        cleaned_lines.append(s)
    return "\n".join(cleaned_lines)


def _compute_text_hash(text: str) -> str:
    norm = _normalize_text_for_hash(text)
    if len(norm) < 20:
        return ""
    return hashlib.sha256(norm.encode("utf-8", errors="ignore")).hexdigest()


def compute_dhash(img: Image.Image, hash_size: int = 8) -> int:
    """Pure-Pillow 64-bit difference hash (no extra imagehash dependency)."""
    gray = ImageOps.exif_transpose(img).convert("L").resize(
        (hash_size + 1, hash_size),
        Image.Resampling.BILINEAR,
    )
    pixels = list(gray.getdata())
    bits = 0
    row_w = hash_size + 1
    for r in range(hash_size):
        offset = r * row_w
        for c in range(hash_size):
            bits = (bits << 1) | (1 if pixels[offset + c] > pixels[offset + c + 1] else 0)
    return bits


def hamming_distance(a: Optional[int], b: Optional[int]) -> int:
    if a is None or b is None:
        return 999
    return (a ^ b).bit_count()


def _parse_date_to_iso(raw_date: str) -> Tuple[str, str]:
    s = re.sub(r"(\d+)(?:st|nd|rd|th)\b", r"\1", str(raw_date or "").strip(), flags=re.I)
    s = " ".join(s.replace(",", " ").split())
    fmts = (
        "%d.%m.%Y", "%d/%m/%Y", "%d-%m-%Y",
        "%d.%m.%y", "%d/%m/%y", "%d-%m-%y",
        "%Y-%m-%d", "%Y/%m/%d",
        "%d %b %Y", "%d %B %Y",
    )
    for fmt in fmts:
        try:
            dt = datetime.strptime(s, fmt)
            if 1950 <= dt.year <= 2100:
                return dt.strftime("%Y-%m-%d"), dt.strftime("%d.%m.%Y")
        except ValueError:
            continue
    return "", ""


def _extract_first_date(text: str) -> Tuple[str, str]:
    for m in _DATE_RE.finditer(text or ""):
        iso, disp = _parse_date_to_iso(m.group(1))
        if iso:
            return iso, disp
    return "", ""


def _extract_annexure_label(text: str, filename: str = "") -> str:
    # Prefer filename label if clearly stamped, else document text
    for src in (text[:500], filename):
        m = _ANNEXURE_RE.search(src or "")
        if m:
            lbl = " ".join(m.group(1).upper().split()).replace(" ", "-")
            # Normalize e.g. P1 -> P-1
            lbl = re.sub(r"^([PARCD])(\d)", r"\1-\2", lbl)
            return f"Annexure {lbl}"
    return ""


# Collapse internal whitespace/hyphens/newlines inside digit runs (e.g. "400 94260013388" or "987654\n321098")
_SPACED_DIGIT_ID_RE = re.compile(r"\b(?:\d{2,10}[ \t\r\n\-]+){1,4}\d{2,12}\b")


def _collapse_spaced_digits(text: str) -> str:
    """Normalize spaced/hyphenated/newline-broken numeric IDs (10-18 digits) without touching dates."""
    def _repl(m: re.Match[str]) -> str:
        raw = m.group(0)
        compact = re.sub(r"[ \t\r\n\-]+", "", raw)
        if 11 <= len(compact) <= 18:
            return compact
        # Allow 10-digit IDs only when not formatted like an Indian phone number [6-9]xxxxxxxxx with bare spaces
        if len(compact) == 10 and not re.fullmatch(r"[6-9]\d{9}", compact):
            return compact
        return raw
    return _SPACED_DIGIT_ID_RE.sub(_repl, text or "")


def extract_reference_ids(text: str, limit_chars: int = 2400) -> set[str]:
    """
    Universal, domain-agnostic Indian legal reference ID extractor:
      - Bare long numeric IDs (10-18 digits: grievance/ARN/diary/transaction/UTR/receipt)
      - Slash-separated official codes (DEPT/TYPE/YEAR/NO: RTI, FIR, CS, WP, CC, Diary)
      - Postal/EMS tracking codes (EDxxxxxxxxxIN, even split across lines/spaces)
      - eCourts CNR, company CIN, and CRN/labeled alphanumeric codes across newlines
    """
    raw = (text or "")[:limit_chars]
    if not raw.strip():
        return set()

    found: set[str] = set()
    # 1. Postal tracking codes (handles OCR splits like "ED 456\n789 012 IN")
    for m in _POSTAL_TRACK_RE.finditer(raw):
        found.add("".join(m.groups()).upper())

    # 2. Collapse OCR spaces around slashes & broken numeric IDs
    slash_norm = re.sub(r"\s*/\s*", "/", raw)
    collapsed = _collapse_spaced_digits(slash_norm)

    for tok in _RECORD_TOKEN_RE.findall(collapsed):
        clean = tok.upper().strip("/-")
        if any(c.isdigit() for c in clean):
            found.add(clean)

    # 3. CNR & CIN identifiers
    for m in _CNR_RE.finditer(collapsed.upper()):
        found.add(m.group(1))
    for m in _CIN_RE.finditer(collapsed.upper()):
        found.add(m.group(1))

    # 4. Labeled IDs even when separated from their label by newlines/OCR noise
    # Use `collapsed` (not raw `slash_norm`) so newline-split numeric IDs aren't emitted as truncated halves.
    for m in _LABELED_MULTILINE_ID_RE.finditer(collapsed):
        cand_raw = m.group(1).splitlines()[0]
        cand = re.sub(r"[\s\-]+", "", cand_raw).upper().strip("/:,.")
        if cand in _REF_STOP_TOKENS or len(cand) < 5 or len(cand) > 26:
            continue
        if any(cand != existing and cand in existing for existing in found):
            continue
        digit_cnt = sum(1 for ch in cand if ch.isdigit())
        if digit_cnt >= 3 and re.fullmatch(r"[A-Z0-9/]+", cand):
            found.add(cand)

    return found


def _extract_generic_ids(text: str, filename: str = "") -> List[str]:
    found: List[str] = []
    seen = set()
    hay = _collapse_spaced_digits(f"{filename}\n{(text or '')[:1800]}")
    for prefix, pat in _ID_PATTERNS:
        for m in pat.finditer(hay):
            val = re.sub(r"[^A-Za-z0-9/\-]", "", m.group(1)).upper().strip("-/")
            if len(val) >= 3 and any(ch.isdigit() for ch in val):
                key = f"{prefix}:{val}"
                if key not in seen:
                    seen.add(key)
                    found.append(key)
            if len(found) >= 8:
                return found
    for ref in sorted(extract_reference_ids(hay)):
        key = f"REF:{ref}"
        if key not in seen and len(found) < 12:
            seen.add(key)
            found.append(key)
    return found


def _extract_record_tokens(text: str, limit_chars: int = 2400) -> set[str]:
    """Thin alias delegating to universal extract_reference_ids()."""
    return extract_reference_ids(text, limit_chars=limit_chars)


def is_index_page(text: str, filename: str = "") -> bool:
    """
    Robust universal detector for an INDEX / Table of Contents page even when buried
    inside a multi-page merged PDF. Matches 'INDEX' + any 2 standard table column headers.
    """
    head_l = (text or "")[:1400].lower()
    fname_l = os.path.basename(filename or "").lower()
    if re.search(r"\bindex\b", fname_l):
        return True
    if re.search(r"\btable\s+of\s+contents\b", head_l[:500]):
        return True
    if re.search(r"(?:^|\n)\s*index\s*(?:$|\n)", head_l[:600]):
        return True
    if "index" in head_l:
        col_hits = sum(
            1
            for kw in ("s. no", "s.no", "sr. no", "sr.no", "sl. no", "sl.no", "particulars", "description", "annexure", "page no", "page number")
            if kw in head_l
        )
        if col_hits >= 2:
            return True
    return False


def _normalize_annex_cell(raw: str) -> str:
    s = " ".join(str(raw or "").split()).strip(" .:-|,")
    if not s or s in ("—", "–", "-", "na", "n/a", "NA", "N/A", "nil", "NIL"):
        return ""
    m = _ANNEXURE_RE.search(s)
    if m:
        lbl = " ".join(m.group(1).upper().split()).replace(" ", "-")
        lbl = re.sub(r"^([PARCD])(\d)", r"\1-\2", lbl)
        return f"Annexure {lbl}"
    if re.fullmatch(r"(?:[PARCD]\-?\d{1,3}[A-Z]?|[A-Z])", s, re.I):
        lbl = re.sub(r"^([PARCD])(\d)", r"\1-\2", s.upper())
        return f"Annexure {lbl}"
    return ""


def parse_index_rows_from_pdf_page(page: fitz.Page) -> List[Dict[str, Any]]:
    """
    Use PyMuPDF's built-in page.find_tables() to accurately read multi-line wrapped
    INDEX table cells (S.No. | Particulars / Document | Annexure | Page No.).
    """
    rows_out: List[Dict[str, Any]] = []
    try:
        found = page.find_tables()
    except Exception:
        return []

    for tb in (found.tables if found else []):
        raw_rows = tb.extract() or []
        if len(raw_rows) < 2:
            continue
        header = [" ".join((c or "").split()).strip().lower() for c in raw_rows[0]]
        part_col = next((i for i, h in enumerate(header) if any(k in h for k in ("particular", "description", "document", "title"))), None)
        sno_col = next((i for i, h in enumerate(header) if any(k in h for k in ("s. no", "s.no", "sr. no", "sr.no", "sl. no", "sl.no", "sno"))), None)
        annex_col = next((i for i, h in enumerate(header) if "annex" in h or "exhibit" in h), None)
        if part_col is None or (sno_col is None and annex_col is None):
            continue

        for raw_r in raw_rows[1:]:
            if not raw_r:
                continue
            part = " ".join(str(raw_r[part_col] or "").split()).strip() if part_col < len(raw_r) else ""
            if len(part) < 2:
                continue
            raw_sno = " ".join(str(raw_r[sno_col] or "").split()).strip() if (sno_col is not None and sno_col < len(raw_r)) else ""
            raw_annex = str(raw_r[annex_col] or "") if (annex_col is not None and annex_col < len(raw_r)) else ""
            annex = _normalize_annex_cell(raw_annex) or _normalize_annex_cell(part)

            has_num = bool(raw_sno and raw_sno not in ("—", "–", "-"))
            s_no = raw_sno.rstrip(".)").strip() if has_num else ""
            raw_prefix = raw_sno if has_num else ""
            if has_num and not raw_prefix.endswith((".", ")")):
                raw_prefix = f"{raw_prefix}."
            rows_out.append({
                "s_no": s_no,
                "raw_prefix": raw_prefix,
                "has_numbering": has_num,
                "particulars": part[:220],
                "annexure": annex,
            })
        if rows_out:
            break
    return rows_out[:60]


def _clean_stem_title(filename: str) -> str:
    stem = os.path.splitext(os.path.basename(filename or "Document"))[0]
    stem = re.sub(r"^\d+[\s_\-\.]+", "", stem)  # strip leading numeric prefix like 01_
    stem = re.sub(r"[_\-]+", " ", stem).strip()
    return stem.title()[:80] if stem else "Document"


def _first_meaningful_heading(text: str, filename: str) -> str:
    for raw in (text or "").splitlines()[:10]:
        line = " ".join(raw.split()).strip(" :-|")
        if len(line) < 4 or len(line) > 95:
            continue
        if re.fullmatch(r"[\d\s/.\-]+", line):
            continue
        low = line.lower()
        if low.startswith(("before the hon", "in the court of", "in the high court", "in the supreme court")):
            continue
        if re.fullmatch(r"page\s+\d+.*", low):
            continue
        return line[:85]
    return _clean_stem_title(filename)


def _tokenize(text: str) -> set[str]:
    return {
        t for t in re.findall(r"[a-z0-9]+", (text or "").lower())
        if len(t) >= 2 and t not in _STOPWORDS
    }


def _try_ocr_snippet(img: Image.Image) -> str:
    """Optional lightweight OCR fallback when Tesseract is installed locally."""
    if not HAS_PYTESSERACT:
        return ""
    try:
        return (pytesseract.image_to_string(img, lang="eng", config="--psm 6") or "").strip()[:1200]
    except Exception:
        return ""


def _image_to_jpeg_bytes(img: Image.Image, max_width: int = THUMB_WIDTH_PX, quality: int = 62) -> bytes:
    rgb = ImageOps.exif_transpose(img).convert("RGB")
    if rgb.width > max_width:
        nh = max(1, int(round(rgb.height * (max_width / rgb.width))))
        rgb = rgb.resize((max_width, nh), Image.Resampling.BILINEAR)
    buf = io.BytesIO()
    rgb.save(buf, format="JPEG", quality=quality)
    return buf.getvalue()


def _get_gemini_client() -> Optional[Any]:
    api_key = (os.getenv("GEMINI_API_KEY") or "").strip()
    if not HAS_GENAI or not api_key or api_key == "your_key_here":
        return None
    try:
        return genai.Client(api_key=api_key)
    except Exception:
        return None


def _extract_json(raw: str) -> Optional[Dict[str, Any]]:
    if not raw:
        return None
    cleaned = re.sub(r"^```(?:json)?\s*", "", raw.strip(), flags=re.I)
    cleaned = re.sub(r"\s*```$", "", cleaned)
    try:
        obj = json.loads(cleaned)
        return obj if isinstance(obj, dict) else None
    except Exception:
        m = re.search(r"\{[\s\S]*\}", cleaned)
        if m:
            try:
                obj = json.loads(m.group(0))
                return obj if isinstance(obj, dict) else None
            except Exception:
                return None
    return None


# -------------------- Step 1: Universal Page Extraction --------------------

def _is_pil_blank(pil_img: Image.Image) -> bool:
    """Conservative pure-Pillow blank page detector (inner 88% crop)."""
    gray = pil_img.convert("L")
    w, h = gray.size
    if w > 40 and h > 40:
        gray = gray.crop((int(w * 0.06), int(h * 0.06), int(w * 0.94), int(h * 0.94)))
    stat = ImageStat.Stat(gray)
    if stat.stddev and stat.stddev[0] < 4.5:
        return True
    # Check dark ink pixel fraction (< 170)
    hist = gray.histogram()
    total = sum(hist) or 1
    dark = sum(hist[:170])
    return (dark / total) < 0.002


def extract_bundle_pages(file_entries: Sequence[Dict[str, str]]) -> List[ExtractedPage]:
    """
    Extract text, hashes, and lightweight thumbnails/dhash from mixed PDFs & images.
    file_entries: [{"path": "/tmp/...", "filename": "Plaint.pdf"}, ...]
    """
    all_pages: List[ExtractedPage] = []
    for f_idx, entry in enumerate(file_entries):
        path = entry["path"]
        fname = os.path.basename(entry.get("filename") or os.path.basename(path))
        ext = os.path.splitext(fname)[1].lower()
        file_id = f"f{f_idx + 1}"
        try:
            fsize = int(os.path.getsize(path))
        except OSError:
            fsize = 0

        if ext == ".pdf":
            doc = fitz.open(path)
            try:
                if doc.is_encrypted and not doc.authenticate(""):
                    raise ValueError(f"Encrypted PDF cannot be processed: {fname}")
                for p_idx in range(len(doc)):
                    page = doc[p_idx]
                    rect = page.rect
                    text = (page.get_text("text") or "").strip()
                    has_images = bool(page.get_images(full=False))
                    # Short digital continuation pages (e.g. "it is forwarded.\n2/2") with no embedded images are NOT scans
                    is_scanned = (len(text) < SCANNED_TEXT_THRESHOLD and has_images) or (len(text) < 10)
                    dhash_val: Optional[int] = None
                    thumb_bytes: Optional[bytes] = None
                    idx_rows: List[Dict[str, Any]] = []
                    is_blank = False
                    has_ocr_text = not is_scanned
                    rot_deg = int((page.rotation or 0) % 360)

                    if is_scanned:
                        scale = min(1.5, max(0.35, THUMB_WIDTH_PX / max(1.0, rect.width)))
                        pix = page.get_pixmap(matrix=fitz.Matrix(scale, scale), alpha=False)
                        pil_img = Image.frombytes("RGB", [pix.width, pix.height], pix.samples)
                        dhash_val = compute_dhash(pil_img)
                        thumb_bytes = _image_to_jpeg_bytes(pil_img)
                        is_blank = _is_pil_blank(pil_img)
                        ocr_txt = _try_ocr_snippet(pil_img) if not is_blank else ""
                        if ocr_txt and len(ocr_txt.strip()) > len(text.strip()):
                            text = ocr_txt
                            has_ocr_text = len(text.strip()) >= SCANNED_TEXT_THRESHOLD
                    else:
                        if is_index_page(text, fname):
                            idx_rows = parse_index_rows_from_pdf_page(page)

                    all_pages.append(
                        ExtractedPage(
                            page_uid=f"{file_id}_p{p_idx + 1}",
                            file_id=file_id,
                            source_path=path,
                            source_name=fname,
                            source_page_index=p_idx,
                            is_pdf=True,
                            width_pt=float(rect.width or A4_WIDTH_PT),
                            height_pt=float(rect.height or A4_HEIGHT_PT),
                            text=text,
                            text_hash=_compute_text_hash(text),
                            is_scanned=is_scanned,
                            dhash=dhash_val,
                            thumb_jpeg=thumb_bytes,
                            extracted_index_rows=idx_rows,
                            source_size_bytes=fsize,
                            rotation_deg=rot_deg,
                            is_blank=is_blank,
                            has_ocr_text=has_ocr_text,
                        )
                    )
            finally:
                doc.close()
        elif ext in (".jpg", ".jpeg", ".png", ".webp"):
            with Image.open(path) as im:
                norm_im = ImageOps.exif_transpose(im).convert("RGB")
                iw, ih = norm_im.size
                dhash_val = compute_dhash(norm_im)
                thumb_bytes = _image_to_jpeg_bytes(norm_im)
                is_blank = _is_pil_blank(norm_im)
                ocr_txt = _try_ocr_snippet(norm_im) if not is_blank else ""
            all_pages.append(
                ExtractedPage(
                    page_uid=f"{file_id}_p1",
                    file_id=file_id,
                    source_path=path,
                    source_name=fname,
                    source_page_index=0,
                    is_pdf=False,
                    width_pt=float(A4_HEIGHT_PT if iw > ih * 1.15 else A4_WIDTH_PT),
                    height_pt=float(A4_WIDTH_PT if iw > ih * 1.15 else A4_HEIGHT_PT),
                    text=ocr_txt,
                    text_hash=_compute_text_hash(ocr_txt),
                    is_scanned=True,
                    dhash=dhash_val,
                    thumb_jpeg=thumb_bytes,
                    source_size_bytes=fsize,
                    rotation_deg=0,
                    is_blank=is_blank,
                    has_ocr_text=len(ocr_txt.strip()) >= SCANNED_TEXT_THRESHOLD,
                )
            )
    return all_pages


# -------------------- Step 2: Rule Classifier + Batched Gemini Classifier --------------------

def classify_text_role(text: str, filename: str = "") -> Tuple[str, float]:
    """
    Deterministic, heading-anchored Indian legal role classifier (zero case-specific rules).
    Avoids false splits caused by incidental words (e.g. 'authorization', 'speed post')
    appearing mid-body inside a pleading paragraph or 'LIST OF ENCLOSURES'.
    """
    raw = text or ""
    title_zone = raw[:280]
    title_l = title_zone.lower()
    head_l = raw[:1200].lower()
    fname_l = os.path.basename(filename or "").lower()
    # For very short pages (slips/receipts/maps), whole text is effectively the heading
    is_short = len(raw.strip()) < 520
    zone_l = head_l if is_short else title_l
    combined_zone = f"{fname_l}\n{zone_l}"

    # 1. CORE COURT PLEADINGS (NEVER classified or stamped as Annexures!)
    # 1a. INDEX
    if is_index_page(raw, filename):
        return "INDEX", 0.96

    # 1b. COURT FEE / STAMP
    if any(k in combined_zone for k in ("e-court fee", "court fee receipt", "court fee", "shcil", "treasury challan", "e-stamp", "stamp duty", "judicial stamp", "non-judicial stamp", "filing fee receipt", "court_fee", "courtfee")):
        return "COURT_FEE_STAMP", 0.90

    # 1c. FILING MEMO / CHECKLIST
    if any(k in combined_zone for k in ("filing memo", "memo of filing", "opening sheet", "check list", "checklist", "registry proforma", "scrutiny sheet", "e-filing acknowledgment")):
        return "FILING_MEMO", 0.88

    # 1d. URGENCY APPLICATION
    if any(k in combined_zone for k in ("urgent application", "urgency application", "urgent hearing", "early hearing application", "listing application", "mentioning memo")):
        return "URGENCY_APPLICATION", 0.90

    # 1e. LIST OF DATES / SYNOPSIS
    if any(k in combined_zone for k in ("list of dates", "dates and events", "synopsis and list of dates", "synopsis", "chronology of events")):
        return "LIST_OF_DATES_SYNOPSIS", 0.90

    # 1f. MEMO OF PARTIES
    if any(k in combined_zone for k in ("memo of parties", "memorandum of parties", "array of parties")):
        return "MEMO_OF_PARTIES", 0.92

    # 1g. PROCESS FEE
    if any(k in combined_zone for k in ("process fee", "process_fee", "pf form", "talbana", "summons copy")):
        return "PROCESS_FEE", 0.90

    # 1g2. PROOF OF ADVANCE SERVICE (formal filing proof — distinct from annexure Speed Post receipts)
    if any(k in combined_zone for k in ("advance service proof", "proof of advance service", "email service proof", "affidavit of advance service", "certificate of service")):
        return "PROOF_OF_SERVICE", 0.90

    # 1h. AUTHORIZATION (Vakalatnama / PoA / Letter of Authorization / Board Resolution — heading/standalone title only)
    if re.search(r"(?:^|\n)\s*(?:vakalatnama|memo\s+of\s+appearance|power\s+of\s+attorney|letter\s+of\s+authori[sz]ation|board\s+resolution|authority\s+letter)\b", zone_l) or any(k in fname_l for k in ("vakalat", "power_of_attorney", "authorization", "authorisation", "authority_letter", "board_resolution")):
        return "AUTHORIZATION", 0.92

    # 1i. VERIFICATION / SUPPORTING AFFIDAVIT / STATEMENT OF TRUTH / INCOME & ASSETS / EVIDENCE AFFIDAVIT
    is_aff_heading = bool(re.search(r"(?:^|\n)\s*(?:supporting\s+|service\s+|evidence\s+|income\s+and\s+assets\s+)?affidavit\b|(?:^|\n)\s*verification\b|statement\s+of\s+truth\b|pre\-summoning\s+evidence", zone_l))
    if is_aff_heading or ("solemnly affirm" in head_l and len(raw) < 2200 and "plaint" not in fname_l and "petition" not in fname_l and "complaint" not in fname_l) or any(k in fname_l for k in ("affidavit", "verification", "statement_of_truth")):
        return "VERIFICATION_OR_AFFIDAVIT", 0.88

    # 1i2. INTERIM APPLICATION (Stay / Order 39 R1&2 / Condonation / Exemption / Misc I.A.)
    if re.search(r"(?:^|\n)\s*(?:stay\s+application|application\s+for\s+stay|exemption\s+application|condonation\s+of\s+delay|interlocutory\s+application|miscellaneous\s+application|i\.?a\.?\s+no\.?\s*\d|application\s+under\s+order\s+39|order\s+xxxix)\b", zone_l) or any(k in fname_l for k in ("stay_app", "order39", "injunction", "condonation", "exemption", "interim_app")):
        return "INTERIM_APPLICATION", 0.88

    # 1i3. LIST OF DOCUMENTS / LIST OF WITNESSES
    if re.search(r"(?:^|\n)\s*(?:list\s+of\s+documents|list\s+of\s+relied\s+upon\s+documents|list\s+of\s+witnesses|order\s+vii\s+rule\s+14)\b", zone_l) or any(k in fname_l for k in ("list_of_documents", "list_of_witnesses")):
        return "LIST_OF_DOCUMENTS", 0.89

    # 1j. Portal / supporting documentary records BEFORE MAIN_PLEADING so "Complaint Code:" never triggers "plaint"!
    if re.search(r"^\s*(?:action\s+history|online\s+rti|rti\s+online|complaint\s+code|grievance\s+(?:no|code|id)|details\s+of\s+application\s+status|date\s*/\s*time\s*:|measure\b|home\s*$)", title_l, re.M):
        return "ANNEXURE", 0.82

    # 2. MAIN PLEADING (check top heading / formal salutation BEFORE generic annexure cues so
    #    paragraphs referencing "Annexure P-1 enclosed herewith" never misclassify the Petition!)
    pleading_re = re.compile(
        r"\b(?:plaint|writ\s+petition|special\s+leave\s+petition|slp\s*\(|civil\s+suit|suit\s+for|"
        r"consumer\s+complaint|formal\s+complaint|complaint\s+(?:under\s+section|u/s)|"
        r"cheque\s+bounce\s+complaint|divorce\s+petition|maintenance\s+petition|dv\s+petition|"
        r"domestic\s+violence|statement\s+of\s+claim|claim\s+statement|criminal\s+appeal|"
        r"civil\s+appeal|revision\s+petition|bail\s+application|anticipatory\s+bail|regular\s+bail|"
        r"written\s+statement|rejoinder|replication|counter\s+affidavit|"
        r"original\s+application|memorandum\s+of\s+appeal|petition\s+under\s+article|"
        r"application\s+under\s+section|public\s+grievances\s+commission)\b",
        re.I,
    )
    if pleading_re.search(title_zone) or (re.search(r"^\s*to\s*,", title_l) and any(k in head_l for k in ("hon'ble", "subject:", "prayer", "relief sought", "complaint"))) or re.search(r"(?<![a-z])(?:plaint|petition|writ|bail|suit|slp|written_statement|rejoinder|replication)(?![a-z])", fname_l):
        # Guard: if top 120 chars explicitly start with "ANNEXURE X", it is an attached copy of an order/pleading
        if not re.match(r"^\s*annex(?:ure)?[\s\.\-:]*[a-z0-9\-]+", title_l, re.I):
            return "MAIN_PLEADING", 0.86

    # 3. SUPPORTING ANNEXURES (proof/evidence — ALWAYS classified as ANNEXURE when attached)
    # 3a. Explicit ANNEXURE / "enclosed herewith" marker in heading zone or filename
    if _ANNEXURE_RE.search(title_zone) or _ANNEXURE_RE.search(fname_l) or "enclosed herewith" in zone_l or "attached herewith" in zone_l:
        return "ANNEXURE", 0.88

    # 3b. Delegate universal evidence detection directly to DOCUMENT_CATALOG (single source of truth)
    for cat_entry in DOCUMENT_CATALOG.values():
        if not cat_entry.get("is_annexure"):
            continue
        if any(k in combined_zone for k in cat_entry["keywords"]):
            return "ANNEXURE", 0.80
        f_kws = cat_entry.get("fname_keywords") or ()
        if f_kws and re.search(
            r"(?<![a-z0-9])(?:" + "|".join(re.escape(t) for t in f_kws) + r")(?![a-z0-9])",
            fname_l,
        ):
            return "ANNEXURE", 0.78

    if "enclosed herewith" in combined_zone or "exhibit" in combined_zone:
        return "ANNEXURE", 0.76

    if "hon'ble" in title_l and ("petitioner" in head_l or "plaintiff" in head_l or "complainant" in head_l):
        return "MAIN_PLEADING", 0.65

    return "MISC_UNCLASSIFIED", 0.45


def _detect_doc_subtype(pg: ExtractedPage) -> str:
    """
    Distinguish document layout/format so distinct evidence documents sharing a
    Complaint/Grievance/ARN number are NEVER merged into one Annexure.
    Never mislabel running pleading paragraphs ("4. That on ... Grievance No.") as portal trackers!
    """
    if pg.is_scanned:
        return "scanned_slip"
    raw = pg.text or ""
    head = raw[:450].lower()
    first_line = next((ln.strip().lower() for ln in raw.splitlines() if ln.strip()), "")
    is_numbered_para = bool(re.match(r"^(?:\d{1,2}\.|\([a-z0-9]{1,3}\)|that\s+)", first_line))
    if not is_numbered_para:
        if any(k in head for k in (
            "complaint code", "complainttracker", "grievance portal", "action history of",
            "online rti", "rti online", "details of application status", "track application status",
            "date/time:", "view action history", "print rti application",
        )) or re.match(r"^\s*grievance\s+(?:no|code|id)\b", first_line):
            return "portal_tracker"
        # Do NOT tag a Main Pleading ("To, / The Hon'ble...") as an official_letter attachment
        is_pleading_start = bool(re.match(r"^\s*(?:to\s*,|before\s+the\s+hon'?ble|in\s+the\s+(?:court|high\s+court|supreme\s+court))", head))
        if not is_pleading_start and re.search(
            r"\b(?:office\s+of\s+the|govt\.?\s+of|government\s+of|ministry\s+of|"
            r"department\s+of|directorate|memo\s+no\.?|/atr/|action\s+taken\s+report|"
            r"letter\s+no\.?|dt\.\s*\-?\s*\d{1,2}[./\-]\d{1,2}[./\-]\d{2,4})\b",
            head,
        ):
            return "official_letter"
        if any(k in head[:220] for k in ("measure", "distance", "site plan")):
            return "map_diagram"
    return "generic"


def _extract_page_fraction(text: str) -> Optional[Tuple[int, int]]:
    """Detect explicit page continuation markers like '1/2', '2/2', 'Page 1 of 3'."""
    tail = (text or "")[-220:]
    m = re.search(r"\b(?:page\s*)?(\d{1,2})\s*(?:/|of)\s*(\d{1,2})\b", tail, re.I)
    if not m:
        return None
    cur, tot = int(m.group(1)), int(m.group(2))
    if 1 <= cur <= tot <= 40:
        return cur, tot
    return None


def _is_continuation_page(pg: ExtractedPage, prev_pg: ExtractedPage) -> bool:
    """
    Strictly allow multi-page continuations of the EXACT same document (e.g. 1/2 -> 2/2
    portal printout or mid-sentence digital continuation). NEVER glue scanned/handwritten
    slips or official letterhead letters onto a different preceding document!
    """
    if pg.is_scanned or prev_pg.is_scanned:
        return False
    prev_sub = _detect_doc_subtype(prev_pg)
    curr_sub = _detect_doc_subtype(pg)

    # Explicit sequential page fraction check (e.g. 1/2 followed by 2/2 of the same printout)
    prev_frac = _extract_page_fraction(prev_pg.text)
    curr_frac = _extract_page_fraction(pg.text)
    if prev_frac and curr_frac and curr_frac[1] == prev_frac[1] and curr_frac[0] == prev_frac[0] + 1:
        # Still guard against unrelated letterhead jumping in
        if curr_sub == prev_sub or curr_sub == "generic":
            return True

    first_nonempty = next((ln.strip() for ln in (pg.text or "").splitlines() if ln.strip()), "")
    if not first_nonempty:
        return False
    # Never glue a distinctly different document format/letterhead onto the previous doc
    if curr_sub != prev_sub and curr_sub != "generic":
        return False
    # Mid-sentence continuation or numbered sub-clause continuing a preceding digital document
    if first_nonempty[0].islower():
        return True
    if re.match(r"^\([a-z0-9]{1,3}\)\s+", first_nonempty):
        return True
    if re.match(r"^\d{1,2}\.\s*(?:$|[A-Z])", first_nonempty) and len(prev_pg.text or "") > 400 and (curr_sub == prev_sub or curr_sub == "generic"):
        return True
    return False


def _segment_pages_into_groups(pages: List[ExtractedPage]) -> List[DocumentGroup]:
    """
    Keep pages of the same document together while universally splitting distinct
    documents inside a single merged PDF:
      - Always isolates any INDEX page as its own standalone INDEX group.
      - Never glues scanned/handwritten slips to digital pages or to OTHER distinct slips.
      - Splits on document format changes (portal tracker vs official letter vs map vs slip),
        fresh letterhead/portal headers, heading-anchored role shifts, or new header IDs.
    """
    strong_split_roles = set(CORE_PLEADING_ROLES) - {"MAIN_PLEADING"}
    groups: List[DocumentGroup] = []
    cur_group: Optional[DocumentGroup] = None
    g_seq = 0
    prev_header_tokens: set[str] = set()

    for pg in pages:
        role, conf = classify_text_role(pg.text, pg.source_name)
        annex_lbl = _extract_annexure_label(pg.text, pg.source_name)
        curr_header_tokens = _extract_record_tokens(pg.text, limit_chars=260)
        is_idx = (role == "INDEX") or is_index_page(pg.text, pg.source_name)
        if is_idx:
            role, conf = "INDEX", 0.96

        start_new = False
        if cur_group is None:
            start_new = True
        elif pg.file_id != cur_group.pages[-1].file_id:
            start_new = True
        elif is_idx or cur_group.role == "INDEX":
            # FORCED standalone INDEX split even inside a single merged PDF!
            start_new = True
        elif pg.is_scanned or cur_group.pages[-1].is_scanned:
            # Every scanned / handwritten slip is its own separate Annexure (unless exact dup flagged by detect_duplicates)
            start_new = True
        elif not _is_continuation_page(pg, cur_group.pages[-1]):
            top_lines = [ln.strip() for ln in (pg.text or "").splitlines() if ln.strip()][:2]
            first_line = top_lines[0] if top_lines else ""
            top_two = "\n".join(top_lines)
            curr_sub = _detect_doc_subtype(pg)
            prev_sub = _detect_doc_subtype(cur_group.pages[-1])
            if role in strong_split_roles and role != cur_group.role and conf >= 0.88:
                start_new = True
            elif re.match(r"^(?:handwritten\s+|field\s+)?(?:endorsement|inspection\s+slip|note\s+sheet)\b", first_line, re.I):
                # Distinct endorsement / inspection slips sharing a Complaint ID always stay separate Annexures
                start_new = True
            elif curr_sub != prev_sub and not (curr_sub == "generic" and prev_sub == "generic"):
                # Split when format changes (e.g. Portal Tracker vs Official ATR Letter vs Map)
                start_new = True
            elif annex_lbl and cur_group.annexure_label and annex_lbl.lower() != cur_group.annexure_label.lower():
                start_new = True
            elif _PORTAL_HEADER_RE.match(first_line) or (len(top_lines) >= 2 and _LETTERHEAD_RE.search(top_two)):
                # Fresh letterhead / portal header / "To," pleading start
                start_new = True
            elif curr_header_tokens and prev_header_tokens and curr_header_tokens.isdisjoint(prev_header_tokens):
                # Distinct primary record ID in header zone (e.g. Complaint 13199 vs 13388, RTI/R vs RTI/A)
                start_new = True

        if start_new:
            g_seq += 1
            iso, disp = _extract_first_date(pg.text)
            ids = _extract_generic_ids(pg.text, pg.source_name)
            title = _first_meaningful_heading(pg.text, pg.source_name)
            if role == "INDEX":
                title = "Index"
                annex_lbl = ""
                ids = []
            elif role == "MEMO_OF_PARTIES":
                title = "Memo of Parties"
            elif role == "AUTHORIZATION" and "vakalat" in (pg.text + pg.source_name).lower():
                title = "Vakalatnama"
            elif role == "VERIFICATION_OR_AFFIDAVIT" and title.lower().startswith("in the"):
                title = "Supporting Affidavit"
            cur_group = DocumentGroup(
                group_id=f"grp_{g_seq}",
                role=role,
                title=title,
                annexure_label=annex_lbl,
                date_iso=iso,
                date_display=disp,
                group_key=ids[0] if ids else "",
                pages=[pg],
                source_names=[pg.source_name],
                detected_ids=ids,
                confidence=conf,
                subtype=detect_document_subtype_key(pg.text, pg.source_name),
            )
            groups.append(cur_group)
            prev_header_tokens = curr_header_tokens
        else:
            cur_group.pages.append(pg)
            if pg.source_name not in cur_group.source_names:
                cur_group.source_names.append(pg.source_name)
            if not cur_group.date_iso:
                iso, disp = _extract_first_date(pg.text)
                if iso:
                    cur_group.date_iso, cur_group.date_display = iso, disp
            if not cur_group.annexure_label and annex_lbl:
                cur_group.annexure_label = annex_lbl
            for did in _extract_generic_ids(pg.text, pg.source_name):
                if did not in cur_group.detected_ids:
                    cur_group.detected_ids.append(did)
            if not cur_group.group_key and cur_group.detected_ids:
                cur_group.group_key = cur_group.detected_ids[0]
            if curr_header_tokens:
                prev_header_tokens = prev_header_tokens | curr_header_tokens

    # Merge separate ANNEXURE groups ONLY in Mode B when they share an identical strong document ID,
    # the exact same document format/subtype, AND (for generic docs) the same document heading
    # so a Custody Certificate / Legal Notice citing an FIR or Invoice No. NEVER merges into it!
    merged: List[DocumentGroup] = []
    key_to_group: Dict[Tuple[str, str, str], DocumentGroup] = {}
    has_any_index = any(g.role == "INDEX" for g in groups)
    for g in groups:
        sub = _detect_doc_subtype(g.pages[0]) if g.pages else "generic"
        if not has_any_index and g.role == "ANNEXURE" and g.group_key and not g.annexure_label and sub != "scanned_slip":
            title_sig = "" if sub == "portal_tracker" else re.sub(r"[^a-z0-9]+", " ", (g.title or "").lower()).strip()[:48]
            mk = (g.group_key, sub, title_sig)
            existing = key_to_group.get(mk)
            if existing is not None:
                existing.pages.extend(g.pages)
                for sn in g.source_names:
                    if sn not in existing.source_names:
                        existing.source_names.append(sn)
                if not existing.date_iso and g.date_iso:
                    existing.date_iso, existing.date_display = g.date_iso, g.date_display
                continue
            key_to_group[mk] = g
        merged.append(g)
    return merged


# -------------------- Step 3: Exact & Near-Duplicate Detection --------------------

def detect_duplicates(groups: List[DocumentGroup]) -> List[Dict[str, str]]:
    """
    Detect exact text SHA-256 duplicates and perceptual dhash near-duplicates across the bundle.
    Marks subsequent occurrences on ExtractedPage; returns audit warnings list.
    """
    seen_text_hashes: Dict[str, str] = {}
    seen_dhashes: List[Tuple[int, str]] = []
    warnings: List[Dict[str, str]] = []

    for g in groups:
        for pg in g.pages:
            ref_label = f"{pg.source_name} (p.{pg.source_page_index + 1})"
            if pg.text_hash and pg.text_hash in seen_text_hashes:
                pg.is_duplicate = True
                pg.duplicate_of = seen_text_hashes[pg.text_hash]
                pg.duplicate_reason = "exact_text"
                warnings.append({
                    "code": "DUPLICATE_PAGE",
                    "severity": "warning",
                    "page_uid": pg.page_uid,
                    "source_name": pg.source_name,
                    "source_page": pg.source_page_index + 1,
                    "message": f"Duplicate page detected: {ref_label} matches {pg.duplicate_of} (exact text).",
                })
                continue
            if pg.dhash is not None:
                matched_ref = None
                for prev_hash, prev_ref in seen_dhashes:
                    if hamming_distance(pg.dhash, prev_hash) <= DHASH_MAX_HAMMING:
                        matched_ref = prev_ref
                        break
                if matched_ref:
                    pg.is_duplicate = True
                    pg.duplicate_of = matched_ref
                    pg.duplicate_reason = "perceptual_image"
                    warnings.append({
                        "code": "DUPLICATE_PAGE",
                        "severity": "warning",
                        "page_uid": pg.page_uid,
                        "source_name": pg.source_name,
                        "source_page": pg.source_page_index + 1,
                        "message": f"Near-duplicate scan detected: {ref_label} matches {matched_ref}.",
                    })
                    continue
                seen_dhashes.append((pg.dhash, ref_label))

            if pg.text_hash:
                seen_text_hashes[pg.text_hash] = ref_label

    return warnings


# -------------------- Batched Gemini Classification (Strict JSON, Zero-PII) --------------------

def _classify_with_gemini_batch(groups: List[DocumentGroup]) -> Tuple[bool, Dict[str, Any]]:
    """
    Single batched Gemini call classifying all logical groups + extracting case metadata.
    Never logs raw document text or PII. Falls back silently on timeout/error.
    """
    client = _get_gemini_client()
    if client is None or not groups:
        return False, {}

    valid_roles_str = ", ".join(LEGAL_ROLES)
    contents: List[Any] = [
        "You are an expert Indian Court Registry Clerk (Munshi).\n"
        "Classify EVERY document group below into one universal Indian legal role:\n"
        f"{valid_roles_str}\n\n"
        "Return STRICT JSON ONLY (no markdown, no prose):\n"
        "{\n"
        '  "court_name": "Court / Tribunal Name if visible else empty string",\n'
        '  "case_title": "Short Party v. Party title if visible else empty string",\n'
        '  "groups": [\n'
        '    {"group_id": "grp_1", "role": "MAIN_PLEADING", "title": "Short descriptive title", '
        '"annexure_label": "Annexure P-1 or empty", "date": "YYYY-MM-DD or empty", "group_key": "FIR/RTI/ARN/Case ID or empty"}\n'
        "  ],\n"
        '  "index_rows": [{"s_no": "1", "particulars": "Row description", "annexure": "Annexure label or empty"}]\n'
        "}\n"
        "Notes:\n"
        "- Fill index_rows ONLY if an INDEX group is present and lists filing rows.\n"
        "- For ANNEXURE groups, provide a crisp human-readable title (e.g. 'Sale Deed', 'Legal Notice', 'Speed Post Receipt').\n"
        "- For handwritten/scanned slips, carefully inspect the image for ANY Complaint/Grievance/FIR/RTI/ARN/UTR/Receipt/Case ID, transcribe it with NO spaces inside digits into group_key AND include it in title. If NO ID is visible, leave group_key empty.\n"
        "- Never invent missing details.\n"
    ]

    thumbs_attached = 0
    for g in groups:
        first_pg = g.pages[0]
        snippet = "\n".join(p.text[:500] for p in g.pages[:2] if p.text).strip()[:700]
        contents.append(
            f"\nGROUP {g.group_id} | files={g.source_names} | pages={len(g.pages)} | "
            f"rule_hint={g.role} | annex_hint={g.annexure_label} | ids={g.detected_ids[:3]}\n"
            f"TEXT_EXCERPT:\n{snippet or '[SCANNED IMAGE PAGE]'}"
        )
        if first_pg.is_scanned and first_pg.thumb_jpeg and thumbs_attached < MAX_AI_THUMBS:
            contents.append(types.Part.from_bytes(data=first_pg.thumb_jpeg, mime_type="image/jpeg"))
            thumbs_attached += 1

    try:
        response, used_model = generate_content_with_fallback(
            client,
            contents=contents,
            config=types.GenerateContentConfig(temperature=0.05, response_mime_type="application/json"),
        )
        parsed = _extract_json(response.text or "")
        if not parsed:
            return False, {}
        logger.info(json.dumps({"event": "legal_sorter_ai_ok", "groups": len(groups), "model": used_model}))
        return True, parsed
    except Exception as exc:
        logger.warning(json.dumps({"event": "legal_sorter_ai_fallback", "error": exc.__class__.__name__}))
        return False, {}


def _extract_case_header_heuristic(groups: List[DocumentGroup]) -> Tuple[str, str]:
    court_name = ""
    case_title = ""
    ordered = sorted(groups, key=lambda g: (0 if g.role == "MAIN_PLEADING" else 1))
    for g in ordered[:4]:
        txt = "\n".join(p.text[:1500] for p in g.pages[:2])
        if not court_name:
            for line in txt.splitlines()[:12]:
                clean = " ".join(line.split()).strip()
                low = clean.lower()
                if any(k in low for k in ("before the hon'ble", "in the court of", "in the high court", "in the supreme court", "nclt", "commission", "tribunal")):
                    court_name = re.sub(r"^(?:before the hon'ble|in the)\s+", "", clean, flags=re.I).strip(" ,:.")
                    break
        if not case_title:
            m = re.search(r"([A-Za-z][A-Za-z0-9\s.,&'()\-]{2,45}\s+(?:v\.?|vs\.?|versus)\s+[A-Za-z][A-Za-z0-9\s.,&'()\-]{2,45})", txt, re.I)
            if m:
                case_title = " ".join(m.group(1).split()).strip(" .,:")
        if court_name and case_title:
            break
    return court_name[:120], case_title[:120]


# -------------------- Smart Content-Based Filename & Filing Metadata --------------------

_INVALID_FILENAME_CHARS_RE = re.compile(r'[\\/:*?"<>|\x00-\x1f]+')
_DOC_TYPE_PATTERNS: Tuple[Tuple[str, str], ...] = (
    (r"\bleave\s+and\s+license\s+agreement\b", "Leave and License Agreement"),
    (r"\bgeneral\s+power\s+of\s+attorney\b|\bg\.?p\.?a\.?\b", "GPA"),
    (r"\bspecial\s+power\s+of\s+attorney\b|\bs\.?p\.?a\.?\b", "SPA"),
    (r"\bindemnity\s+bond\b", "Indemnity Bond"),
    (r"\bagreement\s+to\s+sell\b", "Agreement to Sell"),
    (r"\brent\s+agreement\b|\btenancy\s+agreement\b", "Rent Agreement"),
    (r"\blease\s+deed\b", "Lease Deed"),
    (r"\bsale\s+deed\b", "Sale Deed"),
    (r"\bgift\s+deed\b", "Gift Deed"),
    (r"\blegal\s+notice\b|\bdemand\s+notice\b", "Legal Notice"),
    (r"\banticipatory\s+bail\b|\bbail\s+application\b", "Bail Application"),
    (r"\bletter\s+of\s+authori[sz]ation\b", "Letter of Authorization"),
    (r"\bvakalatnama\b", "Vakalatnama"),
    (r"\bpower\s+of\s+attorney\b", "Power of Attorney"),
    (r"\b(?:supporting\s+)?affidavit\b", "Affidavit"),
    (r"\blast\s+will\b|\bwill\s+and\s+testament\b", "Will"),
)


def sanitize_pdf_filename(name: str, fallback: str = "sorted_court_filing.pdf") -> str:
    """Sanitize a suggested PDF filename: strip invalid chars, replace v/s with vs, cap at 80 chars, ensure .pdf."""
    base = str(name or "").strip()
    base = re.sub(r"\.pdf$", "", base, flags=re.I)
    base = re.sub(r"\bv\s*/\s*s\.?\b", "vs", base, flags=re.I)
    base = re.sub(r"\bversus\b", "vs", base, flags=re.I)
    base = base.replace("..", " ")
    base = _INVALID_FILENAME_CHARS_RE.sub(" ", base)
    base = " ".join(base.split()).strip(" .,-_")
    if len(base) < 3:
        return fallback
    max_stem = 76  # + ".pdf" = 80 chars max
    if len(base) > max_stem:
        cut = base[:max_stem].rsplit(" ", 1)[0].strip(" .,-_")
        base = cut if len(cut) >= 12 else base[:max_stem].strip(" .,-_")
    return f"{base}.pdf"


def _clean_party_name(raw: str, max_len: int = 34) -> str:
    """Strip legal boilerplate (Through Counsel, S/o, D/o, W/o, R/o, addresses, role tags) from a party name."""
    s = " ".join(str(raw or "").split()).strip()
    if not s:
        return ""
    # Remove leading role labels / list markers
    s = re.sub(
        r"^(?:\d+[\.\)]\s*|\([a-z0-9]+\)\s*)?"
        r"(?:petitioners?|plaintiffs?|complainants?|appellants?|applicants?|"
        r"respondents?|defendants?|accused|non[\-\s]?applicants?|opposite\s+part(?:y|ies)|"
        r"deponent|executant|between|through)\s*[:\-]?\s*",
        "",
        s,
        flags=re.I,
    )
    # Cut boilerplate tails starting at kinship/address/representation markers
    s = re.split(
        r"(?:,|\s)(?:\bthrough\b|\bs\s*/\s*o\b|\bd\s*/\s*o\b|\bw\s*/\s*o\b|\bc\s*/\s*o\b|\br\s*/\s*o\b|"
        r"\baged\b|\bresiding\s+at\b|\baddress\s*:|\bson\s+of\b|\bdaughter\s+of\b|\bwife\s+of\b|"
        r"\.\.\.+|\(\s*(?:petitioner|plaintiff|complainant|appellant|applicant|respondent|defendant|accused|op)\s*\))",
        s,
        maxsplit=1,
        flags=re.I,
    )[0]
    # Remove trailing role words left behind
    s = re.sub(
        r"\s+(?:petitioners?|plaintiffs?|complainants?|appellants?|applicants?|"
        r"respondents?|defendants?|accused|non[\-\s]?applicants?|opposite\s+part(?:y|ies))\s*$",
        "",
        s,
        flags=re.I,
    )
    # Strip honorifics cleanly while keeping M/s readable as Ms
    s = re.sub(r"\bm\s*/\s*s\.?\s*", "", s, flags=re.I)
    s = re.sub(r"^(?:shri|smt\.?|mr\.?|mrs\.?|ms\.?|dr\.?|kumari|miss)\s+", "", s, flags=re.I)
    s = re.sub(r"\bv\s*/\s*s\.?\b", "vs", s, flags=re.I)
    s = _INVALID_FILENAME_CHARS_RE.sub(" ", s)
    s = " ".join(s.split()).strip(" .,-_&;:")
    if len(s) < 2 or s.lower() in {"the", "and", "hon'ble", "court", "commission", "member", "chairman", "state of"}:
        return ""
    if len(s) > max_len:
        cut = s[:max_len].rsplit(" ", 1)[0].strip(" .,-_")
        s = cut if len(cut) >= 6 else s[:max_len].strip(" .,-_")
    return s


def _extract_two_parties(text: str, case_title: str = "") -> Tuple[str, str]:
    """Extract (first_party, second_party) from case title or first 1-3 body pages."""
    sources = []
    if case_title:
        sources.append(case_title)
    sources.append(text[:3500])

    # A. Inline "Party A v. / vs. / v/s / versus Party B"
    inline_re = re.compile(
        r"([A-Z][A-Za-z0-9.\s&'()\-]{2,65}?)\s+(?:versus|v\s*/\s*s\.?|vs\.?|v\.)\s+([A-Z][A-Za-z0-9.\s&'()\-]{2,65})",
        re.M,
    )
    for src in sources:
        for m in inline_re.finditer(src):
            left = _clean_party_name(m.group(1).splitlines()[-1])
            right = _clean_party_name(m.group(2).splitlines()[0])
            if left and right and left.lower() != right.lower():
                return left, right

    # B. Vertical "Versus / Vs." block in Indian pleadings
    lines = [" ".join(ln.split()).strip() for ln in (text[:3500] or "").splitlines() if ln.strip()]
    for i, ln in enumerate(lines):
        if re.fullmatch(r"(?:versus|vs\.?|v\s*/\s*s\.?|v\.)", ln, flags=re.I) and i > 0 and i + 1 < len(lines):
            # Look slightly upward / downward skipping pure role/dots lines
            up = ""
            for j in range(i - 1, max(-1, i - 4), -1):
                cand = _clean_party_name(lines[j])
                if cand and not re.search(r"^(?:in the|before the|suit|petition|writ|case|no\.)", cand, re.I):
                    up = cand
                    break
            dn = ""
            for j in range(i + 1, min(len(lines), i + 4)):
                cand = _clean_party_name(lines[j])
                if cand:
                    dn = cand
                    break
            if up and dn and up.lower() != dn.lower():
                return up, dn

    # C. Explicit role-label pairs (Petitioner/Plaintiff/Complainant/Appellant/Applicant vs Respondent/Defendant/Accused)
    p1_m = re.search(
        r"(?:^|\n)\s*(?:petitioner|plaintiff|complainant|appellant|applicant)\s*(?:name)?\s*[:\-]\s*([^\n]{2,90})",
        text[:3500],
        re.I,
    )
    p2_m = re.search(
        r"(?:^|\n)\s*(?:respondent|defendant|accused|non[\-\s]?applicant|opposite\s+party)\s*(?:name)?\s*[:\-]\s*([^\n]{2,90})",
        text[:3500],
        re.I,
    )
    if p1_m and p2_m:
        p1 = _clean_party_name(p1_m.group(1))
        p2 = _clean_party_name(p2_m.group(1))
        if p1 and p2:
            return p1, p2

    # Also capture "Complainant: X" or "I, X, S/o..." paired with an addressed authority/department in PGC/commission complaints
    if not p1_m:
        p1_alt = re.search(
            r"\bI,\s*([A-Z][A-Za-z.\s]{2,45}?)(?:,|\s+(?:S/o|D/o|W/o|R/o|aged|son of|daughter of|wife of))",
            text[:2500],
            re.I,
        )
        p1 = _clean_party_name(p1_alt.group(1)) if p1_alt else ""
    else:
        p1 = _clean_party_name(p1_m.group(1))
    if p1 and p2_m:
        p2 = _clean_party_name(p2_m.group(1))
        if p2:
            return p1, p2

    return p1 if p1_m else "", _clean_party_name(p2_m.group(1)) if p2_m else ""


def _extract_single_party_doc(text: str, doc_role: str = "") -> Tuple[str, str]:
    """Detect (person_name, doc_type) from top heading lines only (avoids body-text mentions)."""
    head = (text or "")[:2500]
    # Inspect only the top 5 non-empty heading lines (capped at 300 chars) so mentions like
    # "legal notice" inside a complaint/petition body never mislabel the output filename.
    top_lines = "\n".join(ln.strip() for ln in head.splitlines() if ln.strip())
    top_heading = "\n".join(top_lines.splitlines()[:5])[:300]
    doc_type = ""
    for pat, label in _DOC_TYPE_PATTERNS:
        if re.search(pat, top_heading, re.I):
            doc_type = label
            break
    if not doc_type and doc_role == "AUTHORIZATION":
        doc_type = "Vakalatnama"
    elif not doc_type and doc_role == "VERIFICATION_OR_AFFIDAVIT":
        doc_type = "Affidavit"

    person = ""
    for pat in (
        r"\bI,\s*([A-Z][A-Za-z.\s]{2,45}?)(?:,|\s+(?:S/o|D/o|W/o|C/o|R/o|aged|son of|daughter of|wife of|residing|do hereby))",
        r"(?:deponent|executed\s+by|executant|name\s+of\s+applicant|applicant\s+name|from|authorized\s+signatory)\s*[:\-]\s*([^\n,;]{2,45})",
    ):
        m = re.search(pat, head, re.I)
        if m:
            cand = _clean_party_name(m.group(1), max_len=36)
            if cand:
                person = cand
                break
    return person, doc_type


def _ai_suggest_filename(snippet: str) -> str:
    """Priority 3 fallback: lightweight shared Gemini JSON call on first 2,000 chars."""
    client = _get_gemini_client()
    if client is None or len((snippet or "").strip()) < 25:
        return ""
    prompt = (
        "Suggest a concise Indian legal PDF filename (max 70 chars, no invalid filename chars, "
        "use 'vs' not 'v/s'). For a two-party case output 'FirstParty vs SecondParty.pdf'. "
        "For a single-party document output 'PersonName DocType.pdf'. "
        'Return STRICT JSON ONLY: {"filename": "..."}\n\n'
        f"TEXT:\n{snippet[:2000]}"
    )
    try:
        response, used_model = generate_content_with_fallback(
            client,
            contents=prompt,
            config=types.GenerateContentConfig(temperature=0.05, response_mime_type="application/json"),
        )
        parsed = _extract_json(response.text or "")
        fname = str(parsed.get("filename") or "").strip()
        if fname:
            logger.info(json.dumps({"event": "legal_sorter_filename_ai_ok", "model": used_model}))
            return sanitize_pdf_filename(fname, fallback="")
    except Exception as exc:
        logger.warning(json.dumps({"event": "legal_sorter_filename_ai_fallback", "error": exc.__class__.__name__}))
    return ""


def extract_filing_metadata(
    ordered_groups: List[DocumentGroup],
    *,
    court_name: str = "",
    case_title: str = "",
    use_ai_fallback: bool = True,
) -> Dict[str, str]:
    """Extract Case Title, Petitioner, Respondent, Court Name, Date, DocType & smart PDF filename."""
    body_groups = [g for g in ordered_groups if g.role != "INDEX"]
    if not body_groups:
        body_groups = list(ordered_groups)

    # Scan first 1-3 body pages (after Index)
    first_pages: List[str] = []
    first_role = body_groups[0].role if body_groups else ""
    for g in body_groups:
        for pg in g.pages:
            if pg.text and pg.text.strip():
                first_pages.append(pg.text[:2000])
            if len(first_pages) >= 3:
                break
        if len(first_pages) >= 3:
            break
    combined = "\n\n".join(first_pages)

    _, filing_date = _extract_first_date(combined)
    pet, res = _extract_two_parties(combined, case_title=case_title)
    person, doc_type = _extract_single_party_doc(combined, doc_role=first_role)

    output_filename = ""
    filename_source = "default"
    if pet and res:
        output_filename = sanitize_pdf_filename(f"{pet} vs {res}.pdf")
        filename_source = "two_party"
        if not case_title:
            case_title = f"{pet} vs {res}"
    elif person and doc_type:
        output_filename = sanitize_pdf_filename(f"{person} {doc_type}.pdf")
        filename_source = "single_party"
        if not pet:
            pet = person
        if not case_title:
            case_title = f"{person} — {doc_type}"
    else:
        if use_ai_fallback and combined.strip():
            ai_fn = _ai_suggest_filename(combined)
            if ai_fn:
                output_filename = ai_fn
                filename_source = "ai"
        if not output_filename:
            output_filename = "sorted_court_filing.pdf"
            filename_source = "default"
        if not pet and person:
            pet = person

    return {
        "court_name": court_name[:120],
        "case_title": case_title[:120],
        "petitioner_name": pet[:80],
        "respondent_name": res[:80],
        "filing_date": filing_date,
        "doc_type": doc_type,
        "output_filename": output_filename,
        "filename_source": filename_source,
    }


def _extract_address_after_party(block: str, anchor_name: str) -> str:
    """Extract concise address line(s) near a party name without pulling legal boilerplate."""
    if not block:
        return ""
    lines = [" ".join(ln.split()).strip() for ln in block.splitlines() if ln.strip()]
    start_idx = 0
    if anchor_name:
        toks = [t.lower() for t in anchor_name.split() if len(t) >= 3][:2]
        for i, ln in enumerate(lines):
            ll = ln.lower()
            if toks and any(t in ll for t in toks):
                start_idx = i
                break
    window = " ".join(lines[start_idx : start_idx + 5])
    m = re.search(
        r"\b(?:R/o|Residing\s+at|Resident\s+of|Address\s*[:\-]|Office\s+at|At)\s*[:\-]?\s*"
        r"([^\n;]{8,180}?)(?=\s*(?:\.{2,}|…|\b(?:Through|Mobile|Mob\.?|Phone|Ph\.?|Email|E-mail|Versus|Vs\.?|V/s|Petitioner|Complainant|Plaintiff|Respondent|Accused|Defendant|Advocate)\b|$))",
        window,
        re.I,
    )
    if m:
        return " ".join(m.group(1).split()).strip(" ,.;:-")[:180]
    return ""


def extract_efiling_metadata(
    pages: Sequence[ExtractedPage],
    manifest_items: Optional[Sequence[Dict[str, Any]]] = None,
    *,
    filing_meta: Optional[Dict[str, Any]] = None,
    case_type_hint: str = "",
) -> Dict[str, str]:
    """
    Extract structured Indian e-Courts e-Filing 3.0 metadata strictly in memory
    (zero-retention, zero-PII-logged) from MAIN_PLEADING, MEMO_OF_PARTIES, and INDEX pages.
    """
    manifest_items = manifest_items or []
    filing_meta = filing_meta or {}

    # Identify pages belonging to MAIN_PLEADING, MEMO_OF_PARTIES, INDEX, or AUTHORIZATION (advocate fallback)
    pleading_texts: List[str] = []
    memo_texts: List[str] = []
    index_texts: List[str] = []
    adv_texts: List[str] = []

    if manifest_items:
        # Match pages by role from manifest titles/roles when available; also classify page text directly
        pass

    for pg in pages:
        if pg.is_duplicate or not (pg.text or "").strip():
            continue
        role, _ = classify_text_role(pg.text, pg.source_name)
        txt = pg.text.strip()
        if role == "MAIN_PLEADING":
            pleading_texts.append(txt)
        elif role == "MEMO_OF_PARTIES":
            memo_texts.append(txt)
        elif role == "INDEX":
            index_texts.append(txt)
        elif role == "AUTHORIZATION":
            adv_texts.append(txt)

    # Also allow manifest_items titles/context to pick up pages if role classifier was conservative
    primary_blob = "\n\n".join(memo_texts + pleading_texts + index_texts)[:16000]
    if not primary_blob:
        primary_blob = "\n\n".join((p.text or "") for p in pages[:4] if not p.is_duplicate)[:10000]
    adv_blob = "\n\n".join(pleading_texts[-2:] + adv_texts)[:6000]

    # Court name & parties (reuse filing_meta when already cleanly parsed)
    h_court = str(filing_meta.get("court_name") or "").strip()
    if not h_court:
        m_ct = re.search(
            r"(?:BEFORE\s+THE\s+HON'?BLE|IN\s+THE)\s+([^\n]{6,110})",
            primary_blob,
            re.I,
        )
        if m_ct:
            h_court = " ".join(m_ct.group(1).split()).strip(" .:-,")[:120]

    pet_name = str(filing_meta.get("petitioner_name") or "").strip()
    res_name = str(filing_meta.get("respondent_name") or "").strip()
    if not (pet_name and res_name):
        p2, r2 = _extract_two_parties(primary_blob, case_title=str(filing_meta.get("case_title") or ""))
        pet_name = pet_name or p2
        res_name = res_name or r2

    # Split text strictly at Versus/Vs. so petitioner & respondent addresses/contacts NEVER bleed across!
    vs_m = re.search(r"\n\s*(?:versus|vs\.?|v/s)\s*\n", primary_blob, re.I)
    pet_zone = primary_blob[: vs_m.start()] if vs_m else primary_blob[:2600]
    res_zone = primary_blob[vs_m.end() : vs_m.end() + 2600] if vs_m else ""

    # Clean guard: if _extract_two_parties picked a Mobile/Email line before Versus, pick the real party name line above it
    if not pet_name or re.search(r"\b(?:mobile|mob\.?|phone|e[\s\-]?mail|address|r/o)\b|@|\d{7,}", pet_name, re.I):
        pet_lines = [ln.strip() for ln in pet_zone.splitlines() if ln.strip()]
        for ln in reversed(pet_lines[-6:]):
            if re.search(r"(?:^|\s)(?:mobile|mob\.?|phone|e[\s\-]?mail|address|before\s+the|in\s+the|hon'?ble)\b|@", ln, re.I):
                continue
            cand = re.split(r"\s*(?:,\s*(?:S/o|D/o|W/o|R/o|aged|residing)|\.{2,}|…|\b(?:Petitioner|Complainant|Plaintiff|Appellant|Applicant)\b)", ln, maxsplit=1, flags=re.I)[0]
            cand = " ".join(cand.split()).strip(" ,.;:-")
            if len(cand) >= 3 and re.search(r"[A-Za-z]{2,}", cand):
                pet_name = cand[:80]
                break

    pet_addr = _extract_address_after_party(pet_zone, pet_name)
    res_addr = _extract_address_after_party(res_zone, res_name) if res_zone else ""

    mobile_re = re.compile(r"(?:\+91[\s\-]?)?([6-9]\d{9})\b")
    email_re = re.compile(r"\b([A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,})\b")

    # Separate advocate block (signature / "Through Counsel" / Vakalatnama) from litigant contact details
    adv_sec_m = re.search(
        r"(?:^|\n)\s*(?:filed\s+by|through\s+counsel|counsel\s+for|advocate\s+for|advocate\s*[:\-]|"
        r"settled\s+by|drawn\s+by|accepted\s+by\s+advocate)([\s\S]{0,700})",
        adv_blob,
        re.I,
    )
    adv_section = adv_sec_m.group(0) if adv_sec_m else "\n".join(adv_texts)[:2000]

    adv_name = ""
    if adv_section:
        m_adv = re.search(
            r"(?:adv(?:ocate)?\.?\s*[:\-]?\s*|counsel\s*[:\-]\s*|filed\s+by\s*[:\-]?\s*(?:shri|smt|mr|ms|adv\.?)?\s*)"
            r"([A-Z][A-Za-z.\s]{2,55}?)(?=\s*(?:,|enrol|bar\s+reg|mob|phone|email|chamber|office|\n|$))",
            adv_section,
            re.I,
        )
        if m_adv:
            cand_adv = " ".join(m_adv.group(1).split()).strip(" .,-:")
            if not re.match(r"^(?:for|the|petitioner|complainant|plaintiff|appellant|applicant|respondent|accused)$", cand_adv, re.I):
                adv_name = cand_adv[:70]

    enroll_no = ""
    m_enr = re.search(
        r"\b(?:enrol(?:lment|ment)?\s*(?:no\.?|number|#)?|bar\s*(?:council\s*)?(?:reg\.?|no\.?|id))\s*[:\-]?\s*([A-Z]{1,4}[/\-\s]*\d{2,6}[/\-\s]*\d{2,4})",
        adv_blob + "\n" + primary_blob,
        re.I,
    )
    if m_enr:
        enroll_no = " ".join(m_enr.group(1).split()).strip()[:40]

    adv_mob_m = mobile_re.search(adv_section)
    adv_email_m = email_re.search(adv_section)
    adv_mobile = adv_mob_m.group(1) if adv_mob_m else ""
    adv_email = adv_email_m.group(1) if adv_email_m else ""

    pet_mob_m = mobile_re.search(pet_zone)
    pet_email_m = email_re.search(pet_zone)
    pet_mobile = pet_mob_m.group(1) if pet_mob_m else ""
    pet_email = pet_email_m.group(1) if pet_email_m else ""
    # Avoid duplicating advocate's contact into petitioner contact when petitioner had none in pet_zone
    if pet_mobile and pet_mobile == adv_mobile and not re.search(r"(?:petitioner|complainant|plaintiff|deponent)", pet_zone, re.I):
        pet_mobile = ""
    if pet_email and pet_email == adv_email and not re.search(r"(?:petitioner|complainant|plaintiff|deponent)", pet_zone, re.I):
        pet_email = ""

    # Acts & Sections (generic Indian statutes + BNS/BNSS/BSA/IPC/CrPC/NI/CPC/CPA/HMA/Article 226/32)
    acts_found: List[str] = []
    seen_acts: set[str] = set()
    act_pats = (
        re.compile(r"\b(?:section|sec\.?|u/s)\s*\d{1,4}(?:\([a-z0-9]+\))?(?:\s*(?:of\s+the\s+|read\s+with\s+|r/w\s+|,\s*)?(?:bnss|bns|bsa|ipc|cr\.?p\.?c\.?|iea|cpc|ni\s*act|negotiable\s+instruments?\s+act|consumer\s+protection\s+act|arbitration\s+(?:and\s+conciliation\s+)?act|hindu\s+marriage\s+act|specific\s+relief\s+act|limitation\s+act|domestic\s+violence\s+act|it\s+act)(?:,?\s*\d{4})?)?", re.I),
        re.compile(r"\barticle\s*(?:226|227|32|136|142)(?:\s*(?:of\s+the\s+)?constitution\s+of\s+india)?", re.I),
        re.compile(r"\border\s+(?:\d{1,2}|[ivx]+)\s+rule\s+\d{1,2}(?:\s*(?:&|and)\s*\d{1,2})?(?:\s*cpc)?", re.I),
    )
    for pat in act_pats:
        for m in pat.finditer(primary_blob[:8000]):
            val = " ".join(m.group(0).split()).strip(" .,-;:")
            low = val.lower()
            if len(val) >= 6 and low not in seen_acts:
                seen_acts.add(low)
                acts_found.append(val)
            if len(acts_found) >= 6:
                break
    acts_sections = "; ".join(acts_found)[:240]

    # Subject
    subject = ""
    m_sub = re.search(
        r"(?:^|\n)\s*(?:sub(?:ject)?|in\s+the\s+matter\s+of)\s*[:\-–—]?\s*([^\n]{6,220})",
        primary_blob,
        re.I,
    )
    if m_sub:
        subject = " ".join(m_sub.group(1).split()).strip(" .:-")[:200]
    elif filing_meta.get("case_title"):
        subject = str(filing_meta["case_title"])[:200]

    # Prayer summary
    prayer_summary = ""
    m_pr = re.search(
        r"(?:^|\n)\s*prayer(?:\s*/\s*relief\s+sought|\s+clause)?\s*[:\-–—]?\s*\n([\s\S]{10,480})",
        primary_blob,
        re.I,
    )
    if m_pr:
        pr_raw = m_pr.group(1)
        pr_stop = re.search(r"(?:^|\n)\s*(?:list\s+of\s+enclosures|enclosures?|verification|place\s*:|date\s*:|petitioner\s+through|filed\s+by\b|drawn\s+by\b|settled\s+by\b|through\s+counsel\b|adv\.?\s+|sd/[-–]?)", pr_raw, re.I)
        if pr_stop:
            pr_raw = pr_raw[: pr_stop.start()]
        prayer_summary = " ".join(pr_raw.split()).strip()[:360]

    case_type = (case_type_hint or str(filing_meta.get("doc_type") or "")).strip()[:80]
    if not case_type:
        case_type = detect_case_type(primary_blob).get("label", "")[:80]

    return {
        "petitioner_name": pet_name[:80],
        "petitioner_address": pet_addr[:180],
        "petitioner_mobile": pet_mobile[:15],
        "petitioner_email": pet_email[:90],
        "respondent_name": res_name[:80],
        "respondent_address": res_addr[:180],
        "court_name": h_court[:120],
        "case_type": case_type[:80],
        "acts_sections": acts_sections[:240],
        "subject": subject[:200],
        "prayer_summary": prayer_summary[:360],
        "advocate_name": adv_name[:70],
        "advocate_mobile": adv_mobile[:15],
        "advocate_email": adv_email[:90],
        "enrollment_no": enroll_no[:40],
    }


def extract_missing_enclosures(
    ordered_groups: List[DocumentGroup],
) -> List[Dict[str, str]]:
    """
    Scan MAIN_PLEADING pages for an 'Enclosures' / 'List of Enclosures' / 'List of Documents'
    block and cross-check mentioned items against all other uploaded groups in the bundle.
    """
    pleading_text = "\n".join(
        p.text for g in ordered_groups if g.role == "MAIN_PLEADING" for p in g.pages if p.text
    )
    if not pleading_text:
        return []

    enc_match = re.search(
        r"(?:^|\n)\s*(?:\d+[\.\)]\s*)?(?:list\s+of\s+(?:enclosures|documents(?:\s+enclosed)?|annexures)|"
        r"enclosures?(?:\s+attached|\s+enclosed)?|documents?\s+attached)\s*[:\-–—]?\s*\n([\s\S]{10,1800})",
        pleading_text,
        re.I,
    )
    if not enc_match:
        return []

    block = enc_match.group(1)
    # Stop at common trailing blocks (signature / verification / prayer / place / date)
    stop_m = re.search(
        r"(?:^|\n)\s*(?:yours\s+faithfully|thank(?:ing)?\s+you|verification\b|place\s*:|date\s*:|"
        r"sd/[-–]?|\(\s*signature|advocate\s+for|petitioner\s*/|complainant\s*$)",
        block,
        re.I,
    )
    if stop_m:
        block = block[:stop_m.start()]

    # Collect raw items (numbered, bulleted, or annexure lines)
    raw_items: List[str] = []
    for ln in block.splitlines():
        s = " ".join(ln.split()).strip()
        if not s or len(s) < 4:
            continue
        m_item = re.match(r"^(?:(?:\d{1,2}|[a-z]|[ivx]{1,4})[\.\)]\s*|[\-•\*]\s+)(.+)", s, re.I)
        if m_item:
            raw_items.append(m_item.group(1).strip())
        elif raw_items and (s[0].islower() or len(raw_items[-1]) < 45):
            raw_items[-1] = f"{raw_items[-1]} {s}"
        elif re.search(r"\b(?:annex(?:ure)?|copy\s+of|receipt|notice|undertaking|affidavit|certificate|letter|report|bill|invoice|order|fir|mlc|cheque)\b", s, re.I):
            raw_items.append(s)

    if not raw_items:
        return []

    other_groups = [g for g in ordered_groups if g.role not in ("MAIN_PLEADING", "INDEX")]
    other_hay = " ".join(
        f"{g.title} {g.annexure_label} {g.index_particulars} {g.index_annexure} {' '.join(g.source_names)} "
        + " ".join((p.text or "")[:600] for p in g.pages[:2])
        for g in other_groups
    ).lower()
    other_ids: set[str] = set()
    for g in other_groups:
        for p in g.pages[:2]:
            other_ids |= extract_reference_ids(p.text, limit_chars=1200)
    other_toks = _tokenize(other_hay)
    generic_ignore = {
        "copy", "copies", "true", "original", "document", "documents", "enclosed",
        "attached", "herewith", "along", "signed", "self", "attested", "dated",
        "annexure", "letter", "regarding", "front", "back", "form", "page",
    }

    missing: List[Dict[str, str]] = []
    seen_labels: set[str] = set()
    for raw in raw_items[:20]:
        cleaned = re.sub(r"\s+", " ", raw).strip(" .,:;-")
        if len(cleaned) < 4:
            continue
        low = cleaned.lower()
        key = low[:60]
        if key in seen_labels:
            continue
        seen_labels.add(key)

        # 1. Exact reference ID hit
        item_ids = extract_reference_ids(cleaned, limit_chars=300)
        if item_ids and item_ids.intersection(other_ids):
            continue
        # 2. Exact Annexure code match
        ax_m = _ANNEXURE_RE.search(cleaned)
        if ax_m:
            ax_tok = re.sub(r"\s+", "", ax_m.group(1)).lower()
            if any(re.sub(r"\s+", "", (g.annexure_label or g.index_annexure or "")).lower().endswith(ax_tok) for g in other_groups if (g.annexure_label or g.index_annexure)):
                continue
        # 3. Meaningful non-numeric keyword / phrase match (ignore bare date numbers like 01, 10, 2026!)
        toks = {t for t in (_tokenize(cleaned) - generic_ignore) if not t.isdigit()}
        if not toks:
            continue
        # Require exact high-signal phrase when explicitly cited in Enclosures
        matched = False
        if "legal notice" in low:
            matched = "legal notice" in other_hay
        elif "demand notice" in low:
            matched = "demand notice" in other_hay
        elif "pgc notice" in low:
            matched = "pgc notice" in other_hay or ("pgc" in other_toks and "notice" in other_toks)
        elif len(toks.intersection(other_toks)) >= min(2, len(toks)):
            matched = True
        elif any(len(t) >= 6 and t in other_toks for t in toks) and len(toks) <= 2:
            matched = True
        # Require key noun itself (undertaking / tracking / affidavit / vakalatnama) if explicitly named
        for critical_noun in ("undertaking", "tracking", "affidavit", "vakalatnama"):
            if critical_noun in low and critical_noun not in other_hay:
                matched = False
        if not matched:
            missing.append({
                "label": cleaned[:110],
                "reason": "Mentioned in pleading Enclosures / List of Documents but no matching upload detected.",
            })
    return missing


def compute_compliance_report(
    pages: List[ExtractedPage],
    ordered_groups: List[DocumentGroup],
) -> Dict[str, Any]:
    """e-Filing 3.0 Pre-Flight Compliance Checker (size, OCR gap, blanks, rotation, Index, verification)."""
    seen_files: Dict[str, int] = {}
    for p in pages:
        if p.file_id not in seen_files:
            seen_files[p.file_id] = int(p.source_size_bytes or 0)
    total_bytes = sum(seen_files.values())
    total_mb = round(total_bytes / (1024 * 1024), 2)

    portrait_cnt = sum(1 for p in pages if p.height_pt >= p.width_pt * 0.95)
    majority_portrait = portrait_cnt >= max(1, len(pages) // 2)

    scanned_no_ocr: List[Dict[str, Any]] = []
    blank_pages: List[Dict[str, Any]] = []
    rotated_suspect: List[Dict[str, Any]] = []
    all_text_parts: List[str] = []

    for p in pages:
        if p.is_duplicate:
            continue
        if p.text:
            all_text_parts.append(p.text[:1200])
        if p.is_blank:
            blank_pages.append({
                "page_uid": p.page_uid,
                "source_name": p.source_name,
                "source_page": p.source_page_index + 1,
            })
        elif p.is_scanned and not p.has_ocr_text:
            scanned_no_ocr.append({
                "page_uid": p.page_uid,
                "source_name": p.source_name,
                "source_page": p.source_page_index + 1,
            })

        if p.rotation_deg in (90, 180, 270):
            rotated_suspect.append({
                "page_uid": p.page_uid,
                "source_name": p.source_name,
                "source_page": p.source_page_index + 1,
                "reason": f"Page carries {p.rotation_deg}° rotation metadata",
                "suggested_rotate": (360 - p.rotation_deg) % 360,
            })
        elif majority_portrait and p.width_pt > p.height_pt * 1.15:
            rotated_suspect.append({
                "page_uid": p.page_uid,
                "source_name": p.source_name,
                "source_page": p.source_page_index + 1,
                "reason": "Landscape page inside mostly portrait bundle",
                "suggested_rotate": 90,
            })

    joined_l = "\n".join(all_text_parts).lower()
    has_index = any(g.role == "INDEX" for g in ordered_groups)
    has_verification_cue = any(
        cue in joined_l
        for cue in (
            "verification", "verified at", "solemnly affirm", "deponent",
            "sd/-", "signature", "signed by", "advocate for", "yours faithfully",
            "prayer", "relief sought", "place:", "date:",
        )
    )
    missing_enclosures = extract_missing_enclosures(ordered_groups)
    ocr_st = check_tesseract_status()
    preset_limits = {k: float(v["max_mb"]) for k, v in COURT_PRESETS.items()}

    return {
        "total_upload_bytes": total_bytes,
        "total_upload_mb": total_mb,
        "preset_limits": preset_limits,
        "total_pages": len([p for p in pages if not p.is_duplicate]),
        "scanned_pages_count": len(scanned_no_ocr),
        "scanned_pages_without_ocr": scanned_no_ocr[:25],
        "blank_pages": blank_pages[:25],
        "rotated_suspect_pages": rotated_suspect[:25],
        "has_index": has_index,
        "has_verification_cue": has_verification_cue,
        "missing_enclosures": missing_enclosures,
        "ocr_engine_available": bool(ocr_st.get("available")),
        "ocr_engine_message": str(ocr_st.get("message") or ""),
    }


# -------------------- Step 4: Index Parser & Sorting Modes --------------------

def parse_index_rows(index_text: str) -> List[Dict[str, Any]]:
    """
    Parse structured rows from an uploaded INDEX page, preserving exact numbering style.
    Supports BOTH numbered rows (1., 2), I., II., A., B)) AND unnumbered rows.
    """
    rows: List[Dict[str, Any]] = []
    if not index_text:
        return rows

    lines = [" ".join(ln.split()).strip() for ln in index_text.splitlines() if ln.strip()]
    skip_pat = re.compile(
        r"^(?:before the|in the|index$|table of contents$|s\.?\s*no\.?\b|sl\.?\s*no\.?\b|"
        r"sr\.?\s*no\.?\b|particulars\b|description\b|date\s*:|place\s*:|advocate|petitioner|"
        r"respondent|filed\s+by|through\s*:|signature\b|page\s*no\.?\b|counsel\b|note\s*:)",
        re.I,
    )
    # Matches: "1. Plaint", "2) Memo", "I. Synopsis", "II. Affidavit", "A. Sale Deed", "P-1. Notice"
    numbered_pat = re.compile(
        r"^(?P<prefix>(?:[PARCD]\-\d{1,2}|[IVXLCDM]{1,4}|\d{1,2}|[A-Z])[\.\)])\s+(?P<rest>.+)$",
        re.I,
    )
    # Also matches space-separated leading integer like "1 Plaint"
    num_space_pat = re.compile(r"^(?P<num>\d{1,2})\s+(?P<rest>.+)$")

    for ln in lines:
        if skip_pat.search(ln):
            continue
        if len(ln) < 3:
            continue
        # Skip party-title lines like "A v. B" inside the Index header
        if re.search(r"\b(?:v\.|vs\.|versus)\b", ln, re.I) and "|" not in ln and not numbered_pat.match(ln):
            continue

        s_no = ""
        raw_prefix = ""
        has_numbering = False
        rest = ln

        m_num = numbered_pat.match(ln)
        if m_num:
            raw_prefix = m_num.group("prefix").strip()
            s_no = raw_prefix.rstrip(".)").strip()
            rest = m_num.group("rest").strip(" |-\t")
            has_numbering = True
        else:
            m_sp = num_space_pat.match(ln)
            if m_sp:
                s_no = m_sp.group("num").strip()
                raw_prefix = s_no
                rest = m_sp.group("rest").strip(" |-\t")
                has_numbering = True
            else:
                rest = ln.strip(" |-\t")

        if len(rest) < 3:
            continue

        # Strip trailing page range tokens (e.g. "1-3", "4–8", "12", "Page 2-4")
        rest = re.sub(
            r"(?:\s+\|\s*|\s{2,}|\s+)(?:page\s*)?\d{1,4}(?:\s*[\-–—to]+\s*\d{1,4})?\s*$",
            "",
            rest,
            flags=re.I,
        ).strip()
        annex = ""
        am = _ANNEXURE_RE.search(rest)
        if am:
            lbl = " ".join(am.group(1).upper().split()).replace(" ", "-")
            lbl = re.sub(r"^([PARCD])(\d)", r"\1-\2", lbl)
            annex = f"Annexure {lbl}"
            # Strip trailing "| Annexure A" from particulars so we keep clean row title + separate annexure tag
            rest_no_pipe_annex = re.sub(r"\s*\|\s*annex(?:ure)?[^|]*$", "", rest, flags=re.I).strip()
            if len(rest_no_pipe_annex) >= 2:
                rest = rest_no_pipe_annex

        rest_clean = re.sub(r"\s*\|\s*", " ", rest).strip(" :-|,")
        if len(rest_clean) < 2:
            continue
        # Wrapped continuation line in a borderless table: merge into previous row instead of emitting blank-S.No. row!
        if not has_numbering and rows and (
            (rows[-1].get("has_numbering") and not rows[-1].get("annexure") and (
                rest_clean[0] in "([" or rest_clean[0].islower() or re.search(r"\b(?:dated|atr|letter|report|endorsement|tracker)\b", rest_clean, re.I)
            ))
            or ("|" not in ln and (rest_clean[0] in "([" or rest_clean[0].islower()))
        ):
            prev = rows[-1]
            prev["particulars"] = f"{prev['particulars']} {rest_clean}".strip()[:220]
            if annex and not prev.get("annexure"):
                prev["annexure"] = annex
            continue
        rows.append({
            "s_no": s_no,
            "raw_prefix": raw_prefix,
            "has_numbering": has_numbering,
            "particulars": rest_clean[:220],
            "annexure": annex,
        })

    return rows[:60]


def _match_score(
    row: Dict[str, Any],
    group: DocumentGroup,
    common_tokens: Optional[set[str]] = None,
) -> float:
    part = row.get("particulars", "")
    part_l = part.lower()
    row_annex = (row.get("annexure") or "").lower().strip()
    g_annex = (group.annexure_label or "").lower().strip()
    head_txt = group.pages[0].text[:320] if group.pages else ""
    body_txt = "\n".join(p.text[:900] for p in group.pages[:2])
    head_l = head_txt.lower()
    common_tokens = common_tokens or set()

    # Guard: a MAIN_PLEADING citing an annexure ID must NEVER be hijacked into an ANNEXURE row!
    if group.role == "MAIN_PLEADING" and row_annex:
        return -100.0
    # Guard: an ANNEXURE / portal page must NOT steal a non-annexure MAIN_PLEADING row
    row_role, _ = classify_text_role(part, part)
    if row_role == "MAIN_PLEADING" and group.role != "MAIN_PLEADING":
        return -60.0

    # 1. Extract record-ID tokens first so exact rare header IDs are never vetoed by portal label quirks
    # (e.g. portals printing a generic request label above an appeal code /A/YYYY/NNNNN)
    row_rec_toks = _extract_record_tokens(part, limit_chars=400)
    rare_row_toks = row_rec_toks - common_tokens
    head_rec_toks = _extract_record_tokens(f"{group.group_key} {group.title}\n{head_txt}", limit_chars=520)
    body_rec_toks = _extract_record_tokens(f"{group.group_key} {' '.join(group.source_names)}\n{body_txt}", limit_chars=2200)
    exact_rare_head_hit = bool(rare_row_toks and rare_row_toks.intersection(head_rec_toks))
    exact_rare_body_hit = bool(rare_row_toks and rare_row_toks.intersection(body_rec_toks))

    # Request vs Appeal conflict detection (universal for RTI, Consumer, Tribunal, Court appeals)
    # Compare position of FIRST /A/ vs /R/ code in top 700 chars (handles RTI Online portals where
    # "Submit First Appeal" appears in nav bar on EVERY page, and where "Action History of RTI Request No."
    # prints an appeal code /A/YYYY/NNNNN first).
    row_is_appeal = "appeal" in part_l
    row_is_request = ("request" in part_l) and not row_is_appeal
    top_scope = body_txt[:700]
    m_app = re.search(r"/A/\d{4}/\d+", top_scope, re.I)
    m_req = re.search(r"/R/\d{4}/\d+", top_scope, re.I)
    if m_app and (not m_req or m_app.start() < m_req.start()):
        grp_has_appeal_code, grp_has_request_code = True, False
    elif m_req and (not m_app or m_req.start() < m_app.start()):
        grp_has_appeal_code, grp_has_request_code = False, True
    else:
        grp_has_appeal_code, grp_has_request_code = False, False
    grp_is_appeal = grp_has_appeal_code or bool(re.search(r"rti\s+appeal\s+form|(?<!submit\s)first\s+appeal", head_l))
    grp_is_request = (grp_has_request_code or bool(re.search(r"rti\s+request\s+form", head_l))) and not grp_is_appeal

    score = 0.0
    # 1a. Record-ID token match (exact rare header ID wins unconditionally; common cross-refs down-weighted)
    if exact_rare_head_hit:
        score += 140.0
    elif row_rec_toks and not ((row_is_request and grp_is_appeal) or (row_is_appeal and grp_is_request)):
        if exact_rare_body_hit:
            score += 45.0
        elif row_rec_toks.intersection(head_rec_toks):
            # Common case/account reference ID gets modest weight only
            score += 20.0
    row_ids = set(_extract_generic_ids(part))
    if row_ids and row_ids.intersection(group.detected_ids) and not ((row_is_request and grp_is_appeal) or (row_is_appeal and grp_is_request)):
        rare_hit = any(rid.split(":", 1)[-1] not in common_tokens for rid in row_ids.intersection(group.detected_ids))
        score += 100.0 if rare_hit else 15.0

    # 2. Exact Annexure label match
    if row_annex and g_annex:
        if row_annex == g_annex:
            score += 85.0
        else:
            score -= 60.0

    # 3. Role hint bonus + sharp document-type disambiguation
    # Generic ANNEXURE == ANNEXURE gets a small tie-breaker (+8), NOT +30, so a zero-text scanned PDF
    # with no matching ID or title tokens never blindly hijacks the first ANNEXURE row in the Index!
    if row_role == group.role and group.role != "MISC_UNCLASSIFIED":
        score += 8.0 if group.role == "ANNEXURE" else 30.0
    if row_is_appeal and grp_is_appeal:
        score += 95.0
    elif row_is_appeal and grp_is_request:
        score -= 80.0
    if row_is_request and grp_is_request:
        score += 70.0
    elif row_is_request and grp_is_appeal:
        score -= 80.0
    row_is_auth = any(k in part_l for k in ("authorization", "authorisation", "authority letter", "vakalatnama", "power of attorney"))
    group_is_auth = (
        group.role == "AUTHORIZATION"
        or "letter of authorization" in head_l
        or "letter of authorisation" in head_l
        or "authority letter" in head_l
        or "vakalatnama" in head_l
        or "power of attorney" in head_l
        or "authorization" in (group.title or "").lower()
    )
    if row_is_auth and group_is_auth:
        score += 110.0
    elif row_is_auth and not group_is_auth:
        score -= 65.0
    if row_role == "MAIN_PLEADING" and group.role == "MAIN_PLEADING":
        score += 80.0
    if ("atr" in part_l or "action taken" in part_l) and ("atr" in head_l or "action taken" in head_l):
        score += 55.0
    if "map" in part_l and ("map" in head_l or "measure" in head_l or "distance" in head_l):
        score += 75.0
    if ("rejection" in part_l or "application status" in part_l) and ("application status" in head_l or "reject" in head_l or "date/time" in head_l or head_l.strip().startswith("home")):
        score += 65.0

    # 4. Semantic token overlap
    row_toks = _tokenize(part)
    grp_toks = _tokenize(f"{group.title} {' '.join(group.source_names)} {head_txt}")
    if row_toks and grp_toks:
        overlap = len(row_toks.intersection(grp_toks))
        ratio = overlap / max(1, min(len(row_toks), 6))
        score += min(55.0, ratio * 50.0)
        if overlap >= 1 and ratio >= 0.4:
            score += 10.0

    return score


def _assign_missing_annexure_labels(groups: List[DocumentGroup], style: str = "P") -> None:
    """Assign sequential Annexure labels (P-1, P-2... or A, B...) strictly to non-core ANNEXURE groups."""
    used = {g.annexure_label.lower() for g in groups if g.annexure_label and g.role not in CORE_PLEADING_ROLES}
    idx = 0
    for g in groups:
        # Core Pleadings are NEVER labeled as Annexures
        if g.role in CORE_PLEADING_ROLES:
            g.annexure_label = ""
            continue
        if g.role != "ANNEXURE" or g.annexure_label:
            continue
        while True:
            idx += 1
            if style == "alpha":
                lbl = f"Annexure {chr(64 + idx)}" if idx <= 26 else f"Annexure A-{idx}"
            else:
                lbl = f"Annexure P-{idx}"
            if lbl.lower() not in used:
                used.add(lbl.lower())
                g.annexure_label = lbl
                break


def _sort_groups(
    groups: List[DocumentGroup],
    ai_index_rows: Optional[List[Dict[str, Any]]] = None,
    annexure_style: str = "P",
) -> Tuple[str, List[DocumentGroup], List[Dict[str, str]], List[Dict[str, str]]]:
    """
    Mode A: Existing INDEX found -> Index on Page 1, match rows, flag missing & extra.
    Mode B: No INDEX -> universal Indian filing hierarchy + chronological annexures.
    """
    warnings: List[Dict[str, str]] = []
    missing_items: List[Dict[str, str]] = []

    index_groups = [g for g in groups if g.role == "INDEX"]
    other_groups = [g for g in groups if g.role != "INDEX"]

    if index_groups:
        primary_index = index_groups[0]
        # Combine any secondary index pages if multi-page index was uploaded
        if len(index_groups) > 1:
            for extra_idx in index_groups[1:]:
                primary_index.pages.extend(extra_idx.pages)
                primary_index.source_names.extend(extra_idx.source_names)

        # Prefer PyMuPDF find_tables() structured table extraction first (handles wrapped multi-line cells!)
        rows: List[Dict[str, Any]] = []
        for ip in primary_index.pages:
            if ip.extracted_index_rows:
                rows.extend(ip.extracted_index_rows)
        if not rows:
            idx_text = "\n".join(p.text for p in primary_index.pages if p.text)
            rows = parse_index_rows(idx_text)
        if not rows and ai_index_rows:
            for r in ai_index_rows:
                part = str(r.get("particulars") or "").strip()
                if part:
                    raw_sno = str(r.get("s_no") or "").strip()
                    rows.append({
                        "s_no": raw_sno,
                        "raw_prefix": f"{raw_sno}." if raw_sno else "",
                        "has_numbering": bool(raw_sno),
                        "particulars": part[:220],
                        "annexure": _normalize_annex_cell(str(r.get("annexure") or "")),
                    })

        if rows:
            ordered: List[DocumentGroup] = [primary_index]
            used_gids: set[str] = set()
            row_to_groups: Dict[int, List[DocumentGroup]] = {}

            # Identify overly common cross-referenced IDs (appearing in 4+ groups) so they don't hijack matching
            token_doc_freq: Dict[str, int] = {}
            for g in other_groups:
                toks = extract_reference_ids(
                    f"{g.group_key} {g.title}\n" + (g.pages[0].text if g.pages else ""),
                    limit_chars=1200,
                )
                for tk in toks:
                    token_doc_freq[tk] = token_doc_freq.get(tk, 0) + 1
            common_tokens = {tk for tk, cnt in token_doc_freq.items() if cnt >= 4}

            # Pre-compute normalized reference IDs per Index row for strict Two-Pass matching
            row_ids_map: Dict[int, set[str]] = {}
            all_index_rare_ids: set[str] = set()
            for r_idx, row in enumerate(rows):
                r_role, _ = classify_text_role(row["particulars"], row["particulars"])
                if r_role == "INDEX":
                    continue
                r_rare = extract_reference_ids(row["particulars"], limit_chars=600) - common_tokens
                row_ids_map[r_idx] = r_rare
                all_index_rare_ids |= r_rare

            # --- PASS 1: EXACT NORMALIZED REFERENCE-ID MATCH ---
            for g in other_groups:
                if g.role == "MAIN_PLEADING":
                    continue
                head_txt = f"{g.group_key} {g.title}\n" + (g.pages[0].text[:400] if g.pages else "")
                body_txt = f"{g.group_key} {' '.join(g.source_names)}\n" + "\n".join(p.text[:1000] for p in g.pages[:2])
                head_ids = extract_reference_ids(head_txt, limit_chars=1200) - common_tokens
                body_ids = extract_reference_ids(body_txt, limit_chars=2400) - common_tokens
                if not body_ids:
                    continue
                top_scope = body_txt[:700]
                m_app = re.search(r"/A/\d{4}/\d+", top_scope, re.I)
                m_req = re.search(r"/R/\d{4}/\d+", top_scope, re.I)
                grp_is_appeal = bool(m_app and (not m_req or m_app.start() < m_req.start()))
                grp_is_request = bool(m_req and (not m_app or m_req.start() < m_app.start()))

                best_hit = 0
                best_r_idx: Optional[int] = None
                for r_idx, r_rare in row_ids_map.items():
                    if not r_rare:
                        continue
                    row = rows[r_idx]
                    part_l = row["particulars"].lower()
                    row_is_appeal = "appeal" in part_l
                    row_is_request = ("request" in part_l) and not row_is_appeal
                    head_hits = len(r_rare.intersection(head_ids))
                    body_hits = len(r_rare.intersection(body_ids))
                    if head_hits > 0:
                        hit_score = head_hits * 10 + body_hits
                    elif body_hits > 0 and not ((row_is_request and grp_is_appeal) or (row_is_appeal and grp_is_request)):
                        hit_score = body_hits
                    else:
                        continue
                    if hit_score > best_hit:
                        best_hit = hit_score
                        best_r_idx = r_idx
                if best_r_idx is not None:
                    row_to_groups.setdefault(best_r_idx, []).append(g)
                    used_gids.add(g.group_id)

            # --- PASS 2: SEMANTIC / ROLE / DATE / TITLE MATCH (STRICT NEGATIVE GUARD) ---
            for g in other_groups:
                if g.group_id in used_gids:
                    continue
                g_rare_ids = extract_reference_ids(
                    f"{g.group_key} {g.title}\n" + (g.pages[0].text[:800] if g.pages else ""),
                    limit_chars=1200,
                ) - common_tokens
                # Negative guard: if a non-pleading group carries an explicit rare ID belonging to an Index row
                # (e.g. blocked only by conflict), never steal it onto a different unrelated row!
                # MAIN_PLEADING naturally cites annexure IDs in facts/enclosures, so never block it here.
                conflicting_id = bool(
                    g.role != "MAIN_PLEADING"
                    and g_rare_ids
                    and g_rare_ids.intersection(all_index_rare_ids)
                )
                best_sc = 0.0
                best_r_idx = None
                for r_idx, row in enumerate(rows):
                    r_role, _ = classify_text_role(row["particulars"], row["particulars"])
                    if r_role == "INDEX":
                        continue
                    if conflicting_id and not g_rare_ids.intersection(row_ids_map.get(r_idx, set())):
                        continue
                    sc = _match_score(row, g, common_tokens=common_tokens)
                    if sc > best_sc:
                        best_sc = sc
                        best_r_idx = r_idx
                if best_r_idx is not None and best_sc >= 28.0:
                    row_to_groups.setdefault(best_r_idx, []).append(g)
                    used_gids.add(g.group_id)

            def _subtype_title(sub_g: DocumentGroup, base_part: str, slip_num: int, total_subs: int) -> str:
                sub = _detect_doc_subtype(sub_g.pages[0]) if sub_g.pages else "generic"
                if total_subs <= 1:
                    return base_part
                # Universal reference tag extracted from parent row (works for Grievance/FIR/Invoice/Diary/Case ID)
                m_ref = re.search(
                    r"((?:grievance|complaint|fir|invoice|diary|ticket|ref(?:erence)?)\s*(?:no\.?|code|id)?\s*[:\-]?\s*[A-Z0-9/\-]{5,24})",
                    base_part,
                    re.I,
                )
                ref_tag = " ".join(m_ref.group(1).split()) if m_ref else ""
                dt_tag = f" (dated {sub_g.date_display})" if sub_g.date_display else ""
                if sub == "official_letter":
                    raw_l = (sub_g.pages[0].text[:400] if sub_g.pages else "").lower()
                    kind = "Official Action Taken Letter" if (re.search(r"\batr\b", raw_l) or "action taken" in raw_l) else "Official Letter"
                    return f"{ref_tag} — {kind}{dt_tag}".strip(" —") if ref_tag else f"{sub_g.title or kind}{dt_tag}"
                if sub == "scanned_slip":
                    label = f"Scanned / Handwritten Slip {slip_num}" if slip_num > 0 else "Scanned / Handwritten Slip"
                    return f"{ref_tag} — {label}".strip(" —") if ref_tag else f"{base_part.split('(')[0].strip()} — {label}"
                if sub == "portal_tracker":
                    return f"{ref_tag} — Portal Tracker".strip(" —") if ref_tag else base_part
                return sub_g.title or base_part

            for r_idx, row in enumerate(rows):
                r_role, _ = classify_text_role(row["particulars"], row["particulars"])
                if r_role == "INDEX":
                    continue
                matched_list = row_to_groups.get(r_idx) or []
                if matched_list:
                    # Group ONLY identical non-scanned subtypes sharing the same document layout
                    # (e.g. multi-page portal printout + action history + status report for the same RTI code).
                    # Distinct formats (Portal Tracker vs Official ATR Letter vs each Handwritten Slip)
                    # STAY SEPARATE Annexures with their own Index row, Bookmark, and Stamp!
                    def _sub_sort_key(gg: DocumentGroup) -> Tuple[int, str, int]:
                        sub = _detect_doc_subtype(gg.pages[0]) if gg.pages else "generic"
                        rank = {"portal_tracker": 0, "official_letter": 1, "scanned_slip": 2, "map_diagram": 3, "generic": 4}.get(sub, 5)
                        p_num = gg.pages[0].source_page_index if gg.pages else 0
                        return (rank, gg.date_iso or "9999-99-99", p_num)

                    # Skip merging duplicate-flagged pages during grouping so detect_duplicates still works cleanly
                    buckets: List[DocumentGroup] = []
                    sub_bucket_map: Dict[str, DocumentGroup] = {}
                    for gg in matched_list:
                        sub = _detect_doc_subtype(gg.pages[0]) if gg.pages else "generic"
                        # Merge ONLY same-subtype portal_tracker segments (e.g. RTI Form + Action History + Status)
                        # or generic text segments of the same document; NEVER merge official_letter into portal_tracker
                        # and NEVER merge two distinct scanned_slips together!
                        if sub == "portal_tracker":
                            existing = sub_bucket_map.get(sub)
                            if existing is not None:
                                existing.pages.extend(gg.pages)
                                for sn in gg.source_names:
                                    if sn not in existing.source_names:
                                        existing.source_names.append(sn)
                                for did in gg.detected_ids:
                                    if did not in existing.detected_ids:
                                        existing.detected_ids.append(did)
                                continue
                            sub_bucket_map[sub] = gg
                        buckets.append(gg)

                    buckets.sort(key=_sub_sort_key)
                    # Strict internal multi-page order ONLY for multi-doc portal clusters (NEVER scramble
                    # MAIN_PLEADING, Affidavit, Notice, Agreement, or non-portal multi-page docs!).
                    for b in buckets:
                        if len(b.pages) > 1 and b.role not in CORE_PLEADING_ROLES:
                            if any(_detect_doc_subtype(p) == "portal_tracker" for p in b.pages):
                                b.pages = _order_pages_within_portal_group(b.pages)
                            elif all(_extract_page_fraction(p.text) is not None for p in b.pages):
                                b.pages = sorted(b.pages, key=lambda p: ((_extract_page_fraction(p.text) or (99, 99))[0], p.source_page_index))

                    total_subs = len(buckets)
                    slip_counter = 0
                    for sub_idx, sg in enumerate(buckets):
                        sub = _detect_doc_subtype(sg.pages[0]) if sg.pages else "generic"
                        if sub == "scanned_slip":
                            slip_counter += 1
                        sg.matched_index_row = r_idx
                        sg.index_row_order = float(r_idx) + sub_idx * 0.01
                        base_sno = str(row.get("s_no") or "").strip()
                        if total_subs > 1 and base_sno:
                            suffix = chr(97 + sub_idx) if sub_idx < 26 else str(sub_idx + 1)
                            sg.index_raw_prefix = f"{base_sno}{suffix}."
                        else:
                            sg.index_raw_prefix = str(row.get("raw_prefix") or "")
                        sg.index_particulars = _subtype_title(sg, str(row.get("particulars") or sg.title), slip_counter, total_subs)
                        sg.index_annexure = str(row.get("annexure") or "")
                        sg.index_has_numbering = bool(row.get("has_numbering"))
                        if sg.index_annexure and not sg.annexure_label and sg.role not in CORE_PLEADING_ROLES:
                            sg.annexure_label = sg.index_annexure
                        # Ensure matched non-core sub-documents in Mode A are classified as ANNEXURE so they receive stamps!
                        if total_subs > 1 and sg.role not in CORE_PLEADING_ROLES:
                            sg.role = "ANNEXURE"
                        ordered.append(sg)
                else:
                    label = row.get("annexure") or (f"S.No. {row['s_no']}" if row.get("s_no") else row["particulars"][:32])
                    missing_items.append({
                        "s_no": str(row.get("s_no") or ""),
                        "raw_prefix": str(row.get("raw_prefix") or ""),
                        "has_numbering": bool(row.get("has_numbering")),
                        "particulars": row["particulars"],
                        "annexure": row.get("annexure", ""),
                        "index_row_order": r_idx,
                    })
                    warnings.append({
                        "code": "MISSING_DOCUMENT",
                        "severity": "error",
                        "message": f"Missing Document listed in Index ({label}): {row['particulars']}",
                    })

            # Append unmatched extra evidence documents at the end (NEVER silently orphaned —
            # _build_canonical_manifest gives each its own Index row, Bookmark, and Annexure stamp!)
            extras = [g for g in other_groups if g.group_id not in used_gids]
            extras.sort(key=lambda g: (ROLE_HIERARCHY_RANK.get(g.role, 12), g.date_iso or "9999-99-99", g.title.lower()))
            for g in extras:
                g.is_extra = True
                if g.role not in CORE_PLEADING_ROLES:
                    g.role = "ANNEXURE"
                ordered.append(g)
                warnings.append({
                    "code": "EXTRA_DOCUMENT",
                    "severity": "warning",
                    "message": f"Needs Review — Extra / Not in Index: {g.title} ({', '.join(g.source_names)}). Included as its own Annexure at the end.",
                })

            return "index_first", ordered, missing_items, warnings

    # Mode B (No Index, or Index had no parseable rows): universal hierarchy sorting
    sorted_groups = sorted(
        other_groups,
        key=lambda g: (
            ROLE_HIERARCHY_RANK.get(g.role, 11),
            (g.date_iso or "9999-99-99") if g.role == "ANNEXURE" else "0000-00-00",
            g.annexure_label.lower(),
            g.title.lower(),
        ),
    )
    _assign_missing_annexure_labels(sorted_groups, style=annexure_style)

    # Flag unclassified files cleanly
    for g in sorted_groups:
        if g.role == "MISC_UNCLASSIFIED":
            warnings.append({
                "code": "UNCLASSIFIED",
                "severity": "info",
                "message": f"Unclassified document placed at end: {g.title}",
            })

    if index_groups:
        # Unparseable index still belongs first
        return "index_first", [index_groups[0]] + sorted_groups, missing_items, warnings
    return "hierarchy_auto_index", sorted_groups, missing_items, warnings


# -------------------- Public Step 1–4 Entrypoint: Analyze Bundle --------------------

def _rules_high_confidence(groups: List[DocumentGroup]) -> bool:
    """Skip redundant Gemini call when every page is digital and deterministic rules classified all groups cleanly."""
    if not groups:
        return True
    if any(p.is_scanned for g in groups for p in g.pages):
        return False
    if any(g.role == "MISC_UNCLASSIFIED" or g.confidence < 0.78 for g in groups):
        return False
    idx_groups = [g for g in groups if g.role == "INDEX"]
    if idx_groups and not any(p.extracted_index_rows for ig in idx_groups for p in ig.pages):
        return False
    return True


def analyze_legal_bundle(
    file_entries: Sequence[Dict[str, str]],
    *,
    use_ai: bool = True,
    annexure_style: str = "P",
    case_profile: str = "",
) -> Dict[str, Any]:
    """
    Analyze mixed uploaded PDFs/images, classify roles, detect duplicates, sort
    via Mode A (Index-First) or Mode B (Hierarchy + Auto-Index), and return a
    structured Sorting Audit Report.
    """
    pages = extract_bundle_pages(file_entries)
    groups = _segment_pages_into_groups(pages)
    dup_warnings = detect_duplicates(groups)

    ai_used = False
    ai_data: Dict[str, Any] = {}
    if use_ai and _rules_high_confidence(groups):
        logger.info(json.dumps({"event": "legal_sorter_ai_skipped_high_conf", "groups": len(groups)}))
    elif use_ai:
        ai_used, ai_data = _classify_with_gemini_batch(groups)
        if ai_used and isinstance(ai_data.get("groups"), list):
            by_id = {g.group_id: g for g in groups}
            for item in ai_data["groups"]:
                gid = str(item.get("group_id") or "")
                g = by_id.get(gid)
                if not g:
                    continue
                ai_role = str(item.get("role") or "").strip().upper()
                if ai_role in LEGAL_ROLES:
                    # Never let AI downgrade a high-confidence Core Pleading (INDEX, AUTHORIZATION, AFFIDAVIT, etc.)
                    if g.role in CORE_PLEADING_ROLES and g.confidence >= 0.90 and ai_role != g.role:
                        pass
                    else:
                        g.role = ai_role
                        g.confidence = 0.92
                ai_title = " ".join(str(item.get("title") or "").split()).strip()
                if ai_title:
                    g.title = ai_title[:95]
                ai_annex = " ".join(str(item.get("annexure_label") or "").split()).strip()
                if ai_annex and not g.annexure_label:
                    g.annexure_label = ai_annex[:30]
                ai_date = str(item.get("date") or "").strip()
                if ai_date and re.fullmatch(r"\d{4}-\d{2}-\d{2}", ai_date) and not g.date_iso:
                    iso, disp = _parse_date_to_iso(ai_date)
                    if iso:
                        g.date_iso, g.date_display = iso, disp
                ai_key = _collapse_spaced_digits(" ".join(str(item.get("group_key") or "").split()).strip())
                if ai_key:
                    if not g.group_key:
                        g.group_key = ai_key[:40]
                    for tk in _extract_record_tokens(f"{ai_key} {ai_title}", limit_chars=300):
                        rid = f"REF:{tk}"
                        if rid not in g.detected_ids:
                            g.detected_ids.append(rid)

    court_name = str(ai_data.get("court_name") or "").strip()
    case_title = str(ai_data.get("case_title") or "").strip()
    h_court, h_title = _extract_case_header_heuristic(groups)
    court_name = court_name or h_court
    case_title = case_title or h_title

    mode, ordered_groups, missing_items, sort_warnings = _sort_groups(
        groups,
        ai_index_rows=ai_data.get("index_rows") if isinstance(ai_data.get("index_rows"), list) else None,
        annexure_style=annexure_style,
    )

    filing_meta = extract_filing_metadata(
        ordered_groups,
        court_name=court_name,
        case_title=case_title,
        use_ai_fallback=use_ai,
    )
    court_name = filing_meta["court_name"] or court_name
    case_title = filing_meta["case_title"] or case_title
    compliance = compute_compliance_report(pages, ordered_groups)
    all_text_blob = "\n".join((p.text or "")[:1200] for p in pages if not p.is_duplicate)
    detected_case = detect_case_type(all_text_blob)
    active_profile_id = (case_profile or "").strip() or detected_case["id"]
    groups_meta_for_check = [
        {
            "role": g.role,
            "subtype": g.subtype or detect_document_subtype_key(g.pages[0].text if g.pages else "", g.source_names[0] if g.source_names else ""),
            "title": g.title,
            "source_names": g.source_names,
        }
        for g in ordered_groups
    ]
    case_checklist = check_bundle_against_profile(active_profile_id, groups_meta_for_check, all_text_blob)

    all_warnings = dup_warnings + sort_warnings
    for me in (compliance.get("missing_enclosures") or []):
        all_warnings.append({
            "code": "MISSING_ENCLOSURE",
            "severity": "warning",
            "message": f"Enclosure mentioned in pleading looks missing: {me['label']}",
        })
    duplicate_pages = [
        {
            "page_uid": p.page_uid,
            "source_name": p.source_name,
            "source_page": p.source_page_index + 1,
            "duplicate_of": p.duplicate_of,
            "reason": p.duplicate_reason,
        }
        for p in pages
        if p.is_duplicate
    ]

    # Build preview items with post-Index body page ranges (Index itself is unnumbered)
    items_out: List[Dict[str, Any]] = []
    cur_body_page = 1
    for g in ordered_groups:
        kept_pages = [p for p in g.pages if not p.is_duplicate]
        total_pages = len(g.pages)
        p_count = len(kept_pages)
        if g.role == "INDEX":
            p_start, p_end = 0, 0
            p_range = "Index"
        elif p_count > 0:
            p_start = cur_body_page
            p_end = cur_body_page + p_count - 1
            p_range = f"{p_start}" if p_start == p_end else f"{p_start}–{p_end}"
            cur_body_page += p_count
        else:
            p_start, p_end = 0, 0
            p_range = "Skipped (duplicate)"

        items_out.append({
            "group_id": g.group_id,
            "role": g.role,
            "role_label": ROLE_DISPLAY_LABELS.get(g.role, g.role),
            "subtype": g.subtype or detect_document_subtype_key(g.pages[0].text if g.pages else "", g.source_names[0] if g.source_names else ""),
            "title": g.title,
            "annexure_label": g.annexure_label,
            "date_iso": g.date_iso,
            "date_display": g.date_display,
            "group_key": g.group_key,
            "source_names": g.source_names,
            "total_pages": total_pages,
            "kept_pages": p_count,
            "duplicate_count": total_pages - p_count,
            "page_start": p_start,
            "page_end": p_end,
            "page_range": p_range,
            "is_extra": g.is_extra,
        })

    efiling_metadata = extract_efiling_metadata(
        pages,
        items_out,
        filing_meta=filing_meta,
        case_type_hint=detected_case.get("label", ""),
    )

    return {
        "mode": mode,
        "ai_used": ai_used,
        "court_name": court_name,
        "case_title": case_title,
        "filing_meta": filing_meta,
        "efiling_metadata": efiling_metadata,
        "compliance": compliance,
        "detected_case_type": detected_case,
        "case_checklist": case_checklist,
        "available_case_profiles": list_case_type_profiles_public(),
        "items": items_out,
        "missing_items": missing_items,
        "duplicates": duplicate_pages,
        "warnings": all_warnings,
        "_groups": ordered_groups,  # internal reference for build_sorted_filing_pdf
    }


# -------------------- Step 5: Court INDEX Generator & Final Merged PDF --------------------

_INDEX_LINK_COLOR = "#1B3B6F"  # Court-appropriate subtle dark navy for clickable INDEX rows


def _insert_link_text(
    page: fitz.Page,
    rect: fitz.Rect,
    text: str,
    *,
    fontsize: float = 10.5,
    bold: bool = False,
    align: str = "left",
    is_link: bool = False,
    line_height: float = 1.28,
) -> None:
    if not is_link:
        insert_rich_text(page, rect, text, fontsize=fontsize, bold=bold, align=align, line_height=line_height)
        return
    # Render subtle navy underlined hyperlink text that prints cleanly
    from .pdf_fonts import UNICODE_CSS, esc, get_font_archive
    arch = get_font_archive()
    weight = "700" if bold else "400"
    safe = esc(text).replace("\n", "<br/>")
    html = (
        f'<div style="font-size:{fontsize}pt;font-weight:{weight};'
        f'text-align:{align};color:{_INDEX_LINK_COLOR};line-height:{line_height};'
        f'text-decoration:underline;">{safe}</div>'
    )
    if arch is not None:
        page.insert_htmlbox(rect, html, css=UNICODE_CSS, archive=arch, overlay=True)
    else:
        page.insert_textbox(rect, str(text).replace("₹", "Rs. "), fontsize=fontsize, fontname="tibo" if bold else "tiro", color=(0.11, 0.23, 0.44))


def _order_pages_within_portal_group(pages: List[ExtractedPage]) -> List[ExtractedPage]:
    """
    Sort multi-page portal documents ONLY when the cluster contains portal sub-docs
    (portal_tracker / rti_form / action_history / status_report).
    Non-portal multi-page documents (MAIN_PLEADING, Affidavit, Notice, Agreement, etc.)
    STRICTLY preserve original page order unless every page carries an explicit 1/N fraction!
    """
    def _subdoc_rank(text: str) -> Optional[int]:
        head = (text or "")[:360].lower()
        if any(k in head for k in (
            "online rti request form", "online rti appeal form", "form details",
            "complaint code", "applicant's details", "track application status",
        )):
            return 0
        if "action history" in head:
            return 1
        if any(k in head for k in (
            "application status form", "online rti application status",
            "status report", "print status", "details of application status",
        )):
            return 2
        return None

    has_portal_subdoc = any(
        (_detect_doc_subtype(pg) == "portal_tracker" or _subdoc_rank(pg.text) is not None)
        for pg in pages
    )
    if not has_portal_subdoc:
        # Strictly preserve original order (or explicit 1/N fractions if present on every page)
        if pages and all(_extract_page_fraction(pg.text) is not None for pg in pages):
            return sorted(pages, key=lambda pg: ((_extract_page_fraction(pg.text) or (99, 99))[0], pg.source_page_index))
        return sorted(pages, key=lambda pg: (pg.file_id, pg.source_page_index))

    # First pass: determine each page's subdoc rank, inheriting rank across continuation pages (e.g. 2/2)
    items: List[Tuple[int, str, int, int, ExtractedPage]] = []
    # Keep track of active subdoc rank per source file AND global previous rank when merged into 1 PDF
    prev_rank = 3
    prev_file = ""
    prev_frac: Optional[Tuple[int, int]] = None
    for idx, pg in enumerate(pages):
        own_rank = _subdoc_rank(pg.text)
        frac = _extract_page_fraction(pg.text)
        if own_rank is not None:
            rank = own_rank
        elif prev_frac and frac and frac[1] == prev_frac[1] and frac[0] == prev_frac[0] + 1 and pg.file_id == prev_file:
            rank = prev_rank
        else:
            # Also check if a continuation page starts mid-numbered item (e.g. "5. Please provide...")
            first_ln = next((ln.strip() for ln in (pg.text or "").splitlines() if ln.strip()), "")
            if first_ln and (first_ln[0].islower() or re.match(r"^\d{1,2}\.\s+[A-Z]", first_ln)):
                rank = prev_rank if pg.file_id == prev_file else 3
            else:
                rank = 3
        page_num = frac[0] if frac else (idx + 1)
        items.append((rank, pg.source_name, page_num, pg.source_page_index, pg))
        prev_rank = rank
        prev_file = pg.file_id
        prev_frac = frac

    items.sort(key=lambda tup: (tup[0], tup[1], tup[2], tup[3]))
    return [tup[4] for tup in items]


def _render_index_pdf_doc(
    rows: List[Dict[str, Any]],
    *,
    court_name: str = "",
    case_title: str = "",
    fill_place_date: bool = False,
    index_place: str = "Delhi",
) -> Tuple[fitz.Document, List[Dict[str, Any]]]:
    """
    Generate a clean, unbranded A4 Court INDEX PDF dynamically scaling typography
    (9.5 -> 8.8 -> 8.0 -> 7.4 pt) so up to ~14-16 rows fit cleanly on ONE single A4 page,
    with every S.No. entry contained inside one single bordered row (zero orphan splits).
    """
    doc = fitz.open()
    link_specs: List[Dict[str, Any]] = []
    ml, mr, mt, mb = 42.0, 40.0, 42.0, 40.0
    table_w = A4_WIDTH_PT - ml - mr
    col_w = [36.0, table_w - 36.0 - 94.0 - 58.0, 94.0, 58.0]
    col_x = [ml, ml + col_w[0], ml + col_w[0] + col_w[1], ml + col_w[0] + col_w[1] + col_w[2]]
    headers = ["S.No.", "PARTICULARS / DOCUMENT", "ANNEXURE", "PAGE NO."]

    heading = f"BEFORE THE HON'BLE {court_name.upper()}" if court_name else "BEFORE THE HON'BLE COURT / TRIBUNAL"
    hh = estimate_block_height(heading, table_w, fontsize=12.0, line_height=1.22) + 2
    ch = estimate_block_height(case_title, table_w, fontsize=10.5, line_height=1.20) + 2 if case_title else 0.0
    header_block_h = hh + 3.0 + (ch + 4.0 if case_title else 0.0) + 24.0
    hdr_row_h = 22.0

    # Dynamic single-page auto-fit ladder: (fs_part, fs_meta, line_height, pad_y, min_row_h, sig_reserve)
    style_ladder = [
        (9.5, 9.0, 1.24, 5.0, 22.0, 52.0),
        (8.8, 8.3, 1.20, 4.0, 19.0, 46.0),
        (8.0, 7.6, 1.18, 3.0, 16.5, 42.0),
        (7.4, 7.0, 1.15, 2.5, 14.5, 38.0),
    ]
    chosen_style = style_ladder[-1]
    avail_for_rows = A4_HEIGHT_PT - mt - mb - header_block_h - hdr_row_h
    for tier in style_ladder:
        fs_p, _, lh_p, pad_y, min_h, sig_res = tier
        est_sum = sum(
            max(
                min_h,
                estimate_block_height(
                    " ".join(str(r.get("particulars") or "").split()).strip(),
                    col_w[1] - 12.0,
                    fontsize=fs_p,
                    line_height=lh_p,
                ) + pad_y * 2,
            )
            for r in rows
        )
        if est_sum + sig_res <= avail_for_rows:
            chosen_style = tier
            break

    fs_part, fs_meta, lh_part, pad_y, min_row_h, sig_reserve = chosen_style

    def _draw_table_header(pg: fitz.Page, y_top: float) -> float:
        pg.draw_rect(fitz.Rect(ml, y_top, ml + table_w, y_top + hdr_row_h), color=(0, 0, 0), fill=(0.94, 0.94, 0.94), width=0.8)
        for ci, label in enumerate(headers):
            if ci > 0:
                pg.draw_line((col_x[ci], y_top), (col_x[ci], y_top + hdr_row_h), color=(0, 0, 0), width=0.7)
            align = "left" if ci == 1 else "center"
            pad = 6.0 if ci == 1 else 2.0
            insert_rich_text(pg, fitz.Rect(col_x[ci] + pad, y_top + 5, col_x[ci] + col_w[ci] - pad, y_top + hdr_row_h), label, fontsize=min(9.5, fs_meta + 0.5), bold=True, align=align)
        return y_top + hdr_row_h

    page = doc.new_page(width=A4_WIDTH_PT, height=A4_HEIGHT_PT)
    page_idx = 0
    y = mt

    insert_rich_text(page, fitz.Rect(ml, y, ml + table_w, y + hh), heading, fontsize=12.0, bold=True, align="center", line_height=1.22)
    y += hh + 3.0

    if case_title:
        insert_rich_text(page, fitz.Rect(ml, y, ml + table_w, y + ch), case_title, fontsize=10.5, bold=True, align="center", line_height=1.20)
        y += ch + 4.0

    insert_rich_text(page, fitz.Rect(ml, y, ml + table_w, y + 19), "INDEX", fontsize=12.5, bold=True, align="center")
    page.draw_line((A4_WIDTH_PT / 2 - 22, y + 16), (A4_WIDTH_PT / 2 + 22, y + 16), color=(0, 0, 0), width=0.9)
    y += 24.0

    y = _draw_table_header(page, y)

    for r in rows:
        part_txt = " ".join(str(r.get("particulars") or "").split()).strip()
        annex_txt = " ".join(str(r.get("annexure") or "").split()).strip()
        page_txt = " ".join(str(r.get("page_no") or "").split()).strip()
        target_p1 = r.get("target_page_1based")
        clickable = isinstance(target_p1, int) and target_p1 >= 1

        row_h = max(
            min_row_h,
            estimate_block_height(part_txt, col_w[1] - 12.0, fontsize=fs_part, line_height=lh_part) + pad_y * 2,
        )
        if y + row_h > A4_HEIGHT_PT - mb - sig_reserve:
            page = doc.new_page(width=A4_WIDTH_PT, height=A4_HEIGHT_PT)
            page_idx += 1
            y = _draw_table_header(page, mt)

        page.draw_rect(fitz.Rect(ml, y, ml + table_w, y + row_h), color=(0, 0, 0), width=0.6)
        for ci in range(1, 4):
            page.draw_line((col_x[ci], y), (col_x[ci], y + row_h), color=(0, 0, 0), width=0.5)

        r_sno = fitz.Rect(col_x[0] + 2, y + pad_y, col_x[0] + col_w[0] - 2, y + row_h - 1.5)
        r_part = fitz.Rect(col_x[1] + 6, y + pad_y, col_x[1] + col_w[1] - 6, y + row_h - 1.5)
        r_annex = fitz.Rect(col_x[2] + 2, y + pad_y, col_x[2] + col_w[2] - 2, y + row_h - 1.5)
        r_page = fitz.Rect(col_x[3] + 2, y + pad_y, col_x[3] + col_w[3] - 2, y + row_h - 1.5)

        insert_rich_text(page, r_sno, str(r.get("s_no", "") or "—"), fontsize=fs_meta, align="center", line_height=lh_part)
        _insert_link_text(page, r_part, part_txt, fontsize=fs_part, align="left", is_link=clickable, line_height=lh_part)
        _insert_link_text(page, r_annex, annex_txt or "—", fontsize=max(6.8, fs_meta - 0.3), align="center", is_link=bool(clickable and annex_txt), line_height=lh_part)
        _insert_link_text(page, r_page, page_txt, fontsize=fs_meta, bold=True, align="center", is_link=clickable, line_height=lh_part)

        if clickable:
            link_specs.append({"index_page": page_idx, "rect": fitz.Rect(col_x[1] + 2, y + 1, col_x[1] + col_w[1] - 2, y + row_h - 1), "target_page_1based": target_p1, "cell": "particulars"})
            if annex_txt:
                link_specs.append({"index_page": page_idx, "rect": fitz.Rect(col_x[2] + 1, y + 1, col_x[2] + col_w[2] - 1, y + row_h - 1), "target_page_1based": target_p1, "cell": "annexure"})
            link_specs.append({"index_page": page_idx, "rect": fitz.Rect(col_x[3] + 1, y + 1, col_x[3] + col_w[3] - 1, y + row_h - 1), "target_page_1based": target_p1, "cell": "page_no"})

        y += row_h

    # Signature footer block at bottom of last Index page
    sig_y = max(y + 18.0, A4_HEIGHT_PT - mb - 34.0)
    if sig_y > A4_HEIGHT_PT - mb - 18.0:
        page = doc.new_page(width=A4_WIDTH_PT, height=A4_HEIGHT_PT)
        sig_y = mt + 20.0
    if fill_place_date:
        clean_place = " ".join(str(index_place or "Delhi").split()).strip()[:48] or "Delhi"
        today_str = datetime.now().strftime("%d/%m/%Y")
        footer_left = f"Place: {clean_place}\nDate: {today_str}"
    else:
        footer_left = "Place:\nDate:"
    insert_rich_text(page, fitz.Rect(ml, sig_y, ml + 220, sig_y + 34), footer_left, fontsize=9.8, align="left", line_height=1.35)
    insert_rich_text(page, fitz.Rect(ml + table_w - 230, sig_y, ml + table_w, sig_y + 34), "Advocate / Petitioner\n(Signature)", fontsize=9.8, bold=True, align="right", line_height=1.35)
    return doc, link_specs


def _format_index_bookmark_title(g: DocumentGroup) -> str:
    """
    Strictly preserve the uploaded INDEX row's exact numbering style & title:
    - Numbered row (e.g. '1.', 'II.', 'A.'): keep exact prefix verbatim.
    - Unnumbered row: use exact title verbatim — NEVER invent fake '1.', '2.' prefixes.
    """
    part = " ".join((g.index_particulars or g.title).split()).strip()
    annex = (g.index_annexure or g.annexure_label or "").strip()
    if annex and annex.lower() not in part.lower():
        title = f"{part} ({annex})"
    else:
        title = part

    if g.index_has_numbering and g.index_raw_prefix:
        prefix = g.index_raw_prefix.strip()
        if not title.lower().startswith(prefix.lower()):
            return f"{prefix} {title}"[:160]
    return title[:160]


def _overlay_links_on_uploaded_index(
    out_doc: fitz.Document,
    index_page_count: int,
    matched_targets: List[Tuple[DocumentGroup, int]],
) -> int:
    """
    For Mode A with replace_index=False, search the uploaded INDEX page(s) using
    PyMuPDF search_for() and overlay invisible clickable LINK_GOTO rectangles.
    Returns number of link overlays inserted.
    """
    added = 0
    for g, target_p1 in matched_targets:
        target_p0 = target_p1 - 1
        candidates: List[str] = []
        part = (g.index_particulars or g.title).strip()
        if part:
            candidates.append(part)
            # Also try the first 4 words in case of line-wrapping across the cell
            words = part.split()
            if len(words) >= 3:
                candidates.append(" ".join(words[:4]))
        if g.index_annexure:
            candidates.append(g.index_annexure.strip())

        for p_idx in range(min(index_page_count, len(out_doc))):
            pg = out_doc[p_idx]
            matched_on_row = False
            for needle in candidates:
                if len(needle) < 2:
                    continue
                hits = pg.search_for(needle)
                if hits:
                    for rect in hits[:2]:
                        pad_rect = fitz.Rect(rect.x0 - 2, rect.y0 - 1, rect.x1 + 2, rect.y1 + 1)
                        pg.insert_link({
                            "kind": fitz.LINK_GOTO,
                            "from": pad_rect,
                            "page": target_p0,
                            "to": fitz.Point(0, 0),
                        })
                        added += 1
                    matched_on_row = True
                    # Do not over-overlay duplicate fallback phrase when exact text already hit
                    if needle == part:
                        break
            if matched_on_row:
                break
    return added


def _visual_insert_text(page: fitz.Page, vx: float, vy: float, text: str, **kwargs) -> None:
    """Insert text in VISUAL page coordinates regardless of PDF rotation (0/90/180/270)."""
    rot = int(page.rotation or 0) % 360
    if rot == 0:
        page.insert_text(fitz.Point(vx, vy), text, **kwargs)
    else:
        pt = fitz.Point(vx, vy) * page.derotation_matrix
        page.insert_text(pt, text, rotate=rot, **kwargs)


def _visual_draw_rect(page: fitz.Page, visual_rect: fitz.Rect, **kwargs) -> None:
    """Draw rectangle in VISUAL page coordinates regardless of PDF rotation (0/90/180/270)."""
    rot = int(page.rotation or 0) % 360
    if rot == 0:
        page.draw_rect(visual_rect, **kwargs)
    else:
        p1 = fitz.Point(visual_rect.x0, visual_rect.y0) * page.derotation_matrix
        p2 = fitz.Point(visual_rect.x1, visual_rect.y1) * page.derotation_matrix
        unrot = fitz.Rect(min(p1.x, p2.x), min(p1.y, p2.y), max(p1.x, p2.x), max(p1.y, p2.y))
        page.draw_rect(unrot, **kwargs)


def _stamp_page_number(page: fitz.Page, current: int, total: int, bates_prefix: str = "") -> None:
    """Render tiny, transparent, non-obstructive page number or Bates stamp in VISUAL top-right margin (all rotations)."""
    clean_bates = re.sub(r"[^A-Za-z0-9\-_]", "", (bates_prefix or "").strip())[:12]
    label = f"{clean_bates}{current:03d}" if clean_bates else f"Page {current} of {total}"
    w = page.rect.width
    fs = 8.5
    fontname = "helv"
    tw = fitz.get_text_length(label, fontname=fontname, fontsize=fs)
    x = max(14.0, w - 14.0 - tw)
    y = 13.5  # Safe top margin strip (<= 18pt height), zero background rectangle
    _visual_insert_text(
        page,
        x,
        y,
        label,
        fontsize=fs,
        fontname=fontname,
        color=(0.133, 0.133, 0.133),  # #222222
    )


def _stamp_true_copy_mark(page: fitz.Page, style: str = "corner") -> None:
    """Stamp subtle 'TRUE COPY' mark ONLY on Annexure pages (corner bottom-right or faint diagonal)."""
    st = (style or "corner").strip().lower()
    w, h = page.rect.width, page.rect.height
    if st == "diagonal":
        rot = int(page.rotation or 0) % 360
        cx, cy = w * 0.5, h * 0.5
        if rot == 0:
            page.insert_text(
                fitz.Point(cx - 88, cy + 36),
                "TRUE COPY",
                fontsize=34,
                fontname="hebo",
                color=(0.76, 0.78, 0.82),
                morph=(fitz.Point(cx, cy), fitz.Matrix(35)),
                overlay=True,
            )
        else:
            pt = fitz.Point(cx - 72, cy) * page.derotation_matrix
            page.insert_text(
                pt,
                "TRUE COPY",
                fontsize=28,
                fontname="hebo",
                color=(0.76, 0.78, 0.82),
                rotate=rot,
                overlay=True,
            )
        return
    # Default: crisp opaque white pill box at bottom-right shifted ABOVE any footer URL / text
    label = "TRUE COPY"
    fs = 7.6
    fontname = "hebo"
    tw = fitz.get_text_length(label, fontname=fontname, fontsize=fs)
    pad_x, box_h = 6.0, 14.0
    x1 = w - 16.0
    x0 = max(16.0, x1 - tw - pad_x * 2)
    y0 = max(44.0, h - 28.0)
    try:
        # Lift stamp above any footer URLs / table text in bottom-right corner
        rot_mat = page.rotation_matrix
        collision_top = y0
        for blk in page.get_text("blocks"):
            vr = fitz.Rect(blk[:4]) * rot_mat
            # Lift above ANY footer URL / line in the bottom strip (not only narrow corner x0..x1)
            if vr.y1 >= h - 54.0 and vr.y0 <= y0 + box_h + 2 and vr.x1 >= w * 0.25:
                collision_top = min(collision_top, vr.y0 - box_h - 4.0)
        if collision_top < y0:
            y0 = max(48.0, collision_top)
    except Exception:
        pass
    rect = fitz.Rect(x0, y0, x1, y0 + box_h)
    _visual_draw_rect(page, rect, color=(0.20, 0.24, 0.32), fill=(1, 1, 1), fill_opacity=0.92, width=0.65, radius=0.22)
    _visual_insert_text(page, x0 + pad_x, y0 + 9.8, label, fontsize=fs, fontname=fontname, color=(0.20, 0.24, 0.32))


def _stamp_case_header(page: fitz.Page, case_header: str) -> None:
    """Render optional minimal top-left case number header opposite the page number (all rotations)."""
    clean = " ".join(str(case_header or "").split()).strip()[:64]
    if not clean:
        return
    _visual_insert_text(
        page,
        14.0,
        13.5,
        clean,
        fontsize=8.0,
        fontname="helv",
        color=(0.25, 0.28, 0.33),
    )


def _stamp_annexure_badge(page: fitz.Page, label: str) -> None:
    """Stamp ANNEXURE P-1 / R-1 / D-1 cleanly at VISUAL top-right well below y=13.5 page number (all rotations)."""
    clean = " ".join(str(label or "").upper().split()).strip()[:28]
    if not clean:
        return
    if not clean.startswith("ANNEXURE"):
        clean = f"ANNEXURE {clean}"
    fs = 8.4
    fontname = "hebo"
    tw = fitz.get_text_length(clean, fontname=fontname, fontsize=fs)
    pad_x, box_h = 6.0, 14.5
    x1 = page.rect.width - 14.0
    x0 = max(14.0, x1 - tw - pad_x * 2)
    y0 = 22.0  # Clean gap below y=13.5 page number baseline (text baseline at y=32.2, inside y<=45)
    rect = fitz.Rect(x0, y0, x1, y0 + box_h)
    _visual_draw_rect(page, rect, color=(0.12, 0.16, 0.24), fill=(1, 1, 1), fill_opacity=0.92, width=0.75)
    _visual_insert_text(page, x0 + pad_x, y0 + 10.2, clean, fontsize=fs, fontname=fontname, color=(0.12, 0.16, 0.24))


def _apply_ocr_text_layer_if_available(
    out_doc: fitz.Document,
    scanned_page_indices: List[int],
    requested_lang: str = "eng+hin",
) -> str:
    """
    Add invisible searchable text layer to scanned pages using Tesseract (if installed).
    Supports Hindi (Devanagari) via `eng+hin` with graceful fallback to `eng` or skip.
    Never crashes when Tesseract binary or Hindi traineddata is missing (e.g. Render free tier).
    """
    if not scanned_page_indices:
        return ""
    st = check_tesseract_status()
    if not st.get("available"):
        return f"OCR skipped: Tesseract is not installed on this server ({st.get('message', 'unavailable')})."
    langs = st.get("langs") or []
    req = (requested_lang or "eng+hin").strip().lower()
    note_prefix = ""
    if "hin" in req and "hin" in langs and "eng" in langs:
        lang = "eng+hin"
    elif "hin" in req and "hin" in langs and req == "hin":
        lang = "hin"
    elif "eng" in langs:
        lang = "eng"
        if "hin" in req:
            note_prefix = "Hindi OCR traineddata not installed; fell back to English. "
    else:
        lang = langs[0] if langs else "eng"
        if "hin" in req:
            note_prefix = "Hindi OCR traineddata not installed; "
    ocr_done = 0
    for p_idx in scanned_page_indices:
        if not (0 <= p_idx < len(out_doc)):
            continue
        try:
            pg = out_doc[p_idx]
            pix = pg.get_pixmap(dpi=180, alpha=False)
            pil_im = Image.frombytes("RGB", [pix.width, pix.height], pix.samples)
            ocr_pdf_bytes = pytesseract.image_to_pdf_or_hocr(pil_im, extension="pdf", lang=lang)
            ocr_doc = fitz.open("pdf", ocr_pdf_bytes)
            try:
                if len(ocr_doc) > 0:
                    # Insert invisible text layer on top without altering visual scan
                    txt = ocr_doc[0].get_text("words")
                    sx = pg.rect.width / max(1.0, ocr_doc[0].rect.width)
                    sy = pg.rect.height / max(1.0, ocr_doc[0].rect.height)
                    for x0, y0, x1, y1, word, *_ in txt:
                        fs = max(4.0, (y1 - y0) * sy * 0.85)
                        pg.insert_text(
                            fitz.Point(x0 * sx, y1 * sy),
                            word,
                            fontsize=fs,
                            render_mode=3,  # Invisible searchable text
                        )
                    ocr_done += 1
            finally:
                ocr_doc.close()
        except Exception as exc:
            logger.warning(json.dumps({"event": "legal_sorter_ocr_page_skip", "error": exc.__class__.__name__}))
    return f"{note_prefix}Searchable OCR applied to {ocr_done}/{len(scanned_page_indices)} scanned page(s) ({lang})."


def compress_pdf_to_target(pdf_path: str, target_mb: float) -> Tuple[bool, float, str]:
    """
    Target-size PDF compressor preserving vector text 100% intact.
    Progressively re-encodes heavy embedded raster images via PyMuPDF + Pillow until <= target_mb.
    """
    if not target_mb or target_mb <= 0 or not os.path.exists(pdf_path):
        return False, 0.0, ""
    orig_bytes = os.path.getsize(pdf_path)
    orig_mb = orig_bytes / (1024 * 1024)
    if orig_mb <= target_mb * 0.98:
        return False, round(orig_mb, 2), f"Already within {target_mb:g} MB limit ({orig_mb:.2f} MB)."

    passes = [
        (1400, 68, False),  # ~150 DPI balanced RGB JPEG
        (1150, 54, True),   # ~130 DPI grayscale JPEG
        (950, 42, True),    # ~110 DPI compact grayscale JPEG
    ]
    best_path = pdf_path
    best_bytes = orig_bytes
    temp_candidates: List[str] = []

    try:
        for max_dim, quality, grayscale in passes:
            cand_path = f"{pdf_path}.c_{max_dim}_{quality}.tmp"
            temp_candidates.append(cand_path)
            doc = fitz.open(pdf_path)
            try:
                seen_xrefs: set[int] = set()
                for page in doc:
                    for img_info in page.get_images(full=True):
                        xref = img_info[0]
                        if xref in seen_xrefs:
                            continue
                        seen_xrefs.add(xref)
                        try:
                            extracted = doc.extract_image(xref)
                            raw_bytes = extracted.get("image") or b""
                            if len(raw_bytes) < 40 * 1024:
                                continue
                            with Image.open(io.BytesIO(raw_bytes)) as im:
                                im = im.convert("L") if grayscale else im.convert("RGB")
                                w, h = im.size
                                if max(w, h) > max_dim:
                                    ratio = max_dim / float(max(w, h))
                                    im = im.resize((max(1, int(w * ratio)), max(1, int(h * ratio))), Image.Resampling.LANCZOS)
                                buf = io.BytesIO()
                                im.save(buf, format="JPEG", quality=quality, optimize=True)
                                new_bytes = buf.getvalue()
                            if len(new_bytes) < len(raw_bytes) * 0.92:
                                page.replace_image(xref, stream=new_bytes)
                        except Exception:
                            continue
                doc.save(cand_path, garbage=4, deflate=True, clean=True)
            finally:
                doc.close()

            if os.path.exists(cand_path):
                sz = os.path.getsize(cand_path)
                if sz < best_bytes:
                    best_bytes = sz
                    best_path = cand_path
                if (best_bytes / (1024 * 1024)) <= target_mb:
                    break

        if best_path != pdf_path and best_bytes < orig_bytes:
            os.replace(best_path, pdf_path)
            final_mb = round(best_bytes / (1024 * 1024), 2)
            note = f"Compressed from {orig_mb:.2f} MB to {final_mb:.2f} MB."
            if final_mb > target_mb:
                note += f" Still above {target_mb:g} MB court limit — consider splitting into volumes."
            return True, final_mb, note
        return False, round(orig_mb, 2), f"Could not reduce further ({orig_mb:.2f} MB)."
    finally:
        for tp in temp_candidates:
            if tp != pdf_path and os.path.exists(tp):
                try:
                    os.remove(tp)
                except OSError:
                    pass


def _insert_source_page_lossless(out_doc: fitz.Document, src_cache: Dict[str, fitz.Document], pg: ExtractedPage) -> None:
    if pg.is_pdf:
        src = src_cache.get(pg.source_path)
        if src is None:
            src = fitz.open(pg.source_path)
            src_cache[pg.source_path] = src
        out_doc.insert_pdf(src, from_page=pg.source_page_index, to_page=pg.source_page_index)
    else:
        a4_page = out_doc.new_page(width=A4_WIDTH_PT, height=A4_HEIGHT_PT)
        margin = 28.0
        target = fitz.Rect(margin, margin, A4_WIDTH_PT - margin, A4_HEIGHT_PT - margin)
        with Image.open(pg.source_path) as im:
            rgb = ImageOps.exif_transpose(im).convert("RGB")
            buf = io.BytesIO()
            rgb.save(buf, format="JPEG", quality=88)
            a4_page.insert_image(target, stream=buf.getvalue(), keep_proportion=True)


def _canonical_annexure_code(raw: str) -> str:
    """Normalize an annexure code to uppercase e.g. 'ANNEXURE P-1', 'ANNEXURE B', 'ANNEXURE R-2'."""
    s = " ".join(str(raw or "").upper().split()).strip()
    if not s:
        return ""
    if not s.startswith("ANNEXURE"):
        s = re.sub(r"^ANNEX\.?\s*", "", s).strip()
        s = f"ANNEXURE {s}"
    return s[:28]


def _strip_annexure_mentions(title: str, annex_code: str) -> str:
    """Strip duplicated annexure prefix/suffix from a title so manifest labels never double-print it."""
    s = " ".join(str(title or "").split()).strip()
    if annex_code:
        # Remove leading "ANNEXURE P-1:" / "Annexure B -"
        s = re.sub(r"^\s*annex(?:ure)?[\s\.\-:]*[a-z0-9\-]+\s*[:\-—]\s*", "", s, flags=re.I).strip()
        # Remove trailing "(Annexure B)"
        s = re.sub(rf"\s*\(\s*{re.escape(annex_code)}\s*\)\s*$", "", s, flags=re.I).strip()
        s = re.sub(r"\s*\(\s*annex(?:ure)?[\s\.\-:]*[a-z0-9\-]+\s*\)\s*$", "", s, flags=re.I).strip()
    return s or "Document"


def _build_canonical_manifest(
    body_groups: List[DocumentGroup],
    missing_items: Optional[List[Dict[str, Any]]],
    *,
    index_page_count: int,
    strict_index_only: bool,
    stamp_annexures: bool,
    prefix_clean: str,
) -> List[Dict[str, Any]]:
    """
    SINGLE SOURCE OF TRUTH driving:
      1. Index table row (exact display_title + annexure_code + post-Index body_range)
      2. PDF outline Bookmark (exact_label == Index row label + physical start_page)
      3. On-page Annexure Stamp (annexure_code on stamp_page_idx0, NEVER on Core Pleadings!)
    """
    cur = index_page_count + 1
    group_phys: Dict[str, Tuple[int, int]] = {}
    for g in body_groups:
        p_start = cur
        p_end = cur + len(g.pages) - 1
        group_phys[g.group_id] = (p_start, p_end)
        cur = p_end + 1

    # Assign UNIQUE annexure codes strictly to non-core supporting annexures (NEVER Core Pleadings, ZERO duplicates!)
    # Includes unmatched extra evidence groups so ZERO silent orphan pages exist anywhere in the output PDF.
    row_sub_counts: Dict[int, int] = {}
    for g in body_groups:
        if g.role not in CORE_PLEADING_ROLES and g.matched_index_row is not None:
            row_sub_counts[g.matched_index_row] = row_sub_counts.get(g.matched_index_row, 0) + 1
    row_sub_seen: Dict[int, int] = {}
    used_codes: set[str] = set()
    group_annex_code: Dict[str, str] = {}
    annex_seq = 0
    extra_seq = 0
    for g in body_groups:
        is_core = g.role in CORE_PLEADING_ROLES
        if is_core:
            group_annex_code[g.group_id] = ""
            continue
        is_annex = (g.role == "ANNEXURE") or bool(g.annexure_label) or bool(g.index_annexure) or bool(g.is_extra)
        if not is_annex:
            group_annex_code[g.group_id] = ""
            continue
        if stamp_annexures and prefix_clean in ("P", "R"):
            annex_seq += 1
            cand = f"ANNEXURE {prefix_clean}-{annex_seq}"
        else:
            raw_code = (g.index_annexure or g.annexure_label) if strict_index_only else g.annexure_label
            if raw_code:
                base_code = _canonical_annexure_code(raw_code)
                if strict_index_only and g.matched_index_row is not None and row_sub_counts.get(g.matched_index_row, 1) > 1:
                    sub_n = row_sub_seen.get(g.matched_index_row, 0) + 1
                    row_sub_seen[g.matched_index_row] = sub_n
                    cand = f"{base_code}-{sub_n}"
                else:
                    cand = base_code
            elif not strict_index_only:
                annex_seq += 1
                cand = f"ANNEXURE {prefix_clean}-{annex_seq}"
            elif g.is_extra or g.matched_index_row is None:
                # Zero silent orphan pages: assign a clean unique Annexure code to extra unmatched evidence
                extra_seq += 1
                cand = f"ANNEXURE ADDL-{extra_seq}"
            else:
                # Strict Mode A: do not invent an Annexure label if the uploaded Index row had none
                cand = ""
        # Final uniqueness guarantee: NEVER emit duplicate ANNEXURE codes!
        if cand:
            uniq = cand
            dup_n = 2
            while uniq in used_codes:
                uniq = f"{cand}-{dup_n}"
                dup_n += 1
            used_codes.add(uniq)
            cand = uniq
        group_annex_code[g.group_id] = cand

    manifest: List[Dict[str, Any]] = []
    if strict_index_only:
        combined: List[Tuple[float, Dict[str, Any]]] = []
        max_row_ord = 0.0
        has_any_numbered = any(g.index_has_numbering for g in body_groups if g.matched_index_row is not None)
        for g in body_groups:
            if g.matched_index_row is None:
                continue
            r_ord = float(g.index_row_order) if g.index_row_order is not None else 999.0
            max_row_ord = max(max_row_ord, r_ord)
            p_start, p_end = group_phys[g.group_id]
            b_start = p_start - index_page_count
            b_end = p_end - index_page_count
            b_range = f"{b_start}" if b_start == b_end else f"{b_start}–{b_end}"
            is_core = g.role in CORE_PLEADING_ROLES
            annex_code = group_annex_code.get(g.group_id, "")
            # Core Pleadings (e.g. AUTHORIZATION / Letter of Authorization) are NEVER stamped as Annexures,
            # so keep their Index ANNEXURE column blank ('—') in strict 1:1 sync with on-page stamps!
            stamp_code = "" if is_core else annex_code
            index_annex_col = "" if is_core else (stamp_code or (_canonical_annexure_code(g.index_annexure) if g.index_annexure else ""))
            raw_title = " ".join((g.index_particulars or g.title).split()).strip()
            clean_title = _strip_annexure_mentions(raw_title, index_annex_col or g.index_annexure)
            display_title = f"{stamp_code}: {clean_title}" if stamp_code else clean_title
            s_no_disp = g.index_raw_prefix.rstrip(".") if g.index_has_numbering else ""
            if g.index_has_numbering and g.index_raw_prefix:
                prefix = g.index_raw_prefix.strip()
                exact_label = display_title if display_title.lower().startswith(prefix.lower()) else f"{prefix} {display_title}"
            else:
                exact_label = display_title

            combined.append((
                r_ord,
                {
                    "group_id": g.group_id,
                    "role": g.role,
                    "is_core_pleading": is_core,
                    "is_annexure": bool(stamp_code),
                    "is_missing": False,
                    "needs_review": False,
                    "s_no": s_no_disp,
                    "title": clean_title[:160],
                    "display_title": display_title[:180],
                    "exact_label": exact_label[:180],
                    "annexure_code": stamp_code,
                    "index_annexure_col": index_annex_col,
                    "body_start": b_start,
                    "body_end": b_end,
                    "body_range": b_range,
                    "start_page": p_start,
                    "end_page": p_end,
                    "stamp_page_idx0": (p_start - 1) if (stamp_annexures and stamp_code) else None,
                },
            ))
        for mi in (missing_items or []):
            m_ord = float(mi.get("index_row_order", 998))
            max_row_ord = max(max_row_ord, m_ord)
            m_annex = _canonical_annexure_code(str(mi.get("annexure") or "")) if mi.get("annexure") else ""
            m_part = _strip_annexure_mentions(str(mi.get("particulars") or ""), m_annex)
            combined.append((
                m_ord,
                {
                    "group_id": "",
                    "role": "MISSING",
                    "is_core_pleading": False,
                    "is_annexure": False,
                    "is_missing": True,
                    "needs_review": True,
                    "s_no": str(mi.get("s_no") or ""),
                    "title": m_part,
                    "display_title": f"{m_part} [MISSING — NOT UPLOADED]",
                    "exact_label": f"{m_part} [MISSING — NOT UPLOADED]",
                    "annexure_code": "",
                    "index_annexure_col": m_annex,
                    "body_start": None,
                    "body_end": None,
                    "body_range": "Missing",
                    "start_page": None,
                    "end_page": None,
                    "stamp_page_idx0": None,
                },
            ))
        # Append unmatched extra evidence pages strictly AFTER all Index rows (ZERO silent orphan pages!)
        extra_idx = 0
        for g in body_groups:
            if g.matched_index_row is not None or g.role in CORE_PLEADING_ROLES:
                continue
            extra_idx += 1
            p_start, p_end = group_phys[g.group_id]
            b_start = p_start - index_page_count
            b_end = p_end - index_page_count
            b_range = f"{b_start}" if b_start == b_end else f"{b_start}–{b_end}"
            annex_code = group_annex_code.get(g.group_id, "")
            raw_title = " ".join((g.title or "Additional Document").split()).strip()
            clean_title = _strip_annexure_mentions(raw_title, annex_code)
            display_title = f"{annex_code}: {clean_title}" if annex_code else clean_title
            s_no_disp = f"E{extra_idx}" if has_any_numbered else ""
            exact_label = f"{s_no_disp}. {display_title}" if s_no_disp else display_title
            combined.append((
                max_row_ord + 1.0 + extra_idx * 0.01,
                {
                    "group_id": g.group_id,
                    "role": "ANNEXURE",
                    "is_core_pleading": False,
                    "is_annexure": bool(annex_code),
                    "is_missing": False,
                    "needs_review": True,
                    "s_no": s_no_disp,
                    "title": clean_title[:160],
                    "display_title": display_title[:180],
                    "exact_label": exact_label[:180],
                    "annexure_code": annex_code,
                    "index_annexure_col": annex_code,
                    "body_start": b_start,
                    "body_end": b_end,
                    "body_range": b_range,
                    "start_page": p_start,
                    "end_page": p_end,
                    "stamp_page_idx0": (p_start - 1) if annex_code else None,
                },
            ))
        combined.sort(key=lambda x: x[0])
        manifest = [entry[1] for entry in combined]
    else:
        # Mode B (Auto-generated INDEX): Core Pleadings first, Supporting Annexures after
        for row_num, g in enumerate(body_groups, start=1):
            p_start, p_end = group_phys[g.group_id]
            b_start = p_start - index_page_count
            b_end = p_end - index_page_count
            b_range = f"{b_start}" if b_start == b_end else f"{b_start}–{b_end}"
            is_core = g.role in CORE_PLEADING_ROLES
            annex_code = "" if is_core else group_annex_code.get(g.group_id, "")
            raw_title = " ".join((g.title or "Document").split()).strip()
            if g.date_display and g.role == "ANNEXURE" and g.date_display not in raw_title:
                raw_title = f"{raw_title} dated {g.date_display}"
            clean_title = _strip_annexure_mentions(raw_title, annex_code)
            display_title = f"{annex_code}: {clean_title}" if annex_code else clean_title

            manifest.append({
                "group_id": g.group_id,
                "role": g.role,
                "is_core_pleading": is_core,
                "is_annexure": bool(annex_code),
                "is_missing": False,
                "needs_review": g.role == "MISC_UNCLASSIFIED",
                "s_no": str(row_num),
                "title": clean_title[:160],
                "display_title": display_title[:180],
                "exact_label": display_title[:180],
                "annexure_code": annex_code,
                "index_annexure_col": annex_code,
                "body_start": b_start,
                "body_end": b_end,
                "body_range": b_range,
                "start_page": p_start,
                "end_page": p_end,
                "stamp_page_idx0": (p_start - 1) if (stamp_annexures and annex_code) else None,
            })

    # Hard invariant before rendering: ZERO duplicate ANNEXURE labels across all rows and stamps
    seen_annex_invariant: set[str] = set()
    for mi in manifest:
        ac = mi.get("annexure_code") or ""
        if ac:
            if ac in seen_annex_invariant:
                raise RuntimeError(f"Duplicate annexure code invariant violated: {ac}")
            seen_annex_invariant.add(ac)

    return manifest


def build_sorted_filing_pdf(
    ordered_groups: List[DocumentGroup],
    out_path: str,
    *,
    court_name: str = "",
    case_title: str = "",
    missing_items: Optional[List[Dict[str, Any]]] = None,
    skip_duplicates: bool = True,
    enable_pagination: bool = True,
    replace_index: bool = True,
    overrides: Optional[Dict[str, Dict[str, str]]] = None,
    mode: Optional[str] = None,
    remove_page_uids: Optional[Sequence[str]] = None,
    rotate_pages: Optional[Dict[str, int]] = None,
    stamp_annexures: bool = False,
    annexure_prefix: str = "P",
    case_header: str = "",
    enable_ocr: bool = False,
    ocr_lang: str = "eng+hin",
    compress_to_mb: Optional[float] = None,
    stamp_true_copy: bool = False,
    true_copy_style: str = "corner",
    bates_prefix: str = "",
    fill_index_place_date: bool = False,
    index_place: str = "Delhi",
) -> Dict[str, Any]:
    """
    Assemble the final sorted, paginated, bookmarked Indian Court PDF using ONE canonical
    manifest_items list so Index row labels, PDF outline Bookmarks, LINK_GOTO destinations,
    and on-page Annexure Stamps match 1:1 with zero discrepancy.
    """
    overrides = overrides or {}
    removed_set = set(remove_page_uids or [])
    rotate_map = {str(k): int(v) for k, v in (rotate_pages or {}).items()}
    _pfx_up = (annexure_prefix or "").strip().upper()
    if _pfx_up.startswith("R"):
        prefix_clean = "R"
    elif _pfx_up == "C":
        prefix_clean = "C"
    elif _pfx_up == "A":
        prefix_clean = "A"
    else:
        prefix_clean = "P"
    effective_groups: List[DocumentGroup] = []
    for g in ordered_groups:
        ov = overrides.get(g.group_id) or {}
        title = str(ov.get("title") or g.title).strip()[:110]
        annex = str(ov.get("annexure_label") if "annexure_label" in ov else g.annexure_label).strip()[:30]
        kept = [
            p for p in g.pages
            if (not skip_duplicates or not p.is_duplicate) and (p.page_uid not in removed_set)
        ]
        if not kept:
            continue
        clone = DocumentGroup(
            group_id=g.group_id,
            role=g.role,
            title=title,
            annexure_label="" if g.role in CORE_PLEADING_ROLES else annex,
            date_iso=g.date_iso,
            date_display=g.date_display,
            group_key=g.group_key,
            pages=kept,
            source_names=g.source_names,
            detected_ids=g.detected_ids,
            matched_index_row=g.matched_index_row,
            index_row_order=g.index_row_order,
            index_raw_prefix=g.index_raw_prefix,
            index_particulars=str(ov.get("title") or g.index_particulars).strip() if g.matched_index_row is not None else "",
            index_annexure=str(ov.get("annexure_label") if ("annexure_label" in ov and g.matched_index_row is not None) else g.index_annexure).strip(),
            index_has_numbering=g.index_has_numbering,
            is_extra=g.is_extra,
        )
        effective_groups.append(clone)

    body_groups = [g for g in effective_groups if g.role != "INDEX"]
    existing_index_groups = [g for g in effective_groups if g.role == "INDEX"]
    has_matched_index = any(g.matched_index_row is not None for g in body_groups)
    effective_mode = mode or ("index_first" if (existing_index_groups and has_matched_index) else "hierarchy_auto_index")
    strict_index_only = (effective_mode == "index_first" and has_matched_index)

    # Single source of truth: build canonical manifest_items & render Index PDF
    index_doc: Optional[fitz.Document] = None
    index_link_specs: List[Dict[str, Any]] = []
    manifest_items: List[Dict[str, Any]] = []

    if replace_index or not existing_index_groups:
        index_page_count = 1
        for _ in range(2):
            manifest_items = _build_canonical_manifest(
                body_groups,
                missing_items,
                index_page_count=index_page_count,
                strict_index_only=strict_index_only,
                stamp_annexures=stamp_annexures,
                prefix_clean=prefix_clean,
            )
            index_rows = [
                {
                    "s_no": mi["s_no"],
                    "particulars": mi["display_title"],
                    "annexure": mi["index_annexure_col"],
                    "page_no": mi["body_range"],
                    "target_page_1based": mi["start_page"],
                }
                for mi in manifest_items
            ]
            if index_doc is not None:
                index_doc.close()
            index_doc, index_link_specs = _render_index_pdf_doc(
                index_rows,
                court_name=court_name,
                case_title=case_title,
                fill_place_date=fill_index_place_date,
                index_place=index_place,
            )
            if len(index_doc) == index_page_count:
                break
            index_page_count = len(index_doc)
    else:
        index_page_count = sum(len(g.pages) for g in existing_index_groups)
        manifest_items = _build_canonical_manifest(
            body_groups,
            missing_items,
            index_page_count=index_page_count,
            strict_index_only=strict_index_only,
            stamp_annexures=stamp_annexures,
            prefix_clean=prefix_clean,
        )

    out_doc = fitz.open()
    src_cache: Dict[str, fitz.Document] = {}
    toc: List[List[Any]] = []
    final_items: List[Dict[str, Any]] = []
    links_added = 0
    matched_targets: List[Tuple[DocumentGroup, int]] = []
    by_gid = {g.group_id: g for g in body_groups}

    try:
        # 1. Place Index on Page 1 (always unnumbered)
        if index_doc is not None:
            out_doc.insert_pdf(index_doc)
        else:
            for ig in existing_index_groups:
                for pg in ig.pages:
                    _insert_source_page_lossless(out_doc, src_cache, pg)
        toc.append([1, "Index", 1])
        final_items.append({
            "role": "INDEX",
            "title": "Index",
            "exact_label": "Index",
            "annexure_label": "",
            "page_start": 1,
            "page_end": index_page_count,
            "page_range": "Index",
        })

        # 2. Place body groups losslessly in exact sorted order
        scanned_body_indices: List[int] = []
        for g in body_groups:
            start_page_1based = len(out_doc) + 1
            for pg in g.pages:
                p_idx_out = len(out_doc)
                _insert_source_page_lossless(out_doc, src_cache, pg)
                extra_rot = rotate_map.get(pg.page_uid, 0) % 360
                if extra_rot in (90, 180, 270):
                    out_doc[p_idx_out].set_rotation((out_doc[p_idx_out].rotation + extra_rot) % 360)
                if pg.is_scanned and not pg.has_ocr_text:
                    scanned_body_indices.append(p_idx_out)
            end_page_1based = len(out_doc)
            if g.matched_index_row is not None:
                matched_targets.append((g, start_page_1based))
            final_items.append({
                "group_id": g.group_id,
                "role": g.role,
                "title": g.title,
                "annexure_label": g.annexure_label,
                "page_start": start_page_1based,
                "page_end": end_page_1based,
                "page_range": f"{start_page_1based}" if start_page_1based == end_page_1based else f"{start_page_1based}–{end_page_1based}",
                "is_extra": g.is_extra,
            })

        # 3. Build PDF Outline Bookmarks (TOC) strictly from canonical manifest_items (1:1 zero mismatch!)
        seen_bm: set[Tuple[str, int]] = {("index", 1)}
        for mi in manifest_items:
            if mi["is_missing"] or not isinstance(mi["start_page"], int):
                continue
            bm_title = mi["exact_label"]
            dedup_key = (bm_title.lower(), mi["start_page"])
            if dedup_key in seen_bm:
                continue
            seen_bm.add(dedup_key)
            toc.append([1, bm_title, mi["start_page"]])

        # 4. Insert clickable internal LINK_GOTO links inside the INDEX
        total_pages = len(out_doc)
        if index_doc is not None:
            for spec in index_link_specs:
                idx_p0 = spec["index_page"]
                target_p0 = spec["target_page_1based"] - 1
                if 0 <= idx_p0 < len(out_doc) and 0 <= target_p0 < total_pages:
                    out_doc[idx_p0].insert_link({
                        "kind": fitz.LINK_GOTO,
                        "from": spec["rect"],
                        "page": target_p0,
                        "to": fitz.Point(0, 0),
                    })
                    links_added += 1
        elif strict_index_only:
            links_added = _overlay_links_on_uploaded_index(out_doc, index_page_count, matched_targets)

        # 5. Transparent post-Index pagination (or Bates), optional case header, Annexure Stamps & TRUE COPY
        body_total = total_pages - index_page_count
        if enable_pagination and body_total > 0:
            for p_idx in range(index_page_count, total_pages):
                _stamp_page_number(out_doc[p_idx], p_idx - index_page_count + 1, body_total, bates_prefix=bates_prefix)
        if case_header and body_total > 0:
            for p_idx in range(index_page_count, total_pages):
                _stamp_case_header(out_doc[p_idx], case_header)

        stamped_count = 0
        true_copy_count = 0
        for mi in manifest_items:
            p_idx0 = mi.get("stamp_page_idx0")
            annex_code = mi.get("annexure_code") or ""
            if p_idx0 is not None and annex_code and not mi["is_core_pleading"] and 0 <= p_idx0 < total_pages:
                _stamp_annexure_badge(out_doc[p_idx0], annex_code)
                stamped_count += 1
            if stamp_true_copy and not mi.get("is_core_pleading") and not mi.get("is_missing") and mi.get("role") == "ANNEXURE":
                sp1 = mi.get("start_page")
                ep1 = mi.get("end_page")
                if isinstance(sp1, int) and isinstance(ep1, int):
                    for tp in range(sp1 - 1, min(ep1, total_pages)):
                        if tp >= index_page_count:
                            _stamp_true_copy_mark(out_doc[tp], style=true_copy_style)
                            true_copy_count += 1

        ocr_notice = ""
        if enable_ocr:
            ocr_notice = _apply_ocr_text_layer_if_available(out_doc, scanned_body_indices, requested_lang=ocr_lang)

        # 6. Exact PDF Outline Bookmarks (TOC)
        if toc:
            out_doc.set_toc(toc)

        finalize_unicode_pdf(out_doc, out_path)
    finally:
        out_doc.close()
        if index_doc is not None:
            index_doc.close()
        for src in src_cache.values():
            src.close()

    compressed = False
    compress_note = ""
    final_mb = round(os.path.getsize(out_path) / (1024 * 1024), 2) if os.path.exists(out_path) else 0.0
    if compress_to_mb and compress_to_mb > 0:
        compressed, final_mb, compress_note = compress_pdf_to_target(out_path, float(compress_to_mb))

    return {
        "total_pages": total_pages,
        "items": final_items,
        "manifest_items": manifest_items,
        "toc": toc,
        "index_pages": index_page_count,
        "index_links_count": links_added,
        "mode": effective_mode,
        "ocr_notice": ocr_notice,
        "compressed": compressed,
        "compress_note": compress_note,
        "file_size_mb": final_mb,
        "stamped_annexures_count": stamped_count,
        "true_copy_stamped_pages": true_copy_count,
    }
