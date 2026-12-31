# Interpreting an audit

Run `crawlumo --help` for flags. The URLs below use a reserved example host. Replace it with a public site you are authorized to test. The demo runs offline.

```sh
crawlumo page https://shop.example/lamps/l1 --manifest --out reports/a
crawlumo site https://shop.example/ --discover --sitemap --out reports/b
crawlumo page https://shop.example/lamps/l1 --catalog examples/catalog.json --answers examples/answers.json --before reports/a/audit.json --out reports/c
```

Without --out use --format json, md or html. With --out all three files are written. Print the HTML for PDF. Filter by locale, URL, status or answer text. For CI use --fail-on blocker, fail or unknown. The last includes failures and unknowns. Exit 2 takes precedence on incomplete runs.

## Website audit

Use `website_report` in an MCP client or run `crawlumo demo --out reports/demo` for an offline example.

The default module checks readable HTML, optional DOM, transport, document structure, identity, sources, navigation and controls. It checks declared organization and service names against page text. It can flag local address and software version mismatches, incomplete article dates, weak labels and duplicate titles. Dates are checked for parseability, not factual accuracy. Presence of authorship metadata, a form target, a code example or a documentation link is limited evidence. Actions are never executed. All parsed links and controls are checked for labels. The details retain the first 150 links, 60 controls and up to ten examples per label issue. Empty names fail the static rule. Context-dependent names and multiple primary headings need review. Missing HTML canonical links are unknown because duplicates and HTTP alternatives may be intentional. Site names in metadata are kept separate from declared organizations. An unmatched offer is reported separately without asserting a price discrepancy. Boilerplate filters and language handling are heuristic.

Inspect the priority list, then the source excerpt and page record. A blocker takes precedence over compliance percentages. Site counts pool applicable rule/page observations within a profile. Affected URL counts group the same rule and status. No universal ranking is calculated. The first sampled page is the entry for reachability checks. A missing path within a partial sample is unknown. Rules tied to a sample require matching sample versions for comparison.

Use --questions examples/questions.json for up to 100 questions, each with 1–12 literal terms. All terms must match in the same text block, limited to the first 360 characters. Results are candidate snippets for review. Heading questions followed by paragraphs are detected separately. Missing matches do not imply absence from the entire website. User-defined questions, answer imports and technical checks remain independent.

## Offline input

`crawlumo page https://shop.example/lamps/l1 --snapshot examples/snapshot.json --catalog examples/catalog.json --out reports/sample`

The snapshot maps exact URLs (including robots.txt) to status, optional text, and optional headers. Missing responses remain unavailable. There is no HTTP fallback. Observation time is the analysis time. Use current inputs for period-sensitive offers. Use unique JSON keys and strings for catalog values. The only optional Boolean flags are sale, discount and personalized. These suppress comparison when true. Review source timestamps separately.

## Boundaries

* Page fetches the input and up to five same-origin redirects. Site deduplicates a single origin in input order. Optional sitemap reads a simple /sitemap.xml URL set. Optional discovery adds same-origin links from each page in document order. Only the first 100 accepted links per page are considered. The sample stops at 50 pages. Repeat with the saved sample as explicit arguments, without discovery. Templates are path heuristics. Coverage describes the selected pages only.
* Public requests use standard ports, public addresses, identity encoding, a 2 MB response limit and UTF-8. No fallback impersonation. A refusal, network failure or unconfirmed crawler access prevents a successful page reading. Local MCP audits require explicit loopback permission, use up to ten pages and mark the production HTTPS check as inapplicable. A missing robots file (404/410) is recorded separately. Other robots errors lead to unknown. Review redirects and allowed header fields in the full record.
* Local robots evaluation uses matching groups, path and query, wildcard and end anchors, longest literal match and Allow on ties. Search profiles cover Googlebot, Bingbot, OAI-SearchBot, Claude-SearchBot and PerplexityBot. Only Google and Bing profiles include local noindex and snippet checks. Training and user-triggered agent names are separate informational path matches. Providers may interpret directives differently. No visit is observed. Optional llms.txt classification contributes no points.
* Reference material includes [RFC 9309](https://www.rfc-editor.org/rfc/rfc9309), [Google](https://developers.google.com/search/docs/crawling-indexing/robots-meta-tag), [Bing](https://blogs.bing.com/webmaster/2020/4/Announcing-new-options-for-webmasters-to-control-their-snippets-at-Bing), [OpenAI](https://developers.openai.com/api/docs/bots), [Anthropic](https://support.claude.com/en/articles/8896518-does-anthropic-crawl-data-from-the-web-and-how-can-site-owners-block-the-crawler) and [Perplexity](https://docs.perplexity.ai/docs/resources/perplexity-crawlers).
* Optional --replay requires `python -m pip install ".[browser]"` and `python -m playwright install chromium`. It loads the captured HTML offline, waits 250 ms after DOMContentLoaded and records a separate DOM snapshot hash. External scripts, location-dependent behavior, delayed content and styles can differ from a live visit. Inspect both sources. A replay failure leaves static findings available.
* Checks use pass, fail, unknown and na. Blockers take precedence. Coverage counts known outcomes over applicable checks. Compliance counts passes over known outcomes and is hidden below 80% coverage or on incomplete pages. Empty denominators are null. Compare only matching URLs, entity, rule version, representation and context. Unmatched pages have no change row.

## Optional product data

Enable with --products or --catalog. Use crawlumo demo --products for the independent store example.

Catalog JSON is keyed by exact final URL. See [catalog.json](../examples/catalog.json). Use a revision from the same observation window. A matching fixture has a canonical URL, html lang, a main element with data-sku, data-market, data-tax and data-unit matching the catalog, visible .price and .stock, and JSON-LD Product with name, sku and a single applicable Offer. Use decimal strings and currency codes. Comma fractions are accepted when unambiguous. Zero must be explicit. Do not provide ranges, conditional or personalized prices. Availability uses schema.org values. Date checks use UTC. No currency conversions.

ProductGroup variants, nested nodes, @graph and local @id references are supported within this limited profile. Microdata is recorded separately. Hidden styles, recommendations and purchase controls are heuristic. Button labels in English, Russian, Spanish and Chinese indicate controls only. Ambiguity needs review. Drafts describe proposed field changes to existing markup and require human confirmation. There is no automatic edit, feed upload, checkout or remote validation.

## Manual answer observations

For search recommendations across web apps, use [crawlumo search](SEARCH.md).

For full text, model comparisons and provider citations, use --study with --responses or --local. See [business studies](BUSINESS.md). The separate --answers option is a legacy summary.

Use [answers.json](../examples/answers.json) only for observations you are allowed to record. Each row names a versioned question panel, question, model version, locale, region, date and unique trial. Use unknown when the region is unavailable. Set status to unavailable for a failed trial. Observed trials require a boolean mentioned and a list of explicitly cited source URLs. Duplicate trials are counted once. Conflicting duplicates are rejected. Each date and context has separate counts of attempts, answers, mentions, answers with citations and distinct cited URLs per answer. Changes across dates are descriptive. There is no inference of factual accuracy, causation or search position.
