import pytest

from script_scraper.tools import upload_drive as upload


def test_book_number_from_filename():
    assert upload._book_number_from_filename("12_Book.docx") == 12
    assert upload._book_number_from_filename("Book.docx") == 0


def test_title_from_filename():
    assert upload._title_from_filename("3_Some_Title.docx") == "3 Some Title"
    assert upload._title_from_filename("_OceanofPDF.com_Book.docx") == "Book"


def test_upload_series_folder_uploads_docx_files(monkeypatch, tmp_path):
    series_dir = tmp_path / "series"
    series_dir.mkdir()
    (series_dir / "1_One.docx").write_bytes(b"one")
    (series_dir / "2_Two.docx").write_bytes(b"two")
    credentials = tmp_path / "creds.json"
    credentials.write_text("{}")

    uploaded = []
    monkeypatch.setattr(
        upload,
        "upload_docx_to_series_folder",
        lambda path, series_name, **kwargs: uploaded.append(path) or f"https://link/{len(uploaded)}",
    )
    written = []
    monkeypatch.setattr(upload, "write_output_sheet", lambda path, rows: written.extend(rows))

    upload.upload_series_folder(
        "Series", str(series_dir), str(tmp_path / "out.xlsx"), credentials_path=str(credentials)
    )

    assert len(uploaded) == 2
    assert [book.drive_link for _, book in written] == ["https://link/1", "https://link/2"]
    assert all(book.status == "completed" for _, book in written)


def test_upload_series_folder_records_failures(monkeypatch, tmp_path):
    series_dir = tmp_path / "series"
    series_dir.mkdir()
    (series_dir / "1_One.docx").write_bytes(b"one")
    credentials = tmp_path / "creds.json"
    credentials.write_text("{}")

    def fail(*args, **kwargs):
        raise RuntimeError("upload failed")

    monkeypatch.setattr(upload, "upload_docx_to_series_folder", fail)
    written = []
    monkeypatch.setattr(upload, "write_output_sheet", lambda path, rows: written.extend(rows))

    upload.upload_series_folder(
        "Series", str(series_dir), str(tmp_path / "out.xlsx"), credentials_path=str(credentials)
    )

    assert written[0][1].status == "upload_failed"
    assert "upload failed" in written[0][1].error_message


def test_upload_series_folder_requires_directory(tmp_path):
    with pytest.raises(FileNotFoundError, match="Series folder not found"):
        upload.upload_series_folder("Series", str(tmp_path / "missing"), str(tmp_path / "out.xlsx"))


def test_upload_series_folder_requires_credentials(tmp_path):
    series_dir = tmp_path / "series"
    series_dir.mkdir()

    with pytest.raises(FileNotFoundError, match="Missing Google OAuth credentials"):
        upload.upload_series_folder(
            "Series", str(series_dir), str(tmp_path / "out.xlsx"), credentials_path=str(tmp_path / "nope.json")
        )


def test_upload_series_folder_reports_no_docx(monkeypatch, tmp_path, capsys):
    series_dir = tmp_path / "series"
    series_dir.mkdir()
    credentials = tmp_path / "creds.json"
    credentials.write_text("{}")
    monkeypatch.setattr(upload, "write_output_sheet", lambda *a: pytest.fail("should not write"))

    upload.upload_series_folder(
        "Series", str(series_dir), str(tmp_path / "out.xlsx"), credentials_path=str(credentials)
    )

    assert "No DOCX files found" in capsys.readouterr().out


def test_main_dispatches(monkeypatch, tmp_path):
    calls = []
    monkeypatch.setattr(upload, "upload_series_folder", lambda **kwargs: calls.append(kwargs))
    monkeypatch.setattr(
        upload.sys,
        "argv",
        ["script-scraper-upload", "--series-name", "S", "--series-dir", str(tmp_path), "--output", "out.xlsx"],
    )

    upload.main()

    assert calls[0]["series_name"] == "S"
    assert calls[0]["series_dir"] == str(tmp_path)
    assert calls[0]["output_path"] == "out.xlsx"


def test_main_reports_missing_directory(monkeypatch, capsys):
    def fail(**kwargs):
        raise FileNotFoundError("missing")

    monkeypatch.setattr(upload, "upload_series_folder", fail)
    monkeypatch.setattr(
        upload.sys,
        "argv",
        ["script-scraper-upload", "--series-name", "S", "--series-dir", "missing"],
    )

    with pytest.raises(SystemExit) as excinfo:
        upload.main()

    assert excinfo.value.code == 1
    assert "Error: missing" in capsys.readouterr().err
