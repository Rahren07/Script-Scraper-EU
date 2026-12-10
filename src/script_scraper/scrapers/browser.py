"""Shared Playwright browser setup for the download sources."""

from __future__ import annotations

import os

from playwright.sync_api import Browser, Page, Playwright


def headless_enabled() -> bool:
    """Read the shared PLAYWRIGHT_HEADLESS switch (default: headed)."""
    return os.environ.get("PLAYWRIGHT_HEADLESS", "0") == "1"


def launch_browser(playwright: Playwright, headless: bool) -> Browser:
    """Launch Chromium with the configured channel, falling back to bundled Chromium."""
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


def wait_for_cloudflare(
    page: Page,
    *,
    settle_ms: int = 1500,
    wait_for_domcontentloaded: bool = False,
) -> None:
    """Wait out an interstitial challenge, then let the page settle."""
    try:
        title = page.title()
        if "Just a moment" in title or "Attention Required" in title:
            page.wait_for_function(
                "() => !document.title.includes('Just a moment') && !document.title.includes('Attention Required')",
                timeout=45_000,
            )
    except Exception:
        pass
    if wait_for_domcontentloaded:
        try:
            page.wait_for_load_state("domcontentloaded", timeout=15_000)
        except Exception:
            pass
    page.wait_for_timeout(settle_ms)
