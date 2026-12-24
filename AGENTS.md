# AGENTS.md: Serisara - සැරිසරා backend

Rules for working in `serisara-backend`. The canonical policy is the main repository's [AGENTS.md](https://github.com/ChamathDilshanC/serisara/blob/main/AGENTS.md) (locally `../../AGENTS.md` when this repository is checked out as a submodule). Read it first: classification, branching, source headers, documentation synchronization, commits, pull requests, branch preservation, authorship, prohibited operations, Definition of Done and reporting all apply here unchanged. If you cannot open it, follow the essentials below and say so in your report.

## Essentials if the main policy is unavailable

- One branch per task: `<type>/<kebab-case>`. Never commit to `main`, force-push, rewrite history or delete a branch, before or after merging.
- Conventional Commits. Author is ChamathDilshanC with a confirmed email, set with `git config --local`. No co-author trailers, generated-by text or tool names.
- Stage explicit paths; never `git add .` or `git add -A`.
- Docs change in the same pull request as the code. Merge with `gh pr merge <n> --merge --delete-branch=false` after CI passes.
- Never commit secrets, deploy to production or run a hosted migration without explicit authorization. A Brand Book is created only on explicit request.

## Required reading

1. Main `AGENTS.md`, then this file
2. [README.md](README.md)
3. [docs/CODING_STANDARDS.md](docs/CODING_STANDARDS.md) and [docs/QUALITY_GATES.md](docs/QUALITY_GATES.md)
4. The documents for the area you touch: [API](docs/API_SPEC.md), [database](docs/DATABASE_SCHEMA.md), [security](docs/SECURITY.md), [performance](docs/PERFORMANCE.md), [testing](docs/TESTING_STRATEGY.md), [deployment](docs/DEPLOYMENT.md)

## Layout and boundaries

| Path | Responsibility | May import |
| --- | --- | --- |
| `app/api/v1/` | HTTP only: parse, authenticate, limit, call a service, shape the response | services, schemas, core |
| `app/api/pages/` | HTML pages for people: form in, page out. No scripts, every text escaped, texts in JSON files | services, schemas, core |
| `app/services/` | Business rules, provider adapters | db, schemas, core |
| `app/db/` | Pool and SQL | core |
| `app/schemas/` | Pydantic models | nothing from `app` except other schemas |
| `app/core/` | Config, logging, errors, security, limits, cache | nothing from api, services or db |
| `supabase/` | Migrations, seed, local configuration | |
| `tests/` | `unit`, `api`, `db`, `redis`, `load` | |
| `docs/ADR/` | Decisions that affect only this service | |

Routers never call Geoapify or write SQL. Services never raise HTTP exceptions; they raise typed errors from `app/core/errors.py`.

## Python and FastAPI rules

- Python 3.12, `uv` only. Change dependencies with `uv add` or `uv remove` and commit `uv.lock`.
- `mypy --strict` passes on `app`. No `Any` in signatures where a real type exists; any ignore names its error code and reason.
- Everything on the request path is async. Run unavoidable blocking calls in a thread.
- One HTTP client, pool and Redis client per process, created in the lifespan. No module-level mutable state that instances would need to share.
- Every endpoint has a typed response model, a docstring, documented error responses, a rate-limit decision and an authentication decision.
- Every external call has a timeout. Retries: one, with jitter, for timeouts and 5xx only.
- Raise the typed errors; every error response is RFC 9457 problem details.
- Log events, not sentences. Never log tokens, keys, query strings, request bodies or user coordinates.

## Provider rules

- All calls go through `GeoapifyClient`, which checks the credit budget first and records the call in `api_usage`. Pass the right cost; a wrong one breaks the budget.
- The key is part of the address. Never log an address, or the message of an HTTP error.
- Never call the real Geoapify API from tests or CI.
- Cache with a documented key, lifetime and reason. Geoapify allows storing its answers; see [ADR 0004](docs/ADR/0004-geoapify-for-places-and-routes.md).
- Never use a Google Maps Platform API, SDK or key.

## Database rules

- Create migrations with `npx supabase migration new <name>`. Never edit one that has been applied to a hosted project.
- Every table in `public` has row level security enabled and explicit grants. Functions set `search_path = ''` and qualify names.
- Enforce integrity with constraints first, triggers second, application code last.
- All SQL is parameterized. Every list is bounded.
- The backend role bypasses row level security: filter or check ownership in every query on user data.
- Document rollback for each migration in [docs/DATABASE_SCHEMA.md](docs/DATABASE_SCHEMA.md).

## Testing rules

- Cover success, validation, authentication, authorization, provider failure and limits.
- Mock HTTP at the transport level with `respx`, using documented response shapes.
- Database and Redis tests run against local containers. If Docker is missing, report them as blocked, not passed.
- Never lower a threshold or weaken an assertion to get a green run.
