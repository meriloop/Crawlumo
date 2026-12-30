import pytest

from crawlumo import scan
from crawlumo.browser_evidence import qualify, describe
from crawlumo.live_dom import BrowserView
from crawlumo.repairs import plan
from crawlumo.responsive import assess

URL = "https://shop.example/"


def measured(clip=False):
    return assess(
        dict(
            width=390,
            scroll=950,
            meta=1,
            controls=1,
            tiny=0,
            paragraphs=1,
            small=0,
            characters=100,
            headings=1,
            flexible=True,
            locked=False,
            noindex=False,
            clip=clip,
        ),
        (390, 844),
    )


def capture(monkeypatch, blocked):
    body = '<html lang="en"><title>Shop</title><main><h1>Shop</h1><p>Sample text for the shop.</p><button>Go</button></main></html>'

    def get(u):
        return dict(
            status=200, headers={}, text="User-agent: *" if u.endswith(".txt") else body
        )

    monkeypatch.setattr(
        BrowserView,
        "capture",
        lambda *args: dict(
            dom=body,
            blocked=blocked,
            layout=measured(),
            accessible_names={"button": dict(total=1, unnamed=0)},
        ),
    )
    return scan.site([URL], get=get, render=BrowserView("mobile", engine="msedge"))


def test_partial_layout_is_not_a_defect(monkeypatch):
    run = capture(monkeypatch, {"robots_unknown": 1})
    page = run["pages"][0]
    layout = page["browser"]["layout"]
    qualify(layout, True)
    assert layout["checks"][2]["observed_status"] == "fail"
    assert layout["checks"][2]["status"] == "unknown"
    assert "fail" not in layout["counts"]
    assert not plan(run)["tasks"]


def test_browser_overflow_reaches_repair_plan(monkeypatch):
    run = capture(monkeypatch, {})
    p = run["pages"][0]
    assert any(t["rule"] == "horizontal_overflow" for t in plan(run)["tasks"])
    assert "Document 950px at 390px" in describe(p)


def test_clipped_overflow_needs_review():
    assert measured(True)["checks"][2]["status"] == "review"
    assert measured("bad") is None


def test_engine_allowlist():
    with pytest.raises(ValueError):
        BrowserView("mobile", engine="unknown")


def test_dom_replay_without_layout():
    from crawlumo.browser_evidence import add_overflow

    sample = dict(quality="observed_dom", checks=[])
    add_overflow(sample)
    assert sample["checks"] == []
