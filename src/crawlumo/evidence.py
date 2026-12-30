"""Bounded context from the same observations used by the audit."""

import re

from .contract import digest


def collect(pages, *, include_partial=False):
    blocks = []
    seen = set()
    total = 0
    from itertools import zip_longest

    eligible = [
        p for p in pages if not p["incomplete"] or (include_partial and not p["error"])
    ]
    # Interleave long pages to keep room for deeper pages in the same sample.
    streams = [enumerate(p.get("_chunks", [])) for p in eligible]
    for batch in zip_longest(*streams):
        for p, item in zip(eligible, batch):
            if item is None:
                continue
            i, (tag, txt) = item
            if (
                len(txt) < 12
                or txt in seen
                or re.search(
                    r"(?i)(?:password|secret|session|token|api.key)\s*[:=]", txt
                )
            ):
                continue
            if total + len(txt) > 6800 or len(blocks) >= 75:
                continue
            blocks.append(
                dict(
                    url=p["final_url"],
                    path=f"block[{i}]/{tag}",
                    source="dom" if p["dom"] == "observed" else "html",
                    text=txt,
                    **({"partial": True} if p["incomplete"] else {}),
                )
            )
            seen.add(txt)
            total += len(txt)
    return blocks


def context_id(blocks):
    return digest(blocks)
