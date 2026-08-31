"""
Upload already-converted DOCX files to Google Drive and write links to the output sheet.
"""

import argparse
import os
import re
import sys
from typing import Optional

from backend.models.book_task import BookDownloadTask
from backend.utils.google_drive import DEFAULT_CREDENTIALS_PATH, upload_docx_to_series_folder
from backend.utils.output_sheet import write_output_sheet

DEFAULT_OUTPUT = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    "output",
    "script_scraper_output.xlsx",
)


def _book_number_from_filename(filename: str) -> int:
    match = re.match(r"^(\d+)_", filename)
    if match:
        return int(match.group(1))
    return 0


def _title_from_filename(filename: str) -> str:
    base = os.path.splitext(filename)[0]
    base = re.sub(r"^_OceanofPDF\.com_", "", base)
    base = base.replace("_", " ").strip()
    return base


def upload_series_folder(
    series_name: str,
    series_dir: str,
    output_path: str,
    drive_folder_id: Optional[str] = None,
    credentials_path: Optional[str] = None,
    token_path: Optional[str] = None,
) -> None:
    if not os.path.isdir(series_dir):
        raise FileNotFoundError(f"Series folder not found: {series_dir}")

    if not os.path.exists(credentials_path or DEFAULT_CREDENTIALS_PATH):
        raise FileNotFoundError(
            f"Missing Google OAuth credentials at {credentials_path or DEFAULT_CREDENTIALS_PATH}. "
            "See docs/google_drive_setup.md"
        )

    books = []
    for filename in sorted(os.listdir(series_dir)):
        if not filename.lower().endswith(".docx"):
            continue
        docx_path = os.path.join(series_dir, filename)
        book = BookDownloadTask(
            title=_title_from_filename(filename),
            number=_book_number_from_filename(filename),
            status="converted",
            docx_path=docx_path,
            detected_language="en",
        )
        print(f"[DRIVE] Uploading {filename}...")
        try:
            book.drive_link = upload_docx_to_series_folder(
                docx_path,
                series_name=series_name,
                root_folder_id=drive_folder_id,
                credentials_path=credentials_path or DEFAULT_CREDENTIALS_PATH,
                token_path=token_path,
            )
            book.status = "completed"
            print(f"[DRIVE] Link: {book.drive_link}")
        except Exception as exc:
            book.status = "upload_failed"
            book.error_message = str(exc)
            print(f"[DRIVE] Failed: {exc}")
        books.append(book)

    if not books:
        print("No DOCX files found to upload.")
        return

    write_output_sheet(output_path, [(series_name, book) for book in books])
    print(f"Output sheet written to: {output_path}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Upload existing DOCX files to Google Drive.")
    parser.add_argument("--series-name", required=True)
    parser.add_argument("--series-dir", required=True)
    parser.add_argument("--output", default=DEFAULT_OUTPUT)
    parser.add_argument("--drive-folder-id", default=None)
    parser.add_argument("--credentials", default=None)
    parser.add_argument("--token", default=None)
    args = parser.parse_args()

    try:
        upload_series_folder(
            series_name=args.series_name,
            series_dir=args.series_dir,
            output_path=args.output,
            drive_folder_id=args.drive_folder_id,
            credentials_path=args.credentials,
            token_path=args.token,
        )
    except FileNotFoundError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
