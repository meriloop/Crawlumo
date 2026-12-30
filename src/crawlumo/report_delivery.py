"""In-memory reports for MCP clients. No file paths or outbound requests."""

import asyncio
import base64
from html import escape
import json
import re

from .dashboard import shell
from .output import html, markdown


def plain(value):
    text = " ".join(str(value).split())[:240]
    return re.sub(r"([\\\\`*_{}[\]()<>!|#])", r"\\\1", text)


def brief(run):
    lines = ["## Crawlumo · Audit summary"]
    if run.get("demo") or run.get("synthetic"):
        lines.append("Synthetic demo · No live requests")
    if run.get("acquisition") == "headless_navigation":
        for view, row in (run.get("profiles") or {run["view"]: run}).items():
            final = row["final"]
            status = final.get("impact", {}).get("level", "unknown")
            target = row.get("interaction", {}).get("state", "not tested")
            lines.append(
                f"- {plain(view)} · Load: {plain(status)} · Target: {plain(target)}"
            )
    elif run.get("kind") == "responsive" or "search" in run:
        lines.append(plain(markdown(run)))
    else:
        counts = run["summary"]
        pages = run["pages"]
        first = pages[0] if pages else {}
        address = first.get("requested_url") or first.get("url")
        if address:
            lines.append("First page: " + plain(address))
        lines.append(
            f"**{int(counts['read'])} of {int(counts['selected'])} pages read** · "
            f"{int(counts['blocked_pages'])} with blockers · {int(counts['incomplete'])} incomplete"
        )
        for device, values in counts.get("device_checks", {}).items():
            lines.append(
                f"- {plain(device)}: {int(values.get('complete', 0))} of {sum(int(v) for v in values.values())} complete"
            )
        if run.get("priorities"):
            lines.append("### Check first")
            for item in run["priorities"][:3]:
                lines.append(
                    f"- **{plain(item['title'])}** · {plain(item['status'])} · {plain(item['urls'][0])} — {plain(item['recommendation']['proposal'])}"
                )
        if not run.get("priorities"):
            for page in pages[:3]:
                findings = page.get("findings", [])
                if findings:
                    lines.append(
                        f"- {plain(page['url'])} · {plain(', '.join(findings[:4]))}"
                    )
        if run.get("changes"):
            lines.append(f"Changes recorded: {len(run['changes'])}")
    lines.append("Available on request: HTML, PDF, JSON or Markdown.")
    return "\n\n".join(lines)


def document(run, kind):
    if run.get("acquisition") == "headless_navigation":
        from .navigation import render

        return render(run)[kind]
    if "summary" in run and "run_at" not in run:
        content = brief(run).split("Available on request:")[0]
        content += "\nCompact input. Request full=true for detailed evidence."
        if kind == "markdown":
            return content
        return shell("<h1>Audit summary</h1><pre>" + escape(content) + "</pre>")
    return markdown(run) if kind == "markdown" else html(run)


def check_document(source):
    """Reject active markup supplied through an untrusted audit object."""
    from bs4 import BeautifulSoup

    tree = BeautifulSoup(source, "html.parser")
    if len(tree.find_all("script")) > 1 or len(tree.find_all("style")) > 1:
        raise ValueError("Unexpected active content in report")
    for tag in tree.find_all(True):
        if tag.name in {
            "iframe",
            "object",
            "embed",
            "base",
            "form",
            "link",
            "img",
            "math",
            "foreignobject",
            "animate",
            "set",
        }:
            raise ValueError("Unexpected embedded content in report")
        if tag.name == "meta" and tag.get("http-equiv", "").lower() == "refresh":
            raise ValueError("Unexpected redirect in report")
        for key, value in tag.attrs.items():
            if key.startswith("on") or key in {"src", "srcdoc", "xlink:href", "ping"}:
                raise ValueError("Unexpected active attribute in report")
            if key == "href" and not str(value).startswith(
                ("#", "https://", "http://")
            ):
                raise ValueError("Unexpected link in report")


def print_pdf(source):
    try:
        from playwright.sync_api import sync_playwright, Error
    except ImportError:
        raise ValueError(
            "PDF requires the browser extra and Edge, Chrome or Chromium."
        ) from None
    from .navigation import launch

    try:
        with sync_playwright() as api:
            browser, _ = launch(api)
            try:
                page = browser.new_page(
                    java_script_enabled=False, offline=True, service_workers="block"
                )
                page.route("**/*", lambda route: route.abort())
                page.set_content(source, timeout=10000)
                page.locator("details.task").evaluate_all(
                    "nodes => nodes.forEach(n => n.open = true)"
                )
                return page.pdf(
                    format="A4",
                    print_background=True,
                    margin=dict.fromkeys(("top", "bottom", "left", "right"), "12mm"),
                )
            finally:
                browser.close()
    except Error:
        raise ValueError(
            "Could not print this report. Request HTML or install Chromium."
        ) from None


async def deliver(run, format):
    from mcp.types import (
        BlobResourceContents,
        CallToolResult,
        EmbeddedResource,
        TextContent,
        TextResourceContents,
    )

    if "rows" in run and "brands" in run:
        run_for_display = {"search": run}
    else:
        run_for_display = run
    if format == "chat":
        message = brief(run_for_display)
        return CallToolResult(
            content=[TextContent(type="text", text=message)],
            structuredContent={"markdown": message},
        )
    suffix, mime = {
        "markdown": ("md", "text/markdown"),
        "json": ("json", "application/json"),
        "html": ("html", "text/html"),
        "pdf": ("pdf", "application/pdf"),
    }[format]
    uri = "crawlumo://reports/audit." + suffix
    if format == "json":
        text = json.dumps(run, ensure_ascii=False, allow_nan=False, indent=2)
    else:
        text = document(run_for_display, "html" if format == "pdf" else format)
    if format in ("html", "pdf"):
        check_document(text)
    if len(text.encode()) > 4_000_000:
        raise ValueError("Report too large. Request a smaller sample.")
    if format == "pdf":
        binary = await asyncio.to_thread(print_pdf, text)
        if len(binary) > 4_000_000:
            raise ValueError("PDF too large. Request HTML or a smaller sample.")
        resource = BlobResourceContents(
            uri=uri, mimeType=mime, blob=base64.b64encode(binary).decode("ascii")
        )
    else:
        resource = TextResourceContents(uri=uri, mimeType=mime, text=text)
    return CallToolResult(
        content=[
            TextContent(type="text", text=f"Crawlumo · audit.{suffix} ({mime})"),
            EmbeddedResource(type="resource", resource=resource),
        ],
        structuredContent={"filename": "audit." + suffix, "mime_type": mime},
    )
