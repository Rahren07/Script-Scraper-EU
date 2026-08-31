import argparse
import os
import sys
from collections import defaultdict
from typing import Dict, List, Optional, Tuple

import openpyxl

from backend.models.book_task import BookDownloadTask
from backend.scrapers.goodreads_series import get_primary_books_from_goodreads
from backend.scrapers.download_orchestrator import process_book_downloads
from backend.utils.output_sheet import write_output_sheet

DEFAULT_EXCEL = "/Users/rahulmishra/Downloads/POC input sheet script-scraper.xlsx"
DEFAULT_SHEET = "Sheet1"
DEFAULT_DOWNLOADS = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    "downloads",
)
DEFAULT_OUTPUT = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    "output",
    "script_scraper_output.xlsx",
)

SERIES_NAME_HEADERS = ("Series Name", "Name of Series", "Series", "Group Name", "Batch Name")
GOODREADS_URL_HEADERS = ("Goodreads URL", "GoodReads series link", "Goodreads Series URL")
BOOK_NAME_HEADERS = ("Book Name", "Book-Name", "Book Title", "Title")
AUTHOR_NAME_HEADERS = ("Author Name", "Author-Name", "Author", "Author Name ")
BOOK_NUMBER_HEADERS = ("Book Number", "Number", "#", "Book #")


def sanitize_folder_name(name: str) -> str:
    invalid_chars = '<>:"/\\|?*'
    for char in invalid_chars:
        name = name.replace(char, "")
    return name.strip()


def _header_index(row_values, candidates):
    normalized = {
        str(value).strip().lower(): idx
        for idx, value in enumerate(row_values)
        if value is not None and str(value).strip()
    }
    for candidate in candidates:
        idx = normalized.get(candidate.lower())
        if idx is not None:
            return idx
    return None


def load_input_rows(excel_path: str, sheet_name: str, start_row: int, end_row: Optional[int]):
    """
    Auto-detect input mode from headers:
    - series: Series Name + Goodreads URL (legacy)
    - direct: Book Name + Author Name (skips Goodreads scrape)
    """
    wb = openpyxl.load_workbook(excel_path, read_only=True, data_only=True)

    if sheet_name not in wb.sheetnames:
        raise ValueError(
            f"Sheet '{sheet_name}' not found. Available sheets: {', '.join(wb.sheetnames)}"
        )

    ws = wb[sheet_name]
    rows = list(ws.iter_rows(values_only=True))
    if not rows:
        raise ValueError(f"Sheet '{sheet_name}' is empty.")

    header_row = rows[0]
    series_col = _header_index(header_row, SERIES_NAME_HEADERS)
    url_col = _header_index(header_row, GOODREADS_URL_HEADERS)
    book_col = _header_index(header_row, BOOK_NAME_HEADERS)
    author_col = _header_index(header_row, AUTHOR_NAME_HEADERS)
    number_col = _header_index(header_row, BOOK_NUMBER_HEADERS)

    if book_col is not None:
        return _load_direct_rows(rows, start_row, end_row, book_col, author_col, series_col, number_col)

    if series_col is not None and url_col is not None:
        return _load_series_rows(rows, start_row, end_row, series_col, url_col)

    raise ValueError(
        "Input sheet headers not recognized.\n"
        "Use either:\n"
        "  - Book Name + Author Name (direct mode), or\n"
        "  - Series Name + Goodreads URL (series mode).\n"
        f"Accepted book headers: {BOOK_NAME_HEADERS}\n"
        f"Accepted author headers: {AUTHOR_NAME_HEADERS}"
    )


def _load_series_rows(rows, start_row, end_row, series_col, url_col):
    data_rows = []
    for excel_row_num, row in enumerate(rows[1:], start=2):
        if end_row is not None and excel_row_num > end_row:
            break
        if excel_row_num < start_row:
            continue

        series_name = row[series_col] if series_col < len(row) else None
        goodreads_link = row[url_col] if url_col < len(row) else None

        if not goodreads_link:
            continue

        data_rows.append(
            {
                "mode": "series",
                "row_idx": excel_row_num,
                "series_name": str(series_name).strip() if series_name else "",
                "goodreads_link": str(goodreads_link).strip(),
            }
        )

    return {"mode": "series", "rows": data_rows}


def _load_direct_rows(rows, start_row, end_row, book_col, author_col, series_col, number_col):
    data_rows = []
    for excel_row_num, row in enumerate(rows[1:], start=2):
        if end_row is not None and excel_row_num > end_row:
            break
        if excel_row_num < start_row:
            continue

        title = row[book_col] if book_col < len(row) else None
        if not title or not str(title).strip():
            continue

        author = row[author_col] if author_col is not None and author_col < len(row) else None
        group = row[series_col] if series_col is not None and series_col < len(row) else None
        number = row[number_col] if number_col is not None and number_col < len(row) else None

        try:
            book_number = int(number) if number is not None and str(number).strip() else excel_row_num - 1
        except (TypeError, ValueError):
            book_number = excel_row_num - 1

        data_rows.append(
            {
                "mode": "direct",
                "row_idx": excel_row_num,
                "title": str(title).strip(),
                "author": str(author).strip() if author else "",
                "group_name": str(group).strip() if group else "Direct Upload",
                "number": book_number,
            }
        )

    return {"mode": "direct", "rows": data_rows}


def _group_direct_books(direct_rows: List[dict]) -> Dict[str, List[BookDownloadTask]]:
    grouped: Dict[str, List[BookDownloadTask]] = defaultdict(list)
    for entry in direct_rows:
        group = sanitize_folder_name(entry["group_name"]) or "Direct Upload"
        grouped[group].append(
            BookDownloadTask(
                title=entry["title"],
                number=entry["number"],
                author=entry["author"] or None,
            )
        )
    return grouped


def _process_book_batch(
    books: List[BookDownloadTask],
    series_dir: str,
    clean_series_name: str,
    row_label: str,
    *,
    dry_run: bool,
    translate: bool,
    upload_drive: bool,
    enable_ocean: bool,
    enable_zlib: bool,
    enable_libgen: bool,
    drive_folder_id: Optional[str],
    credentials_path: Optional[str],
    token_path: Optional[str],
) -> Tuple[List[tuple[str, BookDownloadTask]], dict]:
    if dry_run:
        return [(clean_series_name, book) for book in books], {}

    os.makedirs(series_dir, exist_ok=True)

    max_retries = 3
    for attempt in range(max_retries):
        pending_books = [b for b in books if b.status not in ("completed", "upload_failed")]
        if not pending_books:
            break

        if attempt > 0:
            print(
                f"\n[{row_label}] Retrying {len(pending_books)} failed books "
                f"(Attempt {attempt + 1}/{max_retries})..."
            )
            for book in pending_books:
                if book.status in ("failed", "conversion_failed"):
                    book.status = "pending"
                    book.error_message = ""
                    book.download_source = None
                    book.used_ocr = False
                    book.detected_language = None
                    book.translated = False
                    if book.source_path and os.path.exists(book.source_path):
                        try:
                            os.remove(book.source_path)
                        except OSError:
                            pass
                        book.source_path = None
                        book.source_format = None
                    if book.docx_path and os.path.exists(book.docx_path):
                        try:
                            os.remove(book.docx_path)
                        except OSError:
                            pass
                        book.docx_path = None

        process_book_downloads(
            books,
            series_dir,
            series_name=clean_series_name,
            enable_ocean=enable_ocean,
            enable_zlib=enable_zlib,
            enable_libgen=enable_libgen,
        )
        from backend.utils.format_converter import process_book_conversions

        process_book_conversions(books, translate=translate)

        if upload_drive:
            _upload_books_to_drive(
                books,
                series_name=clean_series_name,
                drive_folder_id=drive_folder_id,
                credentials_path=credentials_path,
                token_path=token_path,
            )
        else:
            for book in books:
                if book.status == "converted":
                    book.status = "completed"

    stats = {
        "drive_uploaded": sum(1 for b in books if b.status == "completed" and b.drive_link),
        "local_only": sum(
            1 for b in books if b.status == "completed" and b.docx_path and not b.drive_link
        ),
        "failed_count": sum(1 for b in books if b.status == "conversion_failed"),
        "download_failed": sum(1 for b in books if b.status == "failed"),
        "upload_failed": sum(1 for b in books if b.status == "upload_failed"),
    }
    return [(clean_series_name, book) for book in books], stats


def _upload_books_to_drive(
    books,
    series_name: str,
    drive_folder_id: Optional[str],
    credentials_path: Optional[str],
    token_path: Optional[str],
):
    from backend.utils.google_drive import (
        DEFAULT_CREDENTIALS_PATH,
        DEFAULT_TOKEN_PATH,
        upload_docx_to_series_folder,
    )

    creds_path = credentials_path or DEFAULT_CREDENTIALS_PATH
    tok_path = token_path or DEFAULT_TOKEN_PATH

    for book in books:
        if book.status != "converted" or not book.docx_path:
            continue
        try:
            print(f"[DRIVE] [{book.title}] Uploading to Google Drive...")
            book.drive_link = upload_docx_to_series_folder(
                book.docx_path,
                series_name=series_name,
                root_folder_id=drive_folder_id,
                credentials_path=creds_path,
                token_path=tok_path,
            )
            book.status = "completed"
            print(f"[DRIVE] [{book.title}] Shared link: {book.drive_link}")
        except Exception as exc:
            book.status = "upload_failed"
            book.error_message = f"Google Drive upload failed: {exc}"
            print(f"[DRIVE] [{book.title}] Upload failed: {exc}")


def run_pipeline(
    excel_path: str,
    sheet_name: str,
    start_row: int,
    end_row: Optional[int],
    downloads_base: str,
    output_path: str,
    dry_run: bool = False,
    translate: bool = True,
    upload_drive: bool = True,
    drive_folder_id: Optional[str] = None,
    credentials_path: Optional[str] = None,
    token_path: Optional[str] = None,
    max_books: Optional[int] = None,
    enable_ocean: bool = True,
    enable_zlib: bool = True,
    enable_libgen: bool = True,
):
    if not os.path.exists(excel_path):
        raise FileNotFoundError(f"Excel file not found: {excel_path}")

    if upload_drive:
        from backend.utils.google_drive import DEFAULT_CREDENTIALS_PATH

        creds_check = credentials_path or DEFAULT_CREDENTIALS_PATH
        if not os.path.exists(creds_check):
            raise FileNotFoundError(
                "Google Drive upload is enabled but credentials are missing. "
                f"Add OAuth JSON at: {creds_check}\n"
                "See docs/google_drive_setup.md\n"
                "Or run with --no-drive to skip Drive upload for now."
            )

    os.makedirs(downloads_base, exist_ok=True)
    os.makedirs(os.path.dirname(output_path) or ".", exist_ok=True)

    input_data = load_input_rows(excel_path, sheet_name, start_row, end_row)
    input_mode = input_data["mode"]
    input_rows = input_data["rows"]
    if not input_rows:
        print("No rows found in the requested range.")
        return

    print(f"Loading Excel file: {excel_path}")
    print(f"Sheet: {sheet_name}")
    print(f"Input mode: {input_mode}")
    print(f"Rows to process: {len(input_rows)}")
    print(f"Downloads folder: {downloads_base}")
    print(f"Output sheet: {output_path}")
    print(f"Translate to English: {translate}")
    print(f"Upload to Google Drive: {upload_drive}")
    enabled = []
    if enable_libgen:
        enabled.append("LibGen")
    if enable_zlib:
        enabled.append("Z-Library")
    if enable_ocean:
        enabled.append("OceanOfPDF")
    print(f"Download sources: {' → '.join(enabled) if enabled else '(none)'}")
    if dry_run:
        print(f"Mode: dry-run (list books only, no downloads)")

    all_output_rows = []

    if input_mode == "direct":
        grouped = _group_direct_books(input_rows)
        if max_books is not None:
            # Limit total books across all groups.
            remaining = max_books
            trimmed: Dict[str, List[BookDownloadTask]] = {}
            for group_name, books in grouped.items():
                if remaining <= 0:
                    break
                trimmed[group_name] = books[:remaining]
                remaining -= len(trimmed[group_name])
            grouped = trimmed

        for group_name, books in grouped.items():
            clean_series_name = sanitize_folder_name(group_name) or "Direct Upload"
            series_dir = os.path.join(downloads_base, clean_series_name)

            print(f"\n{'=' * 50}")
            print(f"Processing Group: {clean_series_name}")
            print(f"Books in group: {len(books)}")
            for book in books:
                author_label = book.author or "(no author)"
                print(f"  Book {book.number}: {book.title} — {author_label}")
            print(f"Directory: {series_dir}")
            print(f"{'=' * 50}")

            batch_rows, stats = _process_book_batch(
                books,
                series_dir,
                clean_series_name,
                f"Group {clean_series_name}",
                dry_run=dry_run,
                translate=translate,
                upload_drive=upload_drive,
                enable_ocean=enable_ocean,
                enable_zlib=enable_zlib,
                enable_libgen=enable_libgen,
                drive_folder_id=drive_folder_id,
                credentials_path=credentials_path,
                token_path=token_path,
            )
            all_output_rows.extend(batch_rows)

            if not dry_run:
                print(f"\n[Group {clean_series_name}] Finished")
                print(f"  - Google Drive links written: {stats['drive_uploaded']}")
                print(f"  - Completed locally only: {stats['local_only']}")
                print(f"  - Failed DOCX conversion: {stats['failed_count']}")
                print(f"  - Failed to download: {stats['download_failed']}")
                print(f"  - Drive upload failed: {stats['upload_failed']}")

    else:
        for entry in input_rows:
            row_idx = entry["row_idx"]
            sheet_series_name = entry["series_name"]
            goodreads_link = entry["goodreads_link"]

            if "goodreads.com/series" not in goodreads_link:
                print(f"[Row {row_idx}] Skipping non-series link: {goodreads_link}")
                continue

            books, scraped_series_name = get_primary_books_from_goodreads(goodreads_link)
            if not books:
                print(f"[Row {row_idx}] No whole-number primary books found.")
                continue

            if max_books is not None:
                books = books[:max_books]

            series_name = scraped_series_name or sheet_series_name or "Unknown_Series"
            clean_series_name = sanitize_folder_name(series_name)
            series_dir = os.path.join(downloads_base, clean_series_name)

            print(f"\n{'=' * 50}")
            print(f"Processing Series: {clean_series_name}")
            print(f"Link: {goodreads_link}")
            print(f"Whole-number books found: {len(books)}")
            for book in books:
                print(f"  Book {book.number}: {book.title}")
            print(f"Directory: {series_dir}")
            print(f"{'=' * 50}")

            batch_rows, stats = _process_book_batch(
                books,
                series_dir,
                clean_series_name,
                f"Row {row_idx}",
                dry_run=dry_run,
                translate=translate,
                upload_drive=upload_drive,
                enable_ocean=enable_ocean,
                enable_zlib=enable_zlib,
                enable_libgen=enable_libgen,
                drive_folder_id=drive_folder_id,
                credentials_path=credentials_path,
                token_path=token_path,
            )
            all_output_rows.extend(batch_rows)

            if not dry_run:
                print(f"\n[Row {row_idx}] Finished processing series: {clean_series_name}")
                print(f"  - Google Drive links written: {stats['drive_uploaded']}")
                print(f"  - Completed locally only: {stats['local_only']}")
                print(f"  - Failed DOCX conversion: {stats['failed_count']}")
                print(f"  - Failed to download: {stats['download_failed']}")
                print(f"  - Drive upload failed: {stats['upload_failed']}")

    if all_output_rows and not dry_run:
        write_output_sheet(output_path, all_output_rows)
        print(f"\nOutput sheet written to: {output_path}")


def main():
    parser = argparse.ArgumentParser(
        description=(
            "Download books via LibGen → Z-Library → OceanOfPDF, "
            "convert to DOCX (OCR for scanned PDFs), and optionally translate/upload."
        )
    )
    parser.add_argument("--excel", default=DEFAULT_EXCEL, help="Path to input Excel file")
    parser.add_argument("--sheet", default=DEFAULT_SHEET, help="Sheet name")
    parser.add_argument(
        "--start",
        type=int,
        default=2,
        help="First Excel row to process (2 = first data row below header)",
    )
    parser.add_argument(
        "--end",
        type=int,
        default=None,
        help="Last Excel row to process (defaults to last populated row)",
    )
    parser.add_argument(
        "--downloads",
        default=DEFAULT_DOWNLOADS,
        help="Folder where series subfolders and DOCX files are saved",
    )
    parser.add_argument(
        "--output",
        default=DEFAULT_OUTPUT,
        help="Path to output Excel sheet with Drive links and status",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="List books from input sheet only; skip downloads",
    )
    parser.add_argument(
        "--no-translate",
        action="store_true",
        help="Skip non-English translation step",
    )
    parser.add_argument(
        "--no-drive",
        action="store_true",
        help="Skip Google Drive upload",
    )
    parser.add_argument(
        "--drive-folder-id",
        default=None,
        help="Optional Google Drive parent folder ID. If omitted, files go under 'PocketFM Script Scraper'.",
    )
    parser.add_argument(
        "--max-books",
        type=int,
        default=None,
        help="Limit number of books processed per series",
    )
    parser.add_argument(
        "--no-ocean",
        action="store_true",
        help="Disable OceanOfPDF in the download fallback chain",
    )
    parser.add_argument(
        "--no-zlib",
        action="store_true",
        help="Disable Z-Library in the download fallback chain",
    )
    parser.add_argument(
        "--no-libgen",
        action="store_true",
        help="Disable LibGen in the download fallback chain",
    )
    parser.add_argument(
        "--credentials",
        default=None,
        help="Path to Google OAuth credentials JSON",
    )
    parser.add_argument(
        "--token",
        default=None,
        help="Path to saved Google OAuth token JSON",
    )
    args = parser.parse_args()

    try:
        run_pipeline(
            excel_path=args.excel,
            sheet_name=args.sheet,
            start_row=args.start,
            end_row=args.end,
            downloads_base=args.downloads,
            output_path=args.output,
            dry_run=args.dry_run,
            translate=not args.no_translate,
            upload_drive=not args.no_drive,
            drive_folder_id=args.drive_folder_id,
            credentials_path=args.credentials,
            token_path=args.token,
            max_books=args.max_books,
            enable_ocean=not args.no_ocean,
            enable_zlib=not args.no_zlib,
            enable_libgen=not args.no_libgen,
        )
    except (FileNotFoundError, ValueError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
