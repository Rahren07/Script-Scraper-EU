"""Navigation allowlist + popup guard (works with EasyList ad blocking)."""

from __future__ import annotations

import urllib.parse
from typing import Iterable, Optional, Sequence, Set

from playwright.sync_api import BrowserContext, Page

from backend.scrapers.easylist_adblock import install_easylist_adblock


def _host(url: str) -> str:
    try:
        return urllib.parse.urlparse(url).netloc.lower()
    except Exception:
        return ""


def _host_allowed(url: str, allowed_hosts: Sequence[str]) -> bool:
    host = _host(url)
    if not host:
        return True
    for allowed in allowed_hosts:
        allowed = allowed.lower().lstrip(".")
        if host == allowed or host.endswith("." + allowed):
            return True
    return False


def install_navigation_guard(page: Page, allowed_hosts: Sequence[str]) -> None:
    """Block main-frame redirects to hosts outside an allowlist."""
    allowed = tuple(allowed_hosts)
    guard_state = {"enabled": True}

    def on_navigated(frame) -> None:
        if not guard_state["enabled"] or frame != page.main_frame:
            return
        url = frame.url or ""
        if url.startswith(("about:", "chrome:", "data:")):
            return
        if _host_allowed(url, allowed):
            return

        print(f"[GUARD] Blocked redirect away from allowlist: {url}")
        guard_state["enabled"] = False
        try:
            page.go_back(wait_until="domcontentloaded", timeout=8_000)
        except Exception:
            try:
                page.reload(wait_until="domcontentloaded", timeout=8_000)
            except Exception:
                pass
        finally:
            guard_state["enabled"] = True

    page.on("framenavigated", on_navigated)


def install_popup_guard(page: Page) -> None:
    page.on("popup", lambda popup: popup.close())


def configure_browser_context(
    context: BrowserContext,
    page: Page,
    *,
    allowed_hosts: Iterable[str],
    page_host: Optional[str] = None,
) -> None:
    hosts: Set[str] = set(allowed_hosts)
    if page_host:
        hosts.add(page_host)
    install_easylist_adblock(context)
    install_navigation_guard(page, sorted(hosts))
    install_popup_guard(page)


def default_ocean_allowed_hosts() -> Sequence[str]:
    return (
        "oceanofpdf.com",
        "www.oceanofpdf.com",
        "challenges.cloudflare.com",
    )


def default_zlib_allowed_hosts(base_url: str) -> Sequence[str]:
    host = _host(base_url)
    return tuple(
        h
        for h in (
            host,
            "z-library.sk",
            "z-lib.fm",
            "z-library.se",
            "singlelogin.re",
            "1lib.sk",
            "challenges.cloudflare.com",
        )
        if h
    )
