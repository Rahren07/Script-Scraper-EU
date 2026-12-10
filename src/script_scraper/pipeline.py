"""Batch orchestration: download, convert, upload, and report."""

from __future__ import annotations

import os
from collections import defaultdict
from typing import Dict, List, Optional, Tuple

from script_scraper.config import DEFAULT_CREDENTIALS_PATH, DEFAULT_TOKEN_PATH
from script_scraper.input_sheet import load_input_rows
from script_scraper.isbn import normalize_isbn, resolve_isbn_metadata
from script_scraper.models import BookDownloadTask
from script_scraper.reporting.output_sheet import write_output_sheet
from script_scraper.scrapers.download_orchestrator import process_book_downloads
from script_scraper.scrapers.goodreads_series import get_primary_books_from_goodreads


def sanitize_folder_name(name: str) -> str:
    invalid_chars = '<>:"/\\|?*'
    for char in invalid_chars:
        name = name.replace(char, "")
    return name.strip()


def _ensure_drive_credentials(credentials_path: Optional[str]) -> None:
    creds_path = credentials_path or DEFAULT_CREDENTIALS_PATH
    if not os.path.exists(creds_path):
        raise FileNotFoundError(
            "Google Drive upload is enabled but credentials are missing. "
            f"Add OAuth JSON at: {creds_path}\n"
            "See docs/google_drive_setup.md\n"
            "Or run with --no-drive to skip Drive upload for now."
        )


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
    convert: bool = True,
    upload_drive: bool,
    enable_ocean: bool,
    enable_zlib: bool,
    enable_libgen: bool,
    drive_folder_id: Optional[str],
    credentials_path: Optional[str],
    token_path: Optional[str],
    append_series_to_query: bool = True,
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
            series_name=clean_series_name if append_series_to_query else None,
            enable_ocean=enable_ocean,
            enable_zlib=enable_zlib,
            enable_libgen=enable_libgen,
        )
        if convert:
            from script_scraper.conversion.format_converter import process_book_conversions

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
        else:
            if upload_drive:
                print(
                    f"[{row_label}] DOCX conversion is disabled; "
                    "skipping Google Drive upload."
                )
            for book in books:
                if book.status == "downloaded":
                    book.status = "completed"

    stats = {
        "drive_uploaded": sum(1 for b in books if b.status == "completed" and b.drive_link),
        "local_only": sum(1 for b in books if b.status == "completed" and not b.drive_link),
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
    from script_scraper.reporting.google_drive import upload_docx_to_series_folder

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


def run_isbn_pipeline(
    isbn: str,
    downloads_base: str,
    output_path: str,
    dry_run: bool = False,
    translate: bool = True,
    convert: bool = True,
    upload_drive: bool = True,
    drive_folder_id: Optional[str] = None,
    credentials_path: Optional[str] = None,
    token_path: Optional[str] = None,
    enable_ocean: bool = True,
    enable_zlib: bool = True,
    enable_libgen: bool = True,
):
    """Download a single book identified by ISBN (no input Excel required)."""
    isbn = normalize_isbn(isbn)

    if upload_drive and convert:
        _ensure_drive_credentials(credentials_path)

    title, author = resolve_isbn_metadata(isbn)
    book = BookDownloadTask(title=title, number=1, author=author)
    clean_series_name = "Direct Upload"
    # ISBN mode saves straight into downloads_base (no per-series subfolder).
    series_dir = downloads_base

    enabled = []
    if enable_libgen:
        enabled.append("LibGen")
    if enable_zlib:
        enabled.append("Z-Library")
    if enable_ocean:
        enabled.append("OceanOfPDF")

    print(f"ISBN: {isbn}")
    print(f"Book: {title} — {author or '(no author)'}")
    print(f"Downloads folder: {downloads_base}")
    print(f"Output sheet: {output_path}")
    print(f"Convert to DOCX: {convert}")
    print(f"Translate to English: {translate}")
    print(f"Upload to Google Drive: {upload_drive}")
    print(f"Download sources: {' → '.join(enabled) if enabled else '(none)'}")
    if dry_run:
        print("Mode: dry-run (resolve ISBN only, no download)")
        return

    os.makedirs(downloads_base, exist_ok=True)
    os.makedirs(os.path.dirname(output_path) or ".", exist_ok=True)

    rows, stats = _process_book_batch(
        [book],
        series_dir,
        clean_series_name,
        f"ISBN {isbn}",
        dry_run=dry_run,
        translate=translate,
        convert=convert,
        upload_drive=upload_drive,
        enable_ocean=enable_ocean,
        enable_zlib=enable_zlib,
        enable_libgen=enable_libgen,
        drive_folder_id=drive_folder_id,
        credentials_path=credentials_path,
        token_path=token_path,
    )

    print(f"\n[ISBN {isbn}] Finished")
    print(f"  - Google Drive links written: {stats['drive_uploaded']}")
    print(f"  - Completed locally only: {stats['local_only']}")
    print(f"  - Failed DOCX conversion: {stats['failed_count']}")
    print(f"  - Failed to download: {stats['download_failed']}")
    print(f"  - Drive upload failed: {stats['upload_failed']}")
    if book.docx_path:
        print(f"  - DOCX: {book.docx_path}")
    if book.error_message:
        print(f"  - Error: {book.error_message}")

    write_output_sheet(output_path, rows)
    print(f"\nOutput sheet written to: {output_path}")


def run_search_pipeline(
    queries: List[str],
    downloads_base: str,
    output_path: str,
    dry_run: bool = False,
    translate: bool = True,
    convert: bool = True,
    upload_drive: bool = True,
    drive_folder_id: Optional[str] = None,
    credentials_path: Optional[str] = None,
    token_path: Optional[str] = None,
    enable_ocean: bool = True,
    enable_zlib: bool = True,
    enable_libgen: bool = True,
) -> None:
    """Download books from free-text search queries (no input Excel required)."""
    clean_queries = [str(query).strip() for query in queries if query and str(query).strip()]
    if not clean_queries:
        raise ValueError("No search text provided.")

    if upload_drive and convert:
        _ensure_drive_credentials(credentials_path)

    books = [
        BookDownloadTask(title=query, number=index)
        for index, query in enumerate(clean_queries, start=1)
    ]
    clean_series_name = "Search"

    enabled = []
    if enable_libgen:
        enabled.append("LibGen")
    if enable_zlib:
        enabled.append("Z-Library")
    if enable_ocean:
        enabled.append("OceanOfPDF")

    print(f"Search queries: {len(books)}")
    for book in books:
        print(f"  {book.number}: {book.title}")
    print(f"Downloads folder: {downloads_base}")
    print(f"Output sheet: {output_path}")
    print(f"Convert to DOCX: {convert}")
    print(f"Translate to English: {translate}")
    print(f"Upload to Google Drive: {upload_drive}")
    print(f"Download sources: {' → '.join(enabled) if enabled else '(none)'}")
    if dry_run:
        print("Mode: dry-run (list searches only, no download)")
        return

    os.makedirs(downloads_base, exist_ok=True)
    os.makedirs(os.path.dirname(output_path) or ".", exist_ok=True)

    rows, stats = _process_book_batch(
        books,
        downloads_base,
        clean_series_name,
        "Search",
        dry_run=False,
        translate=translate,
        convert=convert,
        upload_drive=upload_drive,
        enable_ocean=enable_ocean,
        enable_zlib=enable_zlib,
        enable_libgen=enable_libgen,
        drive_folder_id=drive_folder_id,
        credentials_path=credentials_path,
        token_path=token_path,
        append_series_to_query=False,
    )

    print("\n[Search] Finished")
    print(f"  - Google Drive links written: {stats['drive_uploaded']}")
    print(f"  - Completed locally only: {stats['local_only']}")
    print(f"  - Failed DOCX conversion: {stats['failed_count']}")
    print(f"  - Failed to download: {stats['download_failed']}")
    print(f"  - Drive upload failed: {stats['upload_failed']}")
    for _, book in rows:
        if book.docx_path:
            print(f"  - DOCX: {book.docx_path}")
        if book.error_message:
            print(f"  - Error [{book.title}]: {book.error_message}")

    write_output_sheet(output_path, rows)
    print(f"\nOutput sheet written to: {output_path}")


def run_pipeline(
    excel_path: str,
    sheet_name: str,
    start_row: int,
    end_row: Optional[int],
    downloads_base: str,
    output_path: str,
    dry_run: bool = False,
    translate: bool = True,
    convert: bool = True,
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

    if upload_drive and convert:
        _ensure_drive_credentials(credentials_path)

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
    print(f"Convert to DOCX: {convert}")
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
                convert=convert,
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
                convert=convert,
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
