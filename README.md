<h1><img src="docs/crawlumo.svg" width="42" height="42" align="absmiddle" alt=""> Crawlumo</h1>

[![CI](https://github.com/meriloop/Crawlumo/actions/workflows/test.yml/badge.svg?branch=main)](https://github.com/meriloop/Crawlumo/actions/workflows/test.yml)
[![v0.2.0 Beta](https://img.shields.io/badge/v0.2.0-Beta-f4ad49)](https://github.com/meriloop/Crawlumo/releases/tag/v0.2.0)
[![Python 3.11.5+](https://img.shields.io/badge/Python-3.11.5%2B-16665b)](pyproject.toml)
[![MIT license](https://img.shields.io/badge/license-MIT-253a3b)](LICENSE)

**See what a crawler can read, what a browser renders, and where the two disagree.**

Crawlumo is a local MCP server for auditing development builds and deployed websites. Compare crawler rules, source HTML and rendered pages. Ask your assistant for evidence, a repair plan and a before-and-after report. Use the same checks from the CLI or in CI.

The offline demo needs no account, API key or running website. Live access is opt-in. Your MCP client may share results with its model provider.

[Documentation](docs/README.md) · [Quick start](#quick-start) · [Connect via MCP](#connect-via-mcp) · [Browser checks](docs/BROWSERS.md) · [Rules](docs/RULES.md) · [Privacy](docs/PRIVACY.md) · [MIT license](LICENSE)

![Crawlumo report for the fictional QuietTime website. Four pages were read and two have blockers. The report lists evidence and next steps.](docs/report.png)

*Actual HTML returned by `website_report` for a fictional four-page site. The example runs offline.*

## What can I fix with it?

> Why can visitors open our guide while a search crawler cannot read it?

In the offline example, the guide returns HTML, but line 2 of `robots.txt` blocks OAI-SearchBot from `/guide`. The help page has a separate indexing restriction. Crawlumo shows the rule and affected URL so the site owner can decide whether each restriction is intentional.

1. **Find the cause.** Compare the HTTP response, crawler rules and rendered page. Check whether a headline or link only appears after JavaScript runs.
2. **Plan the repair.** Ask your assistant for a scoped fix with `create_fix_plan`. Review the evidence before changing access rules or content.
3. **Verify the change.** Run the same audit again and use `compare_audits`. In the fictional example, pages with blockers drop from two to zero. One question still lacks evidence.

These checks measure access and content. They cannot predict whether a model will recommend or cite your site.

## Quick start

**MCP bundle** · [Download Crawlumo for a compatible host](https://github.com/meriloop/Crawlumo/releases/download/v0.2.0/crawlumo-0.2.0.mcpb). Requires support for MCPB 0.4 and uv. The first run downloads dependencies. Ask for `website_report` without a URL to try the offline demo. The bundle starts with live network access disabled. For authorized live URLs, browser checks or the CLI, follow the source installation below.

Download and extract the source or clone the repository. Open its root directory, where `pyproject.toml` lives. Use Python 3.11.5 or newer. These steps install the local source and do not require a Crawlumo release on PyPI.

```sh
python -m venv .venv
```

Activate it with `source .venv/bin/activate` on macOS or Linux, or `.\.venv\Scripts\Activate.ps1` in Windows PowerShell. Install the server from the checkout.

```sh
python -m pip install --upgrade pip
python -m pip install ".[mcp]"
crawlumo demo --out reports/before
crawlumo mcp --help
```

Open [the report preview](docs/report.png) or your own `reports/before/audit.html`. Expect four pages read and two pages with blockers. The demo uses fictional data. Installing dependencies may require network access.

For rendered audits and PDF export, add browser support in the same environment.

```sh
python -m pip install ".[mcp,browser]"
python -m playwright install chromium
```

## Connect via MCP

Register the [offline configuration](examples/mcp.json) with a client that can launch local stdio servers. If the client cannot find `crawlumo`, use the full path to the executable inside the environment.

```json
{
  "mcpServers": {
    "crawlumo": {
      "command": "crawlumo",
      "args": ["mcp"]
    }
  }
}
```

> Run `website_report` with no URL. Summarize the most important issues in this chat and explain what I should verify first.

The default response is a short text summary. To request an attachment, ask for a format by name. For example, **“Give me the demo as a PDF”** maps to `website_report` with `{"format":"pdf"}`.

| Format | Result |
| --- | --- |
| `chat` | Page counts, blockers, missing evidence and up to three priorities |
| `html` | A standalone report with filters, expandable evidence and printing |
| `pdf` | A printable A4 document rendered offline in a Chromium browser |
| `json` | The audit data for automation or comparison |
| `markdown` | A text report for reviews and issue trackers |

Attachments use embedded MCP resources. Your client decides how to display or save them. To export the **same measurement** in several formats, run `demo_audit` or `audit_site` with `full: true` once and pass the result to [`generate_report`](docs/MCP.md#report-delivery). Each new `website_report` call runs a fresh audit.

### Audit a development server

Use a trusted test server without credentials or private data. Replace both origins below with its address, including the port. This configuration enables source reads, real browser traffic and limited interaction.

```json
{
  "mcpServers": {
    "crawlumo": {
      "command": "crawlumo",
      "args": [
        "mcp",
        "--allow-local", "http://localhost:3000",
        "--observe-origin", "http://localhost:3000",
        "--interact"
      ]
    }
  }
}
```

Try this request in your MCP client after the test server starts.

> Use `website_report` on `http://localhost:3000/` with `scope: "devices"` and a limit of 3 pages. Compare desktop, tablet and mobile. Show the priorities in chat and identify any missing measurements. Do not edit the site.

For a deployed site, replace `--allow-local` with `--allow-origin` and use your authorized HTTPS origin in both places. Start with a small limit. Each readable page opens in three fresh browser contexts. Direct reports accept up to 10 pages. For a larger sample, use [`audit_site_devices`](docs/MCP.md#site-device-audit) with both permissions and `--interact`. It accepts up to 50 pages.

| Task | Tool | Guide |
| --- | --- | --- |
| Check crawl rules and source content | `audit_page`, `audit_site` | [Permissions](docs/MCP.md#permissions) |
| Inspect a JavaScript page on three screens | `audit_navigation` with `view: "all"` | [Navigation](docs/BROWSERS.md#headless-navigation) |
| Compare layout and content across devices | `audit_responsive` | [Responsive audit](docs/MCP.md#responsive-audit) |
| Compare HTML, rendered labels and an agent snapshot | `audit_browser` | [BrowserOS Neo, Playwright MCP and Chrome DevTools MCP](docs/BROWSERS.md) |
| Plan and verify repairs | `create_fix_plan`, `compare_audits` | [Repair planning](docs/MCP.md#repair-planning) |

Use `generate_report` with the full result of a supported audit. See the [MCP reference](docs/MCP.md) for input schemas, size limits and additional permissions.

## CLI and automation

For CLI-only use, install the core package with `python -m pip install .`. Generate two offline reports from the checkout.

```sh
crawlumo demo --out reports/before
crawlumo demo --after --out reports/after
```

Open `reports/before/audit.html` and `reports/after/audit.html`. The fictional scheduling service has two pages with blockers in the first run and zero in the second. Nine checks change. The question about backup storage still lacks evidence.

| File | What to look for |
| --- | --- |
| `audit.html` | Filter findings by URL or status and inspect the evidence |
| `audit.json` | Save a baseline for a repeatable comparison |
| `audit.md` | Share a reviewed summary with your team |
| `fixes.json` and `prompt.md` | Review repair tasks before giving them to a coding agent |

### Repeat a site audit from the command line

These snapshots are bundled with the checkout. Both commands run offline.

```sh
crawlumo site https://quiettime.example/ --discover --snapshot examples/site.json --questions examples/questions.json --out reports/site
crawlumo site https://quiettime.example/ --discover --snapshot examples/site-after.json --questions examples/questions.json --before reports/site/audit.json --out reports/recheck
```

Exit codes are `0` for completion, `1` for a breached threshold and `2` for invalid input or incomplete work.

### Optional checks

- [Business evidence](docs/BUSINESS.md) compares recorded answers with passages from the site. Try `crawlumo demo --business --out reports/business`.
- [Search responses](docs/SEARCH.md) compares imported ChatGPT, Perplexity, Gemini and Qwen answers. It separates cited sources from plain links. Try `crawlumo search examples/search.json --out reports/search`.
- [Product checks](docs/RULES.md) compare a catalog entry with visible and structured product details. Try `crawlumo demo --products --out reports/store`.

## Interpreting results

A successful browser capture can still reveal broken controls or missing content. In `audit_browser`, inspect [review actions](docs/BROWSERS.md#prioritizing-unresolved-rows) before proposing edits. An unresolved label alone does not establish a defect. A reachable link center does not prove checkout works. Crawler access does not guarantee indexing, citations or recommendations. [How checks are tested](docs/QUALITY.md)

Only audit sites you have permission to test. Real browser navigation runs page scripts, follows redirects and can contact third parties. Interaction can scroll and dismiss eligible overlays. Use a dedicated test environment. Keep reports private until reviewed. [Security policy](SECURITY.md)

## Project

[All guides](docs/README.md) · [Contributing](docs/CONTRIBUTING.md) · [Changelog](CHANGELOG.md) · [MIT license](LICENSE)
