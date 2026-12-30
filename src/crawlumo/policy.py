import re
from urllib.parse import quote, urlsplit

from .contract import check, evidence


def normalize(path):
    def decode(m):
        c = chr(int(m[1], 16))
        return c if re.fullmatch("[a-zA-Z0-9._~-]", c) else m[0].upper()

    return re.sub("%([0-9a-fA-F]{2})", decode, quote(path, safe="/%?&=:+$*,;@!()'~"))


def policy(record, url, bot):
    code = record.get("status")
    if code in (404, 410):
        return "pass", f"HTTP {code}"
    if record.get("error") or code != 200:
        return "unknown", record.get("error") or f"HTTP {code}"
    body = record["text"].lstrip("\ufeff")
    if body.lstrip().startswith("<") or re.search(r"(?i)<(?:html|body|!doctype)", body):
        return "unknown", "unexpected HTML"
    groups = {}
    agents = []
    seen = False
    for i, line in enumerate(body.splitlines(), 1):
        key, sep, value = line.split("#")[0].partition(":")
        if not sep:
            continue
        key = key.lower().strip()
        value = value.strip()
        if key == "user-agent":
            if seen:
                agents = []
                seen = False
            agents.append(value.lower())
            groups.setdefault(value.lower(), [])
        elif key in ("allow", "disallow"):
            seen = True
            if not value:
                continue
            for a in agents:
                groups[a].append((key, value, i))
    u = urlsplit(url)
    path = normalize((u.path or "/") + ("?" + u.query if u.query else ""))
    matches = []
    for key, v, i in groups.get(bot.lower(), groups.get("*", [])):
        parts = normalize(v.removesuffix("$")).split("*")
        pos = 0
        for j, part in enumerate(parts):
            at = path.find(part, pos)
            if j == 0 and at != 0:
                break
            if j and j == len(parts) - 1 and v.endswith("$"):
                at = len(path) - len(part) if path.endswith(part) else -1
            if at < pos:
                break
            pos = at + len(part)
        else:
            if not v.endswith("$") or pos == len(path):
                matches.append(
                    (sum(map(len, parts)), key == "allow", f"L{i} {key} {v[:150]}")
                )
    if not matches:
        if not groups and any(
            line.split("#")[0].strip()
            and not line.lower().strip().startswith("sitemap:")
            for line in body.splitlines()
        ):
            return "unknown", "unrecognized policy"
        return "pass", "no matching restriction"
    _, allowed, line = max(matches)
    return ("pass" if allowed else "fail"), line


def channels(page, robots, urls, soups):
    page["training"] = {}
    page["user_fetch"] = {}
    for bot in (
        "Googlebot",
        "Bingbot",
        "OAI-SearchBot",
        "PerplexityBot",
        "Claude-SearchBot",
        "GPTBot",
        "ClaudeBot",
        "Claude-User",
        "ChatGPT-User",
        "Perplexity-User",
    ):
        results = [policy(robots, u, bot) for u in urls]
        if bot.endswith("-User"):
            page["user_fetch"][bot] = results
            continue
        if bot in ("GPTBot", "ClaudeBot"):
            page["training"][bot] = results
            continue
        status = min((r[0] for r in results), key=["fail", "unknown", "pass"].index)
        check(
            page,
            bot,
            bot + ".crawl",
            status,
            [evidence("robots.txt", u, r[1]) for u, r in zip(urls, results)],
            "Review matched paths with the policy owner. Preserve intentional restrictions.",
        )
    for agent, label in (("Googlebot", "google"), ("Bingbot", "bing")):
        directives(page, soups, agent, label)


def directives(page, soups, agent, label):
    for key, pattern in [
        ("index", r"\b(noindex|none)\b"),
        ("snippet", r"\bnosnippet\b|max-snippet\s*:\s*0\b"),
    ]:
        ev = []
        for src, soup in soups.items():
            for t in soup.select("meta[name]"):
                if str(t["name"]).lower() in ("robots", agent.lower()):
                    ev.append(evidence(src, t["name"], t.get("content", "")[:500]))
        scope = ""
        for item in (
            page["responses"][-1]["headers"].get("x-robots-tag", "").lower().split(",")
        ):
            m = re.match(r"^\s*([\w-]+):\s*(.*)", item)
            if m and m[1] not in (
                "max-snippet",
                "max-video-preview",
                "max-image-preview",
                "unavailable_after",
            ):
                scope, item = m.groups()
            if scope in ("", agent.lower()):
                ev.append(evidence("http", "x-robots-tag", item))
        status = (
            "fail"
            if any(re.search(pattern, e["value"], re.I) for e in ev)
            else "pass"
            if soups
            else "unknown"
        )
        check(
            page,
            agent,
            label + "." + key,
            status,
            ev,
            "Check HTTP and meta directives against publishing intent.",
        )
