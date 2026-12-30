"""Run a real stdio client against an isolated development site."""

import asyncio
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread
import pytest
from crawlumo import scan
from crawlumo.inputs import archive_data
from crawlumo.mcp_server import allowed, local_origin, reader, main

ROOT = Path(__file__).resolve().parents[1]
DEV = "http://localhost:5173"


@pytest.mark.parametrize(
    "value",
    [
        "http://localhost",
        "http://localhost:80",
        "http://localhost:65536",
        "http://localhost:5173/dir",
        "http://localhost.example:3000",
        "http://192.168.1.1:8080",
        "file:///index.html",
        "http://127.0.0.2:5000",
        "http://0.0.0.0:3000",
        "http://localhost:5000/?x",
    ],
)
def test_local_scope(value):
    with pytest.raises(ValueError):
        local_origin(value)


def test_no_implicit_local_access():
    assert local_origin("https://[::1]:8443/") == "https://[::1]:8443"
    assert allowed("https://example.org/") == "https://example.org"
    for bad in [
        DEV,
        "https://localhost:8000",
        "https://127.0.0.1",
        "https://localhost",
        "https://example.org/path",
    ]:
        with pytest.raises(ValueError):
            allowed(bad)
    with pytest.raises(ValueError):
        scan.fetch(DEV)
    with pytest.raises(ValueError):
        reader([DEV], None, set())
    for url in [
        DEV + "/logout",
        DEV + "/?x",
        DEV + "/%2econfig",
        DEV + "/@fs/foo",
        DEV + "/%252e",
        DEV + "0/",
        DEV.replace("localhost", "127.0.0.1"),
    ]:
        with pytest.raises(ValueError):
            reader([url], None, set(), {DEV})
    with pytest.raises(SystemExit):
        main(["--allow-local", DEV, "--transport", "streamable-http"])


@pytest.mark.parametrize(
    "entry",
    [
        {"status": True},
        {"status": 700},
        {"status": 200, "headers": []},
        {"status": 200, "headers": {1: "a"}},
    ],
)
def test_invalid_snapshot(entry):
    with pytest.raises(ValueError):
        archive_data({DEV: entry})


def test_loopback_stdio():
    pytest.importorskip("mcp")
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    seen = []

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            seen.append((self.headers["Host"], self.path))
            if self.path == "/out":
                self.send_response(302)
                self.send_header("Location", "https://example.org/")
                self.end_headers()
                return
            robots = self.path == "/robots.txt"
            body = (
                b"User-agent: *\nDisallow: /private"
                if robots
                else b'<html lang="en"><title>Studio</title><main><h1>Studio</h1><p>Music lessons every week</p><a href="/lessons">Lessons</a><a href="/private">Private</a><a href="/?query">Query</a></main></html>'
            )
            self.send_response(200)
            self.send_header("Content-Type", "text/plain" if robots else "text/html")
            self.end_headers()
            self.wfile.write(body)

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as http:
        host = f"localhost:{http.server_port}"
        base = "http://" + host
        t = Thread(target=http.serve_forever, daemon=True)
        t.start()

        async def run():
            params = StdioServerParameters(
                command=sys.executable,
                args=["-B", "-m", "crawlumo", "mcp", "--allow-local", base],
                env={"PYTHONPATH": str(ROOT / "src"), "PYTHONUTF8": "1"},
            )
            async with (
                stdio_client(params) as streams,
                ClientSession(*streams[:2]) as c,
            ):
                await c.initialize()

                async def call(tool, **args):
                    result = await c.call_tool(tool, args)
                    assert not result.isError, str(result.content)[:200]
                    return result.structuredContent

                assert (
                    await c.call_tool("audit_page", {"url": "https://example.org/"})
                ).isError
                page = await call("audit_page", url=base + "/")
                assert page["environment"] == "loopback"
                assert page["acquisition"] == "live"
                offline = await call(
                    "audit_page",
                    url=base + "/",
                    snapshot={base + "/robots.txt": {"status": 404}},
                )
                assert (
                    offline["acquisition"] == "snapshot"
                    and offline["summary"]["read"] == 0
                )
                assert (
                    next(x for x in page["checks"] if x["rule_id"] == "http.secure")[
                        "status"
                    ]
                    == "na"
                )
                site = await call(
                    "audit_site", urls=[base + "/"], discover=True, full=True
                )
                assert site["summary"]["read"] == 2 and site["summary"]["selected"] == 3
                assert (await call("generate_report", audit=site))["markdown"]
                assert (await call("compare_audits", before=site, after=site))[
                    "changes"
                ] == []
                assert (await call("audit_page", url=base + "/out"))["pages"][0][
                    "error"
                ] == "redirect_stopped"
                assert all(
                    h == host and p in ("/", "/lessons", "/robots.txt", "/out")
                    for h, p in seen
                )

        try:
            asyncio.run(asyncio.wait_for(run(), 45))
        finally:
            http.shutdown()
            t.join()
