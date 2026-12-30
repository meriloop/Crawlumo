import pytest
from crawlumo import scan
from crawlumo.interactions import validate
from crawlumo.live_dom import Resources
from crawlumo.mcp_server import main


@pytest.mark.parametrize(
    "steps,labels",
    [
        (11, []),
        (-1, []),
        (1, ["Buy now"]),
        (0, ["Buy"]),
        (1, ["A", "A"]),
        (1, list("ABCDE")),
    ],
)
def test_interaction_limits(steps, labels):
    with pytest.raises(ValueError):
        validate(steps, labels)


def test_opt_in():
    for args in [
        ["--interact"],
        ["--allow-asset-origin", "https://cdn.example"],
        ["--browser", "--interact", "--transport", "streamable-http"],
    ]:
        with pytest.raises(SystemExit):
            main(args)


def test_assets(monkeypatch):
    seen = []

    def fetch(url, *, asset=False):
        seen.append(url)
        if asset:
            return dict(
                status=200, headers={"content-type": "image/png"}, text=b"binary"
            )
        return dict(status=200, headers={}, text="User-agent: *\nDisallow: /disabled")

    monkeypatch.setattr(scan, "fetch", fetch)
    cdn = "https://cdn.example"
    r = Resources(
        "https://demo.example", {"status": 404}, None, dict(assets=[cdn], steps=0)
    )
    for url, kind in [
        (cdn + "/data", "fetch"),
        ("https://other.example/a.js", "script"),
        (cdn + "/a.js?q=1", "script"),
        (cdn + "/b", "xhr"),
    ]:
        assert r.read(url, kind) is None
    assert not seen
    assert r.read(cdn + "/disabled", "stylesheet") is None
    assert r.read(cdn + "/asset.png", "image")["text"] == b"binary"
    assert seen == [cdn + "/robots.txt", cdn + "/asset.png"]


def test_query_exceptions(monkeypatch):
    base = "https://site.example"
    seen = []

    def http(url):
        seen.append(url)
        return dict(status=200, headers={}, text="ok")

    def deny(url):
        raise ValueError()

    monkeypatch.setattr(scan, "fetch", http)
    plan = dict(steps=0, assets=[])
    r = Resources(base, {"status": 404}, deny, plan)
    r.read(base + "/bundle.js?v=a120", "script")
    r.read(base + "/foo?v=a120", "script")
    r.read(base + "/api?page=2", "fetch")
    plan["steps"] = 2
    r.read(base + "/api?page=3", "xhr")
    r.read(base + "/api?page=3&other=1", "xhr")
    assert seen == [base + "/bundle.js?v=a120", base + "/api?page=3"]


def test_deployment_query_guard(monkeypatch):
    base = "https://site.example"
    cdn = "https://cdn.example"
    seen = []

    def get(url):
        seen.append(url)
        return dict(status=200, headers={}, text="")

    monkeypatch.setattr(scan, "fetch", get)
    res = Resources(base, {"status": 404}, get, dict(steps=0, assets=[cdn]))
    for link, kind in [
        (cdn + "/app.js?dpl=abcd1234", "script"),
        (base + "/data?dpl=abcd1234", "fetch"),
        (base + "/app.js?dpl=abcd1234&x=2", "script"),
        (base + "/app.js?dpl=" + "a" * 33, "script"),
    ]:
        assert res.resolve(link, kind)[1] == "query_policy"
    assert not seen
    url = base + "/app.css?dpl=abcd1234"
    assert res.resolve(url, "stylesheet")[1] is None
    assert seen == [url]
