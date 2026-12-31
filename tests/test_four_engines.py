import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread
import pytest
from crawlumo import scan
from crawlumo.live_dom import BrowserView, Resources


def test_restrict_asset_exceptions_to_static_files():
    base = "https://shop.example"
    for suffix in (
        "/assets/cart-drawer.css",
        "/dist/library@2.4.3/main.js",
        "/cdn/checkout-panel.js?v=7",
    ):
        assert scan.resource_origin(base + suffix) == base
        with pytest.raises(ValueError):
            scan.safe_target(base + suffix)
    for suffix in (
        "/cart",
        "/assets/remove.js",
        "/checkout/cart-drawer.css",
        "/assets/cart-drawer.css?token=x",
        "/assets/cart-drawer.css?delete=1",
        "/cdn/name@host/main.js",
        "/assets/../cart.js",
        "/assets/cart.png",
    ):
        with pytest.raises(ValueError):
            scan.resource_origin(base + suffix)


def test_resource_queries_remain_bounded(monkeypatch):
    base = "https://shop.example"
    res = Resources(
        base, {"status": 404}, None, dict(steps=0, assets=[], limit=12), pooled=True
    )
    monkeypatch.setattr(res, "asset", lambda u: dict(status=200, text=b"", headers={}))
    assert (
        res.resolve(base + "/fonts?families=Serif,v2%7CSans,v1", "stylesheet")[1]
        is None
    )
    assert res.resolve(base + "/menu?locale=en-US", "fetch")[1] is None
    for suffix, kind in [
        ("/menu?locale=private", "fetch"),
        ("/menu?locale=en-US&account=123", "xhr"),
        ("/fonts?families=AB&data=x", "stylesheet"),
        ("/fonts?families=Serif", "fetch"),
        ("/assets/cart.js", "xhr"),
    ]:
        assert res.resolve(base + suffix, kind)[1]
    assert res.attempts == 2


@pytest.mark.parametrize("engine", ["chromium", "firefox", "webkit"])
def test_isolated_browser(tmp_path, monkeypatch, engine):
    if os.environ.get("CRAWLUMO_TEST_" + engine.upper()) != "1":
        pytest.skip("Optional browser integration")
    if engine == "webkit" and os.environ.get("CRAWLUMO_TEST_WEBKIT_PATH"):
        monkeypatch.setenv(
            "PLAYWRIGHT_BROWSERS_PATH", os.environ["CRAWLUMO_TEST_WEBKIT_PATH"]
        )
    from pathlib import Path

    monkeypatch.setenv("PYTHONPATH", str(Path(__file__).resolve().parents[1] / "src"))
    seen = []

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_POST(self):
            seen.append("POST")
            self.send_error(403)

        def do_GET(self):
            seen.append(self.path)
            kind, body = {
                "/robots.txt": ("text/plain", "User-agent: *\nDisallow: /private"),
                "/ok.js": (
                    "text/javascript",
                    "document.querySelector('button').textContent='Rendered'",
                ),
                "/": (
                    "text/html",
                    """<meta name="viewport" content="width=device-width"><button>Initial</button>
                <script src="/ok.js"></script>
                <script>fetch('/private').catch(()=>{});fetch('/post',{method:'POST'}).catch(()=>{});fetch('https://unapproved.example/test').catch(()=>{})</script>""",
                ),
            }.get(self.path, ("text/plain", "Unapproved"))
            self.send_response(200)
            self.send_header("Content-Type", kind)
            self.end_headers()
            self.wfile.write(body.encode())

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as http:
        thread = Thread(target=http.serve_forever, daemon=True)
        thread.start()
        try:
            url = f"http://127.0.0.1:{http.server_port}/"
            page = scan.page(
                url, get=scan.local_fetch, render=BrowserView("mobile", engine=engine)
            )
        finally:
            http.shutdown()
            thread.join()
    b = page["browser"]
    assert page["dom"] == "observed", b.get("error")
    assert b["engine"] == engine and b["network_mode"] == (
        "offline" if engine == "chromium" else "deny_proxy"
    )
    assert b["mobile_viewport"] == (engine != "firefox")
    assert b["visible_excerpt"] == "Rendered"
    assert b["loaded"]["script"] == 1
    assert set(seen) == {"/", "/robots.txt", "/ok.js"}
    assert all(
        b["blocked"].get(k) for k in ("origin_not_allowed", "method", "robots_denied")
    )


def test_coverage_does_not_merge_exclusions_and_missing_resources():
    from crawlumo.browser_evidence import coverage, describe

    b = dict(engine="firefox", mode="tablet", exclusions={"analytics_script": 1})
    page = dict(browser=b, dom="observed", quality="observed_dom")
    assert coverage(page) == "scoped" and "analytics_script" in describe(page)
    b["blocked"] = {"robots_unknown": 1}
    assert coverage(page) == "partial"
    page["error"] = "refused"
    assert coverage(page) == "unavailable"


def test_retry_network_failure_and_skip_unapproved_media(monkeypatch):
    from crawlumo.live_dom import include_resource

    base = "https://shop.example"
    r = Resources(
        base, {"status": 404}, None, dict(steps=0, assets=[], limit=5), pooled=True
    )

    def network(url):
        raise OSError()

    monkeypatch.setattr(r, "asset", network)
    assert r.resolve(base + "/style.css", "stylesheet")[1] == "network"
    assert r.attempts == 2 and r.retries == 1
    assert not include_resource(
        "image", "https://other.example/i.png", base, ["https://assets.example"]
    )


def test_versioned_module_xhr_stays_on_origin(monkeypatch):
    base = "https://shop.example"
    r = Resources(
        base,
        {"status": 404},
        None,
        dict(steps=0, assets=["https://assets.example"], limit=5),
        pooled=True,
    )
    monkeypatch.setattr(r, "asset", lambda u: dict(status=200, text=b"", headers={}))
    assert r.resolve(base + "/assets/js/modules/lib.js?v=aabbcc", "xhr")[1] is None
    assert r.resolve(base + "/api/lib.js?v=aabbcc", "xhr")[1] == "query_policy"
    assert (
        r.resolve("https://assets.example/assets/lib.js?v=fa", "xhr")[1]
        == "external_data"
    )
    assert r.attempts == 1


@pytest.mark.parametrize("engine", ["chromium", "msedge", "webkit", "firefox"])
def test_cli_passes_engine_to_stdio(monkeypatch, engine):
    from crawlumo import mcp_server

    seen = []

    class FakeServer:
        def run(self, transport):
            seen.append(transport)

    def create(*args, engine, observe_origins):
        seen.append(engine)
        return FakeServer()

    monkeypatch.setattr(mcp_server, "server", create)
    assert mcp_server.main(["--browser", "--browser-engine", engine]) == 0
    assert seen == [engine, "stdio"]


def test_responsive_uses_startup_default():
    import asyncio
    from crawlumo.mcp_server import server

    pytest.importorskip("mcp")
    tools = asyncio.run(server(browser=True, engine="firefox").list_tools())
    schema = next(t.inputSchema for t in tools if t.name == "audit_responsive")
    assert schema["properties"]["provider"]["default"] == "firefox"
