from script_scraper.models import BookDownloadTask


def test_book_task_defaults():
    task = BookDownloadTask(title="Book", number=1)
    assert task.author is None
    assert task.status == "pending"
    assert task.source_path is None
    assert task.source_format is None
    assert task.download_source is None
    assert task.docx_path is None
    assert task.used_ocr is False
    assert task.detected_language is None
    assert task.translated is False
    assert task.message is None
    assert task.drive_link is None
    assert task.error_message is None


def test_pdf_path_getter_only_for_pdf_source():
    task = BookDownloadTask(title="Book", number=1, source_path="/tmp/a.epub", source_format="epub")
    assert task.pdf_path is None

    task.source_path = "/tmp/a.pdf"
    task.source_format = "pdf"
    assert task.pdf_path == "/tmp/a.pdf"


def test_pdf_path_setter_sets_format():
    task = BookDownloadTask(title="Book", number=1)
    task.pdf_path = "/tmp/a.pdf"
    assert task.source_path == "/tmp/a.pdf"
    assert task.source_format == "pdf"
    assert task.pdf_path == "/tmp/a.pdf"


def test_pdf_path_setter_with_none_clears_path():
    task = BookDownloadTask(title="Book", number=1, source_path="/tmp/a.pdf", source_format="pdf")
    task.pdf_path = None
    assert task.source_path is None
    assert task.pdf_path is None
