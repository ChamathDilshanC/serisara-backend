# Serisara - සැරිසරා backend

FastAPI service and Supabase database for Serisara, a Sri Lankan multi-stop trip planner. It verifies users, computes routes and searches places within the credits of a free map plan, shows the weather, and stores trips and curated places.

**Status:** every version 1 endpoint is implemented and tested locally. Nothing is deployed.

**Stack:** Python 3.12, FastAPI, Pydantic v2, asyncpg, Supabase Postgres with PostGIS, Upstash Redis, Geoapify, MET Norway, Vercel.

## Run it locally

You need [uv](https://docs.astral.sh/uv/), which installs Python 3.12 for you. Docker is needed for the database and the secret scan.

```bash
uv sync
npx supabase start            # Postgres, Auth and Storage in Docker, on ports 553xx
docker compose up -d --wait   # Redis with an Upstash-compatible proxy, on port 58079
cp .env.example .env          # then replace the placeholders you need
uv run uvicorn app.main:app --reload
```

The values in `.env.example` match these local services. Only the Geoapify key and the Supabase service role key (`npx supabase status`) are left to fill in.

Emails from the local Supabase, such as sign-in codes, are not sent; read them at <http://127.0.0.1:55324>.

The migrations add 32 published places, for example around Kandy, Ella and Galle. The seed adds sample places as drafts with unverified positions, so the API hides them. To see those and the sample offline region too, publish them in your local database:

```bash
docker exec supabase_db_serisara psql -U postgres -c "update public.places set status = 'published'; update public.offline_regions set status = 'published'"
```

To use the app on a real phone, follow [testing with a phone](docs/PHONE_TESTING.md).

Open <http://localhost:8000> for an overview and <http://localhost:8000/docs> for the API. The service refuses to start if a required variable is missing. It starts without a database or Redis, and `/v1/health/ready` then reports what is unavailable.

## Configuration

Every variable is described in [.env.example](.env.example). Required: `SUPABASE_URL`, `SUPABASE_SERVICE_ROLE_KEY`, `DATABASE_URL`, `GEOAPIFY_API_KEY`, `UPSTASH_REDIS_REST_URL`, `UPSTASH_REDIS_REST_TOKEN`. The weather also needs `MET_NORWAY_CONTACT`.

## Test

```bash
export TEST_DATABASE_URL=postgresql://postgres:postgres@127.0.0.1:55322/postgres
export TEST_UPSTASH_URL=http://127.0.0.1:58079
uv run pytest --cov
```

In PowerShell, use `$env:NAME = "value"` instead of `export`. Without these variables, the database and Redis tests are skipped.

All checks are listed in [quality gates](docs/QUALITY_GATES.md).

## Deploy

Vercel configuration is in [vercel.json](vercel.json). Nothing is deployed yet; see [deployment](docs/DEPLOYMENT.md).

## Layout

```text
app/main.py        Application factory and entry point
app/api/           Endpoints, web pages for people and shared clients
app/core/          Configuration, logging, errors, middleware, Redis client
app/db/            Connection pool and SQL
app/schemas/       Request and response models
app/services/      Business rules and provider adapters
i18n-review/       Texts for the review by native speakers
legal/             Drafts of the terms of use and the privacy policy
scripts/           OpenAPI export, translation review, manual Geoapify smoke test, photo import
supabase/          Migrations, seed and local configuration
tests/             Unit, API, database, Redis and load tests
compose.yaml       Local Redis
```

## Documentation

| Document | Content |
| --- | --- |
| [API specification](docs/API_SPEC.md) | Endpoints, errors, pagination, limits, idempotency |
| [Database schema](docs/DATABASE_SCHEMA.md) | Tables, policies, functions, migrations |
| [Security](docs/SECURITY.md) | Authentication, keys, data handling, threats |
| [Performance](docs/PERFORMANCE.md) | Limits, cost, caching, measurements |
| [Deployment](docs/DEPLOYMENT.md) | Environments, release, rollback |
| [Testing with a phone](docs/PHONE_TESTING.md) | Reaching this backend from a phone in the same Wi-Fi |
| [Testing strategy](docs/TESTING_STRATEGY.md) | What is tested and how |
| [Coding standards](docs/CODING_STANDARDS.md) | Conventions |
| [Quality gates](docs/QUALITY_GATES.md) | Commands and thresholds |
| [Review of the translations](i18n-review/README.md) | File for native speakers, export and import |
| [Terms and privacy policy](legal/README.md) | Drafts, and what the owner has to do before publishing them |

Product and system-level documents are in the [main repository](https://github.com/ChamathDilshanC/serisara/tree/main/docs).

## Contributing

Read [AGENTS.md](AGENTS.md) and [CONTRIBUTING.md](CONTRIBUTING.md).

## License

No license has been chosen. All rights are reserved until one is added.
