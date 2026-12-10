from pathlib import Path

import requests

from script_scraper.models import BookDownloadTask
from script_scraper.scrapers import libgen_downloader as libgen

TABLE_HTML = """
<table>
  <tr>
    <td>1</td>
    <td>Author Name</td>
    <td><a href="/edition.php?id=1">The Book Title</a></td>
    <td>epub</td>
    <td><a href="/ads.php?md5=0123456789abcdef0123456789abcdef">123456</a></td>
  </tr>
</table>
"""


class FakeResponse:
    def __init__(self, text="", status_code=200, headers=None, url="https://libgen.li/item", chunks=None):
        self.text = text
        self.status_code = status_code
        self.headers = headers or {}
        self.url = url
        self._chunks = chunks or []

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(f"HTTP {self.status_code}")

    def iter_content(self, chunk_size=1):
        for chunk in self._chunks:
            yield chunk


class FakeSession:
    def __init__(self, response):
        self.response = response

    def get(self, url, **kwargs):
        return self.response


def test_parse_results_extracts_md5_title_and_extension():
    results = libgen.LibGenDownloader()._parse_results(TABLE_HTML, "https://libgen.li")

    assert results == [
        {
            "title": "The Book Title",
            "author": "Author Name",
            "extension": "epub",
            "md5": "0123456789abcdef0123456789abcdef",
            "detail_url": "https://libgen.li/ads.php?md5=0123456789abcdef0123456789abcdef",
        }
    ]


def test_rank_results_prefers_epub_and_filters_mismatches():
    task = BookDownloadTask(title="The Catcher in the Rye", number=1, author="J. D. Salinger")
    items = [
        {"title": "The Catcher in the Rye", "author": "J. D. Salinger", "extension": "mobi"},
        {"title": "The Catcher in the Rye", "author": "J. D. Salinger", "extension": "epub"},
        {"title": "Unrelated", "author": "Nobody", "extension": "pdf"},
    ]

    ranked = libgen.LibGenDownloader()._rank_results(items, task, None)

    assert [item["extension"] for item in ranked] == ["epub", "mobi"]


def test_resolve_direct_url_prefers_get_php_link():
    response = FakeResponse(text='<a href="/get.php?md5=abc&key=1">Download</a>')
    downloader = libgen.LibGenDownloader()
    downloader.session = FakeSession(response)

    assert downloader._resolve_direct_url("abc") == "https://libgen.li/get.php?md5=abc&key=1"


def test_download_file_writes_content(monkeypatch, tmp_path):
    response = FakeResponse(
        headers={"Content-Disposition": 'filename="book.epub"'},
        chunks=[b"book-bytes"],
    )
    downloader = libgen.LibGenDownloader()
    downloader.session = FakeSession(response)
    task = BookDownloadTask(title="Book", number=1)

    assert downloader._download_file("https://libgen.li/file", task, str(tmp_path), "epub")
    assert task.source_path == str(tmp_path / "book.epub")
    assert task.source_format == "epub"
    assert Path(task.source_path).read_bytes() == b"book-bytes"


def test_download_file_truncates_long_suggested_name(tmp_path):
    long_name = "x" * 300 + ".pdf"
    response = FakeResponse(
        headers={"Content-Disposition": f'filename="{long_name}"'},
        chunks=[b"pdf-bytes"],
    )
    downloader = libgen.LibGenDownloader()
    downloader.session = FakeSession(response)
    task = BookDownloadTask(title="Book", number=1)

    assert downloader._download_file("https://libgen.li/file", task, str(tmp_path), "pdf")
    assert task.source_path is not None
    assert Path(task.source_path).is_file()
    assert len(Path(task.source_path).name.encode("utf-8")) <= 240


def test_download_file_rejects_empty_response(tmp_path):
    response = FakeResponse(chunks=[])
    downloader = libgen.LibGenDownloader()
    downloader.session = FakeSession(response)
    task = BookDownloadTask(title="Book", number=1)

    assert not downloader._download_file("https://libgen.li/file", task, str(tmp_path), "epub")
    assert task.source_path is None


def test_download_file_detects_pdf_magic_bytes(tmp_path):
    response = FakeResponse(chunks=[b"%PDF-1.7 data"])
    downloader = libgen.LibGenDownloader()
    downloader.session = FakeSession(response)
    task = BookDownloadTask(title="Book", number=1)

    assert downloader._download_file("https://libgen.li/file", task, str(tmp_path), "")
    assert task.source_format == "pdf"


def test_try_download_uses_ranked_result(monkeypatch, tmp_path):
    downloader = libgen.LibGenDownloader(mirrors=["https://mirror.example"])
    item = {
        "title": "Book",
        "author": "Author",
        "extension": "epub",
        "md5": "a" * 32,
        "detail_url": "https://mirror.example/item",
    }
    monkeypatch.setattr(downloader, "_search_on_mirror", lambda base, query: [item])
    monkeypatch.setattr(downloader, "_rank_results", lambda results, task, series: results)
    monkeypatch.setattr(downloader, "_resolve_direct_url", lambda md5, detail: "https://x/file.epub")
    monkeypatch.setattr(downloader, "_download_file", lambda url, task, directory, ext: True)

    task = BookDownloadTask(title="Book", number=1, author="Author")
    assert downloader.try_download(task, str(tmp_path)) is True
