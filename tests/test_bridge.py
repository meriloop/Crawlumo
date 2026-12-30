import asyncio
from types import SimpleNamespace
import json
import pytest
from crawlumo import bridge, scan
from crawlumo.mcp_server import main, server

BASE = "https://site.example"
URL = BASE + "/"
TREE = '- heading "Guide" [level=1]\n- button "Show prices"\n- link "Book"\n- link "Book"\n- button "Download"'
DOM = {
    "url": URL,
    "total": 4,
    "items": [
        ["heading", "Guide", ""],
        ["button", "Plans", "Show prices"],
        ["link", "Book", ""],
        ["button", "Download", ""],
    ],
}


def get(url):
    return dict(
        status=200,
        headers={},
        text="User-agent: *"
        if url.endswith("txt")
        else '<main><h1>Guide</h1><button aria-label="Show prices">Plans</button><a href="/book">Book</a></main>',
    )


class Server:
    def __init__(self, other=False):
        self.calls = []
        self.other = other

    async def call_tool(self, name, args):
        url = URL + "other" if self.other else URL
        self.calls.append((name, args))
        if name == "emulate":
            data = "ok"
        elif name == "run":
            assert "task.close()" in args["code"]
            data = json.dumps(dict(dom={**DOM, "url": url}, tree=TREE))
        elif name == "new_page":
            data = "1: about:blank\n2: about:blank [selected]"
        elif name == "browser_evaluate":
            data = "### Result\n" + json.dumps(DOM) + "\n### Ran Playwright code"
        elif name == "evaluate_script":
            data = "```json\n" + json.dumps(DOM) + "\n```"
        elif name == "take_snapshot":
            assert args["pageId"] == 2
            data = f'uid=1_0 RootWebArea url="{url}"\n' + "\n".join(
                f"uid=1_{i} " + s[2:] for i, s in enumerate(TREE.splitlines(), 1)
            )
        elif name == "browser_snapshot":
            data = f"- Page URL: {url}\n### Snapshot r1\n```yaml\n{TREE}\n```"
        else:
            assert name in ("navigate_page", "browser_navigate") and args["url"] == URL
            data = "ok"
        return SimpleNamespace(isError=False, content=[SimpleNamespace(text=data)])


@pytest.mark.parametrize("provider", bridge.NAMES)
def test_provider_formats(provider):
    dom, tree = asyncio.run(bridge.collect(Server(), provider, URL))
    result = bridge.compare_views(scan.page(URL, get), provider, dom, tree)
    assert result["counts"] == {"matched": 2, "alternate_name": 1, "ambiguous": 1}
    assert result["evidence"][1]["alternate_html_matches"] == 1
    assert result["evidence"][3]["html_matches"] == 0
    assert result["write_allowed"] is False
    with pytest.raises(ValueError):
        dom, tree = asyncio.run(bridge.collect(Server(True), provider, URL))
        bridge.compare_views(scan.page(URL, get), provider, dom, tree)


def test_narrow_devtools_before_navigation():
    client = Server()
    asyncio.run(bridge.collect(client, "devtools", URL, viewport=(390, 844)))
    assert client.calls[1] == ("emulate", dict(pageId=2, viewport="390x844x1"))
    assert client.calls[2][0] == "navigate_page"


def test_truncation_and_redaction():
    synthetic_address = "private" + "@" + "example.org"
    result = bridge.compare_views(
        scan.page(URL, get),
        "neo",
        dict(url=URL, total=1, items=[["link", synthetic_address, ""]]),
        f'- link "{synthetic_address}"\noutput omitted',
    )
    assert result["status"] == "partial" and synthetic_address not in str(result)
    assert result["counts"] == {"excluded": 1}
    assert not bridge.parse_ax('- text: button "Book"', "neo")[0]


@pytest.mark.parametrize(
    "args",
    [
        ["--neo-port", "99999", "--bridge-url", URL],
        ["--bridge-url", URL],
        ["--neo-port", "9200"],
        ["--neo-port", "9200", "--bridge-url", URL, "--transport", "streamable-http"],
        ["--devtools-mcp", "missing.js", "--bridge-url", URL],
    ],
)
def test_startup_guards(args):
    with pytest.raises(SystemExit):
        main(args)


def test_mcp_authorization_and_denial(monkeypatch):
    pytest.importorskip("mcp")
    seen = []

    def refused(url):
        seen.append(url)
        return dict(status=403, headers={}, text="")

    monkeypatch.setattr(scan, "fetch", refused)
    app = server(origins=[BASE], bridges={"neo": 9200}, bridge_urls=[URL])

    async def run():
        for u, p in [(URL + "extra", "neo"), (URL, "playwright")]:
            with pytest.raises(Exception, match="bridge-url"):
                await app.call_tool("audit_browser", dict(url=u, provider=p))
        result = (await app.call_tool("audit_browser", dict(url=URL, provider="neo")))[
            1
        ]
        assert (
            result["status"] == "unavailable"
            and result["reason"] == "crawl_unconfirmed"
        )
        assert seen == [URL + "robots.txt"]

    asyncio.run(run())


def test_no_dynamic_settings():
    pytest.importorskip("mcp")
    with pytest.raises(ValueError):
        server(bridges={"neo": 9200}, bridge_urls=[URL])
    app = server()
    tools = asyncio.run(app.list_tools())
    tool = next(t for t in tools if t.name == "audit_browser")
    assert set(tool.inputSchema["properties"]) == {
        "url",
        "provider",
        "offset",
        "width",
        "height",
    }


def test_next_page_and_out_of_range():
    page = scan.page(URL, get)
    first = bridge.compare_views(
        page,
        "neo",
        dict(url=URL, total=504, cut=True, items=[["button", "Book", ""]] * 500),
        TREE,
    )
    assert first["browser"]["next_offset"] == 500 and first["status"] == "partial"
    second = bridge.compare_views(page, "neo", dict(DOM, total=504), TREE, 500)
    assert second["browser"]["next_offset"] is None
    assert second["browser"]["sampled"] == 4 and second["status"] == "partial"
    stale = bridge.compare_views(
        page, "neo", dict(url=URL, total=4, items=[]), TREE, 80
    )
    assert not stale["evidence"] and stale["status"] == "partial"
    with pytest.raises(ValueError):
        asyncio.run(bridge.collect(Server(), "neo", URL, -1))


def test_complete_reference_and_no_preview_losses():
    body = (
        "<h2>Topics</h2>"
        + "".join(f'<a href="/p{i}">Link {i}</a>' for i in range(177))
        + "".join(f"<button>Button {i}</button>" for i in range(76))
    )

    def many(url):
        return get(url) if url.endswith("txt") else dict(get(url), text=body)

    page = scan.page(URL, many, retain_elements=True)
    rows = (
        [["heading", "Topics", ""]]
        + [["link", f"Link {i}", ""] for i in range(177)]
        + [["button", f"Button {i}", ""] for i in range(76)]
    )
    tree = "\n".join(f'- {role} "{label}"' for role, label, _ in rows)
    result = bridge.compare_views(
        page, "neo", dict(url=URL, total=len(rows), items=rows), tree
    )
    assert result["status"] == "observed" and not result["partial_reasons"]
    assert result["counts"] == {"matched": 254}
    assert all(r["html_matches"] == 1 for r in result["evidence"])
    assert result["browser"]["next_offset"] is None
    clipped = bridge.compare_views(
        scan.page(URL, many), "neo", dict(url=URL, total=len(rows), items=rows), tree
    )
    assert clipped["partial_reasons"] == ["html_limit"]


def test_nested_role_is_evidence_not_equivalence():
    tree = '- heading [level=2]:\n  - link "Topics" [ref=e1]'
    dom = dict(url=URL, total=1, items=[["heading", "Topics", ""]])
    result = bridge.compare_views(scan.page(URL, get), "neo", dom, tree)
    assert result["agent"]["roles"] == {"heading": 1, "link": 1}
    assert result["agent"]["unnamed"] == 1
    assert result["evidence"][0]["other_agent_roles"] == ["link"]
    assert result["counts"] == {"different_role": 1}
    assert result["comparison"]["status"] == "limited"


def test_collection_reasons_separate_from_redaction():
    page = scan.page(URL, get)
    view = dict(url=URL, total=1, items=[["link", "https://site.example/", ""]])
    result = bridge.compare_views(page, "neo", view, TREE)
    assert (
        result["comparison"]["excluded"] == 1
        and result["comparison"]["status"] == "limited"
    )
    assert result["browser"]["sampled"] == 1
    result = bridge.compare_views(
        page, "neo", dict(view, stable=False), "# cut: more below\n" + TREE
    )
    assert set(result["partial_reasons"]) == {"unstable_elements", "snapshot_truncated"}
    broken = bridge.compare_views(page, "neo", view, TREE + '\n- button "oops')
    assert "snapshot_parse_error" in broken["partial_reasons"]


def test_quoted_keys_and_direct_text():
    tree = """- 'button "Part #1" [expanded] [ref=e4]'
- 'link "Open: Annie''s page" [ref=e5]': "#"
- link [ref=e6]: Code guide
- link [ref=e7]:
  - /url: /chapter
  - code [ref=e8]: Chapter
- heading [level=2]:
  - link "Other role" [ref=e9]
- link [ref=e10]:
- text: Unrelated
- heading [level=2]:
  - text: "Overview"
  - 'link "Link to this section: Overview" [ref=e11]':
"""
    stats = {}
    result, limited = bridge.parse_ax(tree, "neo", stats=stats)
    assert not limited and stats["text_labels"] == 3
    assert result == [
        ["button", "Part #1"],
        ["link", "Open: Annie's page"],
        ["link", "Code guide"],
        ["link", "Chapter"],
        ["heading", ""],
        ["link", "Other role"],
        ["link", ""],
        ["heading", "Overview"],
        ["link", "Link to this section: Overview"],
    ]
    assert "Unrelated" not in str(result)


def test_visible_child_evidence_is_disclosed():
    result = bridge.compare_views(
        scan.page(URL, get),
        "neo",
        dict(url=URL, total=1, items=[["link", "Guide", ""]]),
        "- link [ref=e4]:\n  - strong [ref=e5]: Guide",
    )
    assert result["agent"]["named"] == 0
    assert result["agent"]["text_labels"] == 1
    assert result["evidence"][0]["text_matches"] == 1


@pytest.mark.parametrize(
    "size",
    [(0, 720), (319, 720), (1280, 2161), (3841, 720), (True, 720), ("597", 1102)],
)
def test_viewport_bounds(size):
    with pytest.raises(ValueError):
        bridge.check_viewport(*size)


@pytest.mark.parametrize("measured", [None, [597, 1102], [1280, 719], [1280, "720"]])
def test_viewport_mismatch_is_explicit(measured):
    result = bridge.compare_views(
        scan.page(URL, get),
        "neo",
        dict(DOM, viewport=measured),
        TREE,
        requested=(1280, 720),
    )
    assert result["partial_reasons"] == ["viewport_mismatch"]
    assert result["status"] == "partial"
    assert result["browser"]["viewport_matched"] is False
    assert result["browser"]["requested_viewport"] == [1280, 720]


@pytest.mark.parametrize("settled", [True, False])
def test_playwright_rechecks_shifted_buttons(monkeypatch, settled):
    client = Server()
    reads = []

    async def pair(call, probe, url):
        reads.append(url)
        y = 100 if settled and len(reads) > 1 else 150
        return {
            "buttonBoxes": {"0": [1, 1, 10, 10], "1": [1, 100, 10, 10]},
            "_refBoxes": {"fixed": [1, 1, 10, 10], "copy": [1, y, 10, 10]},
        }, str(len(reads))

    monkeypatch.setattr(bridge, "playwright_pair", pair)
    dom, tree = asyncio.run(bridge.collect(client, "playwright", URL))
    assert reads == [URL, URL] and tree == "2"
    assert dom["_refBoxes"]["copy"][1] == (100 if settled else 150)
    assert client.calls == [("browser_navigate", {"url": URL})]
