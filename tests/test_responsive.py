import asyncio
import os
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import pytest
from crawlumo.responsive import assess, report, PROFILES
from crawlumo.mcp_server import server
from crawlumo import scan


def fixture(**options):
    data = dict(
        width=390,
        scroll=390,
        meta=1,
        controls=2,
        tiny=0,
        paragraphs=2,
        small=0,
        characters=40,
        headings=1,
        flexible=True,
        locked=False,
        noindex=False,
    )
    data.update({k: "a" * 64 for k in ("title", "heading", "main", "description")})
    return {**data, **options}


def test_responsive_boundaries():
    assert assess(None, (390, 844)) is None
    assert assess(fixture(tiny=4), (390, 844)) is None
    assert assess(fixture(scroll=391), (390, 844))["counts"] == {"pass": 6}
    checks = assess(
        fixture(locked=True, meta=0, scroll=700, tiny=1, small=1), (768, 1024)
    )["checks"]
    assert [c["status"] for c in checks] == [
        "review",
        "review",
        "fail",
        "review",
        "review",
        "pass",
    ]
    assert checks[2]["evidence"]["excess"] == 310


def test_failed_profile_never_becomes_pass():
    views = {
        k: dict(status="observed", layout=assess(fixture(), size))
        for k, size in PROFILES.items()
    }
    views["mobile"]["status"] = "partial"
    views["tablet"]["layout"]["noindex"] = True
    r = report("https://site.example/", "chromium", views)
    assert r["status"] == "partial" and "fingerprints" not in str(r)
    assert all(
        x["status"] == "unknown" for x in r["comparisons"] if x["profile"] == "mobile"
    )
    assert r["profiles"]["tablet"]["verdict"] == "review"
    assert r["profiles"]["mobile"]["verdict"] == "incomplete"


def test_permissions(monkeypatch):
    pytest.importorskip("mcp")
    monkeypatch.setattr(scan, "fetch", lambda u: pytest.fail("network"))
    for provider in ("chromium", "playwright"):
        with pytest.raises(Exception, match="browser|bridge-url"):
            asyncio.run(
                server().call_tool(
                    "audit_responsive",
                    dict(url="https://site.example/", provider=provider),
                )
            )


@pytest.mark.skipif(not os.environ.get("CRAWLUMO_BROWSER"), reason="optional Chromium")
def test_real_responsive(monkeypatch):
    from pathlib import Path

    monkeypatch.setenv("PYTHONPATH", str(Path(__file__).resolve().parents[1] / "src"))
    pytest.importorskip("mcp")
    seen = []

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            seen.append(self.path)
            body = (
                b"User-agent: *"
                if self.path == "/robots.txt"
                else b"""<html lang="en"><head><title>Guide</title>
            <meta name="viewport" content="width=device-width,initial-scale=1"><meta name="description" content="Help"><style>
            body{margin:0}button{width:52px;height:52px}
            @media(max-width:500px){h1{display:none}p{font-size:10px;width:550px}button{width:16px;height:16px;padding:0}}
            </style></head><body><main><h1>Help topics</h1><p>Home delivery is available on weekends.</p><button>A</button></main>
            <script>if(matchMedia('(max-width:500px)').matches){const m=document.createElement('meta');m.name='robots';m.content='noindex';document.head.appendChild(m)}</script>
            </body></html>"""
            )
            self.send_response(200)
            self.send_header(
                "Content-Type",
                "text/plain" if self.path.endswith("txt") else "text/html",
            )
            self.end_headers()
            self.wfile.write(body)

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as http:
        t = threading.Thread(target=http.serve_forever, daemon=True)
        t.start()
        try:
            base = f"http://127.0.0.1:{http.server_port}"
            r = asyncio.run(
                server(browser=True, local=[base]).call_tool(
                    "audit_responsive", dict(url=base + "/")
                )
            )[1]
            assert r["status"] == "observed", r
            assert r["profiles"]["mobile"]["accessible_names"]["button"] == dict(
                total=1, unnamed=0
            )
            assert r["profiles"]["mobile"]["html_dom"]["html"]["control_total"] == 1
            assert r["profiles"]["mobile"]["verdict"] == "issues"
            assert r["profiles"]["tablet"]["verdict"] == "pass"
            assert r["profiles"]["desktop"]["verdict"] == "pass"
            assert seen == ["/robots.txt", "/"]
            assert set(
                x["rule"] for x in r["comparisons"] if x["status"] == "review"
            ) == {"noindex", "heading", "main"}
            assert r["profiles"]["mobile"]["layout"]["counts"] == {
                "review": 2,
                "fail": 1,
                "pass": 3,
            }
        finally:
            http.shutdown()
            t.join(3)


def test_reports():
    from crawlumo.output import html, markdown

    profiles = {
        k: dict(
            status="observed",
            layout=assess(fixture(), size),
            requested_viewport=list(size),
        )
        for k, size in PROFILES.items()
    }
    run = report("https://site.example/<script>alert(1)</script>", "neo", profiles)
    for render in (html, markdown):
        body = render(run)
        assert "Tablet" in body and "390 × 844" in body
        assert "<script>alert(1)</script>" not in body


def test_unnamed_control_cannot_receive_a_clean_verdict():
    views = {
        k: dict(status="observed", layout=assess(fixture(), size))
        for k, size in PROFILES.items()
    }
    views["desktop"]["accessible_names"] = {"slider": dict(unnamed=1, total=1)}
    desktop = report("https://site.example/", "msedge", views)["profiles"]["desktop"]
    assert desktop["verdict"] == "review"
    assert desktop["layout"]["checks"][-1]["evidence"] == {"slider": 1}
