"""
eMunshi — Intern & Student Desk Backend Module
Provides 6 practical tools for Indian law students & court interns:
  1. 1-Click Case Brief Generator (.docx / A4 PDF)
  2. Old ↔ New Law Converter (85+ IPC↔BNS, CrPC↔BNSS, IEA↔BSA mappings + Gemini fallback)
  3. List of Dates & Events (Synopsis) Maker (.docx / A4 PDF)
  4. Ready-to-Edit Intern Drafts (.docx generator — 6 daily court templates)
  5. Practical File & Moot Memorial Formatter (.docx with TOC & page numbers)
  6. Internship Diary Exporter (formal College Submission A4 PDF)

All exports are strictly unbranded (zero app watermarks) and written inside
caller-managed isolated temp directories for instant zero-retention deletion.
"""

from __future__ import annotations

import base64
from datetime import datetime
import json
import os
import re
from typing import Any, Dict, List, Optional, Tuple

import pymupdf as fitz  # PyMuPDF
from dotenv import load_dotenv

from .gemini_client import generate_content_with_fallback, get_primary_gemini_model
from .pdf_fonts import estimate_block_height, finalize_unicode_pdf, insert_rich_text

VALID_DRAFT_TYPES = {"exemption", "adjournment", "vakalatnama", "ni138", "affidavit", "rti"}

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

try:
    from docx import Document
    from docx.enum.table import WD_TABLE_ALIGNMENT
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    from docx.shared import Inches, Pt, RGBColor
    HAS_DOCX = True
except Exception:
    Document = None
    HAS_DOCX = False

MODEL_NAME = get_primary_gemini_model()
A4_WIDTH_PT = 595.28
A4_HEIGHT_PT = 841.89
MAX_TEXT_CHARS = 25000
MAX_VISION_PAGES = 6
MAX_VISION_IMAGE_BYTES = 800 * 1024


def _decode_vision_images(page_images: Optional[List[str]]) -> List[bytes]:
    """Decode up to 6 compact base64 JPEG page images into raw bytes (in-memory only)."""
    if not page_images:
        return []
    blobs: List[bytes] = []
    for raw in page_images[:MAX_VISION_PAGES]:
        s = str(raw or "").strip()
        if not s:
            continue
        if "," in s and s.lower().startswith("data:"):
            s = s.split(",", 1)[1].strip()
        try:
            data = base64.b64decode(s, validate=False)
        except Exception:
            continue
        if data and len(data) <= MAX_VISION_IMAGE_BYTES:
            blobs.append(data)
    return blobs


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
    cleaned = re.sub(r"^```(?:json)?\s*", "", raw.strip(), flags=re.IGNORECASE)
    cleaned = re.sub(r"\s*```$", "", cleaned)
    try:
        data = json.loads(cleaned)
        if isinstance(data, dict):
            return data
    except Exception:
        pass
    m = re.search(r"\{[\s\S]*\}", cleaned)
    if m:
        try:
            data = json.loads(m.group(0))
            if isinstance(data, dict):
                return data
        except Exception:
            pass
    return None


def extract_text_from_file(file_path: str, filename: str) -> str:
    """Extract readable plain text from PDF, DOCX, or TXT files. Raises ValueError on corrupt files."""
    ext = os.path.splitext(filename.lower())[1]
    if ext == ".pdf":
        try:
            doc = fitz.open(file_path)
        except Exception as exc:
            raise ValueError(f"Invalid or corrupted PDF file: {filename}") from exc
        try:
            if doc.is_encrypted and not doc.authenticate(""):
                raise ValueError(f"Encrypted PDF cannot be read: {filename}")
            chunks = [doc[i].get_text("text") for i in range(min(len(doc), 60))]
            return "\n".join(chunks).strip()
        finally:
            doc.close()
    if ext == ".docx":
        if not HAS_DOCX:
            raise ValueError("DOCX reader is not installed on the server.")
        try:
            d = Document(file_path)
            return "\n".join(p.text for p in d.paragraphs).strip()
        except Exception as exc:
            raise ValueError(f"Invalid or corrupted DOCX file: {filename}") from exc
    with open(file_path, "r", encoding="utf-8", errors="replace") as f:
        return f.read().strip()


def _wrap_fitz(text: str, max_w: float, fontsize: float, fontname: str = "tiro") -> List[str]:
    words = str(text or "").split()
    if not words:
        return []
    lines: List[str] = []
    cur = words[0]
    for w in words[1:]:
        cand = f"{cur} {w}"
        if fitz.get_text_length(cand, fontname=fontname, fontsize=fontsize) <= max_w:
            cur = cand
        else:
            lines.append(cur)
            cur = w
    lines.append(cur)
    return lines


def _set_run_tnr(run: Any, size_pt: float = 12.0, bold: bool = False, italic: bool = False) -> None:
    run.font.name = "Times New Roman"
    run.font.size = Pt(size_pt)
    run.bold = bold
    run.italic = italic
    run.font.color.rgb = RGBColor(0, 0, 0)


def _configure_court_docx(doc: Any, line_spacing: float = 1.5, margin_in: float = 1.0) -> None:
    for sec in doc.sections:
        sec.top_margin = Inches(margin_in)
        sec.bottom_margin = Inches(margin_in)
        sec.left_margin = Inches(margin_in)
        sec.right_margin = Inches(margin_in)
    normal = doc.styles["Normal"]
    normal.font.name = "Times New Roman"
    normal.font.size = Pt(12)
    normal.paragraph_format.line_spacing = line_spacing


def _add_page_number_field(paragraph: Any) -> None:
    """Insert a dynamic Word PAGE field into a footer paragraph."""
    run = paragraph.add_run()
    _set_run_tnr(run, 10.5)
    fld_begin = OxmlElement("w:fldChar")
    fld_begin.set(qn("w:fldCharType"), "begin")
    instr = OxmlElement("w:instrText")
    instr.set(qn("xml:space"), "preserve")
    instr.text = " PAGE "
    fld_sep = OxmlElement("w:fldChar")
    fld_sep.set(qn("w:fldCharType"), "separate")
    fld_end = OxmlElement("w:fldChar")
    fld_end.set(qn("w:fldCharType"), "end")
    run._r.append(fld_begin)
    run._r.append(instr)
    run._r.append(fld_sep)
    run._r.append(fld_end)


# ==================== TOOL 1: 1-CLICK CASE BRIEF GENERATOR ====================

def generate_case_brief(raw_text: str, page_images: Optional[List[str]] = None) -> Dict[str, Any]:
    text = (raw_text or "").strip()[:MAX_TEXT_CHARS]
    img_blobs = _decode_vision_images(page_images)
    if not text and not img_blobs:
        return {
            "ai_used": False,
            "brief": {
                "title_citation": "Not provided",
                "facts": "No text or readable pages supplied.",
                "issues": "",
                "arguments_petitioner": "",
                "arguments_respondent": "",
                "ratio": "",
                "held": "",
            },
        }

    client = _get_gemini_client()
    if client is not None:
        try:
            base_prompt = (
                "You are an expert Indian law professor and court clerk. Read the judgment content below "
                "(text and/or scanned court page images in English or Hindi) and produce a crisp, structured "
                "Case Brief suitable for law students and advocates.\n"
                "Return STRICT JSON ONLY with these exact string keys:\n"
                '{"title_citation": "", "facts": "", "issues": "", '
                '"arguments_petitioner": "", "arguments_respondent": "", "ratio": "", "held": ""}\n'
            )
            if img_blobs:
                contents: Any = [base_prompt]
                if text:
                    contents.append(f"\nAdditional Text:\n{text}")
                for idx, blob in enumerate(img_blobs, start=1):
                    contents.append(f"\nPAGE {idx}:")
                    contents.append(types.Part.from_bytes(data=blob, mime_type="image/jpeg"))
            else:
                contents = f"{base_prompt}\nJudgment Text:\n{text}"

            resp, used_model = generate_content_with_fallback(
                client,
                contents=contents,
                config=types.GenerateContentConfig(temperature=0.1, response_mime_type="application/json"),
            )
            parsed = _extract_json(resp.text or "")
            if parsed and (parsed.get("facts") or parsed.get("held") or parsed.get("title_citation")):
                return {
                    "ai_used": True,
                    "model": used_model,
                    "vision_used": bool(img_blobs),
                    "brief": {
                        "title_citation": str(parsed.get("title_citation") or "Case Brief").strip(),
                        "facts": str(parsed.get("facts") or "").strip(),
                        "issues": str(parsed.get("issues") or "").strip(),
                        "arguments_petitioner": str(parsed.get("arguments_petitioner") or "").strip(),
                        "arguments_respondent": str(parsed.get("arguments_respondent") or "").strip(),
                        "ratio": str(parsed.get("ratio") or "").strip(),
                        "held": str(parsed.get("held") or "").strip(),
                    },
                }
        except Exception:
            pass

    if not text and img_blobs:
        return {
            "ai_used": False,
            "vision_used": False,
            "notice": "Scanned PDF requires Gemini 2.5 Flash Vision (GEMINI_API_KEY missing or temporarily unavailable). Please retry or paste text directly.",
            "brief": {
                "title_citation": "Scanned PDF — AI Vision Unavailable",
                "facts": "No selectable text was found in this PDF and Gemini Vision could not be reached.",
                "issues": "Retry once the AI engine is active, or paste the relevant judgment text directly.",
                "arguments_petitioner": "—",
                "arguments_respondent": "—",
                "ratio": "—",
                "held": "—",
            },
        }

    # Heuristic local fallback
    lines = [" ".join(ln.split()).strip() for ln in text.splitlines() if ln.strip()]
    title = lines[0][:120] if lines else "Case Brief"
    joined = " ".join(lines)

    def _grab(pattern: str, fallback: str) -> str:
        m = re.search(pattern, joined, re.IGNORECASE)
        if m:
            return m.group(1).strip()[:700]
        return fallback

    return {
        "ai_used": False,
        "brief": {
            "title_citation": title,
            "facts": _grab(r"(?:facts|brief facts|background)[:\s\-]+(.{40,650})", joined[:550]),
            "issues": _grab(r"(?:issues?|questions? (?:of law|for determination))[:\s\-]+(.{30,500})", "Verify key legal questions raised from the full judgment text."),
            "arguments_petitioner": _grab(r"(?:petitioner|appellant)(?:'s)?\s+(?:contentions?|arguments?|submissions?)[:\s\-]+(.{30,500})", "Review petitioner/appellant submissions in the full judgment."),
            "arguments_respondent": _grab(r"(?:respondent)(?:'s)?\s+(?:contentions?|arguments?|submissions?)[:\s\-]+(.{30,500})", "Review respondent submissions in the full judgment."),
            "ratio": _grab(r"(?:ratio decidendi|observed|principles? laid down)[:\s\-]+(.{30,550})", "Configure GEMINI_API_KEY in backend/.env for AI-extracted Ratio Decidendi."),
            "held": _grab(r"(?:held|order|conclusion|disposed of)[:\s\-]+(.{20,450})", lines[-1][:400] if lines else ""),
        },
    }


def export_case_brief_docx(brief: Dict[str, Any], out_path: str) -> str:
    doc = Document()
    _configure_court_docx(doc, line_spacing=1.5, margin_in=1.0)

    h = doc.add_paragraph()
    h.alignment = WD_ALIGN_PARAGRAPH.CENTER
    _set_run_tnr(h.add_run("CASE BRIEF"), 14, bold=True)

    t = doc.add_paragraph()
    t.alignment = WD_ALIGN_PARAGRAPH.CENTER
    _set_run_tnr(t.add_run(str(brief.get("title_citation") or "")), 12.5, bold=True)

    sections = [
        ("1. Material Facts", brief.get("facts", "")),
        ("2. Issues for Determination", brief.get("issues", "")),
        ("3. Arguments — Petitioner / Appellant", brief.get("arguments_petitioner", "")),
        ("4. Arguments — Respondent", brief.get("arguments_respondent", "")),
        ("5. Ratio Decidendi", brief.get("ratio", "")),
        ("6. Held / Final Order", brief.get("held", "")),
    ]
    for heading, body in sections:
        ph = doc.add_paragraph()
        ph.paragraph_format.space_before = Pt(10)
        ph.paragraph_format.space_after = Pt(3)
        _set_run_tnr(ph.add_run(heading), 12, bold=True)

        pb = doc.add_paragraph()
        pb.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
        _set_run_tnr(pb.add_run(str(body or "—")), 12)

    doc.save(out_path)
    return out_path


def export_case_brief_pdf(brief: Dict[str, Any], out_path: str) -> str:
    doc = fitz.open()
    try:
        ml, mr, mt, mb = 58.0, 52.0, 58.0, 56.0
        cw = A4_WIDTH_PT - ml - mr
        page = doc.new_page(width=A4_WIDTH_PT, height=A4_HEIGHT_PT)
        y = mt

        def _check(need: float = 24.0) -> None:
            nonlocal page, y
            if y + need > A4_HEIGHT_PT - mb:
                page = doc.new_page(width=A4_WIDTH_PT, height=A4_HEIGHT_PT)
                y = mt

        insert_rich_text(page, fitz.Rect(ml, y, ml + cw, y + 24), "CASE BRIEF", fontsize=14, bold=True, align="center")
        y += 24
        tc = str(brief.get("title_citation") or "")
        tch = estimate_block_height(tc, cw, fontsize=12.5, line_height=1.35) + 4
        insert_rich_text(page, fitz.Rect(ml, y, ml + cw, y + tch), tc, fontsize=12.5, bold=True, align="center", line_height=1.35)
        y += tch + 4
        page.draw_line((ml, y), (A4_WIDTH_PT - mr, y), color=(0, 0, 0), width=0.9)
        y += 18

        sections = [
            ("1. Material Facts", brief.get("facts", "")),
            ("2. Issues for Determination", brief.get("issues", "")),
            ("3. Arguments — Petitioner / Appellant", brief.get("arguments_petitioner", "")),
            ("4. Arguments — Respondent", brief.get("arguments_respondent", "")),
            ("5. Ratio Decidendi", brief.get("ratio", "")),
            ("6. Held / Final Order", brief.get("held", "")),
        ]
        for heading, body in sections:
            body_txt = str(body or "—")
            bh = estimate_block_height(body_txt, cw, fontsize=11.5, line_height=1.4) + 6
            _check(24 + min(bh, 60))
            insert_rich_text(page, fitz.Rect(ml, y, ml + cw, y + 20), heading, fontsize=12, bold=True)
            y += 20
            _check(bh)
            insert_rich_text(page, fitz.Rect(ml, y, ml + cw, y + bh), body_txt, fontsize=11.5, align="justify", line_height=1.4)
            y += bh + 10

        return finalize_unicode_pdf(doc, out_path)
    finally:
        doc.close()


# ==================== TOOL 2: OLD ↔ NEW LAW CONVERTER (85+ SECTIONS) ====================

LAW_CONVERSION_TABLE: List[Dict[str, str]] = [
    # IPC ↔ BNS (Core Criminal Offences)
    {"old": "120B IPC", "new": "61(2) BNS", "topic": "Criminal Conspiracy", "change": "Consolidated under Section 61 BNS."},
    {"old": "121 IPC", "new": "147 BNS", "topic": "Waging war against Government", "change": "Renumbered; retains death/life penalty."},
    {"old": "124A IPC", "new": "152 BNS", "topic": "Sedition / Sovereignty & Integrity", "change": "Sedition term dropped; replaced by acts endangering sovereignty, unity & integrity of India."},
    {"old": "141 IPC", "new": "189(1) BNS", "topic": "Unlawful Assembly", "change": "Renumbered with reorganized punishment clauses."},
    {"old": "143 IPC", "new": "189(2) BNS", "topic": "Punishment for Unlawful Assembly", "change": "Renumbered."},
    {"old": "146 IPC", "new": "191(1) BNS", "topic": "Rioting", "change": "Renumbered."},
    {"old": "147 IPC", "new": "191(2) BNS", "topic": "Punishment for Rioting", "change": "Renumbered."},
    {"old": "148 IPC", "new": "191(3) BNS", "topic": "Rioting with Deadly Weapon", "change": "Punishment enhanced up to 5 years."},
    {"old": "149 IPC", "new": "190 BNS", "topic": "Common Object (Unlawful Assembly)", "change": "Renumbered."},
    {"old": "153A IPC", "new": "196 BNS", "topic": "Promoting Enmity Between Groups", "change": "Explicitly includes electronic communication."},
    {"old": "171E IPC", "new": "173 BNS", "topic": "Bribery at Elections", "change": "Renumbered."},
    {"old": "186 IPC", "new": "221 BNS", "topic": "Obstructing Public Servant", "change": "Fine revised."},
    {"old": "188 IPC", "new": "223 BNS", "topic": "Disobedience to Public Servant Order", "change": "Fine amounts updated."},
    {"old": "191 IPC", "new": "227 BNS", "topic": "Giving False Evidence (Perjury)", "change": "Renumbered."},
    {"old": "193 IPC", "new": "229 BNS", "topic": "Punishment for False Evidence", "change": "Renumbered."},
    {"old": "201 IPC", "new": "238 BNS", "topic": "Causing Disappearance of Evidence", "change": "Renumbered."},
    {"old": "211 IPC", "new": "248 BNS", "topic": "False Charge of Offence", "change": "Imprisonment limits revised."},
    {"old": "279 IPC", "new": "281 BNS", "topic": "Rash Driving on Public Way", "change": "Renumbered."},
    {"old": "294 IPC", "new": "296 BNS", "topic": "Obscene Acts and Songs", "change": "Renumbered."},
    {"old": "295A IPC", "new": "299 BNS", "topic": "Outraging Religious Feelings", "change": "Covers electronic/digital means."},
    {"old": "299 IPC", "new": "100 BNS", "topic": "Culpable Homicide", "change": "Renumbered."},
    {"old": "300 IPC", "new": "101 BNS", "topic": "Murder (Definition)", "change": "Renumbered."},
    {"old": "302 IPC", "new": "103(1) BNS", "topic": "Punishment for Murder", "change": "103(2) adds specific punishment for mob lynching."},
    {"old": "304 IPC", "new": "105 BNS", "topic": "Culpable Homicide Not Amounting to Murder", "change": "Renumbered."},
    {"old": "304A IPC", "new": "106(1) BNS", "topic": "Death by Negligence", "change": "Increased punishment up to 5 years; hit-and-run in 106(2) (not yet notified)."},
    {"old": "304B IPC", "new": "80 BNS", "topic": "Dowry Death", "change": "Renumbered; moved to offences against women."},
    {"old": "306 IPC", "new": "108 BNS", "topic": "Abetment of Suicide", "change": "Renumbered."},
    {"old": "307 IPC", "new": "109 BNS", "topic": "Attempt to Murder", "change": "Renumbered."},
    {"old": "308 IPC", "new": "110 BNS", "topic": "Attempt to Commit Culpable Homicide", "change": "Renumbered."},
    {"old": "319 IPC", "new": "114 BNS", "topic": "Hurt", "change": "Renumbered."},
    {"old": "320 IPC", "new": "116 BNS", "topic": "Grievous Hurt", "change": "Reduced incapacitation period from 20 days to 15 days."},
    {"old": "323 IPC", "new": "115(2) BNS", "topic": "Voluntarily Causing Hurt", "change": "Renumbered; fine updated."},
    {"old": "324 IPC", "new": "118(1) BNS", "topic": "Hurt by Dangerous Weapons", "change": "Renumbered."},
    {"old": "325 IPC", "new": "117(2) BNS", "topic": "Voluntarily Causing Grievous Hurt", "change": "Renumbered."},
    {"old": "326 IPC", "new": "118(2) BNS", "topic": "Grievous Hurt by Dangerous Weapons", "change": "Renumbered."},
    {"old": "326A IPC", "new": "124(1) BNS", "topic": "Acid Attack", "change": "Moved to dedicated chapter on hurt."},
    {"old": "34 IPC", "new": "3(5) BNS", "topic": "Common Intention", "change": "Moved into General Explanations under Section 3."},
    {"old": "341 IPC", "new": "126(2) BNS", "topic": "Wrongful Restraint", "change": "Fine increased to ₹5,000."},
    {"old": "342 IPC", "new": "127(2) BNS", "topic": "Wrongful Confinement", "change": "Fine increased to ₹5,000."},
    {"old": "353 IPC", "new": "132 BNS", "topic": "Assault on Public Servant", "change": "Renumbered."},
    {"old": "354 IPC", "new": "74 BNS", "topic": "Outraging Modesty of Woman", "change": "Moved to Chapter V (Women & Children)."},
    {"old": "354A IPC", "new": "75 BNS", "topic": "Sexual Harassment", "change": "Renumbered."},
    {"old": "354D IPC", "new": "78 BNS", "topic": "Stalking", "change": "Renumbered."},
    {"old": "363 IPC", "new": "137(2) BNS", "topic": "Kidnapping", "change": "Renumbered."},
    {"old": "375 IPC", "new": "63 BNS", "topic": "Rape (Definition)", "change": "Age threshold updated to 18 years in exception."},
    {"old": "376 IPC", "new": "64 BNS", "topic": "Punishment for Rape", "change": "Gang rape & minor provisions organized in Sec 65–70."},
    {"old": "379 IPC", "new": "303(2) BNS", "topic": "Theft (Punishment)", "change": "Adds community service option for petty theft under ₹5,000."},
    {"old": "380 IPC", "new": "305 BNS", "topic": "Theft in Dwelling House", "change": "Includes theft of idol/property of government."},
    {"old": "384 IPC", "new": "308(2) BNS", "topic": "Extortion", "change": "Punishment enhanced up to 7 years."},
    {"old": "392 IPC", "new": "309(4) BNS", "topic": "Robbery", "change": "Snatching newly introduced as separate offence (Sec 304 BNS)."},
    {"old": "395 IPC", "new": "310(2) BNS", "topic": "Dacoity", "change": "Renumbered."},
    {"old": "406 IPC", "new": "316(2) BNS", "topic": "Criminal Breach of Trust", "change": "Enhanced imprisonment up to 5 years."},
    {"old": "415 IPC", "new": "318(1) BNS", "topic": "Cheating (Definition)", "change": "Renumbered."},
    {"old": "420 IPC", "new": "318(4) BNS", "topic": "Cheating & Dishonestly Inducing Delivery of Property", "change": "Renumbered directly under Section 318(4) BNS."},
    {"old": "425 IPC", "new": "324(1) BNS", "topic": "Mischief", "change": "Monetary thresholds revised."},
    {"old": "441 IPC", "new": "329(1) BNS", "topic": "Criminal Trespass", "change": "Renumbered."},
    {"old": "463 IPC", "new": "336(1) BNS", "topic": "Forgery", "change": "Renumbered."},
    {"old": "465 IPC", "new": "336(2) BNS", "topic": "Punishment for Forgery", "change": "Renumbered."},
    {"old": "467 IPC", "new": "338 BNS", "topic": "Forgery of Valuable Security / Will", "change": "Renumbered."},
    {"old": "468 IPC", "new": "336(3) BNS", "topic": "Forgery for Purpose of Cheating", "change": "Renumbered."},
    {"old": "471 IPC", "new": "340(2) BNS", "topic": "Using Forged Document as Genuine", "change": "Renumbered."},
    {"old": "498A IPC", "new": "85 & 86 BNS", "topic": "Cruelty by Husband or Relatives", "change": "Split into Sec 85 (punishment) and Sec 86 (definition of cruelty)."},
    {"old": "499 IPC", "new": "356(1) BNS", "topic": "Defamation (Definition)", "change": "Renumbered."},
    {"old": "500 IPC", "new": "356(2) BNS", "topic": "Punishment for Defamation", "change": "Adds community service as an alternative punishment."},
    {"old": "504 IPC", "new": "352 BNS", "topic": "Intentional Insult to Provoke Breach of Peace", "change": "Renumbered."},
    {"old": "506 IPC", "new": "351(2) & (3) BNS", "topic": "Criminal Intimidation", "change": "Renumbered."},
    {"old": "509 IPC", "new": "79 BNS", "topic": "Insulting Modesty of Woman", "change": "Renumbered."},
    {"old": "511 IPC", "new": "62 BNS", "topic": "Attempt to Commit Offences", "change": "Renumbered."},
    # CrPC ↔ BNSS (Criminal Procedure)
    {"old": "41 CrPC", "new": "35(1) BNSS", "topic": "When Police May Arrest Without Warrant", "change": "Adds prior DSP permission for certain offences (age>60 / infirm)."},
    {"old": "41A CrPC", "new": "35(3) BNSS", "topic": "Notice of Appearance Before Police Officer", "change": "Mandatory notice for offences up to 7 years (Arnesh Kumar codified)."},
    {"old": "125 CrPC", "new": "144 BNSS", "topic": "Maintenance of Wives, Children & Parents", "change": "Substantively identical; renumbered."},
    {"old": "144 CrPC", "new": "163 BNSS", "topic": "Urgent Order in Nuisance / Apprehended Danger", "change": "Renumbered."},
    {"old": "154 CrPC", "new": "173 BNSS", "topic": "FIR (Zero FIR & e-FIR)", "change": "Explicitly codifies Zero FIR and electronic FIR (signature within 3 days)."},
    {"old": "156(3) CrPC", "new": "175(3) BNSS", "topic": "Magistrate Ordering Police Investigation", "change": "Requires sworn affidavit & prior approach to SP; magistrate may hear police."},
    {"old": "161 CrPC", "new": "180 BNSS", "topic": "Examination of Witnesses by Police", "change": "Statements may be recorded by audio-video electronic means."},
    {"old": "164 CrPC", "new": "183 BNSS", "topic": "Confessions & Statements Before Magistrate", "change": "Audio-video recording allowed; mandatory for certain offences."},
    {"old": "167 CrPC", "new": "187 BNSS", "topic": "Remand / Default Bail (60/90 days)", "change": "Police custody up to 15 days may be taken in staggered spells during first 40/60 days."},
    {"old": "173 CrPC", "new": "193 BNSS", "topic": "Chargesheet / Police Report", "change": "Requires updating victim within 90 days; electronic filing permitted."},
    {"old": "200 CrPC", "new": "223 BNSS", "topic": "Examination of Complainant", "change": "Accused gets right to be heard before cognizance on private complaint."},
    {"old": "227 CrPC", "new": "250 BNSS", "topic": "Discharge (Sessions Trial)", "change": "60-day timeline added for accused to apply for discharge."},
    {"old": "313 CrPC", "new": "351 BNSS", "topic": "Examination of Accused", "change": "Renumbered."},
    {"old": "319 CrPC", "new": "358 BNSS", "topic": "Power to Proceed Against Additional Accused", "change": "Renumbered."},
    {"old": "320 CrPC", "new": "359 BNSS", "topic": "Compounding of Offences", "change": "Renumbered."},
    {"old": "357A CrPC", "new": "396 BNSS", "topic": "Victim Compensation Scheme", "change": "Renumbered."},
    {"old": "372 CrPC", "new": "413 BNSS", "topic": "Victim's Right to Appeal", "change": "Renumbered."},
    {"old": "374 CrPC", "new": "415 BNSS", "topic": "Appeals from Convictions", "change": "Renumbered."},
    {"old": "389 CrPC", "new": "430 BNSS", "topic": "Suspension of Sentence Pending Appeal", "change": "Renumbered."},
    {"old": "436A CrPC", "new": "479 BNSS", "topic": "Maximum Period for Undertrial Detention", "change": "First-time offenders eligible for bail after 1/3rd of maximum sentence."},
    {"old": "437 CrPC", "new": "480 BNSS", "topic": "Bail in Non-Bailable Offences (Magistrate)", "change": "Renumbered."},
    {"old": "438 CrPC", "new": "482 BNSS", "topic": "Anticipatory Bail", "change": "Removes certain proviso conditions; excludes specific gang-rape offences."},
    {"old": "439 CrPC", "new": "483 BNSS", "topic": "Special Bail Powers (High Court / Sessions)", "change": "Renumbered."},
    {"old": "482 CrPC", "new": "528 BNSS", "topic": "Inherent Powers of High Court (Quashing)", "change": "Substantively identical; renumbered."},
    # IEA ↔ BSA (Indian Evidence Act ↔ Bharatiya Sakshya Adhiniyam)
    {"old": "3 IEA", "new": "2(1) BSA", "topic": "Definitions (Document, Electronic Record, Evidence)", "change": "Explicitly includes digital/electronic records as primary documents."},
    {"old": "24 IEA", "new": "22 BSA", "topic": "Confession by Inducement, Threat or Promise", "change": "Adds 'coercion' explicitly."},
    {"old": "25 IEA", "new": "23(1) BSA", "topic": "Confession to Police Officer Not Admissible", "change": "Combined with Sec 26 into Section 23 BSA."},
    {"old": "27 IEA", "new": "23(2) Proviso BSA", "topic": "Discovery Statement in Police Custody", "change": "Retained as proviso to Section 23(2) BSA."},
    {"old": "32 IEA", "new": "26 BSA", "topic": "Dying Declaration", "change": "Renumbered."},
    {"old": "45 IEA", "new": "39 BSA", "topic": "Opinion of Experts", "change": "Integrates examiners of electronic evidence."},
    {"old": "59 & 60 IEA", "new": "54 & 55 BSA", "topic": "Oral Evidence Must Be Direct", "change": "Renumbered."},
    {"old": "62 IEA", "new": "57 BSA", "topic": "Primary Evidence", "change": "Expands explanations for electronic/digital records."},
    {"old": "65B IEA", "new": "63 BSA", "topic": "Admissibility of Electronic Records (Certificate)", "change": "Retains mandatory certificate with added hash value format in Schedule."},
    {"old": "101 IEA", "new": "104 BSA", "topic": "Burden of Proof", "change": "Renumbered."},
    {"old": "106 IEA", "new": "109 BSA", "topic": "Fact Especially Within Knowledge", "change": "Renumbered."},
    {"old": "113B IEA", "new": "118 BSA", "topic": "Presumption as to Dowry Death", "change": "Renumbered."},
    {"old": "114 IEA", "new": "119 BSA", "topic": "Court May Presume Certain Facts", "change": "Renumbered."},
    {"old": "115 IEA", "new": "120 BSA", "topic": "Estoppel", "change": "Renumbered."},
    {"old": "126 IEA", "new": "132 BSA", "topic": "Privileged Advocate-Client Communication", "change": "Renumbered."},
    {"old": "137 & 138 IEA", "new": "142 & 143 BSA", "topic": "Examination-in-Chief & Cross-Examination", "change": "Renumbered."},
    {"old": "154 IEA", "new": "157 BSA", "topic": "Hostile Witness", "change": "Renumbered."},
    {"old": "165 IEA", "new": "168 BSA", "topic": "Judge's Power to Put Questions", "change": "Renumbered."},
]


def _extract_code_numbers(text: str) -> List[str]:
    """Return normalized numeric section tokens like '420', '498a', '65b', '318'."""
    return [t.lower() for t in re.findall(r"\b(\d+[a-z]?)\b", text or "", re.IGNORECASE)]


def convert_law_section(query: str) -> Dict[str, Any]:
    q = (query or "").strip()
    if not q:
        return {"results": LAW_CONVERSION_TABLE[:10], "engine": "local_table", "ai_used": False}

    ql = q.lower()
    code_words = {"ipc", "bns", "crpc", "bnss", "iea", "bsa", "sec", "section", "s", "u"}
    tokens = [t for t in re.findall(r"[a-z0-9]+", ql) if t]
    num_tokens = _extract_code_numbers(ql)
    query_codes = [t for t in tokens if t in {"ipc", "bns", "crpc", "bnss", "iea", "bsa"}]
    topic_tokens = [t for t in tokens if t not in code_words and t not in num_tokens]

    scored: List[Tuple[int, Dict[str, str]]] = []
    for row in LAW_CONVERSION_TABLE:
        old_l = row["old"].lower()
        new_l = row["new"].lower()
        topic_l = row["topic"].lower()
        change_l = row["change"].lower()
        row_nums = set(_extract_code_numbers(f"{old_l} {new_l}"))

        # CRITICAL FIX: if user queried a specific section number (e.g. "9999 IPC"),
        # require that section number to actually exist in the row — never return random IPC rows!
        if num_tokens:
            if not any(nt in row_nums for nt in num_tokens):
                continue

        score = 0
        if ql in old_l or ql in new_l:
            score += 30

        # Boost exact code+number match (e.g. "420 IPC", "438 CrPC", "65B IEA")
        for nt in num_tokens:
            if nt in _extract_code_numbers(old_l) or nt in _extract_code_numbers(new_l):
                score += 18
        for cw in query_codes:
            if cw in old_l or cw in new_l:
                score += 6

        for tok in topic_tokens:
            if tok in topic_l:
                score += 10
            elif tok in change_l:
                score += 3

        # Practical advocate ranking boost: plain "318 BNS" or "cheating" prefers 318(4) BNS ↔ 420 IPC
        if ("318" in num_tokens or "cheating" in topic_tokens) and "420 ipc" in old_l:
            score += 3

        if score > 0:
            scored.append((score, row))

    scored.sort(key=lambda x: x[0], reverse=True)
    if scored:
        return {
            "results": [r for _, r in scored[:8]],
            "engine": "local_table",
            "ai_used": False,
        }

    # Gemini fallback for uncommon or newly searched sections
    client = _get_gemini_client()
    if client is not None:
        try:
            prompt = (
                "Convert the Indian law section query between Old Codes (IPC/CrPC/IEA) and "
                "New Codes (BNS/BNSS/BSA). Return STRICT JSON ONLY:\n"
                '{"results": [{"old": "Section X IPC/CrPC/IEA", "new": "Section Y BNS/BNSS/BSA", '
                '"topic": "Title", "change": "1-sentence key change"}]}\n'
                "If the section does not exist in IPC/CrPC/IEA/BNS/BNSS/BSA, return {\"results\": []}.\n"
                f"Query: {q}"
            )
            resp, used_model = generate_content_with_fallback(
                client,
                contents=prompt,
                config=types.GenerateContentConfig(temperature=0.0, response_mime_type="application/json"),
            )
            data = _extract_json(resp.text or "")
            if data and isinstance(data.get("results"), list) and data["results"]:
                return {"results": data["results"][:5], "engine": "gemini", "model": used_model, "ai_used": True}
        except Exception:
            pass

    return {
        "results": [],
        "engine": "local_table",
        "ai_used": False,
        "notice": "Section not found in built-in 110-section mapping table. Try e.g. '420 IPC', '438 CrPC', '65B IEA', or '318 BNS'.",
    }


# ==================== TOOL 3: LIST OF DATES & EVENTS (SYNOPSIS) MAKER ====================

def _parse_date_sort_key(date_str: str) -> Tuple[int, int, int]:
    """Parse common Indian date formats into (YYYY, MM, DD) for chronological sorting."""
    s = re.sub(r"(\d+)(?:st|nd|rd|th)\b", r"\1", str(date_str or "").strip(), flags=re.IGNORECASE)
    s = s.replace(",", " ").strip()
    fmts = (
        "%d.%m.%Y", "%d/%m/%Y", "%d-%m-%Y",
        "%d.%m.%y", "%d/%m/%y", "%d-%m-%y",
        "%Y-%m-%d", "%Y/%m/%d",
        "%d %b %Y", "%d %B %Y",
    )
    for fmt in fmts:
        try:
            dt = datetime.strptime(" ".join(s.split()), fmt)
            return (dt.year, dt.month, dt.day)
        except ValueError:
            continue
    return (9999, 12, 31)


def _sort_events_chronologically(events: List[Dict[str, str]]) -> List[Dict[str, str]]:
    return [
        ev for _, ev in sorted(
            enumerate(events),
            key=lambda pair: (_parse_date_sort_key(pair[1].get("date", "")), pair[0]),
        )
    ]


def extract_list_of_dates(raw_text: str, page_images: Optional[List[str]] = None) -> Dict[str, Any]:
    text = (raw_text or "").strip()[:MAX_TEXT_CHARS]
    img_blobs = _decode_vision_images(page_images)
    if not text and not img_blobs:
        return {"events": [], "ai_used": False}

    client = _get_gemini_client()
    if client is not None:
        try:
            base_prompt = (
                "Extract all key dates and factual events chronologically from the Indian legal content below "
                "(text and/or scanned court page images in English or Hindi) into a clean Court "
                "'List of Dates & Events' (Synopsis). Return STRICT JSON ONLY:\n"
                '{"events": [{"date": "DD.MM.YYYY", "event": "Concise factual description"}]}\n'
            )
            if img_blobs:
                contents: Any = [base_prompt]
                if text:
                    contents.append(f"\nAdditional Text:\n{text}")
                for idx, blob in enumerate(img_blobs, start=1):
                    contents.append(f"\nPAGE {idx}:")
                    contents.append(types.Part.from_bytes(data=blob, mime_type="image/jpeg"))
            else:
                contents = f"{base_prompt}\nDocument Text:\n{text}"

            resp, used_model = generate_content_with_fallback(
                client,
                contents=contents,
                config=types.GenerateContentConfig(temperature=0.1, response_mime_type="application/json"),
            )
            data = _extract_json(resp.text or "")
            if data and isinstance(data.get("events"), list) and data["events"]:
                events = [
                    {"date": str(e.get("date") or "").strip(), "event": str(e.get("event") or "").strip()}
                    for e in data["events"]
                    if isinstance(e, dict) and e.get("date") and e.get("event")
                ]
                if events:
                    return {
                        "events": _sort_events_chronologically(events[:40]),
                        "ai_used": True,
                        "model": used_model,
                        "vision_used": bool(img_blobs),
                    }
        except Exception:
            pass

    if not text and img_blobs:
        return {
            "events": [],
            "ai_used": False,
            "vision_used": False,
            "notice": "Scanned PDF requires Gemini 2.5 Flash Vision (GEMINI_API_KEY missing or temporarily unavailable). Please retry or paste text directly.",
        }

    # Regex fallback for common Indian legal date formats (sorted chronologically)
    date_pat = re.compile(
        r"\b(\d{1,2}[./\-]\d{1,2}[./\-]\d{2,4}|\d{1,2}(?:st|nd|rd|th)?\s+(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|Jul(?:y)?|Aug(?:ust)?|Sep(?:tember)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?),?\s+\d{4})\b",
        re.IGNORECASE,
    )
    events: List[Dict[str, str]] = []
    seen = set()
    for line in re.split(r"(?<=[.\n])\s+", text):
        clean_line = " ".join(line.split()).strip()
        m = date_pat.search(clean_line)
        if m:
            dt = m.group(1)
            key = f"{dt}|{clean_line[:40]}"
            if key not in seen:
                seen.add(key)
                events.append({"date": dt, "event": clean_line[:220]})
        if len(events) >= 35:
            break
    return {"events": _sort_events_chronologically(events), "ai_used": False}


def export_list_of_dates_docx(events: List[Dict[str, str]], title: str, out_path: str) -> str:
    doc = Document()
    _configure_court_docx(doc, line_spacing=1.35, margin_in=0.9)

    h = doc.add_paragraph()
    h.alignment = WD_ALIGN_PARAGRAPH.CENTER
    _set_run_tnr(h.add_run("LIST OF DATES AND EVENTS"), 14, bold=True)
    if title:
        s = doc.add_paragraph()
        s.alignment = WD_ALIGN_PARAGRAPH.CENTER
        _set_run_tnr(s.add_run(title.upper()), 11.5, bold=True)

    table = doc.add_table(rows=1, cols=2)
    table.style = "Table Grid"
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    hdr = table.rows[0].cells
    _set_run_tnr(hdr[0].paragraphs[0].add_run("DATE"), 12, bold=True)
    _set_run_tnr(hdr[1].paragraphs[0].add_run("EVENT / PARTICULARS"), 12, bold=True)
    hdr[0].width = Inches(1.4)
    hdr[1].width = Inches(5.3)

    for ev in events:
        row = table.add_row().cells
        _set_run_tnr(row[0].paragraphs[0].add_run(str(ev.get("date") or "")), 11.5, bold=True)
        _set_run_tnr(row[1].paragraphs[0].add_run(str(ev.get("event") or "")), 11.5)
        row[0].width = Inches(1.4)
        row[1].width = Inches(5.3)

    doc.save(out_path)
    return out_path


def export_list_of_dates_pdf(events: List[Dict[str, str]], title: str, out_path: str) -> str:
    doc = fitz.open()
    try:
        ml, mr, mt, mb = 50.0, 46.0, 56.0, 56.0
        col_mid = ml + 110.0
        col_end = A4_WIDTH_PT - mr
        page = doc.new_page(width=A4_WIDTH_PT, height=A4_HEIGHT_PT)
        y = mt

        def _header() -> None:
            nonlocal y
            insert_rich_text(page, fitz.Rect(ml, y, col_end, y + 24), "LIST OF DATES AND EVENTS", fontsize=14, bold=True, align="center")
            y += 24
            if title:
                th = estimate_block_height(title.upper(), col_end - ml, fontsize=11.5, line_height=1.3) + 2
                insert_rich_text(page, fitz.Rect(ml, y, col_end, y + th), title.upper(), fontsize=11.5, bold=True, align="center")
                y += th + 4
            y += 6
            page.draw_rect(fitz.Rect(ml, y, col_end, y + 26), color=(0.1, 0.1, 0.1), fill=(0.95, 0.95, 0.95), width=0.8)
            page.draw_line((col_mid, y), (col_mid, y + 26), color=(0.1, 0.1, 0.1), width=0.7)
            insert_rich_text(page, fitz.Rect(ml + 6, y + 5, col_mid - 4, y + 24), "DATE", fontsize=11.0, bold=True)
            insert_rich_text(page, fitz.Rect(col_mid + 8, y + 5, col_end - 4, y + 24), "EVENT / PARTICULARS", fontsize=11.0, bold=True)
            y += 26

        _header()
        for ev in events:
            dt = str(ev.get("date") or "")
            desc = str(ev.get("event") or "")
            dh = estimate_block_height(dt, (col_mid - ml) - 12, fontsize=10.5, line_height=1.3)
            eh = estimate_block_height(desc, (col_end - col_mid) - 16, fontsize=10.5, line_height=1.32)
            rh = max(26.0, max(dh, eh) + 10.0)
            if y + rh > A4_HEIGHT_PT - mb:
                page = doc.new_page(width=A4_WIDTH_PT, height=A4_HEIGHT_PT)
                y = mt
                _header()
            page.draw_rect(fitz.Rect(ml, y, col_end, y + rh), color=(0.2, 0.2, 0.2), width=0.5)
            page.draw_line((col_mid, y), (col_mid, y + rh), color=(0.2, 0.2, 0.2), width=0.5)
            insert_rich_text(page, fitz.Rect(ml + 6, y + 5, col_mid - 4, y + rh - 3), dt, fontsize=10.5, bold=True)
            insert_rich_text(page, fitz.Rect(col_mid + 8, y + 5, col_end - 6, y + rh - 3), desc, fontsize=10.5)
            y += rh

        return finalize_unicode_pdf(doc, out_path)
    finally:
        doc.close()


# ==================== TOOL 4: READY-TO-EDIT INTERN DRAFTS (.docx) ====================

def generate_intern_draft_docx(
    draft_type: str,
    court_name: str,
    case_no: str,
    parties: str,
    date_str: str,
    details: str,
    advocate_name: str,
    out_path: str,
) -> str:
    if draft_type not in VALID_DRAFT_TYPES:
        raise ValueError(f"Unsupported draft_type '{draft_type}'. Allowed: {', '.join(sorted(VALID_DRAFT_TYPES))}.")
    doc = Document()
    _configure_court_docx(doc, line_spacing=1.5, margin_in=1.0)

    def _center(txt: str, size: float = 12.5, bold: bool = True, underline: bool = False) -> None:
        p = doc.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p.paragraph_format.space_after = Pt(6)
        r = p.add_run(txt)
        _set_run_tnr(r, size, bold=bold)
        r.underline = underline

    def _para(txt: str, bold: bool = False, align: Any = WD_ALIGN_PARAGRAPH.JUSTIFY) -> None:
        p = doc.add_paragraph()
        p.alignment = align
        p.paragraph_format.space_after = Pt(8)
        _set_run_tnr(p.add_run(txt), 12, bold=bold)

    cn = court_name.strip() or "BEFORE THE HON'BLE COURT"
    cno = case_no.strip() or "Case No. _________ / 20___"
    pts = parties.strip() or "ABC (Petitioner/Applicant)   ...Vs...   XYZ (Respondent/Accused)"
    dt = date_str.strip() or "___ / ___ / 20___"
    adv = advocate_name.strip() or "Advocate for Applicant"
    body = details.strip() or "[State brief reason / facts here.]"

    if draft_type == "exemption":
        _center(cn.upper(), 13, True)
        _center(cno, 12, True)
        _para(f"IN THE MATTER OF:\n{pts}", bold=True, align=WD_ALIGN_PARAGRAPH.CENTER)
        _center("APPLICATION FOR EXEMPTION FROM PERSONAL APPEARANCE", 12, True, True)
        _para("MOST RESPECTFULLY SHOWETH:")
        _para(f"1. That the above-mentioned matter is listed before this Hon'ble Court on {dt}.")
        _para(f"2. That the Applicant/Accused is unable to appear in person today due to the following bona fide reason: {body}")
        _para("3. That the absence is neither intentional nor deliberate, and the Applicant undertakes to appear personally on the next date of hearing as directed.")
        _para("4. That the Applicant is duly represented by his/her counsel today and raises no objection to the proceedings being conducted in his/her absence.")
        _para("PRAYER", bold=True, align=WD_ALIGN_PARAGRAPH.CENTER)
        _para("It is therefore most respectfully prayed that this Hon'ble Court may kindly grant exemption from personal appearance to the Applicant for today only, in the interest of justice.")
        _para(f"Date: {dt}\nPlace: ____________", align=WD_ALIGN_PARAGRAPH.LEFT)
        _para(adv, bold=True, align=WD_ALIGN_PARAGRAPH.RIGHT)

    elif draft_type == "adjournment":
        _center(cn.upper(), 13, True)
        _center(cno, 12, True)
        _para(f"IN THE MATTER OF:\n{pts}", bold=True, align=WD_ALIGN_PARAGRAPH.CENTER)
        _center("APPLICATION FOR ADJOURNMENT", 12, True, True)
        _para("MOST RESPECTFULLY SHOWETH:")
        _para(f"1. That the above-titled case is fixed for hearing before this Hon'ble Court on {dt}.")
        _para(f"2. That a short adjournment is humbly sought on the following ground: {body}")
        _para("3. That this application is made bona fide and not with any intention to delay the proceedings. No prejudice shall be caused to the opposite party.")
        _para("PRAYER", bold=True, align=WD_ALIGN_PARAGRAPH.CENTER)
        _para("It is respectfully prayed that this Hon'ble Court may graciously adjourn the matter to any convenient next date in the interest of justice.")
        _para(f"Date: {dt}\nPlace: ____________", align=WD_ALIGN_PARAGRAPH.LEFT)
        _para(adv, bold=True, align=WD_ALIGN_PARAGRAPH.RIGHT)

    elif draft_type == "vakalatnama":
        _center(cn.upper(), 13, True)
        _center(cno, 12, True)
        _para(f"IN THE MATTER OF:\n{pts}", bold=True, align=WD_ALIGN_PARAGRAPH.CENTER)
        _center("VAKALATNAMA", 14, True, True)
        _para(
            f"I/We, the undersigned, being the Petitioner/Applicant/Respondent/Accused in the above-noted matter, "
            f"do hereby appoint and retain {adv} to act, appear, and plead on my/our behalf in the said case."
        )
        _para(
            "I/We authorize the said Advocate(s) to file pleadings, applications, affidavits, compromise, withdraw, "
            "receive documents/refunds, execute decrees, and do all acts necessary for the proper conduct of the case. "
            "All acts lawfully done by the said Advocate(s) shall be ratified as my/our own acts."
        )
        if details.strip():
            _para(f"Additional Instructions: {body}")
        _para(f"Dated this {dt}.", align=WD_ALIGN_PARAGRAPH.LEFT)
        _para("ACCEPTED:\n" + adv + "\nEnrolment No.: ____________", bold=True, align=WD_ALIGN_PARAGRAPH.LEFT)
        _para("CLIENT SIGNATURE:\n________________________", bold=True, align=WD_ALIGN_PARAGRAPH.RIGHT)

    elif draft_type == "ni138":
        _center("LEGAL DEMAND NOTICE", 14, True, True)
        _center("(Under Section 138(b) of the Negotiable Instruments Act, 1881)", 11.5, True)
        _para(f"Date: {dt}", align=WD_ALIGN_PARAGRAPH.RIGHT)
        _para(f"VIA REGISTERED POST A.D. / SPEED POST\nParties: {pts}", bold=True, align=WD_ALIGN_PARAGRAPH.LEFT)
        _para("Sir / Madam,")
        _para(f"Under instructions from and on behalf of my client, I hereby serve upon you this statutory Legal Demand Notice:")
        _para(f"1. Details of Debt & Dishonoured Cheque: {body}")
        _para("2. That upon presentation, the said cheque was returned unpaid/dishonoured by the banker with a return memo.")
        _para("3. That you are hereby called upon to pay the entire cheque amount within 15 (fifteen) days from the receipt of this notice, failing which my client shall be constrained to initiate appropriate criminal prosecution under Section 138 of the Negotiable Instruments Act, 1881, along with civil recovery proceedings at your sole risk, cost, and consequences.")
        _para(adv, bold=True, align=WD_ALIGN_PARAGRAPH.RIGHT)

    elif draft_type == "affidavit":
        _center(cn.upper(), 13, True)
        _center(cno, 12, True)
        _para(f"IN THE MATTER OF:\n{pts}", bold=True, align=WD_ALIGN_PARAGRAPH.CENTER)
        _center("AFFIDAVIT", 13, True, True)
        _para(f"I, ________________________, S/o / D/o / W/o ________________________, aged about ___ years, residing at ________________________, do hereby solemnly affirm and declare on oath as under:")
        _para("1. That I am well conversant with the facts and circumstances of the present case and am competent to swear this affidavit.")
        _para(f"2. That the accompanying contents are true and correct to my knowledge and belief: {body}")
        _para("3. That nothing material has been concealed therefrom.")
        _para("DEPONENT", bold=True, align=WD_ALIGN_PARAGRAPH.RIGHT)
        _center("VERIFICATION", 12, True, True)
        _para(f"Verified at ____________ on this {dt} that the contents of paragraphs 1 to 3 of the above affidavit are true and correct to my knowledge and belief. No part of it is false and nothing material has been concealed.")
        _para("DEPONENT", bold=True, align=WD_ALIGN_PARAGRAPH.RIGHT)

    else:  # rti
        _center("APPLICATION UNDER THE RIGHT TO INFORMATION ACT, 2005", 13, True, True)
        _center("(Section 6(1) of RTI Act, 2005)", 11.5, True)
        _para(f"Date: {dt}", align=WD_ALIGN_PARAGRAPH.RIGHT)
        _para(f"To,\nThe Public Information Officer (PIO),\n{cn}\n{parties}", bold=True, align=WD_ALIGN_PARAGRAPH.LEFT)
        _para("Subject: Request for Information under Section 6(1) of the RTI Act, 2005.", bold=True, align=WD_ALIGN_PARAGRAPH.LEFT)
        _para("Sir / Madam,")
        _para("I am a citizen of India and respectfully request the following information / certified copies under the RTI Act, 2005:")
        _para(body)
        _para("I have enclosed/remitted the prescribed RTI application fee of Rs. 10/- via Postal Order / Online Portal / Court Fee Stamp. Kindly provide the requested information within the statutory period of 30 days as mandated under Section 7(1) of the Act.")
        _para(f"Applicant Name & Signature:\n{adv}", bold=True, align=WD_ALIGN_PARAGRAPH.RIGHT)

    doc.save(out_path)
    return out_path


# ==================== TOOL 5: PRACTICAL FILE & MOOT MEMORIAL FORMATTER ====================

def format_memorial_docx(raw_text: str, title: str, out_path: str) -> str:
    doc = Document()
    _configure_court_docx(doc, line_spacing=1.5, margin_in=1.0)

    # Dynamic page number in footer
    footer_p = doc.sections[0].footer.paragraphs[0]
    footer_p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    _add_page_number_field(footer_p)

    # Detect real headings (ignore short acronyms like FIR, DAR, SCC, IPC)
    lines = [ln.rstrip() for ln in (raw_text or "").splitlines()]
    acronym_blacklist = {"FIR", "DAR", "FAR", "MLC", "SCC", "AIR", "IPC", "BNS", "CRPC", "BNSS", "IEA", "BSA", "RTI", "MACT", "NCLT", "PIL", "HC", "SC"}
    headings: List[Tuple[str, int]] = []  # (heading, estimated_page_number)
    structured: List[Tuple[str, str]] = []  # ("heading"|"body", text)
    est_page = 2  # Cover + TOC occupy page 1
    est_lines_on_page = 0
    lines_per_page = 31

    section_re = re.compile(
        r"^(?:\d+\.|[IVX]+\.|PART\s+[A-Z0-9]+|ISSUE\s+\d+|CHAPTER\s+\d+|SECTION\s+\d+|PRAYER|STATEMENT OF|SUMMARY OF|ARGUMENTS|INDEX|INTRODUCTION|CONCLUSION|JURISDICTION|TABLE OF)\b",
        re.IGNORECASE,
    )

    for ln in lines:
        clean = " ".join(ln.split()).strip()
        if not clean:
            continue
        upper_clean = clean.upper().strip(" .:-")
        words = clean.split()
        is_all_caps_heading = (
            len(clean) >= 6
            and len(clean) <= 72
            and clean.isupper()
            and any(c.isalpha() for c in clean)
            and upper_clean not in acronym_blacklist
            and (len(words) >= 2 or len(upper_clean) >= 6)
        )
        is_prefix_heading = bool(section_re.match(clean)) and len(clean) <= 78
        if is_all_caps_heading or is_prefix_heading:
            if est_lines_on_page >= lines_per_page - 3:
                est_page += 1
                est_lines_on_page = 0
            headings.append((clean, est_page))
            structured.append(("heading", clean))
            est_lines_on_page += 3
        else:
            structured.append(("body", clean))
            est_lines_on_page += max(1, (len(clean) + 78) // 79) + 1
            while est_lines_on_page > lines_per_page:
                est_page += 1
                est_lines_on_page -= lines_per_page

    # Cover / Title heading
    cover = doc.add_paragraph()
    cover.alignment = WD_ALIGN_PARAGRAPH.CENTER
    cover.paragraph_format.space_before = Pt(36)
    cover.paragraph_format.space_after = Pt(18)
    _set_run_tnr(cover.add_run((title or "MOOT MEMORIAL / PRACTICAL FILE").upper()), 15, bold=True)

    # Auto-generated Table of Contents Page (with Page No. column)
    toc_h = doc.add_paragraph()
    toc_h.alignment = WD_ALIGN_PARAGRAPH.CENTER
    toc_h.paragraph_format.space_after = Pt(12)
    r_toc = toc_h.add_run("TABLE OF CONTENTS")
    _set_run_tnr(r_toc, 13, bold=True)
    r_toc.underline = True

    if headings:
        tbl = doc.add_table(rows=1, cols=3)
        tbl.style = "Table Grid"
        _set_run_tnr(tbl.rows[0].cells[0].paragraphs[0].add_run("S.No."), 11.5, bold=True)
        _set_run_tnr(tbl.rows[0].cells[1].paragraphs[0].add_run("HEADING / SECTION"), 11.5, bold=True)
        _set_run_tnr(tbl.rows[0].cells[2].paragraphs[0].add_run("PAGE"), 11.5, bold=True)
        tbl.rows[0].cells[0].width = Inches(0.7)
        tbl.rows[0].cells[1].width = Inches(4.8)
        tbl.rows[0].cells[2].width = Inches(0.9)
        for idx, (htxt, pg_no) in enumerate(headings[:40], start=1):
            row = tbl.add_row().cells
            _set_run_tnr(row[0].paragraphs[0].add_run(f"{idx}."), 11.5)
            _set_run_tnr(row[1].paragraphs[0].add_run(htxt), 11.5)
            _set_run_tnr(row[2].paragraphs[0].add_run(str(pg_no)), 11.5)
        p_hint = doc.add_paragraph()
        p_hint.paragraph_format.space_before = Pt(8)
        _set_run_tnr(p_hint.add_run("Note: Page numbers are estimated for A4 Times New Roman 12pt (1.5 spacing); verify after editing in Word."), 9.5, italic=True)
    else:
        p_note = doc.add_paragraph()
        _set_run_tnr(p_note.add_run("No uppercase/numbered headings detected. Body content follows on the next page."), 11.5, italic=True)

    doc.add_page_break()

    for kind, content in structured:
        p = doc.add_paragraph()
        if kind == "heading":
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER
            p.paragraph_format.space_before = Pt(14)
            p.paragraph_format.space_after = Pt(6)
            r = p.add_run(content.upper())
            _set_run_tnr(r, 12.5, bold=True)
        else:
            p.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
            p.paragraph_format.space_after = Pt(6)
            _set_run_tnr(p.add_run(content), 12)

    doc.save(out_path)
    return out_path


# ==================== TOOL 6: INTERNSHIP DIARY EXPORTER (PDF) ====================

def export_internship_diary_pdf(
    student_name: str,
    college: str,
    chamber_name: str,
    period: str,
    entries: List[Dict[str, str]],
    out_path: str,
) -> str:
    doc = fitz.open()
    try:
        ml, mr, mt, mb = 44.0, 42.0, 52.0, 56.0
        col_date = ml
        col_court = ml + 72.0
        col_case = ml + 178.0
        col_learn = ml + 318.0
        col_end = A4_WIDTH_PT - mr

        page = doc.new_page(width=A4_WIDTH_PT, height=A4_HEIGHT_PT)
        y = mt

        def _draw_table_header() -> None:
            nonlocal y
            rh = 26.0
            page.draw_rect(fitz.Rect(col_date, y, col_end, y + rh), color=(0.1, 0.1, 0.1), fill=(0.95, 0.95, 0.95), width=0.8)
            for cx in (col_court, col_case, col_learn):
                page.draw_line((cx, y), (cx, y + rh), color=(0.1, 0.1, 0.1), width=0.7)
            insert_rich_text(page, fitz.Rect(col_date + 5, y + 6, col_court - 3, y + 23), "DATE", fontsize=9.5, bold=True)
            insert_rich_text(page, fitz.Rect(col_court + 5, y + 6, col_case - 3, y + 23), "COURT / BENCH", fontsize=9.5, bold=True)
            insert_rich_text(page, fitz.Rect(col_case + 5, y + 6, col_learn - 3, y + 23), "CASE NO. & PARTIES", fontsize=9.5, bold=True)
            insert_rich_text(page, fitz.Rect(col_learn + 5, y + 6, col_end - 3, y + 23), "KEY LEARNING / OBSERVATION", fontsize=9.5, bold=True)
            y += rh

        insert_rich_text(page, fitz.Rect(ml, y, col_end, y + 24), "INTERNSHIP DIARY", fontsize=14, bold=True, align="center")
        y += 28
        meta_lines = [
            f"Name of Intern: {student_name or '_____________________'}",
            f"Law College / University: {college or '_____________________'}",
            f"Chamber / Senior Advocate: {chamber_name or '_____________________'}",
            f"Internship Period: {period or '_____________________'}",
        ]
        for ml_txt in meta_lines:
            insert_rich_text(page, fitz.Rect(ml, y, col_end, y + 18), ml_txt, fontsize=10.5)
            y += 17.5
        y += 8
        _draw_table_header()

        for ent in entries:
            c1 = str(ent.get("date") or "")
            c2 = str(ent.get("court") or "")
            c3 = str(ent.get("case_title") or "")
            c4 = str(ent.get("learning") or "")
            h1 = estimate_block_height(c1, (col_court - col_date) - 10, 9.5, 1.3)
            h2 = estimate_block_height(c2, (col_case - col_court) - 10, 9.5, 1.3)
            h3 = estimate_block_height(c3, (col_learn - col_case) - 10, 9.5, 1.3)
            h4 = estimate_block_height(c4, (col_end - col_learn) - 10, 9.5, 1.3)
            rh = max(26.0, max(h1, h2, h3, h4) + 10.0)
            if y + rh > A4_HEIGHT_PT - mb - 45:
                page = doc.new_page(width=A4_WIDTH_PT, height=A4_HEIGHT_PT)
                y = mt
                _draw_table_header()

            page.draw_rect(fitz.Rect(col_date, y, col_end, y + rh), color=(0.2, 0.2, 0.2), width=0.5)
            for cx in (col_court, col_case, col_learn):
                page.draw_line((cx, y), (cx, y + rh), color=(0.2, 0.2, 0.2), width=0.5)
            insert_rich_text(page, fitz.Rect(col_date + 4, y + 5, col_court - 4, y + rh - 3), c1, fontsize=9.5, bold=True)
            insert_rich_text(page, fitz.Rect(col_court + 5, y + 5, col_case - 4, y + rh - 3), c2, fontsize=9.5)
            insert_rich_text(page, fitz.Rect(col_case + 5, y + 5, col_learn - 4, y + rh - 3), c3, fontsize=9.5)
            insert_rich_text(page, fitz.Rect(col_learn + 5, y + 5, col_end - 4, y + rh - 3), c4, fontsize=9.5)
            y += rh

        sig_y = max(y + 34.0, A4_HEIGHT_PT - 90.0)
        if sig_y > A4_HEIGHT_PT - 55.0:
            page = doc.new_page(width=A4_WIDTH_PT, height=A4_HEIGHT_PT)
            sig_y = 110.0
        insert_rich_text(page, fitz.Rect(ml, sig_y, ml + 250, sig_y + 22), "Signature of Intern: __________________", fontsize=10.5)
        insert_rich_text(page, fitz.Rect(col_end - 260, sig_y, col_end, sig_y + 22), "Signature of Advocate / Mentor: _______________", fontsize=10.5, align="right")

        return finalize_unicode_pdf(doc, out_path)
    finally:
        doc.close()
