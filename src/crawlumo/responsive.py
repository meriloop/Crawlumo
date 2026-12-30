"""Layout observations in CSS pixels, separate from crawler and traffic data."""

from collections import Counter
import re
from pathlib import Path

PROFILES = {"mobile": (390, 844), "tablet": (768, 1024), "desktop": (1280, 720)}

# No text, control values or URLs are returned. Digests are for equality within one run.
MEASURE = (Path(__file__).parent / "measure.js").read_text(encoding="utf-8").strip()


def result(rule, status, evidence, proposal):
    return dict(
        rule=rule,
        status=status,
        evidence=evidence,
        advice=proposal if status in ("fail", "review", "unknown") else None,
    )


def assess(raw, size):
    if not isinstance(raw, dict):
        return None
    keys = (
        "width",
        "scroll",
        "meta",
        "controls",
        "tiny",
        "paragraphs",
        "small",
        "characters",
        "headings",
    )
    if (
        any(type(raw.get(k)) is not int or not 0 <= raw[k] <= 100_000_000 for k in keys)
        or not raw["width"]
    ):
        return None
    if any(type(raw.get(k)) is not bool for k in ("flexible", "locked", "noindex")):
        return None
    if ("clip" in raw and type(raw["clip"]) is not bool) or (
        "bodyWidth" in raw
        and (
            type(raw["bodyWidth"]) is not int
            or not 0 <= raw["bodyWidth"] <= 100_000_000
        )
    ):
        return None
    if raw["tiny"] > raw["controls"] or raw["small"] > raw["paragraphs"]:
        return None

    def sample(key, n):
        v = raw.get(key)
        if (
            isinstance(v, list)
            and len(v) == n
            and all(type(x) in (int, float) and 0 <= x < 1e7 for x in v)
        ):
            return v

    def review(count, total):
        return "review" if count else "pass" if total else "na"

    excess = max(0, raw["scroll"] - raw["width"])
    touch = size[0] <= 1024
    checks = [
        result(
            "viewport",
            "pass"
            if raw["meta"] == 1 and raw["flexible"]
            else "review"
            if touch
            else "na",
            dict(
                tags=raw["meta"],
                device_width_or_scale=raw["flexible"],
                layout_width=raw["width"],
                requested=size[0],
            ),
            "Check for one meta viewport with width=device-width, initial-scale=1.",
        ),
        result(
            "zoom",
            "review" if raw["locked"] else "pass",
            dict(restricted=raw["locked"]),
            "Remove zoom restrictions and test at double text size.",
        ),
        result(
            "horizontal_overflow",
            ("review" if raw.get("clip") else "fail") if excess > 1 else "pass",
            dict(
                viewport=raw["width"],
                document=raw["scroll"],
                excess=excess,
                body=raw.get("bodyWidth"),
                clipped=raw.get("clip"),
            ),
            "Check for horizontal scrolling. Limit media width, and scroll wide tables inside their containers.",
        ),
        result(
            "small_text",
            review(raw["small"], raw["paragraphs"]),
            dict(
                checked=raw["paragraphs"],
                below_12px=raw["small"],
                first_index_and_px=sample("fontExample", 2),
            ),
            "Check small text and zoom without losing content.",
        ),
        result(
            "touch_targets",
            review(raw["tiny"], raw["controls"]) if touch else "na",
            dict(
                checked=raw["controls"],
                below_24px=raw["tiny"],
                first_index_width_height=sample("example", 3),
            ),
            "Check spacing and hit areas of small controls. Increase padding where needed.",
        ),
        result(
            "main_text",
            "pass" if raw["characters"] else "review",
            dict(characters=raw["characters"], h1=raw["headings"]),
            "Check that main text is available without clicking, and wait for the page to finish loading.",
        ),
    ]
    return dict(
        checks=checks,
        counts=dict(Counter(c["status"] for c in checks)),
        noindex=raw["noindex"],
        fingerprints={
            k: v
            if isinstance((v := raw.get(k)), str) and re.fullmatch("[a-f0-9]{64}", v)
            else None
            for k in ("title", "heading", "main", "description")
        },
    )


def report(url, provider, views):
    from .browser_evidence import qualify

    for view in views.values():
        layout = view.get("layout")
        names = view.get("accessible_names") or {}
        unnamed = {
            role: counts["unnamed"]
            for role, counts in names.items()
            if counts["unnamed"]
        }
        if (
            layout
            and unnamed
            and not any(c["rule"] == "accessible_names" for c in layout["checks"])
        ):
            layout["checks"].append(
                result(
                    "accessible_names",
                    "review",
                    unnamed,
                    "Inspect unnamed controls in the browser accessibility tree. Check keyboard behavior before editing.",
                )
            )
            layout["counts"] = dict(Counter(c["status"] for c in layout["checks"]))
        qualify(layout, view.get("status") != "observed")
    comparisons = []
    desktop = views["desktop"]
    for name in ("mobile", "tablet"):
        item = views[name]
        eligible = all(
            v["status"] == "observed" and v.get("layout") for v in (desktop, item)
        )
        for k in ("noindex", "title", "heading", "main", "description"):

            def value(v):
                layout = v.get("layout") or {}
                return (
                    layout.get("noindex")
                    if k == "noindex"
                    else layout.get("fingerprints", {}).get(k)
                )

            a, b = value(desktop), value(item)
            if not eligible or (k != "noindex" and a is None and b is None):
                state = "unknown"
            elif a == b:
                state = "pass"
            else:
                state = "review"
            comparisons.append(
                dict(
                    profile=name,
                    **result(
                        k,
                        state,
                        dict(
                            desktop=a if k == "noindex" else a is not None,
                            profile=b if k == "noindex" else b is not None,
                        ),
                        "Repeat under identical conditions."
                        if state == "unknown"
                        else "Verify meta robots and googlebot. Check whether indexing differences are intentional."
                        if k == "noindex"
                        else "Compare content with desktop. Rule out localization and dynamic blocks before editing.",
                    ),
                )
            )
    for name, view in views.items():
        states = [r["status"] for r in (view.get("layout") or {}).get("checks", [])]
        states.extend(c["status"] for c in comparisons if c["profile"] == name)
        view["verdict"] = (
            "incomplete"
            if view["status"] != "observed"
            else "issues"
            if "fail" in states
            else "review"
            if "review" in states
            else "unknown"
            if "unknown" in states
            else "pass"
        )
        if view.get("layout"):
            view["layout"].pop("fingerprints", None)
    n = sum(v["status"] == "observed" for v in views.values())
    return dict(
        url=url,
        provider=provider,
        status="observed"
        if n == 3
        else "unavailable"
        if all(v["status"] == "unavailable" for v in views.values())
        else "partial",
        kind="responsive",
        profiles=views,
        comparisons=comparisons,
        write_allowed=False,
    )
