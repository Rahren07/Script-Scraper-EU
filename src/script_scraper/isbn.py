"""ISBN normalisation and bibliographic lookup."""

from __future__ import annotations

import re
import time
from typing import List, Optional, Tuple

import requests


def normalize_isbn(raw: str) -> str:
    """Strip hyphens/spaces and validate as ISBN-10 or ISBN-13."""
    isbn = re.sub(r"[\s-]", "", str(raw or "")).upper()
    if not re.fullmatch(r"\d{13}|\d{9}[\dX]", isbn):
        raise ValueError(f"Invalid ISBN: {raw!r} (expected 10 or 13 digits)")
    return isbn


def _resolve_isbn_openlibrary(isbn: str) -> Optional[Tuple[str, Optional[str]]]:
    resp = requests.get(
        "https://openlibrary.org/api/books",
        params={"bibkeys": f"ISBN:{isbn}", "format": "json", "jscmd": "data"},
        timeout=20,
    )
    resp.raise_for_status()
    data = resp.json().get(f"ISBN:{isbn}") or {}
    title = (data.get("title") or "").strip()
    if not title:
        return None
    authors = [a.get("name", "").strip() for a in data.get("authors") or [] if a.get("name")]
    return title, (authors[0] if authors else None)


def _resolve_isbn_openlibrary_search(isbn: str) -> Optional[Tuple[str, Optional[str]]]:
    resp = requests.get(
        "https://openlibrary.org/search.json",
        params={"q": f"isbn:{isbn}", "limit": 1},
        timeout=20,
    )
    resp.raise_for_status()
    docs = resp.json().get("docs") or []
    if not docs:
        return None
    title = (docs[0].get("title") or "").strip()
    if not title:
        return None
    authors = docs[0].get("author_name") or []
    return title, (authors[0] if authors else None)


def _resolve_isbn_google_books(isbn: str) -> Optional[Tuple[str, Optional[str]]]:
    resp = requests.get(
        "https://www.googleapis.com/books/v1/volumes",
        params={"q": f"isbn:{isbn}", "maxResults": 1},
        timeout=20,
    )
    resp.raise_for_status()
    items = resp.json().get("items") or []
    if not items:
        return None
    info = items[0].get("volumeInfo") or {}
    title = (info.get("title") or "").strip()
    if not title:
        return None
    authors = [a.strip() for a in info.get("authors") or [] if a and a.strip()]
    return title, (authors[0] if authors else None)


def _resolve_isbn_libgen(isbn: str) -> Optional[Tuple[str, Optional[str]]]:
    """
    Derive title + author by searching LibGen for the ISBN itself.

    Used when bibliographic services lack the ISBN or rate-limit (429).
    LibGen returns empty pages when queried too quickly, so retry with backoff.
    """
    from script_scraper.scrapers.libgen_downloader import LibGenDownloader

    downloader = LibGenDownloader()
    try:
        for attempt in range(2):
            for mirror in downloader.mirrors:
                try:
                    results = downloader._search_on_mirror(mirror, isbn)
                except Exception:
                    continue
                for item in results:
                    title = (item.get("title") or "").strip()
                    if title and not re.fullmatch(r"[\dXx;,\s-]+", title):
                        author = (item.get("author") or "").strip() or None
                        return title, author
            time.sleep(4 + attempt * 4)
        return None
    finally:
        downloader.close()


def resolve_isbn_metadata(isbn: str) -> Tuple[str, Optional[str]]:
    """Look up title + primary author for an ISBN (Open Library, Google Books, then LibGen)."""
    errors: List[str] = []
    for label, resolver in (
        ("Open Library", _resolve_isbn_openlibrary),
        ("Open Library search", _resolve_isbn_openlibrary_search),
        ("LibGen ISBN search", _resolve_isbn_libgen),
        ("Google Books", _resolve_isbn_google_books),
    ):
        try:
            result = resolver(isbn)
        except Exception as exc:
            errors.append(f"{label}: {exc}")
            continue
        if result:
            print(f"[ISBN] {isbn} resolved via {label}: {result[0]} — {result[1] or '(no author)'}")
            return result
        errors.append(f"{label}: no match")
    raise ValueError(f"Could not resolve ISBN {isbn}: " + " | ".join(errors))
