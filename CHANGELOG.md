# Changelog

## v0.2.0 Beta

### Browser evidence

- Compare links, headings, buttons and tabs with browser snapshots. Confirm omitted names independently and retain conflicting or missing evidence for review.
- Separate keyboard, spoken-name, identity, heading and disabled-state checks. Report filtered labels separately.
- Report the Crawlumo version during MCP initialization.

### Server and audits

* Use Crawlumo across the MCP server, reports, Python package and CLI.

* Require Python 3.11.5 or newer and Soup Sieve 4.x for HTML parsing.
* Check a target again after scrolling or dismissing an overlay when new resources are still loading. Preserve failures and cap the extra wait at 2.5 seconds.

* Added audit_responsive, tablet support, separate device findings and mobile/desktop parity checks. Embedded desktop now uses 1280 × 720. Repeat earlier baselines.
* Standardized external browser viewports at 1280 × 720 CSS pixels. Added explicit width and height, mismatch detection, region counts and a longer stability check. Rerun historical comparisons with matching dimensions.
* Removed HTML preview limits from browser comparisons. Increased the bounded DOM sample, checked stability, counted unnamed roles, enabled detailed accessibility snapshots and separated acquisition reasons from label comparison limits.
* Added audit_browser for BrowserOS Neo, Playwright MCP and Chrome DevTools MCP. Browser comparisons require explicit, exact startup permissions over stdio.
* Support explicitly approved WOFF and WOFF2 assets on the page origin. Report NetworkError without storing exception text.
* Compare extracted main text, detect common application error screens and distinguish newly added metadata from conflicts. Support same-origin deployment versions and up to 128 explicitly configured resource attempts.
* Added acquisition quality, diagnostic reasons for stopped redirects and one timeout retry per document chain. Missing content in incomplete renders now requires verification. Rerun baselines with rules universal.4.
* Added opt-in MCP sitemap discovery, bounded index support and decoding for common legacy character sets.
* Separated browser policy limits, robots decisions, HTTP failures and script exceptions. Added bounded concurrent resource loading, timeout retries and a configurable attempt budget.
* Added bounded page scrolling, verified disclosure clicks and explicit HTTPS asset permissions. Repeat comparisons check the interaction plan.
* Added optional desktop and mobile Chromium observations for live MCP audits, with separate HTML evidence and resource diagnostics.
* Added MCP tools over stdio and local Streamable HTTP, opt-in loopback development audits, bounded discovery, full report chaining and a composite GitHub Action.
* Added search comparison for four web apps, saved API responses and local snippets. Separate explicit recommendations, answer links, inline citations and candidate sources.
* Added optional local model runs and imported responses, site evidence pairs, competitor mentions, citations, paired trends and an offline business demo.
* Updated the rules after a public-page trial. Improved accessible names, page typing, form targets, coverage beyond the evidence preview, publisher identification and handling of unverified canonical addresses and unmatched offers. Access errors no longer create speculative policy tasks.
* Introduced a general website audit with rule-based page profiles, question excerpts, prioritized tasks and repeat comparisons. The product module is opt-in.
* Replaced points and grades with versioned checks, evidence and coverage.
* Separated exact-page scans, site samples, HTML and optional DOM replay.
* Added product comparisons, crawler policies, offline reports, synthetic examples and manual answer observations.
* Removed automatic page substitution, speculative feed generation and all write operations. Legacy research tools are outside this package.

* Licensed Crawlumo under MIT. The release includes the MCP server, CLI and local reports.

### Local repair workflow

- Added structured repair tasks, a coding brief and offline reports.
- Added direct MCP summaries and on-demand HTML, PDF, JSON and Markdown report resources.
- Enabled Firefox and WebKit for guarded page, site and responsive audits. Separated exclusions from failed resource loads and corrected static bundle handling.
- Added opt-in Edge rendering, browser role counts, HTML and DOM comparisons, and incomplete layout handling. Repair prompts include device evidence.
- Grouped page evidence by status and URL, added control paths to repair prompts and separated unresolved observations from failed checks.
- Scoped duplicate title guidance to page titles and repeat verification.
- Standardized the interface, examples, documentation and report language on English.
- Kept device comparisons focused on rendered content, interaction targets and indexing directives.
