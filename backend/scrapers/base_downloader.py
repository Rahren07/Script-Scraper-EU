"""Shared helpers and interface for book download sources."""

from __future__ import annotations

import os
import re
import time
from abc import ABC, abstractmethod
from typing import List, Optional, Sequence

from backend.models.book_task import BookDownloadTask


PREFERRED_EXTENSIONS = ("epub", "pdf")


def sanitize_filename(name: str) -> str:
    invalid_chars = '<>:"/\\|?*'
    for char in invalid_chars:
        name = name.replace(char, "")
    return name.strip() or "book"


def build_search_query(task: BookDownloadTask, series_name: Optional[str] = None) -> str:
    parts = [task.title]
    if task.author:
        parts.append(task.author)
    elif series_name:
        parts.append(series_name)
    return " ".join(part for part in parts if part).strip()


def title_match_score(candidate: str, task: BookDownloadTask, series_name: Optional[str] = None) -> int:
    haystack = candidate.lower()
    title_words = [w for w in re.split(r"\W+", task.title.lower()) if len(w) > 2]
    author_words = [w for w in re.split(r"\W+", (task.author or "").lower()) if len(w) > 2]
    series_words = [w for w in re.split(r"\W+", (series_name or "").lower()) if len(w) > 2]

    title_hits = sum(1 for word in title_words if word in haystack)
    if title_words and title_hits < max(1, len(title_words) // 2):
        return -1

    author_hits = sum(1 for word in author_words if word in haystack)
    if author_words and author_hits == 0:
        return -1

    score = title_hits * 3
    score += author_hits * 4
    score += sum(1 for word in series_words if word in haystack)
    return score


def extension_rank(extension: Optional[str]) -> int:
    if not extension:
        return 99
    ext = extension.lower().lstrip(".")
    try:
        return PREFERRED_EXTENSIONS.index(ext)
    except ValueError:
        return 50


class BookSourceDownloader(ABC):
    """One download source in the LibGen → Z-Library → OceanOfPDF chain."""

    name: str = "source"

    @abstractmethod
    def try_download(
        self,
        task: BookDownloadTask,
        download_dir: str,
        series_name: Optional[str] = None,
    ) -> bool:
        """
        Attempt to download one book.

        Returns True on success (task.source_path / source_format / download_source set).
        Returns False when this source cannot provide the book.
        """


def run_fallback_chain(
    books: Sequence[BookDownloadTask],
    download_dir: str,
    sources: Sequence[BookSourceDownloader],
    series_name: Optional[str] = None,
) -> None:
    """
    For each pending book, try sources in order until one succeeds.
    Mark as failed / not found when all sources fail.
    """
    os.makedirs(download_dir, exist_ok=True)
    pending = [book for book in books if book.status == "pending"]
    if not pending:
        return

    source_names = " → ".join(source.name for source in sources)
    print(f"[DOWNLOAD] Fallback chain: {source_names} ({len(pending)} books)")

    for index, book in enumerate(pending, start=1):
        print(f"\n[DOWNLOAD] Book {index}/{len(pending)}: {book.title}")
        succeeded = False
        errors: List[str] = []

        for source in sources:
            print(f"[DOWNLOAD] Trying {source.name}...")
            try:
                if source.try_download(book, download_dir, series_name=series_name):
                    book.download_source = source.name
                    book.status = "downloaded"
                    succeeded = True
                    print(
                        f"[DOWNLOAD] [{book.title}] Found on {source.name} "
                        f"({book.source_format})"
                    )
                    break
                errors.append(f"{source.name}: not found")
                print(f"[DOWNLOAD] [{book.title}] Not found on {source.name}")
            except Exception as exc:
                errors.append(f"{source.name}: {exc}")
                print(f"[DOWNLOAD] [{book.title}] {source.name} error: {exc}")

        if not succeeded:
            book.status = "failed"
            book.download_source = None
            book.error_message = "not found | " + " | ".join(errors)
            print(f"[DOWNLOAD] [{book.title}] Marked as not found.")

        if index < len(pending):
            time.sleep(1.5)
