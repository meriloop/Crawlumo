import json

import pytest

from crawlumo.cli import main
from crawlumo.demo import URL, fake, fixture
from crawlumo.output import html
from crawlumo.overview import questions
from crawlumo.scan import page, report, site
from crawlumo.showcase import BASE, TOPICS, records, showcase


def states(p):
    return {r["rule_id"]: r["status"] for r in p["checks"]}


def test_universal():
    run = showcase()
    assert run["summary"]["selected"] == 4
    assert all(p["modules"] == ["general"] for p in run["pages"])
    assert not any(s in run["profiles"] for s in ("order", "product"))
    assert run["summary"]["blocked_pages"] == 2
    assert run["summary"]["affected_urls_by_rule"]["site.title"] == 2
    assert [r["status"] for r in run["questions"]] == [
        "candidate",
        "candidate",
        "unknown",
        "unknown",
    ]
    assert run["priorities"][0]["rank"] == 0
    after = showcase(True)
    assert after["summary"]["blocked_pages"] == 0
    assert after["summary"]["affected_urls_by_rule"] == {}
    assert len(after["changes"]) == 9
    assert after["topic_changes"][0]["after"] == "candidate"
    assert after["questions"][-1]["status"] == "unknown"
    assert after["answers"] == run["answers"]


def test_products_opt_in():
    h, c = fixture()
    baseline = page(URL, fake(h))
    assert "product" not in baseline["profiles"] and "draft" not in baseline
    result = page(URL, fake(h), c)
    assert result["type"] == "product" and result["draft"]
    for key, v in baseline["profiles"].items():
        assert result["profiles"][key] == v


@pytest.mark.parametrize(
    "lang,title",
    [
        ("zh", "\u57ce\u5e02\u4e66\u5e97"),
        ("es", "Museo de cerámica"),
        (
            "ru",
            "\u0428\u043a\u043e\u043b\u0430 \u0434\u0438\u0437\u0430\u0439\u043d\u0430",
        ),
        ("en", "Design library"),
    ],
)
def test_ordinary(lang, title):
    p = page(
        URL,
        fake(
            f'<html lang="{lang}"><head><title>{title}</title></head><body><main><h1>{title}</h1><p>Content</p></main></body></html>'
        ),
    )
    assert p["type"] == "page" and states(p)["page.title"] == "pass"
    assert states(p)["identity.organization"] == "unknown"
    assert states(p)["action.labels"] == "na"


def test_local_business():
    h = '<script type="application/ld+json">{"@type":"Restaurant","name":"Blue bird"}</script><main><h1>Blue bird</h1></main>'
    p = page(URL, fake(h))
    assert p["type"] == "local" and states(p)["identity.organization"] == "pass"
    assert (
        states(page(URL, fake(h.replace("<h1>", "<h1 hidden>"))))[
            "identity.organization"
        ]
        == "fail"
    )


def test_form():
    p = page(
        URL,
        fake(
            '<main><form><label for="a">Search</label><input id="a"><button disabled></button></form></main>'
        ),
    )
    assert states(p)["action.labels"] == "pass" and states(p)["action.forms"] == "pass"
    assert p["observations"]["html"]["controls"] == [
        dict(tag="input", label="Search", path="input#a", type=None)
    ]


def test_q_evidence():
    h = "<main><p hidden>export CSV</p><p>Import CSV</p><p>export XLS</p><aside><p>export CSV</p></aside></main>"
    topics = [dict(question="How?", terms=["export", "CSV"])]
    assert (
        report([page(URL, fake(h))], topics=topics)["questions"][0]["status"]
        == "unknown"
    )
    run = report(
        [page(URL, fake(h), render=lambda u, s: s.replace("XLS", "CSV"))], topics=topics
    )
    assert run["questions"][0]["matches"][0]["source"] == "dom"
    with pytest.raises(ValueError):
        questions([], [dict(question="?", terms=[])])


def test_guide():
    p = page(
        "https://docs.example/docs/cli",
        fake("<main><h1>CLI</h1><pre>start</pre></main>"),
    )
    assert p["type"] == "docs"


def test_unreachable():
    data = records(False)
    data[BASE + "/help"] = {"status": 404}
    run = site([BASE + "/"], data.__getitem__, discover=True)
    assert states(run["pages"][0])["site.broken"] == "fail"
    assert all(v["compliance"] is None for v in run["profiles"].values())


def test_snapshot_cli(tmp_path):
    for key, value in [("snapshot", records(False)), ("topics", TOPICS)]:
        (tmp_path / key).write_text(json.dumps(value))
    assert (
        main(
            [
                "site",
                BASE + "/",
                "--snapshot",
                str(tmp_path / "snapshot"),
                "--discover",
                "--questions",
                str(tmp_path / "topics"),
                "--out",
                str(tmp_path),
            ]
        )
        == 0
    )
    data = json.loads((tmp_path / "audit.json").read_text(encoding="utf8"))
    assert len(data["questions"]) == 4
    assert "Product evidence" not in html(data)


def test_faq():
    ld = {
        "@type": "FAQPage",
        "mainEntity": [{"@type": "Question", "name": "When do you open?"}],
    }
    markup = '<script type="application/ld+json">' + json.dumps(ld) + "</script>"
    h = markup + "<main><h2>When do you open?</h2><p>At noon.</p></main>"
    run = report([page(URL, fake(h))])
    assert run["detected_questions"][0]["excerpt"] == "At noon."
    assert states(run["pages"][0])["faq.visible"] == "pass"
    p = page(URL, fake(markup + "<main>Closed</main>"))
    assert states(p)["faq.visible"] == "fail"


def test_city():
    h = '<script type="application/ld+json">{"@type":"LocalBusiness","name":"Studio","address":{"addressLocality":"Madrid"}}</script><main>Studio · Sevilla</main>'
    p = page(URL, fake(h))
    assert states(p)["local.city"] == "fail"
    assert states(p)["local.hours"] == "unknown"


def test_version():
    h = '<script type="application/ld+json">{"@type":"SoftwareApplication","name":"Map","softwareVersion":"2.0"}</script><main>Map v12.0</main>'
    assert states(page(URL, fake(h)))["app.version"] == "fail"
    assert states(page(URL, fake(h.replace("v12.", "v2."))))["app.version"] == "pass"


def test_new_sample():
    from crawlumo.scan import compare

    a = showcase()
    b = report([page(BASE + "/help", records(True).__getitem__)], topics=TOPICS)
    changes = compare(b, a)
    assert not any(r["rule"].startswith("site.") for r in changes)
    assert len(b["comparison"]["removed"]) == 3
    assert b["topic_changes"] == []


def test_agent_docs():
    h = '<main><pre>run</pre><a href="/api/docs">API</a></main>'
    p = page("https://manual.example/docs/start", fake(h))
    assert states(p)["docs.example"] == "pass"
    assert states(p)["api.link"] == "unknown"


def test_report_counts_use_english_plurals():
    from crawlumo.output import markdown

    run = showcase()
    content = markdown(run)
    assert "(2 URLs)" in content and "(1 URL)" in content
    assert "0 mentions, 1 answer" in content and "1 answers" not in content
