"""LibGen download source (HTTP mirrors)."""

from __future__ import annotations

import os
import re
from typing import List, Optional
from urllib.parse import quote, urljoin

import requests
from bs4 import BeautifulSoup

from script_scraper.models import BookDownloadTask
from script_scraper.scrapers.base_downloader import (
    BookSourceDownloader,
    build_search_query,
    extension_rank,
    safe_download_filename,
    title_match_score,
)

_LIBGEN_ENV_MIRROR = os.environ.get("LIBGEN_BASE_URL", "").rstrip("/")
# An explicit override means "use only this mirror" (others may be dead/blocked).
DEFAULT_LIBGEN_MIRRORS = (
    [_LIBGEN_ENV_MIRROR]
    if _LIBGEN_ENV_MIRROR
    else [
        "https://libgen.li",
        "https://libgen.gs",
        "https://libgen.gl",
        "https://libgen.vg",
    ]
)

DOWNLOAD_MIRRORS = [
    "https://library.lol/main/{md5}",
    "https://libgen.li/get.php?md5={md5}",
    "https://libgen.lc/get.php?md5={md5}",
]

USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36"
)


class LibGenDownloader(BookSourceDownloader):
    name = "LibGen"

    def __init__(self, mirrors: Optional[List[str]] = None, timeout: int = 45) -> None:
        self.mirrors = mirrors or list(DEFAULT_LIBGEN_MIRRORS)
        self.timeout = timeout
        self.session = requests.Session()
        self.session.headers.update({"User-Agent": USER_AGENT})

    def close(self) -> None:
        self.session.close()

    def _search_on_mirror(self, base: str, query: str) -> List[dict]:
        # Fiction-friendly search endpoint used by several mirrors.
        urls = [
            f"{base}/index.php?req={quote(query)}&columns%5B%5D=t&columns%5B%5D=a&objects%5B%5D=f&objects%5B%5D=e&objects%5B%5D=s&objects%5B%5D=a&objects%5B%5D=p&objects%5B%5D=w&topics%5B%5D=l&topics%5B%5D=c&topics%5B%5D=f&topics%5B%5D=a&topics%5B%5D=m&topics%5B%5D=r&topics%5B%5D=s&res=25",
            f"{base}/search.php?req={quote(query)}&lg_topic=libgen&open=0&view=simple&res=25&phrase=1&column=def",
            f"{base}/index.php?req={quote(query)}&res=25",
        ]

        for url in urls:
            try:
                response = self.session.get(url, timeout=self.timeout)
                if response.status_code >= 400:
                    continue
                results = self._parse_results(response.text, base)
                if results:
                    return results
            except requests.RequestException as exc:
                print(f"[LibGen] Search failed on {base}: {exc}")
        return []

    def _parse_results(self, html: str, base: str) -> List[dict]:
        soup = BeautifulSoup(html, "html.parser")
        results: List[dict] = []

        for row in soup.select("table tr"):
            cells = row.find_all("td")
            if len(cells) < 5:
                continue

            links = row.find_all("a", href=True)
            title = ""
            md5 = ""
            detail_url = ""

            # Current libgen.li-family layout: the title links to edition.php /
            # file.php (no md5), while the md5 only appears in the mirror links
            # (ads.php?md5=...), whose anchor text is just a number.
            for link in links:
                href = link["href"]
                text = link.get_text(" ", strip=True)
                if not text or text.lower() in {"edit", "libgen", "ads"}:
                    continue
                # Skip the green ISBN-list anchor, which links to the same edition.
                if re.fullmatch(r"[\dXx;,\s-]+", text):
                    continue
                if ("edition.php" in href or "file.php" in href) and len(text) > len(title):
                    title = text
            for link in links:
                href = link["href"]
                md5_match = re.search(r"([a-fA-F0-9]{32})", href)
                if not md5_match:
                    continue
                if not md5 or "md5=" in href:
                    md5 = md5_match.group(1)
                    detail_url = urljoin(base + "/", href)
                    if "md5=" in href:
                        break

            # Legacy layout: the title anchor itself carries the md5.
            if not title:
                for link in links:
                    href = link["href"]
                    text = link.get_text(" ", strip=True)
                    if not text or text.lower() in {"edit", "libgen", "ads"}:
                        continue
                    md5_match = re.search(r"([a-fA-F0-9]{32})", href)
                    if md5_match and len(text) > len(title) and len(text) > 3:
                        title = text
                        if not md5:
                            md5 = md5_match.group(1)
                            detail_url = urljoin(base + "/", href)

            if not title or not md5:
                continue

            extension = ""
            for cell in cells:
                cell_text = cell.get_text(" ", strip=True).lower()
                if cell_text in ("epub", "pdf", "mobi", "azw3", "djvu", "fb2"):
                    extension = cell_text
                    break
            if not extension:
                row_text = row.get_text(" ", strip=True).lower()
                for ext in ("epub", "pdf", "mobi", "azw3"):
                    if re.search(rf"\b{ext}\b", row_text):
                        extension = ext
                        break

            author = cells[1].get_text(" ", strip=True) if len(cells) > 1 else ""
            results.append(
                {
                    "title": title,
                    "author": author,
                    "extension": extension,
                    "md5": md5,
                    "detail_url": detail_url,
                }
            )

        # Alternate layout: cards / div results
        if not results:
            for link in soup.select("a[href*='md5=']"):
                href = link.get("href", "")
                text = link.get_text(" ", strip=True)
                md5_match = re.search(r"([a-fA-F0-9]{32})", href)
                if not md5_match or len(text) < 4:
                    continue
                results.append(
                    {
                        "title": text,
                        "author": "",
                        "extension": "",
                        "md5": md5_match.group(1),
                        "detail_url": urljoin(base + "/", href),
                    }
                )

        return results

    def _rank_results(
        self,
        results: List[dict],
        task: BookDownloadTask,
        series_name: Optional[str],
    ) -> List[dict]:
        ranked = []
        for item in results:
            label = f"{item.get('title', '')} {item.get('author', '')}"
            score = title_match_score(label, task, series_name)
            if score < 0:
                continue
            ext = (item.get("extension") or "").lower()
            if ext and ext not in ("epub", "pdf"):
                score -= 8
            score -= extension_rank(ext)
            ranked.append({**item, "score": score})
        ranked.sort(key=lambda item: item["score"], reverse=True)
        return ranked

    def _resolve_direct_url(self, md5: str, detail_url: str = "") -> Optional[str]:
        candidates = []
        if detail_url:
            candidates.append(detail_url)
        for pattern in DOWNLOAD_MIRRORS:
            candidates.append(pattern.format(md5=md5))

        for url in candidates:
            try:
                response = self.session.get(url, timeout=self.timeout)
                if response.status_code >= 400:
                    continue
                soup = BeautifulSoup(response.text, "html.parser")
                anchors = soup.select("a[href]")
                # Prefer explicit file links (get.php?md5=...&key=... or *.epub/*.pdf).
                for anchor in anchors:
                    href = anchor.get("href", "")
                    if "get.php" in href or href.split("?", 1)[0].lower().endswith((".epub", ".pdf")):
                        return urljoin(response.url, href)
                # Fall back to a "download" anchor, skipping tab headers / JS stubs.
                for anchor in anchors:
                    href = anchor.get("href", "")
                    text = (anchor.get_text(" ", strip=True) or "").lower()
                    if href.strip() in ("", "#") or href.lower().startswith("javascript:"):
                        continue
                    if "download" in text and "ads" not in href.lower():
                        return urljoin(response.url, href)
                # Some mirrors already redirect to a binary.
                content_type = response.headers.get("Content-Type", "")
                if "application/" in content_type and "text/html" not in content_type:
                    return response.url
            except requests.RequestException:
                continue
        return None

    def _download_file(self, url: str, task: BookDownloadTask, download_dir: str, extension_hint: str) -> bool:
        response = self.session.get(url, timeout=120, stream=True)
        response.raise_for_status()

        content_disposition = response.headers.get("Content-Disposition", "")
        filename_match = re.search(r'filename="?([^";]+)"?', content_disposition)
        suggested = filename_match.group(1) if filename_match else ""

        ext = extension_hint
        if suggested and "." in suggested:
            ext = suggested.rsplit(".", 1)[-1].lower()
        if not ext:
            # Infer from URL.
            path = url.split("?", 1)[0]
            if "." in path:
                ext = path.rsplit(".", 1)[-1].lower()
        if ext not in ("epub", "pdf"):
            # Peek magic bytes for epub/pdf.
            first = next(response.iter_content(chunk_size=8), b"")
            if first.startswith(b"%PDF"):
                ext = "pdf"
            elif first.startswith(b"PK"):
                ext = "epub"
            else:
                return False
            chunks = [first]
        else:
            chunks = []

        filename = safe_download_filename(suggested, task, ext)
        file_path = os.path.join(download_dir, filename)

        with open(file_path, "wb") as handle:
            for chunk in chunks:
                handle.write(chunk)
            for chunk in response.iter_content(chunk_size=1024 * 64):
                if chunk:
                    handle.write(chunk)

        if not os.path.exists(file_path) or os.path.getsize(file_path) == 0:
            return False

        task.source_path = file_path
        task.source_format = ext
        return True

    def try_download(
        self,
        task: BookDownloadTask,
        download_dir: str,
        series_name: Optional[str] = None,
    ) -> bool:
        query = build_search_query(task, series_name)
        print(f"[LibGen] [{task.title}] Searching: {query}")

        ranked: List[dict] = []
        for mirror in self.mirrors:
            print(f"[LibGen] Trying mirror {mirror}")
            results = self._search_on_mirror(mirror, query)
            ranked = self._rank_results(results, task, series_name)
            if ranked:
                break

        if not ranked:
            return False

        for item in ranked[:5]:
            md5 = item.get("md5") or ""
            if not md5:
                continue
            ext_hint = (item.get("extension") or "").lower()
            print(f"[LibGen] [{task.title}] Resolving MD5 {md5} ({ext_hint or 'unknown'})")
            direct = self._resolve_direct_url(md5, item.get("detail_url") or "")
            if not direct:
                continue
            try:
                if self._download_file(direct, task, download_dir, ext_hint):
                    return True
            except Exception as exc:
                print(f"[LibGen] Download failed: {exc}")
                continue
        return False
