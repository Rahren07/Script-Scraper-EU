"""Read book rows from the input Excel sheet."""

from __future__ import annotations

from typing import Optional

import openpyxl

SERIES_NAME_HEADERS = ("Series Name", "Name of Series", "Series", "Group Name", "Batch Name")
GOODREADS_URL_HEADERS = ("Goodreads URL", "GoodReads series link", "Goodreads Series URL")
BOOK_NAME_HEADERS = ("Book Name", "Book-Name", "Book Title", "Title")
AUTHOR_NAME_HEADERS = ("Author Name", "Author-Name", "Author", "Author Name ")
BOOK_NUMBER_HEADERS = ("Book Number", "Number", "#", "Book #")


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
