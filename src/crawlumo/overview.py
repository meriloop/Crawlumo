"""Aggregate comparable checks and locate owner-specified facts in page excerpts."""

import re
from collections import Counter, defaultdict

from .contract import check, digest, evidence, finish, summarize

TITLE_FIX = "Write a distinct HTML title matching each page topic and language. Repeat the site audit and verify site.title passes."
BOTS = ("Googlebot", "Bingbot", "OAI-SearchBot", "Claude-SearchBot", "PerplexityBot")
GROUPS = {
    "delivery": "Loading",
    "structure": "Text structure",
    "identity": "Company and services",
    "sources": "Sources",
    "navigation": "Navigation",
    "actions": "Actions",
    "markup": "Markup",
    "transport": "Data access",
    "order": "Ordering",
    "product": "Products",
}
LABELS = {
    "product.match": "Catalog match",
    "local.city": "City in address and text",
    "local.hours": "Opening hours markup",
    "app.version": "App version",
    "docs.example": "Documentation examples",
    "faq.visible": "Questions in markup and page content",
    "faq.answer": "Text following a question",
    "api.link": "Documentation link API",
    "http.secure": "Secure URL",
    "html.body": "Text without JavaScript",
    "dom.body": "Rendered text",
    "dom.identity": "Heading and URL consistency",
    "horizontal_overflow": "Horizontal overflow",
    "page.title": "Page title",
    "page.heading": "Main heading",
    "page.lang": "Document language",
    "page.summary": "Page description",
    "page.landmark": "Main region",
    "source.canonical": "Canonical URL",
    "source.author": "Author or editorial team",
    "source.date": "Publication date",
    "source.links": "External links",
    "schema.parse": "Markup syntax",
    "identity.organization": "Organization name",
    "identity.service": "Service name",
    "links.internal": "Paths to other pages",
    "links.labels": "Link labels",
    "action.labels": "Control labels",
    "action.forms": "Form action and method",
    "action.declared": "Declared actions",
    "site.title": "Duplicate title",
    "site.entry": "Path from entry page",
    "site.broken": "Links to unavailable pages",
    "site.canonical": "Canonical availability",
    "read": "Page could not be read",
    "browser.capture": "Browser loading restrictions",
    "replay": "Rendering error",
}
for bot in BOTS:
    LABELS[bot + ".crawl"] = bot + " · crawling"
for key, label in (("google", "Google"), ("bing", "Bing")):
    LABELS[key + ".index"] = label + " · indexing"
    LABELS[key + ".snippet"] = label + " · snippets"


def questions(pages, entries):
    if not isinstance(entries, list) or len(entries) > 100:
        raise ValueError()
    results = []
    for entry in entries:
        title = entry["question"]
        terms = entry["terms"]
        if (
            not isinstance(title, str)
            or not title.strip()
            or not isinstance(terms, list)
            or not 1 <= len(terms) <= 12
            or not all(isinstance(t, str) and 0 < len(t.strip()) <= 100 for t in terms)
        ):
            raise ValueError()
        hits = []
        for p in pages:
            if p["incomplete"] or (
                entry.get("locale") and p["locale"] != entry["locale"]
            ):
                continue
            for i, (tag, txt) in enumerate(p.get("_chunks", [])):
                if tag.startswith("h") or tag == "summary":
                    continue
                if all(
                    re.search(
                        (
                            r"(?<!\w)"
                            if re.match(r"[a-zA-Z0-9\u0410-\u042f\u0430-\u044f]", t)
                            else ""
                        )
                        + re.escape(t.strip())
                        + (
                            r"(?!\w)"
                            if re.search(r"[a-zA-Z0-9\u0410-\u042f\u0430-\u044f]$", t)
                            else ""
                        ),
                        txt,
                        re.I,
                    )
                    for t in terms
                ):
                    hits.append(
                        dict(
                            url=p["final_url"],
                            source="dom" if p["dom"] == "observed" else "html",
                            path=f"block[{i}]/{tag}",
                            excerpt=txt,
                        )
                    )
                    break
        results.append(
            dict(
                question=title,
                terms=terms,
                locale=entry.get("locale"),
                matches=hits,
                status="candidate" if hits else "unknown",
            )
        )
    return results


def crosscheck(pages):
    good = [p for p in pages if not p["error"]]
    selected = {p["requested_url"]: p for p in pages}

    seen = set()
    queue = pages[:1]
    while queue:
        p = queue.pop()
        if p["requested_url"] in seen:
            continue
        seen.add(p["requested_url"])
        queue.extend(selected[u] for u in p["links"] if u in selected and u not in seen)
    for p in good:

        def add(key, status, val, msg):
            check(
                p,
                "navigation",
                "site." + key,
                status,
                [evidence("sample", key, val)],
                msg,
                "review",
            )

        if p.get("title") and len(good) > 1:
            twins = [
                x["requested_url"]
                for x in good
                if x["title"].casefold() == p["title"].casefold()
                and x["final_url"] != p["final_url"]
            ]
            add(
                "title",
                "fail" if twins else "pass",
                twins or p["title"],
                TITLE_FIX,
            )
        if p is not pages[0]:
            add(
                "entry",
                "pass" if p["requested_url"] in seen else "unknown",
                pages[0]["requested_url"],
                "Verify the path from the first sampled page. Link from a relevant section.",
            )
        targets = [selected[u] for u in p["links"] if u in selected]
        if targets:
            bad = [t["requested_url"] for t in targets if t["error"] == "missing"]
            add(
                "broken",
                "fail"
                if bad
                else "unknown"
                if any(t["error"] for t in targets)
                else "pass",
                bad or [t["requested_url"] for t in targets],
                "Check destinations and replace links to removed pages.",
            )
        target = selected.get(p.get("canonical"))
        if target and target is not p:
            add(
                "canonical",
                "fail"
                if target["error"] == "missing"
                else "unknown"
                if target["error"]
                else "pass",
                target["requested_url"],
                "Check the canonical URL against the current document.",
            )
        finish(p)
        if p["incomplete"]:
            for v in p["profiles"].values():
                v["compliance"] = None


def overview(run, topics):
    pages = run["pages"]
    run["questions"] = questions(pages, topics)
    run["detected_questions"] = [
        dict(url=p["final_url"], **q)
        for p in pages
        if p.get("observations")
        for q in list(p["observations"].values())[-1]["features"]["qa"]
    ]
    run["questions_version"] = digest(topics)
    scopes = defaultdict(list)
    tasks = defaultdict(list)
    for p in pages:
        p.pop("_chunks", None)
        for r in p["checks"]:
            scopes[r["scope"]].append(r)
            if p["error"] and r["status"] == "unknown" and r["scope"] in BOTS:
                continue
            if (
                p.get("unmatched_offer")
                and r["scope"] == "product"
                and r["rule_id"] in ("price", "currency", "stock")
                and r["status"] == "unknown"
            ):
                continue
            if r["status"] in ("fail", "unknown"):
                tasks[
                    r["rule_id"], r["status"], r["recommendation"]["proposal"]
                ].append((p, r))
    run["profiles"] = {k: summarize(v) for k, v in scopes.items()}
    if run["skipped"] or any(p["incomplete"] for p in pages):
        for v in run["profiles"].values():
            v["compliance"] = None
    run["priorities"] = []
    for (rule, state, _), pairs in tasks.items():
        r = pairs[0][1]
        rank = (
            0
            if rule in ("read", "replay", "browser.capture")
            or state == "fail"
            and r["severity"] == "blocker"
            else 1
            if state == "fail"
            else 2
        )
        run["priorities"].append(
            dict(
                rank=rank,
                scope=r["scope"],
                rule_id=rule,
                status=state,
                title=LABELS.get(rule, rule),
                recommendation=r["recommendation"],
                urls=[p["requested_url"] for p, _ in pairs],
                evidence=r["evidence"],
            )
        )
    run["priorities"].sort(key=lambda x: (x["rank"], -len(x["urls"]), x["rule_id"]))
    run["summary"]["types"] = dict(Counter(p["type"] for p in pages))
    run["summary"]["incomplete"] = sum(p["incomplete"] for p in pages)
    return run
