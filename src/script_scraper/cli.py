"""Command-line entry point."""

from __future__ import annotations

import argparse
import sys

from script_scraper.config import (
    DEFAULT_DOWNLOADS,
    DEFAULT_EXCEL,
    DEFAULT_ISBN_DOWNLOADS,
    DEFAULT_OUTPUT,
    DEFAULT_SHEET,
)
from script_scraper.pipeline import run_isbn_pipeline, run_pipeline, run_search_pipeline


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Download books via LibGen → Z-Library → OceanOfPDF, "
            "convert to DOCX (OCR for scanned PDFs), and optionally translate/upload."
        )
    )
    parser.add_argument("--excel", default=DEFAULT_EXCEL, help="Path to input Excel file")
    parser.add_argument(
        "--isbn",
        default=None,
        help=(
            "Download a single book by ISBN-10/13 instead of reading the Excel sheet. "
            "Title/author are resolved via Open Library / Google Books; "
            "--excel, --sheet, --start, --end and --max-books are ignored."
        ),
    )
    parser.add_argument(
        "--search",
        action="append",
        metavar="TEXT",
        default=None,
        help=(
            "Search and download by free-text title/author instead of an input sheet. "
            "Repeat the flag for multiple searches; --excel, --sheet, --start, --end "
            "and --max-books are ignored."
        ),
    )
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
        default=None,
        help=(
            "Folder where series subfolders and DOCX files are saved. "
            f"Defaults to {DEFAULT_DOWNLOADS!r}, or {DEFAULT_ISBN_DOWNLOADS!r} with --isbn."
        ),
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
        "--no-convert",
        action="store_true",
        help=(
            "Skip DOCX conversion after download; keep the original PDF/EPUB files. "
            "Google Drive upload is skipped because it uploads DOCX files."
        ),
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
    return parser


def main() -> None:
    parser = build_parser()
    args = parser.parse_args()

    if args.isbn and args.search:
        parser.error("--isbn and --search cannot be used together")

    if args.downloads is None:
        args.downloads = DEFAULT_ISBN_DOWNLOADS if args.isbn else DEFAULT_DOWNLOADS

    try:
        if args.search:
            run_search_pipeline(
                queries=args.search,
                downloads_base=args.downloads,
                output_path=args.output,
                dry_run=args.dry_run,
                translate=not args.no_translate,
                convert=not args.no_convert,
                upload_drive=not args.no_drive,
                drive_folder_id=args.drive_folder_id,
                credentials_path=args.credentials,
                token_path=args.token,
                enable_ocean=not args.no_ocean,
                enable_zlib=not args.no_zlib,
                enable_libgen=not args.no_libgen,
            )
            return
        if args.isbn:
            run_isbn_pipeline(
                isbn=args.isbn,
                downloads_base=args.downloads,
                output_path=args.output,
                dry_run=args.dry_run,
                translate=not args.no_translate,
                convert=not args.no_convert,
                upload_drive=not args.no_drive,
                drive_folder_id=args.drive_folder_id,
                credentials_path=args.credentials,
                token_path=args.token,
                enable_ocean=not args.no_ocean,
                enable_zlib=not args.no_zlib,
                enable_libgen=not args.no_libgen,
            )
            return
        run_pipeline(
            excel_path=args.excel,
            sheet_name=args.sheet,
            start_row=args.start,
            end_row=args.end,
            downloads_base=args.downloads,
            output_path=args.output,
            dry_run=args.dry_run,
            translate=not args.no_translate,
            convert=not args.no_convert,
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
