from concurrent.futures import ThreadPoolExecutor

import httpx
import pytest

from crawlumo import scan
from crawlumo.live_dom import Resources, script_kind
from crawlumo.mcp_server import main

BASE = "https://shop.example"
CDN = "https://cdn.example"


def pool(limit=32):
    return Resources(
        BASE,
        {"status": 404},
        None,
        dict(steps=0, assets=[CDN], limit=limit),
        pooled=True,
    )


def test_denials_do_not_use_network_budget(monkeypatch):
    r = pool(1)
    seen = []

    def fetch(url):
        seen.append(url)
        return dict(status=403, headers={}, text="")

    monkeypatch.setattr(scan, "fetch", fetch)
    assert (
        r.resolve("https://other.example/lib.js", "script")[1] == "origin_not_allowed"
    )
    assert r.resolve(CDN + "/data", "xhr")[1] == "external_data"
    assert r.resolve(CDN + "/style.css?account=1", "stylesheet")[1] == "query_policy"
    assert r.resolve(CDN + "/style.css", "stylesheet")[1] == "robots_unknown"
    assert r.robots_status[CDN]["http_status"] == 403
    assert r.attempts == 0 and seen == [CDN + "/robots.txt"]


def test_retry_and_bound(monkeypatch):
    r = pool(2)

    def timeout(url):
        raise TimeoutError()

    monkeypatch.setattr(r, "asset", timeout)
    assert r.resolve(BASE + "/app.js", "script")[1] == "timeout"
    assert r.retries == 1 and r.attempts == 2
    assert r.resolve(BASE + "/other.js", "script")[1] == "request_limit"
    r = pool()
    monkeypatch.setattr(r, "asset", lambda url: dict(status=429, headers={}, text=""))
    result, why = r.resolve(BASE + "/script", "script")
    assert result["status"] == 429 and why == "refused" and r.retries == 0


def test_atomic_parallel_limit(monkeypatch):
    r = pool(5)

    def ok(url):
        return dict(status=200, headers={}, text=b"foo")

    monkeypatch.setattr(r, "asset", ok)
    with ThreadPoolExecutor(4) as workers:
        reasons = list(
            workers.map(
                lambda i: r.resolve(BASE + f"/script{i}.js", "script")[1], range(21)
            )
        )
    assert reasons.count(None) == 5 and reasons.count("request_limit") == 16


def test_client_cookie_isolation():
    def handler(req):
        assert "cookie" not in req.headers
        return httpx.Response(
            200,
            headers={"set-cookie": "sessionid=discard"},
            stream=httpx.ByteStream(b"ok"),
        )

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        for _ in range(2):
            assert (
                scan._read(httpx.URL(BASE), "93.184.216.34", client=client, asset=True)[
                    "text"
                ]
                == b"ok"
            )


def test_redaction_and_flags():
    assert script_kind(Exception("private data is not defined")) == "missing_identifier"
    assert script_kind(Exception("private data")) == "other"
    for n in ("0", "129"):
        with pytest.raises(SystemExit):
            main(["--browser", "--resource-limit", n])


def test_page_fonts_require_explicit_permission():
    from crawlumo.live_dom import include_resource

    link = BASE + "/text.woff2"
    assert not include_resource("font", link, BASE, [])
    assert not include_resource("font", link, BASE, [CDN])
    assert include_resource("font", link, BASE, [BASE])
    assert not include_resource("font", link + "?v=1", BASE, [BASE])
    assert not include_resource("image", BASE + "/pixel.gif", BASE, [BASE])
    assert not include_resource("font", BASE + "/endpoint", BASE, [BASE])

    class NetworkFailure(Exception):
        name = "NetworkError"

    assert script_kind(NetworkFailure("private message")) == "NetworkError"
