"""
eMunshi — Indian Court e-Filing & Document Preparation Desk
FastAPI Backend serving API endpoints + minimalist static frontend.
Implements strict zero-retention temporary directory isolation and instant cleanup.
"""

from __future__ import annotations

import base64
import json
import logging
import os
import re
import tempfile
import threading
import time
import uuid
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

import cv2
from fastapi import BackgroundTasks, Depends, FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from PIL import Image
from pydantic import BaseModel, Field

from .ai_engine import (
    ai_status,
    analyze_filing_bundle,
    detect_smart_bookmarks_from_images,
    transcribe_page_for_typed_copy,
)
from .intern_tools import (
    convert_law_section,
    export_case_brief_docx,
    export_case_brief_pdf,
    export_internship_diary_pdf,
    export_list_of_dates_docx,
    export_list_of_dates_pdf,
    extract_list_of_dates,
    extract_text_from_file,
    format_memorial_docx,
    generate_case_brief,
    generate_intern_draft_docx,
)
from .judgments import generate_judgment_pdf, search_judgments
from .legal_sorter import analyze_legal_bundle, build_sorted_filing_pdf, sanitize_pdf_filename
from .processor import (
    COURT_PRESETS,
    ProcessedPage,
    assemble_mixed_court_pdf_or_zip,
    auto_rotate_image,
    check_tesseract_status,
    deskew_image,
    evaluate_page_quality,
    export_typed_copy_docx,
    extract_pages_from_upload,
    get_preset,
    is_blank_page,
    place_on_a4_with_margins,
    remove_shadows_and_enhance,
    run_ocr_on_image,
    safe_rmtree,
)

BASE_DIR = Path(__file__).resolve().parent.parent
FRONTEND_DIR = BASE_DIR / "frontend"

logger = logging.getLogger("emunshi.api")
if not logger.handlers:
    _handler = logging.StreamHandler()
    _handler.setFormatter(logging.Formatter("%(message)s"))
    logger.addHandler(_handler)
    logger.setLevel(logging.INFO)
    logger.propagate = False

app = FastAPI(
    title="eMunshi — Indian Court e-Filing Desk",
    version="1.0.0",
    docs_url="/api/docs",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "https://emunshi-in.web.app",
        "https://emunshi-in.firebaseapp.com",
        "https://emunshi-73799.web.app",
        "https://emunshi-73799.firebaseapp.com",
        "https://emunshi.web.app",
        "https://emunshi.firebaseapp.com",
        "http://localhost:8000",
        "http://127.0.0.1:8000",
    ],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=[
        "X-Zero-Retention-Deleted",
        "X-Deletion-Timestamp",
        "X-Volume-Count",
        "X-File-Size-MB",
        "Retry-After",
        "X-Request-ID",
        "X-Oversized-Count",
        "X-Bundle-File-Count",
        "X-Total-Pages",
        "X-Output-Filename",
        "X-OCR-Notice",
        "X-Compressed",
        "X-Compress-Note",
        "Content-Disposition",
        "Content-Length",
        "X-Needs-Review-Count",
    ],
)


@app.middleware("http")
async def structured_request_logging(request: Request, call_next):
    """Lightweight structured request log (zero PII, query strings, or document content)."""
    req_id = uuid.uuid4().hex[:12]
    request.state.request_id = req_id
    path = request.url.path
    log_it = path.startswith("/api/") or path == "/health"
    t0 = time.perf_counter()
    try:
        response = await call_next(request)
    except Exception as exc:
        dur_ms = round((time.perf_counter() - t0) * 1000, 1)
        if log_it:
            logger.error(json.dumps({
                "request_id": req_id,
                "method": request.method,
                "path": path,
                "status": 500,
                "duration_ms": dur_ms,
                "error": exc.__class__.__name__,
            }))
        return JSONResponse(
            status_code=500,
            content={"detail": "Internal server error. Please retry.", "request_id": req_id},
            headers={"X-Request-ID": req_id},
        )
    response.headers["X-Request-ID"] = req_id
    if log_it:
        dur_ms = round((time.perf_counter() - t0) * 1000, 1)
        logger.info(json.dumps({
            "request_id": req_id,
            "method": request.method,
            "path": path,
            "status": response.status_code,
            "duration_ms": dur_ms,
        }))
    return response


@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception):
    req_id = getattr(request.state, "request_id", uuid.uuid4().hex[:12])
    logger.error(json.dumps({
        "request_id": req_id,
        "method": request.method,
        "path": request.url.path,
        "status": 500,
        "error": exc.__class__.__name__,
    }))
    return JSONResponse(
        status_code=500,
        content={"detail": "Internal server error. Please retry.", "request_id": req_id},
        headers={"X-Request-ID": req_id},
    )

# -------------------- Lightweight In-Memory Per-IP Rate Limiter --------------------
RATE_LIMIT_MAX_REQUESTS = 20
RATE_LIMIT_EXPORT_MAX = 30
RATE_LIMIT_WINDOW_SECONDS = 60
RATE_LIMIT_MAX_KEYS = 5000
MAX_UPLOAD_BYTES = 25 * 1024 * 1024  # 25 MB hard cap per file on server endpoints
ALLOWED_PROCESS_EXTS = {".jpg", ".jpeg", ".png", ".webp", ".pdf"}
ALLOWED_INTERN_EXTS = {".pdf", ".docx", ".txt"}
_RATE_LOCK = threading.Lock()
_RATE_BUCKETS: Dict[str, List[float]] = {}
_LAST_RATE_SWEEP = 0.0


def _get_client_ip(request: Request) -> str:
    forwarded = request.headers.get("x-forwarded-for", "")
    if forwarded:
        first = forwarded.split(",")[0].strip()
        if first:
            return first
    if request.client and request.client.host:
        return request.client.host
    return "unknown"


def _check_rate_limit(request: Request, bucket_prefix: str, max_req: int) -> None:
    global _LAST_RATE_SWEEP
    now = time.monotonic()
    cutoff = now - RATE_LIMIT_WINDOW_SECONDS
    key = f"{bucket_prefix}:{_get_client_ip(request)}"

    with _RATE_LOCK:
        if now - _LAST_RATE_SWEEP > 120 or len(_RATE_BUCKETS) > RATE_LIMIT_MAX_KEYS:
            stale = [k for k, ts_list in _RATE_BUCKETS.items() if not ts_list or ts_list[-1] < cutoff]
            for k in stale:
                _RATE_BUCKETS.pop(k, None)
            if len(_RATE_BUCKETS) > RATE_LIMIT_MAX_KEYS:
                overflow = len(_RATE_BUCKETS) - RATE_LIMIT_MAX_KEYS
                for k in list(_RATE_BUCKETS.keys())[:overflow]:
                    _RATE_BUCKETS.pop(k, None)
            _LAST_RATE_SWEEP = now

        bucket = [t for t in _RATE_BUCKETS.get(key, []) if t >= cutoff]
        if len(bucket) >= max_req:
            retry_after = max(1, int(RATE_LIMIT_WINDOW_SECONDS - (now - bucket[0])))
            _RATE_BUCKETS[key] = bucket
            raise HTTPException(
                status_code=429,
                detail=f"Too many requests. Please wait {retry_after} seconds before trying again.",
                headers={"Retry-After": str(retry_after)},
            )
        bucket.append(now)
        _RATE_BUCKETS[key] = bucket


def rate_limit_ai(request: Request) -> None:
    """Sliding-window per-IP rate limit (20 req/min) to protect GEMINI_API_KEY from abuse."""
    _check_rate_limit(request, "ai", RATE_LIMIT_MAX_REQUESTS)


def rate_limit_export(request: Request) -> None:
    """Sliding-window per-IP rate limit (30 req/min) on PDF/DOCX export endpoints."""
    _check_rate_limit(request, "export", RATE_LIMIT_EXPORT_MAX)


async def _read_upload_limited(upload: UploadFile, max_bytes: int = MAX_UPLOAD_BYTES) -> bytes:
    """Read UploadFile in chunks with a hard size limit to prevent Render 512 MB RAM OOM crashes."""
    chunks: List[bytes] = []
    total = 0
    chunk_size = 1024 * 1024
    while True:
        chunk = await upload.read(chunk_size)
        if not chunk:
            break
        total += len(chunk)
        if total > max_bytes:
            raise HTTPException(
                status_code=413,
                detail=f"File '{os.path.basename(upload.filename or 'upload')}' exceeds the {max_bytes // (1024 * 1024)} MB server limit. Use the Instant Browser e-Filing Desk for larger files.",
            )
        chunks.append(chunk)
    return b"".join(chunks)


def _validate_upload(
    filename: str,
    content_type: Optional[str],
    data: bytes,
    allowed_exts: set[str],
) -> str:
    """Validate extension, non-empty payload, and lightweight magic bytes without logging contents."""
    safe_name = os.path.basename(filename or "upload")
    ext = Path(safe_name).suffix.lower()
    if ext not in allowed_exts:
        allowed_lbl = ", ".join(sorted(allowed_exts))
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported file type '{ext or 'unknown'}'. Allowed types: {allowed_lbl}.",
        )
    if not data:
        raise HTTPException(status_code=400, detail=f"File '{safe_name}' is empty.")

    head = data[:16]
    if ext == ".pdf" and not head.startswith(b"%PDF-"):
        raise HTTPException(status_code=400, detail=f"File '{safe_name}' is not a valid PDF document.")
    if ext in (".jpg", ".jpeg") and not head.startswith(b"\xff\xd8\xff"):
        raise HTTPException(status_code=400, detail=f"File '{safe_name}' is not a valid JPEG image.")
    if ext == ".png" and not head.startswith(b"\x89PNG\r\n\x1a\n"):
        raise HTTPException(status_code=400, detail=f"File '{safe_name}' is not a valid PNG image.")
    if ext == ".webp" and not (len(head) >= 12 and head[:4] == b"RIFF" and head[8:12] == b"WEBP"):
        raise HTTPException(status_code=400, detail=f"File '{safe_name}' is not a valid WEBP image.")
    if ext == ".docx" and not head.startswith((b"PK\x03\x04", b"PK\x05\x06")):
        raise HTTPException(status_code=400, detail=f"File '{safe_name}' is not a valid DOCX document.")
    if ext == ".txt" and b"\x00" in data[:1024]:
        raise HTTPException(status_code=400, detail=f"File '{safe_name}' does not appear to be plain text.")
    return ext

# Ephemeral in-memory registry mapping job_id -> isolated temp dir state
JOBS_LOCK = threading.Lock()
JOBS: Dict[str, Dict[str, Any]] = {}
MAX_JOB_TTL_SECONDS = 45 * 60  # Auto-sweep abandoned preview jobs after 45 min


def _cleanup_job(job_id: str) -> None:
    """Permanently delete a job's isolated temp directory and drop in-memory metadata."""
    with JOBS_LOCK:
        job = JOBS.pop(job_id, None)
    if job:
        safe_rmtree(job.get("temp_dir"))


def _sweep_expired_jobs() -> None:
    now = time.time()
    expired: List[str] = []
    with JOBS_LOCK:
        for jid, data in JOBS.items():
            if now - data.get("created_at", now) > MAX_JOB_TTL_SECONDS:
                expired.append(jid)
    for jid in expired:
        _cleanup_job(jid)


def _image_to_data_url(path: str) -> str:
    with open(path, "rb") as f:
        encoded = base64.b64encode(f.read()).decode("ascii")
    return f"data:image/jpeg;base64,{encoded}"


# -------------------- Pydantic Request Models --------------------

class BookmarkItem(BaseModel):
    title: str
    page_index: int
    level: int = 1


class RedactionBox(BaseModel):
    x: float
    y: float
    w: float
    h: float


class GenerateRequest(BaseModel):
    job_id: str
    preset_id: str = "district"
    color_mode: str = "bw"
    page_order: List[str] = Field(default_factory=list)
    bookmarks: List[BookmarkItem] = Field(default_factory=list)
    enable_pagination: bool = False
    pagination_pos: str = "top-right"
    skip_index_pagination: bool = True
    index_page_id: Optional[str] = None
    generate_auto_index: bool = False
    case_title: str = ""
    auto_index_rows: List[Dict[str, Any]] = Field(default_factory=list)
    annexure_stamps: Dict[str, str] = Field(default_factory=dict)
    redactions: Dict[str, List[RedactionBox]] = Field(default_factory=dict)
    enable_ocr: bool = False


class TypedCopyRequest(BaseModel):
    job_id: str
    page_ids: List[str] = Field(default_factory=list)
    only_dim_pages: bool = True


class JudgmentSearchRequest(BaseModel):
    query: str
    mode: str = "facts"  # "facts" | "name"


class JudgmentPdfRequest(BaseModel):
    title: str
    court: str = ""
    year: str = ""
    citation: str = ""
    ratio: str = ""
    key_points: List[str] = Field(default_factory=list)


class LawConvertRequest(BaseModel):
    query: str = ""


class CaseBriefExportRequest(BaseModel):
    format: str = "docx"  # "docx" | "pdf"
    brief: Dict[str, Any] = Field(default_factory=dict)


class ListOfDatesExportRequest(BaseModel):
    format: str = "docx"  # "docx" | "pdf"
    title: str = ""
    events: List[Dict[str, str]] = Field(default_factory=list)


class InternDraftRequest(BaseModel):
    draft_type: str = "exemption"
    court_name: str = ""
    case_no: str = ""
    parties: str = ""
    date_str: str = ""
    details: str = ""
    advocate_name: str = ""


class DiaryPdfRequest(BaseModel):
    student_name: str = ""
    college: str = ""
    chamber_name: str = ""
    period: str = ""
    entries: List[Dict[str, str]] = Field(default_factory=list)


class SmartBookmarkPage(BaseModel):
    pageNumber: int
    imageBase64: str


class SmartBookmarksRequest(BaseModel):
    pages: List[SmartBookmarkPage] = Field(default_factory=list)
    lastLabel: Optional[str] = None


# -------------------- Health & Config Endpoints --------------------

@app.get("/health")
def shallow_health_check() -> Dict[str, str]:
    """Lightweight liveness/wake-up endpoint for Render cold-start pings."""
    return {"status": "ok"}


@app.get("/api/health")
def health_check() -> Dict[str, Any]:
    _sweep_expired_jobs()
    return {
        "status": "ok",
        "zero_retention": True,
        "ai": ai_status(),
        "ocr": check_tesseract_status(),
        "presets": list(COURT_PRESETS.values()),
    }


@app.get("/api/presets")
def list_presets() -> Dict[str, Any]:
    return {"presets": list(COURT_PRESETS.values())}


# -------------------- Step 1: Process & Preview --------------------

@app.post("/api/process", dependencies=[Depends(rate_limit_ai)])
async def process_documents(
    files: List[UploadFile] = File(...),
    preset_id: str = Form("district"),
    color_mode: str = Form("bw"),
    auto_rotate: bool = Form(True),
    remove_blanks: bool = Form(True),
    enable_ocr: bool = Form(False),
    auto_sequence: bool = Form(True),
) -> JSONResponse:
    """
    Process uploaded images/PDFs in an isolated temp directory and return
    cleaned thumbnails, AI sequencing, auto-index rows, bookmarks, and defect audit.
    """
    _sweep_expired_jobs()
    if not files:
        raise HTTPException(status_code=400, detail="Please upload at least one image or PDF file.")

    preset = get_preset(preset_id)
    dpi = int(preset["dpi"])
    temp_dir = tempfile.mkdtemp(prefix="emunshi_")
    job_id = uuid.uuid4().hex
    uploads_dir = os.path.join(temp_dir, "uploads")
    pages_dir = os.path.join(temp_dir, "pages")
    thumbs_dir = os.path.join(temp_dir, "thumbs")
    os.makedirs(uploads_dir, exist_ok=True)
    os.makedirs(pages_dir, exist_ok=True)
    os.makedirs(thumbs_dir, exist_ok=True)

    tess_status = check_tesseract_status()
    ocr_notice = ""
    if enable_ocr and not tess_status.get("available"):
        ocr_notice = tess_status.get("message", "Tesseract OCR is not installed; skipping searchable OCR.")

    removed_blanks_count = 0
    rotated_pages_count = 0
    processed_pages: List[ProcessedPage] = []

    try:
        for file_idx, upload in enumerate(files):
            filename = os.path.basename(upload.filename or f"document_{file_idx + 1}.jpg")
            content = await _read_upload_limited(upload)
            _validate_upload(filename, upload.content_type, content, ALLOWED_PROCESS_EXTS)

            save_path = os.path.join(uploads_dir, f"{file_idx}_{filename}")
            with open(save_path, "wb") as f:
                f.write(content)

            raw_pages = extract_pages_from_upload(save_path, filename, dpi=dpi)
            for page_info in raw_pages:
                raw_bgr = page_info["bgr"]
                src_pg_num = page_info["source_page_index"]
                is_digital = bool(page_info.get("is_digital_pdf"))

                page_id = f"pg_{uuid.uuid4().hex[:10]}"
                img_path = os.path.join(pages_dir, f"{page_id}.jpg")
                thumb_path = os.path.join(thumbs_dir, f"{page_id}_thumb.jpg")

                if is_digital:
                    # 100% lossless digital PDF page: keep native vector untouched,
                    # save preview JPEG only for UI display & optional redaction canvas.
                    preview_img = raw_bgr
                    cv2.imwrite(img_path, preview_img, [cv2.IMWRITE_JPEG_QUALITY, 86])

                    th_h = 340
                    th_w = max(120, int(round(preview_img.shape[1] * (th_h / preview_img.shape[0]))))
                    thumb = cv2.resize(preview_img, (th_w, th_h), interpolation=cv2.INTER_AREA)
                    cv2.imwrite(thumb_path, thumb, [cv2.IMWRITE_JPEG_QUALITY, 78])

                    processed_pages.append(
                        ProcessedPage(
                            page_id=page_id,
                            source_name=filename,
                            source_page_index=src_pg_num,
                            image_path=img_path,
                            thumb_path=thumb_path,
                            width=preview_img.shape[1],
                            height=preview_img.shape[0],
                            is_digital_pdf=True,
                            source_pdf_path=page_info.get("source_pdf_path"),
                            source_pdf_index=int(page_info.get("source_pdf_index", 0)),
                            rotation_applied=0,
                            quality_score=100.0,
                            contrast_score=100.0,
                            sharpness_score=100.0,
                            is_dim=False,
                            is_blurry=False,
                            ocr_text=page_info.get("native_text", ""),
                        )
                    )
                    continue

                # Scanned PDF page or uploaded camera image -> run OpenCV pipeline
                if remove_blanks and is_blank_page(raw_bgr):
                    removed_blanks_count += 1
                    continue

                quality_score, contrast_score, sharpness_score, is_dim, is_blurry = evaluate_page_quality(raw_bgr)

                rot_deg = 0
                working = raw_bgr
                if auto_rotate:
                    working, rot_deg = auto_rotate_image(working, allow_tesseract_osd=bool(tess_status.get("available")))
                    if rot_deg != 0:
                        rotated_pages_count += 1

                working = deskew_image(working)
                cleaned = remove_shadows_and_enhance(working, color_mode=color_mode)
                a4_img = place_on_a4_with_margins(cleaned, preset)

                cv2.imwrite(img_path, a4_img, [cv2.IMWRITE_JPEG_QUALITY, 90])

                th_h = 340
                th_w = max(120, int(round(a4_img.shape[1] * (th_h / a4_img.shape[0]))))
                thumb = cv2.resize(a4_img, (th_w, th_h), interpolation=cv2.INTER_AREA)
                cv2.imwrite(thumb_path, thumb, [cv2.IMWRITE_JPEG_QUALITY, 78])

                ocr_text = ""
                if enable_ocr and tess_status.get("available"):
                    ocr_text, page_notice = run_ocr_on_image(cleaned, tess_status)
                    if not ocr_notice and page_notice:
                        ocr_notice = page_notice

                processed_pages.append(
                    ProcessedPage(
                        page_id=page_id,
                        source_name=filename,
                        source_page_index=src_pg_num,
                        image_path=img_path,
                        thumb_path=thumb_path,
                        width=a4_img.shape[1],
                        height=a4_img.shape[0],
                        is_digital_pdf=False,
                        rotation_applied=rot_deg,
                        quality_score=quality_score,
                        contrast_score=contrast_score,
                        sharpness_score=sharpness_score,
                        is_dim=is_dim,
                        is_blurry=is_blurry,
                        ocr_text=ocr_text,
                    )
                )

        if not processed_pages:
            raise HTTPException(
                status_code=400,
                detail="No valid non-blank pages found in uploaded files (supported: JPG, PNG, WEBP, PDF).",
            )

        # AI Index Reader, Sequencer, Auto-Index, Bookmarks & Registry Defect Audit
        pages_meta_for_ai = [
            {
                "page_id": p.page_id,
                "source_name": p.source_name,
                "thumb_path": p.thumb_path,
                "is_digital_pdf": p.is_digital_pdf,
                "quality_score": p.quality_score,
                "contrast_score": p.contrast_score,
                "sharpness_score": p.sharpness_score,
                "is_dim": p.is_dim,
                "is_blurry": p.is_blurry,
                "ocr_text": p.ocr_text,
            }
            for p in processed_pages
        ]

        ai_result = analyze_filing_bundle(
            pages_meta_for_ai,
            court_label=preset["label_en"],
            auto_sequence=auto_sequence,
        )

        # Reorder pages according to AI suggested sequence if enabled
        page_map = {p.page_id: p for p in processed_pages}
        ordered_ids = ai_result.get("suggested_order") or [p.page_id for p in processed_pages]
        ordered_pages = [page_map[pid] for pid in ordered_ids if pid in page_map]

        with JOBS_LOCK:
            JOBS[job_id] = {
                "temp_dir": temp_dir,
                "created_at": time.time(),
                "preset_id": preset["id"],
                "color_mode": color_mode,
                "pages": {p.page_id: p for p in ordered_pages},
                "default_order": [p.page_id for p in ordered_pages],
            }

        response_pages = []
        for idx, p in enumerate(ordered_pages):
            response_pages.append(
                {
                    "page_id": p.page_id,
                    "order_index": idx,
                    "source_name": p.source_name,
                    "source_page_index": p.source_page_index,
                    "is_digital_pdf": p.is_digital_pdf,
                    "thumbnail": _image_to_data_url(p.thumb_path),
                    "preview_image": _image_to_data_url(p.image_path),
                    "rotation_applied": p.rotation_applied,
                    "quality_score": p.quality_score,
                    "sharpness_score": p.sharpness_score,
                    "is_dim": p.is_dim,
                    "is_blurry": p.is_blurry,
                    "has_ocr": bool(p.ocr_text),
                    "is_index_page": p.page_id == ai_result.get("index_page_id"),
                }
            )

        return JSONResponse(
            {
                "job_id": job_id,
                "preset": preset,
                "color_mode": color_mode,
                "stats": {
                    "total_pages": len(response_pages),
                    "removed_blanks": removed_blanks_count,
                    "rotated_pages": rotated_pages_count,
                    "dim_pages": sum(1 for p in ordered_pages if p.is_dim),
                    "blurry_pages": sum(1 for p in ordered_pages if p.is_blurry),
                },
                "ocr_notice": ocr_notice,
                "ocr_available": bool(tess_status.get("available")),
                "ai": ai_result,
                "pages": response_pages,
            }
        )
    except HTTPException:
        safe_rmtree(temp_dir)
        raise
    except Exception as exc:
        safe_rmtree(temp_dir)
        raise HTTPException(status_code=500, detail=f"Document processing failed: {exc}")


# -------------------- Step 2.5: True Typed Copy (.docx) Export --------------------

@app.post("/api/export-docx", dependencies=[Depends(rate_limit_ai)])
async def export_typed_copy(req: TypedCopyRequest, background_tasks: BackgroundTasks):
    """Export clean typed text of selected (or dim/faded) pages as a .docx file."""
    with JOBS_LOCK:
        job = JOBS.get(req.job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Session expired or already deleted. Please re-upload files.")

    pages_dict: Dict[str, ProcessedPage] = job["pages"]
    preset = get_preset(job.get("preset_id", "district"))

    target_ids = req.page_ids or job.get("default_order", [])
    if req.only_dim_pages and not req.page_ids:
        dim_ids = [pid for pid in target_ids if pid in pages_dict and (pages_dict[pid].is_dim or pages_dict[pid].is_blurry)]
        if dim_ids:
            target_ids = dim_ids

    sections: List[Dict[str, Any]] = []
    for idx, pid in enumerate(target_ids, start=1):
        p = pages_dict.get(pid)
        if not p:
            continue
        text = transcribe_page_for_typed_copy(p.image_path, ocr_fallback=p.ocr_text)
        sections.append(
            {
                "page_number": idx,
                "label": f"Page {idx} — {p.source_name}",
                "text": text,
            }
        )

    if not sections:
        raise HTTPException(status_code=400, detail="No pages selected for typed copy export.")

    export_dir = tempfile.mkdtemp(prefix="emunshi_docx_")
    try:
        out_path = os.path.join(export_dir, "eMunshi_True_Typed_Copy.docx")
        export_typed_copy_docx(sections, out_path, court_label=preset["label_en"])
        background_tasks.add_task(safe_rmtree, export_dir)
        return FileResponse(
            out_path,
            media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            filename="eMunshi_True_Typed_Copy.docx",
            headers={"X-Zero-Retention-Deleted": "true"},
        )
    except Exception as exc:
        safe_rmtree(export_dir)
        raise HTTPException(status_code=500, detail=f"Failed to generate .docx: {exc}")


# -------------------- Step 3: Generate Final Court PDF / ZIP & Instant Auto-Delete --------------------

@app.post("/api/generate", dependencies=[Depends(rate_limit_export)])
async def generate_final_filing(req: GenerateRequest, background_tasks: BackgroundTasks):
    """
    Assemble final court-ready PDF (with flattened redactions, pagination,
    annexure stamps, optional auto-index page, OCR text layer, bookmarks,
    compression & volume splitting) and IMMEDIATELY delete the entire temp
    directory once FileResponse finishes delivering the file.
    """
    with JOBS_LOCK:
        job = JOBS.get(req.job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Session expired or already deleted. Please re-upload files.")

    temp_dir = job["temp_dir"]
    pages_dict: Dict[str, ProcessedPage] = job["pages"]
    preset = get_preset(req.preset_id or job.get("preset_id", "district"))
    dpi = int(preset["dpi"])
    max_mb = float(preset["max_mb"])

    ordered_ids = [pid for pid in req.page_order if pid in pages_dict]
    if not ordered_ids:
        ordered_ids = [pid for pid in job.get("default_order", []) if pid in pages_dict]
    if not ordered_ids:
        _cleanup_job(req.job_id)
        raise HTTPException(status_code=400, detail="No pages available to assemble.")

    try:
        out_dir = os.path.join(temp_dir, "output")
        os.makedirs(out_dir, exist_ok=True)

        ordered_pages = [pages_dict[pid] for pid in ordered_ids]

        # Prepare Auto-Index rows only if explicitly requested by user
        index_rows: List[Dict[str, Any]] = []
        if req.generate_auto_index:
            index_rows = list(req.auto_index_rows or [])
            if not index_rows:
                total_doc_pages = len(ordered_pages)
                sorted_bm = sorted(req.bookmarks, key=lambda b: b.page_index)
                for bi, bm in enumerate(sorted_bm):
                    s = max(1, bm.page_index + 1)
                    e = sorted_bm[bi + 1].page_index if bi + 1 < len(sorted_bm) else total_doc_pages
                    e = max(s, min(total_doc_pages, e))
                    index_rows.append(
                        {
                            "title": bm.title,
                            "annexure": "—",
                            "page_range": f"{s}" if s == e else f"{s}–{e}",
                        }
                    )

        # Prepare PyMuPDF Bookmarks (TOC) — offset by index page count is applied inside assembler
        toc_entries: List[tuple[int, str, int]] = []
        for bm in req.bookmarks:
            if bm.title and 0 <= bm.page_index < len(ordered_pages):
                toc_entries.append((max(1, min(3, bm.level)), bm.title.strip(), bm.page_index + 1))

        # Flatten Pydantic redaction models to plain dicts
        redactions_plain: Dict[str, List[Dict[str, float]]] = {
            pid: [b.model_dump() for b in boxes]
            for pid, boxes in req.redactions.items()
            if boxes
        }

        out_path, media_type, meta = assemble_mixed_court_pdf_or_zip(
            ordered_pages=ordered_pages,
            out_dir=out_dir,
            max_mb=max_mb,
            bookmarks=toc_entries,
            color_mode=req.color_mode,
            enable_pagination=req.enable_pagination,
            pagination_pos=req.pagination_pos or preset["pagination_pos"],
            skip_index_pagination=req.skip_index_pagination,
            index_page_id=req.index_page_id,
            generate_auto_index=req.generate_auto_index,
            auto_index_rows=index_rows,
            court_label=preset["label_en"],
            case_title=req.case_title,
            annexure_stamps=req.annexure_stamps,
            redactions_map=redactions_plain,
            enable_ocr=req.enable_ocr,
            dpi=dpi,
            base_name=f"court_filing_{preset['id']}",
        )

        deleted_ts = datetime.now(timezone.utc).isoformat()
        # Instant Zero-Retention Deletion immediately after FileResponse completes
        background_tasks.add_task(_cleanup_job, req.job_id)

        return FileResponse(
            out_path,
            media_type=media_type,
            filename=os.path.basename(out_path),
            background=background_tasks,
            headers={
                "X-Zero-Retention-Deleted": "true",
                "X-Deletion-Timestamp": deleted_ts,
                "X-Volume-Count": str(meta["volumes"]),
                "X-File-Size-MB": str(meta["size_mb"]),
            },
        )
    except HTTPException:
        _cleanup_job(req.job_id)
        raise
    except Exception as exc:
        _cleanup_job(req.job_id)
        raise HTTPException(status_code=500, detail=f"Final PDF generation failed: {exc}")


@app.delete("/api/job/{job_id}")
def delete_job_now(job_id: str) -> Dict[str, Any]:
    """Allow immediate manual wipe of a preview session."""
    _cleanup_job(job_id)
    return {
        "deleted": True,
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }


# -------------------- Judgment Finder (Case Law & Compilation) --------------------

@app.post("/api/judgments/search", dependencies=[Depends(rate_limit_ai)])
def api_search_judgments(req: JudgmentSearchRequest) -> Dict[str, Any]:
    """Search verified Indian case law by case facts or judgment name/citation."""
    mode = "name" if req.mode == "name" else "facts"
    return search_judgments(query=req.query, mode=mode, max_results=6)


@app.post("/api/judgments/pdf", dependencies=[Depends(rate_limit_export)])
async def api_export_judgment_pdf(req: JudgmentPdfRequest, background_tasks: BackgroundTasks):
    """Export a clean unbranded A4 Times-Roman Judgment PDF with instant zero-retention deletion."""
    export_dir = tempfile.mkdtemp(prefix="emunshi_jdg_")
    try:
        safe_slug = "".join(c if c.isalnum() else "_" for c in (req.title or "judgment"))[:48].strip("_") or "judgment"
        filename = f"{safe_slug}.pdf"
        out_path = os.path.join(export_dir, filename)
        generate_judgment_pdf(
            out_path=out_path,
            title=req.title,
            court=req.court,
            year=req.year,
            citation=req.citation,
            ratio=req.ratio,
            key_points=req.key_points,
        )
        deleted_ts = datetime.now(timezone.utc).isoformat()
        background_tasks.add_task(safe_rmtree, export_dir)
        return FileResponse(
            out_path,
            media_type="application/pdf",
            filename=filename,
            background=background_tasks,
            headers={
                "X-Zero-Retention-Deleted": "true",
                "X-Deletion-Timestamp": deleted_ts,
            },
        )
    except Exception as exc:
        safe_rmtree(export_dir)
        raise HTTPException(status_code=500, detail=f"Failed to generate judgment PDF: {exc}")


# -------------------- Intern & Student Desk Endpoints (Zero-Retention) --------------------

async def _read_uploaded_text_ephemeral(file: Optional[UploadFile], pasted_text: str) -> str:
    if file is not None and file.filename:
        tmp_dir = tempfile.mkdtemp(prefix="emunshi_in_")
        try:
            safe_name = os.path.basename(file.filename)
            content = await _read_upload_limited(file)
            _validate_upload(safe_name, file.content_type, content, ALLOWED_INTERN_EXTS)
            save_path = os.path.join(tmp_dir, safe_name)
            with open(save_path, "wb") as f:
                f.write(content)
            try:
                return extract_text_from_file(save_path, safe_name)
            except ValueError as exc:
                raise HTTPException(status_code=400, detail=str(exc))
        finally:
            safe_rmtree(tmp_dir)
    return (pasted_text or "").strip()


def _parse_images_json(images_json: str, max_pages: int = 6) -> List[str]:
    raw = (images_json or "").strip()
    if not raw:
        return []
    try:
        parsed = json.loads(raw)
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid images_json payload.")
    if not isinstance(parsed, list):
        raise HTTPException(status_code=400, detail="images_json must be a JSON array of base64 images.")
    return [str(item) for item in parsed[:max_pages] if isinstance(item, str) and item.strip()]


@app.post("/api/intern/case-brief", dependencies=[Depends(rate_limit_ai)])
async def api_case_brief(
    file: Optional[UploadFile] = File(None),
    text: str = Form(""),
    images_json: str = Form(""),
) -> Dict[str, Any]:
    page_images = _parse_images_json(images_json)
    raw_text = (await _read_uploaded_text_ephemeral(file, text))[:25000]
    if not raw_text and not page_images:
        raise HTTPException(status_code=400, detail="Please upload a PDF/document, scanned pages, or paste judgment text.")
    return generate_case_brief(raw_text, page_images=page_images)


@app.post("/api/intern/case-brief/export", dependencies=[Depends(rate_limit_export)])
async def api_case_brief_export(req: CaseBriefExportRequest, background_tasks: BackgroundTasks):
    export_dir = tempfile.mkdtemp(prefix="emunshi_cb_")
    try:
        if req.format.lower() == "pdf":
            out_path = os.path.join(export_dir, "Case_Brief.pdf")
            export_case_brief_pdf(req.brief, out_path)
            media = "application/pdf"
            fname = "Case_Brief.pdf"
        else:
            out_path = os.path.join(export_dir, "Case_Brief.docx")
            export_case_brief_docx(req.brief, out_path)
            media = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
            fname = "Case_Brief.docx"
        background_tasks.add_task(safe_rmtree, export_dir)
        return FileResponse(out_path, media_type=media, filename=fname, background=background_tasks, headers={"X-Zero-Retention-Deleted": "true"})
    except Exception as exc:
        safe_rmtree(export_dir)
        raise HTTPException(status_code=500, detail=f"Case brief export failed: {exc}")


@app.post("/api/intern/law-convert", dependencies=[Depends(rate_limit_ai)])
def api_law_convert(req: LawConvertRequest) -> Dict[str, Any]:
    return convert_law_section(req.query)


@app.post("/api/intern/list-of-dates", dependencies=[Depends(rate_limit_ai)])
async def api_list_of_dates(
    file: Optional[UploadFile] = File(None),
    text: str = Form(""),
    images_json: str = Form(""),
) -> Dict[str, Any]:
    page_images = _parse_images_json(images_json)
    raw_text = (await _read_uploaded_text_ephemeral(file, text))[:25000]
    if not raw_text and not page_images:
        raise HTTPException(status_code=400, detail="Please upload a PDF/document, scanned pages, or paste petition/FIR text.")
    return extract_list_of_dates(raw_text, page_images=page_images)


@app.post("/api/intern/list-of-dates/export", dependencies=[Depends(rate_limit_export)])
async def api_list_of_dates_export(req: ListOfDatesExportRequest, background_tasks: BackgroundTasks):
    export_dir = tempfile.mkdtemp(prefix="emunshi_lod_")
    try:
        if req.format.lower() == "pdf":
            out_path = os.path.join(export_dir, "List_of_Dates.pdf")
            export_list_of_dates_pdf(req.events, req.title, out_path)
            media = "application/pdf"
            fname = "List_of_Dates.pdf"
        else:
            out_path = os.path.join(export_dir, "List_of_Dates.docx")
            export_list_of_dates_docx(req.events, req.title, out_path)
            media = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
            fname = "List_of_Dates.docx"
        background_tasks.add_task(safe_rmtree, export_dir)
        return FileResponse(out_path, media_type=media, filename=fname, background=background_tasks, headers={"X-Zero-Retention-Deleted": "true"})
    except Exception as exc:
        safe_rmtree(export_dir)
        raise HTTPException(status_code=500, detail=f"List of dates export failed: {exc}")


@app.post("/api/intern/draft-docx", dependencies=[Depends(rate_limit_export)])
async def api_intern_draft(req: InternDraftRequest, background_tasks: BackgroundTasks):
    export_dir = tempfile.mkdtemp(prefix="emunshi_drf_")
    try:
        safe_name = "".join(c for c in req.draft_type if c.isalnum()) or "draft"
        fname = f"{safe_name}_draft.docx"
        out_path = os.path.join(export_dir, fname)
        generate_intern_draft_docx(
            draft_type=req.draft_type,
            court_name=req.court_name,
            case_no=req.case_no,
            parties=req.parties,
            date_str=req.date_str,
            details=req.details,
            advocate_name=req.advocate_name,
            out_path=out_path,
        )
        background_tasks.add_task(safe_rmtree, export_dir)
        return FileResponse(
            out_path,
            media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            filename=fname,
            background=background_tasks,
            headers={"X-Zero-Retention-Deleted": "true"},
        )
    except ValueError as exc:
        safe_rmtree(export_dir)
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:
        safe_rmtree(export_dir)
        raise HTTPException(status_code=500, detail=f"Draft generation failed: {exc}")


@app.post("/api/intern/memorial-docx", dependencies=[Depends(rate_limit_export)])
async def api_memorial_docx(
    background_tasks: BackgroundTasks,
    file: Optional[UploadFile] = File(None),
    text: str = Form(""),
    title: str = Form("Moot Memorial"),
):
    raw_text = await _read_uploaded_text_ephemeral(file, text)
    if not raw_text:
        raise HTTPException(status_code=400, detail="Please upload a .docx/.txt/.pdf draft or paste text.")
    export_dir = tempfile.mkdtemp(prefix="emunshi_mem_")
    try:
        out_path = os.path.join(export_dir, "Formatted_Memorial.docx")
        format_memorial_docx(raw_text, title=title, out_path=out_path)
        background_tasks.add_task(safe_rmtree, export_dir)
        return FileResponse(
            out_path,
            media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            filename="Formatted_Memorial.docx",
            background=background_tasks,
            headers={"X-Zero-Retention-Deleted": "true"},
        )
    except Exception as exc:
        safe_rmtree(export_dir)
        raise HTTPException(status_code=500, detail=f"Memorial formatting failed: {exc}")


@app.post("/api/intern/diary-pdf", dependencies=[Depends(rate_limit_export)])
async def api_diary_pdf(req: DiaryPdfRequest, background_tasks: BackgroundTasks):
    export_dir = tempfile.mkdtemp(prefix="emunshi_dry_")
    try:
        out_path = os.path.join(export_dir, "Internship_Diary.pdf")
        export_internship_diary_pdf(
            student_name=req.student_name,
            college=req.college,
            chamber_name=req.chamber_name,
            period=req.period,
            entries=req.entries,
            out_path=out_path,
        )
        background_tasks.add_task(safe_rmtree, export_dir)
        return FileResponse(
            out_path,
            media_type="application/pdf",
            filename="Internship_Diary.pdf",
            background=background_tasks,
            headers={"X-Zero-Retention-Deleted": "true"},
        )
    except Exception as exc:
        safe_rmtree(export_dir)
        raise HTTPException(status_code=500, detail=f"Internship diary export failed: {exc}")


# -------------------- Smart Visual Auto-Bookmarking (Zero-Retention, RAM-Safe) --------------------

@app.post("/api/smart-bookmarks", dependencies=[Depends(rate_limit_ai)])
def api_smart_bookmarks(req: SmartBookmarksRequest) -> Dict[str, Any]:
    """
    Visually inspect a batch of small base64 JPEG thumbnails (up to 12 pages)
    via Gemini 2.5 Flash Vision to detect new Indian court document boundaries.
    Zero disk storage; strictly in-memory bytes passed to Gemini.
    """
    if not req.pages:
        raise HTTPException(status_code=400, detail="No page thumbnails provided.")
    if len(req.pages) > 12:
        raise HTTPException(status_code=400, detail="Maximum 12 pages per batch. Please chunk requests.")
    for p in req.pages:
        if len(p.imageBase64 or "") > 650_000:
            raise HTTPException(status_code=413, detail=f"Thumbnail for page {p.pageNumber} exceeds size limit.")
    payload_pages = [{"pageNumber": p.pageNumber, "imageBase64": p.imageBase64} for p in req.pages]
    return detect_smart_bookmarks_from_images(payload_pages, last_label=req.lastLabel)


# -------------------- Phase 1: e-Filing Ready Kit Bundle (Zero-Retention) --------------------

EFILING_MAX_FILES = 15
EFILING_WARN_MB = 15.0
EFILING_HIGH_MB = 20.0
EFILING_SLOT_FILENAMES: Dict[str, str] = {
    "index": "01_Index.pdf",
    "plaint_memo": "02_Plaint_Memo.pdf",
    "vakalatnama": "03_Vakalatnama.pdf",
    "affidavit": "04_Affidavit.pdf",
    "annexures": "05_Annexures.pdf",
}
_SAFE_META_KEYS: Dict[str, str] = {
    "petitioner_name": "Petitioner / Plaintiff Name",
    "petitioner_age": "Petitioner / Plaintiff Age",
    "petitioner_relation": "Petitioner / Plaintiff Relation",
    "petitioner_address": "Petitioner / Plaintiff Address",
    "petitioner_mobile": "Petitioner / Plaintiff Mobile",
    "petitioner_email": "Petitioner / Plaintiff Email",
    "respondent_name": "Respondent / Defendant Name",
    "respondent_age": "Respondent / Defendant Age",
    "respondent_relation": "Respondent / Defendant Relation",
    "respondent_address": "Respondent / Defendant Address",
    "respondent_mobile": "Respondent / Defendant Mobile",
    "respondent_email": "Respondent / Defendant Email",
    "case_type": "Case Type",
    "state_district": "State / District",
    "court_complex": "Court Complex",
    "act_sections": "Act & Sections",
    "police_station_fir": "Police Station / FIR No.",
    "cause_of_action": "Cause of Action",
    "valuation": "Valuation / Claim / Court Fee",
    "prayer": "Prayer / Relief Sought",
}


def _sanitize_pdf_stem(raw_name: str, fallback: str = "Document") -> str:
    """Strictly sanitize user-provided filename stem against path traversal & special chars."""
    base = os.path.basename((raw_name or "").replace("\\", "/"))
    stem = Path(base).stem
    cleaned = re.sub(r"[^A-Za-z0-9_-]+", "_", stem).strip("._-")
    cleaned = re.sub(r"_+", "_", cleaned)[:50]
    return cleaned or fallback


def _infer_efiling_slot(original_name: str) -> str:
    low = os.path.basename((original_name or "").replace("\\", "/")).lower()
    if any(k in low for k in ("index", "toc", "table_of_content")):
        return "index"
    if any(k in low for k in ("vakalat",)):
        return "vakalatnama"
    if any(k in low for k in ("affidavit", "verif")):
        return "affidavit"
    if any(k in low for k in ("plaint", "memo", "petition", "writ", "suit", "complaint", "appeal", "bail")):
        return "plaint_memo"
    if any(k in low for k in ("annex", "exhibit", "fir", "dar", "mlc", "evidence")):
        return "annexures"
    return "custom"


def _resolve_efiling_filename(slot: str, original_name: str, seq: int, used: set[str]) -> str:
    slot_key = (slot or "auto").strip().lower()
    if slot_key in ("", "auto"):
        slot_key = _infer_efiling_slot(original_name)

    if slot_key in EFILING_SLOT_FILENAMES:
        candidate = EFILING_SLOT_FILENAMES[slot_key]
    else:
        stem = _sanitize_pdf_stem(original_name, fallback=f"Document_{seq}")
        candidate = f"{seq:02d}_{stem}.pdf"

    if candidate not in used:
        used.add(candidate)
        return candidate

    stem = Path(candidate).stem
    n = 2
    while True:
        alt = f"{stem}_{n}.pdf"
        if alt not in used:
            used.add(alt)
            return alt
        n += 1


def _clean_meta_value(value: Any, max_len: int = 1500) -> str:
    txt = str(value or "").replace("\r\n", "\n").replace("\r", "\n").strip()
    return txt[:max_len]


def _build_filing_checklist_text(meta: Dict[str, str], entries: List[Dict[str, Any]], oversized_count: int) -> str:
    lines: List[str] = [
        "============================================================",
        "eCourts e-Filing Ready Kit — Preparation Checklist",
        "Official Portal: https://filing.ecourts.gov.in/pdedev/",
        "============================================================",
        "",
        "PRIVACY NOTE: Never share eCourts passwords, OTPs, or CAPTCHAs.",
        "Always verify every document, citation, and fee on the portal",
        "before final submission.",
        "",
        "--- 1. DOCUMENT BUNDLE ---",
    ]
    for idx, ent in enumerate(entries, start=1):
        lines.append(
            f"{idx:02d}. {ent['bundle_name']}  ({ent['size_mb']:.2f} MB)  — {ent['status_note']}"
        )
    if oversized_count:
        lines.append("")
        lines.append(
            f"WARNING: {oversized_count} file(s) exceed the recommended {EFILING_WARN_MB:.0f} MB threshold. "
            "Compress or split into volumes before uploading to eCourts."
        )

    lines.extend(["", "--- 2. LITIGANT / PARTY DETAILS ---"])
    for key in (
        "petitioner_name", "petitioner_age", "petitioner_relation",
        "petitioner_address", "petitioner_mobile", "petitioner_email",
        "respondent_name", "respondent_age", "respondent_relation",
        "respondent_address", "respondent_mobile", "respondent_email",
    ):
        val = meta.get(key, "")
        if val:
            lines.append(f"{_SAFE_META_KEYS[key]}: {val}")

    lines.extend(["", "--- 3. CASE & ACT DETAILS ---"])
    for key in ("case_type", "state_district", "court_complex", "act_sections", "police_station_fir"):
        val = meta.get(key, "")
        if val:
            lines.append(f"{_SAFE_META_KEYS[key]}: {val}")

    lines.extend(["", "--- 4. CAUSE OF ACTION / VALUATION / PRAYER ---"])
    for key in ("cause_of_action", "valuation", "prayer"):
        val = meta.get(key, "")
        if val:
            lines.append(f"{_SAFE_META_KEYS[key]}:\n{val}\n")

    return "\n".join(lines).strip() + "\n"


@app.post("/api/efiling-kit/bundle", dependencies=[Depends(rate_limit_export)])
async def api_efiling_kit_bundle(
    background_tasks: BackgroundTasks,
    files: List[UploadFile] = File(...),
    metadata_json: str = Form("{}"),
    slots_json: str = Form("[]"),
):
    """
    Validate & auto-rename PDFs into eCourts-friendly filenames, check file sizes
    against typical 15-20 MB eCourts limits, and return a zero-retention ZIP bundle
    with 00_Filing_Checklist.txt. Never accepts passwords, OTPs, or CAPTCHAs.
    """
    if not files:
        raise HTTPException(status_code=400, detail="Please upload at least one PDF file.")
    if len(files) > EFILING_MAX_FILES:
        raise HTTPException(status_code=400, detail=f"Maximum {EFILING_MAX_FILES} PDF files per bundle.")

    try:
        raw_meta = json.loads(metadata_json or "{}")
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid metadata_json payload.")
    if not isinstance(raw_meta, dict):
        raise HTTPException(status_code=400, detail="metadata_json must be a JSON object.")
    # Allowlist safe case fields only (strictly ignores/drops any unexpected keys)
    safe_meta: Dict[str, str] = {
        k: _clean_meta_value(raw_meta[k])
        for k in _SAFE_META_KEYS
        if k in raw_meta and raw_meta[k] is not None
    }

    try:
        raw_slots = json.loads(slots_json or "[]")
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid slots_json payload.")
    if not isinstance(raw_slots, list):
        raise HTTPException(status_code=400, detail="slots_json must be a JSON array.")

    export_dir = tempfile.mkdtemp(prefix="emunshi_ekit_")
    try:
        used_names: set[str] = {"00_Filing_Checklist.txt"}
        entries: List[Dict[str, Any]] = []
        oversized_count = 0
        zip_path = os.path.join(export_dir, "eFiling_Ready_Kit.zip")

        with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            for idx, upload in enumerate(files):
                safe_orig = os.path.basename((upload.filename or f"document_{idx + 1}.pdf").replace("\\", "/"))
                content = await _read_upload_limited(upload)
                _validate_upload(safe_orig, upload.content_type, content, {".pdf"})

                slot = str(raw_slots[idx]) if idx < len(raw_slots) else "auto"
                bundle_name = _resolve_efiling_filename(slot, safe_orig, idx + 1, used_names)
                size_mb = len(content) / (1024 * 1024)

                if size_mb > EFILING_HIGH_MB:
                    status_note = f"WARNING: Exceeds {EFILING_HIGH_MB:.0f} MB — compress/split before upload"
                    oversized_count += 1
                elif size_mb > EFILING_WARN_MB:
                    status_note = f"CAUTION: Above {EFILING_WARN_MB:.0f} MB — verify court MB limit"
                    oversized_count += 1
                else:
                    status_note = "OK (under 15 MB limit)"

                zf.writestr(bundle_name, content)
                entries.append({
                    "bundle_name": bundle_name,
                    "size_mb": size_mb,
                    "status_note": status_note,
                })

            checklist_txt = _build_filing_checklist_text(safe_meta, entries, oversized_count)
            zf.writestr("00_Filing_Checklist.txt", checklist_txt.encode("utf-8"))

        background_tasks.add_task(safe_rmtree, export_dir)
        return FileResponse(
            zip_path,
            media_type="application/zip",
            filename="eFiling_Ready_Kit.zip",
            background=background_tasks,
            headers={
                "X-Zero-Retention-Deleted": "true",
                "X-Oversized-Count": str(oversized_count),
                "X-Bundle-File-Count": str(len(entries)),
            },
        )
    except HTTPException:
        safe_rmtree(export_dir)
        raise
    except Exception:
        safe_rmtree(export_dir)
        raise HTTPException(status_code=500, detail="Failed to prepare e-Filing Ready Kit ZIP bundle.")


class LegalSortItemOverride(BaseModel):
    title: Optional[str] = None
    annexure_label: Optional[str] = None


class LegalSortBuildRequest(BaseModel):
    job_id: str
    court_name: str = ""
    case_title: str = ""
    output_filename: str = ""
    item_order: List[str] = Field(default_factory=list)
    overrides: Dict[str, LegalSortItemOverride] = Field(default_factory=dict)
    skip_duplicates: bool = True
    enable_pagination: bool = True
    replace_index: bool = True
    remove_page_uids: List[str] = Field(default_factory=list)
    rotate_pages: Dict[str, int] = Field(default_factory=dict)
    stamp_annexures: bool = False
    annexure_prefix: str = "P"
    case_header: str = ""
    enable_ocr: bool = False
    ocr_lang: str = "eng+hin"
    compress_to_mb: Optional[float] = None
    stamp_true_copy: bool = False
    true_copy_style: str = "corner"
    bates_prefix: str = ""
    fill_index_place_date: bool = False
    index_place: str = "Delhi"


# -------------------- Universal Legal Filing & Auto-Indexing Engine --------------------

@app.get("/api/court-taxonomy/profiles")
async def api_court_taxonomy_profiles() -> Dict[str, Any]:
    """Return canonical Indian court case-type profiles for the Quick Bundle Check UI."""
    from .court_taxonomy import list_case_type_profiles_public
    return {"profiles": list_case_type_profiles_public()}


@app.post("/api/legal-sort/analyze", dependencies=[Depends(rate_limit_ai)])
async def api_legal_sort_analyze(
    files: List[UploadFile] = File(...),
    use_ai: bool = Form(True),
    annexure_style: str = Form("P"),
    case_profile: str = Form(""),
) -> Dict[str, Any]:
    """
    Analyze any mixed bundle of Indian legal PDFs/images, classify roles,
    detect exact & near-duplicates, sort (Index-First or Expert Hierarchy),
    and return a structured Sorting Audit Report for user review/reorder.
    """
    _sweep_expired_jobs()
    if not files:
        raise HTTPException(status_code=400, detail="Please upload at least one PDF or image file.")
    if len(files) > 30:
        raise HTTPException(status_code=400, detail="Maximum 30 files per sorting bundle.")

    temp_dir = tempfile.mkdtemp(prefix="emunshi_lsort_")
    job_id = uuid.uuid4().hex
    uploads_dir = os.path.join(temp_dir, "uploads")
    os.makedirs(uploads_dir, exist_ok=True)
    style = "alpha" if (annexure_style or "").strip().lower() == "alpha" else "P"

    try:
        entries: List[Dict[str, str]] = []
        for idx, upload in enumerate(files):
            safe_name = os.path.basename((upload.filename or f"document_{idx + 1}.pdf").replace("\\", "/"))
            content = await _read_upload_limited(upload)
            _validate_upload(safe_name, upload.content_type, content, ALLOWED_PROCESS_EXTS)
            save_path = os.path.join(uploads_dir, f"{idx:02d}_{safe_name}")
            with open(save_path, "wb") as f:
                f.write(content)
            entries.append({"path": save_path, "filename": safe_name})

        report = analyze_legal_bundle(
            entries,
            use_ai=use_ai,
            annexure_style=style,
            case_profile=(case_profile or "").strip(),
        )
        groups = report.pop("_groups")
        with JOBS_LOCK:
            JOBS[job_id] = {
                "kind": "legal_sort",
                "temp_dir": temp_dir,
                "created_at": time.time(),
                "groups": groups,
                "mode": report.get("mode") or "hierarchy_auto_index",
                "missing_items": report.get("missing_items") or [],
                "court_name": report.get("court_name") or "",
                "case_title": report.get("case_title") or "",
                "output_filename": (report.get("filing_meta") or {}).get("output_filename") or "sorted_court_filing.pdf",
            }

        return {"job_id": job_id, "zero_retention": True, **report}
    except HTTPException:
        safe_rmtree(temp_dir)
        raise
    except ValueError as exc:
        safe_rmtree(temp_dir)
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception:
        safe_rmtree(temp_dir)
        raise HTTPException(status_code=500, detail="Failed to analyze legal filing bundle.")


@app.post("/api/legal-sort/build", dependencies=[Depends(rate_limit_export)])
async def api_legal_sort_build(req: LegalSortBuildRequest, background_tasks: BackgroundTasks):
    """
    Build the final sorted, paginated (Page X of N), bookmarked court PDF
    with an accurate Page-1 INDEX, then delete the isolated temp directory instantly.
    """
    _sweep_expired_jobs()
    with JOBS_LOCK:
        job = JOBS.get(req.job_id)
    if not job or job.get("kind") != "legal_sort":
        raise HTTPException(status_code=404, detail="Sorting session expired or not found. Please re-upload files.")

    temp_dir = job["temp_dir"]
    try:
        groups = list(job["groups"])
        by_id = {g.group_id: g for g in groups}
        if req.item_order:
            reordered = [by_id[gid] for gid in req.item_order if gid in by_id]
            for g in groups:
                if g.group_id not in req.item_order:
                    reordered.append(g)
        else:
            reordered = groups

        ov_dict = {
            gid: ov.model_dump(exclude_none=True)
            for gid, ov in req.overrides.items()
        }
        out_filename = sanitize_pdf_filename(
            req.output_filename or job.get("output_filename") or "sorted_court_filing.pdf",
            fallback="sorted_court_filing.pdf",
        )
        out_path = os.path.join(temp_dir, out_filename)
        meta = build_sorted_filing_pdf(
            reordered,
            out_path,
            court_name=req.court_name or job.get("court_name") or "",
            case_title=req.case_title or job.get("case_title") or "",
            missing_items=job.get("missing_items") or [],
            skip_duplicates=req.skip_duplicates,
            enable_pagination=req.enable_pagination,
            replace_index=req.replace_index,
            overrides=ov_dict,
            mode=job.get("mode"),
            remove_page_uids=req.remove_page_uids,
            rotate_pages=req.rotate_pages,
            stamp_annexures=req.stamp_annexures,
            annexure_prefix=req.annexure_prefix,
            case_header=req.case_header,
            enable_ocr=req.enable_ocr,
            ocr_lang=req.ocr_lang,
            compress_to_mb=req.compress_to_mb,
            stamp_true_copy=req.stamp_true_copy,
            true_copy_style=req.true_copy_style,
            bates_prefix=req.bates_prefix,
            fill_index_place_date=req.fill_index_place_date,
            index_place=req.index_place,
        )
        safe_ascii = lambda v: "".join(ch for ch in str(v or "") if 32 <= ord(ch) <= 126)[:180]
        file_size_bytes = os.path.getsize(out_path)
        background_tasks.add_task(_cleanup_job, req.job_id)
        needs_review_cnt = sum(1 for m in (meta.get("manifest_items") or []) if m.get("needs_review"))
        return FileResponse(
            out_path,
            media_type="application/pdf",
            filename=out_filename,
            background=background_tasks,
            headers={
                "Content-Disposition": f'attachment; filename="{safe_ascii(out_filename)}"',
                "Content-Length": str(file_size_bytes),
                "X-Output-Filename": safe_ascii(out_filename),
                "X-Needs-Review-Count": str(needs_review_cnt),
                "X-Zero-Retention-Deleted": "true",
                "X-Total-Pages": str(meta["total_pages"]),
                "X-File-Size-MB": str(meta.get("file_size_mb", "")),
                "X-Compressed": "true" if meta.get("compressed") else "false",
                "X-Compress-Note": safe_ascii(meta.get("compress_note", "")),
                "X-OCR-Notice": safe_ascii(meta.get("ocr_notice", "")),
            },
        )
    except HTTPException:
        _cleanup_job(req.job_id)
        raise
    except Exception:
        _cleanup_job(req.job_id)
        raise HTTPException(status_code=500, detail="Failed to build sorted court PDF.")


# -------------------- Static Frontend Hosting --------------------

if FRONTEND_DIR.exists():
    app.mount("/static", StaticFiles(directory=str(FRONTEND_DIR)), name="static")
    # Also serve root-relative assets (styles.css, app.js, instant-desk.js) locally
    app.mount("/", StaticFiles(directory=str(FRONTEND_DIR), html=True), name="frontend")
