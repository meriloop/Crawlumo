import json
from copy import deepcopy

import httpx
import pytest

from crawlumo.business_demo import business_demo
from crawlumo.cli import main
from crawlumo.inference import Local
from crawlumo.output import html, markdown
from crawlumo.showcase import BASE
from crawlumo.study import (
    analyze,
    cited_brand,
    generate,
    judge,
    mention_hits,
    review_rows,
    source,
    trends,
)


@pytest.fixture
def panel():
    run = business_demo()
    s = run["study"]
    return run, s["config"], s["responses"]


def test_sources(panel):
    run, c, rows = panel
    row = rows[1]
    row["citations"] += [
        "https://quiettime.example/?ref=demo",
        "https://help.quiettime.example/start",
    ]
    s = analyze(
        run,
        c,
        [
            row,
            row,
            dict(row, trial="2", citations=None),
            dict(row, trial="3", citations=[]),
            dict(row, trial="4", status="unavailable"),
        ],
    )
    g = s["groups"][0]
    assert (
        g["answers"],
        g["attempts"],
        g["citation_denominator"],
        g["cited_answers"],
    ) == (3, 4, 2, 1)
    assert g["comparisons"][0]["cited"] == 1
    assert g["comparisons"][2] == dict(
        name="Nearby Hall", mentions=0, cited=0, linked=3
    )
    assert g["sources"][BASE + "/"] == 1
    assert cited_brand("https://quiettime.example.other.example/", c["brands"]) is None
    assert (
        analyze(run, c, [dict(row, citations=None)])["groups"][0]["comparisons"][0][
            "cited"
        ]
        is None
    )
    with pytest.raises(ValueError):
        source("file:///a")


def test_mentions_and_prompt(panel):
    run, c, rows = panel
    c["brands"][0]["aliases"] = ["Quiet"]
    assert not mention_hits(
        "quiet.example.other Quietly https://quiettime.example/Quiet", c["brands"]
    )
    assert mention_hits("QUIET Quiet", c["brands"]) == {"Quiet Time": "QUIET"}
    c["questions"][0]["question"] = rows[0]["question"] = "Why Quiet?"
    assert analyze(run, c, rows[:1])["groups"][0]["kind"] == "prompted"


@pytest.mark.parametrize(
    "field,value",
    [
        ("locale", "es"),
        ("panel", "other"),
        ("mode", "context"),
        ("date", "today"),
        ("mode", "memory"),
        ("trial", " "),
        ("question", "other"),
    ],
)
def test_invalid_import(panel, field, value):
    run, c, rows = panel
    with pytest.raises(ValueError):
        analyze(run, c, [dict(rows[0], **{field: value})])


def test_conflict_and_scope(panel):
    run, c, rows = panel
    with pytest.raises(ValueError):
        analyze(run, c, [rows[0], dict(rows[0], text="different")])
    c["brands"][0]["domain"] = "wrong.example"
    with pytest.raises(ValueError):
        analyze(run, c, rows)


def test_proof(panel):
    run, c, rows = panel
    row = rows[2]
    assert judge(row, run["context_blocks"])["status"] == "conflict"
    assert judge(row, [])["reason"] == "snapshot"
    row["review"]["result"]["answer_quote"] = "unknown claim"
    assert judge(row, run["context_blocks"])["reason"] == "quote"
    row["review"]["result"].update(verdict="match", answer_quote="9999 days")
    row["text"] = "9999 days"
    assert judge(row, run["context_blocks"])["reason"] == "numbers"


def test_unrelated_negative(panel):
    from crawlumo.evidence import context_id

    row = panel[2][2]
    page = "No ads. Hosted in Europe."
    blocks = [dict(text=page, path="main", url=BASE)]
    row["text"] = "Hosted on Example Cloud."
    row["review"].update(
        context_id=context_id(blocks),
        method="sentence-2",
        result=dict(
            block=1, verdict="conflict", page_quote=page, answer_quote=row["text"]
        ),
    )
    assert judge(row, blocks, "Hosted in Europe")["status"] == "unclear"


def test_paired_dates(panel):
    run, c, rows = panel
    s = run["study"]
    assert s["trends"][0]["brands"][0]["mentions"] == [0, 1]
    old = deepcopy(analyze(run, c, rows[:1]))
    new = analyze(run, c, rows[1:2])
    assert trends(new, old)[0]["brands"][0]["cited"] == [0, 1]
    old["observations"][0]["version"] = "another"
    assert trends(new, old) == []
    assert not analyze(run, c, [rows[0], dict(rows[1], trial="2")])["trends"]


def test_escape(panel):
    run, c, rows = panel
    rows[0]["text"] = "<script>bad()</script>"
    analyze(run, c, rows)
    assert "<script>bad()" not in html(run)
    assert "bad()" in markdown(run)


def test_engine(panel):
    run, c, _ = panel

    def mock(req):
        if req.url.path == "/api/tags":
            return httpx.Response(
                200,
                json=dict(
                    models=[
                        dict(name="local", digest="demo", size=200000000),
                        dict(
                            name="proxy",
                            remote_host="elsewhere",
                            digest="demo",
                            size=200000000,
                        ),
                    ]
                ),
            )
        payload = json.loads(req.content)
        assert req.url.host == "127.0.0.1" and "tools" not in payload
        answer = (
            '{"verdict":"match","answer_sentence":1,"website_passage":1}'
            if "format" in payload
            else "Two hours. [4]"
        )
        return httpx.Response(
            200, json=dict(done=True, model="local", message=dict(content=answer))
        )

    with httpx.Client(
        base_url="http://127.0.0.1", transport=httpx.MockTransport(mock)
    ) as client:
        engine = Local(client)
        with pytest.raises(ValueError):
            generate(run, c, engine, ["proxy"])
        rows = generate(run, c, engine, ["local"], "local")
        s = analyze(run, c, rows)
        assert len(rows) == 3
        assert s["observations"][2]["references"] == [4]
        assert s["observations"][1]["assessment"]["block"] == next(
            i + 1
            for i, b in enumerate(run["context_blocks"])
            if "two hours" in b["text"]
        )
        rows[1].pop("review")
        c["questions"][1]["evidence"] = "absent"
        review_rows(c, rows, run["context_blocks"], engine, "local")
        assert rows[1]["review_error"] == "missing_evidence"


def test_cli(tmp_path):
    assert (
        main(
            [
                "site",
                BASE + "/",
                "--discover",
                "--snapshot",
                "examples/site.json",
                "--study",
                "examples/panel.json",
                "--responses",
                "examples/responses.json",
                "--out",
                str(tmp_path),
            ]
        )
        == 0
    )
    report = json.loads((tmp_path / "audit.json").read_text(encoding="utf8"))
    assert report["study"]["observations"][2]["assessment"]["status"] == "conflict"
    assert (tmp_path / "responses.json").is_file()
    assert main(["demo", "--business", "--out", str(tmp_path)]) == 0


def test_separate_protocols(panel):
    run, c, rows = panel
    first = rows[0]
    s = analyze(run, c, [first, dict(first, protocol="updated")])
    assert len(s["groups"]) == 2
    assert not s["trends"]


def test_context_not_neutral(panel):
    run, c, rows = panel
    sample = dict(
        rows[0], mode="context", context_id=run["study"]["context_id"], citations=None
    )
    assert analyze(run, c, [sample])["groups"][0]["kind"] == "prompted"


def test_spread_pages():
    from crawlumo.evidence import collect

    pages = [
        dict(
            incomplete=False,
            final_url=BASE + path,
            dom="unknown",
            _chunks=[("p", str(i) + path + "Text " * 70) for i in range(50)],
        )
        for path in ["/", "/guide"]
    ]
    blocks = collect(pages)
    assert len({b["url"] for b in blocks}) == 2
    assert sum(len(b["text"]) for b in blocks) <= 6800
