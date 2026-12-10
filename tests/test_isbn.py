import pytest

from script_scraper import isbn as isbn_module


class FakeResponse:
    def __init__(self, payload):
        self._payload = payload

    def raise_for_status(self):
        return None

    def json(self):
        return self._payload


def test_normalize_isbn_strips_separators_and_uppercases_x():
    assert isbn_module.normalize_isbn("978-0-316-76948-8") == "9780316769488"
    assert isbn_module.normalize_isbn("0 8044 2957 x") == "080442957X"


@pytest.mark.parametrize("value", ["", "123", "978031676948", "97803167694881", "abcdefghij"])
def test_normalize_isbn_rejects_invalid_values(value):
    with pytest.raises(ValueError, match="Invalid ISBN"):
        isbn_module.normalize_isbn(value)


def test_openlibrary_resolver_returns_title_and_author(monkeypatch):
    monkeypatch.setattr(
        isbn_module.requests,
        "get",
        lambda *a, **k: FakeResponse(
            {"ISBN:9780316769488": {"title": "The Catcher in the Rye", "authors": [{"name": "J. D. Salinger"}]}}
        ),
    )

    assert isbn_module._resolve_isbn_openlibrary("9780316769488") == (
        "The Catcher in the Rye",
        "J. D. Salinger",
    )


def test_openlibrary_resolver_returns_none_without_title(monkeypatch):
    monkeypatch.setattr(isbn_module.requests, "get", lambda *a, **k: FakeResponse({}))
    assert isbn_module._resolve_isbn_openlibrary("9780316769488") is None


def test_openlibrary_search_resolver(monkeypatch):
    monkeypatch.setattr(
        isbn_module.requests,
        "get",
        lambda *a, **k: FakeResponse({"docs": [{"title": "Book", "author_name": ["Author"]}]}),
    )

    assert isbn_module._resolve_isbn_openlibrary_search("9780316769488") == ("Book", "Author")


def test_google_books_resolver(monkeypatch):
    monkeypatch.setattr(
        isbn_module.requests,
        "get",
        lambda *a, **k: FakeResponse(
            {"items": [{"volumeInfo": {"title": "Book", "authors": ["Author"]}}]}
        ),
    )

    assert isbn_module._resolve_isbn_google_books("9780316769488") == ("Book", "Author")


def test_resolve_isbn_metadata_returns_first_match(monkeypatch):
    calls = []

    def fake_openlibrary(isbn):
        calls.append("openlibrary")
        return None

    def fake_search(isbn):
        calls.append("search")
        return ("Found", "Author")

    monkeypatch.setattr(isbn_module, "_resolve_isbn_openlibrary", fake_openlibrary)
    monkeypatch.setattr(isbn_module, "_resolve_isbn_openlibrary_search", fake_search)

    assert isbn_module.resolve_isbn_metadata("9780316769488") == ("Found", "Author")
    assert calls == ["openlibrary", "search"]


def test_resolve_isbn_metadata_reports_all_failures(monkeypatch):
    def failing(isbn):
        raise RuntimeError("boom")

    def missing(isbn):
        return None

    monkeypatch.setattr(isbn_module, "_resolve_isbn_openlibrary", failing)
    monkeypatch.setattr(isbn_module, "_resolve_isbn_openlibrary_search", missing)
    monkeypatch.setattr(isbn_module, "_resolve_isbn_libgen", missing)
    monkeypatch.setattr(isbn_module, "_resolve_isbn_google_books", missing)

    with pytest.raises(ValueError) as excinfo:
        isbn_module.resolve_isbn_metadata("9780316769488")

    message = str(excinfo.value)
    assert "Open Library: boom" in message
    assert "Google Books: no match" in message
