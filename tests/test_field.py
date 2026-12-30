"""Small invented fixtures for patterns seen in the public-page audit."""

import pytest

from crawlumo.demo import URL, fake
from crawlumo.scan import page, report


def audit(body):
    return page(URL, fake(body))


def state(p, rule):
    return next(x["status"] for x in p["checks"] if x["rule_id"] == rule)


@pytest.mark.parametrize("label", ["Home", "Index", "Home", "Inicio", "\u9996\u9875"])
def test_navigation_labels(label):
    assert state(audit(f'<nav><a href="/">{label}</a></nav>'), "links.labels") == "pass"


def test_svg_name_and_title_fallback():
    p = audit(
        '<a href="/"><svg role="img"><title>Library</title></svg></a><a href="/feed" title="Feed"><svg></svg></a>'
    )
    assert [x["label"] for x in p["observations"]["html"]["links"]] == [
        "Library",
        "Feed",
    ]
    assert state(p, "links.labels") == "pass"


def test_figure_is_not_image():
    p = audit(
        '<a href="/one"><figure><img alt="Photo"></figure></a><a href="/two"><img alt="Map"></a>'
    )
    assert [x["label"] for x in p["observations"]["html"]["links"]] == ["", "Map"]
    assert state(p, "links.labels") == "fail"


def test_checks_beyond_preview():
    p = audit(
        '<a href="/item">Item</a>' * 150
        + '<a href="/unnamed"></a>'
        + "<button>Open</button>" * 60
        + '<button id="more"></button>'
    )
    v = p["observations"]["html"]
    assert v["unlabelled_links"][0]["path"] == "a [151]"
    assert v["unlabelled_controls"][0]["path"] == "button#more"
    assert state(p, "action.labels") == state(p, "links.labels") == "fail"


def test_labelledby_multiple_ids():
    p = audit(
        '<span id="a">Edit</span><span id="b">item</span><button aria-labelledby="a b"></button>'
    )
    assert p["observations"]["html"]["controls"][0]["label"] == "Edit item"


def test_ambiguous_links_and_canonical():
    p = audit('<a href="/guide">here</a>')
    assert state(p, "links.labels") == state(p, "source.canonical") == "unknown"


def test_section_titles_and_aria():
    assert (
        state(audit("<h1>Guide</h1><section><h1>Start</h1></section>"), "page.heading")
        == "unknown"
    )
    assert (
        state(audit('<div role="heading" aria-level="1">Guide</div>'), "page.heading")
        == "pass"
    )


def test_article_wrapper_is_not_editorial():
    h = '<article class="product_page"><h1>Notebook</h1><span class="price_color">£12</span><p class="availability">In stock (2 available)</p></article>'
    p = page(URL, fake(h), products=True)
    assert p["type"] == "product" and not any(
        r["rule_id"] in ("source.author", "source.date") for r in p["checks"]
    )
    assert p["facts"]["html"] == dict(price="£12", stock="InStock")
    assert state(p, "product.match") == "unknown" and "draft" not in p


def test_two_organizations_can_match():
    h = '<script type="application/ld+json">[{"@type":"Organization","name":"Town Hall"},{"@type":"Organization","name":"Council"}]</script><main>Town Hall and Council</main>'
    assert state(audit(h), "identity.organization") == "pass"


@pytest.mark.parametrize("code", [403, 429, 503])
def test_no_advice_to_change_unseen_directives(code):
    run = report([page(URL, lambda u: dict(status=code))])
    assert [t["rule_id"] for t in run["priorities"]] == ["read"]
    assert all(v["compliance"] is None for v in run["profiles"].values())


def test_sphinx():
    p = audit(
        '<meta name="readthedocs-addons-api-version" content="1"><main><h1>Reference ¶</h1></main>'
    )
    assert p["type"] == "docs" and p["observations"]["html"]["heading"] == ["Reference"]


def test_explicit_hidden_label_and_fragment_action():
    p = audit(
        '<form action="#main"><label style="display:none" id="search">Search</label><input aria-labelledby="search"></form><main id="main">Results</main>'
    )
    assert state(p, "action.labels") == state(p, "action.forms") == "pass"


def test_social_description_is_distinct():
    p = audit(
        '<meta property="og:description" content="Project overview"><main>Project</main>'
    )
    assert state(p, "page.summary") == "unknown"
    assert p["observations"]["html"]["description"] == []


def test_unmatched_offer_is_not_a_price_conflict():
    h = '<script type="application/ld+json">{"@type":"Product","sku":"C1","offers":{"@type":"Offer","url":"https://other.example/","price":"15","priceCurrency":"EUR"}}</script><main><div itemprop="availability">Out of stock</div><div itemprop="availability">Out of stock</div></main>'
    p = page(URL, fake(h), products=True)
    assert state(p, "price") == "unknown" and p["unmatched_offer"]["price"] == "15"
    assert p["facts"]["html"]["stock"] == "OutOfStock" and "draft" not in p
    assert "price" not in [x["rule_id"] for x in report([p])["priorities"]]
