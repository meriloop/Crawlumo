import ipaddress
from contextlib import nullcontext
import re
import socket
from collections import Counter
from urllib.parse import unquote, urldefrag, urljoin, urlsplit

import httpx
from bs4 import BeautifulSoup

from .contract import VERSION, check, digest, evidence, finish, now
from .overview import crosscheck, overview
from .policy import channels, policy
from .signals import browser_url, inspect_page


def loopback(url):
    u = urlsplit(url)
    return (
        u.scheme in ("http", "https")
        and re.fullmatch(
            r"(?:localhost|127\.0\.0\.1|\[::1\]):[1-9][0-9]{3,4}", u.netloc
        )
        is not None
        and 1024 <= u.port <= 65535
    )


def origin(url):
    u = urlsplit(url)
    if (
        u.scheme not in ("http", "https")
        or not u.hostname
        or u.username is not None
        or (u.port is not None and not loopback(url))
        or u.fragment
        or re.search(r"[\s\\#@%]", u.netloc)
        or re.search(r"[\x00-\x20\\]", url)
    ):
        raise ValueError("invalid public URL")
    if re.search(
        r"(token|key|auth|secret|session|password|email|signature|code)=|@",
        unquote(u.path + "?" + u.query),
        re.I,
    ):
        raise ValueError("private URL")
    return u.scheme + "://" + u.netloc


def safe_target(url):
    origin(url)
    path = unquote(url).lower()
    if re.search(
        r"(?:^|[/?.&=_-])(?:cart|checkout|logout|delete|remove|unsubscribe|action|add.to.cart|order|purchase|payment|buy.now)(?:[/?.&=_-]|$)",
        path,
    ):
        raise ValueError("not a read-only target")
    return url


def resource_origin(url):
    """Allow versioned public packages and static bundle names, never actions."""
    u = urlsplit(url)
    if (
        u.scheme == "https"
        and len(url) <= 2048
        and re.fullmatch(r"/[A-Za-z0-9_./@-]+\.(?:js|mjs|css)", u.path)
        and not any(part in (".", "..") for part in u.path.split("/"))
        and (
            not u.query
            or re.fullmatch(r"(?:v|ver|version)=[0-9a-fA-F.]{1,32}", u.query)
        )
    ):
        directory, filename = u.path.rsplit("/", 1)
        directory = re.sub(
            r"(?<=\w)@(?=\d{1,5}\.\d{1,5}\.\d{1,5}/)", "-", directory + "/"
        )
        if re.search(
            r"/(?:assets|static|cdn|dist|shopifycloud)/", directory
        ) and re.fullmatch(r"[\w.-]+", filename):
            filename = re.sub(
                r"(?<![A-Za-z0-9])(?:cart|checkout)(?=[.-])", "widget", filename
            )
        return origin(safe_target(u._replace(path=directory + filename).geturl()))
    return origin(safe_target(url))


def fetch(url, *, asset=False, client=None):
    u, address = validate_public(url, asset=True) if asset else validate_public(url)
    return _read(u, address, asset=asset, client=client)


def validate_public(url, *, asset=False):
    if asset:
        resource_origin(url)
    else:
        safe_target(url)
    if loopback(url):
        raise ValueError("Local access requires explicit MCP permission")
    u = httpx.URL(url)
    host = u.raw_host.decode()
    addresses = [
        ipaddress.ip_address(r[4][0])
        for r in socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
    ]
    if not addresses or not all(
        ip.is_global
        and not ip.is_multicast
        and not ip.is_reserved
        and not ip.is_loopback
        and not ip.is_link_local
        for ip in addresses
    ):
        raise ValueError("nonpublic host")
    return u, str(addresses[0])


def local_fetch(url):
    safe_target(url)
    if not loopback(url):
        raise ValueError("Expected loopback dev server")
    return _read(
        httpx.URL(url), "::1" if urlsplit(url).hostname == "::1" else "127.0.0.1"
    )


def decode_document(raw, media, path):
    # Never dispatch arbitrary server-provided names to Python's codec registry.
    charset = "utf-8-sig"
    if path != "/robots.txt" and not raw.startswith(b"\xef\xbb\xbf"):
        header = re.search(r"""(?i);\s*charset\s*=\s*["']?([a-z0-9._-]+)""", media)
        label = header[1] if header else None
        if not header and ("html" in media.lower() or not media):
            head = BeautifulSoup(raw[:1024].decode("latin1"), "html.parser")
            meta = head.find("meta", charset=True)
            if meta:
                label = meta.get("charset")
        if label:
            name = label.strip().lower().replace("_", "-")
            charset = {
                "utf8": "utf-8-sig",
                "utf-8": "utf-8-sig",
                "us-ascii": "ascii",
                "ascii": "ascii",
                "windows-1251": "cp1251",
                "cp1251": "cp1251",
                "koi8-r": "koi8-r",
                "windows-1252": "cp1252",
                "cp1252": "cp1252",
                "iso-8859-1": "cp1252",
                "gb2312": "gbk",
                "gbk": "gbk",
                "gb18030": "gb18030",
                "big5": "big5",
                "shift-jis": "cp932",
                "euc-jp": "euc_jp",
                "euc-kr": "cp949",
            }.get(name)
            if not charset:
                raise ValueError("charset")
    try:
        return raw.decode(charset), charset
    except UnicodeDecodeError:
        raise ValueError("charset") from None


def _read(u, address, *, asset=False, client=None):
    host = u.raw_host.decode()
    with (
        nullcontext(client)
        if client is not None
        else httpx.Client(trust_env=False, timeout=8)
    ) as client:
        # Reusable clients are isolated by thread and source host. Never replay a cookie.
        client.cookies.clear()
        with client.stream(
            "GET",
            u.copy_with(host=address),
            extensions={"sni_hostname": host},
            headers={
                "Host": u.netloc.decode(),
                "User-Agent": "Crawlumo/0.2",
                "Accept-Encoding": "identity",
            },
        ) as r:
            headers = {
                k: v
                for k, v in r.headers.items()
                if k
                in (
                    "content-type",
                    "content-language",
                    "content-security-policy",
                    "x-content-type-options",
                    "x-robots-tag",
                    "last-modified",
                    "location",
                )
            }
            if asset:
                for k in (
                    "access-control-allow-origin",
                    "cross-origin-resource-policy",
                ):
                    if k in r.headers:
                        headers[k] = r.headers[k]
            if r.status_code != 200:
                return dict(status=r.status_code, headers=headers, text="")
            if r.headers.get("content-encoding", "identity") != "identity":
                raise ValueError("encoding")
            data = bytearray()
            for chunk in r.iter_raw():
                data.extend(chunk)
                if len(data) > 2_000_000:
                    raise ValueError("size")
            if asset:
                return dict(status=r.status_code, headers=headers, text=bytes(data))
            body, _ = decode_document(
                bytes(data), headers.get("content-type", ""), u.path
            )
            return dict(status=r.status_code, headers=headers, text=body)


def request(url, get):
    r = dict(url=url, status=None, headers={}, text="", observed_at=now())
    try:
        r.update(get(url))
        code = r["status"]
        if code in (401, 403, 429):
            r["error"] = "refused"
        elif code >= 500:
            r["error"] = "server"
        elif code >= 400:
            r["error"] = "missing" if code in (404, 410) else "http"
        elif code not in (200, 301, 302, 303, 307, 308):
            r["error"] = "unexpected_status"
    except (httpx.TimeoutException, TimeoutError):
        r["error"] = "timeout"
    except (OSError, httpx.HTTPError, httpx.InvalidURL):
        r["error"] = "network"
    except ValueError as exc:
        r["error"] = {
            "size": "response_too_large",
            "encoding": "unsupported_encoding",
            "charset": "invalid_or_unsupported_charset",
            "nonpublic host": "nonpublic_host",
        }.get(str(exc), "unsafe_or_unsupported")
    return r


def public(r):
    return {
        **{k: v for k, v in r.items() if k not in ("text", "headers")},
        "headers": {
            k: v
            for k, v in r["headers"].items()
            if k
            not in ("location", "content-security-policy", "x-content-type-options")
        },
        "snapshot": digest(r["text"]),
    }


def load(url, get, robots=None):
    chain = []
    retried = False
    reason = "redirect_limit"
    base = origin(url)
    for _ in range(6):
        if robots and policy(robots, url, "Crawlumo")[0] != "pass":
            r = dict(
                url=url, error="crawl_unconfirmed", status=None, headers={}, text=""
            )
        else:
            r = request(url, get)
            if r.get("error") == "timeout" and not retried:
                retried = True
                r = request(url, get)
                r["retry_after"] = "timeout"
        chain.append(public(r))
        if r.get("error") or r["status"] == 200:
            return r, chain
        try:
            target = urldefrag(urljoin(url, r["headers"]["location"]))[0]
            if origin(safe_target(target)) != base:
                reason = "different_origin"
                break
            if target in [x["url"] for x in chain]:
                reason = "redirect_loop"
                break
        except (ValueError, KeyError):
            reason = "invalid_location"
            break
        url = target
    r["redirect_reason"] = chain[-1]["redirect_reason"] = reason
    r["error"] = chain[-1]["error"] = "redirect_stopped"
    return r, chain


def browser_advice(browser):
    blocked = browser.get("blocked", {})
    if not blocked:
        if browser.get("error") in {"navigation_timeout", "browser_timeout"}:
            return "Browser audit timed out. Check one page without interactions."
        return "Verify Playwright and the selected browser installation and retry in isolation."
    notes = []
    if "error_screen" in blocked:
        notes.append(
            "The browser showed an error instead of the page. Only the source HTML was checked. Check in a regular browser before editing."
        )
    if "robots_unknown" in blocked or "robots_denied" in blocked:
        notes.append(
            "Check the resource HTTP status and its robots.txt policy. Keep intentional restrictions."
        )
    if "request_limit" in blocked:
        notes.append(
            "Request limit reached. For an authorized site check --resource-limit and compare the same scenario."
        )
    if "origin_not_allowed" in blocked:
        notes.append(
            "Check whether the content requires this external resource. Allow trusted origins only."
        )
    if browser.get("errors", {}).get("NetworkError") and browser.get("skipped", {}).get(
        "font"
    ):
        notes.append(
            "Network error and missing fonts. If the page depends on fonts, compare with a repeat audit, explicitly allowing your HTTPS origin via --allow-asset-origin."
        )
    if "script_error" in blocked:
        notes.append(
            "Compare JavaScript errors with the regular browser console. Audit restrictions may affect results."
        )
    if "timeout" in blocked or "resource_timeout" in blocked:
        notes.append("Check resource timings and repeat separately.")
    return (
        " ".join(notes)
        or "Check reasons in browser.issues and actions in browser.actions. Partial snapshots do not establish a site issue."
    )


def page(
    url,
    get=fetch,
    catalog=None,
    render=None,
    robots_pair=None,
    manifest=False,
    products=False,
    *,
    retain_elements=False,
):
    base = origin(url)
    robots, history = robots_pair or load(base + "/robots.txt", get)
    r, chain = load(url, get, robots)
    final = r["url"]
    p = dict(
        **VERSION,
        page_id=digest(url)[:16],
        requested_url=url,
        final_url=final,
        observed_at=now(),
        entity_key=None,
        responses=chain,
        robots=history,
        checks=[],
        markup_errors={},
        type="unobserved",
        locale=None,
        links=[],
        dom="not_requested",
        error=r.get("error"),
        manifest="not_requested",
    )
    soups = {}
    if (
        not p["error"]
        and "html" not in r["headers"].get("content-type", "html").lower()
    ):
        p["error"] = "not_html"
    if not p["error"] and not r["text"].strip():
        p["error"] = "empty_content"
    if p["error"] and hasattr(render, "capture"):
        p["browser"] = {
            "mode": render.mode,
            "error": "document_unavailable",
            "document_error": p["error"],
            "http_status": r.get("status"),
            "robots_status": robots.get("status"),
            "robots_error": robots.get("error"),
        }
    if not p["error"]:
        soups["html"] = BeautifulSoup(r["text"], "html.parser")
        if render:
            try:
                if hasattr(render, "capture"):
                    observation = render.capture(final, r, robots)
                    dom = observation.pop("dom", None)
                    p["browser"] = {"mode": render.mode, **observation}
                    preview = " ".join(
                        (observation.get("visible_excerpt") or "").split()
                    )
                    if (
                        dom
                        and len(preview) <= 300
                        and re.match(
                            r"(?i)^(?:sorry,? an error occurred on the page|application error: a client-side exception|something went wrong[.! ]+please (?:try|reload)|\u043f\u0440\u043e\u0438\u0437\u043e\u0448\u043b\u0430 \u043e\u0448\u0438\u0431\u043a\u0430[.! ]+(?:\u043f\u043e\u043f\u0440\u043e\u0431\u0443\u0439\u0442\u0435|\u043f\u0435\u0440\u0435\u0437\u0430\u0433\u0440\u0443\u0437\u0438\u0442\u0435)|\u043e\u0448\u0438\u0431\u043a\u0430 \u0437\u0430\u0433\u0440\u0443\u0437\u043a\u0438 \u0441\u0442\u0440\u0430\u043d\u0438\u0446\u044b[.! ]+\u043f\u043e\u0432\u0442\u043e\u0440\u0438\u0442\u0435)",
                            preview,
                        )
                        and len(soups["html"].get_text(" ", strip=True))
                        > len(preview) * 2
                    ):
                        p["browser"].setdefault("blocked", {})["error_screen"] = 1
                        p["browser"]["error"] = "error_screen"
                        p["browser"]["rejected_snapshot"] = digest(dom)
                        dom = None
                    if not dom:
                        raise ValueError("DOM unavailable")
                else:
                    dom = render(final, r["text"])
                soups["dom"] = BeautifulSoup(dom, "html.parser")
                p["dom"] = "observed"
                p["dom_snapshot"] = digest(dom)
            except Exception:
                p["dom"] = "failed"
        root = list(soups.values())[-1]
        p["locale"] = (root.html or {}).get("lang") or r["headers"].get(
            "content-language"
        )
        canon = root.select("link[rel~=canonical][href]")
        p["canonical"] = None
        if len(canon) == 1 and canon[0]["href"].strip():
            try:
                candidate = urljoin(final, canon[0]["href"])
                origin(candidate)
                p["canonical"] = candidate
            except ValueError:
                pass
        p["microdata"] = {
            src: [
                dict(
                    field=str(t["itemprop"])[:60],
                    value=(
                        t.get("content") or t.get("href") or t.get_text(" ", strip=True)
                    )[:120],
                )
                for t in soup.select("[itemprop]")
                if t["itemprop"] in ("sku", "price", "priceCurrency", "availability")
            ]
            for src, soup in soups.items()
        }
        for a in root.select("a[href]"):
            try:
                link = browser_url(urldefrag(urljoin(final, a["href"]))[0])
                if re.search(
                    r"(?i)(?:cart|checkout|logout|delete|remove|unsubscribe|action=|add.to|order|purchase|payment|buy.now)",
                    unquote(link),
                ):
                    continue
                if origin(safe_target(link)) == base and link not in p["links"]:
                    p["links"].append(link)
            except ValueError:
                continue
            if len(p["links"]) >= 100:
                break
        if manifest:
            file, trail = load(base + "/llms.txt", get, robots)
            body = file["text"].strip()
            p["manifest"] = dict(
                responses=trail,
                result=file.get("error")
                or (
                    "text_candidate"
                    if re.match(r"^#\s+\S", body)
                    and not re.search("<(?:!doctype|html|body)", body, re.I)
                    else "invalid"
                ),
            )
    from .browser_evidence import qualify, add_overflow, coverage

    partial = bool(p.get("browser", {}).get("blocked"))
    if p.get("browser"):
        p["browser"].setdefault("engine", getattr(render, "engine", "chromium"))
        qualify(p["browser"].get("layout"), partial or p["dom"] != "observed")
    p["quality"] = (
        "unavailable"
        if p["error"]
        else "html_fallback"
        if p["dom"] == "failed"
        else "partial_dom"
        if partial
        else "observed_dom"
        if p["dom"] == "observed"
        else "html_only"
    )
    p["diagnostics"] = {
        "robots_error": robots.get("error"),
        "robots_status": robots.get("status"),
        "http_status": r.get("status"),
        "redirect_reason": r.get("redirect_reason") or robots.get("redirect_reason"),
        "timeout_retries": sum("retry_after" in item for item in history + chain),
    }
    channels(p, robots, [x["url"] for x in chain], soups)
    p["modules"] = ["general"]
    if products or (catalog and final in catalog):
        from copy import copy

        from .product import product

        inspect_page(p, {key: copy(soup) for key, soup in soups.items()})
        p["modules"].append("product")
        p["page_kind"] = p["type"]
        product(p, soups, catalog or {})
        if p["type"] == "unknown":
            p["type"] = p["page_kind"]
    else:
        inspect_page(p, soups, retain_elements=retain_elements)
    if p.get("browser") and p["dom"] == "observed":
        html_view = p["observations"]["html"]
        dom_view = p["observations"]["dom"]
        p["browser"]["main_text"] = (
            "lost"
            if not dom_view["characters"] and html_view["characters"]
            else "empty"
            if not dom_view["characters"]
            else "added"
            if not html_view["characters"]
            else "unchanged"
            if html_view["main_digest"] == dom_view["main_digest"]
            else "changed"
        )
        p["browser"]["comparison"] = {
            src: {
                k: v[k]
                for k in ("characters", "excerpt", "link_total", "control_total")
            }
            for src, v in p["observations"].items()
        }
    if p["dom"] == "failed" or partial:
        check(
            p,
            "transport",
            "browser.capture" if "browser" in p else "replay",
            "unknown",
            [evidence("dom", "render", p.get("browser", "failed"))],
            browser_advice(p.get("browser", {})),
            "review",
        )
    if p["error"]:
        check(
            p,
            "transport",
            "read",
            "unknown",
            [
                evidence("http", "error", p["error"]),
                evidence(
                    "http", "robots.txt", robots.get("error") or robots.get("status")
                ),
                evidence("http", "page", r.get("status")),
            ],
            (
                "Check the document encoding and header Content-Type. Save a snapshot in UTF-8 to repeat the audit."
                if "invalid_or_unsupported_charset" in (p["error"], robots.get("error"))
                else "Cross-origin redirect stopped. Verify and authorize the final URL separately, if it is in scope."
                if p["diagnostics"]["redirect_reason"] == "different_origin"
                else "Server refused the request. Stop and check permission with the owner. This does not prove crawler blocking."
                if p["error"] == "refused"
                else "Crawl rules or an unavailable resource stopped loading robots.txt. Confirm the file status with the owner."
                if p["error"] == "crawl_unconfirmed"
                else "Check the URL and load failure reason. Retest after resolving the issue."
            ),
        )
        p["incomplete"] = True
    else:
        p["incomplete"] = p["dom"] == "failed" or partial
    if p.get("browser"):
        p["browser"]["coverage"] = coverage(p)
    add_overflow(p)
    finish(p)
    if p["incomplete"]:
        for profile in p["profiles"].values():
            profile["compliance"] = None
    return p


def discover_map(base, get, robots, queue, skipped, accept_link, limit):
    """Read one index level. Never request off-origin or rejected entries."""
    from xml.etree import ElementTree as ET

    maps = [base + "/sitemap.xml"]
    seen = set(queue)
    omissions = Counter()
    for address in maps:
        if address != maps[0] and len(queue) >= limit:
            omissions["map_limit"] += 1
            continue
        sm, _ = load(address, get, robots)
        if sm.get("error"):
            skipped.append(["sitemap", sm["error"]])
            if sm["error"] == "refused":
                break
            continue
        try:
            if "<!DOCTYPE" in sm["text"]:
                raise ValueError()
            root = ET.fromstring(sm["text"])
            tag = root.tag.split("}")[-1]
            if tag not in {"urlset", "sitemapindex"}:
                raise ValueError()
        except (ValueError, ET.ParseError):
            skipped.append(["sitemap", "invalid"])
            continue
        index = tag == "sitemapindex"
        if index and address != maps[0]:
            skipped.append(["sitemap", "nested_index"])
            continue
        for item in root.findall("{*}sitemap" if index else "{*}url"):
            link = browser_url((item.findtext("{*}loc") or "").strip())
            try:
                if (
                    len(link) > 2048
                    or origin(safe_target(link)) != base
                    or (accept_link and not accept_link(link))
                ):
                    raise ValueError()
            except ValueError:
                omissions["map_excluded"] += 1
                continue
            if index:
                if link in maps:
                    continue
                if len(maps) >= 4:
                    omissions["map_limit"] += 1
                else:
                    maps.append(link)
            elif link not in seen:
                seen.add(link)
                if len(queue) >= limit:
                    omissions["map_page_limit"] += 1
                else:
                    queue.append(link)
    skipped.extend([reason, count] for reason, count in omissions.items())


def site(
    urls,
    get=fetch,
    catalog=None,
    render=None,
    discover=False,
    sitemap=False,
    manifest=False,
    products=False,
    topics=None,
    retain_context=False,
    *,
    limit=50,
    accept_link=None,
    on_page=None,
):
    if not 1 <= limit <= 50:
        raise ValueError("page limit")
    base = origin(urls[0])
    if any(origin(u) != base for u in urls):
        raise ValueError("mixed origins")
    pair = load(base + "/robots.txt", get)
    queue = list(dict.fromkeys(urls))
    skipped = []
    if sitemap:
        discover_map(base, get, pair[0], queue, skipped, accept_link, limit)
    pages = []
    for u in queue:
        if len(pages) >= limit:
            break
        if on_page:
            on_page(len(pages) + 1, u)
        p = page(u, get, catalog, render, pair, manifest and not pages, products)
        pages.append(p)
        if p.get("error") == "refused" or (
            isinstance(p["manifest"], dict) and p["manifest"]["result"] == "refused"
        ):
            if len(queue) > len(pages):
                skipped.append(["refused", len(queue) - len(pages)])
            break
        if discover:
            queue.extend(
                v
                for v in p["links"]
                if v not in queue and (accept_link is None or accept_link(v))
            )
    if (
        not any(reason == "refused" for reason, _ in skipped)
        and len(queue) > limit
        and len(pages) == limit
    ):
        skipped.append(["limit", len(queue) - limit])
    crosscheck(pages)
    return report(pages, skipped, topics, retain_context=retain_context)


def report(pages, skipped=None, topics=None, *, retain_context=False):
    def blocked(p):
        return any(s["blockers"] for s in p["profiles"].values())

    products = [p for p in pages if p["type"] == "product"]
    affected = Counter(
        r["rule_id"] for p in pages for r in p["checks"] if r["status"] == "fail"
    )
    sample = [p["requested_url"] for p in pages]
    for p in pages:
        p["template"] = re.sub(r"[^/]+$", "{item}", urlsplit(p["final_url"]).path)
    run = dict(
        **VERSION,
        run_at=now(),
        sample=sample,
        sample_version=digest(sample),
        pages=pages,
        skipped=skipped or [],
        summary=dict(
            selected=len(pages),
            quality=dict(Counter(p["quality"] for p in pages)),
            affected_urls_by_rule=dict(affected.most_common()),
            read=sum(not p["error"] for p in pages),
            products=len(products),
            blocked_products=sum(map(blocked, products)),
            blocked_pages=sum(map(blocked, pages)),
            templates=dict(Counter(p["template"] for p in pages)),
            locales=dict(Counter(p["locale"] or "unknown" for p in pages)),
            errors=dict(Counter(p["error"] for p in pages if p["error"])),
        ),
    )
    if any(p.get("browser") for p in pages):
        from .browser_evidence import coverage

        run["summary"]["browser_coverage"] = dict(Counter(coverage(p) for p in pages))
    if retain_context:
        from .evidence import collect

        run["context_blocks"] = collect(pages)
    return overview(run, [] if topics is None else topics)


def compare(run, before):
    if run.get("study") and before.get("study"):
        from .study import trends

        run["study"]["trends"] = trends(run["study"], before["study"])
    old = {
        (
            p["requested_url"],
            p["final_url"],
            p["entity_key"],
            p["dom"],
            p["rules_version"],
        ): p
        for p in before["pages"]
    }
    changes = []
    matched = []
    for p in run["pages"]:
        other = old.get(
            (
                p["requested_url"],
                p["final_url"],
                p["entity_key"],
                p["dom"],
                p["rules_version"],
            )
        )
        if (
            not other
            or p.get("browser", {}).get("mode") != other.get("browser", {}).get("mode")
            or p.get("browser", {}).get("engine", "chromium")
            != other.get("browser", {}).get("engine", "chromium")
            or p.get("browser", {}).get("plan") != other.get("browser", {}).get("plan")
            or p.get("browser", {}).get("viewport")
            != other.get("browser", {}).get("viewport")
            or p.get("modules") != other.get("modules")
            or p["incomplete"]
            or other["incomplete"]
            or p["locale"] != other["locale"]
            or p.get("context") != other.get("context")
        ):
            continue
        matched.append(p["requested_url"])
        rules = {r["rule_id"]: r for r in other["checks"]}
        for r in p["checks"]:
            if (
                r["rule_id"].startswith("site.")
                and before["sample_version"] != run["sample_version"]
            ):
                continue
            prior = rules.get(r["rule_id"])
            if prior and prior["status"] != r["status"]:
                changes.append(
                    dict(
                        url=p["requested_url"],
                        rule=r["rule_id"],
                        before=prior["status"],
                        after=r["status"],
                        previous_evidence=prior["evidence"],
                        current_evidence=r["evidence"],
                    )
                )
    run["comparison"] = dict(
        matched=matched,
        unmatched=[u for u in run["sample"] if u not in matched],
        removed=[u for u in before["sample"] if u not in run["sample"]],
    )
    run["topic_changes"] = []
    if (
        len(matched) == len(run["pages"])
        and before.get("questions_version") == run["questions_version"]
        and before["sample_version"] == run["sample_version"]
    ):
        run["topic_changes"] = [
            dict(question=x["question"], before=x["status"], after=y["status"])
            for x, y in zip(before.get("questions", []), run["questions"])
            if x["status"] != y["status"]
        ]
    return changes
