"""Shared navigation engine and measured stage times for multi-device reports."""

from concurrent.futures import ThreadPoolExecutor, as_completed
from time import monotonic
from html import escape

from .navigation import observe
from .scan import origin


class Timeline:
    def __init__(self, publish=None):
        self.publish = publish
        self.steps = []
        self.start = monotonic()

    def source(self, index, address):
        self.steps[-1].update(note=f"Reading page {index} / {address}")
        self.sync()

    def sync(self):
        if self.publish:
            self.publish([step.copy() for step in self.steps])

    def begin(self, name):
        self.started = monotonic()
        self.steps.append(
            dict(
                name=name,
                state="running",
                offset_ms=round((self.started - self.start) * 1000),
            )
        )
        self.sync()

    def finish(self, state, note=""):
        self.steps[-1].update(
            state=state,
            note=note,
            elapsed_ms=round((monotonic() - self.started) * 1000),
        )
        self.sync()


VIEWS = ("desktop", "tablet", "mobile")


def effective_attempt(result):
    retry = result.get("retry", {})
    if retry.get("outcome") == "recovered" and retry.get("attempt"):
        return retry["attempt"]
    return result


def visual_warning(profile):
    attempt = effective_attempt(profile)
    return any(
        "replaced_visual_request"
        in (attempt.get(stage) or {}).get("impact", {}).get("secondary", [])
        for stage in ("final", "after_actions")
    )


def measure(first, view, full, clock):
    url = first["requested_url"]
    clock.begin(view.title() + " browser")
    if not full or first.get("error"):
        cause = (first.get("responses") or [{}])[-1].get("redirect_reason")
        clock.finish(
            "skipped",
            "HTML only selected"
            if not full
            else "Source unavailable: " + str(cause or first["error"]),
        )
        return None
    try:
        result = observe(
            url, view, {origin(url)}, first["final_url"], target="auto", retry=True
        )
        original = result
        retry = result.get("retry", {})
        result = effective_attempt(result)
        final = result["final"]
        after = result.get("after_actions")
        interaction = result.get("interaction", {}).get("state", "not tested")
        ok = (
            final["complete"]
            and bool(after and after["complete"])
            and interaction == "reachable"
        )
        state = (
            "complete"
            if ok
            else "failed"
            if final["impact"]["level"] == "critical"
            or (after and after["impact"]["level"] == "critical")
            else "review"
        )
        note = f"{result['engine']} / HTTP {result.get('status') or 'unknown'} / target {interaction}"
        if visual_warning(original):
            note += " / visual request recovered"
        if retry:
            note += " / retry " + retry["outcome"]
        if result.get("error"):
            note += " / " + result["error"]
        clock.finish(state, note)
        return original
    except ValueError as exc:
        hint = str(exc)
        clock.finish(
            "failed",
            hint
            if hint.startswith(("Install ", "Configure ", "Expected URL"))
            else "Browser requires a public address without queries, credentials or fragments.",
        )
    except Exception:
        clock.finish(
            "failed",
            "Browser measurement failed. Check the local browser installation.",
        )


def browser_stages(run, fields, clock):
    full = fields.get("mode") == "full"
    pages = run["pages"]
    multi = "discover" in fields or len(pages) > 1
    rows = []
    with ThreadPoolExecutor(max_workers=3) as pool:
        for index, page in enumerate(pages):
            url = page["requested_url"]
            profiles = {}
            if not multi:
                for view in VIEWS:
                    result = measure(page, view, full, clock)
                    if result:
                        profiles[view] = result
                run["navigation_profiles"] = profiles
                break
            steps = {}
            clock.begin(f"Page {index + 1} of {len(pages)}")
            current = clock.steps[-1]
            current.update(
                note=url, page_index=index, devices={v: "running" for v in VIEWS}
            )
            clock.sync()
            pending = {}
            for view in VIEWS:
                timer = Timeline()
                pending[pool.submit(measure, page, view, full, timer)] = view, timer
            for future in as_completed(pending):
                view, timer = pending[future]
                result = future.result()
                if result:
                    profiles[view] = result
                steps[view] = timer.steps[-1]
                steps[view]["offset_ms"] += round((timer.start - clock.start) * 1000)
                current["devices"] = {**current["devices"], view: steps[view]["state"]}
                clock.sync()
            states = set(current["devices"].values())
            clock.finish(next(iter(states)) if len(states) == 1 else "review", url)
            rows.append(
                dict(
                    page_index=index,
                    url=url,
                    steps=[steps[v] for v in VIEWS],
                    profiles=profiles,
                )
            )
    if multi:
        run["navigation_pages"] = rows
        run["summary"]["device_checks"] = device_counts(rows)
        run["summary"]["recovered_visual_profiles"] = sum(
            visual_warning(p) for row in rows for p in row["profiles"].values()
        )
        run["summary"]["unique_destinations"] = unique_destinations(pages)
    run["execution"] = dict(
        mode="Full audit" if full else "HTML only",
        url=pages[0]["requested_url"],
        steps=clock.steps,
        elapsed_ms=round((monotonic() - clock.start) * 1000),
    )


def unique_destinations(pages):
    return len({p["final_url"] for p in pages if not p.get("error")})


def device_counts(rows):
    from collections import Counter

    return {
        name: dict(Counter(row["steps"][i]["state"] for row in rows))
        for i, name in enumerate(VIEWS)
    }


def summary(run, html=False):
    info = run["execution"]
    steps = info["steps"]
    seconds = info["elapsed_ms"] / 1000
    elapsed = (
        f"{seconds:.1f} s"
        if seconds < 60
        else f"{int(seconds // 60)} min {int(seconds % 60):02d} s"
    )
    title = f"{info['mode']} \u00b7 {elapsed}"
    scope = "Browser results apply to the submitted URL and are separate from source scores."
    rows = run.get("navigation_pages", [])
    if rows:
        steps = [step for step in steps if "page_index" not in step]
        total = len(rows) * 3
        done = sum(step["state"] == "complete" for row in rows for step in row["steps"])
        skipped = sum(
            step["state"] == "skipped" for row in rows for step in row["steps"]
        )
        scope = f"{len(rows)} URLs selected from the sitemap and internal links. {unique_destinations(run['pages'])} unique destinations read. "
        if info["mode"] == "Full audit":
            failed = sum(
                step["state"] == "failed" for row in rows for step in row["steps"]
            )
            review = total - done - failed - skipped
            scope += f"{done} of {total} browser checks complete, {review} for review, {failed} failed, {skipped} skipped. Completion describes measurement coverage. Source findings and layout warnings are separate."
            visual_count = sum(
                visual_warning(p) for row in rows for p in row["profiles"].values()
            )
            if visual_count:
                scope += f" Replaced visual requests in {visual_count} checks. Stable page measurements do not verify the artwork."
        else:
            scope += "Browser checks disabled."
        if run.get("skipped"):
            scope += " Discovery notes: " + ", ".join(
                f"{key} ({value})" for key, value in run["skipped"]
            )
    if info.get("follow_up_note"):
        scope += " " + info["follow_up_note"]
    lines = [title, scope]
    cards = []
    for step in steps:
        label = step["name"]
        state = step["state"]
        duration = "—" if state == "skipped" else f"{step['elapsed_ms'] / 1000:.2f} s"
        lines.append(f"{label} · {state} · {duration} · {step['note']}")
        cards.append(
            f'<div class="run-step"><small>{escape(label)}</small><strong>{escape(state.title())} · {duration}</strong><span>{escape(step["note"])}</span></div>'
        )
    evidence = []
    if rows:
        evidence.append(
            """<div class="visit-filter"><input type="search" id="visit-url" aria-label="Filter browser checks by URL" placeholder="Filter by URL"><select id="visit-state" aria-label="Filter by measurement"><option value="">All measurements</option><option value="visual">Recovered visuals</option><option value="attention">Needs attention</option><option value="review">Review</option><option value="failed">Failed</option><option value="skipped">Skipped</option><option value="complete">All three complete</option></select><output id="visit-count" aria-live="polite"></output></div>"""
        )
    for row in rows:
        label = row["url"]
        page = run["pages"][row["page_index"]]
        target = page["final_url"]
        reason = (page.get("responses") or [{}])[-1].get("redirect_reason")
        if reason:
            label += " / Redirect stopped: " + reason.replace("_", " ")
        elif target != label:
            label += " -> " + target
        lines.append(label)
        states = " ".join(step["state"] for step in row["steps"])
        visual = any(visual_warning(p) for p in row["profiles"].values())
        cells = []
        for step in row["steps"]:
            duration = (
                ""
                if step["state"] == "skipped"
                else f" / {step['elapsed_ms'] / 1000:.1f} s"
            )
            name = step["name"].split()[0]
            warning = visual_warning(row["profiles"].get(name.lower(), {}))
            badge = (
                '<small class="visual-warning">Visual request recovered</small>'
                if warning
                else ""
            )
            if warning:
                lines.append(name + " / Visual request recovered")
            cells.append(
                f'<span class="device {escape(step["state"])}"><small>{escape(name)}</small>{escape(step["state"])}{duration}{badge}</span>'
            )
            lines.append(f"{name} / {step['state']}{duration} / {step['note']}")
        notes = "".join(
            "<p>" + escape(step["name"] + " / " + step["note"]) + "</p>"
            for step in row["steps"]
        )
        details = profile_evidence(row["profiles"], lines)
        evidence.append(
            f'<details class="visit" data-visual="{int(visual)}" data-states="{escape(states)}"><summary><strong>{escape(label)}</strong><span class="devices">{"".join(cells)}</span></summary>{notes}{"".join(details)}</details>'
        )
    evidence.extend(profile_evidence(run.get("navigation_profiles", {}), lines))
    if not html:
        return "## Execution\n\n" + "\n".join("- " + escape(x) for x in lines)
    return f'<section class="run-record"><h2>{escape(title)}</h2><p>{escape(scope)}</p><div class="run-grid">{"".join(cards)}</div>{"".join(evidence)}</section>'


def profile_evidence(profiles, lines):
    evidence = []
    for name in VIEWS:
        if name not in profiles:
            continue
        r = profiles[name]
        retry = r.get("retry", {})
        outcome = retry.get("outcome", r["final"]["impact"]["level"])
        facts = [f"{name.title()} \u00b7 {outcome}"]
        for label, attempt in (("First visit", r), ("Retry", retry.get("attempt"))):
            if not attempt:
                continue
            size = " x ".join(map(str, attempt.get("requested_viewport", [])))
            facts.append(
                f"{label} / {size} / HTTP {attempt.get('status') or 'unknown'}"
            )
            for key, stage in (("final", "Loaded"), ("after_actions", "After actions")):
                sample = attempt.get(key)
                if not sample:
                    continue
                facts.append(stage + " / " + sample["impact"]["level"])
                if "strict_complete" in sample:
                    facts.append(
                        "Strict completion / "
                        + ("yes" if sample["strict_complete"] else "no")
                    )
                network = sample.get("network", {})
                if "requests" in network:
                    facts.append(
                        " / ".join(
                            f"{network.get(k, 0) if k == 'console_errors' else sum(network.get(k, {}).values())} {unit}"
                            for k, unit in (
                                ("requests", "requests"),
                                ("http_errors", "HTTP errors"),
                                ("transport_errors", "transport errors"),
                                ("uncaught_js", "uncaught JS errors"),
                                ("console_errors", "console errors"),
                                ("pending", "pending"),
                            )
                        )
                    )
                facts.extend(sample.get("reasons", []))
                for event in sample["impact"].get("evidence", []):
                    facts.append(
                        f"{event['count']} x {event['resource']} / {event['outcome']} / {event['purpose']}"
                    )
                facts.extend(sample["impact"].get("follow_up", []))
                for check in sample.get("layout", {}).get("checks", []):
                    if check.get("advice") and check["status"] in ("review", "fail"):
                        facts.append(check["rule"] + " / " + check["advice"])
            for event in attempt.get("interaction", {}).get("events", []):
                facts.append(
                    " / ".join(
                        [
                            event["step"],
                            event.get("target", "no target").replace("_", " "),
                            event["state"],
                        ]
                        + [
                            key.replace("_", " ")
                            for key in (
                                "scrolled",
                                "discovery_scroll",
                                "close_attempted",
                            )
                            if event.get(key)
                        ]
                    )
                )
        lines.extend(facts)
        evidence.append(
            "<details><summary>"
            + escape(facts[0])
            + "</summary>"
            + "".join("<p>" + escape(x) + "</p>" for x in facts[1:])
            + "</details>"
        )
    return evidence
