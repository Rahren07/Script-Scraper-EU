from __future__ import annotations

import os
import shutil
from typing import List, Optional, Tuple

from bs4 import BeautifulSoup
from docx import Document
from ebooklib import epub, ITEM_DOCUMENT
from pdf2docx import Converter

from script_scraper.models import BookDownloadTask
from script_scraper.conversion.language_utils import detect_language, is_english, translate_paragraphs
from script_scraper.conversion.ocr_utils import is_scanned_pdf, ocr_pdf_to_paragraphs


def _docx_path_for(source_path: str) -> str:
    base, _ = os.path.splitext(source_path)
    return f"{base}.docx"


def _write_paragraphs_to_docx(paragraphs: List[str], docx_path: str) -> str:
    document = Document()
    for paragraph in paragraphs:
        document.add_paragraph(paragraph)
    document.save(docx_path)
    return docx_path


def _read_docx_paragraphs(docx_path: str) -> List[str]:
    document = Document(docx_path)
    return [paragraph.text for paragraph in document.paragraphs]


def _extract_epub_text(epub_path: str) -> List[str]:
    book = epub.read_epub(epub_path)
    paragraphs: List[str] = []

    for item in book.get_items():
        if item.get_type() != ITEM_DOCUMENT:
            continue
        soup = BeautifulSoup(item.get_content(), "html.parser")
        for node in soup.find_all(["h1", "h2", "h3", "h4", "p", "li"]):
            text = node.get_text(" ", strip=True)
            if text:
                paragraphs.append(text)

        if not paragraphs:
            fallback = soup.get_text("\n", strip=True)
            if fallback:
                paragraphs.extend(line.strip() for line in fallback.splitlines() if line.strip())

    return paragraphs


def _extract_pdf_text_paragraphs(pdf_path: str) -> List[str]:
    import pymupdf as fitz

    document = fitz.open(pdf_path)
    paragraphs: List[str] = []
    try:
        for page_index in range(document.page_count):
            text = document.load_page(page_index).get_text("text")
            for line in text.splitlines():
                cleaned = line.strip()
                if cleaned:
                    paragraphs.append(cleaned)
    finally:
        document.close()
    return paragraphs


def convert_pdf_to_docx(pdf_path: str) -> Tuple[str, bool]:
    """
    Convert PDF to DOCX. Returns (docx_path, used_ocr).

    Order:
    1. If scanned (low text density) → Tesseract OCR
    2. Else pdf2docx
    3. Else PyMuPDF text extract
    4. Else OCR as last resort (image-heavy / failed text path)
    """
    if not os.path.exists(pdf_path):
        raise FileNotFoundError(f"PDF file not found: {pdf_path}")

    docx_path = _docx_path_for(pdf_path)
    basename = os.path.basename(pdf_path)

    if is_scanned_pdf(pdf_path):
        print(f"[CONVERT] Scanned PDF detected for {basename}; using OCR.")
        paragraphs = ocr_pdf_to_paragraphs(pdf_path)
        _write_paragraphs_to_docx(paragraphs, docx_path)
        return docx_path, True

    try:
        converter = Converter(pdf_path)
        converter.convert(docx_path, start=0, end=None)
        converter.close()
        if os.path.exists(docx_path) and os.path.getsize(docx_path) > 0:
            # Guard against "successful" empty conversions of image-only PDFs.
            if any(p.strip() for p in _read_docx_paragraphs(docx_path)):
                return docx_path, False
            print(f"[CONVERT] pdf2docx produced empty text for {basename}; falling back.")
    except Exception as exc:
        print(f"[CONVERT] pdf2docx failed ({exc}); trying text extraction fallback.")

    paragraphs = _extract_pdf_text_paragraphs(pdf_path)
    if paragraphs:
        _write_paragraphs_to_docx(paragraphs, docx_path)
        return docx_path, False

    print(f"[CONVERT] No extractable text in {basename}; attempting OCR fallback.")
    paragraphs = ocr_pdf_to_paragraphs(pdf_path)
    _write_paragraphs_to_docx(paragraphs, docx_path)
    return docx_path, True


def convert_epub_to_docx(epub_path: str) -> str:
    if not os.path.exists(epub_path):
        raise FileNotFoundError(f"EPUB file not found: {epub_path}")

    paragraphs = _extract_epub_text(epub_path)
    if not paragraphs:
        raise ValueError("EPUB contains no extractable text")

    docx_path = _docx_path_for(epub_path)
    _write_paragraphs_to_docx(paragraphs, docx_path)
    return docx_path


def repair_partial_translation(
    docx_path: str,
    source_language: Optional[str] = None,
) -> Tuple[int, str]:
    """
    Re-translate leftover native-language paragraphs in an already
    partially translated DOCX (e.g. short dialogue that was skipped).

    Returns (fixed_count, language_used).
    """
    from script_scraper.conversion.language_utils import (
        _looks_non_english,
        translate_to_english,
        _batch_translate_short,
        SHORT_PARAGRAPH_CHARS,
    )

    paragraphs = _read_docx_paragraphs(docx_path)
    combined = "\n".join(p for p in paragraphs if p.strip())
    language = source_language or detect_language(combined)
    if language in ("en", "unknown"):
        # Mixed docs often detect as English; fall back to French cues.
        language = "fr" if any(
            _looks_non_english(p, "fr") for p in paragraphs if p.strip()
        ) else language
    if language in ("en", "unknown"):
        return 0, language

    residual = [
        i for i, text in enumerate(paragraphs)
        if text.strip() and _looks_non_english(text, language)
    ]
    if not residual:
        return 0, language

    print(f"[TRANSLATE] Repairing {len(residual)} leftover native paragraphs...")
    updated = list(paragraphs)
    fixed = 0
    short_indices = [i for i in residual if len(updated[i]) <= SHORT_PARAGRAPH_CHARS]
    long_indices = [i for i in residual if len(updated[i]) > SHORT_PARAGRAPH_CHARS]

    if short_indices:
        updated, short_ok = _batch_translate_short(updated, short_indices, language)
        fixed += short_ok

    for idx in long_indices:
        try:
            new_text, did = translate_to_english(updated[idx], source_language=language)
            if did:
                updated[idx] = new_text
                fixed += 1
        except Exception:
            pass

    if fixed:
        _write_paragraphs_to_docx(updated, docx_path)
    return fixed, language


def apply_translation_to_docx(docx_path: str) -> Tuple[str, bool, bool, Optional[str]]:
    """
    Detect language in DOCX and translate to English when needed.

    Returns (language_code, translated, english_already, message).
    On failure, restores the native-language DOCX and message is
    "translation not available".
    """
    paragraphs = _read_docx_paragraphs(docx_path)
    combined = "\n".join(paragraphs)
    language = detect_language(combined)
    if is_english(combined):
        # Still try a residual repair in case of mixed leftover native text.
        fixed, lang = repair_partial_translation(docx_path, source_language=None)
        if fixed:
            return lang, True, False, ""
        return language, False, True, ""

    backup_path = f"{docx_path}.native.bak"
    shutil.copy2(docx_path, backup_path)

    try:
        translated_paragraphs, detected_language, changed, available = translate_paragraphs(
            paragraphs
        )
        if not available:
            shutil.copy2(backup_path, docx_path)
            print("[CONVERT] Translation not available; kept native-language DOCX.")
            return detected_language, False, False, "translation not available"

        if changed:
            _write_paragraphs_to_docx(translated_paragraphs, docx_path)
        return detected_language, changed, False, ""
    except Exception as exc:
        shutil.copy2(backup_path, docx_path)
        print(f"[CONVERT] Translation failed ({exc}); kept native-language DOCX.")
        return language, False, False, "translation not available"
    finally:
        try:
            os.remove(backup_path)
        except OSError:
            pass


def convert_to_docx(source_path: str) -> Tuple[str, bool]:
    extension = os.path.splitext(source_path)[1].lower()
    if extension == ".pdf":
        docx_path, used_ocr = convert_pdf_to_docx(source_path)
        return docx_path, used_ocr
    if extension == ".epub":
        return convert_epub_to_docx(source_path), False
    raise ValueError(f"Unsupported source format '{extension}'. Expected .pdf or .epub.")


def process_book_conversions(
    books: List[BookDownloadTask],
    translate: bool = True,
) -> None:
    for book in books:
        if book.status != "downloaded" or not book.source_path:
            continue

        source_label = book.source_format or os.path.splitext(book.source_path)[1].lstrip(".")
        print(f"[CONVERT] [{book.title}] Converting {source_label.upper()} to DOCX...")
        try:
            docx_path, used_ocr = convert_to_docx(book.source_path)
            book.used_ocr = used_ocr

            if not os.path.exists(docx_path) or os.path.getsize(docx_path) == 0:
                book.status = "conversion_failed"
                book.error_message = "Conversion failed silently (DOCX missing or empty)."
                print(f"[CONVERT] [{book.title}] Conversion failed: empty DOCX output.")
                continue

            if translate:
                print(f"[CONVERT] [{book.title}] Checking language...")
                language, translated, _, message = apply_translation_to_docx(docx_path)
                book.detected_language = language
                book.translated = translated
                book.message = message or ""
                if message == "translation not available":
                    print(
                        f"[CONVERT] [{book.title}] Translation not available; "
                        f"saved native-language DOCX ({language})."
                    )
                elif translated:
                    print(f"[CONVERT] [{book.title}] Translated from {language} to English.")
                else:
                    print(f"[CONVERT] [{book.title}] Already English ({language}).")
            else:
                book.detected_language = detect_language("\n".join(_read_docx_paragraphs(docx_path)))
                book.translated = False
                book.message = ""

            book.docx_path = docx_path
            book.status = "converted"
            try:
                os.remove(book.source_path)
                print(f"[CONVERT] [{book.title}] Deleted source {source_label.upper()}.")
            except OSError as exc:
                print(f"[CONVERT] [{book.title}] Could not delete source file: {exc}")
            print(f"[CONVERT] [{book.title}] Conversion successful: {docx_path}")
        except Exception as exc:
            book.status = "conversion_failed"
            book.error_message = f"Conversion failed: {exc}"
            print(f"[CONVERT] [{book.title}] Conversion failed: {exc}. Source kept.")
