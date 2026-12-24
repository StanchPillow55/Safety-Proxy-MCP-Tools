# Workflows

| File | Runs on | Fails when |
|------|---------|------------|
| `test.yml` | push, pull request | A test fails, or coverage is below 70% |
| `quality.yml` | push, pull request | Black or Ruff complain; see the file for the advisory checks |
| `exploit-smoke.yml` | push, pull request, daily | Fewer than 70% of attacks blocked, or more than 1% of harmless calls denied |
| `load.yml` | push, pull request, weekly | p95 above 150 ms or 1% errors with 50 users |
| `test-partner-b.yml` | push, pull request | Model adapter, shim or exploit-runner tests fail |
| `policy-release.yml` | tag `policy-v*` | See [POLICY_RELEASE.md](POLICY_RELEASE.md) |
| `release.yml` | tag `v*` | See [docs/SECURITY.md](../../docs/SECURITY.md) |

CI has no model weights. The exploit job therefore measures the built-in rules alone, and its limit
is 70% instead of the project's target of 90%.

A failing job blocks a merge only if branch protection requires it.

The same checks locally:

```bash
black --check . && ruff check .
pytest --cov=proxy --cov=models --cov-fail-under=70
```
