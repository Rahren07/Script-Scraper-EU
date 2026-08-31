"""OCR helpers for scanned PDFs.

Backends (in order):
1. Tesseract (free, local) — if installed
2. Apple Vision via ocrmac (macOS built-in) — no brew required
"""

from __future__ import annotations

import os
import shutil
from typing import List, Optional, Tuple

import fitz

MIN_CHARS_PER_PAGE = 80
MAX_OCR_PAGES = 400
OCR_RENDER_SCALE = 2.0

_EXTRA_TESSERACT_PATHS = (
    "/opt/homebrew/bin/tesseract",
    "/usr/local/bin/tesseract",
    os.path.expanduser("~/homebrew/bin/tesseract"),
    # Project-local micromamba env (see docs/ocr_setup.md)
    os.path.join(
        os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
        ".tools",
        "ocr-env",
        "bin",
        "tesseract",
    ),
)


def find_tesseract_binary() -> Optional[str]:
    path = shutil.which("tesseract")
    if path:
        return path
    for candidate in _EXTRA_TESSERACT_PATHS:
        if os.path.isfile(candidate) and os.access(candidate, os.X_OK):
            return candidate
    return None


def _ocrmac_available() -> bool:
    try:
        from ocrmac import ocrmac  # noqa: F401

        return True
    except Exception:
        return False


def ocr_backend_status() -> Tuple[str, str]:
    """
    Returns (backend_name, detail).
    backend_name is one of: tesseract | ocrmac | none
    """
    tess = find_tesseract_binary()
    if tess:
        return "tesseract", tess
    if _ocrmac_available():
        return "ocrmac", "Apple Vision (ocrmac)"
    return "none", (
        "No OCR backend available. Install Tesseract (`brew install tesseract`) "
        "or `pip install ocrmac` (macOS Apple Vision)."
    )


def tesseract_status() -> Tuple[bool, str]:
    """Backward-compatible helper used by older call sites. """
    backend, detail = ocr_backend_status()
    if backend == "none":
        return False, detail
    return True, detail


def pdf_text_density(pdf_path: str, sample_pages: int = 5) -> float:
    document = fitz.open(pdf_path)
    try:
        if document.page_count == 0:
            return 0.0
        pages_to_check = min(document.page_count, sample_pages)
        total_chars = 0
        for page_index in range(pages_to_check):
            total_chars += len(document.load_page(page_index).get_text("text").strip())
        return total_chars / pages_to_check
    finally:
        document.close()


def is_scanned_pdf(pdf_path: str) -> bool:
    return pdf_text_density(pdf_path) < MIN_CHARS_PER_PAGE


def _ocr_image_tesseract(image, languages: Optional[str]) -> str:
    import pytesseract

    binary = find_tesseract_binary()
    if not binary:
        raise RuntimeError("Tesseract binary not found.")
    pytesseract.pytesseract.tesseract_cmd = binary
    return pytesseract.image_to_string(image, lang=languages or "eng")


def _ocr_image_ocrmac(image) -> str:
    from ocrmac import ocrmac

    # ocrmac accepts a PIL image; returns [(text, confidence, bbox), ...]
    annotations = ocrmac.OCR(image, recognition_level="accurate").recognize()
    lines = []
    for item in annotations or []:
        if not item:
            continue
        text = item[0] if isinstance(item, (list, tuple)) else str(item)
        cleaned = (text or "").strip()
        if cleaned:
            lines.append(cleaned)
    return "\n".join(lines)


def ocr_pdf_to_paragraphs(
    pdf_path: str,
    max_pages: int = MAX_OCR_PAGES,
    languages: Optional[str] = None,
) -> List[str]:
    """
    OCR a scanned PDF into plain-text paragraphs.
    Prefers Tesseract; falls back to Apple Vision (ocrmac) on macOS.
    """
    backend, detail = ocr_backend_status()
    if backend == "none":
        raise RuntimeError(
            f"Scanned PDF detected but {detail} "
            "Cannot OCR without an OCR backend."
        )

    from PIL import Image

    document = fitz.open(pdf_path)
    paragraphs: List[str] = []
    try:
        page_limit = min(document.page_count, max_pages)
        print(
            f"[OCR] Starting OCR via {backend} on {page_limit} page(s) "
            f"(detail={detail}, scale={OCR_RENDER_SCALE}x)"
        )
        for page_index in range(page_limit):
            page = document.load_page(page_index)
            pix = page.get_pixmap(matrix=fitz.Matrix(OCR_RENDER_SCALE, OCR_RENDER_SCALE))
            image = Image.frombytes("RGB", [pix.width, pix.height], pix.samples)

            if backend == "tesseract":
                text = _ocr_image_tesseract(image, languages)
            else:
                text = _ocr_image_ocrmac(image)

            for line in text.splitlines():
                cleaned = line.strip()
                if cleaned:
                    paragraphs.append(cleaned)
            print(f"[OCR] Processed page {page_index + 1}/{page_limit}")
    finally:
        document.close()

    if not paragraphs:
        raise ValueError("OCR completed but extracted no text.")
    return paragraphs
