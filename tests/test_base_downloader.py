import pytest

from script_scraper.models import BookDownloadTask
from script_scraper.scrapers import base_downloader as bd


def test_sanitize_filename_strips_invalid_characters():
    assert bd.sanitize_filename('a<>:"/\\|?*b') == "ab"


def test_sanitize_filename_falls_back_to_book():
    assert bd.sanitize_filename("  ") == "book"


def test_build_search_query_uses_author_when_present():
    task = BookDownloadTask(title="Book", number=1, author="Author")
    assert bd.build_search_query(task, series_name="Series") == "Book Author"


def test_build_search_query_uses_series_without_author():
    task = BookDownloadTask(title="Book", number=1)
    assert bd.build_search_query(task, series_name="Series") == "Book Series"


def test_build_search_query_omits_empty_series():
    task = BookDownloadTask(title="Book", number=1)
    assert bd.build_search_query(task) == "Book"


def test_title_match_score_accepts_title_and_author():
    task = BookDownloadTask(title="The Catcher in the Rye", number=1, author="J. D. Salinger")
    assert bd.title_match_score("The Catcher in the Rye J. D. Salinger", task) > 0


def test_title_match_score_rejects_wrong_author():
    task = BookDownloadTask(title="The Catcher in the Rye", number=1, author="J. D. Salinger")
    assert bd.title_match_score("The Catcher in the Rye Someone Else", task) == -1


def test_title_match_score_rejects_unrelated_title():
    task = BookDownloadTask(title="The Catcher in the Rye", number=1)
    assert bd.title_match_score("A Different Book", task) == -1


def test_safe_download_filename_preserves_normal_name():
    task = BookDownloadTask(title="Book", number=1)
    assert bd.safe_download_filename("book.epub", task, "epub") == "book.epub"


def test_safe_download_filename_falls_back_to_title():
    task = BookDownloadTask(title="A Book", number=2)
    assert bd.safe_download_filename("", task, "pdf") == "2_A Book.pdf"


def test_safe_download_filename_uses_basename():
    task = BookDownloadTask(title="Book", number=1)
    assert bd.safe_download_filename("../../evil.epub", task, "epub") == "evil.epub"


def test_safe_download_filename_truncates_long_names():
    task = BookDownloadTask(title="Book", number=1)
    result = bd.safe_download_filename("x" * 300 + ".pdf", task, "pdf")

    assert result.endswith(".pdf")
    assert result.startswith("x")
    assert len(result.encode("utf-8")) <= bd.MAX_FILENAME_BYTES


def test_safe_download_filename_handles_multibyte_characters():
    task = BookDownloadTask(title="Book", number=1)
    result = bd.safe_download_filename("é" * 200 + ".pdf", task, "pdf")

    assert result.endswith(".pdf")
    assert len(result.encode("utf-8")) <= bd.MAX_FILENAME_BYTES


def test_extension_rank():
    assert bd.extension_rank("epub") == 0
    assert bd.extension_rank(".pdf") == 1
    assert bd.extension_rank("mobi") == 50
    assert bd.extension_rank(None) == 99


class FakeSource:
    name = "Fake"

    def __init__(self, result=True, error=None):
        self.result = result
        self.error = error

    def try_download(self, task, download_dir, series_name=None):
        if self.error:
            raise self.error
        return self.result


def test_fallback_chain_marks_downloaded(monkeypatch, tmp_path):
    monkeypatch.setattr(bd.time, "sleep", lambda *_: None)
    book = BookDownloadTask(title="Book", number=1)

    bd.run_fallback_chain([book], str(tmp_path), [FakeSource()], series_name="Series")

    assert book.status == "downloaded"
    assert book.download_source == "Fake"


def test_fallback_chain_marks_not_found(monkeypatch, tmp_path):
    monkeypatch.setattr(bd.time, "sleep", lambda *_: None)
    book = BookDownloadTask(title="Book", number=1)

    bd.run_fallback_chain([book], str(tmp_path), [FakeSource(result=False)], series_name="Series")

    assert book.status == "failed"
    assert book.download_source is None
    assert "not found" in book.error_message
    assert "Fake: not found" in book.error_message


def test_fallback_chain_records_source_exception(monkeypatch, tmp_path):
    monkeypatch.setattr(bd.time, "sleep", lambda *_: None)
    book = BookDownloadTask(title="Book", number=1)

    bd.run_fallback_chain(
        [book],
        str(tmp_path),
        [FakeSource(error=RuntimeError("network down"))],
        series_name="Series",
    )

    assert book.status == "failed"
    assert "Fake: network down" in book.error_message


def test_fallback_chain_ignores_non_pending_books(monkeypatch, tmp_path):
    monkeypatch.setattr(bd.time, "sleep", lambda *_: None)
    book = BookDownloadTask(title="Book", number=1, status="downloaded")

    bd.run_fallback_chain([book], str(tmp_path), [FakeSource()], series_name="Series")

    assert book.status == "downloaded"
