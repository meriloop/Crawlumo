# Contributing to Crawlumo

Contribute only code you have permission to share under the [MIT license](../LICENSE). Keep private reports out of issues and pull requests.

## Develop

Use a Python 3.11.5+ virtual environment from the repository root.

```sh
python -m pip install --upgrade pip
python -m pip install ".[test,mcp,browser]" ruff
python -m playwright install chromium
python -m pytest -q
ruff check .
ruff format --check .
```

Set CRAWLUMO_BROWSER=1 for Chromium tests. The MCP suite starts a subprocess on stdio and an ephemeral loopback HTTP server. The test examples are fictional and should work offline once dependencies are installed.

## Change a rule

1. Write a minimal synthetic fixture on a reserved .example host and reproduce the incorrect outcome.
2. Add a positive case, a counterexample and a missing-evidence case. Include the page, selected variant and observation type when applicable.
3. Preserve identifiers, cite the observation and explain the effect of a failure. Update the rule version when semantics change. Avoid changing statuses solely to improve a score.
4. Run CLI, MCP and browser tests. Check the diff for non-deterministic data and sensitive paths.

See [architecture](ARCHITECTURE.md), [rule semantics](RULES.md), [testing](QUALITY.md) and [security](../SECURITY.md). Use a short description of the reason and observed behavior in each change. Never include an actual customer audit or private model transcript.
