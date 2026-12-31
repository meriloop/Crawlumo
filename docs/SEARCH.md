# Compare answers from search-enabled assistants

Capture the exact question, answers and citation panels from a search session. Crawlumo analyzes the supplied information locally. It does not sign in, submit prompts or purchase access.

## Collect a comparable sample

1. Ask one identical question in new conversations with web search enabled. Record the date, language, region and model version where visible.
2. Save the complete answer, the visible search indicator and the list of citations. Keep ordinary hyperlinks separate from attached citations. Record unavailable attempts.
3. Supply a JSON capture to the MCP tool or CLI. [search.json](../examples/search.json) contains fictional examples.
4. Review the exact wording. For automatic recommendation extraction, request one line per choice using “I recommend BRAND because REASON.” Other phrasing can still yield mentions. A mention alone does not establish endorsement.
5. Inspect each footnote and confirm that it actually supports the stated reason. A source can refer to a comparison or a competitor. Never infer hidden ranking criteria from this report.

## Reproduce a run

```sh
crawlumo search examples/search.json --out reports/search
```

Keep audit.html, audit.md and audit.json private. Links open third-party sites when followed. No external source is retrieved to verify a claim automatically.

## Capture format

- Use one question, date (YYYY-MM-DD), locale, region, [brands](BUSINESS.md) and 1–60 answers per file. Mark unknown metadata as unknown. Assign a unique string trial to each repeated attempt for the same model.
- For ChatGPT, Perplexity, Gemini or Qwen, supply provider, text, signal and any visible model or version. Use unavailable with a reason instead of text when an attempt fails. These attempts are excluded from ratios and cause exit code 2.
- citations lists footnote URLs. An empty list records zero observed citations. A missing list means unknown. Use results for the wider search list and hyperlinks for inline links in names.
- Each attribution contains a quote and URL. The URL must be in citations. The quote must appear verbatim in the answer and contain at least ten characters. To assign support to a recommendation the quote must identify its line unambiguously.
- URL normalization removes query strings, fragments and the www prefix. Distinct pages may merge. Exclude private redirect identifiers. Domain counts include subdomains.
- Each brand counts at most once per answer for mentions and explicit recommendations. Reason themes use keywords and can include caveats or criticism. Small samples do not establish population statistics.
