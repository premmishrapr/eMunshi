"""
eMunshi — Gemini AI Engine (google-genai SDK, ordered model fallback chain)
Handles:
  1. Index Reading & Page Sequencing
  2. Reverse Mode (Auto-Index Generator)
  3. PDF Bookmark (TOC) Mapping
  4. Pre-Filing Registry Defect Audit
  5. True Typed Copy extraction for dim/faded pages

Gracefully falls back without crashing when GEMINI_API_KEY is not configured.
"""

from __future__ import annotations

import base64
import json
import os
import re
from typing import Any, Dict, List, Optional

from dotenv import load_dotenv
from PIL import Image

from .gemini_client import generate_content_with_fallback, get_gemini_models, get_primary_gemini_model

load_dotenv(os.path.join(os.path.dirname(__file__), ".env"))
load_dotenv()

try:
    from google import genai
    from google.genai import types
    HAS_GENAI = True
except Exception:
    genai = None
    types = None
    HAS_GENAI = False

MODEL_NAME = get_primary_gemini_model()


def _get_client() -> Optional[Any]:
    api_key = (os.getenv("GEMINI_API_KEY") or "").strip()
    if not HAS_GENAI or not api_key or api_key == "your_key_here":
        return None
    try:
        return genai.Client(api_key=api_key)
    except Exception:
        return None


def ai_status() -> Dict[str, Any]:
    api_key = (os.getenv("GEMINI_API_KEY") or "").strip()
    configured = bool(HAS_GENAI and api_key and api_key != "your_key_here")
    models = get_gemini_models()
    primary = models[0]
    return {
        "configured": configured,
        "model": primary,
        "models": models,
        "sdk_installed": HAS_GENAI,
        "message": (
            f"Gemini AI active ({' -> '.join(models)})"
            if configured
            else "GEMINI_API_KEY not set — running in smart local fallback mode."
        ),
    }


def _extract_json(text: str) -> Optional[Dict[str, Any]]:
    if not text:
        return None
    cleaned = text.strip()
    # Strip markdown code fences if present
    cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"\s*```$", "", cleaned)
    try:
        return json.loads(cleaned)
    except Exception:
        match = re.search(r"\{[\s\S]*\}", cleaned)
        if match:
            try:
                return json.loads(match.group(0))
            except Exception:
                return None
    return None


def _extract_headings_from_text(text: str) -> List[str]:
    """
    Extract real legal/document headings, numbered clauses, schedules, annexures,
    and execution blocks from a page's text.
    """
    if not text:
        return []
    headings: List[str] = []
    seen = set()

    patterns = [
        # e.g. "SCHEDULE 1", "SCHEDULE-A", "SCHEDULE I: DETAILS"
        re.compile(r"^\s*(SCHEDULE\s*[-:]?\s*(?:\d+|[IVX]+|[A-Z])\b[^\n]{0,60})", re.IGNORECASE),
        # e.g. "ANNEXURE P-1", "ANNEXURE-A"
        re.compile(r"^\s*(ANNEXURE\s*[-:]?\s*(?:[A-Z]-?\d+|[A-Z]|\d+)\b[^\n]{0,60})", re.IGNORECASE),
        # e.g. "1. DEFINITIONS", "2.1 PAYMENT TERMS", "ARTICLE 3 - TERMINATION"
        re.compile(r"^\s*(\d+(?:\.\d+)?\.?\s+[A-Z][A-Z0-9\s,&/\-–()]{3,55})\s*$"),
        re.compile(r"^\s*((?:ARTICLE|CLAUSE|SECTION|PART)\s+\d+[^\n]{0,60})", re.IGNORECASE),
        # Common legal section milestones
        re.compile(r"^\s*(INDEX|TABLE OF CONTENTS|AFFIDAVIT|VAKALATNAMA|VERIFICATION|PRAYER|MEMO OF PARTIES|SYNOP?SIS|LIST OF DATES|EXECUTION|IN WITNESS WHEREOF|SIGNATURES?)\b[^\n]{0,40}", re.IGNORECASE),
    ]

    for raw_line in text.splitlines():
        line = " ".join(raw_line.split()).strip()
        if len(line) < 4 or len(line) > 85:
            continue
        # Skip plain page footer/header numbers
        if re.fullmatch(r"(?:page\s*)?\d+(?:\s*of\s*\d+)?", line, re.IGNORECASE):
            continue
        for pat in patterns:
            m = pat.match(line)
            if m:
                title = m.group(1).strip(" :-–.")
                norm = title.upper()
                if norm not in seen and len(title) >= 4:
                    seen.add(norm)
                    headings.append(title[:70])
                break
        if len(headings) >= 6:
            break

    return headings


def _heuristic_index_fallback(pages_meta: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Deterministic fallback extracting real headings, clauses, and schedules when Gemini is unavailable."""
    total = len(pages_meta)
    order = [p["page_id"] for p in pages_meta]
    bookmarks: List[Dict[str, Any]] = []
    index_rows: List[Dict[str, Any]] = []
    warnings: List[Dict[str, Any]] = []

    detected_index_id: Optional[str] = None
    seen_bm_titles = set()

    for i, p in enumerate(pages_meta):
        txt = p.get("ocr_text") or ""
        upper_head = txt[:350].upper()

        if detected_index_id is None and ("INDEX" in upper_head or "S.NO" in upper_head or "TABLE OF CONTENTS" in upper_head):
            detected_index_id = p["page_id"]
            if "INDEX" not in seen_bm_titles:
                seen_bm_titles.add("INDEX")
                bookmarks.append({"title": "Index", "page_index": i, "level": 1})
            continue

        extracted = _extract_headings_from_text(txt)
        for h in extracted:
            norm = h.upper()
            if norm in seen_bm_titles:
                continue
            seen_bm_titles.add(norm)
            is_sub = bool(re.match(r"^\d+\.\d+", h))
            bookmarks.append({"title": h, "page_index": i, "level": 2 if is_sub else 1})
            if len(bookmarks) >= 35:
                break
        if len(bookmarks) >= 35:
            break

    # If no structured headings were detected, fall back to first page title line
    if not bookmarks and total > 0:
        first_line = ""
        for ln in (pages_meta[0].get("ocr_text") or "").splitlines():
            ln = " ".join(ln.split()).strip()
            if 5 <= len(ln) <= 75:
                first_line = ln
                break
        bookmarks.append({"title": first_line or "Main Filing Document", "page_index": 0, "level": 1})

    # Ensure strictly sorted by page_index for clean range computation
    top_level_bms = [b for b in bookmarks if int(b.get("level", 1)) == 1] or bookmarks
    top_level_bms = sorted(top_level_bms, key=lambda b: int(b["page_index"]))

    for bi, bm in enumerate(top_level_bms):
        start_pg = int(bm["page_index"]) + 1
        next_start = int(top_level_bms[bi + 1]["page_index"]) if bi + 1 < len(top_level_bms) else total
        end_pg = max(start_pg, next_start)
        pg_range = f"{start_pg}" if start_pg == end_pg else f"{start_pg}–{end_pg}"
        annex = "—"
        m_a = re.search(r"ANNEXURE\s*[-:]?\s*([A-Z]-?\d+|[A-Z]|\d+)", bm["title"], re.IGNORECASE)
        if m_a:
            annex = m_a.group(1).upper()
        index_rows.append(
            {
                "title": bm["title"],
                "annexure": annex,
                "start_page": start_pg,
                "end_page": end_pg,
                "page_range": pg_range,
            }
        )

    # Defect audit checks (only warn on scanned/image pages, never false-flag clean digital PDFs)
    for i, p in enumerate(pages_meta, start=1):
        if p.get("is_digital_pdf"):
            continue
        if p.get("is_dim"):
            warnings.append(
                {
                    "severity": "warning",
                    "code": "DIM_PAGE",
                    "page_number": i,
                    "message": f"Page {i} ({p.get('source_name', '')}) looks dim or low-contrast. Consider enhancing or exporting a True Typed Copy.",
                }
            )
        if p.get("is_blurry"):
            warnings.append(
                {
                    "severity": "warning",
                    "code": "BLURRY_PAGE",
                    "page_number": i,
                    "message": f"Page {i} ({p.get('source_name', '')}) appears slightly blurry (sharpness score {p.get('sharpness_score', 0)}/100).",
                }
            )

    if not detected_index_id:
        warnings.append(
            {
                "severity": "info",
                "code": "NO_INDEX_FOUND",
                "page_number": None,
                "message": "No Index page detected. Enable 'Auto-Generate Court Index Page' only if you want one prepended.",
            }
        )

    return {
        "ai_used": False,
        "model": None,
        "summary": "Local heading & schedule extraction completed (set GEMINI_API_KEY in backend/.env for AI index sequencing & deep defect audit).",
        "has_index_page": detected_index_id is not None,
        "index_page_id": detected_index_id,
        "suggested_order": order,
        "bookmarks": bookmarks,
        "auto_index_rows": index_rows,
        "defect_warnings": warnings,
        "missing_annexures": [],
    }


def analyze_filing_bundle(
    pages_meta: List[Dict[str, Any]],
    court_label: str,
    auto_sequence: bool = True,
) -> Dict[str, Any]:
    """
    Use Gemini 2.5 Flash to inspect page thumbnails, detect Index page,
    sequence jumbled pages, generate Auto-Index & Bookmarks, and run
    Pre-Filing Registry Defect Audit.
    """
    fallback = _heuristic_index_fallback(pages_meta)
    client = _get_client()
    if client is None or not pages_meta:
        return fallback

    try:
        # Limit visual inspection to first 24 pages to stay fast and cost-effective
        sample_pages = pages_meta[:24]
        page_summary = [
            {
                "idx": idx,
                "page_id": p["page_id"],
                "source_name": p.get("source_name", ""),
                "quality_score": p.get("quality_score", 100),
                "is_dim": p.get("is_dim", False),
                "is_blurry": p.get("is_blurry", False),
                "ocr_snippet": (p.get("ocr_text") or "")[:300],
            }
            for idx, p in enumerate(sample_pages)
        ]

        prompt = (
            f"You are an expert Indian Court Registry Clerk (Munshi) preparing an e-Filing bundle for: {court_label}.\n"
            "Analyze the attached page images (in their current uploaded order) along with the metadata below.\n\n"
            f"Pages metadata (JSON):\n{json.dumps(page_summary, ensure_ascii=False)}\n\n"
            "Return STRICT JSON ONLY with this exact schema:\n"
            "{\n"
            '  "summary": "1-2 sentence summary of the bundle and defects found",\n'
            '  "has_index_page": true/false,\n'
            '  "index_page_id": "page_id string or null",\n'
            '  "suggested_order": ["page_id_1", "page_id_2", ...], // include ALL page_ids\n'
            '  "bookmarks": [{"title": "Short Bookmark Title", "page_index": 0, "level": 1}], // page_index is 0-based in suggested_order\n'
            '  "auto_index_rows": [{"title": "Document description", "annexure": "P-1 or —", "start_page": 1, "end_page": 3, "page_range": "1–3"}],\n'
            '  "missing_annexures": ["Annexure P-2"],\n'
            '  "defect_warnings": [{"severity": "error|warning|info", "code": "CODE", "page_number": 1, "message": "Plain English registry defect note"}]\n'
            "}\n"
            "Rules:\n"
            "- If an Index page exists, reorder suggested_order to match the Index sequence.\n"
            "- If NO Index page exists, keep logical court order (Petition/Application -> Affidavit -> Vakalatnama -> Annexures) and generate auto_index_rows.\n"
            "- Flag any dim, faded, unreadable, sideways, or missing annexures referenced in the Index.\n"
            "- Output JSON only, no markdown commentary."
        )

        contents: List[Any] = [prompt]
        for idx, p in enumerate(sample_pages):
            thumb_path = p.get("thumb_path")
            if thumb_path and os.path.exists(thumb_path):
                contents.append(f"Page idx={idx} page_id={p['page_id']} ({p.get('source_name', '')}):")
                with Image.open(thumb_path) as im:
                    contents.append(im.convert("RGB").copy())

        response, used_model = generate_content_with_fallback(
            client,
            contents=contents,
            config=types.GenerateContentConfig(
                temperature=0.1,
                response_mime_type="application/json",
            ),
        )

        data = _extract_json(response.text or "")
        if not data:
            return fallback

        all_ids = [p["page_id"] for p in pages_meta]
        raw_order = data.get("suggested_order") or []
        valid_order: List[str] = [pid for pid in raw_order if pid in all_ids]
        # Append any pages omitted by AI
        for pid in all_ids:
            if pid not in valid_order:
                valid_order.append(pid)

        if not auto_sequence:
            valid_order = all_ids

        # Sanitize bookmarks
        bookmarks = []
        for bm in data.get("bookmarks") or []:
            try:
                p_idx = int(bm.get("page_index", 0))
                if 0 <= p_idx < len(valid_order):
                    bookmarks.append(
                        {
                            "title": str(bm.get("title") or "Document").strip()[:100],
                            "page_index": p_idx,
                            "level": max(1, min(3, int(bm.get("level", 1)))),
                        }
                    )
            except Exception:
                continue
        if not bookmarks:
            bookmarks = fallback["bookmarks"]

        warnings = []
        for w in data.get("defect_warnings") or []:
            warnings.append(
                {
                    "severity": str(w.get("severity") or "warning").lower(),
                    "code": str(w.get("code") or "AUDIT_NOTE"),
                    "page_number": w.get("page_number"),
                    "message": str(w.get("message") or "").strip(),
                }
            )

        # Merge objective image quality warnings if AI missed them
        existing_pages = {w.get("page_number") for w in warnings if w.get("code") in ("DIM_PAGE", "BLURRY_PAGE")}
        for w in fallback["defect_warnings"]:
            if w.get("code") in ("DIM_PAGE", "BLURRY_PAGE") and w.get("page_number") not in existing_pages:
                warnings.append(w)

        return {
            "ai_used": True,
            "model": used_model,
            "summary": str(data.get("summary") or "Gemini AI analyzed the filing bundle.").strip(),
            "has_index_page": bool(data.get("has_index_page")),
            "index_page_id": data.get("index_page_id") if data.get("index_page_id") in all_ids else None,
            "suggested_order": valid_order,
            "bookmarks": bookmarks,
            "auto_index_rows": data.get("auto_index_rows") or fallback["auto_index_rows"],
            "defect_warnings": warnings,
            "missing_annexures": data.get("missing_annexures") or [],
        }
    except Exception as exc:
        fallback["summary"] = f"Local fallback used (Gemini request failed: {exc.__class__.__name__})."
        return fallback


def transcribe_page_for_typed_copy(image_path: str, ocr_fallback: str = "") -> str:
    """Use Gemini Vision (with fallback chain) to transcribe a dim/faded legal page into clean typed text."""
    client = _get_client()
    if client is None or not os.path.exists(image_path):
        return ocr_fallback.strip() or "[Configure GEMINI_API_KEY in backend/.env or install Tesseract OCR to auto-transcribe this page.]"

    try:
        with Image.open(image_path) as im:
            rgb = im.convert("RGB").copy()

        prompt = (
            "Transcribe ALL readable text from this Indian legal/court document image verbatim "
            "as a clean 'True Typed Copy' for court e-filing. Preserve headings, numbering, paragraphs, "
            "dates, names, Hindi/English text, and mark illegible words as [illegible]. "
            "Do not add commentary or markdown fences."
        )
        response, _ = generate_content_with_fallback(
            client,
            contents=[prompt, rgb],
            config=types.GenerateContentConfig(temperature=0.0),
        )
        text = (response.text or "").strip()
        return text or ocr_fallback.strip()
    except Exception:
        return ocr_fallback.strip()


SMART_BOOKMARK_MAX_BYTES = 450 * 1024  # 450 KB cap per thumbnail


def detect_smart_bookmarks_from_images(
    pages: List[Dict[str, Any]],
    last_label: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Visually inspect a batch of small base64 JPEG page thumbnails (8-12 pages)
    using Gemini 2.5 Flash Vision to detect Indian court document boundaries.
    Supports English, Hindi, bilingual stamps, and scanned court PDFs.
    Returns ONLY pages where a NEW document/section starts (no continuation repeats).
    """
    prev_label = (last_label or "").strip()
    if not pages:
        return {"bookmarks": [], "ai_used": False, "lastLabel": prev_label, "notice": ""}

    client = _get_client()
    if client is None:
        return {
            "bookmarks": [],
            "ai_used": False,
            "lastLabel": prev_label,
            "notice": "GEMINI_API_KEY not configured on server; visual AI scanning skipped for scanned pages.",
        }

    valid_page_nums = set()
    contents: List[Any] = [
        "You are an expert Indian Court Registry Clerk (Munshi) creating e-Filing 3.0 PDF Bookmarks.\n"
        "Visually inspect the attached scanned court page images (English, Hindi, stamps, handwritten titles, photocopies).\n"
        "For EACH page, decide whether it is the START of a NEW document/section or a continuation of the previous document.\n"
        f"Previous batch ended on document label: {json.dumps(prev_label)}\n\n"
        "Use crisp, standard Indian court labels when matched:\n"
        "- Index\n"
        "- Memo of Parties\n"
        "- Synopsis / List of Dates\n"
        "- DAR (Detailed Accident Report)\n"
        "- FIR\n"
        "- FAR (First Accident Report)\n"
        "- Charge Sheet / Final Report\n"
        "- MLC / Medical Record\n"
        "- Post Mortem Report\n"
        "- Legal Notice / Court Notice\n"
        "- Vakalatnama\n"
        "- Affidavit\n"
        "- Plaint / Petition\n"
        "- Written Statement / Reply\n"
        "- Order Sheet / Judgment\n"
        "- Bail Application\n"
        "- Insurance / RC / DL / ID Proof\n"
        "- Annexure (include number if visible, e.g. \"Annexure P-1\", \"Annexure A-2\")\n"
        "If a clearly distinct official document starts with another title (e.g. Site Plan, Mechanical Inspection Report, Driving Licence, Salary Slip, Bank Statement), use that concise title.\n\n"
        "CRITICAL RULES:\n"
        "1. ONLY include a page in 'bookmarks' if a NEW document/section starts on that page.\n"
        "2. Do NOT repeat the same document label on consecutive continuation pages (or if the first page continues the previous batch's lastLabel).\n"
        "3. Return STRICT JSON ONLY (no markdown, no prose):\n"
        '{"bookmarks": [{"pageNumber": 1, "title": "Index"}], "lastLabel": "Index"}\n'
    ]

    attached = 0
    for entry in pages[:12]:
        try:
            pg_num = int(entry.get("pageNumber"))
        except Exception:
            continue
        raw_b64 = str(entry.get("imageBase64") or "").strip()
        if not raw_b64:
            continue
        if "," in raw_b64 and raw_b64.lower().startswith("data:"):
            raw_b64 = raw_b64.split(",", 1)[1].strip()
        try:
            img_bytes = base64.b64decode(raw_b64, validate=False)
        except Exception:
            continue
        if not img_bytes or len(img_bytes) > SMART_BOOKMARK_MAX_BYTES:
            continue

        valid_page_nums.add(pg_num)
        contents.append(f"PAGE {pg_num}:")
        contents.append(types.Part.from_bytes(data=img_bytes, mime_type="image/jpeg"))
        attached += 1

    if attached == 0:
        return {"bookmarks": [], "ai_used": False, "lastLabel": prev_label, "notice": "No valid thumbnail images in batch."}

    try:
        response, used_model = generate_content_with_fallback(
            client,
            contents=contents,
            config=types.GenerateContentConfig(
                temperature=0.05,
                response_mime_type="application/json",
            ),
        )
        data = _extract_json(response.text or "")
        if not data:
            return {"bookmarks": [], "ai_used": True, "model": used_model, "lastLabel": prev_label, "notice": "Could not parse AI response for batch."}

        raw_bms = data.get("bookmarks") or []
        cleaned: List[Dict[str, Any]] = []
        running_label = prev_label
        # Sort by pageNumber so consecutive dedup is deterministic
        sortable = []
        for bm in raw_bms:
            try:
                pn = int(bm.get("pageNumber"))
                title = " ".join(str(bm.get("title") or "").split()).strip()[:90]
                if pn in valid_page_nums and title:
                    sortable.append((pn, title))
            except Exception:
                continue
        sortable.sort(key=lambda x: x[0])

        for pn, title in sortable:
            if running_label and title.lower() == running_label.lower():
                continue
            cleaned.append({"pageNumber": pn, "title": title})
            running_label = title

        final_last = str(data.get("lastLabel") or running_label or prev_label).strip()[:90]
        return {
            "bookmarks": cleaned,
            "ai_used": True,
            "model": used_model,
            "lastLabel": final_last,
            "notice": "",
        }
    except Exception as exc:
        return {
            "bookmarks": [],
            "ai_used": False,
            "lastLabel": prev_label,
            "notice": f"AI visual scan failed for this batch ({exc.__class__.__name__}).",
        }
