import asyncio

import pytest

from crawlumo import scan, output
from crawlumo.live_dom import BrowserView

BASE = "https://audit.example"
URL = BASE + "/"
BODY = "<p>We deliver printed books worldwide.</p>"


def get(url):
    return dict(
        status=200, headers={}, text="User-agent: *" if url.endswith(".txt") else BODY
    )


def test_partial_observations(monkeypatch):
    monkeypatch.setattr(
        BrowserView,
        "capture",
        lambda *args: dict(dom="<html></html>", blocked={"script_error": 1}),
    )
    run = scan.site([URL], get=get, render=BrowserView("desktop"))
    page = run["pages"][0]
    assert run["summary"]["quality"] == {"partial_dom": 1}
    assert not run["summary"]["blocked_pages"]
    assert run["priorities"][0]["rule_id"] == "browser.capture"
    checks = {r["rule_id"]: r for r in page["checks"]}
    for key in (
        "dom.body",
        "page.heading",
        "page.title",
        "page.summary",
        "page.landmark",
    ):
        assert checks[key]["status"] == "unknown"
        assert checks[key]["evidence"]
    assert checks["html.body"]["status"] == "pass"
    for fn in (output.html, output.markdown):
        assert "Partial browser snapshot" in fn(run)


def test_fallback_and_study():
    def fail(*a):
        raise TimeoutError()

    run = scan.site([URL], get=get, render=fail, retain_context=True)
    assert run["pages"][0]["quality"] == "html_fallback"
    assert not run["context_blocks"]
    page = scan.page(URL, get=get)
    assert page["quality"] == "html_only"
    assert (
        next(r for r in page["checks"] if r["rule_id"] == "page.heading")["status"]
        == "fail"
    )


def test_partial_business(monkeypatch):
    pytest.importorskip("mcp")
    from crawlumo.mcp_server import server

    monkeypatch.setattr(scan, "fetch", get)
    monkeypatch.setattr(
        BrowserView,
        "capture",
        lambda *args: dict(dom=BODY, blocked={"request_limit": 1}),
    )
    app = server(origins=[BASE], browser=True)
    result = asyncio.run(
        app.call_tool("understand_business", dict(url=URL, view="desktop"))
    )[1]
    assert result["quality"] == "partial_dom"
    assert result["excerpts"] and all(row["partial"] for row in result["excerpts"])


@pytest.mark.parametrize("status", [403, 429, 500])
def test_no_retry_on_response(status):
    seen = []

    def refused(url):
        seen.append(url)
        return dict(status=status, headers={}, text="")

    page = scan.page(URL, get=refused)
    assert seen == [BASE + "/robots.txt"]
    assert page["quality"] == "unavailable"
    assert page["diagnostics"]["robots_status"] == status


def test_timeout_budget_and_recovery():
    seen = []

    def slow(url):
        seen.append(url)
        if seen.count(url) == 1:
            raise TimeoutError()
        return get(url)

    page = scan.page(URL, get=slow)
    assert page["diagnostics"]["timeout_retries"] == 2
    assert page["quality"] == "html_only"
    seen.clear()

    def down(url):
        seen.append(url)
        raise TimeoutError()

    page = scan.page(URL, get=down)
    assert len(seen) == 2 and page["diagnostics"]["robots_error"] == "timeout"


def test_redirect_reason_without_following():
    seen = []

    def redirect(url):
        seen.append(url)
        return dict(
            status=302,
            headers={"location": "https://elsewhere.example/private"},
            text="",
        )

    page = scan.page(URL, get=redirect)
    assert seen == [BASE + "/robots.txt"]
    assert page["diagnostics"]["redirect_reason"] == "different_origin"
    assert "elsewhere" not in str(page)


def test_sitemap_isolates_bad_entries_and_bounds_indexes():
    from crawlumo.mcp_server import eligible

    requested = []

    def read(url):
        requested.append(url)
        r = get(url)
        if url.endswith("sitemap.xml"):
            r["text"] = (
                '<sitemapindex xmlns="urn:example">'
                + "".join(
                    f"<sitemap><loc>{URL}{n}.xml</loc></sitemap>" for n in range(5)
                )
                + "</sitemapindex>"
            )
        elif url.endswith(".xml"):
            links = [
                "broken",
                URL + "cart",
                "https://other.example/",
                URL + "?q=1",
                URL + "about",
                URL + "about",
            ]
            r["text"] = (
                "<urlset>"
                + "".join(f"<url><loc> {link} </loc></url>" for link in links)
                + "</urlset>"
            )
        return r

    run = scan.site([URL], get=read, sitemap=True, accept_link=eligible)
    assert run["sample"] == [URL, URL + "about"]
    assert requested == [
        URL + v
        for v in ("robots.txt", "sitemap.xml", "0.xml", "1.xml", "2.xml", "", "about")
    ]
    assert dict(run["skipped"]) == {"map_limit": 2, "map_excluded": 12}


def test_invalid_map_never_reports_complete():
    run = scan.site([URL], get=get, sitemap=True)
    assert run["skipped"] == [["sitemap", "invalid"]]
    assert all(p["compliance"] is None for p in run["profiles"].values())


@pytest.mark.parametrize(
    "label,codec,phrase",
    [
        ("windows-1251", "cp1251", "Watch repair"),
        ("ISO-8859-1", "cp1252", "Café €"),
        ("gb2312", "gbk", "\u5546\u5e97"),
    ],
)
def test_legacy_documents(label, codec, phrase):
    text = f'<meta charset="{label}"><h1>{phrase}</h1>'
    assert scan.decode_document(text.encode(codec), "text/html", "/") == (text, codec)
    assert (
        scan.decode_document(
            phrase.encode(codec), f'text/html; charset="{label}"', "/"
        )[0]
        == phrase
    )


def test_charset_limits_and_bom():
    assert (
        scan.decode_document(
            "Book".encode("utf-8-sig"), "text/html; charset=cp1251", "/"
        )[0]
        == "Book"
    )
    with pytest.raises(ValueError, match="charset"):
        scan.decode_document(b"abc", "text/html; charset=rot13", "/")
    with pytest.raises(ValueError, match="charset"):
        scan.decode_document(bytes([255]), "text/plain; charset=cp1251", "/robots.txt")


def test_mcp_sitemap_snapshot():
    pytest.importorskip("mcp")
    from crawlumo.mcp_server import server

    data = {URL + k: get(URL + k) for k in ["", "robots.txt", "about", "sitemap.xml"]}
    data[URL + "sitemap.xml"]["text"] = (
        f"<urlset><url><loc>{URL}about</loc></url></urlset>"
    )
    result = asyncio.run(
        server().call_tool("audit_site", dict(urls=[URL], snapshot=data, sitemap=True))
    )[1]
    assert result["summary"]["quality"] == {"html_only": 2}


@pytest.mark.parametrize(
    "blocked,lang,status",
    [({}, "en", "pass"), ({}, "fr", "fail"), ({"method": 1}, "fr", "unknown")],
)
def test_browser_conflicts(monkeypatch, blocked, lang, status):
    src = '<html lang="en"><body><main>Cat</main></body></html>'
    dom = f'<html lang="{lang}"><body><main>Dog</main><button></button></body></html>'
    monkeypatch.setattr(
        BrowserView, "capture", lambda *args: dict(dom=dom, blocked=blocked)
    )
    p = scan.page(
        URL,
        get=lambda url: get(url) if url.endswith(".txt") else dict(get(url), text=src),
        render=BrowserView("desktop"),
    )
    rows = {r["rule_id"]: r for r in p["checks"]}
    assert rows["dom.identity"]["status"] == status
    assert rows["action.labels"]["status"] == ("unknown" if blocked else "fail")
    assert p["browser"]["main_text"] == "changed"


def test_added_language_is_not_conflict(monkeypatch):
    monkeypatch.setattr(
        BrowserView,
        "capture",
        lambda *args: dict(dom='<html lang="en"><body>' + BODY + "</body></html>"),
    )
    p = scan.page(URL, get=get, render=BrowserView("desktop"))
    row = next(r for r in p["checks"] if r["rule_id"] == "dom.identity")
    assert row["status"] == "unknown"
    assert row["evidence"][0]["value"]["dom"]["lang"] == "en"
    assert p["browser"]["main_text"] == "unchanged"
