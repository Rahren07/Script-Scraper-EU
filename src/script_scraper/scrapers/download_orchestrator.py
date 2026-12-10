"""Multi-source book download orchestrator.

Order: LibGen → Z-Library → OceanOfPDF → mark as not found
"""

from __future__ import annotations

import time
from typing import List, Optional, Sequence

from script_scraper.models import BookDownloadTask
from script_scraper.scrapers.base_downloader import BookSourceDownloader, run_fallback_chain
from script_scraper.scrapers.libgen_downloader import LibGenDownloader
from script_scraper.scrapers.ocean_downloader import OceanOfPdfDownloader
from script_scraper.scrapers.zlib_downloader import ZLibraryDownloader


def build_default_sources(
    enable_ocean: bool = True,
    enable_zlib: bool = True,
    enable_libgen: bool = True,
) -> List[BookSourceDownloader]:
    sources: List[BookSourceDownloader] = []
    if enable_libgen:
        sources.append(LibGenDownloader())
    if enable_zlib:
        sources.append(ZLibraryDownloader())
    if enable_ocean:
        sources.append(OceanOfPdfDownloader())
    return sources


def process_book_downloads(
    books: Sequence[BookDownloadTask],
    download_dir: str,
    series_name: Optional[str] = None,
    enable_ocean: bool = True,
    enable_zlib: bool = True,
    enable_libgen: bool = True,
) -> None:
    """
    Download pending books using the fallback chain.
    Closes long-lived browser/HTTP sessions when finished.
    """
    sources = build_default_sources(
        enable_ocean=enable_ocean,
        enable_zlib=enable_zlib,
        enable_libgen=enable_libgen,
    )
    if not sources:
        raise ValueError("At least one download source must be enabled.")

    try:
        run_fallback_chain(books, download_dir, sources, series_name=series_name)
        # Small pause between books is handled in run_fallback_chain consumers;
        # keep a brief cool-down after the whole series session.
        time.sleep(0.5)
    finally:
        for source in sources:
            closer = getattr(source, "close", None)
            if callable(closer):
                try:
                    closer()
                except Exception:
                    pass
