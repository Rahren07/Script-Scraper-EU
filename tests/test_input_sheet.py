import openpyxl
import pytest

from script_scraper.input_sheet import load_input_rows


def _write_sheet(path, header, rows, title="Sheet1"):
    workbook = openpyxl.Workbook()
    sheet = workbook.active
    sheet.title = title
    sheet.append(header)
    for row in rows:
        sheet.append(row)
    workbook.save(path)
    return path


def test_direct_mode_parses_books(tmp_path):
    path = _write_sheet(
        tmp_path / "input.xlsx",
        ["Book-Name", "Author-Name", "Series Name", "Book Number"],
        [
            ["Passage du Désir", "Dominique Sylvain", None, None],
            ["A Court of Thorns and Roses", "Sarah J Maas", "ACOTAR", 1],
        ],
    )

    data = load_input_rows(path, "Sheet1", 2, None)

    assert data["mode"] == "direct"
    assert data["rows"][0] == {
        "mode": "direct",
        "row_idx": 2,
        "title": "Passage du Désir",
        "author": "Dominique Sylvain",
        "group_name": "Direct Upload",
        "number": 1,
    }
    assert data["rows"][1]["group_name"] == "ACOTAR"
    assert data["rows"][1]["number"] == 1


def test_direct_mode_skips_blank_titles_and_respects_range(tmp_path):
    path = _write_sheet(
        tmp_path / "input.xlsx",
        ["Book Name", "Author Name"],
        [
            ["One", "Author"],
            [None, "Author"],
            ["Three", "Author"],
        ],
    )

    data = load_input_rows(path, "Sheet1", 4, 4)

    assert [row["title"] for row in data["rows"]] == ["Three"]
    assert data["rows"][0]["number"] == 3


def test_direct_mode_number_falls_back_to_row_index(tmp_path):
    path = _write_sheet(
        tmp_path / "input.xlsx",
        ["Title", "Author"],
        [["One", "Author"], ["Two", "Author"]],
    )

    data = load_input_rows(path, "Sheet1", 2, None)

    assert [row["number"] for row in data["rows"]] == [1, 2]


def test_series_mode_parses_links(tmp_path):
    path = _write_sheet(
        tmp_path / "input.xlsx",
        ["Series Name", "Goodreads URL"],
        [["The Gods Made Me Do It", "https://www.goodreads.com/series/123"]],
    )

    data = load_input_rows(path, "Sheet1", 2, None)

    assert data["mode"] == "series"
    assert data["rows"] == [
        {
            "mode": "series",
            "row_idx": 2,
            "series_name": "The Gods Made Me Do It",
            "goodreads_link": "https://www.goodreads.com/series/123",
        }
    ]


def test_series_mode_skips_rows_without_link(tmp_path):
    path = _write_sheet(
        tmp_path / "input.xlsx",
        ["Series Name", "Goodreads URL"],
        [["No link", None], ["Has link", "https://www.goodreads.com/series/1"]],
    )

    data = load_input_rows(path, "Sheet1", 2, None)

    assert len(data["rows"]) == 1
    assert data["rows"][0]["series_name"] == "Has link"


def test_missing_sheet_raises(tmp_path):
    path = _write_sheet(tmp_path / "input.xlsx", ["Book Name"], [["One"]])

    with pytest.raises(ValueError, match="Sheet 'Other' not found"):
        load_input_rows(path, "Other", 2, None)


def test_empty_sheet_raises(tmp_path):
    workbook = openpyxl.Workbook()
    workbook.active.title = "Sheet1"
    path = tmp_path / "empty.xlsx"
    workbook.save(path)

    with pytest.raises(ValueError, match="is empty"):
        load_input_rows(path, "Sheet1", 2, None)


def test_unrecognized_headers_raise(tmp_path):
    path = _write_sheet(tmp_path / "input.xlsx", ["Something", "Else"], [["a", "b"]])

    with pytest.raises(ValueError, match="headers not recognized"):
        load_input_rows(path, "Sheet1", 2, None)
