"""One exact question per comparison. Never infer recommendations from mentions."""

import re
from datetime import date
from urllib.parse import urlsplit

from .contract import digest
from .search_import import unpack
from .study import LINK, config_check, mention_hits, question_kind, source

PROMPT = "Search the web. Which three privacy-friendly web analytics services would you recommend for a small business without an IT team? Give exactly three lines, each in this format: I recommend BRAND because REASON. Cite one web source per line. Keep it under 90 words."
RULE = re.compile(
    r"^(?:[-•]|\d+[.)])?\s*(?:I (?:would )?recommend|We recommend|(?:\u042f |\u041c\u044b )?(?:\u0440\u0435\u043a\u043e\u043c\u0435\u043d\u0434\u0443\u044e|\u0440\u0435\u043a\u043e\u043c\u0435\u043d\u0434\u0443\u0435\u043c|\u0441\u043e\u0432\u0435\u0442\u0443\u044e))\s+(.{1,90}?)\s*,?\s+(?:because|since|\u043f\u043e\u0442\u043e\u043c\u0443 \u0447\u0442\u043e|\u0442\u0430\u043a \u043a\u0430\u043a)\s+(.+)$",
    re.I,
)
FACTORS = {
    "Ease of setup": r"simple|simplicity|easy|setup|configuration|streamlined|straightforward|non-technical|\u043f\u0440\u043e\u0441\u0442|\u043d\u0430\u0441\u0442\u0440\u043e\u0439",
    "Privacy": r"cookie|privacy|anonym|personal data|\u043f\u0440\u0438\u0432\u0430\u0442|\u043a\u0443\u043a\u0438|\u043f\u0435\u0440\u0441\u043e\u043d\u0430\u043b\u044c\u043d",
    "Price": r"\$\d|per month|pricing|free (?:plan|self|tier)|\u0431\u0435\u0441\u043f\u043b\u0430\u0442|\u0446\u0435\u043d[\u0430\u0443\u044b]",
    "Data control": r"self-host|data control|data ownership|\u043a\u043e\u043d\u0442\u0440\u043e\u043b|\u0441\u0432\u043e[\u0435\u0451]\u043c \u0441\u0435\u0440\u0432\u0435\u0440",
    "Deployment": r"hosting|hosted|\u0445\u043e\u0441\u0442\u0438\u043d\u0433",
    "Interface": r"dashboard|interface|\u043f\u0430\u043d\u0435\u043b|\u0438\u043d\u0442\u0435\u0440\u0444\u0435\u0439\u0441",
}


def extract(row, brands):
    text = row["text"]
    items = []
    lines = text.splitlines()
    for raw in lines:
        quote = raw.strip()
        m = RULE.match(quote.replace("**", "").replace("__", ""))
        if not m:
            continue
        brand, reason = m.groups()
        brand = brand.strip(' ,«»"')
        if not re.fullmatch(r"[\w][\w &.+’'()-]{0,79}", brand) or re.search(
            r"\b(?:not|against|either|or|and|\u0438|\u0438\u043b\u0438|\u043d\u0435)\b",
            brand,
            re.I,
        ):
            continue
        known = [
            b["name"]
            for b in brands
            if brand.casefold()
            in [x.casefold() for x in [b["name"], *b.get("aliases", [])]]
        ]
        if not known and (
            mention_hits(brand, brands)
            or re.search(
                r"(?i)\b(?:using|trying|choosing|the|this|it|use|\u0432\u044b\u0431\u0440\u0430\u0442\u044c|\u0435\u0433\u043e|\u0438\u0445|\u0435\u0451|\u0438\u0441\u043f\u043e\u043b\u044c\u0437\u043e\u0432\u0430\u0442\u044c)\b",
                brand,
            )
        ):
            continue
        parts = re.split(
            r"(?i)(?:,\s*|\s+)(?=(?:though|although|however|but|yet|\u043e\u0434\u043d\u0430\u043a\u043e|\u0445\u043e\u0442\u044f|\u043d\u043e)\b)",
            reason,
            maxsplit=1,
        )
        caveat = parts[1] if len(parts) > 1 else ""
        tags = [
            k for k, p in FACTORS.items() if re.search(p, LINK.sub("", parts[0]), re.I)
        ]
        refs = [
            a["url"]
            for a in row["attributions"]
            if text.count(a["quote"]) == 1
            and a["quote"] in quote
            and len(a["quote"]) >= 10
            and re.search(r"\w", a["quote"])
            and not a["quote"].startswith(("http", "["))
        ]
        ids = [int(i) for i in re.findall(r"\[(\d{1,4})\]", quote)]
        pool = (
            row["results"]
            if row["kind"] == "local"
            else row.get("numbered")
            if row["provider"] == "Perplexity Sonar"
            else None
        )
        if pool:
            refs.extend(pool[i - 1] for i in ids if 1 <= i <= len(pool))
        items.append(
            dict(
                brand=known[0] if known else brand,
                quote=quote,
                reason=reason,
                factors=tags,
                caveat=caveat,
                refs=list(dict.fromkeys(refs)),
                snippets=[
                    dict(number=i, **row["documents"][i - 1])
                    for i in dict.fromkeys(ids)
                    if row["kind"] == "local" and 1 <= i <= len(row["documents"])
                ],
                invalid_refs=[
                    i for i in ids if pool is not None and not 1 <= i <= len(pool)
                ],
            )
        )
    return items


def analyze_search(batch):
    if date.fromisoformat(batch["date"]).isoformat() != batch["date"]:
        raise ValueError("date")
    brands = batch["brands"]
    q = dict(kind="category", question=batch["question"])
    config = dict(
        panel="search-1",
        locale=batch["locale"],
        region=batch["region"],
        brands=brands,
        questions=[q],
    )
    config_check(
        config, {"pages": [{"final_url": "https://" + brands[0]["domain"] + "/"}]}
    )
    answers = batch["answers"]
    if not isinstance(answers, list) or not 1 <= len(answers) <= 60:
        raise ValueError("answers")
    seen = set()
    rows = []
    for record in answers:
        for k in ("date", "locale", "region", "question"):
            if k in record and record[k] != batch[k]:
                raise ValueError("mixed sample")
        r = unpack(record, batch)
        key = (r["provider"], r["model"], r["version"], r["trial"])
        if key in seen:
            raise ValueError("duplicate trial")
        seen.add(key)
        rows.append(r)
        if r["status"] != "observed":
            continue
        r["mentions"] = mention_hits(r["text"], brands)
        r["recommendations"] = extract(r, brands)
        written = set()
        for u in LINK.findall(r["text"]):
            try:
                written.add(source(u.rstrip(".,:;!?")))
            except ValueError:
                pass
        r["written"] = sorted(written)
        r["other_mentions"] = [
            k
            for k in r["mentions"]
            if not any(x["brand"] == k for x in r["recommendations"])
        ]
        r["text_only"] = (
            sorted(written - set(r["citations"]))
            if r["citations"] is not None
            else None
        )
        r["cited_domains"] = (
            sorted({urlsplit(u).hostname for u in r["citations"] or []})
            if r["citations"] is not None
            else None
        )
    web = [
        r
        for r in rows
        if r["status"] == "observed" and r["kind"] == "web" and r["signal"]
    ]
    measured = [r for r in web if r["citations"] is not None]
    from .study import cited_brand

    totals = []
    for brand in brands:
        name = brand["name"]
        totals.append(
            dict(
                name=name,
                without_own_source=[
                    dict(provider=r["provider"], trial=r["trial"], model=r["model"])
                    for r in measured
                    if any(x["brand"] == name for x in r["recommendations"])
                    and not any(cited_brand(u, brands) == name for u in r["citations"])
                ],
                mentions=sum(name in r["mentions"] for r in web),
                recommendations=sum(
                    any(x["brand"] == name for x in r["recommendations"]) for r in web
                ),
                citations=sum(
                    any(cited_brand(u, brands) == name for u in r["citations"])
                    for r in measured
                )
                if measured
                else None,
            )
        )
    return dict(
        search=dict(
            web_answers=len(web),
            measured=len(measured),
            totals=totals,
            question=q["question"],
            kind=question_kind(q, brands)[0],
            brands=brands,
            date=batch["date"],
            locale=batch["locale"],
            region=batch["region"],
            synthetic=batch.get("synthetic") is True,
            rows=rows,
            input_hash=digest(batch),
        )
    )


def main(args):
    import argparse
    from pathlib import Path

    from .inference import local_engine
    from .inputs import read
    from .output import dump, html, markdown
    from .search_local import local_capture

    p = argparse.ArgumentParser(
        prog="crawlumo search",
        description="Compare saved web answers. Optional local inference over supplied snippets.",
    )
    p.add_argument("captures")
    p.add_argument("--local")
    p.add_argument("--out", type=Path)
    a = p.parse_args(args)
    batch = read(a.captures)
    if a.local:
        with local_engine() as engine:
            batch.setdefault("answers", []).append(
                local_capture(batch, a.local, engine)
            )
    run = analyze_search(batch)
    if a.out:
        a.out.mkdir(parents=True, exist_ok=True)
        for ext, fn in (("html", html), ("json", dump), ("md", markdown)):
            (a.out / ("audit." + ext)).write_text(fn(run), encoding="utf8")
        if a.local:
            (a.out / "local.json").write_text(
                dump(batch["answers"][-1]), encoding="utf8"
            )
    else:
        import sys

        sys.stdout.buffer.write((dump(run) + "\n").encode("utf8"))
    return 2 if any(r["status"] == "unavailable" for r in run["search"]["rows"]) else 0
