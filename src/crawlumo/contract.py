import hashlib
import json
from collections import Counter
from datetime import datetime, timezone

VERSION = dict(schema_version="2.0", rules_version="2026-12-universal.4")


def digest(obj):
    return hashlib.sha256(
        json.dumps(obj, sort_keys=True, ensure_ascii=False, allow_nan=False).encode()
    ).hexdigest()


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def summarize(rows):
    c = Counter(r["status"] for r in rows)
    known = c["pass"] + c["fail"]
    total = known + c["unknown"]
    return dict(
        counts={k: c[k] for k in ("pass", "fail", "unknown", "na")},
        blockers=sum(
            r["severity"] == "blocker" and r["status"] == "fail" for r in rows
        ),
        coverage=round(100 * known / total, 1) if total else None,
        compliance=round(100 * c["pass"] / known, 1)
        if known and known * 5 >= total * 4
        else None,
    )


def check(page, scope, rule, status, evidence, advice, severity="blocker"):
    if status not in ("pass", "fail", "unknown", "na"):
        raise ValueError("status")
    if any(x["rule_id"] == rule for x in page["checks"]):
        raise ValueError("duplicate rule")
    action = "review_required" if status in ("unknown", "fail") else "none"
    for item in evidence:
        item["locale"] = page["locale"]
        item["observed_at"] = page["observed_at"]
    editorial = scope in (
        "structure",
        "sources",
        "identity",
        "navigation",
        "actions",
        "delivery",
    )
    page["checks"].append(
        dict(
            **VERSION,
            page_id=page["page_id"],
            entity_key=page["entity_key"],
            observed_at=page["observed_at"],
            scope=scope,
            rule_id=rule,
            status=status,
            severity=severity,
            evidence=evidence,
            action=action,
            recommendation=None
            if action == "none"
            else dict(
                owner="Site editor"
                if editorial
                else "Site administrator"
                if scope != "product"
                else "Catalog editor",
                precondition="Confirm the page purpose and save the current version"
                if editorial
                else "Check the page purpose and snapshot version"
                if scope != "product"
                else "Verify canonical URL, SKU, market, tax, unit and effective catalog revision",
                proposal=advice,
                verify="Repeat the audit on the same URLs and compare results.",
                rollback="Restore the saved version, if validation fails.",
            ),
        )
    )


def evidence(source, path, value):
    return dict(source=source, path=path, value=value)


def finish(page):
    rows = page["checks"]
    page["profiles"] = {
        s: summarize([r for r in rows if r["scope"] == s])
        for s in sorted({r["scope"] for r in rows})
    }
    page["write_allowed"] = False
    return page
