from script_scraper.scrapers import goodreads_series as gr

HTML = """
<html><body>
<h1>My Series Series</h1>
<h3>Book 1</h3>
<span itemprop="name">First Book</span>
<span itemprop="name">Author One</span>
<h3>Book 1.5</h3>
<span itemprop="name">Novella</span>
<h3>Book 2</h3>
<span itemprop="name">Second Book</span>
<h3>Book 3</h3>
<span itemprop="name">Complete Collection</span>
<h3>Book 1</h3>
<span itemprop="name">First Book Duplicate</span>
</body></html>
"""


class FakeResponse:
    def __init__(self, text):
        self.text = text

    def raise_for_status(self):
        return None


def test_is_collection_title():
    assert gr._is_collection_title("The Complete Collection")
    assert gr._is_collection_title("Books 1-3")
    assert not gr._is_collection_title("A Normal Novel")


def test_extract_books_from_h3_skips_decimals_and_collections():
    from bs4 import BeautifulSoup

    entries = gr._extract_books_from_h3(BeautifulSoup(HTML, "html.parser"))

    assert entries == [
        (1, "First Book", "Author One"),
        (2, "Second Book", None),
        (1, "First Book Duplicate", None),
    ]


def test_get_primary_books_strips_series_suffix_and_deduplicates(monkeypatch):
    monkeypatch.setattr(gr.requests, "get", lambda *a, **k: FakeResponse(HTML))

    books, series_name = gr.get_primary_books_from_goodreads(
        "https://www.goodreads.com/series/1"
    )

    assert series_name == "My Series"
    assert [book.number for book in books] == [1, 2]
    assert books[0].author == "Author One"


def test_get_primary_books_returns_empty_after_failures(monkeypatch):
    def failing_get(*args, **kwargs):
        raise RuntimeError("network down")

    monkeypatch.setattr(gr.requests, "get", failing_get)
    monkeypatch.setattr(gr.time, "sleep", lambda *_: None)

    books, series_name = gr.get_primary_books_from_goodreads("https://example.com/series")

    assert books == []
    assert series_name == "Unknown_Series"
