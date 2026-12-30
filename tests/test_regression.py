import json

from crawlumo.contract import summarize
from crawlumo.demo import URL, demo, fake, fixture
from crawlumo.scan import page, site


def audit(**kw):
    html, cat = fixture(**kw)
    return page(URL, fake(html), cat)


def status(p, k):
    return next(r["status"] for r in p["checks"] if r["rule_id"] == k)


def test_llms_bonus():
    assert (
        page(URL, fake("x", manifest=""), manifest=True)["profiles"]
        == page(URL, fake("x"), manifest=True)["profiles"]
    )


def test_html_manifest():
    assert (
        page(URL, fake("x", manifest="<html>404"), manifest=True)["manifest"]["result"]
        == "invalid"
    )


def test_price_tbd():
    assert status(audit(price="TBD", currency="EUR"), "price") == "fail"


def test_deny_all():
    assert (
        status(page(URL, fake("", "User-agent: *\nDisallow: /")), "Googlebot.crawl")
        == "fail"
    )


def test_deny_products():
    assert (
        status(
            page(URL, fake("", "User-agent: OAI-SearchBot\nDisallow: /lamps/")),
            "OAI-SearchBot.crawl",
        )
        == "fail"
    )


def test_robots_timeout():
    p = page(URL, fake("", None))
    assert (
        status(p, "Googlebot.crawl") == "unknown"
        and p["robots"][0]["error"] == "timeout"
    )


def test_no_button():
    assert status(audit(button=""), "order.control") == "unknown"


def test_phone_only():
    assert audit(button="Pedidos solo por teléfono")["order"]["mode"] == "phone"


def test_missing_name():
    h, c = fixture()
    p = page(URL, fake(h.replace('"name": "Arc lamp",', "")), c)
    assert status(p, "name") == "fail"
    assert next(r for r in p["checks"] if r["rule_id"] == "name")["recommendation"]


def test_timeout_report():
    p = page(URL, fake(None))
    assert p["error"] == "timeout" and all(
        v["compliance"] is None for v in p["profiles"].values()
    )


def test_invalid_feed():
    draft = demo()["pages"][0]["draft"]
    assert (
        json.loads(json.dumps(draft, allow_nan=False)) == draft
        and draft["mode"] == "review_only"
    )
    assert "draft" not in demo(True)["pages"][0]


def test_url_swap():
    get = fake('<a href="/b">Other</a>')
    calls = []

    def render(u, h):
        calls.append(u)
        return h

    assert page(URL, get, render=render)["final_url"] == URL and calls == [URL]
    assert [p["final_url"] for p in site([URL], get, discover=True)["pages"]] == [
        URL,
        "https://shop.example/b",
    ]


def test_score():
    rows = [
        dict(status=s, severity="review")
        for s in ["pass"] * 8 + ["fail"] * 2 + ["unknown"] * 5
    ]
    assert summarize(rows)["compliance"] is None
    assert summarize(rows[:10])["compliance"] == 80


def test_variant():
    assert status(audit(price="29", currency="EUR", variant=True), "price") == "pass"
