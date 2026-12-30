import asyncio
import os

import pytest

from crawlumo.navigation import observe
from crawlumo.navigation_actions import explore_target, retry_reason


def sample(reasons, status=200, http=None):
    return dict(
        status=status,
        final=dict(
            complete=not reasons, reasons=reasons, network=dict(http_errors=http or {})
        ),
    )


@pytest.mark.parametrize("code", [401, 403, 429])
def test_no_retry_denials(code):
    assert not retry_reason(sample(["pending"], status=code))
    assert not retry_reason(
        sample(["pending"], http={"other_host/document " + str(code): 1})
    )


def test_one_fresh_retry_retains_first(monkeypatch):
    from crawlumo import navigation

    seen = []

    def run(*args):
        seen.append(args)
        return sample(["pending"] if len(seen) == 1 else [])

    monkeypatch.setattr(navigation, "_attempt", run)
    result = observe("unused", "desktop", set(), retry=True)
    assert len(seen) == 2
    assert not result["final"]["complete"]
    assert result["retry"]["outcome"] == "recovered"
    assert result["retry"]["attempt"]["final"]["complete"]
    monkeypatch.setattr(navigation, "_attempt", lambda *args: sample(["pending"]))
    assert (
        observe("unused", "desktop", set(), retry=True)["retry"]["outcome"]
        == "unresolved"
    )
    assert "retry" not in observe("unused", "desktop", set())


def test_mcp_action_gate():
    pytest.importorskip("mcp")
    from crawlumo.mcp_server import server

    origin = "http://localhost:3000"

    async def call(enabled, **kwargs):
        app = server(observe_origins=[origin], interact=enabled)
        return await app.call_tool("audit_navigation", dict(url=origin + "/", **kwargs))

    with pytest.raises(Exception, match="interact"):
        asyncio.run(call(False, target="auto"))
    with pytest.raises(Exception, match="one target"):
        asyncio.run(call(True, target_label="More", target="heading"))


@pytest.mark.skipif(not os.environ.get("CRAWLUMO_BROWSER"), reason="optional browser")
def test_target_and_guardrails():
    from playwright.sync_api import sync_playwright
    from crawlumo.navigation import launch

    with sync_playwright() as pw:
        browser, _ = launch(pw)
        try:
            page = browser.new_page()
            page.route(
                "**/*",
                lambda r: r.fulfill(content_type="text/html", body="<main>Test</main>"),
            )
            page.goto("https://store.test/")
            content = """<div style="height:2200px"></div>
             <a href="/products/item">Winter coat</a><div style="height:600px"></div>"""
            modal = """<div role="dialog" style="position:fixed;inset:0;background:white">
              <button onclick="this.parentNode.remove()">Close</button></div>"""
            page.set_content(content + modal)
            result = explore_target(page, "product", None)
            assert result["state"] == "reachable"
            assert any(x.get("scrolled") for x in result["events"])
            assert any(x.get("close_attempted") for x in result["events"])
            assert page.url == "https://store.test/"
            for box in (
                modal.replace("Close", "Accept"),
                modal.replace("Close", "Cookie consent"),
                modal.replace("<button", "<button form=payment"),
                modal.replace("<button", "<button type=submit"),
                modal.replace("<button", "<button>Dismiss</button><button"),
                modal.replace("<button", "Cookie preferences<button"),
            ):
                page.set_content(content + box)
                result = explore_target(page, "auto", "Winter coat")
                assert result["state"] == "covered"
                assert not any(x.get("close_attempted") for x in result["events"])
            page.set_content(
                '<a href="/pricing" style="position:fixed;top:-50px">Pricing</a><h1>Visible</h1>'
            )
            assert (
                explore_target(page, "auto", None)["events"][0]["target"] == "heading"
            )
            page.set_content(
                '<section style="position:relative"><h2 style="pointer-events:none">Details</h2><a href="/test" style="position:absolute;inset:0"></a></section>'
            )
            assert (
                explore_target(page, "auto", None)["events"][0]["target"] == "card_link"
            )
            page.set_content(
                '<section style="position:relative"><h2 style="pointer-events:none">Details</h2><a aria-hidden="true" href="/test" style="position:absolute;inset:0"></a><a style="position:relative" href="/more">More</a></section>'
            )
            assert (
                explore_target(page, "auto", None)["events"][0]["target"] == "card_link"
            )
            page.set_content("<h1>Visible</h1>")
            assert explore_target(page, "auto", None)["state"] == "reachable"
            assert explore_target(page, "auto", "Missing")["state"] == "not_found"
            page.set_content('<a href="/docs">Documentation</a>')
            assert (
                explore_target(page, "auto", None)["events"][0]["target"]
                == "internal_link"
            )
            assert explore_target(page, "pricing", None)["state"] == "not_found"
        finally:
            browser.close()


def test_retry_render():
    from crawlumo.navigation import render

    point = dict(complete=True, network={}, reasons=[])
    retry = dict(
        engine="msedge",
        status=200,
        final=point,
        after_actions=point,
        interaction=dict(
            state="reachable",
            events=[dict(step="dismiss", state="covered", close_attempted=True)],
        ),
    )
    audit = dict(
        url="https://example.org/",
        engine="msedge",
        view="desktop",
        status=503,
        final=dict(complete=False, reasons=["document_status"], network={}),
        retry=dict(reason="transient_navigation", outcome="recovered", attempt=retry),
    )
    for output in render(audit).values():
        for part in [
            "HTTP 503",
            "HTTP 200",
            "close_attempted",
            "After Actions",
            "recovered",
        ]:
            assert part in output


def test_retry_after_scroll():
    result = sample([])
    result["after_actions"] = sample(["pending"])["final"]
    assert retry_reason(result) == "unfinished_after_actions"
    result["after_actions"]["network"]["http_errors"] = {"other_host/fetch 403": 1}
    assert retry_reason(result) is None


def test_settle_tracks_new_work_and_keeps_pending_failures():
    from crawlumo.navigation_actions import settle_requests

    pending = {"existing"}

    class Page:
        elapsed = 0

        def wait_for_timeout(self, ms):
            self.elapsed += ms
            if self.elapsed == 200:
                pending.remove("image")
                pending.add("next")
            if self.elapsed == 400:
                pending.remove("next")

    page = Page()
    assert settle_requests(page, pending, {"existing"}) is None
    pending.add("image")
    assert settle_requests(page, pending, {"existing"}) == dict(
        initial=1, remaining=0, wait_ms=400
    )
    pending.add("stalled")
    assert settle_requests(page, pending, {"existing"}) == dict(
        initial=1, remaining=1, wait_ms=2500
    )
    assert pending == {"existing", "stalled"}


def test_recheck_after_scroll_does_not_click_again():
    pytest.importorskip("playwright.sync_api")
    pending = set()

    class Page:
        url = "https://example.org/"

        def evaluate(self, probe, args):
            if args["step"] == "inspect":
                return dict(state="offscreen", target="pricing")
            if args["step"] == "scroll":
                pending.add("image")
                return dict(state="offscreen", target="pricing", scrolled=True)
            if args["step"] == "dismiss":
                return dict(state="reachable", target="pricing")
            assert args["step"] == "verify"
            return dict(state="covered", target="pricing")

        def wait_for_timeout(self, ms):
            if ms == 100:
                pending.clear()

    result = explore_target(Page(), "auto", None, pending=pending)
    assert result["state"] == "covered"
    assert result["events"][-1]["requests"]["remaining"] == 0
