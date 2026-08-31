"""OceanOfPDF download source."""

from __future__ import annotations

import os
import re
import time
import urllib.parse
from typing import List, Optional

from playwright.sync_api import Browser, BrowserContext, Page, Playwright, sync_playwright

from backend.models.book_task import BookDownloadTask
from backend.scrapers.base_downloader import (
    BookSourceDownloader,
    build_search_query,
    sanitize_filename,
    title_match_score,
)
from backend.scrapers.browser_guard import configure_browser_context, default_ocean_allowed_hosts


def _headless_enabled() -> bool:
    # OceanOfPDF serves empty/blocked pages to headless browsers.
    return os.environ.get("PLAYWRIGHT_HEADLESS", "0") == "1"


def _launch_browser(playwright: Playwright, headless: bool) -> Browser:
    channel = os.environ.get("PLAYWRIGHT_CHANNEL", "chrome")
    launch_kwargs = {
        "headless": headless,
        "args": [
            "--disable-blink-features=AutomationControlled",
            "--disable-dev-shm-usage",
        ],
    }
    if channel:
        launch_kwargs["channel"] = channel
    try:
        return playwright.chromium.launch(**launch_kwargs)
    except Exception:
        launch_kwargs.pop("channel", None)
        return playwright.chromium.launch(**launch_kwargs)


def _create_context(browser: Browser, page: Optional[Page] = None) -> BrowserContext:
    context = browser.new_context(accept_downloads=True)
    if page is not None:
        configure_browser_context(
            context,
            page,
            allowed_hosts=default_ocean_allowed_hosts(),
            page_host="oceanofpdf.com",
        )
    return context


def _wait_for_cloudflare(page: Page) -> None:
    try:
        title = page.title()
        if "Just a moment" in title or "Attention Required" in title:
            page.wait_for_function(
                "() => !document.title.includes('Just a moment') && !document.title.includes('Attention Required')",
                timeout=45_000,
            )
    except Exception:
        pass
    try:
        page.wait_for_load_state("domcontentloaded", timeout=15_000)
    except Exception:
        pass
    page.wait_for_timeout(1000)


def _find_download_form(page: Page, extension: str):
    return page.locator("form[action*='Fetching_Resource.php']").filter(
        has=page.locator(f"input[name='filename'][value$='.{extension}']")
    ).first


def _submit_download_form(
    page: Page,
    form,
    task: BookDownloadTask,
    download_dir: str,
    extension: str,
) -> bool:
    safe_title = sanitize_filename(task.title)
    fallback_name = f"{task.number}_{safe_title}.{extension}"

    form.evaluate("form => form.removeAttribute('target')")
    with page.expect_download(timeout=120_000) as download_info:
        form.evaluate("form => form.submit()")

    download = download_info.value
    suggested = download.suggested_filename or fallback_name
    if not suggested.lower().endswith(f".{extension}"):
        suggested = fallback_name

    file_path = os.path.join(download_dir, suggested)
    download.save_as(file_path)

    task.source_path = file_path
    task.source_format = extension
    return True


def _try_extension_download(
    page: Page,
    task: BookDownloadTask,
    download_dir: str,
    extension: str,
) -> bool:
    form = _find_download_form(page, extension)
    if form.count() == 0:
        return False

    print(f"[OceanOfPDF] [{task.title}] Found {extension.upper()} download form.")
    try:
        return _submit_download_form(page, form, task, download_dir, extension)
    except Exception as exc:
        print(f"[OceanOfPDF] [{task.title}] {extension.upper()} download failed: {exc}")
        return False


def _collect_search_links(page: Page) -> List[dict]:
    page.wait_for_timeout(12_000)
    return page.evaluate(
        """
        () => {
            const links = Array.from(document.querySelectorAll("a"));
            return links.map(a => ({
                href: a.href,
                text: a.innerText.trim()
            }));
        }
        """
    )


def _download_book_with_page(
    page: Page,
    task: BookDownloadTask,
    download_dir: str,
    series_name: Optional[str] = None,
) -> bool:
    search_text = build_search_query(task, series_name)
    query = urllib.parse.quote(search_text)
    search_url = f"https://oceanofpdf.com/?s={query}"

    print(f"[OceanOfPDF] [{task.title}] Searching: {search_text}")
    page.goto(search_url, wait_until="domcontentloaded", timeout=60_000)
    _wait_for_cloudflare(page)

    links_data = _collect_search_links(page)

    book_links = []
    for item in links_data:
        text = item["text"]
        href = item["href"]
        if not href or "oceanofpdf.com/authors/" not in href:
            continue
        if len(text) <= 5:
            continue
        score = title_match_score(text, task, series_name)
        if score >= 0:
            if href not in [link["href"] for link in book_links]:
                book_links.append({"href": href, "text": text, "score": score})

    book_links.sort(key=lambda link: link["score"], reverse=True)

    if not book_links:
        print(f"[OceanOfPDF] [{task.title}] No search results found.")
        return False

    target_url = book_links[0]["href"]
    print(f"[OceanOfPDF] [{task.title}] Navigating to {target_url}")
    page.goto(target_url, wait_until="domcontentloaded", timeout=60_000)
    _wait_for_cloudflare(page)

    if _try_extension_download(page, task, download_dir, "epub"):
        return True
    if _try_extension_download(page, task, download_dir, "pdf"):
        return True

    print(f"[OceanOfPDF] [{task.title}] Could not find EPUB or PDF download form.")
    return False


class OceanOfPdfDownloader(BookSourceDownloader):
    name = "OceanOfPDF"

    def __init__(self) -> None:
        self._playwright: Optional[Playwright] = None
        self._browser: Optional[Browser] = None
        self._context: Optional[BrowserContext] = None
        self._page: Optional[Page] = None

    def _ensure_page(self) -> Page:
        if self._page is not None:
            return self._page

        headless = _headless_enabled()
        print(f"[OceanOfPDF] Starting session (headless={headless})")
        self._playwright = sync_playwright().start()
        self._browser = _launch_browser(self._playwright, headless=headless)
        self._context = self._browser.new_context(accept_downloads=True)
        self._page = self._context.new_page()
        configure_browser_context(
            self._context,
            self._page,
            allowed_hosts=default_ocean_allowed_hosts(),
            page_host="oceanofpdf.com",
        )
        return self._page

    def close(self) -> None:
        try:
            if self._context:
                self._context.close()
        except Exception:
            pass
        try:
            if self._browser:
                self._browser.close()
        except Exception:
            pass
        try:
            if self._playwright:
                self._playwright.stop()
        except Exception:
            pass
        self._page = None
        self._context = None
        self._browser = None
        self._playwright = None

    def try_download(
        self,
        task: BookDownloadTask,
        download_dir: str,
        series_name: Optional[str] = None,
    ) -> bool:
        page = self._ensure_page()
        return _download_book_with_page(page, task, download_dir, series_name=series_name)


def process_ocean_downloads(
    books: List[BookDownloadTask],
    download_dir: str,
    max_workers: int = 1,
    series_name: Optional[str] = None,
) -> None:
    """
    Backward-compatible OceanOfPDF-only downloader.
    Prefer process_book_downloads() for the full fallback chain.
    """
    del max_workers
    os.makedirs(download_dir, exist_ok=True)
    pending = [book for book in books if book.status == "pending"]
    if not pending:
        return

    downloader = OceanOfPdfDownloader()
    try:
        for index, book in enumerate(pending, start=1):
            print(f"[OceanOfPDF] Book {index}/{len(pending)}")
            try:
                if downloader.try_download(book, download_dir, series_name=series_name):
                    book.download_source = downloader.name
                    book.status = "downloaded"
                else:
                    book.status = "failed"
                    book.error_message = "No search results / download form on OceanOfPDF."
            except Exception as exc:
                book.status = "failed"
                book.error_message = str(exc)
                print(f"[OceanOfPDF] [{book.title}] Exception: {exc}")
            if index < len(pending):
                time.sleep(1.5)
    finally:
        downloader.close()
        print("[OceanOfPDF] Session closed.")


# Backward-compatible alias.
download_book_sync = _download_book_with_page
