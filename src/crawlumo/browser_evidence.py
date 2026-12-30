"""Separate measured browser signals from confirmed HTML findings."""

from collections import Counter


def coverage(page):
    """Keep HTML success, DOM acquisition and optional exclusions distinct."""
    browser = page.get("browser") or {}
    if page.get("error"):
        return "unavailable"
    if page.get("dom") != "observed":
        return "html_only"
    if page.get("incomplete") or browser.get("blocked"):
        return "partial"
    if browser.get("exclusions"):
        return "scoped"
    return "observed"


def qualify(layout, incomplete):
    if not layout or not incomplete:
        return
    for check in layout.get("checks", []):
        if check["status"] in {"fail", "pass", "review"}:
            check["observed_status"] = check["status"]
            check["status"] = "unknown"
            check["advice"] = (
                "Incomplete browser capture. Repeat with the required resources before making changes."
            )
    layout["counts"] = dict(Counter(c["status"] for c in layout.get("checks", [])))


def snapshot(page):
    b = page.get("browser") or {}
    if not b:
        return None
    comparison = b.get("comparison", {})
    return dict(
        coverage=coverage(page),
        exclusions=b.get("exclusions") or {},
        skipped=b.get("skipped") or {},
        engine=b.get("engine", "chromium"),
        device=b.get("mode"),
        quality=page.get("quality"),
        scripts=b.get("loaded", {}).get("script", 0),
        styles=b.get("loaded", {}).get("stylesheet", 0),
        blocked=list(b.get("blocked", {}))[:12],
        error=b.get("error"),
        controls=[comparison.get(s, {}).get("control_total") for s in ("html", "dom")],
        names=b.get("accessible_names"),
        layout={
            c["rule"]: c["status"]
            for c in (b.get("layout") or {}).get("checks", [])
            if c["status"] not in ("na", "pass")
        },
    )


def describe(page):
    item = snapshot(page)
    if not item:
        return ""
    line = f"{item['engine']} · {item['device']} · {item['quality']}"
    if item["error"]:
        return line + " · " + str(item["error"])
    if item["exclusions"]:
        line += " · Excluded by policy: " + ", ".join(item["exclusions"])
    if item["skipped"]:
        line += " · Skipped: " + ", ".join(item["skipped"])
    before, after = item["controls"]
    if before is not None and after is not None:
        line += f" · Controls HTML → DOM {before} → {after}"
    if item["names"] is not None:
        unnamed = [
            f"{role} {row['unnamed']}"
            for role, row in item["names"].items()
            if row["unnamed"]
        ]
        line += " · Unnamed roles in sample " + (", ".join(unnamed) or "0")
    for c in (page.get("browser", {}).get("layout") or {}).get("checks", []):
        if (
            c["rule"] == "horizontal_overflow"
            and c["status"] == "fail"
            and not page.get("incomplete")
        ):
            line += f" · Document {c['evidence']['document']}px at {c['evidence']['viewport']}px"
    if item["blocked"]:
        line += (
            f" · Loaded scripts {item['scripts']}, styles {item['styles']}. Capture limits "
            + ", ".join(item["blocked"][:4])
        )
        line += " · Incomplete capture. Verify resources before editing."
    elif item["layout"]:
        line += " · " + ", ".join(f"{k} ({v})" for k, v in item["layout"].items())
    return line


def add_overflow(page):
    """Promote a measured overflow to a page check only for a complete render."""
    from .contract import check, evidence

    if (
        page.get("quality") != "observed_dom"
        or page.get("incomplete")
        or any(c["rule_id"] == "horizontal_overflow" for c in page["checks"])
    ):
        return
    browser = page.get("browser") or {}
    for item in (browser.get("layout") or {}).get("checks", []):
        if item["rule"] == "horizontal_overflow":
            check(
                page,
                "structure",
                item["rule"],
                "unknown" if item["status"] == "review" else item["status"],
                [evidence("dom", browser["mode"], item["evidence"])],
                item.get("advice")
                or "Check horizontal scrolling in the requested viewport.",
                "review",
            )
            return
