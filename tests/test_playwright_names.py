"""Playwright can remove a parent name repeated on a graphic in AI snapshots."""

import asyncio
import pytest
from crawlumo import bridge

pytest.importorskip("mcp")
URL = "https://example.org/"
FULL = '- button [ref=e9] [cursor=pointer]:\n  - img "Copy" [ref=e10]'
NAMED = '- button "Copy" [ref=e9]'


def snapshot(body, url=URL):
    return f"- Page URL: {url}\n### Snapshot\n```yaml\n{body}\n```"


def check(full, response):
    calls = []

    async def call(tool, **kw):
        calls.append((tool, kw))
        if response is None:
            raise ValueError("Depth not supported")
        return response

    raw = snapshot(full)
    confirmed = asyncio.run(bridge.verify_graphic_controls(call, URL, raw))
    stats = {}
    rows, _ = bridge.parse_ax(raw, "playwright", stats=stats, confirmed=confirmed)
    return calls, rows, stats


def test_same_ref_and_depth_confirm_multiple_buttons():
    full = FULL + "\n" + FULL.replace("e9", "e11").replace("e10", "e12")
    calls, rows, stats = check(
        full, snapshot(NAMED + "\n" + NAMED.replace("e9", "e11"))
    )
    assert calls == [("browser_snapshot", {"depth": 1})]
    assert rows == [["button", "Copy"]] * 2
    assert stats["verified_indices"] == {0, 1}
    assert stats["unnamed"] == stats["text_labels"] == 0


@pytest.mark.parametrize(
    "response",
    [
        None,
        snapshot(NAMED, URL + "other"),
        snapshot(NAMED.replace("e9", "e99")),
        snapshot(NAMED.replace("Copy", "Delete")),
        snapshot(NAMED.replace("button", "link")),
        snapshot(NAMED + "\n" + NAMED),
        snapshot("  " + NAMED),
        snapshot(FULL),
        "invalid response",
    ],
)
def test_uncorroborated_child_stays_unresolved(response):
    _, rows, stats = check(FULL, response)
    assert rows == [["button", ""]]
    assert stats["unnamed"] == 1 and not stats["verified_indices"]


def test_no_followup_for_private_label_or_sibling():
    assert not check(FULL.replace("Copy", "token: redacted"), snapshot(NAMED))[0]
    assert not check(FULL.replace("  - img", "- img"), snapshot(NAMED))[0]


def test_limit_depth_requests():
    full = "\n".join(
        "  " * i + f"- link [ref=e{i}]:\n" + "  " * (i + 1) + '- img "Copy"'
        for i in range(10)
    )
    calls, _, _ = check(full, None)
    assert len(calls) == 4


def test_devtools_unnamed_link_keeps_role_without_exporting_url():
    stats = {}
    rows, _ = bridge.parse_ax(
        'uid=1_1 link url="https://example.org/"\nuid=1_2 link url="unfinished',
        "devtools",
        stats=stats,
    )
    assert rows == [["link", ""]]
    assert stats["unnamed"] == 1 and stats["invalid"] == 1
    assert "example.org" not in str(stats)


def test_snapshot_only_button_is_separate_from_displayed_controls():
    from crawlumo import scan

    page = scan.page(
        URL,
        lambda url: dict(
            status=200,
            headers={},
            text="User-agent: *" if url.endswith("txt") else "<h1>Setup</h1>",
        ),
    )
    dom = dict(url=URL, total=1, items=[["heading", "Setup", ""]], transparentButtons=2)
    result = bridge.compare_views(
        page,
        "playwright",
        dom,
        snapshot(
            '- heading "Setup"\n- button "Copy code"\n- button "Copy code"\n- button "token: secret"'
        ),
    )
    assert result["agent"]["snapshot_only_buttons"] == [
        {"name": "Copy code", "count": 2}
    ]
    assert result["browser"]["zero_opacity_buttons"] == 2
    assert result["browser"]["total"] == 1 and result["comparison"]["unresolved"] == 0


def test_recovered_graphic_uses_button_box_not_image():
    tree = snapshot(FULL)

    boxed = snapshot(
        FULL.replace("[cursor=pointer]", "[cursor=pointer] [box=5,7,30,30]").replace(
            "[ref=e10]", "[ref=e10] [box=10,12,20,20]"
        )
    )
    assert bridge.playwright_bounds(boxed, URL) == {"e9": [5, 7, 30, 30]}
    stats = {}
    bridge.parse_ax(tree, "playwright", stats=stats, confirmed={0: "Copy"})
    assert stats["button_refs"] == {0: "e9"}


def test_boxed_disabled_buttons_without_refs():
    tree = snapshot(
        '- button "Load" [disabled] [box=4,5,60,30]\n- button "Load" [disabled] [box=4,45,60,30]'
    )
    bounds = bridge.playwright_bounds(tree, URL)
    assert not bridge.playwright_bounds(tree, URL + "wrong")
    stats = {}
    rows, _ = bridge.parse_ax(tree, "playwright", stats=stats)
    assert rows == [["button", "Load"]] * 2
    assert [bounds[ref][1] for ref in stats["button_refs"].values()] == [5, 45]
    assert not bridge.playwright_bounds(snapshot('- button "fake [box=1,2,3,4]"'), URL)


def test_graphic_after_url_and_compound_control():
    full = '- link [ref=e3]:\n  - /url: /guide\n  - img "Guide"\n- button [ref=e4]:\n  - generic [ref=e5]:\n    - text: Find'
    calls, rows, stats = check(
        full, snapshot('- link "Guide" [ref=e3]\n- button "Find" [ref=e4]')
    )
    assert rows == [["link", "Guide"], ["button", "Find"]]
    assert stats["verified_indices"] == {0, 1}


@pytest.mark.parametrize("provider", ["playwright", "neo"])
def test_depth_snapshot_must_confirm_own_heading(provider):
    body = '- heading [level=2] [ref=e1]:\n  - link "Guide" [ref=e2]'
    raw = snapshot(body) if provider == "playwright" else body

    async def call(tool, **kw):
        assert kw == {"depth": 1}
        return snapshot('- heading "Guide" [level=2] [ref=e1]')

    for ref in ("e1", "e9"):

        async def read(tool, **kw):
            return (await call(tool, **kw)).replace("e1", ref)

        depths = (
            {"1": [f'- heading "Guide" [level=2] [ref={ref}]']}
            if provider == "neo"
            else None
        )
        confirmed = asyncio.run(
            bridge.verify_graphic_controls(read, URL, raw, neo_depths=depths)
        )
        rows, _ = bridge.parse_ax(raw, provider, confirmed=confirmed)
        assert rows == [["heading", "Guide" if ref == "e1" else ""], ["link", "Guide"]]


def test_exact_depth_can_restore_leaf_but_never_wrong_reference():
    body = "    - button [ref=e3] [box=2,5,70,20]"
    dom = dict(
        stable=True,
        items=[["button", "DELETE", ""]],
        elementBoxes={"0": [2, 5, 70, 20]},
        _refBoxes={"e3": [2, 5, 70, 20]},
    )
    for ref in ("e3", "e4"):

        async def call(tool, **kw):
            assert kw == {"depth": 2}
            return snapshot(f'    - button "Delete" [ref={ref}]')

        confirmed = asyncio.run(
            bridge.verify_graphic_controls(call, URL, snapshot(body), dom=dom)
        )
        assert confirmed == ({0: "Delete"} if ref == "e3" else {})


def test_neo_full_snapshot_box_on_disabled_button():
    body = '- button "Save" [disabled] [box=5,12,44,17]'
    stats = {}
    bridge.parse_ax(body, "neo", stats=stats)
    assert bridge.playwright_bounds(body)[stats["button_refs"][0]] == [5, 12, 44, 17]
