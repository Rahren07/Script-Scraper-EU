"""EasyList-based ad blocking for Playwright (standard filter-list API)."""

from __future__ import annotations

import os
import time
import urllib.parse
from typing import List, Optional

import requests
from adblockparser import AdblockRules
from playwright.sync_api import BrowserContext, Route

# Official EasyList project filter lists (same engine family as uBlock Origin).
EASYLIST_SOURCES = (
    "https://easylist.to/easylist/easylist.txt",
    "https://easylist.to/easylist/easyprivacy.txt",
    "https://secure.fanboy.co.nz/fanboy-annoyance.txt",
)

CACHE_DIR = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    ".cache",
    "easylist",
)
CACHE_TTL_SECONDS = 24 * 60 * 60

_rules_cache: Optional[AdblockRules] = None
_rules_loaded_at: float = 0.0


def _cache_path_for(url: str) -> str:
    name = url.rsplit("/", 1)[-1]
    return os.path.join(CACHE_DIR, name)


def _fetch_filter_lines(url: str) -> List[str]:
    os.makedirs(CACHE_DIR, exist_ok=True)
    cache_path = _cache_path_for(url)
    if os.path.exists(cache_path):
        age = time.time() - os.path.getmtime(cache_path)
        if age < CACHE_TTL_SECONDS:
            with open(cache_path, "r", encoding="utf-8", errors="ignore") as handle:
                return handle.read().splitlines()

    response = requests.get(url, timeout=60)
    response.raise_for_status()
    lines = response.text.splitlines()
    with open(cache_path, "w", encoding="utf-8") as handle:
        handle.write("\n".join(lines))
    return lines


def load_easylist_rules(force_refresh: bool = False) -> AdblockRules:
    global _rules_cache, _rules_loaded_at

    if (
        not force_refresh
        and _rules_cache is not None
        and (time.time() - _rules_loaded_at) < CACHE_TTL_SECONDS
    ):
        return _rules_cache

    combined: List[str] = []
    for source in EASYLIST_SOURCES:
        try:
            combined.extend(_fetch_filter_lines(source))
            print(f"[ADBLOCK] Loaded filter list: {source}")
        except Exception as exc:
            print(f"[ADBLOCK] Could not load {source}: {exc}")

    if not combined:
        raise RuntimeError(
            "Failed to load EasyList filter lists. Check network access."
        )

    _rules_cache = AdblockRules(
        line for line in combined if line and not line.startswith("!")
    )
    _rules_loaded_at = time.time()
    print(f"[ADBLOCK] EasyList rules ready ({len(combined)} lines).")
    return _rules_cache


def _page_domain(frame_url: str) -> str:
    return urllib.parse.urlparse(frame_url or "").netloc.lower()


def install_easylist_adblock(context: BrowserContext) -> None:
    """Block ad/tracker requests using EasyList + EasyPrivacy filter rules."""
    rules = load_easylist_rules()

    def handler(route: Route) -> None:
        request = route.request
        frame_url = ""
        try:
            if request.frame:
                frame_url = request.frame.url or ""
        except Exception:
            pass

        domain = _page_domain(frame_url)
        options = {"domain": domain} if domain else {}
        if rules.should_block(request.url, options):
            route.abort()
            return
        route.continue_()

    context.route("**/*", handler)
