from datetime import date

from .scan import origin


def panel(rows):
    seen = {}
    buckets = {}
    for r in rows:
        key = tuple(
            r[k]
            for k in ("panel", "question", "model", "locale", "region", "date", "trial")
        )
        if not all(isinstance(x, str) and x.strip() for x in key):
            raise ValueError()
        date.fromisoformat(r["date"])
        if key in seen:
            if seen[key] != r:
                raise ValueError()
            continue
        seen[key] = r
        b = buckets.setdefault(
            key[:-1],
            dict(
                zip(("panel", "question", "model", "locale", "region", "date"), key),
                attempts=0,
                answers=0,
                mentions=0,
                cited=0,
                sources={},
            ),
        )
        b["attempts"] += 1
        if r["status"] == "unavailable":
            continue
        if (
            r["status"] != "observed"
            or not isinstance(r["mentioned"], bool)
            or not isinstance(r["sources"], list)
        ):
            raise ValueError()
        b["answers"] += 1
        b["mentions"] += int(r["mentioned"])
        b["cited"] += int(bool(r["sources"]))
        for url in set(r["sources"]):
            origin(url)
            b["sources"][url] = b["sources"].get(url, 0) + 1
    return [buckets[k] for k in sorted(buckets)]


def synthetic():
    return panel(
        [
            dict(
                panel="demo-v1",
                question="What does the Arc lamp cost?",
                model="Example A",
                locale="en",
                region="EU",
                date=d,
                trial=i,
                status=s,
                mentioned=m,
                sources=urls,
            )
            for d, i, s, m, urls in [
                ("2026-12-01", "1", "observed", False, []),
                (
                    "2026-12-02",
                    "1",
                    "observed",
                    True,
                    ["https://shop.example/lamps/l1"],
                ),
                ("2026-12-02", "2", "unavailable", False, []),
            ]
        ]
    )
