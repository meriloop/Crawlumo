# Architecture

The Python package is the source of audit rules. Browser reports, the CLI and MCP use the same observations and comparison functions.

| Boundary | Code | Responsibility |
| --- | --- | --- |
| Acquisition | scan.py, inputs.py, browser.py, live_dom.py | Public GETs, local snapshots, offline replay and opt-in Chromium, Edge, Firefox or WebKit DOM capture with guarded resource reads |
| Evaluation | contract.py, overview.py, scan.py | Evidence, profiles, comparable observations and priority rules |
| Studies | evidence.py, study.py, inference.py | Bounded passages, supplied responses and opt-in local inference |
| Search | search.py, search_import.py, search_local.py | Distinguish mentions, recommendations and citations |
| Interfaces | cli.py, mcp_server.py, report_delivery.py | CLI commands, permission-scoped MCP tools and in-memory reports |
| Output | output.py, dashboard.py, study_report.py, search_ui.py | HTML, Markdown and JSON |
| Local development | mcp_server.py, scan.py | Explicit stdio permission for a loopback origin and port |

Page mode never silently expands to the site. Site mode operates on a bounded sample. MCP takes at most ten pages including optional discovery. A snapshot cannot fall through to a live fetch. Unknown and unavailable outcomes are visible. An AI answer cannot override technical checks.
