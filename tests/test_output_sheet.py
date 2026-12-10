import openpyxl

from script_scraper.models import BookDownloadTask
from script_scraper.reporting.output_sheet import OUTPUT_COLUMNS, write_output_sheet


def test_write_output_sheet_writes_headers_and_values(tmp_path):
    book = BookDownloadTask(
        title="Book",
        number=3,
        author="Author",
        status="completed",
        download_source="LibGen",
        source_format="epub",
        used_ocr=True,
        detected_language="fr",
        translated=True,
        message="ok",
        docx_path="/tmp/book.docx",
        drive_link="https://drive.example/file",
    )
    path = tmp_path / "out.xlsx"

    result = write_output_sheet(path, [("Series", book)])

    assert result == str(path)
    sheet = openpyxl.load_workbook(path).active
    assert sheet.title == "Output"
    assert [cell.value for cell in sheet[1]] == OUTPUT_COLUMNS
    assert [cell.value for cell in sheet[2]] == [
        "Series",
        3,
        "Book",
        "Author",
        "LibGen",
        "epub",
        "Yes",
        "fr",
        "Yes",
        "ok",
        "/tmp/book.docx",
        "https://drive.example/file",
        "completed",
        None,
    ]


def test_write_output_sheet_creates_parent_directory(tmp_path):
    path = tmp_path / "nested" / "out.xlsx"
    write_output_sheet(path, [])
    assert path.is_file()


def test_write_output_sheet_empty_rows(tmp_path):
    path = tmp_path / "out.xlsx"
    write_output_sheet(path, [])
    sheet = openpyxl.load_workbook(path).active
    assert sheet.max_row == 1
