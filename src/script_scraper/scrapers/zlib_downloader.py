"""Z-Library download source (Playwright)."""

from __future__ import annotations

import os
import re
import shutil
import time
import urllib.parse
from typing import List, Optional

from playwright.sync_api import Browser, BrowserContext, Page, Playwright, sync_playwright

from script_scraper.models import BookDownloadTask
from script_scraper.scrapers.base_downloader import (
    BookSourceDownloader,
    build_search_query,
    extension_rank,
    safe_download_filename,
    title_match_score,
)
from script_scraper.scrapers.browser import headless_enabled, launch_browser, wait_for_cloudflare
from script_scraper.scrapers.browser_guard import configure_browser_context, default_zlib_allowed_hosts

# Active public mirrors change often; override with ZLIBRARY_BASE_URL if needed.
DEFAULT_ZLIBRARY_MIRRORS = [
    os.environ.get("ZLIBRARY_BASE_URL", "").rstrip("/"),
    "https://z-library.sk",
    "https://1lib.sk",
]
DEFAULT_ZLIBRARY_MIRRORS = [m for m in DEFAULT_ZLIBRARY_MIRRORS if m]

# DOM markers present on real Z-Library pages (homepage or search results).
_ZLIBRARY_MARKERS = (
    "z-bookcard",
    "input[name='q']",
    "form[action*='/s/']",
    "a[href*='/book/']",
)


def _host(url: str) -> str:
    return urllib.parse.urlparse(url).netloc.lower()


def _looks_like_zlibrary(page: Page) -> bool:
    """Reject parked domains and error pages that merely mimic the title."""
    if (page.url or "").startswith("chrome-error://"):
        return False
    for selector in _ZLIBRARY_MARKERS:
        try:
            if page.locator(selector).count() > 0:
                return True
        except Exception:
            continue
    return False


def _collect_book_cards(page: Page) -> List[dict]:
    page.wait_for_timeout(4000)
    return page.evaluate(
        """
        () => {
            const cards = Array.from(document.querySelectorAll("z-bookcard"));
            return cards.map(card => {
                const titleEl = card.querySelector("[slot='title'], .title, h3, a");
                const authorEl = card.querySelector("[slot='author'], .author");
                return {
                    href: card.getAttribute("href") || card.getAttribute("id") || "",
                    extension: (card.getAttribute("extension") || "").toLowerCase(),
                    language: (card.getAttribute("language") || "").toLowerCase(),
                    quality: card.getAttribute("quality") || "",
                    filesize: card.getAttribute("filesize") || "",
                    title: (titleEl && titleEl.textContent || card.getAttribute("title") || "").trim(),
                    author: (authorEl && authorEl.textContent || "").trim(),
                };
            });
        }
        """
    )


def _rank_cards(cards: List[dict], task: BookDownloadTask, series_name: Optional[str]) -> List[dict]:
    ranked = []
    for card in cards:
        label = f"{card.get('title', '')} {card.get('author', '')}"
        score = title_match_score(label, task, series_name)
        if score < 0:
            continue
        ext = (card.get("extension") or "").lower()
        if ext and ext not in ("epub", "pdf"):
            # Prefer epub/pdf; still keep others only if nothing better exists later.
            score -= 5
        score -= extension_rank(ext)
        try:
            quality = float(card.get("quality") or 0)
            score += int(quality)
        except ValueError:
            pass
        ranked.append({**card, "score": score})
    ranked.sort(key=lambda item: item["score"], reverse=True)
    return ranked


def _absolute_url(base_url: str, href: str) -> str:
    if href.startswith("http"):
        return href
    if not href.startswith("/"):
        href = "/" + href
    return urllib.parse.urljoin(base_url + "/", href.lstrip("/"))


def _save_download(
    download,
    task: BookDownloadTask,
    download_dir: str,
    preferred_ext: Optional[str],
) -> bool:
    suggested = download.suggested_filename or ""
    ext = preferred_ext
    if not ext and "." in suggested:
        ext = suggested.rsplit(".", 1)[-1].lower()
    if ext not in ("epub", "pdf"):
        # Reject unsupported formats for our DOCX pipeline.
        return False

    filename = safe_download_filename(suggested, task, ext)
    file_path = os.path.join(download_dir, filename)

    try:
        download.save_as(file_path)
    except Exception:
        # Some sites cancel save_as; fall back to temp path copy.
        tmp = download.path()
        if not tmp or not os.path.exists(tmp):
            return False
        shutil.copyfile(tmp, file_path)

    if not os.path.exists(file_path) or os.path.getsize(file_path) == 0:
        return False

    task.source_path = file_path
    task.source_format = ext
    return True


class ZLibraryDownloader(BookSourceDownloader):
    name = "Z-Library"

    def __init__(self, mirrors: Optional[List[str]] = None) -> None:
        self.mirrors = mirrors or list(DEFAULT_ZLIBRARY_MIRRORS)
        self._playwright: Optional[Playwright] = None
        self._browser: Optional[Browser] = None
        self._context: Optional[BrowserContext] = None
        self._page: Optional[Page] = None
        self._base_url: Optional[str] = None

    def _ensure_page(self) -> Page:
        if self._page is not None:
            return self._page
        headless = headless_enabled()
        print(f"[Z-Library] Starting session (headless={headless})")
        self._playwright = sync_playwright().start()
        self._browser = launch_browser(self._playwright, headless=headless)
        self._context = self._browser.new_context(accept_downloads=True)
        self._page = self._context.new_page()
        if self._base_url:
            configure_browser_context(
                self._context,
                self._page,
                allowed_hosts=default_zlib_allowed_hosts(self._base_url),
                page_host=_host(self._base_url),
            )
        else:
            configure_browser_context(
                self._context,
                self._page,
                allowed_hosts=default_zlib_allowed_hosts("https://z-library.sk"),
                page_host="z-library.sk",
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
        self._base_url = None

    def _pick_working_mirror(self, page: Page) -> Optional[str]:
        if self._base_url:
            return self._base_url
        for mirror in self.mirrors:
            try:
                print(f"[Z-Library] Checking mirror {mirror}")
                page.goto(mirror, wait_until="domcontentloaded", timeout=45_000)
                wait_for_cloudflare(page)
                title = (page.title() or "").lower()
                if "just a moment" in title:
                    continue
                if not _looks_like_zlibrary(page):
                    print(f"[Z-Library] Mirror failed ({mirror}): not a Z-Library page")
                    continue
                self._base_url = mirror.rstrip("/")
                print(f"[Z-Library] Using mirror {self._base_url}")
                if self._page and self._context:
                    configure_browser_context(
                        self._context,
                        self._page,
                        allowed_hosts=default_zlib_allowed_hosts(self._base_url),
                        page_host=_host(self._base_url),
                    )
                return self._base_url
            except Exception as exc:
                print(f"[Z-Library] Mirror failed ({mirror}): {exc}")
        return None

    def try_download(
        self,
        task: BookDownloadTask,
        download_dir: str,
        series_name: Optional[str] = None,
    ) -> bool:
        page = self._ensure_page()
        base = self._pick_working_mirror(page)
        if not base:
            raise RuntimeError("No working Z-Library mirror found.")

        query = build_search_query(task, series_name)
        search_url = f"{base}/s/{urllib.parse.quote(query)}"
        print(f"[Z-Library] [{task.title}] Searching: {query}")
        page.goto(search_url, wait_until="domcontentloaded", timeout=60_000)
        wait_for_cloudflare(page)

        cards = _rank_cards(_collect_book_cards(page), task, series_name)
        if not cards:
            # Fallback: plain anchor scrape if custom elements are unavailable.
            anchors = page.evaluate(
                """
                () => Array.from(document.querySelectorAll("a")).map(a => ({
                    href: a.getAttribute("href") || "",
                    text: (a.innerText || "").trim()
                }))
                """
            )
            for item in anchors:
                href = item.get("href") or ""
                text = item.get("text") or ""
                if "/book/" not in href and "/md5/" not in href:
                    continue
                score = title_match_score(text, task, series_name)
                if score >= 0:
                    cards.append(
                        {
                            "href": href,
                            "title": text,
                            "author": "",
                            "extension": "",
                            "score": score,
                        }
                    )
            cards.sort(key=lambda item: item["score"], reverse=True)

        if not cards:
            return False

        # Prefer epub/pdf cards first.
        preferred = [c for c in cards if (c.get("extension") or "") in ("epub", "pdf", "")]
        candidates = preferred or cards

        for card in candidates[:5]:
            href = card.get("href") or ""
            if not href:
                continue
            detail_url = _absolute_url(base, href)
            print(f"[Z-Library] [{task.title}] Opening {detail_url}")
            try:
                page.goto(detail_url, wait_until="domcontentloaded", timeout=60_000)
                wait_for_cloudflare(page)
            except Exception as exc:
                print(f"[Z-Library] Detail navigation failed: {exc}")
                continue

            # Try dedicated /dl/ link first, then generic download buttons.
            download_href = page.evaluate(
                """
                () => {
                    const anchors = Array.from(document.querySelectorAll("a"));
                    const preferred = anchors.find(a => (a.getAttribute("href") || "").includes("/dl/"));
                    if (preferred) return preferred.href;
                    const byText = anchors.find(a => /download/i.test(a.innerText || ""));
                    return byText ? byText.href : "";
                }
                """
            )

            preferred_ext = (card.get("extension") or "").lower() or None
            try:
                if download_href and "/dl/" in download_href:
                    with page.expect_download(timeout=120_000) as download_info:
                        try:
                            page.goto(download_href, wait_until="commit", timeout=60_000)
                        except Exception:
                            pass
                    if _save_download(download_info.value, task, download_dir, preferred_ext):
                        return True

                # Click on-page download control.
                button = page.locator("a[href*='/dl/'], a:has-text('Download'), button:has-text('Download')").first
                if button.count() > 0:
                    with page.expect_download(timeout=120_000) as download_info:
                        button.click(timeout=15_000)
                    if _save_download(download_info.value, task, download_dir, preferred_ext):
                        return True
            except Exception as exc:
                print(f"[Z-Library] Download attempt failed: {exc}")
                continue

            time.sleep(1.0)

        return False
