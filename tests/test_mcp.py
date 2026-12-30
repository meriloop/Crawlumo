import asyncio
import os
import socket
import subprocess
import sys
import time
from pathlib import Path

import pytest

from crawlumo.inputs import read
from crawlumo.mcp_server import BASE, reader
from crawlumo.showcase import showcase

pytest.importorskip("mcp")
ROOT = Path(__file__).resolve().parents[1]
URL = BASE + "/"


def example(name):
    return read(ROOT / "examples" / (name + ".json"))


def test_boundaries():
    for value in [
        "file:///data",
        "https://shop.example/",
        "https://shop.example.evil/",
        "http://127.0.0.1/",
    ]:
        with pytest.raises(ValueError):
            reader([value], None, set())
    with pytest.raises(ValueError):
        reader(["https://shop.example/?x=1"], None, {"https://shop.example"})
    with pytest.raises(OSError):
        reader([URL], example("site"), set())(URL + "absent")


async def exercise(streams, full):
    from mcp import ClientSession

    async with ClientSession(*streams[:2]) as session:
        from crawlumo import __version__

        identity = (await session.initialize()).serverInfo
        assert identity.name == "Crawlumo" and identity.version == __version__
        tools = (await session.list_tools()).tools
        assert len(tools) == 16 and all(t.annotations.readOnlyHint for t in tools)

        async def call(name, **kwargs):
            result = await session.call_tool(name, kwargs)
            assert not result.isError, str(result.content)[:280]
            return result.structuredContent

        report = await session.call_tool("website_report", {"format": "html"})
        assert not report.isError
        assert report.content[1].resource.mimeType == "text/html"
        assert "quiettime.example" in report.content[1].resource.text
        assert len((await call("demo_audit", after=True))["changes"]) == 9
        assert (
            await session.call_tool("audit_page", {"url": "https://wrong.example/"})
        ).isError
        if not full:
            return
        assert (await call("audit_page", url=URL))["summary"]["read"] == 1
        assert (await call("audit_site", urls=[URL, URL + "guide"]))["summary"][
            "blocked_pages"
        ] == 1
        assert (await call("check_ai_access", url=URL + "guide"))["checks"]
        assert (await call("understand_business", url=URL))["excerpts"]
        assert (
            await call(
                "check_facts",
                url=URL,
                topics=[dict(question="For whom?", terms=["studios"])],
            )
        )["questions"][0]["matches"]
        assert (
            await call(
                "audit_product",
                url="https://shop.example/lamps/l1",
                catalog=example("catalog"),
                snapshot=example("snapshot"),
            )
        )["draft"]["sku"] == "L1"
        assert (
            await call(
                "analyze_answer",
                url=URL,
                snapshot=example("site"),
                panel=example("panel"),
                responses=example("responses")[:1],
            )
        )["study"]["groups"]
        assert (await call("compare_competitors", capture=example("search")))[
            "web_answers"
        ] == 4
        assert (
            len((await call("analyze_citations", capture=example("search")))["rows"])
            == 4
        )
        assert (
            len(
                (await call("compare_audits", before=showcase(), after=showcase(True)))[
                    "changes"
                ]
            )
            == 9
        )
        assert (
            "Crawlumo" in (await call("generate_report", audit=showcase()))["markdown"]
        )


def test_stdio():
    from mcp import StdioServerParameters
    from mcp.client.stdio import stdio_client

    async def run():
        params = StdioServerParameters(
            command=sys.executable,
            args=["-B", "-m", "crawlumo", "mcp"],
            env={"PYTHONPATH": str(ROOT / "src"), "PYTHONUTF8": "1"},
        )
        async with stdio_client(params) as streams:
            await exercise(streams, True)

    asyncio.run(asyncio.wait_for(run(), 55))


def test_http():
    import httpx
    from mcp.client.streamable_http import streamable_http_client

    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    proc = subprocess.Popen(
        [
            sys.executable,
            "-B",
            "-m",
            "crawlumo",
            "mcp",
            "--transport",
            "streamable-http",
            "--port",
            str(port),
        ],
        env=dict(os.environ, PYTHONPATH=str(ROOT / "src"), PYTHONUTF8="1"),
    )
    url = f"http://127.0.0.1:{port}/mcp"
    try:
        for _ in range(180):
            assert proc.poll() is None
            try:
                with socket.create_connection(("127.0.0.1", port), 0.15):
                    break
            except OSError:
                time.sleep(0.1)

        async def run():
            async with httpx.AsyncClient(trust_env=False) as client:
                async with streamable_http_client(url, http_client=client) as streams:
                    await exercise(streams, False)
                res = await client.post(
                    url, headers={"Origin": "https://wrong.example"}, json={}
                )
                assert res.status_code in (400, 403, 421)

        asyncio.run(asyncio.wait_for(run(), 30))
    finally:
        proc.terminate()
        proc.wait(timeout=10)
