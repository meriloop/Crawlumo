"""Evidence specific to publishing, local services, software and help pages."""

import re

from .contract import check, evidence


def additional(root, nodes, url, visible, chunks):
    from .signals import ORG, SERVICE, clip, link

    local = [
        o
        for k, _, o in nodes
        if k
        in ORG
        - {
            "Organization",
            "Corporation",
            "NGO",
            "OnlineBusiness",
            "EducationalOrganization",
        }
    ]
    software = [o for k, _, o in nodes if k in SERVICE - {"Service", "Course"}]

    def present(group, *keys):
        return any(any(o.get(key) for key in keys) for o in group)

    pairs = []
    for i, (tag, title) in enumerate(chunks):
        if tag not in ("summary", "h2", "h3") or not title.endswith(("?", "？")):
            continue
        answer = chunks[i + 1] if i + 1 < len(chunks) else None
        snippet = (
            answer[1]
            if answer and answer[0] in ("p", "li", "dd", "blockquote", "pre")
            else None
        )
        pairs.append(dict(question=title, excerpt=snippet, path=f"block[{i}]"))
    declared = [
        clip(o.get("name"))
        for k, _, o in nodes
        if k == "Question" and clip(o.get("name"))
    ]
    versions = [
        clip(o.get("softwareVersion"))
        for o in software
        if clip(o.get("softwareVersion"))
    ]
    locations = []
    for o in local:
        if isinstance(o.get("address"), dict):
            city = clip(o["address"].get("addressLocality"))
            if city:
                locations.append(city)
    api = []
    for a in root.select("a[href]"):
        href = link(url, a["href"])
        if href and re.search(
            r"(?i)(?:/openapi\.(?:json|yaml)|/swagger\.json|/api/docs|/docs/api)(?:$|[?/])",
            href,
        ):
            api.append(href)
    return dict(
        local=bool(local),
        locations=locations,
        visible_locations=[s for s in locations if s.casefold() in visible.casefold()],
        hours=present(local, "openingHours", "openingHoursSpecification"),
        software=bool(software),
        versions=versions,
        visible_versions=[
            s
            for s in versions
            if re.search(r"(?<![\d.])" + re.escape(s) + r"(?![\d.])", visible)
        ],
        declared_questions=declared,
        visible_questions=[q for q in declared if q.casefold() in visible.casefold()],
        qa=pairs[:24],
        examples=bool(root.select_one("pre,code")),
        api=api[:10],
    )


def inspect(p, view, source):
    v = view["features"]

    def add(group, key, value, ev, msg):
        check(p, group, key, value, [evidence(source, key, ev)], msg, "review")

    if v["local"]:
        cities = v["locations"]
        add(
            "identity",
            "local.city",
            "unknown"
            if not cities
            else "pass"
            if v["visible_locations"] == cities
            else "fail",
            dict(declared=cities, visible=v["visible_locations"]),
            "Check the city in the page text and organization address. Avoid publishing home addresses.",
        )
        add(
            "identity",
            "local.hours",
            "pass" if v["hours"] else "unknown",
            v["hours"],
            "Compare regular hours and exceptions against the current schedule. Check the markup.",
        )
    if v["software"] and v["versions"]:
        add(
            "identity",
            "app.version",
            "pass" if v["versions"] == v["visible_versions"] else "fail",
            dict(declared=v["versions"], visible=v["visible_versions"]),
            "Compare the app version in the text and markup.",
        )
    if view["kind"] == "docs" or "TechArticle" in view["types"]:
        add(
            "structure",
            "docs.example",
            "pass" if v["examples"] else "unknown",
            v["examples"],
            "For instructions, include sample input and expected results for the correct version.",
        )
    if v["declared_questions"]:
        add(
            "structure",
            "faq.visible",
            "pass" if v["declared_questions"] == v["visible_questions"] else "fail",
            dict(declared=v["declared_questions"], visible=v["visible_questions"]),
            "Compare marked-up questions with reader-visible text.",
        )
    if v["qa"]:
        add(
            "structure",
            "faq.answer",
            "pass" if all(x["excerpt"] for x in v["qa"]) else "unknown",
            v["qa"],
            "Check whether questions have nearby explicit answers, available without interaction.",
        )
    if v["api"]:
        add(
            "actions",
            "api.link",
            "unknown",
            v["api"],
            "An API specification link was detected. Review documentation and access terms separately. No API requests were made.",
        )
