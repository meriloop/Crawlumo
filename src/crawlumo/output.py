import json
from html import escape

from .dashboard import changes, intro, portrait, sections, shell, tasks
from .overview import GROUPS, LABELS
from .study_report import study_html, study_md


def quality_label(page):
    return {
        "unavailable": "Page unreadable",
        "html_only": "Source HTML only",
        "html_fallback": "Browser loading did not complete, checked source HTML",
        "partial_dom": "Partial browser snapshot",
        "observed_dom": "Browser snapshot captured",
    }.get(page.get("quality"), "No loading mode recorded")


def dump(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False, indent=2)


def esc(value):
    return escape(str(value if value is not None else "—"))


def details(title, obj):
    return (
        f"<details><summary>{esc(title)}</summary><pre>{esc(dump(obj))}</pre></details>"
    )


DEVICE_LABELS = {
    "mobile": "Phone",
    "tablet": "Tablet",
    "desktop": "Desktop",
    "viewport": "Viewport",
    "zoom": "Zoom",
    "horizontal_overflow": "Horizontal scrolling",
    "small_text": "Text size",
    "touch_targets": "Tap targets",
    "main_text": "Main text",
    "title": "Page title",
    "description": "Description",
    "heading": "Heading H1",
    "main": "Content",
    "noindex": "Indexing restriction",
    "review": "Review",
    "pass": "Passed",
    "na": "Not applicable",
    "unknown": "No data",
    "issues": "Issues found",
    "incomplete": "Incomplete measurement",
    "fail": "Issue",
}


def responsive_output(run, as_html):
    def label(k):
        return esc(DEVICE_LABELS.get(k, k))

    title = "Three-device audit"
    url = esc(run["url"])
    page = f'<header><small>Crawlumo · {esc(run["provider"])}</small><h1>{title}</h1><p>{url}</p></header><div class="profiles">'
    lines = ["# " + title, url, esc(run["provider"])]
    for key in ("mobile", "tablet", "desktop"):
        view = run["profiles"][key]
        size = " × ".join(map(esc, view["requested_viewport"]))
        heading = f"{label(key)} · {size}"
        if view.get("viewport") and list(view["viewport"]) != list(
            view["requested_viewport"]
        ):
            heading += " · actual " + " × ".join(map(esc, view["viewport"]))
        verdict = label(view["verdict"])
        page += f'<section class="tile"><h2>{heading}</h2><strong>{verdict}</strong>'
        lines += ["## " + heading, verdict]
        if view.get("reason") or view.get("blocked") or view.get("partial_reasons"):
            reason = esc(
                view.get("reason") or view.get("blocked") or view.get("partial_reasons")
            )
            page += f'<p class="sub">{reason}</p>'
            lines.append(reason)
        if view.get("coverage"):
            note = "Capture · " + esc(view["coverage"])
            if view.get("exclusions"):
                note += " · Excluded by policy: " + esc(", ".join(view["exclusions"]))
            if view.get("skipped"):
                note += " · Skipped: " + esc(", ".join(view["skipped"]))
            if key != "desktop" and view.get("mobile_viewport") is False:
                note += " · Touch and viewport size only"
            page += "<p class='sub'>" + note + "</p>"
            lines.append(note)
        if view.get("html_dom"):
            values = view["html_dom"]
            metric = "Controls HTML → DOM " + " → ".join(
                esc(values.get(src, {}).get("control_total")) for src in ("html", "dom")
            )
            if view.get("accessible_names") is not None:
                metric += " · Unnamed roles in sample " + str(
                    sum(x["unnamed"] for x in view["accessible_names"].values())
                )
            page += "<p>" + metric + "</p>"
            lines.append(metric)
        checks = (view.get("layout") or {}).get("checks", [])
        for group, rows in [
            ("Layout", checks),
            (
                "Compared with desktop",
                [x for x in run["comparisons"] if x["profile"] == key],
            ),
        ]:
            if not rows:
                continue
            page += f"<h3>{group}</h3>"
            lines.append("### " + group)
            for x in rows:
                name = label(x["rule"]) + " · " + label(x["status"])
                for metric in ("below_24px", "below_12px"):
                    if x["status"] == "review" and metric in x["evidence"]:
                        name += (
                            " · "
                            + esc(x["evidence"][metric])
                            + " of "
                            + esc(x["evidence"]["checked"])
                        )
                advice = esc(x.get("advice") or "")
                evidence = esc(dump(x["evidence"]))
                page += (
                    f"<details><summary>{name}</summary><pre>{evidence}</pre></details>"
                )
                if advice:
                    page += f'<p class="sub">{advice}</p>'
                lines.append(f"- {name} {advice}")
        page += "</section>"
    note = "Navigation and dynamic sections can change text across devices. Check important details manually. This report does not measure rankings."
    if as_html:
        return shell(
            page + "</div><p>" + note + "</p>",
            '<button id="print">Print / PDF</button>',
        )
    return "\n\n".join(
        lines
        + [
            note,
            "~~~json",
            dump(run).replace("<", r"\u003c").replace("~", r"\u007e"),
            "~~~",
        ]
    )


def markdown(run):
    if run.get("kind") == "responsive":
        return responsive_output(run, False)
    if "search" in run:
        from .search_ui import md

        return md(run["search"])
    lines = [
        "# Crawlumo 0.2 · " + ("Synthetic demo" if run.get("demo") else "Local audit"),
        "Read-only. No ranking or checkout prediction.",
    ]
    if run.get("execution"):
        from .web_audit import summary

        lines.append(summary(run))
    if run.get("study"):
        lines += study_md(run)
    lines += ["## Priorities"] + [
        f"- {esc(item['title'])} ({len(item['urls'])} {'URL' if len(item['urls']) == 1 else 'URLs'}) — {esc(item['recommendation']['proposal'])}"
        for item in run["priorities"]
    ]
    lines += ["## Questions"] + [
        f"- {esc(q['question'])} — {esc(q['status'])}" for q in run["questions"]
    ]
    lines += ["## Answer observations"] + [
        f"- {esc(x['date'])} / {esc(x['model'])} / {esc(x['question'])} — {x['mentions']} {'mention' if x['mentions'] == 1 else 'mentions'}, {x['answers']} {'answer' if x['answers'] == 1 else 'answers'}"
        for x in run.get("answers", [])
    ]
    lines += ["## Before and after"] + [
        f"- {esc(x['rule'])} · {esc(x['before'])} → {esc(x['after'])}"
        for x in run.get("changes", [])
    ]
    for p in run["pages"]:
        lines.append("## " + esc(p["requested_url"]))
        lines.append(quality_label(p))
        if p.get("browser"):
            lines.append(
                esc(p["browser"].get("engine", "chromium"))
                + " · "
                + esc(p["browser"]["mode"])
                + " · "
                + esc(
                    p["browser"].get("coverage")
                    or ("incomplete" if p["incomplete"] else "observed")
                )
            )
        for r in p["checks"]:
            lines.append(
                "- **"
                + esc(r["status"])
                + "** · "
                + esc(LABELS.get(r["rule_id"], r["rule_id"]))
                + " · "
                + esc(r["severity"])
            )
    lines += [
        "## Evidence and recommendations",
        "~~~json",
        dump(run).replace("<", r"\u003c").replace("~", r"\u007e"),
        "~~~",
    ]
    return "\n\n".join(lines)


def card(p):
    h = f"<article><small>{esc(p['type'])} / {esc(p['locale'])} · {'DOM · ' + esc(p['dom'].replace('_', ' '))}</small><h2>{esc(p['requested_url'])}</h2>"
    h += "<p>" + quality_label(p) + "</p>"
    if p.get("browser"):
        from .browser_evidence import describe

        h += "<p>" + esc(describe(p)) + "</p>"
        h += details("Browser evidence", p["browser"])
    if p.get("observations"):
        view = list(p["observations"].values())[-1]
        h += (
            "<h3>"
            + esc(p["title"])
            + "</h3><p>"
            + esc(view["excerpt"])
            + '</p><p class="sub">Markup types · '
            + esc(", ".join(view["types"]) or "not detected")
            + "</p>"
        )
    if p.get("order"):
        h += "<p>Order evidence · " + esc(p["order"]["mode"]) + " / cart untested</p>"
    if p["error"]:
        h += '<b class="fail">' + esc(p["error"]) + "</b>"
    failed = {r["rule_id"] for r in p["checks"] if r["status"] == "fail"}
    if failed:
        h += '<p class="flag">Review · ' + esc(" / ".join(sorted(failed))) + "</p>"
    if p.get("facts"):
        h += "<table><thead><tr><th>Observation</th><th>Price</th><th>Currency</th><th>Stock</th></tr></thead><tbody>"
        for src, f in p["facts"].items():
            h += (
                "<tr><th>"
                + esc(
                    {
                        "html": "HTML",
                        "dom": "DOM",
                        "jsonld": "JSON-LD",
                        "catalog": "Catalog",
                    }.get(src, src)
                )
                + "</th>"
                + "".join(
                    ('<td class="flag">' if k in failed else "<td>")
                    + esc(f.get(k))
                    + "</td>"
                    for k in ("price", "currency", "stock")
                )
                + "</tr>"
            )
        h += "</tbody></table>"
    if p.get("unmatched_offer"):
        other = p["unmatched_offer"]
        h += (
            '<p class="sub">Separate offer JSON-LD · '
            + esc(other["reason"])
            + ". No match · "
            + esc(
                " / ".join(
                    str(other[k]) for k in ("price", "currency", "stock") if k in other
                )
            )
            + "</p>"
        )
    if p.get("context"):
        h += details("Market, tax and unit", p["context"])
    if p.get("draft"):
        draft = p["draft"]
        h += (
            '<div class="proposal"><small>REVIEW ONLY / '
            + esc(draft["sku"])
            + " · "
            + esc(draft["revision"])
            + "</small>"
        )
        for change in draft["changes"]:
            h += (
                "<p>"
                + esc(change["field"])
                + " &nbsp; "
                + esc(change["before"])
                + " → <strong>"
                + esc(change["after"])
                + "</strong></p>"
            )
        h += details("Proposed fields · no write", draft) + "</div>"
    h += (
        '<details class="rules" '
        + ("open" if p.get("facts") else "")
        + "><summary>All page checks · "
        + str(len(p["checks"]))
        + '</summary><div class="profiles">'
    )
    for scope, v in p["profiles"].items():
        c = v["counts"]
        value = "—" if v["compliance"] is None else str(v["compliance"]) + "%"
        coverage = "—" if v["coverage"] is None else f"{v['coverage']:g}%"
        h += f"<section><strong>{esc(GROUPS.get(scope, scope))}</strong><br>Compliance {value} · Coverage {coverage}<br>{c['pass']} pass / {c['fail']} fail / {c['unknown']} unknown</section>"
    h += "</div>"
    for r in sorted(
        p["checks"], key=lambda r: ["fail", "unknown", "pass", "na"].index(r["status"])
    ):
        s = r["status"]
        h += f'<details data-status="{s}"><summary><b class="{s}">{s}</b> {esc(LABELS.get(r["rule_id"], r["rule_id"]))} · {esc(r["severity"])}</summary>'
        for ev in r["evidence"]:
            h += f"<p>{esc(ev['source'])} · {esc(ev['path'])} → <strong>{esc(ev['value'])}</strong></p>"
        if r["recommendation"]:
            for k, v in r["recommendation"].items():
                h += "<p><strong>" + esc(k) + "</strong> " + esc(v) + "</p>"
        h += "</details>"
    return (
        h
        + "</details>"
        + details("Full page data · headings, rules, evidence", p)
        + "</article>"
    )


def html(run):
    if run.get("kind") == "responsive":
        return responsive_output(run, True)
    if "search" in run:
        from .search_ui import render

        return render(run["search"])
    h = intro(run)
    if run.get("study_skipped"):
        h += '<p class="flag">Could not read the page. Answer comparison skipped.</p>'
    if run.get("study"):
        h = h.replace(
            '<a href="#answers">AI answers</a>',
            '<a href="#business">Business understanding</a><a href="#rivals">Competitors</a><a href="#transcripts">Answers</a>',
        )
        header, nav = h.split("<nav>", 1)
        h = (
            study_html(run).replace("<!--NAV-->", "<nav>" + nav, 1)
            + "<h2>Technical audit</h2>"
            + header
        )

    if run.get("execution"):
        from .web_audit import summary

        h += summary(run, html=True)
    h += changes(run) + tasks(run) + portrait(run) + sections(run)
    h += '<h2 id="pages">Audited pages</h2>'
    h += details(
        "Sample, templates and gaps",
        {
            k: run[k]
            for k in ("summary", "sample", "sample_version", "rules_version", "skipped")
        },
    )
    h += '<div class="tools"><input id="query" placeholder="Page URL or language" aria-label="URL or language"><select id="status" aria-label="Status"><option value="">All checks</option><option>fail</option><option>unknown</option><option>pass</option><option>na</option></select></div>'
    h += "".join(card(p) for p in run["pages"])
    tools = '<div class="tools">' + '<button id="print">Print / PDF</button></div>'
    return shell(h, tools)
