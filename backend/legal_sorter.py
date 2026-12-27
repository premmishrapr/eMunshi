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

from PIL import Image, ImageOps
import pymupdf as fitz  # PyMuPDF

from .gemini_client import generate_content_with_fallback
from .pdf_fonts import estimate_block_height, finalize_unicode_pdf, insert_rich_text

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

LEGAL_ROLES: Tuple[str, ...] = (
    "INDEX",
    "COURT_FEE_STAMP",
    "FILING_MEMO",
    "URGENCY_APPLICATION",
    "LIST_OF_DATES_SYNOPSIS",
    "MEMO_OF_PARTIES",
    "MAIN_PLEADING",
    "VERIFICATION_OR_AFFIDAVIT",
    "AUTHORIZATION",
    "ANNEXURE",
    "PROOF_OF_SERVICE",
    "MISC_UNCLASSIFIED",
)

ROLE_HIERARCHY_RANK: Dict[str, int] = {
    "INDEX": 0,
    "COURT_FEE_STAMP": 1,
    "FILING_MEMO": 2,
    "URGENCY_APPLICATION": 3,
    "LIST_OF_DATES_SYNOPSIS": 4,
    "MEMO_OF_PARTIES": 5,
    "MAIN_PLEADING": 6,
    "VERIFICATION_OR_AFFIDAVIT": 7,
    "AUTHORIZATION": 8,
    "ANNEXURE": 9,
    "PROOF_OF_SERVICE": 10,
    "MISC_UNCLASSIFIED": 11,
}

ROLE_DISPLAY_LABELS: Dict[str, str] = {
    "INDEX": "Index",
    "COURT_FEE_STAMP": "Court Fee / Stamp Paper",
    "FILING_MEMO": "Filing Memo / Checklist",
    "URGENCY_APPLICATION": "Urgency Application",
    "LIST_OF_DATES_SYNOPSIS": "Synopsis & List of Dates",
    "MEMO_OF_PARTIES": "Memo of Parties",
    "MAIN_PLEADING": "Main Pleading / Petition",
    "VERIFICATION_OR_AFFIDAVIT": "Supporting Affidavit",
    "AUTHORIZATION": "Vakalatnama / Authorization",
    "ANNEXURE": "Annexure",
    "PROOF_OF_SERVICE": "Proof of Service",
    "MISC_UNCLASSIFIED": "Additional Document",
}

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
    ("RTI", re.compile(r"\bRTI(?:\s*App(?:lication)?)?\s*(?:No\.?|#)?\s*[:\-]?\s*([A-Za-z0-9/\-]{3,28})", re.I)),
    ("ARN", re.compile(r"\bARN\s*[:\-#]?\s*([A-Za-z0-9/\-]{4,28})", re.I)),
    ("GRV", re.compile(r"\b(?:Grievance|Complaint|PGC)\s*(?:No\.?|ID|#)?\s*[:\-]?\s*([A-Za-z0-9/\-]{3,28})", re.I)),
    ("INV", re.compile(r"\bInvoice\s*(?:No\.?|#)?\s*[:\-]?\s*([A-Za-z0-9/\-]{3,24})", re.I)),
    ("TRK", re.compile(r"\b(?:Consignment|Tracking)\s*(?:No\.?|ID|#)?\s*[:\-]?\s*([A-Z]{2}\d{9}[A-Z]{2}|[A-Za-z0-9\-]{6,24})", re.I)),
    ("CASE", re.compile(r"\b(?:Case|Suit|C\.?S\.?|W\.?P\.?|Crl\.?\s*M\.?C\.?|CC|OA)\s*(?:No\.?)?\s*[:\-]?\s*([A-Za-z0-9()/\-]{3,24})", re.I)),
    ("REF", re.compile(r"\bRef(?:erence)?\s*(?:No\.?|#)?\s*[:\-]?\s*([A-Za-z0-9/\-]{3,28})", re.I)),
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
    index_row_order: Optional[int] = None
    index_raw_prefix: str = ""
    index_particulars: str = ""
    index_annexure: str = ""
    index_has_numbering: bool = False
    is_extra: bool = False
    confidence: float = 0.6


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


def _extract_generic_ids(text: str, filename: str = "") -> List[str]:
    found: List[str] = []
    seen = set()
    hay = f"{filename}\n{(text or '')[:1800]}"
    for prefix, pat in _ID_PATTERNS:
        for m in pat.finditer(hay):
            val = re.sub(r"[^A-Za-z0-9/\-]", "", m.group(1)).upper().strip("-/")
            if len(val) >= 3 and any(ch.isdigit() for ch in val):
                key = f"{prefix}:{val}"
                if key not in seen:
                    seen.add(key)
                    found.append(key)
            if len(found) >= 6:
                return found
    return found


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

        if ext == ".pdf":
            doc = fitz.open(path)
            try:
                if doc.is_encrypted and not doc.authenticate(""):
                    raise ValueError(f"Encrypted PDF cannot be processed: {fname}")
                for p_idx in range(len(doc)):
                    page = doc[p_idx]
                    rect = page.rect
                    text = (page.get_text("text") or "").strip()
                    is_scanned = len(text) < SCANNED_TEXT_THRESHOLD
                    dhash_val: Optional[int] = None
                    thumb_bytes: Optional[bytes] = None

                    if is_scanned:
                        scale = min(1.5, max(0.35, THUMB_WIDTH_PX / max(1.0, rect.width)))
                        pix = page.get_pixmap(matrix=fitz.Matrix(scale, scale), alpha=False)
                        pil_img = Image.frombytes("RGB", [pix.width, pix.height], pix.samples)
                        dhash_val = compute_dhash(pil_img)
                        thumb_bytes = _image_to_jpeg_bytes(pil_img)
                        ocr_txt = _try_ocr_snippet(pil_img)
                        if ocr_txt:
                            text = ocr_txt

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
                        )
                    )
            finally:
                doc.close()
        elif ext in (".jpg", ".jpeg", ".png", ".webp"):
            with Image.open(path) as im:
                norm_im = ImageOps.exif_transpose(im).convert("RGB")
                dhash_val = compute_dhash(norm_im)
                thumb_bytes = _image_to_jpeg_bytes(norm_im)
                ocr_txt = _try_ocr_snippet(norm_im)
            all_pages.append(
                ExtractedPage(
                    page_uid=f"{file_id}_p1",
                    file_id=file_id,
                    source_path=path,
                    source_name=fname,
                    source_page_index=0,
                    is_pdf=False,
                    width_pt=A4_WIDTH_PT,
                    height_pt=A4_HEIGHT_PT,
                    text=ocr_txt,
                    text_hash=_compute_text_hash(ocr_txt),
                    is_scanned=True,
                    dhash=dhash_val,
                    thumb_jpeg=thumb_bytes,
                )
            )
    return all_pages


# -------------------- Step 2: Rule Classifier + Batched Gemini Classifier --------------------

def classify_text_role(text: str, filename: str = "") -> Tuple[str, float]:
    """
    Deterministic, generic Indian legal role classifier (zero case-specific rules).
    Returns (role, confidence).
    """
    head = (text or "")[:1200]
    head_l = head.lower()
    fname_l = os.path.basename(filename or "").lower()
    combined = f"{fname_l}\n{head_l}"

    # 1. INDEX
    if (
        re.search(r"(?:^|\n)\s*index\s*(?:$|\n)", head_l[:400])
        or re.search(r"\btable\s+of\s+contents\b", head_l[:400])
        or ("s.no" in head_l[:600] and ("particulars" in head_l[:600] or "description" in head_l[:600]) and ("page" in head_l[:600] or "annex" in head_l[:600]))
        or re.search(r"\bindex\b", fname_l)
    ):
        return "INDEX", 0.94

    # 2. COURT FEE / STAMP
    if any(k in combined for k in ("e-court fee", "court fee receipt", "shcil", "stamp duty", "judicial stamp", "non-judicial stamp", "court_fee", "courtfee")):
        return "COURT_FEE_STAMP", 0.90

    # 3. FILING MEMO / CHECKLIST
    if any(k in combined for k in ("filing memo", "memo of filing", "registry proforma", "scrutiny sheet", "e-filing acknowledgment")):
        return "FILING_MEMO", 0.88

    # 4. URGENCY APPLICATION
    if any(k in combined for k in ("urgent application", "urgency application", "urgent hearing", "mentioning memo")):
        return "URGENCY_APPLICATION", 0.90

    # 5. LIST OF DATES / SYNOPSIS
    if any(k in combined for k in ("list of dates", "dates and events", "synopsis and list of dates", "synopsis")):
        return "LIST_OF_DATES_SYNOPSIS", 0.90

    # 6. MEMO OF PARTIES
    if any(k in combined for k in ("memo of parties", "memorandum of parties", "array of parties")):
        return "MEMO_OF_PARTIES", 0.92

    # 7. AUTHORIZATION (Vakalatnama / PoA / LoA / Board Resolution)
    if any(k in combined for k in ("vakalatnama", "power of attorney", "letter of authorization", "board resolution", "authority letter", "vakalat")):
        return "AUTHORIZATION", 0.92

    # 8. PROOF OF SERVICE (check before generic receipts/annexures!)
    if any(k in combined for k in (
        "proof of service", "speed post", "postal receipt", "india post",
        "track consignment", "consignment no", "courier slip", "courier receipt",
        "acknowledgment due", "served via email", "service affidavit",
    )):
        return "PROOF_OF_SERVICE", 0.88

    # 9. VERIFICATION / SUPPORTING AFFIDAVIT
    is_aff_heading = bool(re.search(r"(?:^|\n)\s*(?:supporting\s+)?affidavit\b|statement of truth\b|deponent", head_l[:450]))
    if is_aff_heading or ("solemnly affirm" in head_l and "plaint" not in fname_l and "petition" not in fname_l) or "affidavit" in fname_l:
        return "VERIFICATION_OR_AFFIDAVIT", 0.88

    # 10. Explicit ANNEXURE marker
    if _ANNEXURE_RE.search(head[:400]) or _ANNEXURE_RE.search(fname_l):
        return "ANNEXURE", 0.88

    # 11. MAIN PLEADING (check before generic annexure keywords like 'notice' or 'order')
    pleading_terms = (
        "plaint", "writ petition", "civil suit", "suit for ", "consumer complaint",
        "complaint under section", "complaint u/s", "criminal appeal", "civil appeal",
        "revision petition", "bail application", "anticipatory bail", "written statement",
        "rejoinder", "replication", "counter affidavit", "original application",
        "memorandum of appeal", "petition under article", "application under section",
    )
    if any(k in head_l[:700] for k in pleading_terms) or any(k in fname_l for k in ("plaint", "petition", "writ", "complaint", "appeal", "bail", "suit", "written_statement", "rejoinder", "reply")):
        return "MAIN_PLEADING", 0.85

    # 12. Supporting ANNEXURE documentary cues
    annex_terms = (
        "sale deed", "gift deed", "lease deed", "agreement to sell", "agreement",
        "legal notice", "demand notice", "notice", "invoice", "tax invoice",
        "bill", "receipt", "bank statement", "certificate", "impugned order",
        "judgment", "order dated", "fir", "charge sheet", "final report",
        "mlc", "post mortem", "medical record", "rti application", "grievance",
        "portal printout", "representation", "driving licence", "insurance",
        "site plan", "map", "photograph", "aadhaar", "pan card", "exhibit",
    )
    if any(k in combined for k in annex_terms):
        return "ANNEXURE", 0.72

    if "hon'ble" in head_l[:400] and ("petitioner" in head_l or "plaintiff" in head_l or "complainant" in head_l):
        return "MAIN_PLEADING", 0.65

    return "MISC_UNCLASSIFIED", 0.45


def _segment_pages_into_groups(pages: List[ExtractedPage]) -> List[DocumentGroup]:
    """
    Keep pages of the same uploaded file together, splitting ONLY when a page clearly
    starts a strong distinct legal section (e.g., an INDEX page buried mid-PDF).
    """
    strong_split_roles = {
        "INDEX", "COURT_FEE_STAMP", "FILING_MEMO", "URGENCY_APPLICATION",
        "LIST_OF_DATES_SYNOPSIS", "MEMO_OF_PARTIES", "VERIFICATION_OR_AFFIDAVIT",
        "AUTHORIZATION", "PROOF_OF_SERVICE",
    }
    groups: List[DocumentGroup] = []
    cur_group: Optional[DocumentGroup] = None
    g_seq = 0

    for pg in pages:
        role, conf = classify_text_role(pg.text, pg.source_name)
        annex_lbl = _extract_annexure_label(pg.text, pg.source_name)

        start_new = False
        if cur_group is None:
            start_new = True
        elif pg.file_id != cur_group.pages[-1].file_id:
            start_new = True
        elif not pg.is_scanned:
            # Split inside a multi-page PDF only on unmistakable new document boundaries
            if role in strong_split_roles and role != cur_group.role and conf >= 0.88:
                start_new = True
            elif role == "INDEX" and cur_group.role != "INDEX":
                start_new = True
            elif cur_group.role == "INDEX" and role != "INDEX":
                start_new = True
            elif annex_lbl and cur_group.annexure_label and annex_lbl.lower() != cur_group.annexure_label.lower():
                start_new = True

        if start_new:
            g_seq += 1
            iso, disp = _extract_first_date(pg.text)
            ids = _extract_generic_ids(pg.text, pg.source_name)
            title = _first_meaningful_heading(pg.text, pg.source_name)
            if role == "INDEX":
                title = "Index"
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
            )
            groups.append(cur_group)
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

    # Merge separate ANNEXURE groups that share an identical strong document ID (e.g. scattered portal printouts)
    merged: List[DocumentGroup] = []
    key_to_group: Dict[str, DocumentGroup] = {}
    for g in groups:
        if g.role == "ANNEXURE" and g.group_key and not g.annexure_label:
            existing = key_to_group.get(g.group_key)
            if existing is not None:
                existing.pages.extend(g.pages)
                for sn in g.source_names:
                    if sn not in existing.source_names:
                        existing.source_names.append(sn)
                if not existing.date_iso and g.date_iso:
                    existing.date_iso, existing.date_display = g.date_iso, g.date_display
                continue
            key_to_group[g.group_key] = g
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
                    court_name = re.sub(r"^(?:before the hon'ble|in the)\s+", "", clean, flags=re.I).strip(" :.")
                    break
        if not case_title:
            m = re.search(r"([A-Za-z][A-Za-z0-9\s.,&'()\-]{2,45}\s+(?:v\.?|vs\.?|versus)\s+[A-Za-z][A-Za-z0-9\s.,&'()\-]{2,45})", txt, re.I)
            if m:
                case_title = " ".join(m.group(1).split()).strip(" .,:")
        if court_name and case_title:
            break
    return court_name[:120], case_title[:120]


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
        rows.append({
            "s_no": s_no,
            "raw_prefix": raw_prefix,
            "has_numbering": has_numbering,
            "particulars": rest_clean[:160],
            "annexure": annex,
        })

    return rows[:60]


def _match_score(row: Dict[str, str], group: DocumentGroup) -> float:
    part = row.get("particulars", "")
    row_annex = (row.get("annexure") or "").lower().strip()
    g_annex = (group.annexure_label or "").lower().strip()

    score = 0.0
    # 1. Exact ID match
    row_ids = set(_extract_generic_ids(part))
    if row_ids and row_ids.intersection(group.detected_ids):
        score += 100.0

    # 2. Exact Annexure label match
    if row_annex and g_annex:
        if row_annex == g_annex:
            score += 85.0
        else:
            # Penalize mismatched annexure letters (Annexure A must not match Annexure B!)
            score -= 60.0

    # 3. Role hint bonus
    row_role, _ = classify_text_role(part, part)
    if row_role == group.role and group.role != "MISC_UNCLASSIFIED":
        score += 24.0

    # 4. Semantic token overlap
    row_toks = _tokenize(part)
    grp_toks = _tokenize(f"{group.title} {' '.join(group.source_names)} {group.pages[0].text[:350]}")
    if row_toks and grp_toks:
        overlap = len(row_toks.intersection(grp_toks))
        ratio = overlap / max(1, min(len(row_toks), 6))
        score += min(55.0, ratio * 50.0)
        if overlap >= 1 and ratio >= 0.4:
            score += 10.0

    return score


def _assign_missing_annexure_labels(groups: List[DocumentGroup], style: str = "P") -> None:
    """Assign sequential Annexure labels (P-1, P-2... or A, B...) only to unlabeled ANNEXURE groups."""
    used = {g.annexure_label.lower() for g in groups if g.annexure_label}
    idx = 0
    for g in groups:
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
                        "particulars": part[:160],
                        "annexure": str(r.get("annexure") or "").strip(),
                    })

        if rows:
            ordered: List[DocumentGroup] = [primary_index]
            used_gids: set[str] = set()

            # Compute global best row->group greedy assignment (highest score first)
            pairs: List[Tuple[float, int, DocumentGroup]] = []
            for r_idx, row in enumerate(rows):
                r_role, _ = classify_text_role(row["particulars"], row["particulars"])
                if r_role == "INDEX":
                    continue
                for g in other_groups:
                    sc = _match_score(row, g)
                    if sc >= 24.0:
                        pairs.append((sc, r_idx, g))
            pairs.sort(key=lambda x: x[0], reverse=True)

            row_to_group: Dict[int, DocumentGroup] = {}
            for sc, r_idx, g in pairs:
                if r_idx in row_to_group or g.group_id in used_gids:
                    continue
                row_to_group[r_idx] = g
                used_gids.add(g.group_id)
                row = rows[r_idx]
                g.matched_index_row = r_idx
                g.index_row_order = r_idx
                g.index_raw_prefix = str(row.get("raw_prefix") or "")
                g.index_particulars = str(row.get("particulars") or g.title)
                g.index_annexure = str(row.get("annexure") or "")
                g.index_has_numbering = bool(row.get("has_numbering"))
                if g.index_annexure and not g.annexure_label:
                    g.annexure_label = g.index_annexure

            for r_idx, row in enumerate(rows):
                r_role, _ = classify_text_role(row["particulars"], row["particulars"])
                if r_role == "INDEX":
                    continue
                matched = row_to_group.get(r_idx)
                if matched:
                    ordered.append(matched)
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

            # Append unmatched extra documents at the end
            extras = [g for g in other_groups if g.group_id not in used_gids]
            extras.sort(key=lambda g: (ROLE_HIERARCHY_RANK.get(g.role, 11), g.date_iso or "9999-99-99", g.title.lower()))
            for g in extras:
                g.is_extra = True
                ordered.append(g)
                warnings.append({
                    "code": "EXTRA_DOCUMENT",
                    "severity": "warning",
                    "message": f"Extra / Not in Index: {g.title} ({', '.join(g.source_names)})",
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

def analyze_legal_bundle(
    file_entries: Sequence[Dict[str, str]],
    *,
    use_ai: bool = True,
    annexure_style: str = "P",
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
    if use_ai:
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
                    # Do not let weak AI override a high-confidence rule-detected INDEX
                    if g.role == "INDEX" and g.confidence >= 0.90 and ai_role != "INDEX":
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
                ai_key = str(item.get("group_key") or "").strip()
                if ai_key and not g.group_key:
                    g.group_key = ai_key[:40]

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

    all_warnings = dup_warnings + sort_warnings
    duplicate_pages = [
        {
            "page_uid": p.page_uid,
            "source_name": p.source_name,
            "source_page": p.source_page_index + 1,
            "duplicate_of": p.duplicate_of,
            "reason": p.duplicate_reason,
        }
        for g in groups
        for p in g.pages
        if p.is_duplicate
    ]

    # Build preview items with estimated page ranges assuming duplicates skipped & 1-page Index
    items_out: List[Dict[str, Any]] = []
    cur_page = 1 if (mode == "index_first" and ordered_groups and ordered_groups[0].role == "INDEX") else 2
    for g in ordered_groups:
        kept_pages = [p for p in g.pages if not p.is_duplicate]
        total_pages = len(g.pages)
        p_count = len(kept_pages)
        p_start = cur_page if p_count > 0 else 0
        p_end = (cur_page + p_count - 1) if p_count > 0 else 0
        if p_count > 0:
            p_range = f"{p_start}" if p_start == p_end else f"{p_start}–{p_end}"
            cur_page += p_count
        else:
            p_range = "Skipped (duplicate)"

        items_out.append({
            "group_id": g.group_id,
            "role": g.role,
            "role_label": ROLE_DISPLAY_LABELS.get(g.role, g.role),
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

    return {
        "mode": mode,
        "ai_used": ai_used,
        "court_name": court_name,
        "case_title": case_title,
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


def _render_index_pdf_doc(
    rows: List[Dict[str, Any]],
    *,
    court_name: str = "",
    case_title: str = "",
) -> Tuple[fitz.Document, List[Dict[str, Any]]]:
    """
    Generate a clean, unbranded A4 Court INDEX PDF (1 or more pages if long)
    with columns: S.No. | Particulars / Document | Annexure | Page No.
    Returns (doc, link_specs) where each link_spec maps a cell rect on an index
    page (0-based) to a target_page_1based via fitz.LINK_GOTO.
    """
    doc = fitz.open()
    link_specs: List[Dict[str, Any]] = []
    ml, mr, mt, mb = 50.0, 48.0, 50.0, 52.0
    table_w = A4_WIDTH_PT - ml - mr
    col_w = [44.0, table_w - 44.0 - 94.0 - 76.0, 94.0, 76.0]
    col_x = [ml, ml + col_w[0], ml + col_w[0] + col_w[1], ml + col_w[0] + col_w[1] + col_w[2]]
    headers = ["S.No.", "PARTICULARS / DOCUMENT", "ANNEXURE", "PAGE NO."]

    def _draw_table_header(pg: fitz.Page, y_top: float) -> float:
        hdr_h = 26.0
        pg.draw_rect(fitz.Rect(ml, y_top, ml + table_w, y_top + hdr_h), color=(0, 0, 0), fill=(0.94, 0.94, 0.94), width=0.8)
        for ci, label in enumerate(headers):
            if ci > 0:
                pg.draw_line((col_x[ci], y_top), (col_x[ci], y_top + hdr_h), color=(0, 0, 0), width=0.7)
            align = "left" if ci == 1 else "center"
            pad = 6.0 if ci == 1 else 2.0
            insert_rich_text(pg, fitz.Rect(col_x[ci] + pad, y_top + 6, col_x[ci] + col_w[ci] - pad, y_top + hdr_h), label, fontsize=10.0, bold=True, align=align)
        return y_top + hdr_h

    page = doc.new_page(width=A4_WIDTH_PT, height=A4_HEIGHT_PT)
    page_idx = 0
    y = mt

    heading = f"BEFORE THE HON'BLE {court_name.upper()}" if court_name else "BEFORE THE HON'BLE COURT / TRIBUNAL"
    hh = estimate_block_height(heading, table_w, fontsize=12.5, line_height=1.25) + 2
    insert_rich_text(page, fitz.Rect(ml, y, ml + table_w, y + hh), heading, fontsize=12.5, bold=True, align="center", line_height=1.25)
    y += hh + 4

    if case_title:
        ch = estimate_block_height(case_title, table_w, fontsize=11.0, line_height=1.25) + 2
        insert_rich_text(page, fitz.Rect(ml, y, ml + table_w, y + ch), case_title, fontsize=11.0, bold=True, align="center", line_height=1.25)
        y += ch + 6

    insert_rich_text(page, fitz.Rect(ml, y, ml + table_w, y + 22), "INDEX", fontsize=13.5, bold=True, align="center")
    page.draw_line((A4_WIDTH_PT / 2 - 24, y + 18), (A4_WIDTH_PT / 2 + 24, y + 18), color=(0, 0, 0), width=1.0)
    y += 28

    y = _draw_table_header(page, y)

    sig_reserve = 78.0
    for r in rows:
        part_txt = str(r.get("particulars") or "")
        annex_txt = str(r.get("annexure") or "")
        page_txt = str(r.get("page_no") or "")
        target_p1 = r.get("target_page_1based")
        clickable = isinstance(target_p1, int) and target_p1 >= 1

        row_h = max(24.0, estimate_block_height(part_txt, col_w[1] - 12.0, fontsize=10.5, line_height=1.28) + 8.0)
        if y + row_h > A4_HEIGHT_PT - mb - sig_reserve:
            page = doc.new_page(width=A4_WIDTH_PT, height=A4_HEIGHT_PT)
            page_idx += 1
            y = _draw_table_header(page, mt)

        page.draw_rect(fitz.Rect(ml, y, ml + table_w, y + row_h), color=(0, 0, 0), width=0.65)
        for ci in range(1, 4):
            page.draw_line((col_x[ci], y), (col_x[ci], y + row_h), color=(0, 0, 0), width=0.55)

        r_sno = fitz.Rect(col_x[0] + 2, y + 5, col_x[0] + col_w[0] - 2, y + row_h - 2)
        r_part = fitz.Rect(col_x[1] + 6, y + 5, col_x[1] + col_w[1] - 6, y + row_h - 2)
        r_annex = fitz.Rect(col_x[2] + 2, y + 5, col_x[2] + col_w[2] - 2, y + row_h - 2)
        r_page = fitz.Rect(col_x[3] + 2, y + 5, col_x[3] + col_w[3] - 2, y + row_h - 2)

        insert_rich_text(page, r_sno, str(r.get("s_no", "") or "—"), fontsize=10.0, align="center")
        _insert_link_text(page, r_part, part_txt, fontsize=10.5, align="left", is_link=clickable)
        _insert_link_text(page, r_annex, annex_txt or "—", fontsize=9.5, align="center", is_link=bool(clickable and annex_txt))
        _insert_link_text(page, r_page, page_txt, fontsize=10.0, bold=True, align="center", is_link=clickable)

        if clickable:
            link_specs.append({"index_page": page_idx, "rect": fitz.Rect(col_x[1] + 2, y + 1, col_x[1] + col_w[1] - 2, y + row_h - 1), "target_page_1based": target_p1, "cell": "particulars"})
            if annex_txt:
                link_specs.append({"index_page": page_idx, "rect": fitz.Rect(col_x[2] + 1, y + 1, col_x[2] + col_w[2] - 1, y + row_h - 1), "target_page_1based": target_p1, "cell": "annexure"})
            link_specs.append({"index_page": page_idx, "rect": fitz.Rect(col_x[3] + 1, y + 1, col_x[3] + col_w[3] - 1, y + row_h - 1), "target_page_1based": target_p1, "cell": "page_no"})

        y += row_h

    # Signature footer block at bottom of last Index page
    sig_y = max(y + 34.0, A4_HEIGHT_PT - mb - 48.0)
    if sig_y > A4_HEIGHT_PT - mb - 24.0:
        page = doc.new_page(width=A4_WIDTH_PT, height=A4_HEIGHT_PT)
        sig_y = mt + 20.0
    insert_rich_text(page, fitz.Rect(ml, sig_y, ml + 200, sig_y + 36), "Place:\nDate:", fontsize=10.5, align="left", line_height=1.45)
    insert_rich_text(page, fitz.Rect(ml + table_w - 230, sig_y, ml + table_w, sig_y + 36), "Advocate / Petitioner\n(Signature)", fontsize=10.5, bold=True, align="right", line_height=1.45)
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
            return f"{prefix} {title}"[:110]
    return title[:110]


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


def _stamp_page_number(page: fitz.Page, current: int, total: int) -> None:
    label = f"Page {current} of {total}"
    w = page.rect.width
    rect = fitz.Rect(w - 135, 16, w - 22, 34)
    page.draw_rect(rect, color=None, fill=(1, 1, 1), width=0)
    page.insert_textbox(rect, label, fontsize=9.5, fontname="tiro", color=(0.15, 0.15, 0.15), align=fitz.TEXT_ALIGN_RIGHT)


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
) -> Dict[str, Any]:
    """
    Assemble the final sorted, paginated, bookmarked Indian Court PDF with:
      - Clickable internal fitz.LINK_GOTO links inside the INDEX (both Mode A & Mode B)
      - Strict Index-Only Bookmarking in Mode A (exact row sequence, preserved numbering
        style or unnumbered as written, zero extra bookmarks, 1:1 target sync with links).
    """
    overrides = overrides or {}
    effective_groups: List[DocumentGroup] = []
    for g in ordered_groups:
        ov = overrides.get(g.group_id) or {}
        title = str(ov.get("title") or g.title).strip()[:110]
        annex = str(ov.get("annexure_label") if "annexure_label" in ov else g.annexure_label).strip()[:30]
        kept = [p for p in g.pages if (not skip_duplicates or not p.is_duplicate)]
        if not kept:
            continue
        clone = DocumentGroup(
            group_id=g.group_id,
            role=g.role,
            title=title,
            annexure_label=annex,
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

    # Pre-compute exact target page numbers & build Index document + LINK_GOTO specs
    index_doc: Optional[fitz.Document] = None
    index_link_specs: List[Dict[str, Any]] = []
    if replace_index or not existing_index_groups:
        index_page_count = 1
        for _ in range(2):
            cur = index_page_count + 1
            group_start_pages: Dict[str, Tuple[int, int]] = {}
            for g in body_groups:
                p_start = cur
                p_end = cur + len(g.pages) - 1
                group_start_pages[g.group_id] = (p_start, p_end)
                cur = p_end + 1

            index_rows: List[Dict[str, Any]] = []
            if strict_index_only:
                # Strictly render the uploaded INDEX rows in original order (matched + missing)
                combined_entries: List[Tuple[int, str, Dict[str, Any]]] = []
                for g in body_groups:
                    if g.matched_index_row is not None:
                        p_start, p_end = group_start_pages[g.group_id]
                        p_range = f"{p_start}" if p_start == p_end else f"{p_start}–{p_end}"
                        s_no_disp = g.index_raw_prefix.rstrip(".") if g.index_has_numbering else ""
                        combined_entries.append((
                            g.index_row_order if g.index_row_order is not None else 999,
                            "matched",
                            {
                                "s_no": s_no_disp,
                                "particulars": g.index_particulars or g.title,
                                "annexure": g.index_annexure or g.annexure_label,
                                "page_no": p_range,
                                "target_page_1based": p_start,
                            },
                        ))
                for mi in (missing_items or []):
                    combined_entries.append((
                        int(mi.get("index_row_order", 998)),
                        "missing",
                        {
                            "s_no": str(mi.get("s_no") or ""),
                            "particulars": f"{mi.get('particulars', '')} [MISSING — NOT UPLOADED]",
                            "annexure": str(mi.get("annexure") or ""),
                            "page_no": "Missing",
                            "target_page_1based": None,
                        },
                    ))
                combined_entries.sort(key=lambda x: x[0])
                index_rows = [entry[2] for entry in combined_entries]
            else:
                # Mode B (Auto-generated INDEX): include every body document in sorted hierarchy order
                for row_num, g in enumerate(body_groups, start=1):
                    p_start, p_end = group_start_pages[g.group_id]
                    p_range = f"{p_start}" if p_start == p_end else f"{p_start}–{p_end}"
                    part = g.title
                    if g.date_display and g.role == "ANNEXURE" and g.date_display not in part:
                        part = f"{part} (dt. {g.date_display})"
                    index_rows.append({
                        "s_no": str(row_num),
                        "particulars": part,
                        "annexure": g.annexure_label,
                        "page_no": p_range,
                        "target_page_1based": p_start,
                    })

            if index_doc is not None:
                index_doc.close()
            index_doc, index_link_specs = _render_index_pdf_doc(index_rows, court_name=court_name, case_title=case_title)
            if len(index_doc) == index_page_count:
                break
            index_page_count = len(index_doc)
    else:
        index_page_count = sum(len(g.pages) for g in existing_index_groups)

    out_doc = fitz.open()
    src_cache: Dict[str, fitz.Document] = {}
    toc: List[List[Any]] = []
    final_items: List[Dict[str, Any]] = []
    matched_targets: List[Tuple[DocumentGroup, int]] = []
    links_added = 0

    try:
        # 1. Place Index on Page 1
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
            "annexure_label": "",
            "page_start": 1,
            "page_end": index_page_count,
            "page_range": "1" if index_page_count == 1 else f"1–{index_page_count}",
        })

        # 2. Place body groups cleanly & record exact starting page numbers
        for g in body_groups:
            start_page_1based = len(out_doc) + 1
            for pg in g.pages:
                _insert_source_page_lossless(out_doc, src_cache, pg)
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

            # Mode B: 1:1 flat TOC matching every generated INDEX row (no extra parent nodes)
            if not strict_index_only:
                if g.role == "ANNEXURE" and g.annexure_label:
                    bm_title = f"{g.annexure_label} — {g.title}"
                else:
                    bm_title = g.title
                toc.append([1, bm_title[:105], start_page_1based])

        # Mode A (Strict Index-Only Bookmarking): ONLY matched Index rows in exact original order,
        # preserving original numbering style (or unnumbered if Index had none), zero extras!
        if strict_index_only:
            seen_bm: set[Tuple[str, int]] = {("index", 1)}
            matched_targets.sort(key=lambda pair: pair[0].index_row_order if pair[0].index_row_order is not None else 999)
            for g, p1 in matched_targets:
                bm_title = _format_index_bookmark_title(g)
                dedup_key = (bm_title.lower(), p1)
                if dedup_key in seen_bm:
                    continue
                seen_bm.add(dedup_key)
                toc.append([1, bm_title, p1])

        # 3. Insert clickable internal LINK_GOTO links inside the INDEX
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

        # 4. Continuous clean pagination (Page X of N)
        if enable_pagination:
            for p_idx in range(total_pages):
                _stamp_page_number(out_doc[p_idx], p_idx + 1, total_pages)

        # 5. Exact PDF Outline Bookmarks (TOC)
        if toc:
            out_doc.set_toc(toc)

        finalize_unicode_pdf(out_doc, out_path)
        return {
            "total_pages": total_pages,
            "items": final_items,
            "toc": toc,
            "index_pages": index_page_count,
            "index_links_count": links_added,
            "mode": effective_mode,
        }
    finally:
        out_doc.close()
        if index_doc is not None:
            index_doc.close()
        for src in src_cache.values():
            src.close()
