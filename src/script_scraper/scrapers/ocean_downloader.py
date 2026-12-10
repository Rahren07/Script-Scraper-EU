"""OceanOfPDF download source."""

from __future__ import annotations

import os
import re
import time
import urllib.parse
from typing import List, Optional

from playwright.sync_api import Browser, BrowserContext, Page, Playwright, sync_playwright

from script_scraper.models import BookDownloadTask
from script_scraper.scrapers.base_downloader import (
    BookSourceDownloader,
    build_search_query,
    safe_download_filename,
    title_match_score,
)
from script_scraper.scrapers.browser import headless_enabled, launch_browser, wait_for_cloudflare
from script_scraper.scrapers.browser_guard import configure_browser_context, default_ocean_allowed_hosts


def _launch_camoufox(playwright: Playwright) -> Browser:
    """
    Launch Camoufox (patched Firefox). OceanOfPDF passes Cloudflare headlessly
    for it and serves real CDN links, whereas automated Chrome gets
    "Unable to open file!" from Fetching_Resource.php.
    """
    from camoufox.sync_api import NewBrowser

    # Canvas noise is intentional: Camoufox keeps a consistent hardened identity.
    return NewBrowser(playwright, headless=True, i_know_what_im_doing=True)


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


def _find_download_form(page: Page, extension: str):
    return page.locator("form[action*='Fetching_Resource.php']").filter(
        has=page.locator(f"input[name='filename'][value$='.{extension}']")
    ).first


_CDN_URL_PATTERN = re.compile(r"""(https?://fs\d+\.oceanofpdf\.com[^"'>\s]+)""", re.I)
_VERIFICATION_MARKERS = (
    "type this code",
    "one step before your download",
    "please verify you are human",
)
_CDN_WAIT_SECONDS = 60.0
_HUMAN_VERIFICATION_WAIT_SECONDS = 180.0
_CLOUDFLARE_MARKERS = ("just a moment", "cf-chl", "challenge-platform")


def _cdn_candidate(base_url: str, raw: Optional[str]) -> Optional[str]:
    """Return a validated absolute fs*.oceanofpdf.com URL, or None."""
    if not raw:
        return None
    cleaned = raw.strip().replace("&amp;", "&").replace("\\u0026", "&")
    candidate = urllib.parse.urljoin(base_url, cleaned)
    host = (urllib.parse.urlparse(candidate).hostname or "").lower()
    if not re.fullmatch(r"fs\d+\.oceanofpdf\.com", host):
        return None
    return candidate


def _meta_refresh_url(content: str) -> Optional[str]:
    match = re.search(r"url\s*=\s*['\"]?([^'\";]+)['\"]?", content, re.I)
    return match.group(1) if match else None


def _cdn_from_responses(page: Page, responses: List) -> Optional[str]:
    """Look for the CDN link in captured Fetching_Resource.php response bodies."""
    for response in list(responses):
        try:
            body = response.text()
        except Exception:
            continue
        match = _CDN_URL_PATTERN.search(body)
        cdn = _cdn_candidate(page.url, match.group(1) if match else None)
        if cdn:
            return cdn
    return None


def _find_cdn_url(
    page: Page,
    task: BookDownloadTask,
    downloads: List,
    responses: Optional[List] = None,
) -> Optional[str]:
    """
    Poll the Fetching_Resource page for the signed CDN link.

    The link is present in the page body as soon as it loads, before the site's
    JS redirect / ad scripts fire, so we grab it instead of relying on the
    browser's download event (which the ad redirect can cancel).
    Returns None early if a browser download event already arrived.
    """
    started = time.monotonic()
    deadline = started + _CDN_WAIT_SECONDS
    announced_verification = False
    announced_cloudflare = False
    while time.monotonic() < deadline:
        if downloads:
            return None
        cdn = _cdn_from_responses(page, responses or [])
        if cdn:
            if announced_cloudflare:
                print(
                    f"[OceanOfPDF] [{task.title}] Cloudflare check cleared after "
                    f"{time.monotonic() - started:.0f}s."
                )
            return cdn
        try:
            body = page.content()
        except Exception:
            page.wait_for_timeout(250)
            continue

        body_low = body.lower()
        if any(marker in body_low for marker in _VERIFICATION_MARKERS):
            if not announced_verification:
                print(
                    f"[OceanOfPDF] [{task.title}] Site is asking for human verification "
                    "in the browser window; waiting for it to be completed..."
                )
                announced_verification = True
                deadline = max(deadline, started + _HUMAN_VERIFICATION_WAIT_SECONDS)
            page.wait_for_timeout(1000)
            continue
        if any(marker in body_low for marker in _CLOUDFLARE_MARKERS):
            # The download POST sometimes gets a 429 "Just a moment" check;
            # Camoufox usually clears it on its own in ~12-20 s.
            if not announced_cloudflare:
                print(
                    f"[OceanOfPDF] [{task.title}] Cloudflare check on the download "
                    "request; waiting for it to clear..."
                )
                announced_cloudflare = True
            page.wait_for_timeout(500)
            continue

        match = _CDN_URL_PATTERN.search(body)
        cdn = _cdn_candidate(page.url, match.group(1) if match else None)
        if cdn is None:
            cdn = _cdn_candidate(page.url, _meta_refresh_url(body))
        if cdn:
            return cdn
        page.wait_for_timeout(500)
    return None


def _save_download_bytes(data: bytes, file_path: str) -> None:
    if len(data) < 1024 or data.lstrip()[:1].lower() in (b"<",):
        raise RuntimeError("CDN returned an HTML/empty response instead of the book file")
    with open(file_path, "wb") as fh:
        fh.write(data)


def _submit_download_form(
    page: Page,
    form,
    task: BookDownloadTask,
    download_dir: str,
    extension: str,
) -> bool:
    downloads: List = []
    responses: List = []
    page.once("download", lambda d: downloads.append(d))

    def _on_response(response) -> None:
        if "Fetching_Resource" in response.url:
            responses.append(response)

    page.on("response", _on_response)
    try:
        form.evaluate("form => form.removeAttribute('target')")
        form.evaluate("form => form.submit()")
        try:
            page.wait_for_load_state("domcontentloaded", timeout=30_000)
        except Exception:
            pass
        cdn = _find_cdn_url(page, task, downloads, responses)
    finally:
        try:
            page.remove_listener("response", _on_response)
        except Exception:
            pass

    if downloads:
        download = downloads[0]
        suggested = download.suggested_filename or ""
        file_path = os.path.join(
            download_dir, safe_download_filename(suggested, task, extension)
        )
        download.save_as(file_path)
        print(f"[OceanOfPDF] [{task.title}] Saved via browser download: {file_path}")
    elif cdn:
        print(f"[OceanOfPDF] [{task.title}] Fetching from CDN: {cdn}")
        response = page.context.request.get(
            cdn,
            headers={"referer": page.url},
            timeout=180_000,
        )
        if not response.ok:
            raise RuntimeError(f"CDN returned HTTP {response.status}")
        suggested = os.path.basename(urllib.parse.unquote(urllib.parse.urlparse(cdn).path))
        file_path = os.path.join(
            download_dir, safe_download_filename(suggested, task, extension)
        )
        _save_download_bytes(response.body(), file_path)
        print(f"[OceanOfPDF] [{task.title}] Saved from CDN: {file_path}")
    else:
        raise RuntimeError(
            f"No download event and no CDN link found within {int(_CDN_WAIT_SECONDS)}s "
            f"(page: {page.url})"
        )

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
    # Results are server-rendered: wait for the first book link to exist instead of
    # sleeping a fixed 12 s. "attached" because the first match can be hidden.
    try:
        page.locator("a[href*='oceanofpdf.com/authors/']").first.wait_for(
            state="attached", timeout=15_000
        )
    except Exception:
        pass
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
    wait_for_cloudflare(page, settle_ms=1000, wait_for_domcontentloaded=True)

    links_data = _collect_search_links(page)

    book_links = []
    for item in links_data:
        text = item["text"]
        href = item["href"]
        if not href or "oceanofpdf.com/authors/" not in href:
            continue
        if len(text) <= 5:
            continue
        # Anchors show only the title; the author lives in the URL path
        # (/authors/andy-weir/...), so score the title and the path together.
        candidate = f"{text} {urllib.parse.unquote(urllib.parse.urlparse(href).path)}"
        score = title_match_score(candidate, task, series_name)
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
    wait_for_cloudflare(page, settle_ms=1000, wait_for_domcontentloaded=True)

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

        self._playwright = sync_playwright().start()
        try:
            self._browser = _launch_camoufox(self._playwright)
            print("[OceanOfPDF] Starting session (Camoufox, headless)")
        except Exception as exc:
            headless = headless_enabled()
            print(
                f"[OceanOfPDF] Camoufox unavailable ({exc.__class__.__name__}: {exc}); "
                f"falling back to Chrome (headless={headless})"
            )
            self._browser = launch_browser(self._playwright, headless=headless)
        self._context = self._browser.new_context(accept_downloads=True)
        self._page = self._context.new_page()
        # Host allowlist instead of EasyList: EasyList blocked nothing on OceanOfPDF
        # in testing but cost ~25-35 s of matching per book.
        configure_browser_context(
            self._context,
            self._page,
            allowed_hosts=default_ocean_allowed_hosts(),
            page_host="oceanofpdf.com",
            request_filter="allowlist",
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
