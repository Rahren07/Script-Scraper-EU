from script_scraper.scrapers import browser


class FakeChromium:
    def __init__(self):
        self.calls = []

    def launch(self, **kwargs):
        self.calls.append(kwargs)
        if "channel" in kwargs:
            raise RuntimeError("channel unavailable")
        return "browser"


class FakePlaywright:
    def __init__(self):
        self.chromium = FakeChromium()


def test_headless_enabled_reads_environment(monkeypatch):
    monkeypatch.delenv("PLAYWRIGHT_HEADLESS", raising=False)
    assert browser.headless_enabled() is False

    monkeypatch.setenv("PLAYWRIGHT_HEADLESS", "1")
    assert browser.headless_enabled() is True

    monkeypatch.setenv("PLAYWRIGHT_HEADLESS", "0")
    assert browser.headless_enabled() is False


def test_launch_browser_falls_back_when_channel_missing(monkeypatch):
    monkeypatch.setenv("PLAYWRIGHT_CHANNEL", "chrome")
    playwright = FakePlaywright()

    result = browser.launch_browser(playwright, headless=True)

    assert result == "browser"
    assert playwright.chromium.calls[0]["channel"] == "chrome"
    assert playwright.chromium.calls[0]["headless"] is True
    assert "channel" not in playwright.chromium.calls[1]


class FakePage:
    def __init__(self, title):
        self._title = title
        self.calls = []

    def title(self):
        return self._title

    def wait_for_function(self, expression, timeout):
        self.calls.append(("wait_for_function", timeout))

    def wait_for_load_state(self, state, timeout):
        self.calls.append(("wait_for_load_state", state, timeout))

    def wait_for_timeout(self, milliseconds):
        self.calls.append(("wait_for_timeout", milliseconds))


def test_wait_for_cloudflare_waits_out_interstitial():
    page = FakePage("Just a moment...")

    browser.wait_for_cloudflare(page, settle_ms=1000, wait_for_domcontentloaded=True)

    assert ("wait_for_function", 45_000) in page.calls
    assert ("wait_for_load_state", "domcontentloaded", 15_000) in page.calls
    assert page.calls[-1] == ("wait_for_timeout", 1000)


def test_wait_for_cloudflare_skips_check_on_normal_page():
    page = FakePage("Book page")

    browser.wait_for_cloudflare(page)

    assert all(call[0] != "wait_for_function" for call in page.calls)
    assert all(call[0] != "wait_for_load_state" for call in page.calls)
    assert page.calls == [("wait_for_timeout", 1500)]
