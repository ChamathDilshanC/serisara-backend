# Quality gates

Run these from the repository root before every push. CI runs the same commands on Ubuntu.

| Gate | Command | Threshold | Status |
| --- | --- | --- | --- |
| Install | `uv sync --frozen` | Lockfile current | Implemented |
| Lint | `uv run ruff check .` | No findings | Implemented |
| Format | `uv run ruff format --check .` | No differences | Implemented |
| Types | `uv run mypy app scripts` | No errors, strict | Implemented |
| Migrations | `npx supabase db reset` (CI: `supabase db start`) | Apply cleanly to a fresh database | Implemented |
| Schema lint | `npx supabase db lint --schema public --level warning --fail-on warning` | No findings | Implemented |
| Tests | `TEST_DATABASE_URL=... uv run pytest --cov` | All pass; at least 85 percent line and branch coverage on `app` | Implemented |
| Dependencies | `uv run pip-audit` | No known vulnerability | Implemented |
| Secrets | `docker run --rm -v "$PWD:/repo" ghcr.io/gitleaks/gitleaks:v8.30.1 git /repo --redact` | No finding | Implemented |
| API contract | `uv run python scripts/export_openapi.py openapi.json`, then `uv run openapi-spec-validator openapi.json` | Valid document | Implemented |
| Documentation | Part of `pytest` | Endpoint table, settings and links in sync | Implemented |

Without `TEST_DATABASE_URL`, the database tests are **skipped, not passed**; report them that way. With the local stack running, use:

```bash
TEST_DATABASE_URL=postgresql://postgres:postgres@127.0.0.1:55322/postgres uv run pytest --cov
```

The workflow is [.github/workflows/ci.yml](../.github/workflows/ci.yml). It has read-only permissions, uses actions pinned to commit hashes, and needs no secrets. The OpenAPI document is uploaded as a build artifact.

A pull request merges only when every job passes on its latest commit. Branch protection is not configured on GitHub, so this is enforced by policy.
