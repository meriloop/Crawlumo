"""Fictional, offline example of a search export and a reviewed answer."""

from .evidence import context_id
from .scan import site
from .showcase import BASE, records
from .study import execute


def business_demo():
    run = site(
        [BASE + "/"], get=records(False).__getitem__, discover=True, retain_context=True
    )
    run.update(demo=True, input="synthetic")
    q = "Which scheduling service works for a dance studio?"
    b = "How late can I reschedule a class with Quiet Time?"
    config = dict(
        panel="fiction-1",
        locale="en",
        region="unknown",
        brands=[
            dict(name="Quiet Time", domain="quiettime.example"),
            dict(name="Studio Rhythm", domain="rhythm.example"),
            dict(name="Nearby Hall", domain="hall.example"),
        ],
        questions=[
            dict(question=q, kind="category"),
            dict(question=b, kind="brand", evidence="two hours"),
        ],
    )
    base = dict(
        panel=config["panel"],
        locale="en",
        region="unknown",
        origin="synthetic",
        mode="search",
        model="Training example",
        version="demo",
        trial="1",
        date="2026-11-12",
        status="observed",
        question=q,
    )
    claim = "In Quiet Time a class must be rescheduled at least one day in advance."
    idx = next(
        i for i, b in enumerate(run["context_blocks"]) if "two hours" in b["text"]
    )
    review = dict(
        reviewer="Example annotation",
        version="demo",
        context_id=context_id(run["context_blocks"]),
        result=dict(
            verdict="conflict",
            block=idx + 1,
            page_quote=run["context_blocks"][idx]["text"],
            answer_quote=claim,
        ),
    )
    rows = [
        dict(
            base,
            date="2026-11-10",
            text="Studio Rhythm.",
            citations=["https://rhythm.example/"],
        ),
        dict(
            base,
            text="Quiet Time and Studio Rhythm. See https://hall.example/",
            citations=[BASE + "/", "https://directory.example/dance"],
        ),
        dict(base, question=b, text=claim, review=review, citations=[]),
        dict(
            base,
            question=b,
            trial="2",
            text="Check the instructions for the exact terms.",
            citations=[BASE + "/guide"],
        ),
    ]
    execute(run, config, rows)
    return run
