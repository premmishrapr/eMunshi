"""
eMunshi — Image & PDF Processing Pipeline
OpenCV scan cleanup, auto-rotate, blank page removal, auto-margin,
pagination, annexure stamping, permanent redaction flattening,
OCR (eng+hin), PyMuPDF bookmarking, compression & volume splitting,
and .docx typed copy export.
"""

from __future__ import annotations

import io
import math
import os
import shutil
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import cv2
import pymupdf as fitz  # PyMuPDF
from .pdf_fonts import estimate_block_height, insert_rich_text
import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageOps

try:
    import pytesseract
    HAS_PYTESSERACT = True
except Exception:
    pytesseract = None
    HAS_PYTESSERACT = False

try:
    from docx import Document
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.shared import Inches, Pt, RGBColor
    HAS_DOCX = True
except Exception:
    Document = None
    HAS_DOCX = False


# A4 dimensions in inches (210mm x 297mm)
A4_WIDTH_IN = 8.27
A4_HEIGHT_IN = 11.69
A4_WIDTH_PT = 595.28
A4_HEIGHT_PT = 841.89

COURT_PRESETS: Dict[str, Dict[str, Any]] = {
    "district": {
        "id": "district",
        "label_en": "District Court (e-Filing 3.0)",
        "label_hi": "जिला न्यायालय (ई-फाइलिंग 3.0)",
        "dpi": 150,
        "max_mb": 20.0,
        "margin_top_in": 0.65,
        "margin_bottom_in": 0.65,
        "margin_left_in": 0.90,
        "margin_right_in": 0.50,
        "pagination_pos": "top-right",
        "note_en": "150 DPI · 20 MB limit · Standard left binding margin",
        "note_hi": "150 DPI · 20 MB सीमा · मानक बायाँ बाइंडिंग मार्जिन",
    },
    "high_court": {
        "id": "high_court",
        "label_en": "High Court",
        "label_hi": "उच्च न्यायालय (High Court)",
        "dpi": 200,
        "max_mb": 25.0,
        "margin_top_in": 0.75,
        "margin_bottom_in": 0.75,
        "margin_left_in": 1.00,
        "margin_right_in": 0.55,
        "pagination_pos": "top-right",
        "note_en": "200 DPI · 25 MB limit · Wide 1.0\" binding margin",
        "note_hi": "200 DPI · 25 MB सीमा · चौड़ा 1.0\" बाइंडिंग मार्जिन",
    },
    "supreme_court": {
        "id": "supreme_court",
        "label_en": "Supreme Court",
        "label_hi": "सर्वोच्च न्यायालय (Supreme Court)",
        "dpi": 200,
        "max_mb": 20.0,
        "margin_top_in": 0.80,
        "margin_bottom_in": 0.75,
        "margin_left_in": 1.05,
        "margin_right_in": 0.60,
        "pagination_pos": "top-right",
        "note_en": "200 DPI · 20 MB limit · SC Paper Book margins",
        "note_hi": "200 DPI · 20 MB सीमा · SC पेपर बुक मार्जिन",
    },
    "nclt": {
        "id": "nclt",
        "label_en": "NCLT / Tribunals",
        "label_hi": "NCLT / न्यायाधिकरण (Tribunals)",
        "dpi": 150,
        "max_mb": 25.0,
        "margin_top_in": 0.65,
        "margin_bottom_in": 0.65,
        "margin_left_in": 0.90,
        "margin_right_in": 0.50,
        "pagination_pos": "bottom-center",
        "note_en": "150 DPI · 25 MB limit · Tribunal filing margins",
        "note_hi": "150 DPI · 25 MB सीमा · न्यायाधिकरण फाइलिंग मार्जिन",
    },
}


@dataclass
class ProcessedPage:
    page_id: str
    source_name: str
    source_page_index: int
    image_path: str
    thumb_path: str
    width: int
    height: int
    is_digital_pdf: bool = False
    source_pdf_path: Optional[str] = None
    source_pdf_index: int = 0
    rotation_applied: int = 0
    quality_score: float = 100.0
    contrast_score: float = 100.0
    sharpness_score: float = 100.0
    is_dim: bool = False
    is_blurry: bool = False
    ocr_text: str = ""
    annexure_label: str = ""
    is_index_page: bool = False
    redactions: List[Dict[str, float]] = field(default_factory=list)


def get_preset(preset_id: str) -> Dict[str, Any]:
    return COURT_PRESETS.get(preset_id, COURT_PRESETS["district"])


def a4_pixel_size(dpi: int) -> Tuple[int, int]:
    return int(round(A4_WIDTH_IN * dpi)), int(round(A4_HEIGHT_IN * dpi))


def _load_font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    candidates = [
        "C:/Windows/Fonts/arialbd.ttf" if bold else "C:/Windows/Fonts/arial.ttf",
        "C:/Windows/Fonts/calibrib.ttf" if bold else "C:/Windows/Fonts/calibri.ttf",
        "C:/Windows/Fonts/timesbd.ttf" if bold else "C:/Windows/Fonts/times.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
    ]
    for path in candidates:
        if os.path.exists(path):
            try:
                return ImageFont.truetype(path, size=size)
            except Exception:
                continue
    return ImageFont.load_default()


def check_tesseract_status() -> Dict[str, Any]:
    """Check if Tesseract binary and Hindi/English traineddata are available."""
    if not HAS_PYTESSERACT:
        return {"available": False, "langs": [], "message": "pytesseract is not installed."}
    try:
        version = str(pytesseract.get_tesseract_version())
        langs = pytesseract.get_languages(config="")
        return {
            "available": True,
            "version": version,
            "langs": langs,
            "has_eng": "eng" in langs,
            "has_hin": "hin" in langs,
            "message": "OK",
        }
    except Exception as exc:
        return {
            "available": False,
            "langs": [],
            "has_eng": False,
            "has_hin": False,
            "message": f"Tesseract OCR unavailable ({exc.__class__.__name__}). Continuing without OCR.",
        }


def extract_pages_from_upload(file_path: str, filename: str, dpi: int) -> List[Dict[str, Any]]:
    """
    Load an uploaded image or PDF file into structured page descriptors.
    For PDF pages with native digital text (len > 30), flags is_digital_pdf=True
    so the original vector page is preserved 100% lossless at 1:1 scale.
    """
    ext = Path(filename).suffix.lower()
    pages: List[Dict[str, Any]] = []

    if ext == ".pdf":
        doc = fitz.open(file_path)
        try:
            scale = min(max(dpi, 120), 220) / 72.0
            mat = fitz.Matrix(scale, scale)
            for idx in range(len(doc)):
                page = doc[idx]
                native_text = (page.get_text("text") or "").strip()
                is_digital = len(native_text) > 30

                pix = page.get_pixmap(matrix=mat, alpha=False)
                img = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width, pix.n)
                if pix.n == 3:
                    bgr = cv2.cvtColor(img, cv2.COLOR_RGB2BGR)
                elif pix.n == 4:
                    bgr = cv2.cvtColor(img, cv2.COLOR_RGBA2BGR)
                else:
                    bgr = cv2.cvtColor(img, cv2.COLOR_GRAY2BGR)

                pages.append(
                    {
                        "bgr": bgr,
                        "source_page_index": idx + 1,
                        "is_digital_pdf": is_digital,
                        "source_pdf_path": file_path if is_digital else None,
                        "source_pdf_index": idx,
                        "native_text": native_text,
                        "pdf_width_pt": float(page.rect.width),
                        "pdf_height_pt": float(page.rect.height),
                    }
                )
        finally:
            doc.close()
    else:
        with Image.open(file_path) as pil_img:
            pil_img = ImageOps.exif_transpose(pil_img)
            rgb = pil_img.convert("RGB")
            arr = np.array(rgb)
            bgr = cv2.cvtColor(arr, cv2.COLOR_RGB2BGR)
            pages.append(
                {
                    "bgr": bgr,
                    "source_page_index": 1,
                    "is_digital_pdf": False,
                    "source_pdf_path": None,
                    "source_pdf_index": 0,
                    "native_text": "",
                    "pdf_width_pt": A4_WIDTH_PT,
                    "pdf_height_pt": A4_HEIGHT_PT,
                }
            )

    return pages


def is_blank_page(bgr: np.ndarray) -> bool:
    """Detect blank or nearly empty scanned pages conservatively."""
    gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
    h, w = gray.shape
    # Crop outer 6% edge noise (scanner borders / shadows)
    my, mx = int(h * 0.06), int(w * 0.06)
    inner = gray[my:h - my, mx:w - mx] if (h > 40 and w > 40) else gray

    std_dev = float(np.std(inner))
    if std_dev < 4.5:
        return True

    # Adaptive dark pixel ratio
    thresh = cv2.adaptiveThreshold(
        inner, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY, 25, 15
    )
    ink_ratio = float(np.count_nonzero(thresh < 128)) / max(thresh.size, 1)
    return ink_ratio < 0.0025 and std_dev < 10.0


def auto_rotate_image(bgr: np.ndarray, allow_tesseract_osd: bool = True) -> Tuple[np.ndarray, int]:
    """
    Detect sideways/upside-down scans using Tesseract OSD when available,
    falling back to text-line aspect heuristic for 90-degree rotations.
    """
    if allow_tesseract_osd:
        status = check_tesseract_status()
        if status.get("available"):
            try:
                gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
                osd = pytesseract.image_to_osd(gray, output_type=pytesseract.Output.DICT)
                rotate_deg = int(osd.get("rotate", 0))
                conf = float(osd.get("orientation_conf", 0.0))
                if conf >= 2.0 and rotate_deg in (90, 180, 270):
                    if rotate_deg == 90:
                        return cv2.rotate(bgr, cv2.ROTATE_90_CLOCKWISE), 90
                    if rotate_deg == 180:
                        return cv2.rotate(bgr, cv2.ROTATE_180), 180
                    if rotate_deg == 270:
                        return cv2.rotate(bgr, cv2.ROTATE_90_COUNTERCLOCKWISE), 270
                return bgr, 0
            except Exception:
                pass

    # Lightweight projection-profile heuristic for 90° sideways text
    gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
    h, w = gray.shape
    scale = min(1.0, 900.0 / max(h, w))
    small = cv2.resize(gray, (max(1, int(w * scale)), max(1, int(h * scale))))
    edges = cv2.Canny(small, 50, 150)

    kernel_h = cv2.getStructuringElement(cv2.MORPH_RECT, (19, 3))
    kernel_v = cv2.getStructuringElement(cv2.MORPH_RECT, (3, 19))
    horiz = cv2.morphologyEx(edges, cv2.MORPH_CLOSE, kernel_h)
    vert = cv2.morphologyEx(edges, cv2.MORPH_CLOSE, kernel_v)

    h_var = float(np.var(np.sum(horiz, axis=1)))
    v_var = float(np.var(np.sum(vert, axis=0)))

    # Rotate only when vertical text-line variance decisively exceeds horizontal
    if v_var > h_var * 2.2 and w > h * 1.15:
        return cv2.rotate(bgr, cv2.ROTATE_90_CLOCKWISE), 90
    return bgr, 0


def deskew_image(bgr: np.ndarray) -> np.ndarray:
    """Straighten mildly tilted document scans (up to ±12 degrees)."""
    gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
    h, w = gray.shape
    scale = min(1.0, 1000.0 / max(h, w))
    small = cv2.resize(gray, (max(1, int(w * scale)), max(1, int(h * scale))))
    blur = cv2.GaussianBlur(small, (5, 5), 0)
    _, thresh = cv2.threshold(blur, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)

    # Connect letters into text lines
    kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (25, 5))
    dilated = cv2.dilate(thresh, kernel, iterations=1)
    contours, _ = cv2.findContours(dilated, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)

    angles: List[float] = []
    min_area = small.shape[0] * small.shape[1] * 0.002
    for cnt in contours:
        if cv2.contourArea(cnt) < min_area:
            continue
        rect = cv2.minAreaRect(cnt)
        rw, rh = rect[1]
        angle = rect[2]
        if rw < rh:
            angle = angle + 90.0
        if angle > 45.0:
            angle -= 90.0
        if angle < -45.0:
            angle += 90.0
        if -12.0 <= angle <= 12.0:
            angles.append(angle)

    if not angles:
        return bgr

    median_angle = float(np.median(angles))
    if abs(median_angle) < 0.4:
        return bgr

    center = (w // 2, h // 2)
    matrix = cv2.getRotationMatrix2D(center, median_angle, 1.0)
    rotated = cv2.warpAffine(
        bgr,
        matrix,
        (w, h),
        flags=cv2.INTER_CUBIC,
        borderMode=cv2.BORDER_CONSTANT,
        borderValue=(255, 255, 255),
    )
    return rotated


def remove_shadows_and_enhance(bgr: np.ndarray, color_mode: str = "bw") -> np.ndarray:
    """
    Shadow removal + sharpening + Court Standard B&W or Enhanced Color.
    """
    if color_mode == "bw":
        gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
        # Illumination background estimation via morphological closing + blur
        dilated = cv2.dilate(gray, np.ones((7, 7), np.uint8))
        bg = cv2.medianBlur(dilated, 31)
        bg = np.where(bg == 0, 1, bg)
        diff = 255 - cv2.absdiff(gray, bg)
        norm = cv2.normalize(diff, None, alpha=0, beta=255, norm_type=cv2.NORM_MINMAX, dtype=cv2.CV_8UC1)

        # Gentle unsharp mask for crisp legal typography
        gaussian = cv2.GaussianBlur(norm, (0, 0), 1.4)
        sharp = cv2.addWeighted(norm, 1.45, gaussian, -0.45, 0)

        # Adaptive threshold blended slightly with normalized grayscale so stamps remain readable
        adaptive = cv2.adaptiveThreshold(
            sharp, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY, 31, 14
        )
        blended = cv2.addWeighted(adaptive, 0.72, sharp, 0.28, 0)
        # Snap very light gray paper background to pure crisp white
        blended[blended > 218] = 255
        return cv2.cvtColor(blended, cv2.COLOR_GRAY2BGR)

    # Enhanced Color mode (preserves court stamps, blue ink signatures, revenue stamps)
    lab = cv2.cvtColor(bgr, cv2.COLOR_BGR2LAB)
    l_ch, a_ch, b_ch = cv2.split(lab)
    dilated = cv2.dilate(l_ch, np.ones((7, 7), np.uint8))
    bg = cv2.medianBlur(dilated, 31)
    bg = np.where(bg == 0, 1, bg)
    l_norm = np.clip((l_ch.astype(np.float32) / bg.astype(np.float32)) * 245.0, 0, 255).astype(np.uint8)

    clahe = cv2.createCLAHE(clipLimit=1.8, tileGridSize=(8, 8))
    l_clahe = clahe.apply(l_norm)
    merged = cv2.merge([l_clahe, a_ch, b_ch])
    enhanced = cv2.cvtColor(merged, cv2.COLOR_LAB2BGR)

    gaussian = cv2.GaussianBlur(enhanced, (0, 0), 1.2)
    sharp = cv2.addWeighted(enhanced, 1.35, gaussian, -0.35, 0)
    # Whiten near-white paper regions
    gray = cv2.cvtColor(sharp, cv2.COLOR_BGR2GRAY)
    mask = gray > 236
    sharp[mask] = (255, 255, 255)
    return sharp


def place_on_a4_with_margins(bgr: np.ndarray, preset: Dict[str, Any]) -> np.ndarray:
    """Fit the cleaned document inside an A4 canvas preserving binding margins."""
    dpi = int(preset["dpi"])
    canvas_w, canvas_h = a4_pixel_size(dpi)

    m_left = int(round(preset["margin_left_in"] * dpi))
    m_right = int(round(preset["margin_right_in"] * dpi))
    m_top = int(round(preset["margin_top_in"] * dpi))
    m_bottom = int(round(preset["margin_bottom_in"] * dpi))

    avail_w = max(100, canvas_w - m_left - m_right)
    avail_h = max(100, canvas_h - m_top - m_bottom)

    h, w = bgr.shape[:2]
    scale = min(avail_w / max(w, 1), avail_h / max(h, 1))
    new_w = max(1, int(round(w * scale)))
    new_h = max(1, int(round(h * scale)))

    interp = cv2.INTER_AREA if scale < 1.0 else cv2.INTER_CUBIC
    resized = cv2.resize(bgr, (new_w, new_h), interpolation=interp)

    canvas = np.full((canvas_h, canvas_w, 3), 255, dtype=np.uint8)
    x_offset = m_left + (avail_w - new_w) // 2
    y_offset = m_top + (avail_h - new_h) // 2
    canvas[y_offset:y_offset + new_h, x_offset:x_offset + new_w] = resized
    return canvas


def evaluate_page_quality(raw_bgr: np.ndarray) -> Tuple[float, float, float, bool, bool]:
    """Return (quality_score, contrast_score, sharpness_score, is_dim, is_blurry)."""
    gray = cv2.cvtColor(raw_bgr, cv2.COLOR_BGR2GRAY)
    mean_lum = float(np.mean(gray))
    std_lum = float(np.std(gray))
    lap_var = float(cv2.Laplacian(gray, cv2.CV_64F).var())

    contrast_score = min(100.0, (std_lum / 55.0) * 100.0)
    sharpness_score = min(100.0, (lap_var / 220.0) * 100.0)
    lum_penalty = 0.0
    if mean_lum < 110:
        lum_penalty = min(30.0, (110.0 - mean_lum) * 0.45)

    quality_score = max(10.0, min(100.0, 0.45 * contrast_score + 0.55 * sharpness_score - lum_penalty))
    is_dim = mean_lum < 120 or std_lum < 26
    is_blurry = lap_var < 65.0
    return round(quality_score, 1), round(contrast_score, 1), round(sharpness_score, 1), is_dim, is_blurry


def run_ocr_on_image(bgr: np.ndarray, status: Optional[Dict[str, Any]] = None) -> Tuple[str, str]:
    """
    Run optional dual Hindi+English OCR. Returns (text, notice).
    Gracefully skips if Tesseract or traineddata is missing.
    """
    st = status or check_tesseract_status()
    if not st.get("available"):
        return "", st.get("message", "Tesseract OCR not installed.")

    langs = st.get("langs", [])
    if "eng" in langs and "hin" in langs:
        lang_str = "eng+hin"
        notice = "OCR active (eng+hin)"
    elif "eng" in langs:
        lang_str = "eng"
        notice = "Hindi OCR data (hin) not found — using English (eng) only."
    elif "hin" in langs:
        lang_str = "hin"
        notice = "English OCR data (eng) not found — using Hindi (hin) only."
    else:
        return "", "No OCR language data (eng/hin) found. Skipping OCR."

    try:
        gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
        text = pytesseract.image_to_string(gray, lang=lang_str, config="--psm 6")
        return text.strip(), notice
    except Exception as exc:
        return "", f"OCR skipped on page ({exc.__class__.__name__})."


def apply_redactions(pil_img: Image.Image, redactions: List[Dict[str, float]]) -> Image.Image:
    """
    Permanently flatten black redaction boxes directly onto the pixel data.
    Coordinates are normalized [0.0..1.0] relative to page width/height.
    """
    if not redactions:
        return pil_img
    img = pil_img.copy()
    draw = ImageDraw.Draw(img)
    w, h = img.size
    for box in redactions:
        try:
            x = max(0.0, min(1.0, float(box.get("x", 0))))
            y = max(0.0, min(1.0, float(box.get("y", 0))))
            bw = max(0.0, min(1.0 - x, float(box.get("w", 0))))
            bh = max(0.0, min(1.0 - y, float(box.get("h", 0))))
            if bw <= 0.002 or bh <= 0.002:
                continue
            x0 = int(round(x * w))
            y0 = int(round(y * h))
            x1 = int(round((x + bw) * w))
            y1 = int(round((y + bh) * h))
            draw.rectangle([x0, y0, x1, y1], fill=(0, 0, 0))
        except Exception:
            continue
    return img


def stamp_page_number_and_annexure(
    pil_img: Image.Image,
    page_number: Optional[int],
    pagination_pos: str,
    annexure_label: str,
    dpi: int,
) -> Image.Image:
    """Stamp clean court pagination number and optional Annexure label on image pages."""
    img = pil_img.copy()
    draw = ImageDraw.Draw(img)
    w, h = img.size

    if annexure_label and annexure_label.strip():
        label = annexure_label.strip().upper()
        font_size = max(14, int(round(dpi * 0.13)))
        font = _load_font(font_size, bold=True)
        bbox = draw.textbbox((0, 0), label, font=font)
        tw = bbox[2] - bbox[0]
        th = bbox[3] - bbox[1]
        pad_x = max(8, int(dpi * 0.055))
        pad_y = max(4, int(dpi * 0.03))
        x1 = w - int(dpi * 0.38)
        x0 = x1 - tw - pad_x * 2
        y0 = int(dpi * 0.20)
        y1 = y0 + th + pad_y * 2
        draw.rectangle([x0, y0, x1, y1], fill=(255, 255, 255), outline=(15, 23, 42), width=max(1, dpi // 100))
        draw.text((x0 + pad_x, y0 + pad_y - bbox[1]), label, fill=(15, 23, 42), font=font)

    if page_number is not None:
        num_str = str(page_number)
        font_size = max(13, int(round(dpi * 0.12)))
        font = _load_font(font_size, bold=True)
        bbox = draw.textbbox((0, 0), num_str, font=font)
        tw = bbox[2] - bbox[0]
        th = bbox[3] - bbox[1]

        if pagination_pos == "bottom-center":
            tx = (w - tw) // 2
            ty = h - int(dpi * 0.42) - th
        else:
            # Top-right aligned to PDF x ≈ 530 pt, y ≈ 30 pt
            tx = int(round((530.0 / A4_WIDTH_PT) * w)) - (tw // 2)
            ty = int(round((30.0 / A4_HEIGHT_PT) * h)) - (th // 2)
            if annexure_label and annexure_label.strip():
                ty = max(ty, int(dpi * 0.56))

        draw.rectangle([tx - 5, ty - 2, tx + tw + 5, ty + th + 3], fill=(255, 255, 255))
        draw.text((tx, ty - bbox[1]), num_str, fill=(15, 23, 42), font=font)

    return img


def _wrap_text_fitz(text: str, max_width: float, fontsize: float, fontname: str = "tiro") -> List[str]:
    """Word-wrap text using PyMuPDF font metrics for crisp court tables."""
    words = str(text or "").split()
    if not words:
        return ["—"]
    lines: List[str] = []
    current = words[0]
    for word in words[1:]:
        candidate = f"{current} {word}"
        if fitz.get_text_length(candidate, fontname=fontname, fontsize=fontsize) <= max_width:
            current = candidate
        else:
            lines.append(current)
            current = word
    lines.append(current)
    return lines


def insert_vector_court_index_pages(
    doc: fitz.Document,
    index_rows: List[Dict[str, Any]],
    court_label: str,
    case_title: str = "",
) -> int:
    """
    Create crisp vector A4 Court Index page(s) in PyMuPDF using classic Indian Court
    Times-Roman typography and zero branding/watermarks.
    Returns number of index pages inserted at the beginning of doc.
    """
    margin_l = 52.0
    margin_r = 44.0
    table_w = A4_WIDTH_PT - margin_l - margin_r  # ~499 pt

    col_sr = margin_l
    col_part = margin_l + 44.0
    col_annex = margin_l + 344.0
    col_pg = margin_l + 422.0
    col_end = A4_WIDTH_PT - margin_r

    black = (0, 0, 0)
    dark_gray = (0.15, 0.15, 0.15)
    header_fill = (0.95, 0.95, 0.95)
    line_color = (0.1, 0.1, 0.1)

    def _draw_centered_text(page: fitz.Page, text: str, y_baseline: float, fontsize: float, fontname: str) -> None:
        tw = fitz.get_text_length(text, fontname=fontname, fontsize=fontsize)
        x = (A4_WIDTH_PT - tw) / 2.0
        page.insert_text((x, y_baseline), text, fontname=fontname, fontsize=fontsize, color=black)

    def _new_index_page(is_first: bool) -> Tuple[fitz.Page, float]:
        page = doc.new_page(width=A4_WIDTH_PT, height=A4_HEIGHT_PT)

        # Top header (y = 50–120)
        court_heading = f"BEFORE THE HON'BLE {court_label.upper()}" if not court_label.upper().startswith("BEFORE") else court_label.upper()
        if case_title and case_title.strip() and case_title.strip().upper() != "BEFORE THE HON'BLE COURT":
            _draw_centered_text(page, court_heading, 58.0, 14.0, "tibo")
            _draw_centered_text(page, case_title.strip().upper(), 79.0, 12.0, "tiro")
            index_y = 108.0 if is_first else 102.0
        else:
            _draw_centered_text(page, court_heading, 62.0, 14.0, "tibo")
            index_y = 98.0

        index_text = "INDEX" if is_first else "INDEX (CONTD.)"
        _draw_centered_text(page, index_text, index_y, 14.0, "tibo")
        # Underline directly beneath INDEX
        idx_w = fitz.get_text_length(index_text, fontname="tibo", fontsize=14.0)
        ux0 = (A4_WIDTH_PT - idx_w) / 2.0
        page.draw_line((ux0, index_y + 3.0), (ux0 + idx_w, index_y + 3.0), color=black, width=1.1)

        # Double rule separator
        rule_y = 126.0
        page.draw_line((col_sr, rule_y), (col_end, rule_y), color=black, width=1.2)
        page.draw_line((col_sr, rule_y + 3.0), (col_end, rule_y + 3.0), color=black, width=0.6)

        # Table header starting at y = 150
        y_top = 150.0
        hdr_h = 28.0
        page.draw_rect(fitz.Rect(col_sr, y_top, col_end, y_top + hdr_h), color=line_color, fill=header_fill, width=0.8)
        for cx in (col_part, col_annex, col_pg):
            page.draw_line((cx, y_top), (cx, y_top + hdr_h), color=line_color, width=0.7)

        hy = y_top + 18.0
        page.insert_text((col_sr + 7, hy), "S.No.", fontname="tibo", fontsize=11.5, color=black)
        page.insert_text((col_part + 8, hy), "PARTICULARS / DESCRIPTION", fontname="tibo", fontsize=11.5, color=black)
        page.insert_text((col_annex + 8, hy), "ANNEX.", fontname="tibo", fontsize=11.5, color=black)
        page.insert_text((col_pg + 8, hy), "PAGE NO.", fontname="tibo", fontsize=11.5, color=black)

        return page, y_top + hdr_h

    def _draw_footer(page: fitz.Page) -> None:
        footer_y = 742.0
        page.draw_line((col_sr, 718.0), (col_end, 718.0), color=(0.75, 0.75, 0.75), width=0.5)
        page.insert_text((col_sr, footer_y), "Date: ____________________", fontname="tiro", fontsize=11.0, color=dark_gray)
        sig_label = "Advocate for Petitioner / Applicant"
        sig_w = fitz.get_text_length(sig_label, fontname="tiro", fontsize=11.0)
        page.insert_text((col_end - sig_w, footer_y), sig_label, fontname="tiro", fontsize=11.0, color=black)

    rows = index_rows or [{"title": "Filing Document", "annexure": "—", "page_range": "1"}]
    pages_created = 1
    page, cur_y = _new_index_page(is_first=True)
    max_table_y = 700.0
    line_height = 15.0

    for idx, row in enumerate(rows, start=1):
        desc = str(row.get("title") or f"Document {idx}").strip()
        annex = str(row.get("annexure") or "—").strip() or "—"
        pg_range = str(row.get("page_range") or "").strip()

        wrapped = _wrap_text_fitz(desc, (col_annex - col_part) - 16.0, fontsize=12.0, fontname="tiro")
        row_h = max(28.0, len(wrapped) * line_height + 12.0)

        if cur_y + row_h > max_table_y:
            _draw_footer(page)
            page, cur_y = _new_index_page(is_first=False)
            pages_created += 1

        page.draw_rect(fitz.Rect(col_sr, cur_y, col_end, cur_y + row_h), color=line_color, width=0.6)
        for cx in (col_part, col_annex, col_pg):
            page.draw_line((cx, cur_y), (cx, cur_y + row_h), color=line_color, width=0.5)

        text_y = cur_y + 6.0
        insert_rich_text(page, fitz.Rect(col_sr + 6, text_y, col_part - 4, cur_y + row_h - 4), f"{idx}.", fontsize=11.5)
        insert_rich_text(page, fitz.Rect(col_part + 6, text_y, col_annex - 6, cur_y + row_h - 4), desc, fontsize=11.5)
        insert_rich_text(page, fitz.Rect(col_annex + 6, text_y, col_pg - 4, cur_y + row_h - 4), annex[:12], fontsize=11.0)
        insert_rich_text(page, fitz.Rect(col_pg + 6, text_y, col_end - 4, cur_y + row_h - 4), pg_range[:12], fontsize=11.5)

        cur_y += row_h

    _draw_footer(page)
    return pages_created


def _apply_vector_redactions(page: fitz.Page, redactions: List[Dict[str, float]]) -> None:
    """Apply true permanent redaction rectangles directly on a vector PDF page."""
    if not redactions:
        return
    rect = page.rect
    w, h = rect.width, rect.height
    added = False
    for box in redactions:
        try:
            x = max(0.0, min(1.0, float(box.get("x", 0))))
            y = max(0.0, min(1.0, float(box.get("y", 0))))
            bw = max(0.0, min(1.0 - x, float(box.get("w", 0))))
            bh = max(0.0, min(1.0 - y, float(box.get("h", 0))))
            if bw <= 0.002 or bh <= 0.002:
                continue
            r = fitz.Rect(x * w, y * h, (x + bw) * w, (y + bh) * h)
            page.add_redact_annot(r, fill=(0, 0, 0))
            added = True
        except Exception:
            continue
    if added:
        page.apply_redactions(images=fitz.PDF_REDACT_IMAGE_REMOVE)


def _stamp_vector_page_number_and_annexure(
    page: fitz.Page,
    page_number: Optional[int],
    pagination_pos: str,
    annexure_label: str,
) -> None:
    """Stamp crisp vector page number & annexure badge directly onto a native PDF page."""
    pw = page.rect.width
    ph = page.rect.height

    if annexure_label and annexure_label.strip():
        label = annexure_label.strip().upper()
        tw = fitz.get_text_length(label, fontname="tibo", fontsize=10.5)
        pad_x, pad_y = 6.0, 3.0
        x1 = pw - 32.0
        x0 = x1 - tw - pad_x * 2
        y0 = 14.0
        y1 = y0 + 14.0 + pad_y * 2
        page.draw_rect(fitz.Rect(x0, y0, x1, y1), color=(0, 0, 0), fill=(1, 1, 1), width=0.8)
        page.insert_text((x0 + pad_x, y0 + 12.5), label, fontname="tibo", fontsize=10.5, color=(0, 0, 0))

    if page_number is not None:
        num_str = str(page_number)
        if pagination_pos == "bottom-center":
            tw = fitz.get_text_length(num_str, fontname="tibo", fontsize=10.5)
            tx = (pw - tw) / 2.0
            ty = ph - 18.0
        else:
            # Explicit Top-Right coordinates requested: x = 530, y = 30 (scaled proportionally if non-A4)
            tx = min(pw - 24.0, (530.0 / A4_WIDTH_PT) * pw)
            ty = 30.0 if not (annexure_label and annexure_label.strip()) else 48.0
        page.draw_rect(fitz.Rect(tx - 4, ty - 11, tx + fitz.get_text_length(num_str, fontname="tibo", fontsize=10.5) + 4, ty + 3), color=None, fill=(1, 1, 1))
        page.insert_text((tx, ty), num_str, fontname="tibo", fontsize=10.5, color=(0, 0, 0))


def assemble_mixed_court_pdf_or_zip(
    ordered_pages: List[ProcessedPage],
    out_dir: str,
    max_mb: float,
    bookmarks: List[Tuple[int, str, int]],
    color_mode: str = "bw",
    enable_pagination: bool = False,
    pagination_pos: str = "top-right",
    skip_index_pagination: bool = True,
    index_page_id: Optional[str] = None,
    generate_auto_index: bool = False,
    auto_index_rows: Optional[List[Dict[str, Any]]] = None,
    court_label: str = "DISTRICT COURT",
    case_title: str = "",
    annexure_stamps: Optional[Dict[str, str]] = None,
    redactions_map: Optional[Dict[str, List[Dict[str, float]]]] = None,
    enable_ocr: bool = False,
    dpi: int = 150,
    base_name: str = "eMunshi_Court_Filing",
) -> Tuple[str, str, Dict[str, Any]]:
    """
    Assemble final court PDF preserving native digital PDF pages 100% LOSSLESS (vector,
    1:1 original scale, original fonts & KB size) while encoding scanned/image pages cleanly.
    Auto-splits into Volume_1.pdf, Volume_2.pdf (ZIP) only if output exceeds court max_mb.
    """
    annex_map = annexure_stamps or {}
    redact_map = redactions_map or {}
    max_bytes = int(max_mb * 1024 * 1024)

    def _build_doc(
        pages_subset: List[ProcessedPage],
        jpeg_quality: int,
        include_index: bool,
        subset_bookmarks: List[Tuple[int, str, int]],
        start_page_num: int,
    ) -> bytes:
        doc = fitz.open()
        src_cache: Dict[str, fitz.Document] = {}
        try:
            index_pages_count = 0
            if include_index:
                index_pages_count = insert_vector_court_index_pages(
                    doc=doc,
                    index_rows=auto_index_rows or [],
                    court_label=court_label,
                    case_title=case_title,
                )

            running_pg = start_page_num
            for p in pages_subset:
                is_idx_pg = bool(skip_index_pagination and index_page_id and p.page_id == index_page_id)
                stamp_num: Optional[int] = None
                if enable_pagination and not is_idx_pg:
                    stamp_num = running_pg
                    running_pg += 1
                annex_lbl = annex_map.get(p.page_id, "")
                page_redactions = redact_map.get(p.page_id, [])

                if p.is_digital_pdf and p.source_pdf_path and os.path.exists(p.source_pdf_path):
                    # 100% LOSSLESS 1:1 VECTOR INSERTION — NO RASTERIZATION, NO RESCALING
                    if p.source_pdf_path not in src_cache:
                        src_cache[p.source_pdf_path] = fitz.open(p.source_pdf_path)
                    src_doc = src_cache[p.source_pdf_path]
                    doc.insert_pdf(
                        src_doc,
                        from_page=p.source_pdf_index,
                        to_page=p.source_pdf_index,
                    )
                    inserted_page = doc[-1]
                    if page_redactions:
                        _apply_vector_redactions(inserted_page, page_redactions)
                    if stamp_num is not None or annex_lbl:
                        _stamp_vector_page_number_and_annexure(
                            page=inserted_page,
                            page_number=stamp_num,
                            pagination_pos=pagination_pos,
                            annexure_label=annex_lbl,
                        )
                else:
                    # Scanned/camera image page -> clean A4 JPEG + optional redactions/stamps/OCR
                    with Image.open(p.image_path) as im:
                        pil_img = im.convert("RGB")
                    if page_redactions:
                        pil_img = apply_redactions(pil_img, page_redactions)
                    if stamp_num is not None or annex_lbl:
                        pil_img = stamp_page_number_and_annexure(
                            pil_img=pil_img,
                            page_number=stamp_num,
                            pagination_pos=pagination_pos,
                            annexure_label=annex_lbl,
                            dpi=dpi,
                        )

                    buf = io.BytesIO()
                    save_img = pil_img.convert("L") if color_mode == "bw" else pil_img.convert("RGB")
                    save_img.save(buf, format="JPEG", quality=jpeg_quality, optimize=True)
                    img_bytes = buf.getvalue()

                    new_pg = doc.new_page(width=A4_WIDTH_PT, height=A4_HEIGHT_PT)
                    new_pg.insert_image(fitz.Rect(0, 0, A4_WIDTH_PT, A4_HEIGHT_PT), stream=img_bytes)

                    if enable_ocr and p.ocr_text and p.ocr_text.strip():
                        new_pg.insert_textbox(
                            fitz.Rect(36, 36, A4_WIDTH_PT - 36, A4_HEIGHT_PT - 36),
                            p.ocr_text.strip(),
                            fontsize=8,
                            render_mode=3,
                            color=(0, 0, 0),
                        )

            # Attach clean PDF Bookmarks (TOC) with zero app metadata/watermark
            valid_toc: List[List[Any]] = []
            max_pg = len(doc)
            if include_index and index_pages_count > 0:
                valid_toc.append([1, "Index", 1])
            for lvl, title, pg_num in subset_bookmarks:
                adjusted = int(pg_num) + index_pages_count
                if title and 1 <= adjusted <= max_pg:
                    valid_toc.append([max(1, int(lvl)), str(title).strip(), adjusted])
            if valid_toc:
                doc.set_toc(valid_toc)

            doc.set_metadata({"title": "", "author": "", "subject": "", "creator": "", "producer": ""})
            return doc.tobytes(garbage=4, deflate=True)
        finally:
            for sd in src_cache.values():
                try:
                    sd.close()
                except Exception:
                    pass
            doc.close()

    # Check if all pages are lossless digital PDFs -> never downcompress
    has_scanned = any(not p.is_digital_pdf for p in ordered_pages)
    qualities = (82, 70, 58, 46, 36) if has_scanned else (85,)
    chosen_bytes = b""
    chosen_quality = 85

    for q in qualities:
        pdf_bytes = _build_doc(
            pages_subset=ordered_pages,
            jpeg_quality=q,
            include_index=generate_auto_index,
            subset_bookmarks=bookmarks,
            start_page_num=1,
        )
        chosen_bytes = pdf_bytes
        chosen_quality = q
        if len(pdf_bytes) <= max_bytes:
            out_path = os.path.join(out_dir, f"{base_name}.pdf")
            with open(out_path, "wb") as f:
                f.write(pdf_bytes)
            return (
                out_path,
                "application/pdf",
                {
                    "is_zip": False,
                    "volumes": 1,
                    "jpeg_quality": chosen_quality,
                    "size_mb": round(len(pdf_bytes) / (1024 * 1024), 2),
                },
            )

    # Exceeds max_mb -> split into Volume_1.pdf, Volume_2.pdf, ... delivered as ZIP
    vol_paths: List[str] = []
    start = 0
    vol_num = 1
    total = len(ordered_pages)

    while start < total:
        avg_bytes = max(1.0, len(chosen_bytes) / max(1, total))
        est_pages = max(1, int((max_bytes * 0.88) / avg_bytes))
        end = min(total, start + est_pages)

        while end > start + 1:
            sub_bm = [(lvl, title, pg - start) for (lvl, title, pg) in bookmarks if start + 1 <= pg <= end]
            sub_bytes = _build_doc(
                pages_subset=ordered_pages[start:end],
                jpeg_quality=50,
                include_index=(generate_auto_index and vol_num == 1),
                subset_bookmarks=sub_bm,
                start_page_num=start + 1,
            )
            if len(sub_bytes) <= max_bytes:
                break
            end = max(start + 1, end - max(1, (end - start) // 4))
        else:
            sub_bm = [(lvl, title, pg - start) for (lvl, title, pg) in bookmarks if start + 1 <= pg <= end]
            sub_bytes = _build_doc(
                pages_subset=ordered_pages[start:end],
                jpeg_quality=35,
                include_index=(generate_auto_index and vol_num == 1),
                subset_bookmarks=sub_bm,
                start_page_num=start + 1,
            )

        vol_path = os.path.join(out_dir, f"Volume_{vol_num}.pdf")
        with open(vol_path, "wb") as f:
            f.write(sub_bytes)
        vol_paths.append(vol_path)
        start = end
        vol_num += 1

    zip_path = os.path.join(out_dir, f"{base_name}_Volumes.zip")
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for vp in vol_paths:
            zf.write(vp, arcname=os.path.basename(vp))

    total_mb = round(os.path.getsize(zip_path) / (1024 * 1024), 2)
    return (
        zip_path,
        "application/zip",
        {
            "is_zip": True,
            "volumes": len(vol_paths),
            "jpeg_quality": 50,
            "size_mb": total_mb,
        },
    )


def export_typed_copy_docx(
    sections: List[Dict[str, Any]],
    out_path: str,
    court_label: str,
) -> str:
    """Create a clean True Typed Copy .docx file using python-docx."""
    if not HAS_DOCX:
        raise RuntimeError("python-docx is not installed.")

    doc = Document()
    for section in doc.sections:
        section.top_margin = Inches(0.85)
        section.bottom_margin = Inches(0.85)
        section.left_margin = Inches(1.0)
        section.right_margin = Inches(0.75)

    heading = doc.add_paragraph()
    heading.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r_court = heading.add_run(court_label.upper())
    r_court.bold = True
    r_court.font.name = "Georgia"
    r_court.font.size = Pt(13)
    r_court.font.color.rgb = RGBColor(15, 23, 42)

    sub = doc.add_paragraph()
    sub.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r_sub = sub.add_run("TRUE TYPED COPY (FOR E-FILING)")
    r_sub.bold = True
    r_sub.font.name = "Georgia"
    r_sub.font.size = Pt(11)
    r_sub.font.color.rgb = RGBColor(30, 41, 59)

    note = doc.add_paragraph()
    note.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r_note = note.add_run("Generated by eMunshi — Please proofread against original scanned pages before filing.")
    r_note.italic = True
    r_note.font.size = Pt(9)
    r_note.font.color.rgb = RGBColor(100, 116, 139)

    doc.add_paragraph("")

    for idx, sec in enumerate(sections, start=1):
        pg_label = sec.get("label") or f"Page {sec.get('page_number', idx)}"
        p_title = doc.add_paragraph()
        r_t = p_title.add_run(f"— {pg_label} —")
        r_t.bold = True
        r_t.font.name = "Georgia"
        r_t.font.size = Pt(11)
        r_t.font.color.rgb = RGBColor(15, 23, 42)

        text = str(sec.get("text") or "").strip() or "[No readable text extracted for this page.]"
        for para_text in text.splitlines():
            p = doc.add_paragraph()
            p.paragraph_format.space_after = Pt(6)
            p.paragraph_format.line_spacing = 1.25
            r = p.add_run(para_text)
            r.font.name = "Georgia"
            r.font.size = Pt(11)

        if idx < len(sections):
            doc.add_page_break()

    doc.save(out_path)
    return out_path


def safe_rmtree(path: Optional[str]) -> None:
    """Permanently delete a temporary directory without raising if already gone."""
    if not path:
        return
    try:
        if os.path.exists(path):
            shutil.rmtree(path, ignore_errors=True)
    except Exception:
        pass
