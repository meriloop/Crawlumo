"""Self-contained study report. Every claim links back to a captured observation."""

from .dashboard import e

MODE = {
    "memory": "Without site text",
    "context": "With site text",
    "search": "Search · import",
    "unknown": "Mode unspecified",
}
KIND = {
    "category": "Unbranded",
    "prompted": "Question or context suggests a brand",
    "brand": "Business",
}
STATE = {
    "match": "Match found",
    "conflict": "Possible conflict",
    "unclear": "Insufficient data",
    "unreviewed": "Unchecked",
}
COLOR = {
    "match": "pass",
    "conflict": "fail",
    "unclear": "unknown",
    "unreviewed": "unknown",
}


def meta(row):
    return f"{e(row['model'])} · {MODE[row['mode']]} · {e(row['date'])} · {e(row['origin'])}"


def ratio(top, n):
    return "—" if not n or top is None else f"{top}/{n}"


def comparison(group):
    n = group["answers"]
    measured = group["citation_denominator"]
    h = f'<div class="panel"><small>{meta(group)}</small><h3>{KIND[group["kind"]]}</h3><p>Answers {n}/{group["attempts"]} · Questions answered {group["questions"]} · Version {e(group["version"][:12])} · {e(group["protocol"] or "import")}</p>'
    if group["missing_questions"]:
        h += f'<p class="sub">Unanswered questions · {len(group["missing_questions"])}</p>'
    h += '<table class="rivals"><tr><th>Brand</th><th>Mentions</th><th>URL in the text</th><th>Citations*</th></tr>'
    for row in group["comparisons"]:
        bar = (
            f'<div class="track"><i style="width:{100 * row["mentions"] / n:.1f}%"></i></div>'
            if n
            else ""
        )
        h += f"<tr><th>{e(row['name'])}</th><td>{ratio(row['mentions'], n)}{bar}</td><td>{ratio(row['linked'], n)}</td><td>{ratio(row['cited'], measured)}</td></tr>"
    h += '</table><p class="sub">* Share citing the brand domain among answers with citation data. A dash means, data is unavailable.</p>'
    if measured:
        h += f"<p>Answers with named sources · {ratio(group['cited_answers'], measured)}</p>"
        for domain, num in group["domains"].items():
            h += f"<p>{e(domain)} · {num}/{measured}</p>"
        h += "<details><summary>Source pages</summary>"
        for url, num in group["sources"].items():
            h += f"<p>{e(url)} × {num}</p>"
        h += "</details>"
    if group["mode"] == "context":
        h += f"<p>Answers with numbered excerpts · {ratio(group['referenced'], n)}</p>"
    return h + "</div>"


def observation(row, blocks):
    a = row.get("assessment")
    state = a["status"] if a else ""
    title = f"{meta(row)} · {e(row['trial'])}"
    h = f'<details class="response" data-result="{state}" data-mode="{row["mode"]}" data-model="{e(row["model"])}"'
    if state == "conflict":
        h += " open"
    h += "><summary>"
    if state:
        h += f'<b class="{COLOR[state]}">{STATE[state]}</b> '
    if row["status"] == "unavailable":
        h += '<b class="unknown">No answer</b>'
    h += title + "</summary>"
    if row["status"] == "unavailable":
        return h + "<p>" + e(row["reason"]) + "</p></details>"
    if a and a.get("candidate_block"):
        h += f"<p>Excerpt for manual verification · [{a['candidate_block']}] {e(a['candidate_page'])} · {e(blocks[a['candidate_block'] - 1]['url'])}</p>"
    if a and a.get("answer_quote"):
        h += f'<div class="pair"><div><small>Model</small><p>{e(a["answer_quote"])}</p></div><div><small>Website · block {a["block"]}</small><p>{e(a["page_quote"])}</p><div class="sub">{e(a["url"])} · {e(a["path"])}</div></div></div>'
    if a:
        if a.get("reason"):
            h += (
                '<p class="sub">'
                + e(
                    {
                        "scope": "Claims differ in meaning or time. No direct contradiction established.",
                        "missing_evidence": "Specified site excerpt missing.",
                        "reviewer_unavailable": "Verification model did not respond.",
                        "numbers": "Quoted numbers differ.",
                        "anchor": "Unsupported by the selected excerpt.",
                        "qualifier": "The answer contains a caveat. Review the full answer.",
                        "quote": "Exact quote missing.",
                        "snapshot": "Snapshot mismatch or invalid block number.",
                        "insufficient": "Insufficient comparable facts.",
                    }.get(a["reason"], "Check input data.")
                )
                + "</p>"
            )
        if a.get("reviewer"):
            h += (
                '<p class="sub">Assessed by · '
                + e(a["reviewer"])
                + " · "
                + e(a["version"][:12])
                + "</p>"
            )
        if a.get("status") == "conflict":
            h += "<p>Verify conditions and dates. If the site states the correct fact, keep it and repeat the same question. An answer error alone does not justify a site change.</p>"
    h += '<h3>Full answer</h3><div class="verbatim">' + e(row["text"]) + "</div>"
    h += (
        "<p>Brands in text · "
        + e(", ".join(row["mentions"]) or "none tracked")
        + "</p>"
    )
    if row["links"]:
        h += (
            "<p>Written by the model URL, availability unchecked</p><ul>"
            + "".join("<li>" + e(u) + "</li>" for u in row["links"])
            + "</ul>"
        )
    if row["citations"] is not None:
        h += (
            "<p>Imported sources · "
            + e(" · ".join(row["citations"]) or "empty list")
            + "</p>"
        )
    for idx in row["references"]:
        b = blocks[idx - 1]
        h += f"<blockquote>[{idx}] {e(b['text'])}<br>{e(b['url'])}</blockquote>"
    h += (
        '<p class="sub">Version · '
        + e(row["version"])
        + " · Request · "
        + e(row.get("request_hash", "import"))
        + "</p></details>"
    )
    return h


def study_html(run):
    study = run["study"]
    config = study["config"]
    rows = study["observations"]
    ok = [r for r in rows if r["status"] == "observed"]
    measured = [r for r in ok if r["citations"] is not None]
    brand = [r for r in ok if "assessment" in r]
    conflicts = sum(r["assessment"]["status"] == "conflict" for r in brand)
    name = config["brands"][0]["name"]
    neutral_rows = [r for r in ok if r["kind"] == "category"]
    cards = [
        ("Answers", f"{len(ok)} / {len(rows)}"),
        (
            "Unprompted brand mentions",
            ratio(sum(name in r["mentions"] for r in neutral_rows), len(neutral_rows)),
        ),
        (
            "Possible conflicts",
            str(conflicts)
            if any(r["assessment"]["status"] in ("match", "conflict") for r in brand)
            else "—",
        ),
        (
            "Answers with citation data",
            ratio(len(measured), len(ok)) if measured else "—",
        ),
    ]
    metrics = "".join(
        f'<div class="stat"><strong>{value}</strong>{label}</div>'
        for label, value in cards
    )
    region = config["region"] if config["region"] != "unknown" else "unspecified"
    h = f"""<header id="business" class="hero"><div class="meta"><small>Business understanding · {e(config["panel"])}</small><small>{e(config["locale"])} · Region {e(region)}</small></div>
    <h1>How models describe {e(name)}</h1>
    <p>Sample size across all models and dates. Each measurement is shown separately.</p>
    <div class="stats">{metrics}</div></header><!--NAV-->"""
    if run.get("demo") or any(r["origin"] == "synthetic" for r in rows):
        h += '<p class="flag">Demo answers and sources are fictional.</p>'
    if any(r.get("assessment", {}).get("reviewer") == r["model"] for r in brand):
        h += "<p>Some answers were checked by the model, that generated them. Inspect the citations for independent verification.</p>"
    if conflicts:
        h += f'<p class="flag">Possible conflicts with the website · {conflicts}. Open highlighted answers and check citations.</p>'
    if not measured:
        h += "<p>No external citation data. URL in answers and supplied excerpt numbers count separately.</p>"
    if brand:
        h += '<div class="panel"><h3>Main claim verification per answer</h3><p class="sub">Review automatic assessments manually. One matching fact does not confirm the whole answer. Numbers reflect only the answers received.</p>'
        for g in study["groups"]:
            if g["kind"] != "brand":
                continue
            c = g["assessments"]
            bars = "".join(
                f'<i class="{k}" style="flex:{c.get(k, 0)}"></i>' for k in STATE
            )
            h += f"""<div class="row-study"><div><strong>{meta(g)}</strong><br>Received {g["answers"]}/{g["attempts"]}</div>
            <div><div class="distribution">{bars}</div>Matched {c.get("match", 0)} · Conflicts {c.get("conflict", 0)} · Unknown {c.get("unclear", 0)} · Unchecked {c.get("unreviewed", 0)}</div></div>"""
        h += "</div>"
    h += '<h2 id="rivals">Competitors and sources</h2><p>Each brand or domain counts once per answer. Mentions can be critical. Compare identical questions and modes.</p>'
    groups = study["groups"]
    neutral = [r for r in ok if r["kind"] == "category"]
    if neutral:
        h += '<div class="panel"><h3>Options listed by models</h3>'
        for i, q in enumerate(config["questions"]):
            hits = [r for r in neutral if r["question"] == q["question"]]
            if not hits:
                continue
            h += f'<p><a href="#q{i}">{e(q["question"])}</a></p>'
            for r in hits:
                h += f"<p><strong>{meta(r)} · {e(r['trial'])}</strong><br>{e(', '.join(r['mentions']) or 'No tracked brands')}</p>"
        h += '<p class="sub">If only competitors appear, open the answer and check selection criteria. Clarify on the website, who the product suits and what limits apply. Repeat the same question.</p></div>'
    for g in groups:
        if g["kind"] == "category":
            h += comparison(g)
    if not any(g["kind"] == "category" for g in groups):
        h += "<p>No neutral questions for mention comparison.</p>"
    if any(g["kind"] != "category" for g in groups):
        h += (
            "<details><summary>Separate group · branded questions and their sources</summary>"
            + "".join(comparison(g) for g in groups if g["kind"] != "category")
            + "</details>"
        )
    if study.get("trends"):
        h += "<h3>Comparable measurements</h3>"
        for d in study["trends"]:
            h += f'<div class="panel"><h3>{e(d["model"])} · {MODE[d["mode"]]} · {e(d["before"])} → {e(d["after"])}</h3><p>Identical questions and repetitions · {d["n"]} per measurement</p>'
            for item in d["brands"]:
                x, y = item["mentions"]
                h += f"<p>{e(item['name'])} · mentions {x} → {y}"
                if item["cited"] is not None:
                    x, y = item["cited"]
                    h += f" · citations {x} → {y}"
                h += "</p>"
            h += "</div>"
    h += '<h2 id="transcripts">Questions, answers and evidence</h2><div class="tools"><input placeholder="Search by question, answer, domain" aria-label="Search answers" id="find-response">'
    for name, label, vals in [
        ("model", "All models", {m: m for m in sorted({r["model"] for r in rows})}),
        ("mode", "All modes", MODE),
        ("result", "All assessments", STATE),
    ]:
        h += (
            f'<select id="by-{name}" aria-label="{label}"><option value="">{label}</option>'
            + "".join(
                f'<option value="{e(k)}">{e(v)}</option>' for k, v in vals.items()
            )
            + "</select>"
        )
    h += '</div><p id="found"></p>'
    for i, q in enumerate(config["questions"]):
        batch = [r for r in rows if r["question"] == q["question"]]
        h += (
            f'<div id="q{i}" class="panel transcript"><h3>' + e(q["question"]) + "</h3>"
        )
        if not batch:
            h += "<p>Question without observations.</p>"
        for r in batch:
            h += observation(r, run.get("context_blocks", []))
        h += "</div>"
    h += "<details><summary>Website sample, supplied for verification</summary>"
    for i, b in enumerate(run.get("context_blocks", []), 1):
        h += f"<p>[{i}] {e(b['text'])} · {e(b['url'])} · {e(b['path'])}</p>"
    return h + "</details>"


def study_md(run):
    study = run["study"]
    lines = ["## Business understanding and sources"]
    if any(r["origin"] == "synthetic" for r in study["observations"]):
        lines.append("Demo answers and sources are fictional.")
    for g in study["groups"]:
        lines.append("### " + meta(g) + " · " + KIND[g["kind"]])
        for b in g["comparisons"]:
            lines.append(
                f"- {e(b['name'])} · mentions {ratio(b['mentions'], g['answers'])} · citations {ratio(b['cited'], g['citation_denominator'])}"
            )
        for url, n in g["sources"].items():
            lines.append(f"- {e(url)} × {n}")
    for r in study["observations"]:
        a = r.get("assessment", {})
        lines.append("### " + e(r["question"]) + " · " + meta(r))
        lines.append(STATE.get(a.get("status"), r["status"]))
        lines.append("~~~text\n" + r.get("text", "—").replace("~", "∼") + "\n~~~")
        if r.get("citations") is not None:
            lines.append("Sources · " + e(", ".join(r["citations"]) or "none"))
        if a.get("reviewer"):
            lines.append("Reviewed by · " + e(a["reviewer"]))
        if a.get("page_quote"):
            lines.append(e(a["page_quote"]) + " · " + e(a["url"]))
    return lines
