import re
import time
import requests
from bs4 import BeautifulSoup
from typing import List, Optional, Tuple

from backend.models.book_task import BookDownloadTask

COLLECTION_TITLE_PATTERN = re.compile(
    r"\b(collection|omnibus|box set|books \d+\s*-\s*\d+|novels \d+\s*-\s*\d+)\b",
    re.IGNORECASE,
)


def _is_collection_title(title: str) -> bool:
    return bool(COLLECTION_TITLE_PATTERN.search(title))


def _extract_books_from_h3(soup: BeautifulSoup) -> List[tuple[int, str, Optional[str]]]:
    entries: List[tuple[int, str, Optional[str]]] = []

    for h3 in soup.find_all("h3"):
        book_label = h3.get_text(" ", strip=True)
        match = re.search(r"Book\s+([\d\.]+)", book_label, re.IGNORECASE)
        if not match or "." in match.group(1):
            continue

        book_number = int(match.group(1))
        names: List[str] = []
        for span in h3.find_all_next("span", itemprop="name"):
            if span.find_previous("h3") is not h3:
                break
            name = span.get_text(" ", strip=True)
            if name:
                names.append(name)

        if not names:
            continue

        title = names[0]
        author = names[1] if len(names) > 1 else None
        if _is_collection_title(title):
            continue
        entries.append((book_number, title, author))

    return entries


def get_primary_books_from_goodreads(goodreads_url: str) -> Tuple[List[BookDownloadTask], str]:
    """
    Scrapes a Goodreads series link and returns all primary whole-number books.

    Only books labeled with whole numbers (Book 1, Book 2, ...) are included.
    Decimal entries such as Book 1.5 or Book 2.5 are skipped.
    Collection/omnibus compilations are skipped.
    """
    books: List[BookDownloadTask] = []
    series_name = "Unknown_Series"

    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/91.0.4472.124 Safari/537.36",
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/webp,*/*;q=0.8",
        "Accept-Language": "en-US,en;q=0.5",
    }

    print(f"[Goodreads] Fetching: {goodreads_url}")
    response = None
    for attempt in range(3):
        try:
            response = requests.get(goodreads_url, headers=headers, timeout=60)
            response.raise_for_status()
            break
        except Exception as exc:
            print(f"[Goodreads] Attempt {attempt + 1}/3 failed: {exc}")
            if attempt == 2:
                return books, series_name
            time.sleep(2 * (attempt + 1))

    if response is None:
        return books, series_name

    soup = BeautifulSoup(response.text, "html.parser")

    h1 = soup.find("h1")
    if h1:
        series_name = h1.get_text(" ", strip=True)
        if series_name.lower().endswith(" series"):
            series_name = series_name[:-7].strip()

    seen_numbers = set()
    for book_number, title, author in _extract_books_from_h3(soup):
        if book_number in seen_numbers:
            continue
        books.append(BookDownloadTask(title=title, number=book_number, author=author))
        seen_numbers.add(book_number)
        author_label = f" by {author}" if author else ""
        print(f"  -> Found Primary Book {book_number}: {title}{author_label}")

    books.sort(key=lambda book: book.number)
    return books, series_name
