import asyncio
import json
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread

import pytest

from crawlumo.navigation import classify, validate
from crawlumo.mcp_server import main, server


def test_navigation_permissions():
    pytest.importorskip("mcp")
    base = "http://localhost:3021"
    validate(base + "/", {base})
    for url in (
        "http://localhost:3022/",
        base + "/logout",
        base + "/?private",
        base + "/.env",
    ):
        with pytest.raises(ValueError):
            validate(url, {base})
    with pytest.raises(SystemExit):
        main(["--observe-origin", base, "--transport", "streamable-http"])
    assert "audit_navigation" not in {
        t.name for t in asyncio.run(server().list_tools())
    }
    assert "audit_navigation" in {
        t.name for t in asyncio.run(server(observe_origins=[base]).list_tools())
    }


def test_strict():
    net = dict(
        http_errors={},
        transport_errors={},
        pending={},
        uncaught_js={},
        console_errors=0,
    )

    def check(n):
        return classify(n, 200, True, dict(reasons=[]), True)

    assert check(net)["complete"]
    for key in ("pending", "uncaught_js", "http_errors", "transport_errors"):
        result = check(net | {key: {"script": 1}})
        assert result["reasons"] == [key] and not result["complete"]
    assert not check(net | dict(console_errors=1))["console_clean"]
    assert not classify(net, 200, False, None, True)["complete"]


@pytest.mark.skipif(
    not os.environ.get("CRAWLUMO_BROWSER"), reason="optional headless browser"
)
def test_from_first_script():
    from crawlumo.navigation import observe

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            if self.path != "/":
                self.send_error(404)
                return
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.end_headers()
            self.wfile.write(b"""<script>console.error('secret-value');throw new TypeError('secret-value')</script>
            <script src="/early.js?secret-value"></script><main>Visible layout</main>""")

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as http:
        worker = Thread(target=http.serve_forever, daemon=True)
        worker.start()
        try:
            base = "http://127.0.0.1:" + str(http.server_port)
            report = observe(base + "/", "desktop", {base})
        finally:
            http.shutdown()
            worker.join()
    assert "secret-value" not in json.dumps(report)
    for stage in ("baseline", "final"):
        sample = report[stage]
        assert not sample["complete"]
        assert sample["network"]["http_errors"]["same_host/script 404"] == 1
        assert sum(sample["network"]["uncaught_js"].values()) == 1
        assert sample["network"]["console_errors"] >= 1
        assert sample["layout_state"] == "measured"


def test_three_profiles(monkeypatch):
    pytest.importorskip("mcp")
    from crawlumo import navigation

    def fake(url, view, origins, expected):
        return dict(
            view=view,
            final=dict(
                complete=view != "tablet",
                strict_complete=view == "desktop",
                impact=dict(
                    level={
                        "desktop": "clear",
                        "tablet": "review",
                        "mobile": "secondary",
                    }[view]
                ),
            ),
        )

    monkeypatch.setattr(navigation, "observe", fake)
    app = server(observe_origins=["http://localhost:3000"])

    async def call():
        return await app.call_tool(
            "audit_navigation", dict(url="http://localhost:3000/", view="all")
        )

    result = asyncio.run(call())[1]
    assert result["complete"] == 2 and result["total"] == 3
    assert result["strict_complete"] == 1
    assert result["impact_counts"] == {"clear": 1, "review": 1, "secondary": 1}
    assert set(result["profiles"]) == {"mobile", "tablet", "desktop"}


def test_render_safe():
    from crawlumo.navigation import render

    data = dict(
        url="<script>bad()</script>",
        view="desktop",
        engine="msedge",
        final=dict(complete=False, reasons=["timeout"], network={}),
    )
    result = render(data)
    assert "<script>" not in result["html"]
    assert "timeout" in result["markdown"]


@pytest.mark.parametrize(
    "host,path,kind,expected",
    [
        ("www.google.ro", "/pagead/conversion/123", "image", "ad_endpoint"),
        ("www.google.com", "/maps/api", "image", "unclassified"),
        ("www.google-analytics.com", "/g/collect", "xhr", "analytics_endpoint"),
        ("www.google-analytics.com.evil.test", "/g/collect", "xhr", "unclassified"),
        ("s.ml-attr.com", "/p", "script", "unclassified"),
        ("s.ml-attr.com", "/p", "image", "pixel_host"),
        ("site.test", "/ads/logo", "image", "unclassified"),
        ("unknown.test", "/pixel", "image", "unclassified"),
    ],
)
def test_endpoint_scope(host, path, kind, expected):
    from crawlumo.navigation import purpose

    assert purpose("https://" + host + path + "?private", kind, "site.test") == expected


def test_secondary_cannot_mask_other_problems():
    net = dict(
        http_errors={},
        transport_errors={"image": 1},
        pending={},
        uncaught_js={},
        console_errors=1,
    )
    pixel = dict(purpose="pixel_host", resource="other_host/image")

    def assess(reasons=(), events=(pixel,), network=net):
        return classify(network, 200, True, dict(reasons=reasons), True, events)

    report = assess()
    assert report["complete"] and not report["strict_complete"]
    assert report["impact"]["level"] == "secondary"
    for fault in ("missing_styles", "empty_text", "possible_error_page"):
        assert assess([fault])["impact"]["level"] == "critical"
    assert not assess(["broken_images"])["complete"]
    assert not assess(network=net | dict(uncaught_js={"TypeError": 1}))["complete"]
    assert not assess(
        events=(pixel, dict(purpose="unclassified", resource="other_host/document"))
    )["complete"]
    assert not assess(events=())["complete"]


def test_abort_requires_recovered_source_and_http_deduplication():
    from crawlumo.navigation import Recorder

    class Page:
        def on(self, *args):
            pass

    class Request:
        resource_type = "media"
        url = "https://site.test/movie?private"
        failure = "net::ERR_ABORTED"

    rec = Recorder(Page(), "https://site.test/")
    req = Request()
    rec.start(req)
    rec.failure(req)
    assert rec.evidence(set())[0]["purpose"] == "unclassified"
    assert rec.evidence({req.url})[0]["purpose"] == "recovered_media"

    class Response:
        request = req
        status = 403

    rec.response(Response())
    rec.failure(req)
    events = rec.evidence({req.url})
    assert len(events) == 1 and events[0]["count"] == 1
    assert events[0]["purpose"] == "unclassified"
    assert "private" not in json.dumps(events)


def test_secondary_report_retains_strict_failure():
    from crawlumo.navigation import render

    report = render(
        dict(
            url="https://site.test/",
            view="desktop",
            engine="msedge",
            final=dict(
                complete=True,
                strict_complete=False,
                reasons=["transport_errors"],
                network={},
                impact=dict(
                    level="secondary",
                    secondary=["pixel_host"],
                    evidence=[
                        dict(
                            count=1,
                            resource="other_host/image",
                            outcome="csp",
                            purpose="pixel_host",
                        )
                    ],
                ),
            ),
        )
    )
    for value in report.values():
        assert "Complete with secondary issues" in value
        assert "Strict completion: no" in value
        assert "pixel_host" in value


@pytest.mark.skipif(
    not os.environ.get("CRAWLUMO_BROWSER"), reason="optional headless browser"
)
def test_blocked_pixel_and_missing_primary_styles():
    from playwright.sync_api import sync_playwright
    from crawlumo.navigation import Recorder, launch

    with sync_playwright() as api:
        browser, _ = launch(api)
        try:
            for style in (False, True):
                page = browser.new_page()
                url = "https://fixture.invalid/"
                rec = Recorder(page, url)

                def intercept(route):
                    if route.request.url == url:
                        body = (
                            '<link href="/main.css" rel="stylesheet">' if style else ""
                        )
                        route.fulfill(
                            content_type="text/html",
                            body=body
                            + '<main>Visible</main><img hidden src="https://px.ads.linkedin.com/pixel?secret-value">',
                        )
                    else:
                        route.abort()

                page.route("**/*", intercept)
                page.goto(url)
                data = rec.measure(page)
                record = classify(
                    rec.snapshot(), 200, True, data, True, rec.evidence(set())
                )
                assert record["impact"]["level"] == (
                    "critical" if style else "secondary"
                )
                assert record["complete"] is not style
                assert not record["strict_complete"]
                assert "secret-value" not in json.dumps(record)
                page.close()
        finally:
            browser.close()


@pytest.mark.parametrize(
    "url,kind,expected,level",
    [
        ("https://shop.app/pay/hop", "document", "payment_frame", "review"),
        ("https://shop.app/pay/hop", "fetch", "unclassified", "review"),
        ("https://store.test/cart.js", "xhr", "cart_state", "review"),
        (
            "https://store.test/cdn/shopifycloud/checkout-web/assets/mod.js",
            "other",
            "checkout_asset",
            "review",
        ),
        (
            "https://www.google.com/ccm/conversion/123",
            "fetch",
            "conversion_event",
            "secondary",
        ),
        ("https://q.stripe.com/csp-report", "other", "policy_report", "secondary"),
        (
            "https://cdn.attn.tv/attentive/dtag.js",
            "fetch",
            "marketing_tag",
            "secondary",
        ),
        ("https://www.googletagmanager.com/gtm.js", "script", "tag_manager", "review"),
        ("https://bat.bing.com/bat.js", "script", "ad_script", "secondary"),
        ("https://bat.bing.com/bat.js.bad", "script", "unclassified", "review"),
        ("https://bat.bing.com.example.org/bat.js", "script", "unclassified", "review"),
        ("https://other.test/cart.js", "xhr", "unclassified", "review"),
    ],
)
def test_functional_scope(url, kind, expected, level):
    from crawlumo.navigation import purpose, impact

    tag = purpose(url, kind, "store.test")
    assert tag == expected
    assert impact(["pending"], [{"purpose": tag, "resource": kind}])["level"] == level


def test_cart_recovery_needs_later_finished_json_request():
    from crawlumo.navigation import Recorder
    from types import SimpleNamespace

    class Page:
        def on(self, *args):
            pass

    class Request:
        resource_type = "xhr"
        method = "GET"
        failure = "net::ERR_ABORTED"
        url = "https://store.test/cart.js"

    rec = Recorder(Page(), "https://store.test/")

    def finish(path, ctype):
        req = Request()
        req.url = path
        rec.response(
            SimpleNamespace(status=200, request=req, headers={"content-type": ctype})
        )
        rec.finish(req)

    finish(Request.url, "application/json")
    rec.failure(Request())
    finish(Request.url + "?x", "application/json")
    finish(Request.url, "text/html")
    assert rec.evidence(set())[0]["purpose"] == "cart_state"
    finish(Request.url, "application/json")
    assert rec.evidence(set())[0]["purpose"] == "cart_read_recovered"
    rec.failure(Request())
    assert rec.evidence(set())[0]["purpose"] == "cart_state"


@pytest.mark.skipif(not os.environ.get("CRAWLUMO_BROWSER"), reason="optional browser")
def test_links_behind_overlay():
    from crawlumo.navigation import LINKS, launch
    from playwright.sync_api import sync_playwright

    with sync_playwright() as api:
        browser, _ = launch(api)
        try:
            page = browser.new_page()
            page.route(
                "**/*",
                lambda route: route.fulfill(
                    content_type="text/html",
                    body="""
            <a href="/products/item">Item</a><a href="/pricing">Price</a>
            <a href="https://other.test/pricing">Other</a>
            <div style="position:fixed;inset:0;background:white"></div>""",
                ),
            )
            page.goto("https://store.test/")
            assert page.evaluate(LINKS)["product"] == dict(
                rendered=1, in_view=1, center_reachable=0
            )
            page.locator("div").evaluate("n=>n.remove()")
            assert page.evaluate(LINKS)["pricing"] == dict(
                rendered=1, in_view=1, center_reachable=1
            )
        finally:
            browser.close()


def test_visual_embed_is_not_a_confirmed_outage():
    from crawlumo.navigation import purpose, impact

    url = "https://storage.googleapis.com/unicornstudio-production/embeds/scene"
    assert purpose(url, "fetch", "example.com") == "visual_embed"
    assert (
        purpose(url.replace("embeds/", "other/"), "fetch", "example.com")
        == "unclassified"
    )
    detail = impact(
        ["pending"], [dict(purpose="visual_embed", resource="other_host/fetch")]
    )
    assert detail["level"] == "review"
    assert detail["follow_up"]


@pytest.mark.skipif(not os.environ.get("CRAWLUMO_BROWSER"), reason="optional browser")
def test_media_context_keeps_missing_text_warning():
    from playwright.sync_api import sync_playwright
    from crawlumo.navigation import Recorder, launch

    with sync_playwright() as api:
        browser, _ = launch(api)
        try:
            page = browser.new_page()
            page.route(
                "https://example.org/**",
                lambda route: route.fulfill(
                    body="Video placeholder", content_type="text/html"
                ),
            )
            recorder = Recorder(page, "https://example.org/")
            for markup, empty in [
                ("<article></article>", True),
                (
                    "<h1>Interview</h1><article><iframe hidden src='about:blank'></iframe></article>",
                    True,
                ),
                (
                    "<h1>Interview</h1><article><iframe src='https://example.org/player'></iframe></article>",
                    False,
                ),
            ]:
                page.set_content(markup)
                result = recorder.measure(page)
                assert ("empty_text" in result["reasons"]) == empty
                if not empty:
                    check = next(
                        c
                        for c in result["layout"]["checks"]
                        if c["rule"] == "main_text"
                    )
                    assert check["status"] == "review"
                    assert "transcript" in check["advice"]
        finally:
            browser.close()


def test_pending_scene_requires_verified_frame_and_stable_controls():
    from types import SimpleNamespace
    from crawlumo.navigation import Recorder, impact, visual_child
    from crawlumo.web_audit import visual_warning

    parent = SimpleNamespace(url="https://store.example/", parent_frame=None)
    child = SimpleNamespace(
        parent_frame=parent,
        url="https://www.unicorn.studio/embed/test",
        is_detached=lambda: False,
    )

    class Request:
        method = "GET"
        resource_type = "fetch"
        url = "https://storage.googleapis.com/unicornstudio-production/embeds/example"
        frame = child

    rec = Recorder(SimpleNamespace(on=lambda *args: None), parent.url)
    req = Request()
    rec.start(req)
    assert visual_child(req, rec.host)
    assert impact(["pending"], rec.evidence(set()))["level"] == "review"
    assert impact(["pending"], rec.evidence(set(), True))["level"] == "review"
    from copy import copy

    second = Request()
    second.frame = copy(child)
    child.is_detached = lambda: True
    rec.start(second)
    rec.response(SimpleNamespace(request=second, status=200))
    assert not rec.replaced_scene(req)
    rec.finish(second)
    assert rec.replaced_scene(req)
    assert impact(["pending"], rec.evidence(set()))["level"] == "review"
    events = rec.evidence(set(), True)
    assessment = impact(["pending"], events)
    assert assessment["level"] == "secondary"
    assert visual_warning(dict(final={"impact": assessment}))
    assert impact(["pending", "uncaught_js"], events)["level"] == "review"
    assert impact(["pending", "empty_text"], events)["level"] == "critical"
    assert (
        impact(
            ["pending"],
            events + [{"resource": "same_host/fetch", "purpose": "unclassified"}],
        )["level"]
        == "review"
    )
    for field, value in (
        ("frame", parent),
        ("method", "POST"),
        ("url", "https://storage.googleapis.com/private"),
        (
            "url",
            "https://storage.googleapis.com.evil.example/unicornstudio-production/embeds/test",
        ),
    ):
        setattr(req, field, value)
        assert not visual_child(req, rec.host)
        delattr(req, field)
    second.frame.is_detached = lambda: True
    assert not rec.replaced_scene(req)
    child.is_detached = lambda: False
    req.resource_type = "script"
    req.url = "https://www.unicorn.studio/unicornStudio.umd.js"
    assert visual_child(req, rec.host)
    req.url += ".other"
    assert not visual_child(req, rec.host)
    req.url = "https://www.unicorn.studio/unicornStudio.umd.js"
    child.url = "https://www.unicorn.studio.evil.example/embed/test"
    assert not visual_child(req, rec.host)
    child.url = "https://www.unicorn.studio/embed/test"
    rec.issues[req] = "500"
    assert impact(["http_errors"], rec.evidence(set(), True))["level"] == "review"


@pytest.mark.skipif(not os.environ.get("CRAWLUMO_BROWSER"), reason="optional browser")
def test_surface_detects_drift_and_covered_controls():
    from playwright.sync_api import sync_playwright
    from crawlumo.navigation import SURFACE, launch

    with sync_playwright() as api:
        browser, _ = launch(api)
        try:
            page = browser.new_page()
            page.route(
                "https://site.example/**",
                lambda r: r.fulfill(
                    content_type="text/html",
                    body="<main>Product</main><button>Shop</button>",
                ),
            )
            page.goto("https://site.example/")
            first = page.evaluate(SURFACE)
            assert first and first == page.evaluate(SURFACE)
            page.evaluate("document.querySelector('button').style.marginLeft='10px'")
            second = page.evaluate(SURFACE)
            assert second and first != second
            page.evaluate("document.querySelector('main').innerText='Another'")
            assert second != page.evaluate(SURFACE)
            page.evaluate(
                "document.body.insertAdjacentHTML('beforeend','<div style=\"position:fixed;inset:0\"></div>')"
            )
            assert page.evaluate(SURFACE) is None
        finally:
            browser.close()


@pytest.mark.parametrize(
    "first,other,same",
    [
        ("?v=1234567890123", "?v=1234567890999", True),
        ("?v=1234567890123&lang=en", "?v=1234567890999&lang=en", False),
        ("?v=12", "?v=13", False),
        ("?lang=en", "?lang=es", False),
    ],
)
def test_scene_asset_is_narrow(first, other, same):
    from types import SimpleNamespace
    from crawlumo.navigation import scene_asset

    url = "https://storage.googleapis.com/unicornstudio-production/embeds/test"

    def key(query, frame="a"):
        return scene_asset(
            SimpleNamespace(
                url=url + query,
                resource_type="fetch",
                frame=SimpleNamespace(url="https://www.unicorn.studio/embed/" + frame),
            )
        )

    assert (key(first) == key(other)) is same
    assert key(first) != key(first, "b")
