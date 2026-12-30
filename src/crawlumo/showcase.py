"""Deterministic offline audit of a fictional scheduling service."""

import json

from .answers import panel
from .scan import compare, site

BASE = "https://quiettime.example"
TOPICS = [
    dict(question="Who is the service for?", terms=["scheduling", "studios"]),
    dict(question="Can I reschedule a class?", terms=["reschedule", "class", "hours"]),
    dict(question="How do I export the schedule?", terms=["export", "CSV"]),
    dict(
        question="Where are backups stored?",
        terms=["backup", "copies", "stored"],
    ),
]


def records(fixed):
    pages = {
        BASE + "/robots.txt": dict(
            status=200,
            text="User-agent: OAI-SearchBot\n"
            + ("Allow: /" if fixed else "Disallow: /guide"),
        )
    }
    titles = {
        "/": "Quiet Time · scheduling for studios",
        "/guide": "How to reschedule a class",
        "/help": "Export and support",
        "/about": "About the team",
    }
    for path, title in titles.items():
        url = BASE + path
        data = {
            "@type": "Organization",
            "name": "Quiet Time" if fixed or path != "/about" else "Former Office",
        }
        body = {
            "/": '<p>Quiet Time — scheduling for small dance and yoga studios.</p><form action="/help"><input name="q" '
            + ('aria-label="Search help"' if fixed else "")
            + "><button>Search</button></form>",
            "/guide": "<p>An administrator can reschedule a class at least two hours before it starts.</p>",
            "/help": "<p>Open the calendar and select the Export to CSV option.</p>"
            if fixed
            else "<p>Open the calendar menu.</p>",
            "/about": "<p>The Quiet Time team has developed the service since 2024.</p>",
        }[path]
        graph = [data]
        if path == "/":
            graph.append({"@type": "SoftwareApplication", "name": "Quiet Time"})
        if path == "/guide":
            graph.append({"@type": "Article", "headline": title, "author": data})
            if fixed:
                body += '<time datetime="2026-11-12">12 November</time>'
        if path == "/help":
            graph.append({"@type": "FAQPage"})
        meta = (
            '<meta name="description" content="' + title + '">'
            if fixed or path != "/help"
            else ""
        )
        if not fixed and path == "/help":
            meta += '<meta name="robots" content="noindex">'
        nav = "".join(f'<a href="{key}">{name}</a>' for key, name in titles.items())
        page_title = title if fixed or path != "/help" else titles["/guide"]
        markup = json.dumps(
            {"@context": "https://schema.org", "@graph": graph}, ensure_ascii=False
        )
        pages[url] = dict(
            status=200,
            text=f"""<html lang="en"><head><title>{page_title}</title>{meta}
    <link rel="canonical" href="{url}"><script type="application/ld+json">{markup}</script></head>
    <body><header>Quiet Time</header><nav>{nav}</nav><main><h1>{title}</h1>{body}</main></body></html>""",
        )
    return pages


def showcase(after=False):
    def run(fixed):
        data = records(fixed)
        return site([BASE + "/"], get=data.__getitem__, discover=True, topics=TOPICS)

    result = run(after)
    result["demo"] = True
    result["answers"] = panel(
        [
            dict(
                panel="studio-v1",
                question=TOPICS[1]["question"],
                model="Synthetic example",
                locale="en",
                region="unknown",
                date=d,
                trial=t,
                status=s,
                mentioned=m,
                sources=links,
            )
            for d, t, s, m, links in [
                ("2026-11-01", "1", "observed", False, []),
                ("2026-11-12", "1", "observed", True, [BASE + "/guide"]),
                ("2026-11-12", "2", "unavailable", False, []),
            ]
        ]
    )
    if after:
        old = run(False)
        result["changes"] = compare(result, old)
    return result
