"""Opt-in integration with locally installed browser providers and a synthetic server."""

import asyncio
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import os
from threading import Thread

import pytest

from crawlumo.mcp_server import server


@pytest.mark.parametrize(
    "name,setting",
    [
        ("neo", "CRAWLUMO_TEST_NEO_PORT"),
        ("playwright", "CRAWLUMO_TEST_PLAYWRIGHT"),
        ("devtools", "CRAWLUMO_TEST_DEVTOOLS"),
    ],
)
def test_bridge_live(name, setting):
    value = os.environ.get(setting)
    if not value:
        pytest.skip("Optional external browser provider")
    pytest.importorskip("mcp")

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            robots = self.path == "/robots.txt"
            body = (
                b"User-agent: *"
                if robots
                else b"""<html lang="en"><head><style>@media(max-width:767px){nav{display:none}}</style><title>Atlas guide</title></head>
            <body><main>
            <a href="/help"><img width="40" height="25" alt="Guide" src="data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg'/%3E"></a>
            <a href="/help">Guide</a>
            <a href="/offers"><span>Templates</span> <span>:</span><span>:</span> <span>Discount</span></a>
            <h2><a href="/usage">Usage</a></h2>
            <button style="width:32px;height:32px"><svg aria-hidden="true" width="16" height="16"></svg></button>
            <h1>Atlas guide</h1><a href="/">Overview</a>
            <button aria-label="Show prices">Plans</button><button hidden>Secret</button>
            <button><svg role="img" aria-label="Copy" width="16" height="16"></svg></button>
            <button>Copy example</button><button>Copy example</button><div id="box"></div><script>
            setTimeout(()=>document.querySelector('#box').innerHTML='<button>Download guide</button>',300)
            </script></main></body></html>"""
            )
            if not robots:
                links = "".join(
                    f'<p><a href="/item{i}">Resource {i}</a></p>' for i in range(175)
                )
                body = body.replace(
                    b"</main>", b"<nav>" + links.encode() + b"</nav></main>"
                )
            self.send_response(200)
            self.send_header("Content-Type", "text/plain" if robots else "text/html")
            self.end_headers()
            self.wfile.write(body)

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as http:
        t = Thread(target=http.serve_forever, daemon=True)
        t.start()
        base = f"http://127.0.0.1:{http.server_port}"
        try:
            app = server(
                local=[base],
                bridges={name: int(value) if name == "neo" else value},
                bridge_urls=[base + "/"],
            )
            r = asyncio.run(
                app.call_tool("audit_browser", dict(provider=name, url=base + "/"))
            )[1]
            assert r["status"] == "observed", r.get("reason")
            items = {x["label"]: x for x in r["evidence"]}
            assert r["browser"]["total"] == r["browser"]["sampled"] == 188
            assert r["browser"]["stable"] and r["browser"]["next_offset"] is None
            assert (
                items["Resource 174"]["html_matches"]
                == items["Resource 174"]["agent_matches"]
                == 1
            )
            assert r["browser"]["viewport"] == [1280, 720]
            assert r["browser"]["viewport_matched"]
            assert r["browser"]["regions"]["navigation"] == 175
            small = asyncio.run(
                app.call_tool(
                    "audit_browser",
                    dict(provider=name, url=base + "/", width=597, height=1102),
                )
            )[1]
            assert small["status"] == "observed", small.get("reason")
            assert (
                small["browser"]["viewport"] == [597, 1102]
                and small["browser"]["viewport_matched"]
            )
            assert small["html"]["snapshot"] == r["html"]["snapshot"]
            assert small["browser"]["regions"]["navigation"] == 0
            assert small["browser"]["total"] == 13
            for sample in (r, small):
                offer = next(
                    x
                    for x in sample["evidence"]
                    if (x["label"] or "").startswith("Templates")
                )
                assert offer["status"] in ("matched", "context_match")
                heading = next(
                    x
                    for x in sample["evidence"]
                    if x["role"] == "heading" and x["label"] == "Usage"
                )
                assert heading["status"] == "matched"
                blank = next(
                    x for x in sample["evidence"] if x["status"] == "no_visible_text"
                )
                assert blank["review_action"] == "check_keyboard_name"
                assert blank["tab_candidate"] and blank["contains_graphic"]
                assert not blank["snapshot_name_present"]
                guides = [
                    x
                    for x in sample["evidence"]
                    if (x["label"] or x["alternate_name"]) == "Guide"
                ]
                assert len(guides) == 2 and all(
                    x.get("reference_box_match") for x in guides
                )
                assert len({x["agent_index"] for x in guides}) == 2
                copy = [x for x in sample["evidence"] if x["alternate_name"] == "Copy"]
                assert len(copy) == 1 and copy[0]["status"] == "alternate_name"
                assert copy[0]["alternate_agent_matches"] == 1
                repeats = [
                    x for x in sample["evidence"] if x["label"] == "Copy example"
                ]
                assert len(repeats) == 2 and all(
                    x["reference_box_match"] for x in repeats
                )
                assert len({x["agent_index"] for x in repeats}) == 2
                assert [x["button_location"]["occurrence"] for x in repeats] == [1, 2]
            assert "Secret" not in items
            assert items["Plans"]["status"] == "alternate_name"
            assert items["Plans"]["alternate_name"] == "Show prices"
            assert items["Download guide"]["html_matches"] == 0
            assert items["Download guide"]["agent_matches"] == 1
            assert items["Atlas guide"]["html_matches"] == 1
        finally:
            http.shutdown()
            t.join(3)
