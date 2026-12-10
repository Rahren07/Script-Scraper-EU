import pytest

from script_scraper.models import BookDownloadTask
from script_scraper.scrapers import download_orchestrator as orchestrator


def test_build_default_sources_respects_flags():
    names = [source.name for source in orchestrator.build_default_sources()]
    assert names == ["LibGen", "Z-Library", "OceanOfPDF"]

    assert orchestrator.build_default_sources(enable_libgen=False, enable_zlib=False, enable_ocean=True)
    assert [s.name for s in orchestrator.build_default_sources(enable_ocean=False)] == [
        "LibGen",
        "Z-Library",
    ]
    assert orchestrator.build_default_sources(
        enable_libgen=False, enable_zlib=False, enable_ocean=False
    ) == []


def test_process_book_downloads_closes_sources(monkeypatch, tmp_path):
    closed = []

    class FakeSource:
        name = "Fake"

        def try_download(self, task, download_dir, series_name=None):
            return True

        def close(self):
            closed.append(self.name)

    source = FakeSource()
    monkeypatch.setattr(orchestrator, "build_default_sources", lambda **kwargs: [source])
    monkeypatch.setattr(orchestrator.time, "sleep", lambda *_: None)

    def fake_chain(books, download_dir, sources, series_name=None):
        books[0].status = "downloaded"

    monkeypatch.setattr(orchestrator, "run_fallback_chain", fake_chain)

    books = [BookDownloadTask(title="Book", number=1)]
    orchestrator.process_book_downloads(books, str(tmp_path), series_name="Series")

    assert books[0].status == "downloaded"
    assert closed == ["Fake"]


def test_process_book_downloads_requires_a_source(monkeypatch, tmp_path):
    monkeypatch.setattr(orchestrator, "build_default_sources", lambda **kwargs: [])

    with pytest.raises(ValueError, match="At least one download source"):
        orchestrator.process_book_downloads([], str(tmp_path))
