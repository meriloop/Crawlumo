# Crawlumo MCP

[Run a background browser inside MCP](BROWSERS.md#headless-navigation) with `audit_navigation`. Each audit runs in an isolated browser session. [Client example](../examples/mcp-navigation.json)

[Client configuration](../examples/mcp.json)

Use audit_browser with [BrowserOS Neo, Playwright MCP, Chrome DevTools MCP](BROWSERS.md).


Install the `crawlumo` distribution from a trusted checkout with Python 3.11.5 or newer. The MCP client launches `crawlumo` with the `mcp` argument. Use a fresh environment to avoid command and import conflicts.

```sh
python -m pip install --upgrade pip
python -m pip install ".[mcp]"
crawlumo mcp --help
```

In a client that can launch subprocesses, register the executable using the following example. Substitute the absolute executable path from the virtual environment if the client cannot locate it.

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

Ask for `demo_audit` with `{"after":true}`. Expect four pages, nine differences and zero pages with blockers. Then try `audit_page` on https://quiettime.example/guide for an offline robots finding.

## Permissions

Network access is disabled by default. A client can launch the following command over stdio. Replace both examples with authorized targets or omit either permission.

```sh
crawlumo mcp --allow-local http://localhost:3000 --allow-origin https://example.org
```

- Use `--allow-local` for each trusted development server. Only HTTP or HTTPS on localhost, 127.0.0.1 or [::1] with an explicit port from 1024 to 65535 is supported. localhost connects to 127.0.0.1. Use [::1] for IPv6. TLS verification remains enabled. Local permission requires stdio.
- Serve only a dedicated test build with public-safe content. Permission covers every path on that origin. Avoid project roots, debug panels and authenticated sites. Never connect to a database or administration port. Revoke permissions by removing the flag and restarting the client. No file URLs or filesystem scanning.
- Default checks inspect HTML returned by the server. Client-rendered content may be absent. A local rule match cannot establish public accessibility. The HTTPS deployment check is inapplicable on loopback. Use the final URL after a domain change. Ensure robots.txt serves actual rules or a real 404/410, as an HTML fallback leaves crawler access unconfirmed.
- Try `audit_site` with `{"urls":["http://localhost:3000/"],"discover":true,"full":true}`. This follows eligible same-origin links up to ten pages total. Pass the full structured result to `generate_report` as audit, or two full results to `compare_audits` as before and after. Compare matching URLs over time. Development and production origins are distinct samples. Full output is capped at 2 MB. Omit full for a compact summary.
- To inspect one deployed page use `audit_page` with `{"url":"https://example.org/"}`.

Public HTTPS permissions are separate. To audit a real site, specify an exact authorized origin on startup, for example `crawlumo mcp --allow-origin https://example.org`. Repeat the flag for multiple origins. No query strings, custom public ports, inline credentials or implicit crawling. A snapshot is an object keyed by full URL including robots.txt. A missing record is an incomplete observation, never permission to contact the target. No arbitrary filesystem, orders, hosted model calls or write tools are available.

For trusted local clients supporting Streamable HTTP use `crawlumo mcp --transport streamable-http --port 8765`. Connect to `http://127.0.0.1:8765/mcp`. The origin flag controls outbound website reads. It is not client authentication. Never expose this endpoint to the internet. A cloud-only client cannot use this local setup directly.

## JavaScript websites

Use Python 3.11.5+ and install the browser engines you need in the same environment as the MCP executable. Run `python -m playwright install firefox webkit` for the optional engines. Edge uses an existing system installation.

~~~sh
python -m pip install ".[mcp,browser]"
python -m playwright install chromium
crawlumo mcp --browser --allow-local http://localhost:3000 --allow-origin https://example.org
~~~

In a stdio client append `--browser` to the server arguments. Set `view` on audit_page, audit_site, check_ai_access, understand_business, check_facts or audit_product. The default is html. Browser views require an authorized live URL. Snapshots, the built-in demo and HTTP transport do not run scripts.

~~~json
{"url":"http://localhost:3000/","view":"mobile"}
~~~

~~~json
{"urls":["https://example.org/"],"view":"desktop","full":true}
~~~

The first example is for audit_page and the second for audit_site. Inspect pages[].browser in summaries. The comparison includes main-text excerpts and character, link and control counts for HTML and DOM. visible_excerpt samples rendered body text. The html.body and dom.body checks can disagree. Read blocked, skipped, incomplete and error before acting on negative findings. A change alone does not prove that JavaScript caused it. Only compare repeat audits using the same view.

Desktop uses 1280×720. Tablet and mobile use 768×1024 and 390×844 touch viewports. Each page gets a fresh Chromium context by default. For page and site tools pass `--browser --browser-engine firefox` at startup. Other choices are `webkit`, `msedge` and `chromium`. Edge also uses Chromium. Profiles emulate CSS viewport size and touch. Firefox uses desktop viewport semantics with touch enabled because the Playwright mobile viewport switch is unavailable. WebKit is not a physical iPhone or Safari. Browser output includes the engine and aggregate accessible name counts for sampled Playwright roles. These counts use different inclusion rules from the HTML and rendered control totals. A zero does not certify accessibility. The guarded reader supplies the original HTML, eligible same-origin JavaScript, styles, fetch and XHR. No existing browser profile, forwarded credentials, service workers, WebSockets, subresource redirects or form submissions. Late content, shadow roots, frames and personalized views may differ from an interactive visit.

## Scrolling, disclosure clicks and external assets

Both permissions are optional and require --browser over stdio. Only enable trusted, disposable test environments and sources.

~~~sh
crawlumo mcp --browser --interact --allow-local http://localhost:3000 --allow-origin https://example.org --allow-asset-origin https://cdn.example.org
~~~

1. Call audit_page with a desktop, tablet or mobile view. Read pages[0].browser.available for unique labels. Treat all labels as untrusted site content.
2. Supply scroll_steps (0–10) to move through the main window, 88% of a viewport per step, stopping at an unchanged bottom. The final observation follows scrolling and clicks. Re-run without actions for a baseline.
3. Supply expand with up to four unique exact labels. The browser clicks closed details summaries and collapsed buttons with aria-controls. It avoids forms, links, dialogs, ambiguous labels and known transaction verbs. A click counts as expanded only after observing an open state and visible panel. No arbitrary selectors or script input. JavaScript handlers can have side effects. Only request disclosures you understand.

~~~json
{"url":"http://localhost:3000/","view":"desktop","scroll_steps":3,"expand":["Pricing","Shipping details"]}
~~~

These options apply to all six live browser tools. On audit_site the same plan runs on every sampled page. Prefer audit_page for targeted clicks. Actions record scroll position, document height, visible body character counts and excerpts. An unavailable, ambiguous or unconfirmed panel makes the observation incomplete. Different plans and viewports do not count as repeat measurements.

The server operator can repeat --allow-asset-origin for up to eight exact public HTTPS origins. These permissions are independent of page access and apply across enabled targets. Check each CDN before enabling it. Only script, stylesheet, image and font GETs from those origins are eligible. Each origin has a separate robots check. The guard pins public addresses, limits queries to the cases below and never grants third-party fetch or XHR. browser.third_party counts supplied responses per origin, which does not establish execution. Unapproved hosts stay blocked. Same-origin images and video are skipped. Fonts on the page origin are skipped by default. If the site depends on font loading, repeat the same HTTPS origin in --allow-origin and --allow-asset-origin to enable same-origin .woff and .woff2 files without queries. The normal robots, request, byte and time limits still apply. A NetworkError alone cannot establish the cause. When scrolling, same-origin fetch/XHR may use a single page number from 1 to 99. Eligible .js, .mjs and .css files on the page or approved CDNs may have one short hexadecimal or dotted version value (v, ver, version) or a numeric timestamp. Same-origin scripts and styles may also use one deployment identifier (dpl, 8–32 ASCII letters, digits, underscores or hyphens). Other queries stay disabled.

The worker waits at least 1.3 seconds for hydration and checks DOM quiet and network idle. Budgets include 32 permitted resource attempts by default, 8 MB of resources, a 2 MB DOM and 45 seconds per browser worker. Allow extra client time for the document and robots checks. Inspect blocked, skipped, actions and incomplete before interpreting findings. Browser data is observational. There is no login, pixel comparison or automated checkout.

## Diagnosing a partial browser audit

The worker processes up to four resources concurrently. Only permitted subresource requests use the attempt budget. Each public script or stylesheet with a network error or timeout can be retried once within the budget. A refusal does not trigger that retry. Reused connections are scoped to a host and worker thread. Cookies are cleared between requests.

For an authorized page with many dependencies, try `crawlumo mcp --browser --resource-limit 80 --allow-origin https://example.org`. The supported range is 1–128 per page. The independent byte and time limits still apply. Keep the same parameters for comparisons.

| Field in browser | Interpretation |
| --- | --- |
| attempts, retries | Subresource attempts including retries, and the retry count. Initial HTML and robots checks are separate. |
| blocked, skipped | Counts of limitations and deliberately omitted types. These counts can overlap with script failures. |
| issues | Up to 24 groups by reason, resource type, origin category and HTTP status. Unapproved domains and raw resource URLs are omitted. |
| asset_robots | HTTP status and retrieval error for an approved asset origin. robots_denied means an explicit rule. robots_unknown means permission could not be established. |
| errors | Exception categories without raw messages or stacks. A missing identifier or failed fetch may be caused by an unavailable dependency. |

A policy restriction such as origin_not_allowed, method or query_policy is a limit of this run. It does not show that the destination rejected a request. Refused HTTP requests, timeouts, browser restrictions and JavaScript exceptions are reported separately. Inspect the same page in a normal browser before recommending code changes. Missing errors do not establish successful execution when scripts could not load.

## Report delivery

Call `website_report` with no URL for an offline example or provide a URL on an enabled origin. Start with one of these inputs.

| Example | What happens |
| --- | --- |
| `{}` | Returns the synthetic summary as MCP text |
| `{"format":"html"}` | Sends the synthetic HTML report as an embedded resource |
| `{"url":"http://localhost:3000/","scope":"page"}` | Checks one HTML document and answers in chat |
| `{"url":"http://localhost:3000/","scope":"site","limit":3,"format":"markdown"}` | Discovers pages and returns Markdown |
| `{"url":"http://localhost:3000/","scope":"devices","limit":2,"format":"pdf"}` | Checks source and three viewports and prints an offline PDF |

The default scope is `page`. Site and device scopes use a default limit of three pages and a maximum of ten per direct report. Device checks require [both startup permissions and interaction](#site-device-audit). To export several formats without another visit, request a full audit first, then call `generate_report` with that object as `audit` and one `format`. A compact input can only provide a summary.

The default `chat` result is text. The other formats return an MCP embedded resource and filename metadata. HTML, JSON and Markdown are UTF-8 text. PDF is a base64-encoded binary resource. The URI is an identifier, not a download URL. The server does not write to a client path or store an audit between calls. File display depends on client support. PDF requires the browser extra and a local Chromium-family browser. Printing blocks page scripts and network access. Use a smaller audit if it exceeds the 2 MB input or 4 MB export limit. Client limits may be lower.

## Tool inputs

The default server advertises 16 tools. Enabling an observation origin adds `audit_navigation`. Adding `--interact` to that configuration also enables `audit_site_devices`. Availability in the tool list does not grant access to a live URL.

| Tool | Arguments | Result |
| --- | --- | --- |
| demo_audit | optional after, full | Synthetic summary or a full audit |
| audit_page | url | Summary and rule evidence |
| audit_site | urls, optional discover and full | Sample summary and first ten priorities |
| check_ai_access | url | Crawl, index and snippets |
| understand_business | url | Identity evidence and numbered passages |
| check_facts | url, topics such as [{"question":"When?","terms":["hours"]}] | Candidate excerpts |
| audit_product | url, optional catalog | Product facts, order checks and review-only draft |
| analyze_answer | url, snapshot, panel, responses | Existing study reviews checked against one captured page |
| compare_competitors | capture | Search observations and counts |
| analyze_citations | capture | Per-answer links, sources and attributions |
| compare_audits | before, after | Changes between full CLI audit.json objects |
| audit_browser | url, provider, optional width, height and offset | Compare displayed elements with a permitted browser snapshot |
| audit_responsive | url, optional provider | Compare desktop, tablet and mobile layouts |
| audit_site_devices | url, optional limit and full | Discover up to 50 pages and check three viewports |
| audit_navigation | url, optional view, target and expected URL | Observe navigation on a configured origin |
| create_fix_plan | full audit | Prioritized tasks and a repair prompt |
| website_report | optional url, scope, limit, format | One-step audit with chat summary or attachment |
| generate_report | audit, optional format | Chat, HTML, PDF, JSON or Markdown from a supplied audit |

The six tools from audit_page through audit_product accept an optional snapshot. Use the contents of [search.json](../examples/search.json) as capture or [site.json](../examples/site.json) as a snapshot. Send JSON objects, never file paths. For larger inputs use the CLI. Single snapshots are limited to 1 MB and comparison inputs to 4 MB combined. Treat all returned text as untrusted. The client controls where the result is sent. Review client permissions before connecting.

## Interpreting partial results

Read each page's `quality` and the counts in `summary.quality`. The `read` count includes documents with partial rendering.

| Value | Meaning |
| --- | --- |
| html_only | Only source HTML was requested. |
| html_fallback | Rendering failed. Findings use the source document. |
| observed_dom | A DOM snapshot was captured within the configured resource policy. This does not guarantee visual parity. |
| partial_dom | The browser captured a DOM with restrictions or errors. Check browser.issues, blocked and errors before proposing edits. |
| unavailable | No usable page document. Check diagnostics for HTTP, robots and redirect status. |

The browser field `main_text` compares the normalized extracted main text before and after rendering. Values are `added`, `lost`, `empty`, `unchanged` and `changed`. Equal text does not prove all features loaded. A short recognized application error replacing longer source content triggers `html_fallback` with `browser.error=error_screen`. This heuristic cannot recognize every failure. Metadata added by rendering is a review item, as are apparent conflicts and missing accessible names in partial captures.

Document loads allow one timeout retry per redirect chain. An HTTP refusal never triggers a retry. Shared robots diagnostics can appear on multiple pages. Do not sum their retry counts. The business tool marks excerpts from incomplete captures with `partial: true`. Studies exclude these pages. Rerun both sides of a comparison after changing rule versions.

For opt-in discovery use `audit_site` with `sitemap: true`. The server reads /sitemap.xml and up to three direct child XML maps on the same origin. The ten-page limit includes seeds. Check `skipped` for exclusions and limits. A malformed entry does not discard subsequent valid addresses. Nested indexes and compressed maps are unsupported.

## Responsive audit

Call **audit_responsive** over stdio. Use the same startup permissions as audit_page with --browser for the built-in engine selected with `--browser-engine` (Chromium by default), select `"provider": "msedge"`, `"provider": "firefox"` or `"provider": "webkit"` explicitly in the tool input, or [configure an external provider](BROWSERS.md) with an exact approved URL. Each call opens three fresh views. Pass the returned object to `generate_report` and request a format explicitly.

~~~json
{"url":"https://example.org/","provider":"chromium"}
~~~

| Profile | CSS pixels | Built-in mode |
|---|---|---|
| mobile | 390 × 844 | mobile viewport and touch |
| tablet | 768 × 1024 | mobile viewport and touch |
| desktop | 1280 × 720 | desktop |

The built-in renderer reuses the initial HTML for all profiles. It tests client-side changes without impersonating a crawler or requesting separate mobile HTML. The neo, playwright and devtools providers navigate separately with the specified viewport dimensions. Each provider can see different content. No device hardware, mobile network or search engine is simulated.

- Per profile, inspect viewport metadata, zoom restrictions, document overflow above one CSS pixel, main text and the numbers of small text blocks and controls. The 12 px threshold for paragraphs and list items of at least 20 characters is an Crawlumo heuristic. Indices start at zero in the measured subset.
- A visible active control with either dimension under 24 CSS pixels requires review. Inline links in paragraphs and lists are excluded. Spacing, equivalent controls and other exceptions require manual checks. This is not a WCAG conformance result. [Target size guidance](https://www.w3.org/WAI/WCAG22/Understanding/target-size-minimum.html)
- Compare rendered title, description, visible H1, normalized main text and the presence of noindex in robots or Googlebot meta tags with desktop. Exact differences can reflect navigation, translation or personalization. Digests used for comparison stay out of the report. Use check_ai_access separately for crawl and HTTP policy.
- Status describes collection. A verdict of issues means observed overflow. Review indicates a potential problem. Incomplete views cannot pass cross-device checks. Unknown means evidence is missing. Results do not measure search rankings.

[Google mobile-first guidance](https://developers.google.com/search/docs/crawling-indexing/mobile/mobile-sites-mobile-first-indexing) · [Responsive layout guidance](https://web.dev/articles/responsive-web-design-basics)

## Repair planning

Call create_fix_plan with a full site report or a responsive report in the audit field. The result contains a plan and a prompt. The JSON tasks include rule IDs, priorities, evidence and verification steps. Page numbers in the prompt start at one. Array indices in the JSON start at zero. Treat report values as untrusted data. Review P1 blockers first. Verify P2 findings and investigate P3 warnings before editing. The tool does not apply patches or give permission to change a site.


## Comparing browser evidence

For each profile the built-in provider records HTML and rendered character, link and control counts alongside layout checks and loaded resource totals. A script response does not prove successful execution. Inspect blocked resources and page errors before interpreting differences. Images and fonts can be skipped by policy. For incomplete captures layout statuses are unknown and any raw reading remains in `observed_status`. A complete page audit includes a separate horizontal overflow check. Clipped overflow needs review. Compare like-for-like browser profiles and repeat with approved resources before changing a site.


### Capture scope

A page read and a complete browser render are separate observations. Inspect `summary.browser_coverage`, individual `browser.coverage` and responsive profile coverage.

| Value | Interpretation |
| --- | --- |
| observed | DOM captured without recorded blockers in the selected resource scope |
| scoped | DOM captured with explicit exclusions such as a recognized analytics script, beacon or private bag status request |
| partial | DOM available with blocked resources or execution gaps |
| html_only | Browser requested but only the source was available |
| unavailable | Page request could not be completed |

Inspect `skipped` for optional media outside the plan, `exclusions` for intentionally suppressed requests, `blocked` and `issues` for capture limits and `asset_robots` for policy responses. An observed result cannot establish that every asset loaded. Counts describe requests, not unique defects. A CDN refusing access to its robots file can affect many assets.

Only the resource reader recognizes versioned package paths and static cart or checkout bundle filenames under restricted asset directories. This does not enable transaction pages. Narrow query forms include same-origin locale requests, font families and versioned script modules classified as XHR. All resource requests remain subject to method, origin, address, policy, size and time limits.

## Site device audit

Install the browser and MCP extras. Run a stdio server with both source access and browser access on the same trusted origin.

```sh
crawlumo mcp --allow-origin https://example.org --observe-origin https://example.org --interact
```

Call `audit_site_devices` with `{"url":"https://example.org/","limit":10}`. For local development use `--allow-local` instead of `--allow-origin` and set both origins to the same loopback URL including its port. The default limit is 50 URLs. Allow enough time for the full run, including at most one fresh retry per unstable profile. Use a small limit and `full: true` to request raw data for `create_fix_plan` or `generate_report` within the 2 MB input limit. Split larger exports into smaller samples.

Discovery uses /sitemap.xml, up to three child maps and internal source links. The browser runs scripts and third-party requests in fresh contexts. It may scroll or dismiss overlays. Each page uses desktop, tablet and mobile viewport emulation in one Chromium-family engine. A completed measurement does not certify every action or every layout rule. Review each URL and device separately. Redirect aliases remain separate measurements, with a distinct count of unique destinations. Unreadable pages are skipped in the browser. External sites, private areas, query variants and routes available only after interaction are outside discovery.
