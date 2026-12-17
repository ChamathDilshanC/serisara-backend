# Serisara backend

FastAPI service and Supabase database for Serisara, a Sri Lankan multi-stop trip planner. It verifies users, limits and caches paid map calls, ranks routes, and stores trips and curated places.

**Status:** in development, not deployed. The [API specification](docs/API_SPEC.md) marks which endpoints exist.

**Stack:** Python 3.12, FastAPI, Pydantic v2, asyncpg, Supabase Postgres with PostGIS, Upstash Redis, Google Routes and Places APIs, Vercel.

## Run it locally

You need [uv](https://docs.astral.sh/uv/), which installs Python 3.12 for you. Docker is needed for the database and the secret scan.

```bash
uv sync
cp .env.example .env          # then replace the placeholders you need
uv run uvicorn app.main:app --reload
```

Open <http://localhost:8000/docs>. The service refuses to start if a required variable is missing. It starts without a database or Redis, and `/v1/health/ready` then reports what is unavailable.

## Configuration

Every variable is described in [.env.example](.env.example). Required: `SUPABASE_URL`, `SUPABASE_SERVICE_ROLE_KEY`, `DATABASE_URL`, `GOOGLE_MAPS_SERVER_KEY`, `UPSTASH_REDIS_REST_URL`, `UPSTASH_REDIS_REST_TOKEN`.

## Test

```bash
uv run pytest --cov
```

All checks are listed in [quality gates](docs/QUALITY_GATES.md).

## Deploy

Vercel configuration is in [vercel.json](vercel.json). Nothing is deployed yet; see [deployment](docs/DEPLOYMENT.md).

## Layout

```text
app/main.py        Application factory and entry point
app/api/           Endpoints and shared clients
app/core/          Configuration, logging, errors, middleware, Redis client
app/db/            Connection pool and SQL
app/schemas/       Request and response models
app/services/      Business rules and provider adapters
scripts/           OpenAPI export
tests/             Unit and API tests
```

## Documentation

| Document | Content |
| --- | --- |
| [API specification](docs/API_SPEC.md) | Endpoints, errors, pagination, limits, idempotency |
| [Database schema](docs/DATABASE_SCHEMA.md) | Tables, policies, functions, migrations |
| [Security](docs/SECURITY.md) | Authentication, keys, data handling, threats |
| [Performance](docs/PERFORMANCE.md) | Caching, limits, cost, measurements |
| [Deployment](docs/DEPLOYMENT.md) | Environments, release, rollback |
| [Testing strategy](docs/TESTING_STRATEGY.md) | What is tested and how |
| [Coding standards](docs/CODING_STANDARDS.md) | Conventions |
| [Quality gates](docs/QUALITY_GATES.md) | Commands and thresholds |

Product and system-level documents are in the [main repository](https://github.com/ChamathDilshanC/serisara/tree/main/docs).

## Contributing

Read [AGENTS.md](AGENTS.md) and [CONTRIBUTING.md](CONTRIBUTING.md).

## License

No license has been chosen. All rights are reserved until one is added.
