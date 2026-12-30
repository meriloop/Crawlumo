import json

import pytest

from crawlumo.cli import main
from crawlumo.demo import URL, fake, fixture
from crawlumo.inputs import read
from crawlumo.scan import page, site


def test_snapshot(tmp_path):
    h, c = fixture()
    records = {
        "https://shop.example/robots.txt": {"status": 404},
        URL: {"status": 200, "text": h, "headers": {"Set-Cookie": "omit"}},
    }
    path = tmp_path / "data.json"
    path.write_text(json.dumps(records))
    cat = tmp_path / "catalog.json"
    cat.write_text(json.dumps(c))
    for command in ("scan", "page", "fix", "batch", "site"):
        assert (
            main(
                [
                    command,
                    URL,
                    "--snapshot",
                    str(path),
                    "--catalog",
                    str(cat),
                    "--out",
                    str(tmp_path),
                    "--fail-on",
                    "blocker",
                ]
            )
            == 1
        )
        run = read(tmp_path / "audit.json")
        assert run["input"] == "local snapshot" and "omit" not in json.dumps(run)
        assert run["pages"][0]["draft"]["target"].endswith("/@graph/1")
    assert (
        main(["page", URL + "x", "--snapshot", str(path), "--out", str(tmp_path)]) == 2
    )


def test_decimal():
    h, c = fixture(price="29.00", currency="EUR")
    assert "draft" not in page(URL, fake(h), c)


def test_shared():
    h, c = fixture(variant=True)
    h = h.replace('{"@type": "Offer", "price": "11"}', '{"@id":"#offer"}')
    assert "draft" not in page(URL, fake(h), c)


def test_bing():
    p = page(URL, fake('<meta name="bingbot" content="nosnippet">'))
    assert (
        p["profiles"]["Bingbot"]["blockers"] == 1
        and p["profiles"]["Googlebot"]["blockers"] == 0
    )


def test_refusal():
    p = site(
        [URL, URL + "/b"],
        lambda u: dict(status=404 if u.endswith("robots.txt") else 403),
    )
    assert p["skipped"] == [["refused", 1]]


def test_duplicate(tmp_path):
    p = tmp_path / "input.json"
    p.write_text('{"v":1,"v":2}')
    with pytest.raises(ValueError):
        read(p)


def test_no_canonical_tbd():
    p = page(
        URL,
        fake(
            '<script type="application/ld+json">{"@type":"Product","offers":{"@type":"Offer","price":"TBD"}}</script>'
        ),
        products=True,
    )
    assert next(r["status"] for r in p["checks"] if r["rule_id"] == "price") == "fail"
