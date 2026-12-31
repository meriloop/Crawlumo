# Maintainer checklist

The GitHub release title is `Crawlumo v0.2.0 Beta`. Use `v0.2.0` as the tag and mark the GitHub release as a pre-release. The package version is `0.2.0` with the Beta development classifier. MIT applies. Package publication and hosting remain separate decisions.

## Publication boundary

Publish only the repository containing this file. Do not initialize Git in its parent directory. Review the actual Git file list, including dotfiles. The only report image intended for distribution is the synthetic preview in `docs/report.png`. Inspect its metadata and visible text whenever it changes.

## Package identity

The repository is Crawlumo. The distribution name is `crawlumo`. Build into an empty output directory and expect `crawlumo-` filenames. Check the installed metadata with `python -m pip show crawlumo`. Confirm that `crawlumo` and `python -m crawlumo` both work. Never mix builds from the earlier distribution in the same environment.

## Preflight

- Confirm redistribution rights for the selected files, notices, contributor policy, attribution and commit identity. Verify LICENSE, metadata, third-party notices and the source archive.
- Inspect all public refs, commit metadata, tags, workflows, example data and archives. Exclude private history, local reports, model captures and customer data. Use only the reviewed source tree. Never transfer a private checkout or its Git directory.
- Install the test extras per [CONTRIBUTING](CONTRIBUTING.md). Verify tests, offline examples, MCP handshakes, report exports and links. Run a clean build using `python -m build`. Install wheel and source archive separately in clean environments. Confirm `python -m pip check`.
- Check repository and package names before creating anything. Enable private security reporting, review branch protection, set workflow permissions to read-only and review dependencies. Arrange a private contact for community concerns.

### Local checks

Run in a fresh environment. The dependency audit queries a public advisory service with package names and versions. Use a public-dependency environment only.

```sh
python -m pip install --upgrade pip
python -m pip install ".[test,browser,mcp]" build ruff pip-audit
python -m ruff check src tests
python -m ruff format --check src tests
python -m pytest -q
python -m pip check
python -m pip_audit --skip-editable
python -m build
git status --short --untracked-files=all
git ls-files --cached --others --exclude-standard
git diff --cached --check
```

Check any skipped packages individually. Review the generated wheel and source manifest for private paths and extra files. Repeat the offline demos from outside the checkout. The CI workflow exercises both archive formats. A passing scan cannot establish the absence of secrets or unknown vulnerabilities.

## After separate release approval

Prepare a reviewed initial commit with the actual approved author and date. Require passing CI on the release commit. Review the files and checksums again before tagging. Publishing the GitHub repository and PyPI are separate decisions.

## Composite action

After checkout and Python setup on a Linux runner, reference the local action as follows. Other repositories should pin the published action to a reviewed commit SHA.

```yaml
- uses: ./
  id: readiness
  with:
    url: https://quiettime.example/
    snapshot: examples/site-after.json
    fail-on: blocker
```

The snapshot input is optional. Omitting it sends live requests to the supplied address. Use only trusted configuration. The action creates an isolated environment and reports the runner-local directory in the report output. It never uploads output artifacts.
