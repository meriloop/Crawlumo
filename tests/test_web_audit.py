import pytest

from crawlumo import scan, web_audit
from crawlumo.output import html, markdown
from crawlumo.showcase import BASE, records


def measure_sample(fields, progress=None, data=None):
    from crawlumo.mcp_server import eligible
    from crawlumo.signals import browser_url

    get = (data or records(False)).__getitem__
    timer = web_audit.Timeline(progress)
    timer.begin("Source HTML")
    url = browser_url(fields["url"])
    run = (
        scan.site(
            [url],
            get=get,
            discover=True,
            sitemap=True,
            accept_link=eligible,
            on_page=timer.source,
        )
        if "discover" in fields
        else scan.report([scan.page(url, get)])
    )
    timer.finish("complete", "Source sampled")
    web_audit.browser_stages(run, fields, timer)
    return run


def test_execution(monkeypatch):
    source = {"url": BASE + "/"}
    calls = []

    def observe(url, view, origins, expected, **kw):
        calls.append(view)
        assert kw == {"target": "auto", "retry": True}
        if view == "tablet":
            raise ValueError("Install a browser")
        sample = dict(
            complete=True,
            impact=dict(level="clear"),
            network={"requests": {"document": 1}, "console_errors": 2},
        )
        result = dict(
            engine="test",
            status=200,
            final=sample,
            after_actions=sample,
            interaction=dict(state="reachable"),
        )
        if view == "desktop":
            return dict(
                result,
                final=dict(sample, complete=False, reasons=["<unsafe>"]),
                retry=dict(attempt=result, outcome="recovered"),
            )
        return result

    monkeypatch.setattr(web_audit, "observe", observe)
    quick = measure_sample(dict(source, mode="html"))
    assert calls == []
    assert all(s["state"] == "skipped" for s in quick["execution"]["steps"][1:])
    updates = []
    run = measure_sample(dict(source, mode="full"), updates.append)
    assert calls == ["desktop", "tablet", "mobile"]
    assert updates[0][0]["state"] == "running"
    assert [s["state"] for s in updates[-1]] == [
        "complete",
        "complete",
        "failed",
        "complete",
    ]
    assert all(s["elapsed_ms"] >= 0 for s in updates[-1])
    assert not run["navigation_profiles"]["desktop"]["final"]["complete"]
    assert "retry recovered" in markdown(run)
    body = html(run)
    assert "2 console errors" in body
    assert "&lt;unsafe&gt;" in body and "Install a browser" in body


def test_root_browser_serialization():
    from crawlumo.signals import browser_url

    assert browser_url(BASE) == BASE + "/"
    assert browser_url(BASE + "/") == BASE + "/"
    assert browser_url(None) is None
    for suffix in ("/catalog", "/catalog/", "?q=1", "#anchor"):
        assert browser_url(BASE + suffix) == BASE + suffix


def test_browser_gaps_and_landmark():
    from crawlumo.repairs import plan

    run = dict(
        execution=dict(
            mode="Full audit", steps=[dict(name="Desktop browser", state="failed")]
        ),
        navigation_profiles=dict(desktop=dict(final=dict(reasons=["unexpected_url"]))),
        pages=[dict(checks=[dict(rule_id="page.landmark", status="fail")])],
    )
    data = plan(run)
    assert len(data["missing"]) == 3
    assert any("unexpected_url" in g["reasons"] for g in data["missing"])
    assert "<main>" in data["tasks"][0]["action"]


def test_whole_site_modes_and_evidence(monkeypatch):
    from crawlumo import repairs

    data = records(False)
    data[BASE + "/sitemap.xml"] = dict(
        status=200,
        headers={},
        text=f"""<urlset>
    <url><loc>{BASE}</loc></url><url><loc>{BASE}/orphan</loc></url>
    <url><loc>{BASE}/outside</loc></url><url><loc>{BASE}/help?private=yes</loc></url>
    <url><loc>https://other.example/</loc></url></urlset>""",
    )
    data[BASE + "/orphan"] = data[BASE + "/guide"]
    data[BASE + "/outside"] = dict(
        status=302, headers={"location": "https://other.example/"}, text=""
    )
    calls = []

    def observe(url, view, origins, expected, **options):
        calls.append((url, view))
        if url == BASE + "/help" and view == "tablet":
            raise ValueError("Install Edge")
        layout = dict(
            checks=[
                dict(
                    rule="small_text",
                    status="review",
                    evidence={"size": 10},
                    advice="Check size",
                )
            ]
        )
        final = dict(
            complete=True, impact=dict(level="clear"), network={}, layout=layout
        )
        return dict(
            engine="test",
            status=200,
            final=final,
            after_actions=final,
            interaction={"state": "reachable"},
        )

    monkeypatch.setattr(web_audit, "observe", observe)
    fields = dict(url=BASE, discover="on", mode="html")
    html_only = measure_sample(fields, data=data)
    assert not calls
    assert "Browser checks disabled" in html(html_only)
    frames = []
    run = measure_sample(dict(fields, mode="full"), frames.append, data=data)
    urls = set(run["sample"])
    assert urls == {
        BASE + x for x in ["/", "/orphan", "/outside", "/guide", "/help", "/about"]
    }
    assert len(calls) == 15 and len(set(calls)) == 15
    assert not any(url.endswith("/outside") for url, _ in calls)
    assert any("devices" in f[-1] for f in frames)
    assert run["summary"]["device_checks"]["tablet"] == {
        "complete": 4,
        "skipped": 1,
        "failed": 1,
    }
    assert "14 of 18" in html(run)
    assert "different_origin" in markdown(run)
    assert "Install Edge" in html(run)
    plan = repairs.plan(run)
    assert sum(g["source"] == "browser" for g in plan["missing"]) == 4
    assert sum(t["rule"] == "small_text" for t in plan["tasks"]) == 14
    assert all(t["evidence"]["page_url"] in urls for t in plan["tasks"])


def test_mcp_site_devices_permissions(monkeypatch):
    import asyncio

    pytest.importorskip("mcp")
    from crawlumo import mcp_server

    host = "https://trusted.example"

    async def check():
        off = mcp_server.server(observe_origins=[host])
        assert "audit_site_devices" not in {t.name for t in await off.list_tools()}
        no_source = mcp_server.server(observe_origins=[host], interact=True)
        with pytest.raises(Exception, match="explicitly enabled"):
            await no_source.call_tool("audit_site_devices", dict(url=host))
        live = mcp_server.server(origins=[host], observe_origins=[host], interact=True)
        with pytest.raises(Exception, match="observe-origin"):
            await live.call_tool(
                "audit_site_devices", dict(url="https://other.example")
            )

        def fetch(url):
            return dict(
                status=200,
                headers={},
                text="<urlset/>"
                if url.endswith(".xml")
                else ""
                if url.endswith("txt")
                else "<main>Example</main>",
            )

        monkeypatch.setattr(mcp_server.scan, "fetch", fetch)

        def observe(*args, **kw):
            raise ValueError("Install Edge")

        monkeypatch.setattr(web_audit, "observe", observe)
        result = await live.call_tool("audit_site_devices", dict(url=host))
        assert "Install Edge" in str(result)
        report = await live.call_tool(
            "website_report", dict(url=host, scope="devices", format="html")
        )
        assert "Install Edge" in report.content[1].resource.text

    asyncio.run(check())


def test_media_only_source_requires_review_without_false_blocker():
    html = "<html lang='en'><head><title>Interview</title></head><body><h1>Interview</h1><article><video src='/interview.mp4'></video></article></body></html>"
    data = records(False)
    data[BASE + "/"] = dict(status=200, headers={}, text=html)
    page = scan.page(BASE + "/", data.__getitem__)
    check = next(c for c in page["checks"] if c["rule_id"] == "html.body")
    assert check["status"] == "fail"
    assert check["severity"] == "review"
    assert check["evidence"][0]["value"]["media"] is True


def test_replaced_visual_keeps_strict_evidence(monkeypatch):
    source = {"url": BASE + "/"}

    def observe(*args, **kwargs):
        sample = dict(
            complete=True,
            strict_complete=False,
            impact=dict(level="secondary", secondary=["replaced_visual_request"]),
            network={
                "requests": {"other_host/fetch": 1},
                "pending": {"other_host/fetch": 1},
            },
            reasons=["pending"],
        )
        return dict(
            engine="test",
            status=200,
            final=sample,
            after_actions=sample,
            interaction=dict(state="reachable"),
        )

    monkeypatch.setattr(web_audit, "observe", observe)
    run = measure_sample(dict(source, mode="html"))
    web_audit.browser_stages(
        run, dict(discover="on", mode="full"), web_audit.Timeline()
    )
    assert run["summary"]["recovered_visual_profiles"] == 3
    assert all(s["state"] == "complete" for s in run["navigation_pages"][0]["steps"])
    result = html(run)
    assert 'data-visual="1"' in result
    assert result.count('class="visual-warning"') == 3
    assert "Strict completion / no" in markdown(run)
    assert "1 pending" in result
