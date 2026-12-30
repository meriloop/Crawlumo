import argparse
import sys
from pathlib import Path

from httpx import HTTPError

from .answers import panel, synthetic
from .demo import demo
from .inputs import archive_file, catalog_file, read
from .output import dump, html, markdown
from .scan import compare, page, report, site
from .showcase import showcase


def main(argv=None):
    args = sys.argv[1:] if argv is None else argv
    if args[:1] == ["mcp"]:
        from .mcp_server import main as mcp_main

        return mcp_main(args[1:])
    if args[:1] == ["search"]:
        from .search import main as search_main

        try:
            return search_main(args[1:])
        except (
            HTTPError,
            RuntimeError,
            ValueError,
            KeyError,
            TypeError,
            AttributeError,
            OSError,
            RecursionError,
            IndexError,
        ):
            print(
                "Check search capture, source URLs, output path and optional local model.",
                file=sys.stderr,
            )
            return 2
    parser = argparse.ArgumentParser(
        description="Crawlumo · local, read-only audit. Use crawlumo mcp --help for MCP. Use crawlumo search --help for web answers."
    )
    parser.add_argument(
        "command", choices=["page", "site", "demo", "scan", "fix", "batch"]
    )
    parser.add_argument("urls", nargs="*")
    parser.add_argument("--business", action="store_true", help="Offline business demo")
    parser.add_argument("--catalog")
    parser.add_argument(
        "--products",
        action="store_true",
        help="Add product checks or use the product demo",
    )
    parser.add_argument("--questions", help="JSON list of questions and evidence terms")
    parser.add_argument(
        "--snapshot", help="Offline JSON map of captured HTTP responses"
    )
    parser.add_argument("--answers")
    parser.add_argument("--study", help="Business panel JSON")
    parser.add_argument(
        "--responses",
        help="Actual responses JSON, including optional provider citations",
    )
    parser.add_argument(
        "--local",
        action="append",
        default=[],
        help="Installed Ollama name:tag, repeat for another model",
    )
    parser.add_argument("--reviewer", help="Installed local model for comparing quotes")
    parser.add_argument("--repeats", type=int, default=1)
    parser.add_argument("--before")
    parser.add_argument("--out", type=Path)
    parser.add_argument("--format", choices=["json", "md", "html"], default="json")
    parser.add_argument("--fail-on", choices=["blocker", "fail", "unknown"])
    for flag in ("after", "discover", "sitemap", "manifest", "replay"):
        parser.add_argument("--" + flag, action="store_true")
    a = parser.parse_args(argv)
    if a.business and (a.command != "demo" or a.products or a.after or a.answers):
        parser.error("use demo --business alone")
    if a.responses and a.repeats != 1:
        parser.error("--repeats requires --local")
    if a.study:
        if a.command == "demo" or bool(a.responses) == bool(a.local) or a.answers:
            parser.error("Use --study with either --responses or --local on page/site")
    elif a.responses or a.local or a.reviewer or a.repeats != 1:
        parser.error("--study is required")
    try:
        if a.command == "demo":
            if (
                a.urls
                or a.catalog
                or a.replay
                or a.discover
                or a.sitemap
                or a.snapshot
                or a.manifest
            ):
                parser.error("demo uses built-in inputs")
            if a.questions:
                parser.error("use page or site for custom questions")
            if a.business:
                from .business_demo import business_demo

                run = business_demo()
            elif a.products:
                run = demo(a.after)
                run["answers"] = synthetic()
            else:
                run = showcase(a.after)
        else:
            if a.command in ("scan", "fix"):
                print(
                    "Deprecated alias for page. No discovery or writes.",
                    file=sys.stderr,
                )
            batch = a.command in ("site", "batch")
            if (
                not a.urls
                or a.after
                or (not batch and (len(a.urls) != 1 or a.discover or a.sitemap))
            ):
                parser.error("use one URL for page or site for a list")
            from .browser import replay

            topics = read(a.questions) if a.questions else []
            options = dict(
                products=a.products or bool(a.catalog),
                catalog=catalog_file(a.catalog) if a.catalog else {},
                render=replay if a.replay else None,
                manifest=a.manifest,
            )
            if a.snapshot:
                options["get"] = archive_file(a.snapshot)
            run = (
                site(
                    a.urls,
                    topics=topics,
                    retain_context=bool(a.study),
                    discover=a.discover,
                    sitemap=a.sitemap,
                    **options,
                )
                if batch
                else report(
                    [page(a.urls[0], **options)],
                    topics=topics,
                    retain_context=bool(a.study),
                )
            )
        run["input"] = (
            "synthetic"
            if a.command == "demo"
            else "local snapshot"
            if a.snapshot
            else "http"
        )
        if a.study and not run["summary"]["read"]:
            run["study_skipped"] = True
        elif a.study:
            from .study import execute

            execute(
                run,
                read(a.study),
                read(a.responses) if a.responses else None,
                a.local,
                a.reviewer,
                a.repeats,
            )
        if a.before:
            before = read(a.before)
            run["changes"] = compare(run, before)
        if a.answers:
            run["answers"] = panel(read(a.answers))
        formats = {"json": dump, "md": markdown, "html": html}
        if a.out:
            a.out.mkdir(exist_ok=True, parents=True)
            if "study" in run:
                (a.out / "panel.json").write_text(
                    dump(run["study"]["config"]), encoding="utf8"
                )
                (a.out / "responses.json").write_text(
                    dump(run["study"]["responses"]), encoding="utf8"
                )
            from .repairs import export

            for filename, content in export(run).items():
                (a.out / filename).write_text(content, "utf8")
            for k, fn in formats.items():
                (a.out / ("audit." + k)).write_text(fn(run), encoding="utf8")
        else:
            sys.stdout.buffer.write((formats[a.format](run) + "\n").encode())
        if run.get("study_skipped") or run.get("study", {}).get("incomplete"):
            return 2
        if run["skipped"] or any(p["incomplete"] for p in run["pages"]):
            return 2
        if a.fail_on == "blocker":
            return int(bool(run["summary"]["blocked_pages"]))
        return int(
            any(
                r["status"] == a.fail_on
                or (a.fail_on == "unknown" and r["status"] == "fail")
                for p in run["pages"]
                for r in p["checks"]
            )
        )
    except (
        HTTPError,
        RuntimeError,
        ValueError,
        KeyError,
        TypeError,
        AttributeError,
        OSError,
        RecursionError,
        IndexError,
    ):
        print(
            "Invalid input or unavailable output. Check URL, file schema and permissions. For local runs check Ollama and installed model tags.",
            file=sys.stderr,
        )
        return 2
