import openpyxl
import pytest

from script_scraper import pipeline
from script_scraper.models import BookDownloadTask


def _write_input(path, header, rows, title="Sheet1"):
    workbook = openpyxl.Workbook()
    sheet = workbook.active
    sheet.title = title
    sheet.append(header)
    for row in rows:
        sheet.append(row)
    workbook.save(path)
    return path


def test_sanitize_folder_name():
    assert pipeline.sanitize_folder_name('a<>:"/\\|?*b ') == "ab"


def test_group_direct_books_groups_and_defaults():
    rows = [
        {"title": "One", "number": 1, "author": "Author", "group_name": "Series"},
        {"title": "Two", "number": 2, "author": "", "group_name": "Series"},
        {"title": "Three", "number": 3, "author": "Author", "group_name": ""},
    ]

    grouped = pipeline._group_direct_books(rows)

    assert list(grouped) == ["Series", "Direct Upload"]
    assert [book.title for book in grouped["Series"]] == ["One", "Two"]
    assert grouped["Series"][1].author is None


def test_ensure_drive_credentials(tmp_path):
    with pytest.raises(FileNotFoundError, match="credentials are missing"):
        pipeline._ensure_drive_credentials(str(tmp_path / "missing.json"))

    credentials = tmp_path / "creds.json"
    credentials.write_text("{}")
    pipeline._ensure_drive_credentials(str(credentials))


def test_run_pipeline_dry_run_lists_books(tmp_path, capsys):
    excel = _write_input(
        tmp_path / "input.xlsx",
        ["Book Name", "Author Name", "Series Name"],
        [["One", "Author", "Series"]],
    )

    pipeline.run_pipeline(
        excel_path=str(excel),
        sheet_name="Sheet1",
        start_row=2,
        end_row=None,
        downloads_base=str(tmp_path / "downloads"),
        output_path=str(tmp_path / "output" / "out.xlsx"),
        dry_run=True,
        translate=True,
        upload_drive=False,
    )

    output = capsys.readouterr().out
    assert "Input mode: direct" in output
    assert "Processing Group: Series" in output
    assert not (tmp_path / "output" / "out.xlsx").exists()


def test_run_pipeline_direct_mode_writes_output(monkeypatch, tmp_path):
    excel = _write_input(
        tmp_path / "input.xlsx",
        ["Book Name", "Author Name", "Series Name"],
        [["One", "Author", "Series"]],
    )
    monkeypatch.setattr(pipeline, "process_book_downloads", lambda *a, **k: None)

    from script_scraper.conversion import format_converter

    def fake_convert(books, translate=True):
        for book in books:
            book.status = "converted"
            book.docx_path = str(tmp_path / "book.docx")

    monkeypatch.setattr(format_converter, "process_book_conversions", fake_convert)

    pipeline.run_pipeline(
        excel_path=str(excel),
        sheet_name="Sheet1",
        start_row=2,
        end_row=None,
        downloads_base=str(tmp_path / "downloads"),
        output_path=str(tmp_path / "output" / "out.xlsx"),
        dry_run=False,
        translate=False,
        upload_drive=False,
    )

    sheet = openpyxl.load_workbook(tmp_path / "output" / "out.xlsx").active
    assert sheet.cell(row=2, column=3).value == "One"
    assert sheet.cell(row=2, column=13).value == "completed"


def test_run_pipeline_no_convert_keeps_source(monkeypatch, tmp_path):
    excel = _write_input(
        tmp_path / "input.xlsx",
        ["Book Name", "Author Name", "Series Name"],
        [["One", "Author", "Series"]],
    )
    source_path = tmp_path / "downloads" / "Series" / "1_One.epub"

    def fake_download(books, download_dir, **kwargs):
        for book in books:
            book.status = "downloaded"
            book.source_path = str(source_path)
            book.source_format = "epub"

    monkeypatch.setattr(pipeline, "process_book_downloads", fake_download)

    from script_scraper.conversion import format_converter

    def fail_convert(*args, **kwargs):
        raise AssertionError("conversion should not run with convert=False")

    monkeypatch.setattr(format_converter, "process_book_conversions", fail_convert)

    pipeline.run_pipeline(
        excel_path=str(excel),
        sheet_name="Sheet1",
        start_row=2,
        end_row=None,
        downloads_base=str(tmp_path / "downloads"),
        output_path=str(tmp_path / "output" / "out.xlsx"),
        dry_run=False,
        translate=False,
        convert=False,
        upload_drive=False,
    )

    sheet = openpyxl.load_workbook(tmp_path / "output" / "out.xlsx").active
    assert sheet.cell(row=2, column=11).value in (None, "")
    assert sheet.cell(row=2, column=13).value == "completed"


def test_run_pipeline_series_mode(monkeypatch, tmp_path):
    excel = _write_input(
        tmp_path / "input.xlsx",
        ["Series Name", "Goodreads URL"],
        [["Sheet Series", "https://www.goodreads.com/series/1"]],
    )
    monkeypatch.setattr(
        pipeline,
        "get_primary_books_from_goodreads",
        lambda link: ([BookDownloadTask(title="One", number=1)], "Scraped Series"),
    )
    monkeypatch.setattr(pipeline, "process_book_downloads", lambda *a, **k: None)

    from script_scraper.conversion import format_converter

    def fake_convert(books, translate=True):
        for book in books:
            book.status = "converted"
            book.docx_path = str(tmp_path / "book.docx")

    monkeypatch.setattr(format_converter, "process_book_conversions", fake_convert)

    pipeline.run_pipeline(
        excel_path=str(excel),
        sheet_name="Sheet1",
        start_row=2,
        end_row=None,
        downloads_base=str(tmp_path / "downloads"),
        output_path=str(tmp_path / "output" / "out.xlsx"),
        dry_run=False,
        translate=False,
        upload_drive=False,
    )

    sheet = openpyxl.load_workbook(tmp_path / "output" / "out.xlsx").active
    assert sheet.cell(row=2, column=1).value == "Scraped Series"
    assert (tmp_path / "downloads" / "Scraped Series").is_dir()


def test_run_pipeline_without_rows_returns(tmp_path, capsys):
    excel = _write_input(tmp_path / "input.xlsx", ["Book Name"], [])

    pipeline.run_pipeline(
        excel_path=str(excel),
        sheet_name="Sheet1",
        start_row=2,
        end_row=None,
        downloads_base=str(tmp_path / "downloads"),
        output_path=str(tmp_path / "out.xlsx"),
        dry_run=False,
        upload_drive=False,
    )

    assert "No rows found" in capsys.readouterr().out


def test_run_pipeline_missing_excel_raises(tmp_path):
    with pytest.raises(FileNotFoundError):
        pipeline.run_pipeline(
            excel_path=str(tmp_path / "missing.xlsx"),
            sheet_name="Sheet1",
            start_row=2,
            end_row=None,
            downloads_base=str(tmp_path / "downloads"),
            output_path=str(tmp_path / "out.xlsx"),
            upload_drive=False,
        )


def test_run_pipeline_requires_drive_credentials(tmp_path):
    excel = _write_input(tmp_path / "input.xlsx", ["Book Name"], [["One"]])

    with pytest.raises(FileNotFoundError, match="credentials are missing"):
        pipeline.run_pipeline(
            excel_path=str(excel),
            sheet_name="Sheet1",
            start_row=2,
            end_row=None,
            downloads_base=str(tmp_path / "downloads"),
            output_path=str(tmp_path / "out.xlsx"),
            upload_drive=True,
            credentials_path=str(tmp_path / "missing.json"),
        )


def test_run_isbn_pipeline_dry_run(monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(pipeline, "resolve_isbn_metadata", lambda isbn: ("Book", "Author"))

    pipeline.run_isbn_pipeline(
        isbn="9780316769488",
        downloads_base=str(tmp_path / "downloads"),
        output_path=str(tmp_path / "out.xlsx"),
        dry_run=True,
        upload_drive=False,
    )

    output = capsys.readouterr().out
    assert "ISBN: 9780316769488" in output
    assert "dry-run" in output
    assert not (tmp_path / "out.xlsx").exists()


def test_run_isbn_pipeline_writes_output(monkeypatch, tmp_path):
    book = BookDownloadTask(title="Book", number=1)
    monkeypatch.setattr(pipeline, "resolve_isbn_metadata", lambda isbn: ("Book", "Author"))
    monkeypatch.setattr(
        pipeline,
        "_process_book_batch",
        lambda *a, **k: ([("Direct Upload", book)], {"drive_uploaded": 0, "local_only": 1, "failed_count": 0, "download_failed": 0, "upload_failed": 0}),
    )
    written = []
    monkeypatch.setattr(pipeline, "write_output_sheet", lambda path, rows: written.append((path, rows)))

    pipeline.run_isbn_pipeline(
        isbn="9780316769488",
        downloads_base=str(tmp_path / "downloads"),
        output_path=str(tmp_path / "out.xlsx"),
        upload_drive=False,
    )

    assert written[0][0] == str(tmp_path / "out.xlsx")
    assert written[0][1] == [("Direct Upload", book)]


def test_run_search_pipeline_dry_run(tmp_path, capsys):
    pipeline.run_search_pipeline(
        ["supply chain security"],
        str(tmp_path / "downloads"),
        str(tmp_path / "out.xlsx"),
        dry_run=True,
        upload_drive=False,
    )

    output = capsys.readouterr().out
    assert "Search queries: 1" in output
    assert "supply chain security" in output
    assert "dry-run" in output
    assert not (tmp_path / "out.xlsx").exists()


def test_run_search_pipeline_uses_clean_queries(monkeypatch, tmp_path):
    captured = {}

    def fake_batch(books, series_dir, clean_series_name, row_label, **kwargs):
        captured.update(kwargs)
        captured["books"] = books
        captured["series_dir"] = series_dir
        captured["series_name"] = clean_series_name
        stats = {
            "drive_uploaded": 0,
            "local_only": len(books),
            "failed_count": 0,
            "download_failed": 0,
            "upload_failed": 0,
        }
        return [(clean_series_name, book) for book in books], stats

    monkeypatch.setattr(pipeline, "_process_book_batch", fake_batch)
    written = []
    monkeypatch.setattr(pipeline, "write_output_sheet", lambda path, rows: written.append((path, rows)))

    pipeline.run_search_pipeline(
        ["supply chain security", "supply chain risk management"],
        str(tmp_path / "downloads"),
        str(tmp_path / "out.xlsx"),
        upload_drive=False,
    )

    assert [book.title for book in captured["books"]] == [
        "supply chain security",
        "supply chain risk management",
    ]
    assert captured["series_dir"] == str(tmp_path / "downloads")
    assert captured["append_series_to_query"] is False
    assert written and written[0][0] == str(tmp_path / "out.xlsx")


def test_run_search_pipeline_rejects_blank_queries(tmp_path):
    with pytest.raises(ValueError, match="No search text"):
        pipeline.run_search_pipeline(
            ["   ", ""],
            str(tmp_path),
            str(tmp_path / "out.xlsx"),
            upload_drive=False,
        )


def test_process_book_batch_retries_failed_books(monkeypatch, tmp_path):
    book = BookDownloadTask(title="Book", number=1)
    download_calls = []

    def fake_downloads(books, directory, **kwargs):
        download_calls.append(True)
        books[0].status = "failed" if len(download_calls) == 1 else "downloaded"

    monkeypatch.setattr(pipeline, "process_book_downloads", fake_downloads)

    from script_scraper.conversion import format_converter

    def fake_convert(books, translate=True):
        for pending in books:
            if pending.status == "downloaded":
                pending.status = "converted"

    monkeypatch.setattr(format_converter, "process_book_conversions", fake_convert)

    rows, stats = pipeline._process_book_batch(
        [book],
        str(tmp_path),
        "Series",
        "Group",
        dry_run=False,
        translate=False,
        upload_drive=False,
        enable_ocean=True,
        enable_zlib=True,
        enable_libgen=True,
        drive_folder_id=None,
        credentials_path=None,
        token_path=None,
    )

    assert len(download_calls) == 2
    assert book.status == "completed"
    assert rows == [("Series", book)]
    assert stats["failed_count"] == 0


def test_process_book_batch_can_omit_series_from_query(monkeypatch, tmp_path):
    captured = {}

    def fake_downloads(books, directory, **kwargs):
        captured.update(kwargs)
        books[0].status = "downloaded"

    monkeypatch.setattr(pipeline, "process_book_downloads", fake_downloads)

    from script_scraper.conversion import format_converter

    def fake_convert(books, translate=True):
        for pending in books:
            if pending.status == "downloaded":
                pending.status = "converted"

    monkeypatch.setattr(format_converter, "process_book_conversions", fake_convert)

    pipeline._process_book_batch(
        [BookDownloadTask(title="supply chain security", number=1)],
        str(tmp_path),
        "Search",
        "Search",
        dry_run=False,
        translate=False,
        upload_drive=False,
        enable_ocean=True,
        enable_zlib=True,
        enable_libgen=True,
        drive_folder_id=None,
        credentials_path=None,
        token_path=None,
        append_series_to_query=False,
    )

    assert captured["series_name"] is None


def test_process_book_batch_dry_run_skips_work(monkeypatch, tmp_path):
    book = BookDownloadTask(title="Book", number=1)
    monkeypatch.setattr(pipeline, "process_book_downloads", lambda *a, **k: pytest.fail("no download"))

    rows, stats = pipeline._process_book_batch(
        [book],
        str(tmp_path),
        "Series",
        "Group",
        dry_run=True,
        translate=True,
        upload_drive=True,
        enable_ocean=True,
        enable_zlib=True,
        enable_libgen=True,
        drive_folder_id=None,
        credentials_path=None,
        token_path=None,
    )

    assert rows == [("Series", book)]
    assert stats == {}
    assert book.status == "pending"


def test_upload_books_to_drive_success(monkeypatch, tmp_path):
    book = BookDownloadTask(
        title="Book", number=1, status="converted", docx_path=str(tmp_path / "book.docx")
    )
    monkeypatch.setattr(
        "script_scraper.reporting.google_drive.upload_docx_to_series_folder",
        lambda *a, **k: "https://link",
    )

    pipeline._upload_books_to_drive([book], "Series", None, None, None)

    assert book.status == "completed"
    assert book.drive_link == "https://link"


def test_upload_books_to_drive_failure(monkeypatch, tmp_path):
    book = BookDownloadTask(
        title="Book", number=1, status="converted", docx_path=str(tmp_path / "book.docx")
    )

    def fail(*args, **kwargs):
        raise RuntimeError("drive down")

    monkeypatch.setattr("script_scraper.reporting.google_drive.upload_docx_to_series_folder", fail)

    pipeline._upload_books_to_drive([book], "Series", None, None, None)

    assert book.status == "upload_failed"
    assert "drive down" in book.error_message
