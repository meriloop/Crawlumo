import os

import pytest

from crawlumo.answers import synthetic
from crawlumo.demo import demo
from crawlumo.output import html


@pytest.mark.skipif(
    not os.environ.get("CRAWLUMO_BROWSER"), reason="optional Chromium layout check"
)
def test_local_report(tmp_path):
    from playwright.sync_api import sync_playwright

    run = demo()
    run["answers"] = synthetic()
    file = tmp_path / "report.html"
    file.write_text(html(run), encoding="utf8")
    with sync_playwright() as api:
        with api.chromium.launch() as browser:
            for width in [375, 1150]:
                tab = browser.new_page(viewport=dict(width=width, height=910))
                tab.set_default_timeout(3000)
                tab.goto(file.as_uri())
                assert tab.evaluate("document.body.scrollWidth<=innerWidth")
                tab.select_option("#status", "fail")
                assert tab.locator("details[data-status]:visible").count() == 2
                tab.locator("details[data-status]:visible summary").first.click()
                assert tab.locator("details[data-status][open]").count() == 1
                tab.fill("#query", "nothing matches")
                assert not tab.locator("article").is_visible()
                tab.fill("#query", "lamps")
                assert tab.locator("article").is_visible()
                tab.fill("#filter", "2026-12-02")
                assert tab.locator(".answer:visible").count() == 1
                tab.close()
