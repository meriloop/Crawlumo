import os
import asyncio
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread
from pathlib import Path
import pytest
from crawlumo import scan
from crawlumo.mcp_server import main, server
from crawlumo.live_dom import BrowserView


def test_browser_flags():
    pytest.importorskip("mcp")
    with pytest.raises(SystemExit):
        main(["--transport", "streamable-http", "--browser"])

    async def check():
        for app, args in [
            (server(), dict(url="https://example.org/", view="mobile")),
            (
                server(browser=True),
                dict(url="https://example.org/", snapshot={"x": {}}, view="desktop"),
            ),
        ]:
            with pytest.raises(Exception, match="browser|live authorized"):
                await app.call_tool("audit_page", args)

    asyncio.run(check())


def test_capture_failure_and_comparison(monkeypatch):
    def get(url):
        return dict(
            status=200,
            headers={},
            text="User-agent: *" if url.endswith(".txt") else "<h1>Example</h1>",
        )

    def run(mode):
        return scan.site(["https://test.example/"], get=get, render=BrowserView(mode))

    monkeypatch.setattr(
        BrowserView, "capture", lambda *a: dict(error="browser_timeout")
    )
    failed = run("mobile")["pages"][0]
    assert failed["incomplete"] and failed["dom"] == "failed"
    assert failed["browser"]["error"] == "browser_timeout"
    monkeypatch.setattr(
        BrowserView, "capture", lambda *a: dict(dom="<h1>Rendered</h1>")
    )
    desktop = run("desktop")
    scan.compare(desktop, run("mobile"))
    assert not desktop["comparison"]["matched"]
    previous = run("desktop")
    previous["pages"][0]["browser"]["viewport"] = [1366, 900]
    scan.compare(desktop, previous)
    assert not desktop["comparison"]["matched"]
    previous = run("desktop")
    previous["pages"][0]["browser"]["plan"] = {"steps": 1}
    scan.compare(desktop, previous)
    assert not desktop["comparison"]["matched"]


@pytest.mark.skipif(not os.environ.get("CRAWLUMO_BROWSER"), reason="optional browser")
def test_live_dom_stdio():
    pytest.importorskip("mcp")
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    seen = []

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_POST(self):
            seen.append("POST")
            self.send_error(405)

        def do_GET(self):
            seen.append(self.path)
            mime, body = {
                "/robots.txt": ("text/plain", "User-agent: *\nDisallow: /private"),
                "/style.css": ("text/css", ".ghost {display:none}"),
                "/app.js?dpl=abCDef12": (
                    "text/javascript",
                    """setTimeout(async()=>{
                const text=await (await fetch('/data')).text();
                document.title='Rendered';
                document.querySelector('main').innerHTML='<h1>'+text+'</h1><p class="ghost">Hidden content</p><p>'+ (innerWidth<600?'Small screen':'Wide screen')+'</p>';
             },500)""",
                ),
                "/explore": (
                    "text/html",
                    """<main><h1>Guide</h1><div style="height:1500px"></div>
                <details><summary>Pricing</summary><p>Free for everyone</p></details>
                <button type="button" aria-controls="info" aria-expanded="false" onclick="this.setAttribute('aria-expanded','true');document.getElementById('info').hidden=false">More info</button><section id="info" hidden>Opened panel</section>
                <details><summary>Duplicate</summary>Concealed text</details><details><summary>Duplicate</summary>Second</details>
                <form><button aria-expanded="false" aria-controls="info">Submit form</button></form>
                <script>addEventListener('scroll',async()=>{document.querySelector('h1').innerText=await(await fetch('/data?page=2')).text()},{once:true})</script></main>""",
                ),
                "/data?page=2": ("text/plain", "Scrolled into view"),
                "/data": ("text/plain", "Late content"),
                "/render-error": (
                    "text/html",
                    """<html><head><title>Book delivery</title></head><body><main><h1>Books</h1><p>Our independent bookshop offers delivery of printed editions to all customers. Visit us to browse our extensive collection of fiction.</p></main>
                    <script>document.title="Error"; document.body.innerHTML="<p>Sorry, an error occurred on the page. Reload and try again</p>"</script></body></html>""",
                ),
                "/blocked": (
                    "text/html",
                    """<h1>Partial</h1><script>privateTestIdentifier()</script><script src="/private"></script><script>fetch('/post',{method:'POST'}).catch(()=>{});fetch('https://other.example/api').catch(()=>{})</script>""",
                ),
            }.get(
                self.path,
                (
                    "text/html",
                    '<meta name="viewport" content="width=device-width"><link rel="stylesheet" href="/style.css"><main></main><script src="/app.js?dpl=abCDef12"></script>',
                ),
            )
            self.send_response(200)
            self.send_header("Content-Type", mime)
            self.end_headers()
            self.wfile.write(body.encode())

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as http:
        base = f"http://127.0.0.1:{http.server_port}"
        thread = Thread(target=http.serve_forever, daemon=True)
        thread.start()

        async def run():
            params = StdioServerParameters(
                command=sys.executable,
                args=[
                    "-B",
                    "-m",
                    "crawlumo",
                    "mcp",
                    "--allow-local",
                    base,
                    "--browser",
                    "--interact",
                ],
                env={
                    "PYTHONPATH": str(Path(__file__).resolve().parents[1] / "src"),
                    **{
                        k: v
                        for k, v in os.environ.items()
                        if k
                        in ("USERPROFILE", "LOCALAPPDATA", "PLAYWRIGHT_BROWSERS_PATH")
                    },
                },
            )
            async with (
                stdio_client(params) as streams,
                ClientSession(*streams[:2]) as client,
            ):
                await client.initialize()

                async def call(path, view, **options):
                    r = await client.call_tool(
                        "audit_page", dict(url=base + path, view=view, **options)
                    )
                    assert not r.isError, str(r.content)[:160]
                    return r.structuredContent

                for mode, label in [
                    ("desktop", "Wide screen"),
                    ("mobile", "Small screen"),
                    ("tablet", "Wide screen"),
                ]:
                    result = await call("/", mode)
                    page = result["pages"][0]
                    assert page["dom"] == "observed" and not page["incomplete"], page
                    details = page["browser"]
                    assert label in details["visible_excerpt"]
                    assert "Hidden content" not in details["visible_excerpt"]
                    assert details["comparison"]["html"]["characters"] == 0
                    assert details["comparison"]["dom"]["characters"] > 0
                    rows = {c["rule_id"]: c for c in result["checks"]}
                    assert rows["html.body"]["status"] == "fail"
                    excerpt = rows["dom.body"]["evidence"][0]["value"]
                    assert (
                        label in excerpt
                        and "Late content" in excerpt
                        and "Hidden content" not in excerpt
                    )
                failed = await call("/render-error", "desktop")
                item = failed["pages"][0]
                assert (
                    item["quality"] == "html_fallback"
                    and item["title"] == "Book delivery"
                )
                assert item["browser"]["error"] == "error_screen"
                assert not any(c["rule_id"] == "dom.identity" for c in failed["checks"])
                partial = (await call("/blocked", "desktop"))["pages"][0]
                assert (
                    partial["incomplete"]
                    and partial["browser"]["blocked"]["method"] == 1
                )
                assert partial["browser"]["blocked"]["origin_not_allowed"] == 1
                assert partial["browser"]["blocked"]["robots_denied"] == 1
                assert partial["browser"]["errors"]["missing_identifier"] == 1
                assert "privateTestIdentifier" not in str(partial["browser"]["errors"])
                interactive = await call(
                    "/explore",
                    "desktop",
                    scroll_steps=2,
                    expand=["Pricing", "More info", "Duplicate", "Missing"],
                )
                b = interactive["pages"][0]["browser"]
                assert "Scrolled into view" in b["visible_excerpt"]
                assert "Concealed text" not in b["comparison"]["dom"]["excerpt"]
                assert "Free for everyone" in b["comparison"]["dom"]["excerpt"]
                steps = b["actions"]
                assert steps[0]["after"]["y"] > 0
                assert [a["status"] for a in steps[-4:]] == [
                    "expanded",
                    "expanded",
                    "ambiguous",
                    "unavailable",
                ], steps
                assert "Free for everyone" in steps[-4]["excerpt"]
                assert "Opened panel" in steps[-3]["excerpt"]
                assert interactive["pages"][0]["incomplete"]
                assert set(seen) == {
                    "/explore",
                    "/data?page=2",
                    "/robots.txt",
                    "/",
                    "/app.js?dpl=abCDef12",
                    "/style.css",
                    "/data",
                    "/blocked",
                    "/render-error",
                }

        try:
            asyncio.run(asyncio.wait_for(run(), 100))
        finally:
            http.shutdown()
            thread.join()
