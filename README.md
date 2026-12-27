# eMunshi — Indian Court e-Filing & Document Preparation Desk

Minimalist, privacy-first web desk for Indian advocates, court clerks, and law interns. Built with a zero-upload client-side PDF engine (`pdf-lib` + `pdf.js`), **FastAPI**, **PyMuPDF**, **Gemini 2.5 Flash**, and bundled **Noto Serif / Noto Sans Devanagari** Unicode fonts for crisp English, `₹`, and Hindi PDF exports.

## Live URLs
- **Frontend (Firebase Hosting):** https://emunshi-in.web.app
- **Backend API (Render.com):** https://emunshi-api.onrender.com

## Key Features
1. **Instant Browser e-Filing Desk (`frontend/instant-desk.js`)**
  - 100% client-side PDF merging & image-to-A4 conversion (zero upload for large 18–50 MB bundles).
  - File management: `×` delete, `↑`/`↓` reorder, duplicate detection.
  - **Auto-Sort & Index like a Court Clerk (`backend/legal_sorter.py`):** Default-checked Home Page option that supports both User-Indexed (Mode A) and Auto-Indexed (Mode B) bundles. Keeps Index pages unnumbered, starts clean transparent top-right body numbering (`Page 1 of M`) after the Index, normalizes spaced-digit IDs on scanned slips, skips Gemini on high-confidence digital pages, syncs PDF outline bookmarks 1:1 with clickable `fitz.LINK_GOTO` Index links, and provides instant download feedback with inline sorting reports.
  - Hybrid Auto-Bookmarking: local text heading rules + **Gemini 2.5 Flash Vision** (`/api/smart-bookmarks`) in batches of 9 on scanned PDFs & camera photos, with progress bar & Resume support.
  - Full Bookmarks Manager (add, edit, delete) + inline page-card bookmark & **Annexure Stamp** (`ANNEXURE P-1`) editor.
  - Fast client-side **Auto-Deskew** (`-10°` to `+10°` in `0.5°` steps) with `-1°`/`+1°` fine controls and solid white-fill export.
  - Permanent client-side **Redaction Tool** (black boxes flattened directly into exported pixels).
  - **Court Presets** (`District 20 MB`, `High Court 25 MB`, `Supreme Court 20 MB`, `NCLT 25 MB`), live size check, and **Auto-Split into Volumes** (`Volume_1.pdf`, `Volume_2.pdf`, …) when exceeding court limits.
  - Optional **Court Page Numbering (`Page 1 of N`)** with **Skip Index Page** option and **Unbranded Auto-Generated Index Page** (supports Hindi & `₹`).
  - Lazy thumbnail rendering via `IntersectionObserver` (max 2 concurrent renders).

2. **Judgment Finder (`backend/judgments.py`)**
  - Search **By Case Facts** or **By Judgment Name / Citation**.
  - Primary engine: `gemini-2.5-flash` with Google Search Grounding; seamless fallback to a curated library of 32 landmark Supreme Court judgments.
  - Exports clean, unbranded A4 Unicode PDFs with instant zero-retention deletion.

3. **Intern & Student Desk (`backend/intern_tools.py`)**
  - **1-Click Case Brief Generator** (`.docx` / A4 PDF)
  - **Old ↔ New Law Converter** (110+ IPC↔BNS, CrPC↔BNSS, IEA↔BSA sections with strict numeric matching + Gemini fallback)
  - **List of Dates & Events Maker** (chronologically sorted `.docx` / A4 PDF)
  - **6 Ready-to-Edit Court Drafts** (`.docx`, Times New Roman 12pt, 1.5 spacing)
  - **Practical File & Moot Memorial Formatter** (`.docx` with TOC & page numbers)
  - **Internship Diary Exporter** (student profile + daily entries saved privately in `localStorage`, College Submission PDF export)

## Security & Zero-Retention
- Client-side PDF engine processes files purely inside the user's browser.
- Server endpoints run inside isolated `tempfile.mkdtemp()` directories deleted immediately after download via FastAPI `BackgroundTasks`, with a 25 MB upload limit (`413`) and per-IP sliding-window rate limits (`20 req/min` on AI routes, `30 req/min` on exports).

## Local Setup (PowerShell)
```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install --upgrade pip
pip install -r backend\requirements.txt
Copy-Item backend\.env.example backend\.env
# Optional: set GEMINI_API_KEY in backend\.env
uvicorn backend.main:app --host 127.0.0.1 --port 8000 --reload
