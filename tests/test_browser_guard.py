from script_scraper.scrapers import browser_guard as guard


class FakeFrame:
    def __init__(self, url):
        self.url = url


class FakePage:
    def __init__(self, url="https://allowed.example/book"):
        self.main_frame = FakeFrame(url)
        self.handlers = {}
        self.went_back = 0
        self.reloaded = 0

    def on(self, event, handler):
        self.handlers[event] = handler

    def go_back(self, **kwargs):
        self.went_back += 1

    def reload(self, **kwargs):
        self.reloaded += 1


class FakeRequest:
    def __init__(self, url, frame_url="https://allowed.example/book"):
        self.url = url
        self.frame = FakeFrame(frame_url)


class FakeRoute:
    def __init__(self, url, frame_url="https://allowed.example/book"):
        self.request = FakeRequest(url, frame_url)
        self.continued = False
        self.aborted = False

    def continue_(self):
        self.continued = True

    def abort(self):
        self.aborted = True


class FakeContext:
    def __init__(self):
        self.handlers = {}

    def route(self, pattern, handler):
        self.handlers[pattern] = handler


def test_host_allowed_matches_subdomains():
    assert guard._host_allowed("https://www.example.com/x", ["example.com"])
    assert guard._host_allowed("https://example.com/x", ["example.com"])
    assert not guard._host_allowed("https://evil.com/x", ["example.com"])
    assert guard._host_allowed("about:blank", ["example.com"])


def test_navigation_guard_blocks_redirect_and_returns():
    page = FakePage(url="https://evil.com/landing")
    guard.install_navigation_guard(page, ["example.com"])
    handler = page.handlers["framenavigated"]

    handler(page.main_frame)

    assert page.went_back == 1
    assert page.reloaded == 0


def test_navigation_guard_allows_known_host():
    page = FakePage(url="https://example.com/book")
    guard.install_navigation_guard(page, ["example.com"])
    handler = page.handlers["framenavigated"]

    handler(page.main_frame)

    assert page.went_back == 0


def test_navigation_guard_ignores_subframes():
    page = FakePage()
    guard.install_navigation_guard(page, ["example.com"])
    handler = page.handlers["framenavigated"]

    handler(FakeFrame("https://evil.com/frame"))

    assert page.went_back == 0


def test_host_allowlist_continues_allowed_and_aborts_others():
    context = FakeContext()
    guard.install_host_allowlist(context, ["example.com"])
    handler = context.handlers["**/*"]

    allowed = FakeRoute("https://cdn.example.com/app.js")
    blocked = FakeRoute("https://ads.example.net/ad.js")
    data = FakeRoute("data:text/plain,hello")

    handler(allowed)
    handler(blocked)
    handler(data)

    assert allowed.continued
    assert blocked.aborted
    assert data.continued


def test_popup_guard_closes_popups():
    page = FakePage()
    guard.install_popup_guard(page)
    closed = []

    class FakePopup:
        def close(self):
            closed.append(True)

    page.handlers["popup"](FakePopup())
    assert closed == [True]


def test_configure_browser_context_uses_allowlist_filter(monkeypatch):
    calls = []
    monkeypatch.setattr(guard, "install_host_allowlist", lambda context, hosts: calls.append(("allow", hosts)))
    monkeypatch.setattr(guard, "install_easylist_adblock", lambda context: calls.append(("easylist", None)))
    monkeypatch.setattr(guard, "install_navigation_guard", lambda page, hosts: calls.append(("nav", hosts)))
    monkeypatch.setattr(guard, "install_popup_guard", lambda page: calls.append(("popup", None)))

    guard.configure_browser_context(
        FakeContext(),
        FakePage(),
        allowed_hosts=["a.example"],
        page_host="b.example",
        request_filter="allowlist",
    )

    assert ("allow", ["a.example", "b.example"]) in calls
    assert ("nav", ["a.example", "b.example"]) in calls
    assert ("popup", None) in calls


def test_configure_browser_context_defaults_to_easylist(monkeypatch):
    calls = []
    monkeypatch.setattr(guard, "install_host_allowlist", lambda *a: calls.append("allowlist"))
    monkeypatch.setattr(guard, "install_easylist_adblock", lambda *a: calls.append("easylist"))
    monkeypatch.setattr(guard, "install_navigation_guard", lambda *a: None)
    monkeypatch.setattr(guard, "install_popup_guard", lambda *a: None)

    guard.configure_browser_context(FakeContext(), FakePage(), allowed_hosts=["a.example"])

    assert calls == ["easylist"]


def test_default_allowed_hosts():
    assert "oceanofpdf.com" in guard.default_ocean_allowed_hosts()

    zlib_hosts = guard.default_zlib_allowed_hosts("https://z-library.sk")
    assert "z-library.sk" in zlib_hosts
    assert "1lib.sk" in zlib_hosts
    assert "challenges.cloudflare.com" in zlib_hosts
    assert "z-library.se" not in zlib_hosts
    assert "z-lib.fm" not in zlib_hosts
