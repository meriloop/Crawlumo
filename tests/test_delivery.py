"""Exercise report delivery across the public MCP boundary."""

import asyncio
import base64
import json
import os

import pytest

from crawlumo.mcp_server import server
from crawlumo.showcase import BASE, showcase

pytest.importorskip("mcp")


def test_chat_and_attachments():
    async def run():
        app = server()
        result = await app.call_tool("website_report", {})
        assert app.name == "Crawlumo"
        assert "Crawlumo" in result.content[0].text
        assert "4 of 4 pages read" in result.content[0].text
        assert "2 with blockers" in result.structuredContent["markdown"]
        assert "quiettime.example/guide" in result.content[0].text
        assert len(result.content) == 1
        audit = showcase()
        for fmt, mime in [
            ("html", "text/html"),
            ("markdown", "text/markdown"),
            ("json", "application/json"),
        ]:
            report = await app.call_tool(
                "generate_report", dict(audit=audit, format=fmt)
            )
            resource = report.content[1].resource
            assert resource.mimeType == mime
            if fmt != "json":
                assert "Crawlumo" in resource.text
            assert str(resource.uri).endswith(report.structuredContent["filename"])
            if fmt == "json":
                assert json.loads(resource.text) == json.loads(json.dumps(audit))
            elif fmt == "html":
                assert 'id="pages"' in resource.text
                assert "sha256-" in resource.text
                assert "fetch(" not in resource.text
            else:
                assert "## Priorities" in resource.text

    asyncio.run(run())


def test_scopes():
    async def run():
        app = server()
        for scope in ("site", "page"):
            result = await app.call_tool(
                "website_report",
                dict(url=BASE + "/", scope=scope, limit=2, format="json"),
            )
            data = json.loads(result.content[1].resource.text)
            assert len(data["pages"]) == (2 if scope == "site" else 1)
        for args in [
            dict(url="https://unauthorized.example/"),
            dict(scope="devices", url=BASE + "/"),
            dict(scope="site"),
            dict(limit=11),
            dict(format="exe"),
        ]:
            with pytest.raises(Exception):
                await app.call_tool("website_report", args)

    asyncio.run(run())


def test_report_refuses_active_content():
    from crawlumo.report_delivery import check_document

    for markup in [
        '<a href="javascript:void(0)">Link</a>',
        '<img src="https://example.org">',
        '<p onclick="alert(1)">Text</p>',
        '<meta http-equiv="refresh">',
    ]:
        with pytest.raises(ValueError):
            check_document(markup)


@pytest.mark.skipif(
    not os.environ.get("CRAWLUMO_BROWSER"), reason="optional PDF export"
)
def test_offline_pdf():
    async def run():
        result = await server().call_tool("website_report", dict(format="pdf"))
        resource = result.content[1].resource
        assert resource.mimeType == "application/pdf"
        pdf = base64.b64decode(resource.blob, validate=True)
        assert pdf.startswith(b"%PDF-") and b"%%EOF" in pdf[-40:]

    asyncio.run(run())
