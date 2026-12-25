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

import json
import os
import re
from typing import Any, Dict, List, Optional, Tuple

import fitz  # PyMuPDF
from dotenv import load_dotenv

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

MODEL_NAME = "gemini-2.5-flash"
A4_WIDTH_PT = 595.28
A4_HEIGHT_PT = 841.89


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
    """Extract readable plain text from PDF, DOCX, or TXT files."""
    ext = os.path.splitext(filename.lower())[1]
    if ext == ".pdf":
        doc = fitz.open(file_path)
        try:
            chunks = [doc[i].get_text("text") for i in range(min(len(doc), 60))]
            return "\n".join(chunks).strip()
        finally:
            doc.close()
    if ext == ".docx" and HAS_DOCX:
        d = Document(file_path)
        return "\n".join(p.text for p in d.paragraphs).strip()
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

def generate_case_brief(raw_text: str) -> Dict[str, Any]:
    text = (raw_text or "").strip()
    if not text:
        return {
            "ai_used": False,
            "brief": {
                "title_citation": "Not provided",
                "facts": "No text supplied.",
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
            prompt = (
                "You are an expert Indian law professor and court clerk. Read the judgment text below "
                "and produce a crisp, structured Case Brief suitable for law students and advocates.\n"
                "Return STRICT JSON ONLY with these exact string keys:\n"
                '{"title_citation": "", "facts": "", "issues": "", '
                '"arguments_petitioner": "", "arguments_respondent": "", "ratio": "", "held": ""}\n\n'
                f"Judgment Text:\n{text[:18000]}"
            )
            resp = client.models.generate_content(
                model=MODEL_NAME,
                contents=prompt,
                config=types.GenerateContentConfig(temperature=0.1, response_mime_type="application/json"),
            )
            parsed = _extract_json(resp.text or "")
            if parsed and parsed.get("facts"):
                return {
                    "ai_used": True,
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
        ml, mr, mt, mb = 58.0, 52.0, 58.0, 54.0
        cw = A4_WIDTH_PT - ml - mr
        page = doc.new_page(width=A4_WIDTH_PT, height=A4_HEIGHT_PT)
        y = mt

        def _check(need: float = 20.0) -> None:
            nonlocal page, y
            if y + need > A4_HEIGHT_PT - mb:
                page = doc.new_page(width=A4_WIDTH_PT, height=A4_HEIGHT_PT)
                y = mt

        hdr = "CASE BRIEF"
        page.insert_text(((A4_WIDTH_PT - fitz.get_text_length(hdr, "tibo", 14)) / 2, y), hdr, fontname="tibo", fontsize=14, color=(0, 0, 0))
        y += 20
        for ln in _wrap_fitz(brief.get("title_citation") or "", cw, 12.5, "tibo"):
            page.insert_text(((A4_WIDTH_PT - fitz.get_text_length(ln, "tibo", 12.5)) / 2, y), ln, fontname="tibo", fontsize=12.5, color=(0, 0, 0))
            y += 17
        page.draw_line((ml, y + 3), (A4_WIDTH_PT - mr, y + 3), color=(0, 0, 0), width=0.9)
        y += 22

        sections = [
            ("1. Material Facts", brief.get("facts", "")),
            ("2. Issues for Determination", brief.get("issues", "")),
            ("3. Arguments — Petitioner / Appellant", brief.get("arguments_petitioner", "")),
            ("4. Arguments — Respondent", brief.get("arguments_respondent", "")),
            ("5. Ratio Decidendi", brief.get("ratio", "")),
            ("6. Held / Final Order", brief.get("held", "")),
        ]
        for heading, body in sections:
            _check(34)
            page.insert_text((ml, y), heading, fontname="tibo", fontsize=12, color=(0, 0, 0))
            y += 17
            for ln in _wrap_fitz(str(body or "—"), cw, 11.5, "tiro"):
                _check(18)
                page.insert_text((ml, y), ln, fontname="tiro", fontsize=11.5, color=(0, 0, 0))
                y += 15.5
            y += 12

        doc.set_metadata({"title": "", "author": "", "subject": "", "creator": "", "producer": ""})
        doc.save(out_path, garbage=4, deflate=True)
        return out_path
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


def convert_law_section(query: str) -> Dict[str, Any]:
    q = (query or "").strip()
    if not q:
        return {"results": LAW_CONVERSION_TABLE[:10], "engine": "local_table", "ai_used": False}

    ql = q.lower()
    tokens = [t for t in re.findall(r"[a-z0-9]+", ql) if t]
    scored: List[Tuple[int, Dict[str, str]]] = []
    for row in LAW_CONVERSION_TABLE:
        hay = f"{row['old']} {row['new']} {row['topic']} {row['change']}".lower()
        score = 0
        if ql in row["old"].lower() or ql in row["new"].lower():
            score += 20
        for tok in tokens:
            if tok in row["old"].lower() or tok in row["new"].lower():
                score += 8
            elif tok in row["topic"].lower():
                score += 4
            elif tok in hay:
                score += 1
        if score > 0:
            scored.append((score, row))
    scored.sort(key=lambda x: x[0], reverse=True)
    if scored:
        return {
            "results": [r for _, r in scored[:8]],
            "engine": "local_table",
            "ai_used": False,
        }

    # Gemini fallback for uncommon sections
    client = _get_gemini_client()
    if client is not None:
        try:
            prompt = (
                "Convert the Indian law section query between Old Codes (IPC/CrPC/IEA) and "
                "New Codes (BNS/BNSS/BSA). Return STRICT JSON ONLY:\n"
                '{"results": [{"old": "Section X IPC/CrPC/IEA", "new": "Section Y BNS/BNSS/BSA", '
                '"topic": "Title", "change": "1-sentence key change"}]}\n'
                f"Query: {q}"
            )
            resp = client.models.generate_content(
                model=MODEL_NAME,
                contents=prompt,
                config=types.GenerateContentConfig(temperature=0.0, response_mime_type="application/json"),
            )
            data = _extract_json(resp.text or "")
            if data and isinstance(data.get("results"), list) and data["results"]:
                return {"results": data["results"][:5], "engine": "gemini", "ai_used": True}
        except Exception:
            pass

    return {
        "results": [],
        "engine": "local_table",
        "ai_used": False,
        "notice": "Section not found in built-in 100+ mapping table. Try e.g. '420 IPC', '438 CrPC', '65B IEA', or '318 BNS'.",
    }


# ==================== TOOL 3: LIST OF DATES & EVENTS (SYNOPSIS) MAKER ====================

def extract_list_of_dates(raw_text: str) -> Dict[str, Any]:
    text = (raw_text or "").strip()
    if not text:
        return {"events": [], "ai_used": False}

    client = _get_gemini_client()
    if client is not None:
        try:
            prompt = (
                "Extract all key dates and factual events chronologically from the Indian legal text below "
                "into a clean Court 'List of Dates & Events' (Synopsis). Return STRICT JSON ONLY:\n"
                '{"events": [{"date": "DD.MM.YYYY", "event": "Concise factual description"}]}\n\n'
                f"Document Text:\n{text[:18000]}"
            )
            resp = client.models.generate_content(
                model=MODEL_NAME,
                contents=prompt,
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
                    return {"events": events[:40], "ai_used": True}
        except Exception:
            pass

    # Regex fallback for common Indian legal date formats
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
    return {"events": events, "ai_used": False}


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
        col_mid = ml + 108.0
        col_end = A4_WIDTH_PT - mr
        page = doc.new_page(width=A4_WIDTH_PT, height=A4_HEIGHT_PT)
        y = mt

        def _header() -> None:
            nonlocal y
            t = "LIST OF DATES AND EVENTS"
            page.insert_text(((A4_WIDTH_PT - fitz.get_text_length(t, "tibo", 14)) / 2, y), t, fontname="tibo", fontsize=14, color=(0, 0, 0))
            y += 20
            if title:
                for ln in _wrap_fitz(title.upper(), col_end - ml, 11.5, "tibo"):
                    page.insert_text(((A4_WIDTH_PT - fitz.get_text_length(ln, "tibo", 11.5)) / 2, y), ln, fontname="tibo", fontsize=11.5, color=(0, 0, 0))
                    y += 15
            y += 8
            page.draw_rect(fitz.Rect(ml, y, col_end, y + 26), color=(0.1, 0.1, 0.1), fill=(0.95, 0.95, 0.95), width=0.8)
            page.draw_line((col_mid, y), (col_mid, y + 26), color=(0.1, 0.1, 0.1), width=0.7)
            page.insert_text((ml + 8, y + 17), "DATE", fontname="tibo", fontsize=11.5, color=(0, 0, 0))
            page.insert_text((col_mid + 8, y + 17), "EVENT / PARTICULARS", fontname="tibo", fontsize=11.5, color=(0, 0, 0))
            y += 26

        _header()
        for ev in events:
            dt = str(ev.get("date") or "")
            desc = str(ev.get("event") or "")
            d_lines = _wrap_fitz(dt, (col_mid - ml) - 12, 11, "tibo") or [""]
            e_lines = _wrap_fitz(desc, (col_end - col_mid) - 14, 11, "tiro") or [""]
            rh = max(24.0, max(len(d_lines), len(e_lines)) * 14.5 + 10.0)
            if y + rh > A4_HEIGHT_PT - mb:
                page = doc.new_page(width=A4_WIDTH_PT, height=A4_HEIGHT_PT)
                y = mt
                _header()
            page.draw_rect(fitz.Rect(ml, y, col_end, y + rh), color=(0.2, 0.2, 0.2), width=0.5)
            page.draw_line((col_mid, y), (col_mid, y + rh), color=(0.2, 0.2, 0.2), width=0.5)
            for i, ln in enumerate(d_lines):
                page.insert_text((ml + 7, y + 15 + i * 14.5), ln, fontname="tibo", fontsize=11, color=(0, 0, 0))
            for i, ln in enumerate(e_lines):
                page.insert_text((col_mid + 8, y + 15 + i * 14.5), ln, fontname="tiro", fontsize=11, color=(0, 0, 0))
            y += rh

        doc.set_metadata({"title": "", "author": "", "subject": "", "creator": "", "producer": ""})
        doc.save(out_path, garbage=4, deflate=True)
        return out_path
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

    # Detect headings for Table of Contents
    lines = [ln.rstrip() for ln in (raw_text or "").splitlines()]
    headings: List[str] = []
    structured: List[Tuple[str, str]] = []  # ("heading"|"body", text)

    for ln in lines:
        clean = " ".join(ln.split()).strip()
        if not clean:
            continue
        is_heading = (
            (len(clean) <= 70 and clean.isupper() and any(c.isalpha() for c in clean))
            or bool(re.match(r"^(?:\d+\.|[IVX]+\.|PART\s+[A-Z0-9]+|ISSUE\s+\d+|CHAPTER\s+\d+|SECTION\s+\d+|PRAYER|STATEMENT OF|SUMMARY OF|ARGUMENTS|INDEX)\b", clean, re.IGNORECASE)) and len(clean) <= 75
        )
        if is_heading:
            headings.append(clean)
            structured.append(("heading", clean))
        else:
            structured.append(("body", clean))

    # Cover / Title heading
    cover = doc.add_paragraph()
    cover.alignment = WD_ALIGN_PARAGRAPH.CENTER
    cover.paragraph_format.space_before = Pt(36)
    cover.paragraph_format.space_after = Pt(18)
    _set_run_tnr(cover.add_run((title or "MOOT MEMORIAL / PRACTICAL FILE").upper()), 15, bold=True)

    # Auto-generated Table of Contents Page
    toc_h = doc.add_paragraph()
    toc_h.alignment = WD_ALIGN_PARAGRAPH.CENTER
    toc_h.paragraph_format.space_after = Pt(12)
    r_toc = toc_h.add_run("TABLE OF CONTENTS")
    _set_run_tnr(r_toc, 13, bold=True)
    r_toc.underline = True

    if headings:
        tbl = doc.add_table(rows=1, cols=2)
        tbl.style = "Table Grid"
        _set_run_tnr(tbl.rows[0].cells[0].paragraphs[0].add_run("S.No."), 12, bold=True)
        _set_run_tnr(tbl.rows[0].cells[1].paragraphs[0].add_run("HEADING / SECTION"), 12, bold=True)
        for idx, htxt in enumerate(headings[:40], start=1):
            row = tbl.add_row().cells
            _set_run_tnr(row[0].paragraphs[0].add_run(f"{idx}."), 11.5)
            _set_run_tnr(row[1].paragraphs[0].add_run(htxt), 11.5)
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
            ty = y + 17.0
            page.insert_text((col_date + 6, ty), "DATE", fontname="tibo", fontsize=10.0, color=(0, 0, 0))
            page.insert_text((col_court + 6, ty), "COURT / BENCH", fontname="tibo", fontsize=10.0, color=(0, 0, 0))
            page.insert_text((col_case + 6, ty), "CASE NO. & PARTIES", fontname="tibo", fontsize=10.0, color=(0, 0, 0))
            page.insert_text((col_learn + 6, ty), "KEY LEARNING / OBSERVATION", fontname="tibo", fontsize=10.0, color=(0, 0, 0))
            y += rh

        hdr = "INTERNSHIP DIARY"
        page.insert_text(((A4_WIDTH_PT - fitz.get_text_length(hdr, "tibo", 14)) / 2, y), hdr, fontname="tibo", fontsize=14, color=(0, 0, 0))
        y += 22
        meta_lines = [
            f"Name of Intern: {student_name or '_____________________'}",
            f"Law College / University: {college or '_____________________'}",
            f"Chamber / Senior Advocate: {chamber_name or '_____________________'}",
            f"Internship Period: {period or '_____________________'}",
        ]
        for ml_txt in meta_lines:
            page.insert_text((ml, y), ml_txt, fontname="tiro", fontsize=11, color=(0, 0, 0))
            y += 15.5
        y += 8
        _draw_table_header()

        for ent in entries:
            l1 = _wrap_fitz(ent.get("date", ""), (col_court - col_date) - 10, 9.5, "tibo") or [""]
            l2 = _wrap_fitz(ent.get("court", ""), (col_case - col_court) - 10, 9.5, "tiro") or [""]
            l3 = _wrap_fitz(ent.get("case_title", ""), (col_learn - col_case) - 10, 9.5, "tiro") or [""]
            l4 = _wrap_fitz(ent.get("learning", ""), (col_end - col_learn) - 10, 9.5, "tiro") or [""]
            max_lines = max(len(l1), len(l2), len(l3), len(l4))
            rh = max(26.0, max_lines * 13.0 + 10.0)
            if y + rh > A4_HEIGHT_PT - mb - 45:
                page = doc.new_page(width=A4_WIDTH_PT, height=A4_HEIGHT_PT)
                y = mt
                _draw_table_header()

            page.draw_rect(fitz.Rect(col_date, y, col_end, y + rh), color=(0.2, 0.2, 0.2), width=0.5)
            for cx in (col_court, col_case, col_learn):
                page.draw_line((cx, y), (cx, y + rh), color=(0.2, 0.2, 0.2), width=0.5)
            for i, ln in enumerate(l1):
                page.insert_text((col_date + 5, y + 14 + i * 13), ln, fontname="tibo", fontsize=9.5, color=(0, 0, 0))
            for i, ln in enumerate(l2):
                page.insert_text((col_court + 5, y + 14 + i * 13), ln, fontname="tiro", fontsize=9.5, color=(0, 0, 0))
            for i, ln in enumerate(l3):
                page.insert_text((col_case + 5, y + 14 + i * 13), ln, fontname="tiro", fontsize=9.5, color=(0, 0, 0))
            for i, ln in enumerate(l4):
                page.insert_text((col_learn + 5, y + 14 + i * 13), ln, fontname="tiro", fontsize=9.5, color=(0, 0, 0))
            y += rh

        # Signature block on final page
        sig_y = max(y + 34.0, A4_HEIGHT_PT - 90.0)
        if sig_y > A4_HEIGHT_PT - 55.0:
            page = doc.new_page(width=A4_WIDTH_PT, height=A4_HEIGHT_PT)
            sig_y = 110.0
        page.insert_text((ml, sig_y), "Signature of Intern: ____________________", fontname="tiro", fontsize=11, color=(0, 0, 0))
        right_sig = "Signature of Advocate / Mentor: ____________________"
        rw = fitz.get_text_length(right_sig, "tiro", 11)
        page.insert_text((col_end - rw, sig_y), right_sig, fontname="tiro", fontsize=11, color=(0, 0, 0))

        doc.set_metadata({"title": "", "author": "", "subject": "", "creator": "", "producer": ""})
        doc.save(out_path, garbage=4, deflate=True)
        return out_path
    finally:
        doc.close()
