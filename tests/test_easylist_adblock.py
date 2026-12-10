from pathlib import Path

from script_scraper.scrapers import easylist_adblock as adblock


class FakeResponse:
    def __init__(self, text):
        self.text = text

    def raise_for_status(self):
        return None


class FakeRequest:
    def __init__(self, url, frame_url="https://example.com"):
        self.url = url
        self.frame = type("Frame", (), {"url": frame_url})()


class FakeRoute:
    def __init__(self, url, frame_url="https://example.com"):
        self.request = FakeRequest(url, frame_url)
        self.continued = False
        self.aborted = False

    def continue_(self):
        self.continued = True

    def abort(self):
        self.aborted = True


class FakeContext:
    def __init__(self):
        self.handler = None

    def route(self, pattern, handler):
        self.handler = handler


def test_cache_path_uses_last_url_segment(tmp_path, monkeypatch):
    monkeypatch.setattr(adblock, "CACHE_DIR", str(tmp_path))
    assert adblock._cache_path_for("https://easylist.to/easylist/easylist.txt") == str(
        tmp_path / "easylist.txt"
    )


def test_fetch_filter_lines_caches_results(tmp_path, monkeypatch):
    monkeypatch.setattr(adblock, "CACHE_DIR", str(tmp_path))
    calls = []

    def fake_get(url, timeout):
        calls.append(url)
        return FakeResponse("! comment\n||ads.example^\n")

    monkeypatch.setattr(adblock.requests, "get", fake_get)

    first = adblock._fetch_filter_lines("https://example.com/list.txt")
    second = adblock._fetch_filter_lines("https://example.com/list.txt")

    assert first == ["! comment", "||ads.example^"]
    assert second == first
    assert calls == ["https://example.com/list.txt"]
    assert Path(tmp_path / "list.txt").is_file()


def test_load_easylist_rules_builds_rules(monkeypatch):
    monkeypatch.setattr(adblock, "_fetch_filter_lines", lambda url: ["||ads.example^"])
    monkeypatch.setattr(adblock, "_rules_cache", None)
    monkeypatch.setattr(adblock, "_rules_loaded_at", 0.0)

    rules = adblock.load_easylist_rules(force_refresh=True)

    assert rules.should_block("https://ads.example/ad.js", {})
    assert not rules.should_block("https://example.com/page", {})


def test_load_easylist_rules_reuses_cache(monkeypatch):
    calls = []

    def fake_fetch(url):
        calls.append(url)
        return ["||ads.example^"]

    monkeypatch.setattr(adblock, "_fetch_filter_lines", fake_fetch)
    monkeypatch.setattr(adblock, "_rules_cache", None)
    monkeypatch.setattr(adblock, "_rules_loaded_at", 0.0)

    first = adblock.load_easylist_rules(force_refresh=True)
    second = adblock.load_easylist_rules()

    assert first is second
    assert len(calls) == len(adblock.EASYLIST_SOURCES)


def test_install_easylist_adblock_blocks_and_allows(monkeypatch):
    class FakeRules:
        def should_block(self, url, options):
            return "ads" in url

    monkeypatch.setattr(adblock, "load_easylist_rules", lambda: FakeRules())

    context = FakeContext()
    adblock.install_easylist_adblock(context)

    blocked = FakeRoute("https://ads.example/ad.js")
    allowed = FakeRoute("https://example.com/page")
    context.handler(blocked)
    context.handler(allowed)

    assert blocked.aborted
    assert allowed.continued


def test_page_domain():
    assert adblock._page_domain("https://example.com/page") == "example.com"
    assert adblock._page_domain("") == ""
