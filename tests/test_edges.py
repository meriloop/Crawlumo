import os

import pytest

from crawlumo.browser import replay
from crawlumo.demo import URL, fake, fixture
from crawlumo.policy import policy
from crawlumo.scan import fetch, page, site


def test_invalid_markup():
    p = page(
        URL, fake('<script type="application/ld+json">{"sku":"a","sku":"b"}</script>')
    )
    assert p["type"] == "unknown" and p["markup_errors"]["html"] and "draft" not in p


def test_site_empty_body():
    p = site([URL], fake(""))
    assert p["summary"]["read"] == 0 and p["pages"][0]["error"] == "empty_content"


def test_malformed_policy():
    assert (
        policy({"status": 200, "text": "Error loading resource"}, URL, "Googlebot")[0]
        == "unknown"
    )


def test_disagreement():
    h, c = fixture()
    p = page(URL, fake(h), c, lambda u, body: body.replace("29 EUR", "31 EUR"))
    assert not p["context_verified"] and "draft" not in p
    assert any(r["rule_id"] == "representation.price" for r in p["checks"])


@pytest.mark.parametrize("info", ["sale", "personalized", "discount"])
def test_special_prices(info):
    h, c = fixture()
    c[URL][info] = True
    p = page(URL, fake(h), c)
    assert not p["context_verified"] and "draft" not in p


def test_public_client(monkeypatch):
    import socket

    import httpx

    monkeypatch.setattr(
        socket, "getaddrinfo", lambda *a, **k: [(0, 0, 0, 0, ("127.0.0.1", 443))]
    )
    with pytest.raises(ValueError):
        fetch(URL)
    monkeypatch.setattr(
        socket, "getaddrinfo", lambda *a, **k: [(0, 0, 0, 0, ("93.184.216.34", 443))]
    )

    def handle(request):
        assert (
            request.headers["host"] == "shop.example"
            and request.headers["user-agent"] == "Crawlumo/0.2"
        )
        assert (
            request.url.host == "93.184.216.34"
            and request.extensions["sni_hostname"] == "shop.example"
        )
        return httpx.Response(
            200,
            headers={"set-cookie": "discard", "content-type": "text/html"},
            stream=httpx.ByteStream(b"test"),
        )

    client = httpx.Client
    monkeypatch.setattr(
        httpx,
        "Client",
        lambda **kwargs: client(transport=httpx.MockTransport(handle), **kwargs),
    )
    assert fetch(URL) == dict(
        status=200, headers={"content-type": "text/html"}, text="test"
    )


@pytest.mark.skipif(
    not os.environ.get("CRAWLUMO_BROWSER"), reason="optional Chromium run"
)
def test_js_error():
    h, c = fixture()
    p = page(URL, fake(h + "<script>throw Error('fixture')</script>"), c, replay)
    assert (
        p["dom"] == "failed"
        and p["incomplete"]
        and p["facts"]["html"]["price"] == "29"
        and "draft" not in p
    )
