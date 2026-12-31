# How models describe a business

Compare answers against a dated snapshot of the site. Keep unprompted category questions separate from branded questions. Mentions, recommendations and citations describe the supplied sample. They do not measure search position or market share.

## Run a comparison

Supply a question panel and recorded answers through MCP or the CLI.

```sh
crawlumo demo --business --out reports/business
crawlumo site https://quiettime.example/ --discover --snapshot examples/site.json --study examples/panel.json --responses examples/responses.json --out reports/import
```

The demo uses fictional answers and sources. Its example review deliberately contrasts a one-day cutoff with a two-hour policy. Check the quoted page block, the answer and the date before changing a policy or editing a page.

## Optional local models

Use installed Ollama tags. Crawlumo does not download models. Site excerpts, prompts and answers are processed locally. Treat content as untrusted and exclude secrets. Model availability, context size and latency depend on the machine.

```sh
crawlumo site https://quiettime.example/ --discover --snapshot examples/site.json --study examples/panel.json --local gemma3:4b --local qwen2.5:14b --reviewer qwen2.5:14b --repeats 2 --out reports/local
```

Use an independent reviewer where possible. A model can repeat its own mistakes. A grounded answer can use supplied excerpts. A closed-book answer has no access to them. Neither mode establishes use of a live search engine.

## Data and interpretation

- [panel.json](../examples/panel.json) defines the panel, locale, region, 1–15 brands and 1–50 questions. Put the subject first. Each brand has a name, domain and optional aliases. Use distinct names and domains.
- Use category questions for comparisons. A brand named in a question can influence the answer. Include a literal excerpt in the evidence field of a brand question where relevant.
- [responses.json](../examples/responses.json) contains the model, version, mode, origin, question, date, trial and answer status. Keep different runs identifiable. Use explicit unavailable records for failed attempts. An empty citations array means no citations were observed. An omitted list means unknown.
- A review points to a numbered block in the same context snapshot. Verify both quotes. When you edit the page, generate a new review against the new context. Never copy an old review to a new snapshot.
- In the report, compare identical panels, dates, regions, modes and model versions. Inspect missing attempts and denominators. A single citation or matched claim cannot establish the accuracy of the entire answer.
- Keep exported reports private. The output can include original answers, excerpts and source URLs. See [privacy](PRIVACY.md) and [search capture](SEARCH.md).
