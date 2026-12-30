# Moving from 0.1

## Distribution name

Use `crawlumo` for the distribution, executable, MCP server key and Python imports. Update scripts, environment variables (prefix `CRAWLUMO_`) and client configuration. Existing MCP tool names still work.

Create a fresh environment and install the checkout with `python -m pip install ".[mcp,browser]"`. Verify with `python -m pip show crawlumo` and `crawlumo mcp --help`. Point your client at the new executable and preserve your existing origin permissions.

## Python runtime

Use Python 3.11.5 or later. Recreate older virtual environments before installing the new build. The HTML parser now requires Soup Sieve 4 or later in the 4.x series. Point MCP clients at the executable in the new environment.

The default demo and URL audit now cover general websites. Add --products or --catalog to run the product module. The general rule set is versioned independently of old pilot outputs. Rerun both snapshots before interpreting a comparison.

Use a separate environment. Keep old results for historical reference. Run the same URLs again for a baseline. Scores and letter grades have no v2 equivalent.

| Earlier interface | Current interface |
|---|---|
| scan | page, with no automatic discovery |
| batch | site followed by explicit URLs |
| fix | page and inspect recommendations and draft |
| passed, points | pages[].checks[].status, severity, evidence |
| score | pages[].profiles with separate coverage |

The command names scan, fix and batch are aliases only. Replace previous flags and Python API calls. Consume schema_version 2.0 JSON and reject unrecognized versions. Use --before reports/before/audit.json with the same context. Review unknown separately from fail. The default success code describes completion only.


## Navigation completion

For new `audit_navigation` snapshots, read `strict_complete` to retain the prior rule. If absent on a historical snapshot, use its original `complete`. The new `complete` accepts secondary issues, while `impact.level` distinguishes clear, secondary, review and critical outcomes. Compare the two flags on the same navigation. Network counters and reasons still include secondary issues.
