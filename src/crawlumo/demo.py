import json

from .scan import compare, page, report

URL = "https://shop.example/lamps/l1"


def fixture(
    price="39",
    currency="USD",
    sku="L1",
    lang="en",
    stock="InStock",
    button="Add to cart",
    variant=False,
    js=False,
):
    cat = dict(
        sku=sku,
        price="29",
        currency="EUR",
        stock="InStock",
        version="sample-1",
        locale=lang,
        market="EU",
        tax="included",
        unit="each",
    )
    offer = {
        "@type": "Offer",
        "@id": "#offer",
        "price": price,
        "priceCurrency": currency,
        "availability": stock,
    }
    product = {
        "@type": "Product",
        "sku": sku,
        "name": "Arc lamp",
        "offers": {"@id": "#offer"},
    }
    graph = [product, offer]
    if variant:
        graph.insert(
            0,
            {
                "@type": "Product",
                "sku": "other",
                "offers": {"@type": "Offer", "price": "11"},
            },
        )
    data = json.dumps(
        {"@context": "https://schema.org", "@graph": graph}, ensure_ascii=False
    ).replace("<", r"\u003c")
    script = (
        '<script>document.querySelector(".price").textContent="29 EUR"</script>'
        if js
        else ""
    )
    html = f"""<html lang="{lang}"><head><title>Arc lamp · L1</title><meta name="description" content="Arc desk lamp, variant L1"><link rel="canonical" href="{URL}">
 <script type="application/ld+json">{data}</script></head><body>
 <main data-market="EU" data-tax="included" data-unit="each" data-sku="{sku}"><h1>Arc lamp</h1><span class="price">{"" if js else "29 EUR"}</span>
 <span class="stock">InStock</span><button>{button}</button></main>{script}</body></html>"""
    return html, {URL: cat}


def fake(html, robots="", manifest="# Shop"):
    def get(url):
        value = (
            robots
            if url.endswith("/robots.txt")
            else manifest
            if url.endswith("/llms.txt")
            else html
        )
        if value is None:
            raise TimeoutError()
        return dict(status=200, text=value)

    return get


def demo(after=False):
    def run(fixed):
        html, catalog = fixture("29", "EUR") if fixed else fixture()
        return report([page(URL, fake(html), catalog, manifest=True)])

    result = run(after)
    result["demo"] = True
    if after:
        result["changes"] = compare(result, run(False))
    return result
