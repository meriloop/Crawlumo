from urllib.parse import urlsplit

from .dashboard import e, shell


def links(urls):
    if urls is None:
        return "No data"
    return (
        " · ".join(
            f'<a href="{e(url)}" target="_blank" rel="noopener noreferrer">{e(urlsplit(url).hostname + urlsplit(url).path.rstrip("/"))}</a>'
            for url in urls
        )
        or "None"
    )


def label(r):
    return {
        "web": "Web app · manual capture",
        "api": "Export API",
        "local": "Local · search results",
    }[r["kind"]]


def render(s):
    rows = s["rows"]
    web = [
        r
        for r in rows
        if r["kind"] == "web" and r["status"] == "observed" and r["signal"]
    ]
    target = s["brands"][0]["name"]
    counts = [
        ("Web answers with search evidence", len(web)),
        ("Explicit recommendations", sum(len(r["recommendations"]) for r in web)),
        (
            "Distinct citation domains",
            len({u for r in web for u in r["cited_domains"] or []})
            if s["measured"]
            else "—",
        ),
        (
            "Recommendations with footnotes",
            sum(bool(x["refs"]) for r in web for x in r["recommendations"]),
        ),
    ]
    cards = "".join(
        f'<div class="stat"><strong>{v}</strong>{k}</div>' for k, v in counts
    )
    h = f"""<header class="hero"><div class="meta"><small>Search and recommendations · {e(s["date"])}</small><small>{e(target)}</small></div><h1>Who does AI recommend</h1><p>{e(s["question"])}</p><div class="stats">{cards}</div></header>"""
    if s["synthetic"]:
        h += '<p class="flag">Fictional example. These results are illustrative.</p>'
    if s["kind"] == "prompted":
        h += '<p class="flag">Brand named in question. Prompted choice.</p>'
    h += '<h2>Answer comparison</h2><div class="panel"><table class="rivals"><tr><th>Service</th><th>Explicit recommendation</th><th>Citation domains</th></tr>'
    for i, r in enumerate(rows):
        if r["status"] == "unavailable":
            names = "No answer"
            domains = "—"
        else:
            names = (
                ", ".join(dict.fromkeys(x["brand"] for x in r["recommendations"]))
                or "Review manually"
            )
            domains = (
                "No data"
                if r["cited_domains"] is None
                else ", ".join(r["cited_domains"]) or "None"
            )
        h += f'<tr><th><a href="#r{i}">{e(r["provider"])}</a><br><span class="sub">{e("Model unspecified" if r["model"] == "unknown" else r["model"])}</span></th><td>{e(names)}</td><td>{e(domains)}</td></tr>'
    h += '</table><p class="sub">Listing order does not indicate rank. External answers imported. Source provenance and content have not been independently verified.</p></div>'
    if web:
        h += '<h2>How often brands are selected</h2><div class="panel"><table class="rivals"><tr><th>Brand</th><th>Mentioned</th><th>Explicit choice</th><th>Domain citation</th></tr>'
        for t in s["totals"]:
            cites = f"{t['citations']}/{s['measured']}" if s["measured"] else "—"
            h += f"<tr><th>{e(t['name'])}</th><td>{t['mentions']}/{len(web)}</td><td>{t['recommendations']}/{len(web)}</td><td>{cites}</td></tr>"
        h += '</table><p class="sub">Only web app answers with search evidence. Each brand counts once per answer. Citation counts require a known source list. Zero means, the rule found no evidence.</p></div>'
        gaps = [t for t in s["totals"] if t["without_own_source"]]
        if gaps:
            h += '<div class="panel"><h3>Recommended, without citing the brand domain</h3>'
            for t in gaps:
                providers = ", ".join(
                    row["provider"] for row in t["without_own_source"]
                )
                h += f"<p><strong>{e(t['name'])}</strong> · {e(providers)}</p>"
            h += '<p class="sub">Open the footnote and check, what supports the conclusion. If the review contains outdated terms, check the official page first.</p></div>'
        h += '<h2>Reasons stated in web answers</h2><div class="grid">'
        for name in dict.fromkeys(
            x["brand"] for r in web for x in r["recommendations"]
        ):
            h += f'<section class="tile"><h3>{e(name)}</h3>'
            for r in web:
                for x in r["recommendations"]:
                    if x["brand"] == name:
                        h += f"<p><strong>{e(r['provider'])}</strong><br>{e(' · '.join(x['factors']) or 'See. quote')}</p>"
                        if x["caveat"]:
                            h += f'<p class="flag">Qualification · {e(x["caveat"])}</p>'
            h += "</section>"
        h += '</div><p class="sub">Topics reflect wording in explanations and may include caveats. Exact wording follows. Internal ranking criteria are unknown.</p>'
    h += '<h2>Evidence by service</h2><div class="tools"><input id="search-proof" placeholder="Service, brand, reason or domain" aria-label="Filter evidence"></div>'
    for i, r in enumerate(rows):
        h += f'<section class="panel proof" id="r{i}"><small>{label(r)} · {e("Model unspecified" if r["model"] == "unknown" else r["model"])} · {e(r["trial"])}</small><h2>{e(r["provider"])}</h2>'
        if r["status"] == "unavailable":
            h += f"<p>{e(r['reason'])}</p></section>"
            continue
        h += "<p>" + e(r["signal"] or "Search unconfirmed") + "</p>"
        for x in r["recommendations"]:
            h += f"<h3>{e(x['brand'])}</h3><blockquote>{e(x['quote'])}</blockquote>"
            if x["refs"]:
                h += (
                    (
                        "<p>Supplied excerpts · "
                        if r["kind"] == "local"
                        else "<p>Citations for this phrase · "
                    )
                    + links(x["refs"])
                    + "</p>"
                )
            else:
                h += '<p class="sub">No source tied directly to this phrase.</p>'
            for snippet in x["snippets"]:
                h += f'<p class="sub">[{snippet["number"]}] {e(snippet["text"])}</p>'
            if x["invalid_refs"]:
                h += '<p class="flag">Source number outside the list.</p>'
        if not r["recommendations"]:
            h += "<p>No explicit recommendation in the supported format. Read the answer.</p>"
        h += (
            "<p>Tracked brand mentions · "
            + e(", ".join(r["mentions"]) or "none")
            + "</p>"
        )
        if r["kind"] != "local":
            h += (
                "<p><strong>Service citations</strong> · "
                + links(r["citations"])
                + "</p>"
            )
        if r["hyperlinks"]:
            h += "<p>Links in names · " + links(r["hyperlinks"]) + "</p>"
        if r["written"]:
            h += "<p>URL in the answer · " + links(r["written"]) + "</p>"
        if r["text_only"]:
            h += (
                "<p>Present in the text, missing from citations · "
                + links(r["text_only"])
                + "</p>"
            )
        if r["results"]:
            h += (
                "<details><summary>All supplied pages · "
                + str(len(r["results"]))
                + "</summary>"
                + links(r["results"])
                + "</details>"
            )
        h += (
            '<details><summary>Full answer</summary><div class="verbatim">'
            + e(r["text"])
            + "</div></details></section>"
        )
    tools = '<div class="tools">' + '<button id="print">Print / PDF</button></div>'
    return shell(h, tools)


def md(s):
    lines = [
        "# Crawlumo · Search answers",
        "Fictional example" if s["synthetic"] else s["date"],
        s["question"],
    ]
    for r in s["rows"]:
        lines += [
            "## " + r["provider"],
            label(r),
            r["model"],
            r.get("signal") or r.get("reason", "Search unconfirmed"),
        ]
        for x in r.get("recommendations", []):
            lines += [x["quote"], *x["refs"]]
        if r.get("citations") is not None:
            lines += ["Citations", *r["citations"]]
        if r.get("written"):
            lines += ["URL in the answer", *r["written"]]
        if r.get("hyperlinks"):
            lines += ["Links in names", *r["hyperlinks"]]
        lines.append(r.get("text", ""))
    return "\n\n".join(
        x
        if x.startswith(("# Crawlumo", "## "))
        and x
        in [
            "# Crawlumo · Search answers",
            *["## " + r["provider"] for r in s["rows"]],
        ]
        else "~~~text\n" + x.replace("~", "∼") + "\n~~~"
        for x in lines
    )
