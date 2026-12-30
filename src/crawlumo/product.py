import json
import re
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from urllib.parse import urldefrag, urljoin

from babel.numbers import list_currencies

from .contract import check, evidence
from .inputs_json import reject, unique

FIELDS = {"price": "price", "currency": "priceCurrency", "stock": "availability"}
CODES = set(list_currencies()) - {"XXX", "XTS"}
STOCK = "InStock OutOfStock PreOrder BackOrder SoldOut LimitedAvailability Discontinued OnlineOnly InStoreOnly PreSale".split()


def valid(field, x):
    if isinstance(x, bool) or not isinstance(x, (str, int, Decimal)):
        return None
    x = str(x).strip()
    if field == "price":
        if not re.fullmatch(r"\d{1,16}(?:[.,]\d{1,6})?", x):
            return None
        if re.fullmatch(r"\d{1,3},\d{3}", x):
            return None
        try:
            return format(Decimal(x.replace(",", ".")).normalize(), "f")
        except InvalidOperation:
            return None
    if field == "currency":
        return x if x in CODES else None
    x = re.sub("^https?://schema.org/", "", x)
    return x if x in STOCK else None


def scalar(v):
    return v.strip() if isinstance(v, str) else ""


def active(o, stamp):
    for k in ("validFrom", "validThrough", "priceValidUntil"):
        if k not in o:
            continue
        try:
            raw = str(o[k])
            if len(raw) == 10:
                a, b = date.fromisoformat(raw), stamp.date()
            else:
                a, b = datetime.fromisoformat(raw.replace("Z", "+00:00")), stamp
                if not a.tzinfo:
                    return False
            if a > b if k == "validFrom" else a < b:
                return False
        except (ValueError, TypeError):
            return False
    return True


def items(o):
    return o if isinstance(o, list) else [o]


def has(o, t):
    return any(scalar(v).split("/")[-1] == t for v in items(o.get("@type")))


def graph(soup, url):
    nodes = []
    ids = {}
    errors = []

    def visit(obj, path, depth=0):
        if depth > 40:
            errors.append(path)
            return
        if isinstance(obj, list):
            for i, v in enumerate(obj):
                visit(v, f"{path}/{i}", depth + 1)
        if isinstance(obj, dict):
            nodes.append((path, obj))
            ident = scalar(obj.get("@id"))
            if ident and len(obj) > 1:
                uid = urljoin(url, ident)
                if uid in ids:
                    errors.append(path)
                ids[uid] = obj if uid not in ids else {}
            for k, v in obj.items():
                visit(v, path + "/" + k, depth + 1)

    for i, s in enumerate(soup.select('script[type="application/ld+json"]')):
        path = f"script[{i}]"
        try:
            visit(
                json.loads(
                    s.string or "",
                    parse_float=str,
                    object_pairs_hook=unique,
                    parse_constant=reject,
                ),
                path,
            )
        except (ValueError, RecursionError):
            errors.append(path)

    def resolve(o):
        if not isinstance(o, dict):
            return {}
        uid = scalar(o.get("@id"))
        return ids.get(urljoin(url, uid), {}) if uid else o

    return (
        [(p, n) for p, n in nodes if has(n, "Product")],
        resolve,
        errors,
        {id(n): p for p, n in nodes},
    )


def visible(soup):
    for node in list(
        soup.select(
            "aside,nav,footer,template,style,script,noscript,[hidden],[aria-hidden=true],.recommendations,[data-recommendations],del,s"
        )
    ):
        node.decompose()
    for node in soup.select("[style]"):
        if node.attrs and re.search(
            r"(display:none|visibility:hidden|opacity:0(?:;|$))",
            re.sub(r"\s", "", node.get("style", "").lower()),
        ):
            node.decompose()
    return soup.select_one("main") or soup


def facts(root):
    out = {}
    for k, prop in FIELDS.items():
        extra = {"price": ", .price_color", "stock": ", .availability"}.get(k, "")
        tags = root.select(f'[data-{k}], .{k}, [itemprop="{prop}"]' + extra)
        vals = [
            t.get_text(" ", strip=True) for t in tags if t.name not in ("meta", "link")
        ]
        if k == "stock":
            vals = list(dict.fromkeys(vals))
        if len(vals) > 1:
            out[k] = None
        if len(vals) != 1:
            continue
        text = vals[0]
        if k == "price":
            m = re.fullmatch(r"(?:([A-Z]{3})\s*)?([0-9.,]+)(?:\s*([A-Z]{3}))?", text)
            if m:
                if m[1] and m[3]:
                    continue
                text = m[2]
                if m[1] or m[3]:
                    out["currency"] = m[1] or m[3]
        if k == "stock":
            for state, pat in [
                (
                    "OutOfStock",
                    "out of stock|\u043d\u0435\u0442 \u0432 \u043d\u0430\u043b\u0438\u0447\u0438\u0438|agotado|sin existencias|\u7f3a\u8d27",
                ),
                (
                    "InStock",
                    "in stock|\u0432 \u043d\u0430\u043b\u0438\u0447\u0438\u0438|en stock|\u6709\u8d27",
                ),
                (
                    "PreOrder",
                    "pre-order|\u043f\u0440\u0435\u0434\u0437\u0430\u043a\u0430\u0437|preventa|\u9884\u552e",
                ),
            ]:
                if re.fullmatch(pat, text, re.I) or (
                    state == "InStock"
                    and re.fullmatch(r"in stock\s*\([1-9]\d* available\)", text, re.I)
                ):
                    text = state
        if k in out and out[k] != text:
            out[k] = None
        else:
            out[k] = text[:120]
    return out


def order(page, root, src):
    text = root.get_text(" ", strip=True)
    phone = re.search(
        r"call to order|order by phone|pedidos? (?:solo )?por teléfono|\u0437\u0430\u043a\u0430\u0437\w* (?:\u0442\u043e\u043b\u044c\u043a\u043e )?\u043f\u043e \u0442\u0435\u043b\u0435\u0444\u043e\u043d\u0443|\u7535\u8bdd\u8ba2\u8d2d",
        text,
        re.I,
    )
    preorder = re.search(
        r"pre[- ]?order|made to order|\u043f\u0440\u0435\u0434\u0437\u0430\u043a\u0430\u0437|\u043f\u043e\u0434 \u0437\u0430\u043a\u0430\u0437|preventa|\u9884\u8ba2|\u9884\u552e",
        text,
        re.I,
    )
    quote = re.search(
        r"request a quote|precio a consultar|\u0446\u0435\u043d\u0430 \u043f\u043e \u0437\u0430\u043f\u0440\u043e\u0441\u0443|\u8be2\u4ef7",
        text,
        re.I,
    )
    buttons = []
    for b in root.select("button,a[href],[role=button],input[type=submit]"):
        label = (
            b.get_text(" ", strip=True) or b.get("value", "") or b.get("aria-label", "")
        )
        if re.search(
            r"add to (?:cart|basket)|buy now|\u0432 \u043a\u043e\u0440\u0437\u0438\u043d\u0443|\u043a\u0443\u043f\u0438\u0442\u044c|añadir al carrito|comprar|\u52a0\u5165\u8d2d\u7269\u8f66|\u7acb\u5373\u8d2d\u4e70",
            label,
            re.I,
        ):
            buttons.append(
                (
                    label[:60],
                    b.has_attr("disabled")
                    or b.get("aria-disabled") == "true"
                    or bool(b.find_parent("fieldset", disabled=True)),
                )
            )
    mode = (
        "phone"
        if phone
        else "preorder"
        if preorder
        else "quote"
        if quote
        else "button"
        if any(not d for _, d in buttons)
        else "disabled"
        if buttons
        else "unconfirmed"
    )
    page["order"] = dict(
        mode=mode,
        cart_test="not_run",
        variant_control=bool(
            root.select_one(
                "select:not([disabled]) option:not([disabled]),input[type=radio]:not([disabled])"
            )
        ),
    )
    check(
        page,
        "order",
        "order.control",
        "pass" if mode == "button" else "unknown",
        [evidence(src, "controls", buttons), evidence(src, "mode", mode)],
        "Verify the selected variant and action on an authorized test storefront.",
        "review",
    )


def product(page, soups, catalog):
    url = page["final_url"]
    views = {}
    for src, soup in soups.items():
        nodes, resolve, errors, paths = graph(soup, url)
        root = visible(soup)
        views[src] = (nodes, resolve, root)
        page["markup_errors"][src] = errors
    if not views:
        return
    src = list(views)[-1]
    nodes, resolve, root = views[src]
    cat = catalog.get(url, {})
    skus = {
        scalar(t.get("data-sku")) or t.get_text(strip=True)
        for t in root.select(
            "[data-sku]:not(option),[itemprop=sku]:not(meta),option[selected][data-sku]"
        )
    }
    if root.get("data-sku"):
        skus.add(root["data-sku"])
    skus.discard("")
    chosen = next(iter(skus)) if len(skus) == 1 else ""
    if not (
        nodes
        or cat
        or skus
        or any(page["markup_errors"].values())
        or page.get("page_kind") == "product_page"
        or root.select_one('[itemtype$="/Product"]')
        or any(v[0] for v in views.values())
    ):
        page["type"] = "unknown"
        check(page, "product", "identity", "na", [], "")
        return
    if not nodes and not cat and not skus and any(page["markup_errors"].values()):
        page["type"] = "unknown"
        check(
            page,
            "markup",
            "parse",
            "unknown",
            [evidence("jsonld", "invalid", page["markup_errors"])],
            "Validate JSON-LD and repeat the audit.",
            "review",
        )
        return
    page["type"] = "product"
    order(page, root, src)
    if any(page["markup_errors"].values()):
        check(
            page,
            "markup",
            "parse",
            "unknown",
            [evidence("jsonld", "invalid", page["markup_errors"])],
            "Resolve malformed or duplicate structured data before changing the template.",
            "review",
        )
    if not nodes and not any(page["markup_errors"].values()) and not cat:
        page["facts"] = {s: facts(view[2]) for s, view in views.items()}
        check(
            page,
            "product",
            "product.match",
            "unknown",
            [evidence(src, "visible", page["facts"][src])],
            "The HTML contains product indicators. Check SKU and the price source. Without a matching Product and catalog there is no verified mismatch.",
            "review",
        )
        return
    candidates = [
        (p, n) for p, n in nodes if not chosen or scalar(n.get("sku")) == chosen
    ]
    path, n = candidates[0] if len(candidates) == 1 else ("", {})
    sku = scalar(n.get("sku"))
    canonical = page["canonical"]
    stamp = datetime.fromisoformat(page["observed_at"])
    mismatch = bool(
        (
            chosen
            and nodes
            and not candidates
            and all(scalar(v.get("sku")) for _, v in nodes)
        )
        or (sku and cat.get("sku") and sku != cat["sku"])
    )
    linked = bool(
        sku
        and chosen == sku
        and not mismatch
        and canonical == url
        and (
            "url" not in n
            or (
                scalar(n["url"]) and urldefrag(urljoin(url, scalar(n["url"])))[0] == url
            )
        )
    )
    page["entity_key"] = json.dumps(
        [
            sku,
            page["locale"],
            cat.get("market"),
            cat.get("currency"),
            cat.get("tax"),
            cat.get("unit"),
        ],
        ensure_ascii=False,
    )
    for row in page["checks"]:
        row["entity_key"] = page["entity_key"]
    ident = [
        evidence(src, "selected", sorted(skus)),
        evidence("jsonld", path + "/sku", [v.get("sku") for _, v in nodes]),
        evidence("catalog", "sku", cat.get("sku")),
        evidence(src, "canonical", canonical),
    ]
    check(
        page,
        "product",
        "identity",
        "fail" if mismatch else "pass" if linked else "unknown",
        ident,
        "Select one matching canonical product and variant.",
    )

    def rule(k, state, ev):
        check(
            page,
            "product",
            k,
            state,
            ev,
            "Review "
            + k
            + " in the existing product template. Request missing source data before editing.",
        )

    rule(
        "name",
        ("pass" if scalar(n.get("name")) else "fail") if n else "unknown",
        [evidence("jsonld", path + "/name", scalar(n.get("name"))[:120])],
    )
    offers = [resolve(o) for o in items(n.get("offers"))]

    def suitable(o):
        target = resolve(o.get("itemOffered"))
        return (
            has(o, "Offer")
            and not has(o, "AggregateOffer")
            and (not o.get("itemOffered") or target.get("sku") == sku)
            and ("url" not in o or o.get("url") == url)
            and (
                not o.get("eligibleRegion")
                or o.get("eligibleRegion") == cat.get("market")
            )
            and all(x is None or x == sku for x in (o.get("sku"), target.get("sku")))
            and not any(
                k in o
                for k in (
                    "lowPrice",
                    "highPrice",
                    "eligibleQuantity",
                    "priceSpecification",
                )
            )
        )

    matches = [o for o in offers if suitable(o) and active(o, stamp)]
    o = matches[0] if len(matches) == 1 else {}
    op = paths.get(id(o), path + "/offers")
    if not o and len(offers) == 1 and has(offers[0], "Offer"):
        candidate = offers[0]
        page["unmatched_offer"] = {
            k: candidate.get(prop)
            for k, prop in FIELDS.items()
            if isinstance(candidate.get(prop), (str, int))
        }
        page["unmatched_offer"]["reason"] = (
            "Offer URL differs from page URL"
            if "url" in candidate and candidate["url"] != url
            else "No unique match for variant, period or terms"
        )
    if (
        o
        and sum(
            1
            for _, node in nodes
            for ref in items(node.get("offers"))
            if resolve(ref) is o
        )
        > 1
    ):
        page["markup_errors"][src].append("shared offer: " + op)
    if not o and n.get("offers"):
        page["offer_review"] = (
            "No unique current compatible offer. Check dates, ranges, region, SKU and units."
        )
    rule(
        "offer",
        "pass" if o else "fail" if n and not n.get("offers") else "unknown",
        [
            evidence(
                "jsonld",
                op,
                dict(
                    total=len(offers) if n.get("offers") else 0,
                    applicable=len(matches),
                    unmatched=page.get("unmatched_offer"),
                ),
            )
        ],
    )
    context = (
        linked
        and chosen == sku == cat.get("sku")
        and page["locale"]
        and cat.get("locale") == page["locale"]
        and all(cat.get(k) == root.get("data-" + k) for k in ("market", "unit", "tax"))
        and page["dom"] != "failed"
        and not page.get("browser", {}).get("blocked")
        and not any(page["markup_errors"].values())
        and all(scalar(cat.get(k)) for k in ("market", "version", "unit", "tax"))
        and active(cat, stamp)
    )
    if (
        cat.get("sale")
        or cat.get("discount")
        or cat.get("personalized")
        or root.has_attr("data-sale")
        or root.has_attr("data-personalized")
    ):
        context = False
    page["context_verified"] = bool(context)
    sources = {s: facts(view[2]) for s, view in views.items()}
    page["markup_by_source"] = {}
    for source, (products, lookup, _) in views.items():
        page["markup_by_source"][source] = [
            dict(
                path=key,
                sku=scalar(node.get("sku")),
                offers=[
                    {
                        k: lookup(offer).get(k)
                        for k in (
                            *FIELDS.values(),
                            "validFrom",
                            "validThrough",
                            "priceValidUntil",
                        )
                    }
                    for offer in items(node.get("offers"))
                ],
            )
            for key, node in products
        ]
    page["context"] = {
        k: dict(catalog=cat.get(k), page=root.get("data-" + k))
        for k in ("market", "unit", "tax")
    }
    if (
        len(views) > 1
        and page["markup_by_source"]["html"] != page["markup_by_source"]["dom"]
    ):
        context = False
        page["context_verified"] = False
        rule(
            "markup_change",
            "unknown",
            [evidence("dom", "jsonld", "changed during replay")],
        )
    for source in views:
        if source == src:
            continue
        for key in FIELDS:
            a, b = (
                valid(key, sources[source].get(key)),
                valid(key, sources[src].get(key)),
            )
            if a is not None and b is not None and a != b:
                context = False
                page["context_verified"] = False
                rule(
                    "representation." + key,
                    "unknown",
                    [evidence(source, key, a), evidence(src, key, b)],
                )
    sources["catalog"] = {k: cat.get(k) for k in FIELDS}
    sources["jsonld"] = {k: o.get(prop) for k, prop in FIELDS.items()}
    page["facts"] = sources
    page["catalog_version"] = cat.get("version")
    for k, prop in FIELDS.items():
        ev = [
            evidence(s, op + "/" + prop if s == "jsonld" else k, v.get(k))
            for s, v in sources.items()
        ]
        values = [valid(k, sources[s].get(k)) for s in ("catalog", src, "jsonld")]
        state = "unknown"
        if o and (
            linked or (n and not mismatch and len(nodes) == 1 and len(skus) <= 1)
        ):
            if (
                k == "price"
                and isinstance(o.get(prop), str)
                and re.fullmatch(r"\d{1,3},\d{3}", o[prop])
            ):
                state = "unknown"
            elif values[-1] is None:
                state = "fail" if k != "stock" or prop in o else "unknown"
            elif (
                values[1] is not None
                and linked
                and chosen == sku
                and values[1] != values[-1]
                and (not cat or context)
            ):
                state = "fail"
            elif context and None not in values:
                state = "pass" if len(set(values)) == 1 else "fail"
        rule(k, state, ev)
    if (
        context
        and o
        and not any(page["markup_errors"].values())
        and len(offers) == 1
        and not cat.get("sale")
        and not cat.get("personalized")
        and not cat.get("discount")
        and not root.get("data-sale")
        and not root.get("data-personalized")
        and page["order"]["mode"] == "button"
        and len([v for v in nodes if scalar(v[1].get("sku")) == sku]) == 1
        and not any(page.get("microdata", {}).values())
        and all(valid(k, o.get(prop)) is not None for k, prop in FIELDS.items())
        and scalar(n.get("name"))
        and not root.select_one('[itemtype$="/Product"],[data-sale]')
        and not any(
            k in o
            for k in (
                "priceValidUntil",
                "validFrom",
                "validThrough",
                "eligibleRegion",
                "priceSpecification",
            )
        )
        and not any(
            r["status"] == "fail"
            for r in page["checks"]
            if r["scope"] != "product" and r["severity"] == "blocker"
        )
        and all(v == sources[src] for s, v in sources.items() if s in views)
        and all(
            valid(k, cat.get(k)) is not None
            and valid(k, cat.get(k)) == valid(k, sources[src].get(k))
            for k in FIELDS
        )
    ):
        changes = []
        for k, prop in FIELDS.items():
            if valid(k, o.get(prop)) != valid(k, cat[k]):
                changes.append(
                    dict(field=prop, before=o.get(prop), after=valid(k, cat[k]))
                )
        if changes:
            page["draft"] = dict(
                mode="review_only",
                source="catalog",
                revision=cat["version"],
                sku=sku,
                target=op,
                changes=changes,
            )
