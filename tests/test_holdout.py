"""Separate synthetic cards. Check labels against input pairs before scoring."""

import csv
import json
import os
from collections import Counter
from decimal import Decimal
from pathlib import Path

import pytest

from crawlumo.browser import replay
from crawlumo.scan import page


def test_matrix():
    matrix = Counter()
    errors = []
    with Path(__file__).with_name("holdout.csv").open(encoding="utf8") as f:
        cards = list(csv.DictReader(f))
    assert len(set(c["sku"] for c in cards)) == len(cards) == 60
    for c in cards:
        sku, lang, price, currency, stock, mp, mc, ms, kind, expected = c.values()
        changed = [
            k
            for k in ("price", "currency", "stock")
            if (
                Decimal(c[k]) != Decimal(c["markup_" + k])
                if k == "price"
                else c[k] != c["markup_" + k]
            )
        ]
        assert (["unknown"] if kind == "ambiguous" else changed or ["pass"]) == [
            expected
        ]
        if kind == "js" and not os.environ.get("CRAWLUMO_BROWSER"):
            continue
        url = "https://fixtures.example/" + sku
        state = {"in": "InStock", "out": "OutOfStock"}
        cat = dict(
            sku=sku,
            locale=lang,
            price=price,
            currency=currency,
            stock=state[stock],
            market="test",
            tax="gross",
            unit="piece",
            version="r1",
        )
        offer = {
            "@type": "Offer",
            "price": mp,
            "priceCurrency": mc,
            "availability": "https://schema.org/" + state[ms],
        }
        obj = {
            "@type": "Product",
            "name": sku,
            "sku": sku,
            "offers": [offer, dict(offer, price="85")]
            if kind == "ambiguous"
            else offer,
        }
        if kind == "variant":
            obj = {"@type": "ProductGroup", "hasVariant": [dict(obj, sku="alt"), obj]}
        value = price + " " + currency
        extra = (
            f'<script>document.querySelector(".price").textContent="{value}"</script>'
            if kind == "js"
            else ""
        )
        html = f"""<html lang="{lang}"><head><link href="{url}" rel="canonical"></head>
    <body><article data-sku="{sku}"><span class="price">{"" if extra else value}</span>
    <span class="stock">{state[stock]}</span></article>{extra}
    <script type="application/ld+json">{json.dumps(obj)}</script></body></html>"""
        html = html.replace(
            "<article", "<main data-market=test data-tax=gross data-unit=piece"
        ).replace("</article>", "</main>")
        p = page(
            url,
            lambda u: dict(status=200, text=html if u == url else ""),
            {url: cat},
            replay if extra else None,
        )
        if extra:
            assert (
                p["dom"] == "observed"
                and p["facts"]["html"]["price"] != p["facts"]["dom"]["price"]
            )
        assert p["write_allowed"] is False
        rules = {
            r["rule_id"]: r["status"]
            for r in p["checks"]
            if r["rule_id"] in ("price", "stock", "currency")
        }
        fails = [k for k, v in rules.items() if v == "fail"]
        got = ",".join(fails) or (
            "pass" if len(rules) == 3 and set(rules.values()) == {"pass"} else "unknown"
        )
        if expected != got:
            errors.append((sku, expected, got))
        matrix[expected, got] += 1
    print(dict(matrix))
    assert not errors, errors


@pytest.mark.skipif(
    not os.environ.get("CRAWLUMO_BROWSER"), reason="optional Chromium run"
)
def test_browser_enabled():
    assert replay("https://shop.example", "<p>Local</p>").find("Local") >= 0
