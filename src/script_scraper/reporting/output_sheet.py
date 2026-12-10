from __future__ import annotations

import os
from typing import Iterable, List

from openpyxl import Workbook

from script_scraper.models import BookDownloadTask

OUTPUT_COLUMNS = [
    "Series Name",
    "Book Number",
    "Book Title",
    "Author",
    "Download Source",
    "Source Format",
    "Used OCR",
    "Detected Language",
    "Translated To English",
    "Message",
    "Local DOCX Path",
    "Google Drive Link",
    "Status",
    "Error",
]


def _book_row(series_name: str, book: BookDownloadTask) -> List:
    return [
        series_name,
        book.number,
        book.title,
        book.author or "",
        book.download_source or "",
        book.source_format or "",
        "Yes" if book.used_ocr else "No",
        book.detected_language or "",
        "Yes" if book.translated else "No",
        book.message or "",
        book.docx_path or "",
        book.drive_link or "",
        book.status,
        book.error_message or "",
    ]


def write_output_sheet(
    output_path: str | os.PathLike[str],
    rows: Iterable[tuple[str, BookDownloadTask]],
) -> str:
    os.makedirs(os.path.dirname(output_path) or ".", exist_ok=True)

    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Output"
    sheet.append(OUTPUT_COLUMNS)

    for series_name, book in rows:
        sheet.append(_book_row(series_name, book))

    workbook.save(output_path)
    return str(output_path)
