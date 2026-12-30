"""Isolated browser observation. HTTP reads stay behind the MCP reader."""

import asyncio
from contextlib import asynccontextmanager
import threading
import json
import os
import re
import subprocess
import sys
import time
from collections import Counter
from urllib.parse import urldefrag, urlsplit
import httpx

from . import scan
from .policy import policy
from .interactions import explore

from .responsive import MEASURE, PROFILES as SIZES, assess


class Resources:
    def __init__(self, base, robots, get, plan, pooled=False):
        self.base = base
        self.rules = {base: robots}
        self.get = get
        self.plan = plan
        self.loaded = Counter()
        self.lock = threading.Lock()
        self.attempts = 0
        self.pooled = pooled
        self.retries = 0
        self.clients = {}
        self.robots_status = {}
        self.rule_lock = threading.Lock()
        self.local_reason = threading.local()

    def reject(self, reason):
        self.local_reason.value = reason
        return None

    def resolve(self, link, kind):
        try:
            response = self.read(link, kind)
        except ValueError as exc:
            return None, {
                "private URL": "sensitive_url",
                "not a read-only target": "unsafe_action",
            }.get(str(exc), "invalid_url")
        if response is None:
            return None, self.local_reason.value
        return response, response.get("error")

    def asset(self, link):
        key = (threading.get_ident(), scan.resource_origin(link))
        if key not in self.clients:
            self.clients[key] = httpx.Client(trust_env=False, timeout=8)
        return scan.fetch(link, asset=True, client=self.clients[key])

    def reserve(self):
        with self.lock:
            if self.attempts >= self.plan.get("limit", 32):
                return False
            self.attempts += 1
            return True

    def read(self, link, kind):
        from .mcp_server import eligible

        dest = (
            scan.resource_origin(link)
            if kind in ("script", "stylesheet")
            else scan.origin(scan.safe_target(link))
        )
        url = urlsplit(link)
        external = dest != self.base
        if external:
            if dest not in self.plan["assets"] or not dest.startswith("https://"):
                return self.reject("origin_not_allowed")
            if kind not in ("script", "stylesheet", "font", "image"):
                return self.reject("external_data")
        if not eligible(link.split("?")[0]) or len(link) > 2048:
            return self.reject("path_policy")
        if url.query:
            pagination = (
                not external
                and self.plan["steps"]
                and kind in ("fetch", "xhr")
                and re.fullmatch(r"page=[1-9][0-9]?", url.query)
            )
            version = (
                (
                    kind in ("script", "stylesheet")
                    or (
                        not external
                        and kind in ("xhr", "fetch")
                        and "/assets/" in url.path
                        and url.path.endswith((".js", ".mjs"))
                    )
                )
                and url.path.endswith((".js", ".mjs", ".css"))
                and re.fullmatch(
                    r"(?:(?:v|ver|version)=[0-9a-fA-F.]{1,32}|[0-9]{8,20})", url.query
                )
            )
            deployment = (
                not external
                and kind in ("script", "stylesheet")
                and url.path.endswith((".js", ".mjs", ".css"))
                and re.fullmatch(r"dpl=[a-zA-Z0-9_-]{8,32}", url.query)
            )
            locale = (
                not external
                and kind in ("xhr", "fetch")
                and re.fullmatch(
                    r"(?:src=[a-zA-Z_-]{1,16}&)?locale=[a-z]{2}[-_][a-zA-Z]{2}",
                    url.query,
                )
            )
            fonts = (
                not external
                and kind == "stylesheet"
                and url.path.endswith("/fonts")
                and len(url.query) <= 256
                and re.fullmatch(
                    r"families=(?:[a-zA-Z0-9+,.:;|_-]|%20|%2[Cc]|%3[Aa]|%7[Cc])+",
                    url.query,
                )
            )
            if not (pagination or version or deployment or fonts or locale):
                return self.reject("query_policy")
        if dest not in self.rules:
            with self.rule_lock:
                if dest not in self.rules:
                    self.rules[dest] = scan.load(dest + "/robots.txt", scan.fetch)[0]
        if external:
            record = self.rules[dest]
            self.robots_status[dest] = {
                "http_status": record.get("status"),
                "error": record.get("error"),
            }
        rule = policy(self.rules[dest], link, "Crawlumo")[0]
        if rule != "pass":
            return self.reject("robots_denied" if rule == "fail" else "robots_unknown")
        if not self.reserve():
            return self.reject("request_limit")
        if self.pooled and not scan.loopback(link):
            result = scan.request(link, self.asset)
            if (
                result.get("error") in ("timeout", "network")
                and kind in ("script", "stylesheet")
                and self.reserve()
            ):
                self.retries += 1
                result = scan.request(link, self.asset)
            return result
        if external:
            return scan.request(link, lambda u: scan.fetch(u, asset=True))
        if url.query:
            return scan.request(
                link, scan.local_fetch if scan.loopback(link) else scan.fetch
            )
        return scan.request(link, self.get)


def include_resource(kind, link, base, assets):
    if kind in ("script", "stylesheet", "fetch", "xhr"):
        return True
    if kind not in ("font", "image") or not assets:
        return False
    if not link.startswith(base + "/"):
        return any(link.startswith(origin + "/") for origin in assets)
    return (
        kind == "font"
        and base in assets
        and base.startswith("https://")
        and link.lower().endswith((".woff", ".woff2"))
    )


def script_kind(exc):
    # Do not export arbitrary error messages or stacks from pages.
    name = getattr(exc, "name", "")
    message = str(exc).lower()
    if "is not defined" in message:
        return "missing_identifier"
    if "is not a function" in message:
        return "missing_function"
    if "failed to fetch" in message or "load failed" in message:
        return "fetch_failed"
    if "cannot read properties" in message:
        return "missing_object"
    return (
        name
        if name
        in (
            "TypeError",
            "SyntaxError",
            "ReferenceError",
            "RangeError",
            "SecurityError",
            "NetworkError",
        )
        else "other"
    )


ENGINES = ("chromium", "msedge", "firefox", "webkit")


@asynccontextmanager
async def launch_guarded(pw, engine):
    """Firefox and WebKit cancel navigation before interception in offline mode."""
    if engine not in ENGINES:
        raise ValueError("Unsupported browser engine")
    if engine in ("chromium", "msedge"):
        async with await pw.chromium.launch(
            channel="msedge" if engine == "msedge" else None, chromium_sandbox=True
        ) as browser:
            yield browser
        return

    def deny(reader, writer):
        writer.close()

    # No proxy forwarding. Only routes fulfilled by the guarded reader can load.
    async with await asyncio.start_server(deny, "127.0.0.1", 0) as sink:
        port = sink.sockets[0].getsockname()[1]
        proxy = dict(server=f"http://127.0.0.1:{port}")
        if engine == "firefox":
            instance = await pw.firefox.launch(
                proxy=proxy,
                firefox_user_prefs={
                    "network.proxy.allow_hijacking_localhost": True,
                    "network.dns.disablePrefetch": True,
                    "network.prefetch-next": False,
                    "media.peerconnection.enabled": False,
                },
            )
        else:
            instance = await pw.webkit.launch(proxy=proxy)
        async with instance as browser:
            yield browser


class BrowserView:
    def __init__(
        self, mode, steps=0, expand=(), assets=(), limit=32, *, engine="chromium"
    ):
        if engine not in ENGINES:
            raise ValueError("Unsupported browser engine")
        self.engine = engine
        self.plan = dict(
            steps=steps, expand=list(expand), assets=list(assets), limit=limit
        )
        self.mode = mode
        self.retain_layout = False

    def capture(self, url, response, robots):
        payload = dict(
            url=url,
            html=response["text"],
            headers=response["headers"],
            robots=robots,
            mode=self.mode,
            engine=self.engine,
            plan=self.plan,
        )
        try:
            proc = subprocess.run(
                [sys.executable, "-B", "-m", "crawlumo.live_dom"],
                input=json.dumps(payload, ensure_ascii=False).encode(),
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                env={
                    k: v
                    for k, v in os.environ.items()
                    if k.upper()
                    in {
                        "PATH",
                        "PYTHONPATH",
                        "SYSTEMROOT",
                        "PROGRAMFILES",
                        "PROGRAMFILES(X86)",
                        "PROGRAMW6432",
                        "WINDIR",
                        "HOME",
                        "USERPROFILE",
                        "APPDATA",
                        "LOCALAPPDATA",
                        "LANG",
                        "TMP",
                        "TEMP",
                        "TMPDIR",
                        "PLAYWRIGHT_BROWSERS_PATH",
                        "LD_LIBRARY_PATH",
                        "XDG_CACHE_HOME",
                    }
                },
                timeout=45,
                check=True,
            )
            data = json.loads(proc.stdout)
            if data.get("layout") and not self.retain_layout:
                data["layout"].pop("fingerprints", None)
            return data
        except subprocess.TimeoutExpired:
            return {"error": "browser_timeout"}
        except (OSError, ValueError, subprocess.CalledProcessError):
            return {"error": "worker_failed"}


async def observe(url, html, headers, robots, mode, plan, engine="chromium"):
    from playwright.async_api import (
        async_playwright,
        TimeoutError as BrowserTimeout,
        Error as BrowserError,
    )
    from .mcp_server import reader, allowed, local_origin

    base = scan.origin(url)
    local = scan.loopback(url)
    get = reader(
        [url],
        None,
        () if local else {allowed(base)},
        {local_origin(base)} if local else (),
    )
    resources = Resources(base, robots, get, plan, pooled=True)
    exclusions = Counter()
    loaded = Counter()
    blocked = Counter()
    skipped = Counter()
    size = 0
    width, height = SIZES[mode]
    errors = Counter()
    issues = Counter()
    slots = asyncio.Semaphore(4)
    pending = set()
    async with (
        async_playwright() as pw,
        launch_guarded(pw, engine) as browser,
    ):
        ctx = await browser.new_context(
            service_workers="block",
            accept_downloads=False,
            viewport=dict(width=width, height=height),
            is_mobile=engine != "firefox" and mode in ("mobile", "tablet"),
            has_touch=mode in ("mobile", "tablet"),
        )
        if engine in ("chromium", "msedge"):
            await ctx.set_offline(True)
        page = await ctx.new_page()
        page.set_default_timeout(9000)

        def page_error(exc):
            errors[script_kind(exc)] += 1
            blocked["script_error"] += 1

        page.on("pageerror", page_error)

        def console_error(msg):
            if msg.type != "error":
                return
            text = msg.text.lower()
            for phrase, reason in [
                ("content security policy", "csp"),
                ("cors policy", "cors"),
                ("integrity", "integrity"),
                ("mime type", "mime_type"),
            ]:
                if phrase in text:
                    blocked[reason] += 1
                    break

        page.on("console", console_error)

        async def socket(ws):
            blocked.update(["websocket"])
            await ws.close()

        await ctx.route_web_socket("**/*", socket)

        async def load_route(route, token):
            nonlocal size
            req = route.request
            kind = req.resource_type
            link = urldefrag(req.url)[0]

            async def stop(reason, status=None):
                blocked.update([reason])
                source = "external"
                try:
                    resource_origin = scan.origin(link)
                    if resource_origin == base:
                        source = "page"
                    elif resource_origin in plan["assets"]:
                        source = resource_origin
                except ValueError:
                    source = "invalid"
                issues[reason, kind, source, status] += 1
                await route.abort()

            if kind == "document" and httpx.URL(link) != httpx.URL(url):
                return await stop("navigation")
            if req.method != "GET":
                return await stop("method")
            if kind == "document":
                if loaded["document"] or req.frame != page.main_frame:
                    return await stop("navigation")
                loaded.update(["document"])
                return await route.fulfill(
                    body=html,
                    content_type="text/html; charset=utf-8",
                    headers={
                        k: v
                        for k, v in headers.items()
                        if k in ("content-security-policy", "x-content-type-options")
                    },
                )
            # Keep deliberate omissions visible. No excluded request is sent.
            parsed = urlsplit(link)
            if kind == "ping":
                exclusions["beacon"] += 1
                return await route.abort()
            if (
                kind == "script"
                and parsed.path == "/static/array.js"
                and parsed.scheme == "https"
                and "posthog" in html.lower()
                and "https://" + parsed.netloc in html
                and parsed.netloc.startswith("ph.")
            ):
                exclusions["analytics_script"] += 1
                return await route.abort()
            if (
                kind in ("xhr", "fetch")
                and parsed.path.endswith("/bag/status")
                and link.startswith(base + "/")
                and re.search(r"(^|&)apikey=", parsed.query, re.I)
            ):
                exclusions["private_bag_status"] += 1
                return await route.abort()
            if not include_resource(kind, link, base, plan["assets"]):
                skipped.update([kind])
                return await route.abort()
            pending.add(token)
            async with slots:
                if size >= 8_000_000 or time.monotonic() > deadline:
                    return await stop(
                        "byte_limit" if size >= 8_000_000 else "resource_timeout"
                    )
                result, reason = await asyncio.to_thread(resources.resolve, link, kind)
            pending.discard(token)
            if not result or reason or result["status"] != 200:
                return await stop(reason or "redirect", (result or {}).get("status"))
            body = result["text"]
            if isinstance(body, str):
                body = body.encode()
            size += len(body)
            if size > 8_000_000:
                return await stop("byte_limit")
            if scan.origin(link) != base:
                resources.loaded[scan.origin(link)] += 1
            loaded.update([kind])
            await route.fulfill(
                body=body,
                headers={
                    k: v
                    for k, v in result["headers"].items()
                    if k
                    in (
                        "content-type",
                        "x-content-type-options",
                        "access-control-allow-origin",
                        "cross-origin-resource-policy",
                    )
                },
            )

        async def handle(route):
            token = object()
            try:
                await load_route(route, token)
            except BrowserError:
                blocked["interrupted"] += 1
            finally:
                pending.discard(token)

        await ctx.route("**/*", handle)
        deadline = time.monotonic() + 32
        await page.goto(url, wait_until="domcontentloaded", timeout=30000)
        expected = httpx.URL(url)
        if expected.raw_path == b"/":
            expected = expected.copy_with(path="/")
        if httpx.URL(urldefrag(page.url)[0]) != expected:
            raise ValueError("navigation changed")
        # Wait for delayed hydration, then require a quiet DOM, bounded for ticking UIs.
        settled = await page.evaluate("""() => new Promise(resolve => {
          let last=performance.now(),start=last;
          const obs=new MutationObserver(()=>last=performance.now());
          obs.observe(document,{subtree:true,attributes:true,childList:true,characterData:true});
          const id=setInterval(()=>{
            const now=performance.now();
            if((now-start>=1300 && now-last>=400)||now-start>=4000){
              obs.disconnect();clearInterval(id);resolve(now-last>=400)
            }
          },100)
        })""")
        try:
            if not settled:
                blocked.update(["unstable_dom"])
            await page.wait_for_load_state("networkidle", timeout=3000)
        except BrowserTimeout:
            blocked.update(["busy"])
        actions, available = await explore(page, plan["steps"], plan["expand"])
        if any(item["status"] not in ("observed", "expanded") for item in actions):
            blocked.update(["interaction"])
        # A scroll handler can schedule a late request after the previous idle event.
        drain_until = time.monotonic() + 2
        while pending and time.monotonic() < drain_until:
            await asyncio.sleep(0.1)
        try:
            layout = assess(await page.evaluate(MEASURE), (width, height))
        except BrowserError:
            layout = None
        # Role queries use Playwright's accessible-name algorithm. Store counts only.
        names = {}
        try:
            for role in (
                "button",
                "textbox",
                "combobox",
                "checkbox",
                "slider",
                "radio",
                "searchbox",
                "spinbutton",
                "switch",
            ):
                count = await page.get_by_role(role).count()
                if count:
                    unnamed = await page.get_by_role(role, name="", exact=True).count()
                    if unnamed > count:
                        names = None
                        break
                    names[role] = dict(total=count, unnamed=unnamed)
        except BrowserError:
            names = None
        visible = await page.evaluate("""() => {
          const body=document.body;
          if(!body || !body.getClientRects().length)return '';
          return body.innerText.slice(0,1200)
        }""")
        dom = await page.evaluate("""() => {
          if(!document.body || document.querySelectorAll('*').length>30000)return null;
          const root=document.documentElement.cloneNode(true);
          const nodes=document.querySelectorAll('body,body *');
          const copies=root.querySelectorAll('body,body *');
          for(let i=0;i<nodes.length;i++){
            const node=nodes[i],copy=copies[i],s=getComputedStyle(node);
            if(s.display==='none'||s.visibility==='hidden'||s.opacity==='0'||s.contentVisibility==='hidden')
              copy.setAttribute('hidden','');
            if(node.tagName==='OPTION')copy.toggleAttribute('selected',node.selected);
          }
          for(const box of root.querySelectorAll('details:not([open])')){
            const summary=box.querySelector(':scope > summary');
            for(const item of Array.from(box.childNodes)){
              if(item!==summary)item.remove()
            }
          }
          return root.outerHTML.length<=2000000?root.outerHTML:null
        }""")
        if not dom or len(dom.encode()) > 2_000_000 or not loaded["document"]:
            raise ValueError("invalid snapshot")
        if httpx.URL(urldefrag(page.url)[0]) != expected:
            raise ValueError("navigation changed")
        if not pending:
            for client in resources.clients.values():
                client.close()
        if pending:
            blocked["pending"] += len(pending)
        return dict(
            dom=dom,
            engine=engine,
            engine_version=browser.version,
            network_mode="offline"
            if engine in ("chromium", "msedge")
            else "deny_proxy",
            mobile_viewport=engine != "firefox" and mode in ("mobile", "tablet"),
            accessible_names=names,
            layout=layout,
            errors=dict(errors),
            issues=[
                dict(reason=k[0], kind=k[1], origin=k[2], http_status=k[3], count=n)
                for k, n in issues.most_common(24)
            ],
            attempts=resources.attempts,
            retries=resources.retries,
            asset_robots=resources.robots_status.copy(),
            plan=plan,
            actions=actions,
            available=available,
            third_party=dict(resources.loaded),
            visible_excerpt=" ".join(visible.split())[:600],
            loaded=dict(loaded),
            blocked=dict(blocked),
            skipped=dict(skipped),
            exclusions=dict(exclusions),
            viewport=[width, height],
        )


if __name__ == "__main__":
    payload = {}
    try:
        payload = json.load(sys.stdin.buffer)
        result = asyncio.run(observe(**payload))
    except ImportError:
        result = {"error": "playwright_missing"}
    except Exception as exc:
        result = {
            "error": payload.get("engine", "chromium") + "_missing"
            if "Executable doesn't exist" in str(exc)
            else "navigation_timeout"
            if type(exc).__name__ == "TimeoutError"
            else "render_failed"
        }
    sys.stdout.buffer.write(json.dumps(result, ensure_ascii=False).encode())
