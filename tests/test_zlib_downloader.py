from pathlib import Path

from script_scraper.models import BookDownloadTask
from script_scraper.scrapers import zlib_downloader as zlib


def test_absolute_url_handles_relative_and_absolute_paths():
    assert zlib._absolute_url("https://z-library.sk", "/book/1") == "https://z-library.sk/book/1"
    assert zlib._absolute_url("https://z-library.sk", "book/1") == "https://z-library.sk/book/1"
    assert zlib._absolute_url("https://z-library.sk", "https://other/book") == "https://other/book"


def test_rank_cards_filters_and_sorts():
    task = BookDownloadTask(title="The Catcher in the Rye", number=1, author="J. D. Salinger")
    cards = [
        {"title": "The Catcher in the Rye", "author": "J. D. Salinger", "extension": "mobi", "quality": "1"},
        {"title": "The Catcher in the Rye", "author": "J. D. Salinger", "extension": "epub", "quality": "5"},
        {"title": "Unrelated", "author": "Nobody", "extension": "pdf", "quality": "5"},
    ]

    ranked = zlib._rank_cards(cards, task, None)

    assert [card["extension"] for card in ranked] == ["epub", "mobi"]


class FakeDownload:
    def __init__(self, filename="file.epub", raise_on_save=False):
        self.suggested_filename = filename
        self.raise_on_save = raise_on_save
        self.saved_path = None

    def save_as(self, path):
        if self.raise_on_save:
            raise RuntimeError("cancelled")
        self.saved_path = path
        Path(path).write_bytes(b"content")

    def path(self):
        return None


def test_save_download_uses_suggested_filename(tmp_path):
    task = BookDownloadTask(title="Book", number=1)

    assert zlib._save_download(FakeDownload("book.epub"), task, str(tmp_path), None)
    assert task.source_path == str(tmp_path / "book.epub")
    assert task.source_format == "epub"


def test_save_download_rejects_unsupported_extension(tmp_path):
    task = BookDownloadTask(title="Book", number=1)

    assert not zlib._save_download(FakeDownload("book.mobi"), task, str(tmp_path), None)
    assert task.source_path is None


def test_save_download_handles_cancelled_save(monkeypatch, tmp_path):
    task = BookDownloadTask(title="Book", number=1)
    temp_file = tmp_path / "temp.epub"
    temp_file.write_bytes(b"temp")

    class CancelledDownload(FakeDownload):
        def path(self):
            return str(temp_file)

    assert zlib._save_download(CancelledDownload(raise_on_save=True), task, str(tmp_path), "epub")
    assert Path(task.source_path).read_bytes() == b"temp"


class FakeLocator:
    def __init__(self, count):
        self._count = count

    def count(self):
        return self._count


class FakeMirrorPage:
    def __init__(self, pages):
        self.pages = pages
        self.current = pages[next(iter(pages))]
        self.visited = []

    def goto(self, url, **kwargs):
        self.visited.append(url)
        self.current = self.pages[url]
        return None

    def title(self):
        return self.current["title"]

    @property
    def url(self):
        return self.current["url"]

    def locator(self, selector):
        return FakeLocator(self.current["counts"].get(selector, 0))

    def wait_for_timeout(self, milliseconds):
        return None

    def wait_for_function(self, *args, **kwargs):
        return None


def test_looks_like_zlibrary_accepts_real_markers():
    page = FakeMirrorPage(
        {
            "https://good.example": {
                "title": "Z-Library",
                "url": "https://good.example/",
                "counts": {"input[name='q']": 1},
            }
        }
    )
    assert zlib._looks_like_zlibrary(page)


def test_looks_like_zlibrary_rejects_parked_domain():
    page = FakeMirrorPage(
        {
            "https://parked.example": {
                "title": "z-library.se",
                "url": "chrome-error://chromewebdata/",
                "counts": {},
            }
        }
    )
    assert not zlib._looks_like_zlibrary(page)


def test_pick_working_mirror_skips_parked_domain():
    pages = {
        "https://parked.example": {
            "title": "z-library.se",
            "url": "chrome-error://chromewebdata/",
            "counts": {},
        },
        "https://good.example": {
            "title": "Z-Library",
            "url": "https://good.example/",
            "counts": {"form[action*='/s/']": 1},
        },
    }
    page = FakeMirrorPage(pages)
    downloader = zlib.ZLibraryDownloader(mirrors=list(pages))

    assert downloader._pick_working_mirror(page) == "https://good.example"
    assert page.visited == list(pages)


def test_pick_working_mirror_returns_none_when_all_invalid():
    pages = {
        "https://parked.example": {
            "title": "z-library.se",
            "url": "https://parked.example/",
            "counts": {},
        }
    }
    page = FakeMirrorPage(pages)
    downloader = zlib.ZLibraryDownloader(mirrors=list(pages))

    assert downloader._pick_working_mirror(page) is None


def test_close_is_idempotent():
    downloader = zlib.ZLibraryDownloader()
    downloader.close()
    downloader.close()
