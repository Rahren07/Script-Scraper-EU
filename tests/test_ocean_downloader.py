from pathlib import Path

import pytest

from script_scraper.scrapers import ocean_downloader as ocean


class FakePage:
    def __init__(self, url="https://oceanofpdf.com/book", links=None):
        self.url = url
        self._links = links or []

    def evaluate(self, expression):
        return self._links

    def locator(self, selector):
        return self

    @property
    def first(self):
        return self

    def wait_for(self, state, timeout):
        return None

    def wait_for_timeout(self, milliseconds):
        return None


class FakeResponse:
    def __init__(self, text):
        self._text = text

    def text(self):
        return self._text


def test_cdn_candidate_accepts_only_oceanofpdf_file_hosts():
    assert (
        ocean._cdn_candidate("https://oceanofpdf.com/book", "https://fs1.oceanofpdf.com/a.epub?x=1")
        == "https://fs1.oceanofpdf.com/a.epub?x=1"
    )
    assert ocean._cdn_candidate("https://oceanofpdf.com/book", "https://evil.example/a.epub") is None
    assert ocean._cdn_candidate("https://oceanofpdf.com/book", None) is None


def test_meta_refresh_url_extracts_target():
    assert (
        ocean._meta_refresh_url("0; url=https://fs2.oceanofpdf.com/a.epub")
        == "https://fs2.oceanofpdf.com/a.epub"
    )
    assert ocean._meta_refresh_url("no refresh here") is None


def test_cdn_from_responses_reads_body():
    page = FakePage()
    responses = [FakeResponse('<a href="https://fs3.oceanofpdf.com/x.epub">')]

    assert ocean._cdn_from_responses(page, responses) == "https://fs3.oceanofpdf.com/x.epub"


def test_cdn_from_responses_ignores_unreadable_response():
    page = FakePage()

    class Broken:
        def text(self):
            raise RuntimeError("gone")

    assert ocean._cdn_from_responses(page, [Broken()]) is None


def test_save_download_bytes_validates_payload(tmp_path):
    path = tmp_path / "book.epub"
    ocean._save_download_bytes(b"x" * 2048, str(path))
    assert path.read_bytes() == b"x" * 2048

    with pytest.raises(RuntimeError, match="HTML/empty"):
        ocean._save_download_bytes(b"<html>" + b"x" * 2048, str(tmp_path / "bad.epub"))

    with pytest.raises(RuntimeError, match="HTML/empty"):
        ocean._save_download_bytes(b"short", str(tmp_path / "tiny.epub"))


def test_collect_search_links_returns_anchors():
    links = [{"href": "https://oceanofpdf.com/authors/a/b", "text": "Book"}]
    assert ocean._collect_search_links(FakePage(links=links)) == links


def test_downloader_close_is_idempotent():
    downloader = ocean.OceanOfPdfDownloader()
    downloader.close()
    downloader.close()
