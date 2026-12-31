# Synthetic evaluation

The main demonstration runs the audit on four linked pages of a fictional service. Before changes, two pages have blockers. The repeat sample changes nine rule/page statuses, retrieves one additional question excerpt and still leaves one supplied question unresolved. The answer observations are held constant. Tests also cover publishing, documentation, software, local business, FAQ markup, manual imports, loopback development servers, export parity and rendering. These cases test rule behavior only. A separate limited trial used public HTML to refine the rules. No claims about live search ranking or model performance were tested.

## Optional product module

Run `python -m pip install ".[test,browser]"`, install Chromium with Playwright and set CRAWLUMO_BROWSER=1 before `python -m pytest -qs`. Without this variable the suite evaluates the 50 static rows and skips browser verification.

The fixture set in tests/holdout.csv has 60 distinct SKUs, 15 variant groups, 10 availability conflicts, 10 inline JavaScript cases and four languages. Each row has an explicit expected class. A second mechanical check compares the input pair using decimal values before running the validator. This is internal labeling with shared templates. There was no external annotator or field trial.

| Expected | Conflict | Clear | Unknown |
|---|---:|---:|---:|
| Conflict | 23 | 0 | 0 |
| Clear | 0 | 32 | 0 |
| Ambiguous | 0 | 0 | 5 |

First run on these inputs produced two false price conflicts among the 32 clear cards and an extra price flag on one stock conflict. Decimal normalization corrected all three. On replay, price matched 8/8, currency 5/5 and stock 10/10 conflicts. Precision on known cards was 23/23 and recall 23/23, with 5/60 unresolved. No write authorizations were issued in 60 cases. The set is now a regression suite. It cannot establish performance on independent shops or predict AI answers. Independent double review and a fresh holdout with real conflicts are outstanding.


## Isolated rendering

Install the browser and MCP extras and run `python -m playwright install chromium firefox webkit`. Set `CRAWLUMO_BROWSER=1`, `CRAWLUMO_TEST_FIREFOX=1` and `CRAWLUMO_TEST_WEBKIT=1` for the local browser suite. The tests use synthetic documents and an ephemeral loopback server. They verify JavaScript rendering and reject disallowed cross-origin, POST and robots-disallowed requests. If WebKit is installed in a separate Playwright cache, point `CRAWLUMO_TEST_WEBKIT_PATH` at that cache for the WebKit test only.
