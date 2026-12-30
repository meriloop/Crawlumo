import base64
import hashlib
from html import escape
from pathlib import Path
from urllib.parse import urlsplit

from .overview import BOTS, GROUPS, LABELS


def e(value):
    return escape(str(value if value is not None else "—"))


def shell(body, tools=""):
    layout = Path(__file__).with_name("layout.html").read_text(encoding="utf8")
    script = layout.split("<script>", 1)[1].split("</script>", 1)[0]
    digest = base64.b64encode(hashlib.sha256(script.encode()).digest()).decode()
    layout = layout.replace(
        "script-src 'unsafe-inline'", f"script-src 'sha256-{digest}'"
    )
    return layout.replace("<!--TOOLS-->", tools).replace("<!--BODY-->", body)


def tile(name, v):
    c = v["counts"]
    known = c["pass"] + c["fail"]
    total = known + c["unknown"]
    if not total:
        return ""
    value = f"{v['compliance']:g}%" if v["compliance"] is not None else "—"
    bars = "".join(
        f'<i style="flex:{int(c[s])}"></i>' for s in ("pass", "fail", "unknown")
    )
    return f"""<section class="tile"><h3>{e(GROUPS.get(name, name))}</h3>
 <div class="bar">{bars}</div><div class="line"><span class="value">{value}</span><span class="sub">{c["pass"]} of {known}</span></div>
 <div class="sub">Coverage {known}/{total}</div><div class="sub">Failed {c["fail"]} · Unknown {c["unknown"]}</div></section>"""


def waves():
    paths = "".join(
        f'<path d="M-30 {140 + i * 3} C140 {250 - i * 6} 156 {-122 + i * 10} 306 {78 + i * 3} S492 {212 - i * 9} 665 {14 + i * 3}"/>'
        for i in range(32)
    )
    return (
        '<svg class="weave" viewBox="0 0 620 245" preserveAspectRatio="none" aria-hidden="true">'
        '<defs><linearGradient id="wave"><stop stop-color="#9b662f"/>'
        '<stop offset=".55" stop-color="#b77537"/><stop offset="1" stop-color="#734226"/></linearGradient></defs>'
        '<g fill="none" stroke="url(#wave)" stroke-width="1.1" opacity=".52">'
        + paths
        + "</g></svg>"
    )


def intro(run):
    s = run["summary"]
    pages = run["pages"]
    domain = urlsplit(pages[0]["requested_url"]).hostname
    mode = (
        "Demo · fictional data"
        if run.get("demo")
        else "Local snapshot"
        if run.get("input") == "local snapshot"
        else "Local website audit"
        if run.get("input") == "loopback"
        else "Website audit"
    )
    n = sum(x["status"] == "fail" for x in run["priorities"])
    issue = s["blocked_pages"] or s["incomplete"]
    lead = (
        "Incomplete audit. Review missing evidence before interpreting the results."
        if s["incomplete"] or run["skipped"]
        else "Check the access and indexing rules on the flagged pages first."
        if s["blocked_pages"]
        else "Content or structure needs attention."
        if n
        else "No clear issues found in this sample. Review unknown results."
    )
    data = [
        ("Pages read", f"{s['read']} / {s['selected']}", "good"),
        ("Pages with blockers", s["blocked_pages"], "danger" if issue else "good"),
        (
            "Failed checks",
            sum(r["status"] == "fail" for page in pages for r in page["checks"]),
            "",
        ),
        ("Rules to review", len(run["priorities"]) - n, ""),
    ]
    counts = s.get("browser_coverage", {})
    if counts:
        lead += (
            " Browser captures · "
            + ", ".join(
                f"{key.replace('_', ' ')} {value}" for key, value in counts.items()
            )
            + "."
        )
        if counts.get("scoped"):
            lead += " Scoped captures exclude selected requests. Review the browser evidence."
    cards = "".join(
        f'<div class="stat"><strong>{e(v)}</strong>{k}</div>'
        if not cls
        else f'<div class="stat {cls}"><strong>{e(v)}</strong>{k}</div>'
        for k, v, cls in data
    )
    return f"""<header class="hero">{waves()}<div class="meta"><small>{mode} &nbsp; / &nbsp; AI search and agents</small><small>{e(run["run_at"][:16].replace("T", " "))} UTC</small></div>
 <h1>{e(domain)}</h1><p>{e(lead)}</p><div class="stats">{cards}</div></header>
 <nav><a href="#todo">Recommended fixes</a><a href="#access">Access</a><a href="#topics">Questions</a><a href="#answers">AI answers</a><a href="#pages">Pages</a></nav>"""


def tasks(run):
    h = '<h2 id="todo">What to fix first</h2><div class="panel">'
    if not run["priorities"]:
        h += "No open issues."
    for i, t in enumerate(run["priorities"]):
        rank = ["First priority", "Fix", "Review"][t["rank"]]
        rec = t["recommendation"]
        msg = rec["proposal"]
        if t["scope"] in BOTS and t["status"] == "fail":
            msg = (
                "Confirm that the owner intends to restrict this path for this crawler. Keep intentional restrictions."
                if t["rule_id"].endswith(".crawl")
                else "Check the meta tag robots and headers X-Robots-Tag. Only change restrictions on pages meant for publication."
            )
        h += f"""<details class="task" {"open" if i == 0 else ""}><summary><b class="{e(t["status"])}">{rank}</b> {e(t["title"])} <small>URL · {len(t["urls"])}</small></summary>
    <p>{e(msg)}</p><div class="proof"><strong>{e(t["urls"][0])}</strong>"""
        for ev in t["evidence"][:5]:
            if t["rule_id"] in ("action.labels", "links.labels") and isinstance(
                ev["value"], list
            ):
                for item in ev["value"]:
                    h += f"<div>{e(ev['source'])} · {e(item.get('path'))} · {e(item.get('url') or item.get('type') or item.get('tag'))} · {e(item.get('label') or 'unlabelled')}</div>"
                continue
            h += f"<div>{e(ev['source'])} · {e(ev['path'])} → {e(ev['value'])}</div>"
        h += (
            '</div><p class="muted">'
            + e(rec["owner"])
            + " · "
            + e(rec["verify"])
            + "</p>"
        )
        if len(t["urls"]) > 1:
            h += (
                "<details><summary>All URLs</summary>"
                + "<br>".join(map(e, t["urls"]))
                + "</details>"
            )
        h += "</details>"
    return h + "</div>"


def sections(run):
    profiles = run["profiles"]
    h = '<h2>How the site shares information</h2><div class="pills"><span>Passed</span><span>Failed</span><span>No data</span></div>'
    for bots in (False, True):
        if bots:
            h += '<h2 id="access">Search engine access</h2><p class="sub">Local rules were checked for each path. Google and Bing also account for indexing and snippet restrictions. Actual crawler visits are unknown.</p>'
        h += (
            '<div class="grid">'
            + "".join(tile(k, v) for k, v in profiles.items() if (k in BOTS) == bots)
            + "</div>"
        )
        if not bots:
            h += '<p class="sub">Percentages show the share of passed checks among known results. Scores are hidden for coverage below 80% or incomplete loads. One rule can apply to several pages.</p>'
    h += '<h2 id="topics">What visitors can find</h2><div class="panel">'
    for item in run["detected_questions"]:
        h += (
            "<details><summary>On-page question · "
            + e(item["question"])
            + "</summary><blockquote>"
            + e(item["excerpt"] or "No nearby answer identified")
            + "</blockquote>"
            + e(item["url"])
            + "</details>"
        )
    if not run["questions"]:
        h += "<p>No questions supplied. Provide --questions with visitor questions and keywords.</p>"
    else:
        h += '<p class="sub">All specified words must occur in one text block. Review matches for meaning and accuracy.</p>'
    for q in run["questions"]:
        h += (
            "<details><summary>"
            + (
                '<b class="pass">Excerpt found</b>'
                if q["matches"]
                else '<b class="unknown">Not found</b>'
            )
            + e(q["question"])
            + "</summary><p>"
            + e(" · ".join(q["terms"]))
            + "</p>"
        )
        if not q["matches"]:
            h += "<p>Try other wording and pages outside the sample. If the answer is missing, add verified terms.</p>"
        for m in q["matches"]:
            h += f"<blockquote>{e(m['excerpt'])}<br><small>{e(m['source'])} · {e(m['path'])}</small><br>{e(m['url'])}</blockquote>"
        h += "</details>"
    if run.get("study"):
        return h + "</div>"
    h += '</div><h2 id="answers">AI answer observations</h2><p class="sub">Separate sample. Failed attempts are excluded from percentages. A citation alone does not establish support for a claim.</p>'
    if not run.get("answers"):
        return (
            h
            + '<div class="panel">No observations. Import authorized data using --answers. No models were queried.</div>'
        )
    h += '<div class="tools"><input id="filter" aria-label="Search answers" placeholder="Question, model, date or source"></div>'
    for b in run["answers"]:
        n = b["answers"]
        label = (
            f"Mentions {b['mentions']}/{n} · Answers with links {b['cited']}/{n}"
            if n
            else "No answers"
        )
        h += f'<div class="answer"><small>{e(b["date"])} · {e(b["model"])} / {e(b["locale"])} / {e(b["region"])} · {e(b["panel"])}</small><h3>{e(b["question"])}</h3>{label} · Received {n}/{b["attempts"]}'
        for url, count in b["sources"].items():
            h += f'<p class="muted">{e(url)} × {count}</p>'
        h += "</div>"
    return h


def changes(run):
    if "changes" not in run:
        return ""
    h = '<h2>Before and after</h2><div class="panel">'
    if "comparison" in run:
        c = run["comparison"]
        h += f"<p>Matched pages · {len(c['matched'])} of {len(run['pages'])}. Outside this sample · {len(c['removed'])}.</p>"
        for url in c["unmatched"]:
            h += "<p>New page or different context · " + e(url) + "</p>"
    if not run["changes"]:
        h += "No comparable status changes."
    for r in run["changes"]:
        h += f"<details><summary><b>{e(r['before'])} → {e(r['after'])}</b> {e(LABELS.get(r['rule'], r['rule']))} · {e(r['url'])}</summary>"
        for name, key in (
            ("Before", "previous_evidence"),
            ("After", "current_evidence"),
        ):
            h += "<p>" + name + " · " + e([x["value"] for x in r[key]]) + "</p>"
        h += "</details>"
    for q in run.get("topic_changes", []):
        h += f"<p>{e(q['question'])} · {e(q['before'])} → {e(q['after'])}</p>"
    return h + "</div>"


def portrait(run):
    def values(key):
        return list(
            dict.fromkeys(
                x["name"]
                for v in views
                for x in v[key]
                if x["name"] in v["visible_names"]
            )
        )

    views = [
        list(p["observations"].values())[-1]
        for p in run["pages"]
        if p.get("observations")
    ]
    if not views:
        return ""
    rows = [
        (
            "Name in metadata",
            list(dict.fromkeys(name for v in views for name in v["site_names"])),
        ),
        ("Organizations in markup and text", values("org")),
        ("Services and applications", values("services")),
        (
            "Page actions",
            list(
                dict.fromkeys(
                    c["label"] for v in views for c in v["controls"] if c["label"]
                )
            ),
        ),
    ]
    h = '<h2>Visible site content</h2><div class="panel">'
    for label, entries in rows:
        h += (
            "<p><strong>"
            + label
            + "</strong> &nbsp; "
            + e(" · ".join(entries[:8]) or "Unconfirmed")
            + "</p>"
        )
    h += '<p class="sub">Site and organization names may differ. Field and button labels do not establish successful completion. No forms were submitted.</p>'
    for p in run["pages"]:
        if not p.get("observations"):
            continue
        view = list(p["observations"].values())[-1]
        h += (
            "<details><summary>"
            + e(p["title"] or p["final_url"])
            + "</summary><p>"
            + e(p["final_url"])
            + "</p><blockquote>"
            + e(view["excerpt"])
            + "</blockquote>"
        )
        h += (
            "<p>Markup · "
            + e(", ".join(view["types"]) or "not detected")
            + "</p></details>"
        )
    return h + "</div>"
