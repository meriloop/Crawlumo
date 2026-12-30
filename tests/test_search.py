import pytest

from crawlumo.cli import main
from crawlumo.contract import now
from crawlumo.inputs import read
from crawlumo.search import analyze_search
from crawlumo.search_local import local_capture

A = "https://quiettime.example/"
B = "https://directory.example/info"
Q = "I recommend Quiet Time because it has a simple dashboard."


def run(*answers):
    d = read("examples/search.json")
    d["answers"] = list(answers)
    return analyze_search(d)["search"]


def web(**kw):
    return dict(dict(provider="ChatGPT", signal="web", text=Q), **kw)


def test_distinct_channels():
    s = run(
        web(
            citations=[A, A + "?ref=demo"],
            hyperlinks=[B],
            results=[B, A],
            attributions=[dict(quote=Q, url=A)],
        ),
        web(
            provider="Gemini", text="I do not recommend Quiet Time. " + A, citations=[]
        ),
        web(provider="Qwen", text="Quiet Time", signal=""),
        web(provider="Perplexity", unavailable="timeout", text=""),
    )
    assert s["web_answers"] == s["measured"] == 2
    assert s["totals"][0] == dict(
        without_own_source=[],
        name="Quiet Time",
        mentions=2,
        recommendations=1,
        citations=1,
    )
    a, b = s["rows"][:2]
    assert a["recommendations"][0]["refs"] == [A]
    assert a["hyperlinks"] == [B]
    assert a["written"] == [] and b["text_only"] == [A]
    assert b["other_mentions"] == ["Quiet Time"]
    assert run(web())["totals"][0]["citations"] is None


@pytest.mark.parametrize(
    "text",
    [
        "I recommend against Quiet Time because of cost.",
        "I don't recommend Quiet Time because ...",
        "I do not recommend Quiet Time, because it is expensive.",
        "Quiet Time — simple option.",
        "I recommend it because it is free.",
        "https://quiettime.example/",
    ],
)
def test_not_explicit(text):
    assert not run(web(text=text))["rows"][0]["recommendations"]


@pytest.mark.parametrize(
    "bad",
    [
        dict(citations=["file:///private"]),
        dict(citations=[A], attributions=[dict(quote="invented passage", url=A)]),
        dict(citations=[A], attributions=[dict(quote=Q, url=B)]),
        dict(question="Different"),
        dict(citations=["https://www.google.com/goto?url=somewhere"]),
    ],
)
def test_refuse(bad):
    with pytest.raises(ValueError):
        run(web(**bad))


def test_dup():
    with pytest.raises(ValueError):
        run(web(), web())


def test_sonar():
    r = run(
        dict(
            provider="Perplexity Sonar",
            payload=dict(
                choices=[dict(finish_reason="stop", message=dict(content=Q + " [3]"))],
                citations=[A, A, B],
                search_results=[dict(url=A)],
            ),
        )
    )
    assert r["web_answers"] == 0 and r["rows"][0]["recommendations"][0]["refs"] == [B]


def test_openai():
    msg = dict(
        type="message",
        role="assistant",
        content=[
            dict(
                type="output_text",
                text=Q,
                annotations=[
                    dict(type="url_citation", url=B, start_index=0, end_index=len(Q))
                ],
            )
        ],
    )
    record = dict(
        provider="OpenAI Responses", payload=dict(status="completed", output=[msg])
    )
    assert run(record)["rows"][0]["citations"] is None
    record["payload"]["output"].append(dict(type="web_search_call", status="completed"))
    assert run(record)["rows"][0]["recommendations"][0]["refs"] == [B]


def test_gemini():
    meta = dict(
        groundingChunks=[dict(web=dict(uri=A)), dict(web=dict(uri=B))],
        groundingSupports=[dict(segment=dict(text=Q), groundingChunkIndices=[1])],
    )
    r = dict(
        provider="Gemini API",
        payload=dict(
            candidates=[
                dict(
                    content=dict(parts=[dict(text=Q)]),
                    finishReason="STOP",
                    groundingMetadata=meta,
                )
            ]
        ),
    )
    a = run(r)["rows"][0]
    assert a["results"] == [A, B] and a["citations"] == [B]
    meta["groundingSupports"][0]["groundingChunkIndices"] = [-1]
    with pytest.raises(ValueError):
        run(r)


def test_local():
    class Engine:
        installed = {"local": "demo"}

        def complete(self, *args):
            return Q + " [1] [8]", "hash"

    d = read("examples/search.json")
    d.update(documents=[dict(url=B, text="Sample text")], date=now()[:10])
    d["answers"] = [local_capture(d, "local", Engine())]
    s = analyze_search(d)["search"]
    assert s["web_answers"] == 0
    assert s["rows"][0]["recommendations"][0]["invalid_refs"] == [8]
    d["question"] = "Another?"
    with pytest.raises(ValueError):
        analyze_search(d)


def test_cli_search(tmp_path):
    assert main(["search", "examples/search.json", "--out", str(tmp_path)]) == 0
    assert read(tmp_path / "audit.json")["search"]["totals"][0]["recommendations"] == 2
    assert "Fictional" in (tmp_path / "audit.html").read_text(encoding="utf8")


def test_caveat_kept_out_of_benefits():
    item = run(
        web(
            text="I recommend Demo because it offers data control, though it needs more setup."
        )
    )["rows"][0]["recommendations"][0]
    assert item["factors"] == ["Data control"]
    assert item["caveat"] == "though it needs more setup."
