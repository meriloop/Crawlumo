import json

import pytest
from bs4 import BeautifulSoup

from crawlumo.answers import panel
from crawlumo.cli import main
from crawlumo.contract import evidence
from crawlumo.demo import URL, demo, fake, fixture
from crawlumo.output import html, markdown
from crawlumo.policy import policy
from crawlumo.product import valid
from crawlumo.scan import compare, origin, page, report, site


def rules(p):
    return {r["rule_id"]: r["status"] for r in p["checks"]}


@pytest.mark.parametrize(
    "code,expected",
    [
        (404, "pass"),
        (410, "pass"),
        (500, "unknown"),
        (429, "unknown"),
        (403, "unknown"),
    ],
)
def test_http(code, expected):
    calls = []

    def get(url):
        calls.append(url)
        return dict(status=code if url.endswith("robots.txt") else 200, text="ok")

    p = page(URL, get)
    assert rules(p)["Googlebot.crawl"] == expected and len(calls) == (
        2 if expected == "pass" else 1
    )


def test_groups():
    text = """User-agent: *
 Disallow: /
 User-agent: Googlebot
 User-agent: Crawlumo
 Disallow: /lamps/*
 User-agent: Googlebot
 Allow: /lamps/l1$
 User-agent: GPTBot
 Disallow: /"""
    record = dict(text=text, status=200)
    assert policy(record, URL, "Googlebot")[0] == "pass"
    assert policy(record, URL + "2", "Googlebot")[0] == "fail"
    assert policy(record, URL, "Crawlumo")[0] == "fail"
    assert policy(record, URL, "OAI-SearchBot")[0] == "fail"


def test_training():
    p = page(URL, fake("ok", "User-agent: GPTBot\nDisallow: /"))
    assert p["profiles"] == page(URL, fake("ok"))["profiles"]
    assert p["training"]["GPTBot"][0][0] == "fail"


def test_hops():
    def get(u):
        if u.endswith("robots.txt"):
            return dict(status=301, headers={"location": "/rules"})
        if u.endswith("rules"):
            return dict(status=200, text="User-agent: *\nDisallow: /private")
        assert u == URL
        return dict(status=302, headers={"location": "/private"})

    p = page(URL, get)
    assert (
        len(p["robots"]) == 2
        and p["error"] == "crawl_unconfirmed"
        and len(p["responses"]) == 2
    )


def test_meta():
    def get(u):
        if u.endswith("robots.txt"):
            return dict(status=404)
        return dict(
            status=200,
            headers={"x-robots-tag": "googlebot: max-snippet:0"},
            text='<meta name="robots" content="noindex">',
        )

    r = rules(page(URL, get))
    assert r["google.snippet"] == r["google.index"] == "fail"


@pytest.mark.parametrize(
    "label,mode",
    [
        ("Add to cart", "button"),
        ("Añadir al carrito", "button"),
        ("\u52a0\u5165\u8d2d\u7269\u8f66", "button"),
        ("Buy now", "button"),
        ("Made to order", "preorder"),
        ("Pre-order", "preorder"),
        ("\u9884\u8ba2", "preorder"),
        ("precio a consultar", "quote"),
        ("Call to order", "phone"),
    ],
)
def test_order(label, mode):
    h, c = fixture(button=label)
    p = page(URL, fake(h), c)
    assert p["order"]["mode"] == mode and p["order"]["cart_test"] == "not_run"


def test_hidden():
    h, c = fixture()
    h = h.replace("<button>", "<button disabled>").replace(
        "</main>",
        '<aside><button>Buy now</button></aside><span hidden class="price">99 EUR</span></main>',
    )
    p = page(URL, fake(h), c)
    assert p["order"]["mode"] == "disabled" and p["facts"]["html"]["price"] == "29"


@pytest.mark.parametrize(
    "val", ["TBD", "-5", "1-3", "1,234", "Infinity", "NaN", "", True, {}, None]
)
def test_invalid(val):
    assert valid("price", val) is None


@pytest.mark.parametrize("value", ["XYZ", "USD $", "EUR1", "XXX"])
def test_code(value):
    assert valid("currency", value) is None


@pytest.mark.parametrize(
    "term",
    [
        '"priceValidUntil":"2000-01-01",',
        '"validFrom":"2999-01-01",',
        '"eligibleQuantity":3,',
        '"lowPrice":19,',
        '"sku":"wrong",',
    ],
)
def test_expired(term):
    h, c = fixture()
    p = page(URL, fake(h.replace('"price":', term + '"price":')), c)
    assert rules(p)["offer"] == "unknown" and "draft" not in p


def test_render_failure():
    h, c = fixture()
    p = page(URL, fake(h), c, lambda *args: 1 / 0)
    assert p["incomplete"] and "html" in p["facts"] and "draft" not in p


def test_locale():
    h, c = fixture()
    c[URL]["tax"] = "net"
    p = page(URL, fake(h), c)
    assert not p["context_verified"] and "draft" not in p


def test_formats(tmp_path):
    for args, rc in [
        (["demo", "--fail-on", "blocker"], 1),
        (["demo", "--after"], 0),
        (["page", "file:///private"], 2),
    ]:
        assert main(args + ["--out", str(tmp_path)]) == rc
        if rc == 2:
            continue
        data = json.loads((tmp_path / "audit.json").read_text(encoding="utf8"))
        md = (tmp_path / "audit.md").read_text(encoding="utf8")
        doc = BeautifulSoup(
            (tmp_path / "audit.html").read_text(encoding="utf8"), "html.parser"
        )
        assert json.loads(md.split("~~~json")[1].split("~~~")[0]) == data
        assert (
            json.loads(doc.select_one("article > details:last-child pre").text)
            == data["pages"][0]
        )


def test_errors():
    p = page(URL, fake(None))
    for fn in (html, markdown):
        assert "timeout" in fn(report([p]))


def test_escape():
    run = demo()
    marker = "</pre><script>bad()</script>"
    run["pages"][0]["checks"][0]["evidence"].append(evidence("html", "name", marker))
    assert marker not in html(run)


def test_panel():
    r = dict(
        panel="one",
        question="Where?",
        model="B",
        locale="en",
        region="unknown",
        date="2026-06-01",
        trial="1",
        status="unavailable",
    )
    assert panel([r, r])[0]["answers"] == 0 and panel([r, r])[0]["attempts"] == 1
    with pytest.raises(ValueError):
        panel([r, dict(r, status="observed")])


def test_compare():
    run = demo(True)
    assert len(compare(run, demo())) == 2
    run["pages"][0]["entity_key"] = "new"
    assert not compare(run, demo())


def test_site():
    def get(url):
        if url.endswith("sitemap.xml"):
            return dict(
                status=200, text=f"<urlset><url><loc>{URL}/a</loc></url></urlset>"
            )
        return dict(status=200, text="")

    assert (
        site([URL, URL], get, sitemap=True)["sample_version"]
        == site([URL, URL + "/a"], get)["sample_version"]
    )


@pytest.mark.parametrize(
    "url",
    [
        "https://shop.example/?token=x",
        "https://@shop.example/",
        "file:///a",
    ],
)
def test_inputs(url):
    with pytest.raises(ValueError):
        origin(url)
