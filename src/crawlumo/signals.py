"""Observable page features. No model calls, intent inference or ranking scores."""

import json
import re
from datetime import date, datetime
from urllib.parse import urldefrag, urljoin, urlsplit

from .contract import check, digest, evidence
from .inputs_json import reject, unique
from .profiles import additional, inspect


def browser_url(url):
    # Browsers serialize an empty HTTP path as "/" even without a redirect.
    if url and not urlsplit(url).path and "?" not in url and "#" not in url:
        return url + "/"
    return url


ORG = {
    "Organization",
    "Corporation",
    "LocalBusiness",
    "EducationalOrganization",
    "Restaurant",
    "Store",
    "MedicalBusiness",
    "ProfessionalService",
    "Hotel",
    "Library",
    "School",
    "NGO",
    "OnlineBusiness",
}
ARTICLE = {"Article", "NewsArticle", "BlogPosting", "TechArticle", "ScholarlyArticle"}
SERVICE = {
    "Service",
    "SoftwareApplication",
    "WebApplication",
    "MobileApplication",
    "Course",
}
GENERIC = {
    "home",
    "\u0433\u043b\u0430\u0432\u043d\u0430\u044f",
    "welcome",
    "inicio",
    "\u9996\u9875",
    "untitled",
    "index",
    "here",
    "more",
    "click here",
    "\u0442\u0443\u0442",
    "\u0437\u0434\u0435\u0441\u044c",
    "\u043f\u043e\u0434\u0440\u043e\u0431\u043d\u0435\u0435",
    "aquí",
    "leer más",
    "\u70b9\u51fb\u8fd9\u91cc",
}


def clip(s, n=180):
    if not isinstance(s, str):
        return ""
    s = " ".join(s.split())
    s = re.sub(
        r"(?i)\S+@\S+\.\S+|(?:https?://|www\.)\S+|(?:\+?\d[\s().-]*){8,}", "…", s
    )
    return s[:n]


def text(t):
    return clip(t.get_text(" ", strip=True)) if t else ""


def schemas(soup):
    found = []
    bad = []

    def visit(o, path, level):
        if level > 32:
            raise ValueError()
        if isinstance(o, list):
            for i, item in enumerate(o):
                visit(item, path + "/" + str(i), level + 1)
        if isinstance(o, dict):
            types = o.get("@type", [])
            if isinstance(types, str):
                types = [types]
            if isinstance(types, list):
                for typ in types:
                    if isinstance(typ, str):
                        typ = typ.split("/")[-1]
                        if re.fullmatch("[A-Za-z]{2,48}", typ):
                            found.append((typ, path, o))
            for k, item in o.items():
                if isinstance(item, (list, dict)):
                    visit(item, path + "/" + clip(k, 60), level + 1)

    for i, t in enumerate(soup.select('script[type="application/ld+json" i]')):
        start = len(found)
        try:
            visit(
                json.loads(
                    t.string or "", parse_constant=reject, object_pairs_hook=unique
                ),
                f"script[{i}]",
                0,
            )
        except (ValueError, RecursionError):
            del found[start:]
            bad.append(i)
    return found, bad


def locator(t, index):
    ident = t.get("id", "")
    if re.fullmatch(r"[A-Za-z][A-Za-z0-9_-]{0,62}", ident) and not re.search(
        r"\d{7}", ident
    ):
        return t.name + "#" + ident
    cls = next(
        (c for c in t.get("class", []) if re.fullmatch("[a-zA-Z][a-zA-Z_-]{1,50}", c)),
        None,
    )
    return t.name + ("." + cls if cls else "") + f" [{index}]"


def accessible_name(t, body, referenced):
    refs = t.get("aria-labelledby", "").split()
    label = " ".join(filter(None, (referenced.get(i, "") for i in refs[:8])))
    if label:
        return clip(label)
    if clip(t.get("aria-label")):
        return clip(t["aria-label"])
    if t.name in ("a", "button") or t.get("role") == "button":
        # A nested figure may have an image description but no name of its own.
        label = text(t)
        if not label:
            for image in t.find_all("img", alt=True):
                figure = image.find_parent("figure")
                if figure is not None and t in figure.parents:
                    continue
                if image.get("role") not in ("presentation", "none") and clip(
                    image["alt"]
                ):
                    label = clip(image["alt"])
                    break
        if label:
            return label
    if t.name != "a":
        label = text(body.find("label", attrs={"for": t["id"]})) if t.get("id") else ""
        if label or text(t.find_parent("label")):
            return label or text(t.find_parent("label"))
        if t.get("type") in ("button", "submit", "reset") and t.get("value"):
            return clip(t["value"])
        if t.get("type") == "image" and t.get("alt"):
            return clip(t["alt"])
    return clip(t.get("title"))


def clean(soup):
    for svg in soup.find_all("svg"):
        if (
            svg.get("aria-hidden") == "true"
            or svg.get("role") in ("presentation", "none")
            or svg.has_attr("hidden")
        ):
            continue
        label = clip(svg.get("aria-label")) or text(svg.find("title"))
        if label:
            svg.replace_with(" " + label + " ")

    for node in soup.select(
        "script,style,noscript,template,[hidden],[inert],[aria-hidden=true],svg"
    ):
        node.decompose()
    for node in soup.select("[style]"):
        if node.attrs and re.search(
            r"(display:none|visibility:hidden|opacity:0(?:;|$))",
            re.sub(r"\s", "", node["style"].lower()),
        ):
            node.decompose()


def link(base, href):
    from .scan import origin

    try:
        if not isinstance(href, str) or not href.strip() or href.startswith("#"):
            return ""
        url = urldefrag(urljoin(base, href))[0]
        origin(url)
        return url
    except ValueError:
        return ""


def capture(soup, url, *, retain_elements=False):
    nodes, bad = schemas(soup)
    # Explicit aria-labelledby references may point to visually hidden text.
    refs = {
        k
        for t in soup.select("[aria-labelledby]")
        for k in t["aria-labelledby"].split()[:8]
    }
    referenced = {
        node["id"]: text(node)
        for node in soup.select("[id]")
        if node["id"] in refs and node.name not in ("script", "style")
    }
    clean(soup)
    body = soup.body or soup
    full = text(body)
    alltext = " ".join(
        t.strip()
        for t in body.find_all(string=True)
        if t.parent.name not in ("title", "head") and t.strip()
    )
    titles = [text(t) for t in soup.select("title")]
    desc = [clip(t.get("content")) for t in soup.select('meta[name="description" i]')]
    types = sorted({k for k, _, _ in nodes})

    def names(group):
        return [
            {"name": clip(o.get("name")), "path": path + "/name", "type": kind}
            for kind, path, o in nodes
            if kind in group and clip(o.get("name"))
        ]

    site_names = list(
        dict.fromkeys(
            clip(m.get("content"))
            for m in soup.select(
                'meta[property="og:site_name" i],meta[name="application-name" i]'
            )
            if clip(m.get("content"))
        )
    )
    org = names(ORG)
    offers = names(SERVICE)
    links = []
    for i, a in enumerate(body.select("a[href]"), 1):
        dest = link(url, a["href"])
        if not dest:
            continue
        label = accessible_name(a, body, referenced)
        links.append(
            dict(
                url=dest,
                path=locator(a, i),
                label=label,
                internal=urlsplit(dest).netloc == urlsplit(url).netloc,
            )
        )
    controls = []
    for i, t in enumerate(
        body.select("button,[role=button],select,textarea,input:not([type=hidden])"), 1
    ):
        if (
            t.has_attr("disabled")
            or t.find_parent("fieldset", disabled=True)
            or t.get("aria-disabled") == "true"
        ):
            continue
        label = accessible_name(t, body, referenced)
        controls.append(
            dict(
                tag=t.name,
                label=label,
                path=locator(t, i),
                type=t.get("role") or t.get("type"),
            )
        )
    forms = [
        dict(
            method=str(t.get("method", "get")).lower(),
            target=bool(
                link(
                    url,
                    url
                    if t.get("action", "").strip().startswith("#")
                    else t.get("action") or url,
                )
            ),
        )
        for t in body.select("form")
    ]
    bridge_headings = (
        [
            text(t).removesuffix("¶").strip()
            for t in body.select("h1,h2,h3,[role=heading]")
        ]
        if retain_elements
        else []
    )
    capabilities = [k for k, _, _ in nodes if k.endswith("Action")]
    articles = body.select("article")
    root = body.select_one("main,[role=main]") or (
        articles[0] if len(articles) == 1 else body
    )
    for t in root.select("nav,aside,footer"):
        t.decompose()
    if root is soup:
        for tag in root.select("title"):
            tag.decompose()
    main = " ".join(root.stripped_strings)
    headings = [
        text(h).removesuffix("¶").strip()
        for h in root.select('h1,[role=heading][aria-level="1"]')
    ]
    if not headings and root is not body:
        headings = [
            text(h)
            for h in body.select('h1,[role=heading][aria-level="1"]')
            if not h.find_parent(["nav", "aside", "footer"])
        ]
    chunks = []
    for t in root.select("h1,h2,h3,p,li,dd,td,blockquote,summary,pre"):
        if t.find_parent(["li", "td", "blockquote"]) and t.name != "li":
            continue
        value = clip(t.get_text(" ", strip=True), 360)
        if value:
            chunks.append([t.name, value])
    authors = bool(root.select_one("[rel~=author],[itemprop=author],.byline")) or any(
        o.get("author") or o.get("publisher") for k, _, o in nodes if k in ARTICLE
    )
    dates = [str(t["datetime"])[:36] for t in root.select("time[datetime]")] + [
        str(o[key])[:36]
        for k, _, o in nodes
        if k in ARTICLE
        for key in ("dateModified", "datePublished")
        if key in o
    ]
    kind = "page"
    if "Product" in types or body.select_one(
        '[itemtype$="/Product"],.product_page,.product-detail,[data-product-id]'
    ):
        kind = "product_page"
    elif set(types) & ARTICLE or (len(articles) == 1 and (authors or dates)):
        kind = "article"
    elif "FAQPage" in types:
        kind = "faq"
    elif "Restaurant" in types or "LocalBusiness" in types:
        kind = "local"
    elif offers:
        kind = "service"
    elif urlsplit(url).path in ("", "/"):
        kind = "home"
    elif soup.select_one('meta[name^="readthedocs-"]') or (
        root.select_one("pre,code") and re.search(r"/(docs?|guide|learn)(?:/|$)", url)
    ):
        kind = "docs"
    generic_links = GENERIC - {
        "home",
        "\u0433\u043b\u0430\u0432\u043d\u0430\u044f",
        "inicio",
        "\u9996\u9875",
        "index",
        "welcome",
    }
    weak = [x for x in links if not x["label"]]
    vague = [x for x in links if x["label"].casefold() in generic_links]
    missing = [c for c in controls if not c["label"]]
    return dict(
        site_names=site_names,
        unlabelled_links=weak[:10],
        vague_links=vague[:10],
        unlabelled_controls=missing[:10],
        kind=kind,
        features=additional(root, nodes, url, alltext, chunks),
        titles=titles,
        description=desc,
        social_description=clip(
            (soup.select_one('meta[property="og:description" i]') or {}).get("content")
        ),
        heading=headings,
        media_with_heading=bool(
            not main
            and any(headings)
            and root is not body
            and root.select_one("video,iframe[src],img[src],img[srcset]")
        ),
        excerpt=clip(main),
        characters=len(main),
        main_digest=digest(" ".join(main.split())),
        types=types,
        invalid=bad,
        org=org,
        services=offers,
        visible_names=[
            o["name"]
            for o in org + offers
            if o["name"].casefold() in alltext.casefold()
        ],
        link_total=len(links),
        control_total=len(controls),
        **({"bridge_headings": bridge_headings} if retain_elements else {}),
        links=links if retain_elements else links[:150],
        controls=controls if retain_elements else controls[:60],
        forms=forms[:25],
        actions=capabilities[:20],
        authors=authors,
        dates=dates,
        landmark=root is not body,
        chunks=chunks,
        lang=(soup.html or {}).get("lang"),
        canonical=[
            link(url, x["href"]) for x in soup.select("link[rel~=canonical][href]")
        ],
        body_present=bool(full),
    )


def valid_date(value):
    try:
        if len(value) == 10:
            date.fromisoformat(value)
        else:
            datetime.fromisoformat(value.replace("Z", "+00:00"))
        return True
    except ValueError:
        return False


def inspect_page(p, soups, *, retain_elements=False):
    views = {
        s: capture(t, p["final_url"], retain_elements=retain_elements)
        for s, t in soups.items()
    }
    p["observations"] = views
    if not views:
        return
    src = list(views)[-1]
    v = views[src]
    static = views["html"]
    p["type"] = "unknown" if v["invalid"] and not v["types"] else v["kind"]
    for k, view in views.items():
        p["markup_errors"][k] = list(view["invalid"])
    p["title"] = next(iter(v["titles"]), "")

    def add(group, key, state, path, value, advice, severity="review", source=src):
        if isinstance(state, bool):
            state = "pass" if state else "fail"
        if (
            p.get("quality") in ("partial_dom", "html_fallback")
            and state == "fail"
            and (
                key
                in {
                    "dom.body",
                    "identity.organization",
                    "identity.service",
                    "page.landmark",
                }
                or key
                in {
                    "page.title",
                    "page.heading",
                    "page.lang",
                    "source.date",
                    "source.author",
                }
                and not value
                or key == "page.summary"
                and not value["description"]
            )
        ):
            state = "unknown"
            advice = "Incomplete snapshot. Reload in a browser and check for the element before changing the page."
        if (
            p.get("quality") in ("partial_dom", "html_fallback")
            and state == "fail"
            and key in {"action.labels", "links.labels"}
        ):
            state = "unknown"
            advice = "No explicit name in the partial snapshot. Inspect flagged elements in the accessibility tree after loading."
        check(p, group, key, state, [evidence(source, path, value)], advice, severity)

    add(
        "delivery",
        "http.secure",
        "na"
        if urlsplit(p["final_url"]).hostname in {"localhost", "127.0.0.1", "::1"}
        else p["final_url"].startswith("https://"),
        "scheme",
        urlsplit(p["final_url"]).scheme,
        "Check HTTPS and permanent redirects to a secure URL.",
        "review",
        "http",
    )
    add(
        "delivery",
        "html.body",
        bool(static["characters"]),
        "main",
        {"heading": static["heading"][:1], "main_text": False, "media": True}
        if static.get("media_with_heading")
        else static["excerpt"],
        "Check for a descriptive summary or transcript near the media. The heading is outside the primary content."
        if static.get("media_with_heading")
        else "Serve primary content in the source HTML before loading JavaScript.",
        "review" if static.get("media_with_heading") else "blocker",
        "html",
    )
    if "dom" in views:
        add(
            "delivery",
            "dom.body",
            bool(v["characters"]),
            "main",
            v["excerpt"],
            "Check why rendering hid the main text. Repeat in a browser.",
            "blocker",
        )
        fields = ("titles", "canonical", "heading", "lang")
        changed = [k for k in fields if v[k] != static[k]]
        additions_only = bool(changed) and all(not static[k] and v[k] for k in changed)
        uncertain = additions_only or (changed and p.get("quality") == "partial_dom")
        add(
            "delivery",
            "dom.identity",
            "unknown" if uncertain else not changed,
            "title, canonical, h1, lang",
            {
                s: {k: o[k] for k in ("titles", "canonical", "heading", "lang")}
                for s, o in views.items()
            },
            "More data appeared after rendering. Check whether it also belongs in the source HTML."
            if additions_only
            else "Incomplete snapshot. Compare after the page fully loads."
            if uncertain
            else "Compare the title, language and canonical URL before and after rendering.",
        )
    add(
        "structure",
        "page.title",
        len(v["titles"]) == 1
        and bool(p["title"])
        and p["title"].casefold() not in GENERIC,
        "title",
        v["titles"],
        "Use a single title to identify the specific topic and company.",
    )
    add(
        "structure",
        "page.heading",
        "unknown" if len(v["heading"]) > 1 else bool(v["heading"] and v["heading"][0]),
        "h1",
        v["heading"],
        "Multiple first-level headings found. Check their roles in each section before changing the hierarchy."
        if len(v["heading"]) > 1
        else "No first-level heading in accessible text. Check H1 and markup for the main topic.",
    )
    add(
        "structure",
        "page.lang",
        bool(re.fullmatch(r"[a-zA-Z]{2,8}(?:-[a-zA-Z0-9]{1,8})*", v["lang"] or "")),
        "html@lang",
        v["lang"],
        "Declare the document language in the lang attribute.",
    )
    add(
        "structure",
        "page.summary",
        "unknown"
        if not v["description"] and v["social_description"]
        else len(v["description"]) == 1 and bool(v["description"][0]),
        "meta description",
        dict(description=v["description"], open_graph=v["social_description"]),
        "A social description exists, but no meta description. Decide whether this page needs a separate description."
        if not v["description"] and v["social_description"]
        else "Summarize the page in one meta description.",
    )
    add(
        "structure",
        "page.landmark",
        v["landmark"],
        "main / article",
        v["landmark"],
        "Mark the primary content using main or article. Separate the menu.",
    )
    canon = v["canonical"]
    same = len(canon) == 1 and browser_url(canon[0]) == browser_url(p["final_url"])
    add(
        "sources",
        "source.canonical",
        "unknown" if not canon or len(canon) == 1 and canon[0] and not same else same,
        "link[rel=canonical]",
        canon,
        "No canonical URL found in HTML. Check the header Link and look for duplicates. If the URL is unique, no change may be necessary."
        if not canon
        else "Compare the declared canonical URL with the original. Another URL may be intentional.",
    )
    add(
        "identity",
        "schema.parse",
        False if v["invalid"] else True if v["types"] else "na",
        "JSON-LD",
        dict(types=v["types"], invalid_scripts=v["invalid"]),
        "Fix syntax in JSON-LD and duplicate keys. Compare fields with visible text.",
    )
    for key, group in (("organization", "org"), ("service", "services")):
        names = v[group]
        if group == "services" and not names:
            continue
        # Distinct author and publisher names can both be correct.
        distinct = {n["name"] for n in names}
        if not names:
            state = "unknown"
        elif distinct.issubset(v["visible_names"]):
            state = "pass"
        elif len(distinct) > 1:
            state = "unknown"
        else:
            state = "fail"
        add(
            "identity",
            "identity." + key,
            state,
            "JSON-LD ↔ body",
            dict(
                declared=names, visible=v["visible_names"], site_names=v["site_names"]
            ),
            "Several names appear in markup. Distinguish author from publisher. Compare both with the page text."
            if len(distinct) > 1
            else "Compare the marked-up name with visible text. Check abbreviations and localization first."
            if names
            else "No organization name in JSON-LD for comparison. A site name alone does not confirm ownership. Review the company information.",
        )
    if v["kind"] == "article":
        add(
            "sources",
            "source.author",
            v["authors"],
            "author / publisher",
            v["authors"],
            "Identify the author or responsible editorial team.",
        )
        add(
            "sources",
            "source.date",
            bool(v["dates"]) and all(valid_date(d) for d in v["dates"]),
            "time / datePublished / dateModified",
            v["dates"],
            "Provide a verifiable machine-readable publication or update date.",
        )
        refs = [x for x in v["links"] if not x["internal"]]
        add(
            "sources",
            "source.links",
            True if refs else "unknown",
            "external links",
            refs[:5],
            "Check which claims require primary sources.",
        )
    internal = [x for x in v["links"] if x["internal"] and x["url"] != p["final_url"]]
    add(
        "navigation",
        "links.internal",
        True if internal else "unknown",
        "a[href]",
        internal[:5],
        "Link to other useful sections with standard links.",
    )
    weak = v["unlabelled_links"]
    vague = v["vague_links"]
    add(
        "navigation",
        "links.labels",
        False if weak else "unknown" if vague else True if v["link_total"] else "na",
        "a",
        weak or vague or v["link_total"],
        "Link has no explicit name. Check it in the accessibility tree. Give the link a descriptive label, especially if it contains figure."
        if weak
        else "Label depends on context. If the destination is unclear outside the paragraph, use the material title as the label.",
    )
    if v["controls"] or v["forms"]:
        missing = v["unlabelled_controls"]
        add(
            "actions",
            "action.labels",
            False if missing else True if v["controls"] else "unknown",
            "controls",
            missing[:10] or dict(checked=len(v["controls"]), total=v["control_total"]),
            (
                "The rendered DOM has controls without explicit labels. Verify accessible names in the loaded page before editing."
                if src == "dom"
                else "In HTML flagged elements have no explicit label. Check accessible names after loading, then add label or aria-label if needed."
            )
            if missing
            else "No active controls found in the form. Review the rendered page manually.",
        )
        if v["forms"]:
            add(
                "actions",
                "action.forms",
                all(f["target"] and f["method"] in ("get", "post") for f in v["forms"]),
                "form",
                v["forms"],
                "Check form action and method. Never submit real data during tests.",
            )
    else:
        add("actions", "action.labels", "na", "controls", [], "")
    if v["actions"]:
        add(
            "actions",
            "action.declared",
            "unknown",
            "JSON-LD",
            v["actions"],
            "Compare the declared action with the staging interface. Execution has not been tested.",
        )
    inspect(p, v, src)
    p["_chunks"] = v["chunks"]
    for obs in views.values():
        obs.pop("chunks", None)
