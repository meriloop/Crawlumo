"""Observe a fresh headless browser from before navigation. Trusted sites only."""

from collections import Counter
import re
from time import monotonic
from urllib.parse import urlsplit

from . import scan
from .signals import browser_url
from .browser_evidence import qualify
from .responsive import MEASURE, PROFILES, assess


def validate(url, origins):
    from .mcp_server import eligible

    if scan.origin(url) not in origins or not eligible(url) or not url.isascii():
        raise ValueError(
            "Configure --observe-origin for this trusted site and use a plain URL"
        )
    scan.safe_target(url)
    if not scan.loopback(url):
        scan.validate_public(url)


def purpose(url, kind, host):
    """Use narrow endpoint and resource-type matches. Never export request URLs."""
    u = urlsplit(url)
    if u.hostname == host:
        if kind in {"xhr", "fetch"} and u.path in {"/cart.js", "/cart.json"}:
            return "cart_state"
        if u.path.startswith("/cdn/shopifycloud/checkout-web/assets/"):
            return "checkout_asset"
        return "unclassified"
    if u.scheme != "https" or u.port not in {None, 443}:
        return "unclassified"
    if (u.hostname, u.path, kind) == ("shop.app", "/pay/hop", "document"):
        return "payment_frame"
    if u.hostname == "extensions.shopifycdn.com" and u.path.startswith(
        "/shopifycloud/checkout-web/assets/"
    ):
        return "checkout_asset"
    if (
        u.hostname == "q.stripe.com"
        and u.path == "/csp-report"
        and kind in {"other", "ping"}
    ):
        return "policy_report"
    if (
        kind == "fetch"
        and u.hostname == "storage.googleapis.com"
        and u.path.startswith("/unicornstudio-production/embeds/")
    ):
        return "visual_embed"
    if kind == "script" and (u.hostname, u.path) in {
        ("bat.bing.com", "/bat.js"),
        ("www.redditstatic.com", "/ads/pixel.js"),
        ("snap.licdn.com", "/li.lms-analytics/insight.min.js"),
        ("static.ads-twitter.com", "/uwt.js"),
    }:
        return "ad_script"
    if (
        kind == "script"
        and u.hostname == "www.googletagmanager.com"
        and u.path in {"/gtm.js", "/gtag/js", "/gtag/destination"}
    ):
        return "tag_manager"
    if kind in {"fetch", "xhr"} and (u.hostname, u.path) in {
        ("cdn.attn.tv", "/attentive/dtag.js"),
        ("events.attentivemobile.com", "/shp-pixel"),
        ("pixel-config.reddit.com", "/p"),
    }:
        return "marketing_tag"
    if (
        kind in {"fetch", "xhr", "image", "ping"}
        and u.hostname == "www.google.com"
        and u.path.startswith("/ccm/conversion/")
    ):
        return "conversion_event"
    if kind == "image" and u.hostname in {
        "s.ml-attr.com",
        "id.rlcdn.com",
        "px.ads.linkedin.com",
        "match.adsrvr.org",
    }:
        return "pixel_host"
    if kind in {"image", "fetch", "xhr", "ping"}:
        if u.hostname in {
            "www.google.com",
            "www.google.ro",
            "googleads.g.doubleclick.net",
            "stats.g.doubleclick.net",
        } and u.path.startswith(("/pagead/", "/ads/", "/ccm/collect", "/g/collect")):
            return "ad_endpoint"
        if u.hostname in {
            "www.google-analytics.com",
            "region1.google-analytics.com",
            "region1.analytics.google.com",
        } and u.path in {"/collect", "/g/collect", "/j/collect"}:
            return "analytics_endpoint"
    return "unclassified"


def impact(reasons, events, extra_http=False):
    critical = set(reasons) & {
        "document_status",
        "unexpected_url",
        "no_measurement",
        "possible_error_page",
        "empty_text",
        "missing_styles",
        "timeout",
        "browser_error",
    }
    review = (
        set(reasons)
        - critical
        - {"http_errors", "transport_errors", "pending", "resource_http_errors"}
    )
    minor = set()
    if extra_http:
        review.add("unmatched_http_error")
    if not events and set(reasons) & {
        "http_errors",
        "transport_errors",
        "pending",
        "resource_http_errors",
    }:
        review.add("unclassified_network")
    for item in events:
        tag = item["purpose"]
        if tag in {
            "ad_script",
            "policy_report",
            "conversion_event",
            "marketing_tag",
            "pixel_host",
            "ad_endpoint",
            "analytics_endpoint",
            "replaced_visual_request",
            "recovered_media",
            "cart_read_recovered",
        }:
            minor.add(tag)
        else:
            review.add(item["resource"] if tag == "unclassified" else tag)
    level = (
        "critical"
        if critical
        else "review"
        if review
        else "secondary"
        if minor
        else "clear"
    )
    return dict(
        follow_up=(
            [
                "A detached frame left an unfinished request. The same scene asset finished in a live replacement frame. Page text and control geometry were stable. Animation playback was not tested."
            ]
            if "replaced_visual_request" in minor
            else []
        )
        + [
            note
            for key, note in (
                (
                    "visual_embed",
                    "Check the embedded visual separately. An unfinished scene request does not establish a page or form failure.",
                ),
                (
                    "cart_state",
                    "Check cart state in a sandbox before relying on item counts.",
                ),
                (
                    "payment_frame",
                    "Verify the payment integration in test mode. A frame error alone does not establish checkout failure.",
                ),
                (
                    "checkout_asset",
                    "Check whether checkout needs this asset or only preloads it.",
                ),
                (
                    "tag_manager",
                    "Review configured tags before assuming the container only supplies analytics.",
                ),
            )
            if key in review
        ],
        level=level,
        critical=sorted(critical),
        review=sorted(review),
        secondary=sorted(minor),
        evidence=events,
    )


LINKS = r"""() => {
  const out = {};
  for (const a of document.querySelectorAll("a[href]")) {
    let u;
    try { u=new URL(a.href); } catch { continue; }
    if (u.origin!==location.origin) continue;
    const kind = /(^|\/)products\/[^/]/.test(u.pathname) ? "product" :
      /(^|\/)pricing\/?$/.test(u.pathname) ? "pricing" : null;
    if(!kind) continue;
    const rect=a.getBoundingClientRect();
    if(rect.width<2 || rect.height<2 || getComputedStyle(a).visibility!=="visible") continue;
    const v=out[kind] ||= {rendered:0,in_view:0,center_reachable:0};
    v.rendered++;
    const x=rect.left+rect.width/2, y=rect.top+rect.height/2;
    if(x<0 || x>=innerWidth || y<0 || y>=innerHeight) continue;
    v.in_view++;
    if(a.contains(document.elementFromPoint(x,y))) v.center_reachable++;
  }
  return out;
}"""


# Compare the top document locally. Never include the digest or field values in reports.
SURFACE = """async () => {
 if(!document.body || !globalThis.crypto?.subtle) return null;
 const text=document.body.innerText.trim();
 if(!text || text.length>500000) return null;
 const controls=[];
 let hits=0;
 for(const e of document.querySelectorAll('a[href],button,input,textarea,select,[role=button]')){
   const r=e.getBoundingClientRect();
   if(r.width<2 || r.height<2 || r.right<=0 || r.left>=innerWidth ||
      e.closest('[hidden],[inert]') || !e.checkVisibility({opacityProperty:true,visibilityProperty:true}))continue;
   const x=r.x+r.width/2, y=r.y+r.height/2;
   const hit=x>=0 && x<innerWidth && y>=0 && y<innerHeight && e.contains(document.elementFromPoint(x,y));
   if(hit && !e.matches(':disabled,[aria-disabled=true]'))hits++;
   controls.push([e.tagName,e.getAttribute('aria-label'),e.getAttribute('href'),e.disabled,hit,
       ...[r.x,r.y,r.width,r.height].map(Math.round)]);
   if(controls.length>1000)return null;
 }
 if(!hits)return null;
 const root=document.documentElement;
 const bytes=new TextEncoder().encode(JSON.stringify([text,controls,root.scrollWidth,root.scrollHeight]));
 return Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',bytes)));
}"""


def visual_child(request, host):
    """Only the direct cross-site scene frame can supply these optional requests."""
    if getattr(request, "method", None) != "GET" or host == "www.unicorn.studio":
        return False
    url = urlsplit(request.url)
    if not (
        purpose(request.url, request.resource_type, host) == "visual_embed"
        or (
            request.resource_type == "script"
            and url.netloc == "www.unicorn.studio"
            and url.scheme == "https"
            and url.path == "/unicornStudio.umd.js"
        )
    ):
        return False
    try:
        frame = request.frame
        parent = frame.parent_frame
        source = urlsplit(frame.url)
        return bool(
            parent
            and parent.parent_frame is None
            and urlsplit(parent.url).hostname == host
            and source.scheme == "https"
            and source.netloc == "www.unicorn.studio"
            and source.path.startswith("/embed/")
            and not frame.is_detached()
        )
    except Exception:
        # Requests from workers and navigating frames may have no frame owner.
        return False


def scene_asset(request):
    # Compare scene and resource identity in memory only. Preserve every query
    # except a single millisecond version parameter on the scene asset.
    url = urlsplit(request.url)
    if url.hostname == "storage.googleapis.com" and re.fullmatch(
        r"v=[0-9]{13}", url.query
    ):
        url = url._replace(query="")
    return request.frame.url, request.resource_type, url


class Recorder:
    def __init__(self, page, url):
        self.host = urlsplit(url).hostname
        self.pending = set()
        self.visual_requests = {}
        self.visual_ok = set()
        self.visual_finished = set()
        self.issues = {}
        self.loaded_styles = set()
        self.cart_success = set()
        self.cart_aborted = set()
        self.cart_retried = set()
        self.started = Counter()
        self.http = Counter()
        self.failed = Counter()
        self.js = Counter()
        self.console = 0
        self.statuses = Counter()
        page.on("request", self.start)
        page.on("response", self.response)
        page.on("requestfinished", self.finish)
        page.on("requestfailed", self.failure)
        page.on("pageerror", self.exception)
        page.on("console", self.message)

    def label(self, request):
        party = (
            "same_host" if urlsplit(request.url).hostname == self.host else "other_host"
        )
        return party + "/" + request.resource_type

    def start(self, request):
        self.started[self.label(request)] += 1
        self.pending.add(request)
        if visual_child(request, self.host):
            self.visual_requests[request] = scene_asset(request)

    def response(self, response):
        self.statuses[str(response.status)] += 1
        if response.status == 200 and response.request in self.visual_requests:
            self.visual_ok.add(response.request)
        if (
            response.status == 200
            and response.request.method == "GET"
            and response.request.url in self.cart_aborted
            and "json" in response.headers.get("content-type", "").lower()
            and purpose(response.request.url, response.request.resource_type, self.host)
            == "cart_state"
        ):
            self.cart_success.add(response.request)
        if response.status >= 400:
            self.issues[response.request] = str(response.status)
            self.http[f"{self.label(response.request)} {response.status}"] += 1

    def finish(self, request):
        self.pending.discard(request)
        if request in self.visual_ok:
            self.visual_finished.add(request)
        if request in self.cart_success and request.url in self.cart_aborted:
            self.cart_retried.add(request.url)
        if request.resource_type == "stylesheet" and request not in self.issues:
            self.loaded_styles.add(request.url)

    def measure(self, page):
        raw = page.evaluate(MEASURE, True)
        if not raw:
            return None
        # A failed link can still expose a CSSStyleSheet object in Chromium.
        failed = {
            r.url for r in self.issues if r.resource_type == "stylesheet"
        } - self.loaded_styles
        if failed:
            active = page.evaluate("""() => Array.from(document.querySelectorAll('link[rel~="stylesheet" i]'))
              .filter(n=>!n.disabled && !n.relList.contains('alternate') && matchMedia(n.media||'all').matches)
              .map(n=>n.href)""")
            raw["missingStyles"] = max(
                raw["missingStyles"], len(failed.intersection(active))
            )
        media_only = (
            not raw["metrics"]["characters"]
            and raw["metrics"]["headings"]
            and page.evaluate("""() => {
          const main = document.querySelector('main,[role=main],article');
          if (!main) return false;
          return [...main.querySelectorAll('img,iframe,video')].some(el=>{
            const rect=el.getBoundingClientRect();
            return rect.width>=120 && rect.height>=80 && rect.right>0 && rect.left<innerWidth
              && !el.closest('[hidden],[inert]') && getComputedStyle(el).visibility==='visible'
              && (!el.checkVisibility || el.checkVisibility({opacityProperty:true,visibilityProperty:true}))
              && (el.tagName==='IMG' ? el.complete && el.naturalWidth>0 : /^https?:/.test(el.currentSrc || el.src));
          });
        }""")
        )
        return navigation_layout(raw, media_only=bool(media_only))

    def failure(self, request):
        self.pending.discard(request)
        code = request.failure or ""
        if code not in {
            "net::ERR_ABORTED",
            "net::ERR_FAILED",
            "net::ERR_BLOCKED_BY_ORB",
            "net::ERR_BLOCKED_BY_RESPONSE",
            "net::ERR_TIMED_OUT",
            "csp",
        }:
            code = "other"
        if (
            code == "net::ERR_ABORTED"
            and purpose(request.url, request.resource_type, self.host) == "cart_state"
            and request.method == "GET"
        ):
            self.cart_aborted.add(request.url)
            self.cart_retried.discard(request.url)
            self.cart_success = {r for r in self.cart_success if r.url != request.url}
        self.issues.setdefault(request, code)
        self.failed[self.label(request) + " " + code] += 1

    def exception(self, error):
        kind = getattr(error, "name", None)
        self.js[
            kind
            if kind in ("TypeError", "ReferenceError", "SyntaxError", "RangeError")
            else "Error"
        ] += 1

    def message(self, message):
        if message.type == "error":
            self.console += 1

    def replaced_scene(self, request):
        key = self.visual_requests.get(request)
        if not key or not request.frame.is_detached():
            return False
        return any(
            self.visual_requests[other] == key
            and other not in self.issues
            and other.frame.url == key[0]
            and visual_child(other, self.host)
            for other in self.visual_finished
        )

    def evidence(self, recovered, stable_surface=False):
        counter = Counter()
        for req in self.pending | self.issues.keys():
            outcome = self.issues.get(req, "pending")
            tag = purpose(req.url, req.resource_type, self.host)
            if (
                req.resource_type == "media"
                and outcome == "net::ERR_ABORTED"
                and req.url in recovered
            ):
                tag = "recovered_media"
            if (
                tag == "cart_state"
                and outcome == "net::ERR_ABORTED"
                and req.method == "GET"
                and req.url in self.cart_retried
            ):
                tag = "cart_read_recovered"
            if stable_surface and outcome == "pending" and self.replaced_scene(req):
                tag = "replaced_visual_request"
            counter[(self.label(req), outcome, tag)] += 1
        return [
            dict(resource=k[0], outcome=k[1], purpose=k[2], count=n)
            for k, n in sorted(counter.items())
        ]

    def snapshot(self):
        return dict(
            requests=dict(self.started),
            statuses=dict(self.statuses),
            http_errors=dict(self.http),
            transport_errors=dict(self.failed),
            pending=dict(Counter(self.label(r) for r in self.pending)),
            uncaught_js=dict(self.js),
            console_errors=self.console,
        )


def navigation_layout(data, *, media_only=False):
    """Evaluate live geometry independently of request failures."""
    m = data["metrics"]
    viewport = [m["width"], data["height"]]
    layout = assess(m, tuple(viewport))
    if not layout or not m["scroll"] or not data["height"]:
        return None
    del layout["fingerprints"]
    if media_only and not m["characters"]:
        for row in layout["checks"]:
            if row["rule"] == "main_text":
                row["evidence"]["media_with_heading"] = True
                row["advice"] = (
                    "Visible media with a heading but no text in the main region. Check for a useful description or transcript. Playback was not tested."
                )
    reasons = [
        name
        for name, value in (
            ("resource_http_errors", data["httpErrors"]),
            ("possible_error_page", data["blocked"]),
            ("loading", not data["ready"]),
            ("empty_text", not m["characters"] and not media_only),
            ("missing_styles", data["missingStyles"]),
            ("broken_images", data["brokenImages"]),
        )
        if value
    ]
    uncertain = any(reason != "resource_http_errors" for reason in reasons)
    qualify(layout, uncertain)
    return dict(
        reasons=reasons,
        viewport=viewport,
        layout=layout,
        layout_state="uncertain" if uncertain else "measured",
        http_errors=data["httpErrors"],
    )


def classify(network, status, matches, layout, loaded, events=()):
    reasons = [
        name
        for name in ("http_errors", "transport_errors", "pending", "uncaught_js")
        if network[name]
    ]
    if status != 200:
        reasons.append("document_status")
    if not matches:
        reasons.append("unexpected_url")
    if not loaded:
        reasons.append("load_timeout")
    if layout is None:
        reasons.append("no_measurement")
    else:
        reasons.extend(layout["reasons"])
    extra_http = bool(
        layout and layout.get("http_errors", 0) > sum(network["http_errors"].values())
    )
    assessment = impact(reasons, list(events), extra_http)
    return dict(
        strict_complete=not reasons,
        complete=assessment["level"] in {"clear", "secondary"},
        impact=assessment,
        reasons=reasons,
        network=network,
        console_clean=not network["console_errors"],
    )


def launch(api):
    from playwright.sync_api import Error

    for channel in ("msedge", "chrome", None):
        try:
            return api.chromium.launch(
                channel=channel, headless=True, timeout=12000
            ), channel or "chromium"
        except Error:
            continue
    raise ValueError("Install Edge or Chrome, or run playwright install chromium")


def observe(url, view, origins, expected=None, *, target=None, label=None, retry=False):
    from .navigation_actions import retry_reason

    result = _attempt(url, view, origins, expected, target, label)
    reason = retry_reason(result) if retry else None
    if reason:
        try:
            second = _attempt(url, view, origins, expected, target, label)
        except (ValueError, OSError):
            result["retry"] = dict(reason=reason, outcome="unavailable")
            return result
        result["retry"] = dict(
            reason=reason,
            attempt=second,
            outcome="recovered"
            if second["final"]["complete"]
            and second.get("after_actions", second["final"])["complete"]
            and (
                not target or second.get("interaction", {}).get("state") == "reachable"
            )
            else "unresolved",
        )
    return result


def _attempt(url, view, origins, expected, target, label):
    validate(url, origins)
    if expected:
        validate(expected, origins)
        if scan.origin(expected) != scan.origin(url):
            raise ValueError("Expected URL must share the same origin")
    try:
        from playwright.sync_api import sync_playwright, Error, TimeoutError
    except ImportError:
        raise ValueError("Install Crawlumo with the mcp and browser extras") from None
    w, h = PROFILES[view]
    with sync_playwright() as api:
        browser, engine = launch(api)
        try:
            ctx = browser.new_context(
                viewport=dict(width=w, height=h),
                has_touch=view != "desktop",
                is_mobile=view != "desktop",
                accept_downloads=False,
            )
            page = ctx.new_page()
            recorder = Recorder(page, url)
            start = monotonic()
            result = dict(
                url=url,
                view=view,
                engine=engine,
                version=browser.version,
                acquisition="headless_navigation",
                requested_viewport=[w, h],
            )
            response = page.goto(url, wait_until="domcontentloaded", timeout=25000)
            status = response.status if response else None
            result["status"] = status

            reference = None

            def sample(loaded):
                nonlocal reference
                matches = page.url in (browser_url(url), browser_url(expected))
                layout = recorder.measure(page) if matches else None
                recovered = set()
                if matches and any(
                    req.resource_type == "media" for req in recorder.issues
                ):
                    recovered = set(
                        page.evaluate("""() => Array.from(document.querySelectorAll('video,audio'))
                        .filter(n=>!n.error && n.readyState>=2 && n.currentSrc)
                        .map(n=>n.currentSrc).slice(0,100)""")
                    )
                links = page.evaluate(LINKS) if layout else {}
                stable = False
                if (
                    layout
                    and loaded
                    and any(req in recorder.visual_requests for req in recorder.pending)
                ):
                    current = page.evaluate(SURFACE)
                    stable = bool(current and current == reference)
                    reference = current
                record = classify(
                    recorder.snapshot(),
                    status,
                    matches,
                    layout,
                    loaded,
                    recorder.evidence(recovered, stable),
                )
                record["link_samples"] = links
                record["elapsed_ms"] = round((monotonic() - start) * 1000)
                record["redirected"] = page.url != browser_url(url)
                if layout:
                    record["layout"] = layout["layout"]
                    record["layout_state"] = layout["layout_state"]
                    record["viewport"] = layout["viewport"]
                return record

            try:
                page.wait_for_load_state("load", timeout=8000)
                loaded = True
            except TimeoutError:
                loaded = False
            page.wait_for_timeout(2200)
            result["baseline"] = sample(loaded)
            page.wait_for_timeout(8500)
            if not loaded:
                try:
                    page.wait_for_load_state("load", timeout=100)
                    loaded = True
                except TimeoutError:
                    pass
            result["final"] = sample(loaded)
            if (
                target
                and result["final"]["impact"]["level"] != "critical"
                and page.url in (browser_url(url), browser_url(expected))
            ):
                from .navigation_actions import explore_target

                result["interaction"] = explore_target(
                    page, target, label, pending=recorder.pending
                )
                try:
                    result["after_actions"] = sample(loaded)
                except Error:
                    result["interaction"]["state"] = "measurement_failed"
            return result
        except Error as exc:
            result_error = (
                "timeout" if isinstance(exc, TimeoutError) else "browser_error"
            )
            return dict(
                url=url,
                view=view,
                engine=engine,
                acquisition="headless_navigation",
                error=result_error,
                final=dict(
                    complete=False,
                    strict_complete=False,
                    impact=impact([result_error], []),
                    reasons=[result_error],
                    network=recorder.snapshot() if "recorder" in locals() else {},
                ),
            )
        finally:
            browser.close()


def render(audit):
    """Render either one MCP navigation observation or a set of profiles."""
    from html import escape
    import json

    rows = audit.get("profiles") or {audit.get("view"): audit}
    if not isinstance(rows, dict) or not set(rows).issubset(PROFILES):
        raise ValueError("Invalid navigation profiles")
    heading = "Crawlumo / Navigation"
    blocks = [heading, "Page: " + str(audit["url"])]
    for name, row in rows.items():
        retry = row.get("retry", {})
        attempts = [("First navigation", row)]
        if retry:
            blocks.append(
                f"{name.title()} retry: {retry['reason']} / {retry['outcome']}. The first result is retained."
            )
            if retry.get("attempt"):
                attempts.append(("Retry", retry["attempt"]))
        for attempt_name, row in attempts:
            blocks.append(
                name.title() + " / " + str(row["engine"]) + " / " + attempt_name
            )
            if row.get("interaction"):
                log = row["interaction"]
                steps = ["Target center: " + log["state"]]
                for event in log["events"]:
                    details = " · ".join(
                        key
                        for key in ("scrolled", "discovery_scroll", "close_attempted")
                        if event.get(key)
                    )
                    if wait := event.get("requests"):
                        details = f"New pending requests: {wait['initial']} to {wait['remaining']} after {wait['wait_ms']} ms"
                    steps.append(
                        f"{event['step']} · {event.get('target', 'unknown')} · {event['state']} · y={event.get('y', '?')} {details}"
                    )
                blocks.append(chr(10).join(steps))
            for stage in ("baseline", "final", "after_actions"):
                if stage not in row:
                    continue
                point = row[stage]
                assessment = point.get("impact", {})
                level = assessment.get("level", "legacy")
                summary = {
                    "clear": "Complete",
                    "secondary": "Complete with secondary issues",
                    "review": "Needs review",
                    "critical": "Blocked",
                }.get(level, "Complete" if point["complete"] else "Incomplete")
                lines = [
                    stage.replace("_", " ").title() + " — " + summary,
                    "Strict completion: "
                    + (
                        "yes"
                        if point.get("strict_complete", point["complete"])
                        else "no"
                    ),
                    "HTTP " + str(row.get("status", "unknown")),
                    "Layout: " + point.get("layout_state", "unknown"),
                    "Reasons: " + (", ".join(point["reasons"]) or "none"),
                ]
                for kind, counts in point.get("link_samples", {}).items():
                    lines.append(
                        f"{kind.title()} link centers reachable in viewport: {counts['center_reachable']}/{counts['in_view']} ({counts['rendered']} rendered). No target click performed."
                    )
                    if counts["in_view"] == 0:
                        lines.append(
                            "No link center in this viewport. Scroll before testing interaction."
                        )
                    elif counts["center_reachable"] == 0:
                        lines.append(
                            "All sampled centers are obscured or unresponsive. Check overlays and hit areas before blaming a request."
                        )
                lines.extend(assessment.get("follow_up", []))
                for tier in ("critical", "review", "secondary"):
                    if assessment.get(tier):
                        lines.append(tier.title() + ": " + ", ".join(assessment[tier]))
                for item in assessment.get("evidence", []):
                    lines.append(
                        f"{item['count']} x {item['resource']} / {item['outcome']} / {item['purpose']}"
                    )
                if level == "review":
                    lines.append(
                        "Check the affected route or control before attributing this to the site. Unknown requests are not assumed optional."
                    )
                elif level == "secondary":
                    lines.append(
                        "No layout blocker was observed. Check tracking or media separately if it matters to this task."
                    )
                elif level == "critical":
                    lines.append(
                        "Resolve the document or rendering blocker before relying on this capture."
                    )
                for key, counts in point["network"].items():
                    lines.append(
                        key.replace("_", " ")
                        + ": "
                        + json.dumps(counts, sort_keys=True)
                    )
                for check in point.get("layout", {}).get("checks", []):
                    lines.append(
                        check["rule"]
                        + " / "
                        + check["status"]
                        + " / "
                        + json.dumps(check["evidence"], sort_keys=True)
                    )
                blocks.append(chr(10).join(lines))
    blocks.append(
        "Completion covers the observation window only. Console messages can include network errors. Crawler access and later interactions were not tested."
    )
    body = (chr(10) * 2).join(blocks)
    return dict(
        markdown=chr(10).join("    " + line for line in body.splitlines()),
        html="""<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Crawlumo Navigation</title><style>body{max-width:960px;margin:5vw auto;background:#f3f4fb;color:#232039;font:16px/1.55 system-ui}article{white-space:pre-wrap;overflow-wrap:anywhere;padding:16px 22px;margin:12px;border-radius:18px;background:white}article:first-child{font-size:26px;background:#453980;color:white}</style>"""
        + "".join("<article>" + escape(b) + "</article>" for b in blocks)
        + "</html>",
    )
