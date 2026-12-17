# Serisara backend

FastAPI service and Supabase database for Serisara, a Sri Lankan multi-stop trip planner. It verifies users, limits and caches paid map calls, ranks routes, and stores trips and curated places.

**Status:** documentation and conventions only. The service is being built; the [changelog](CHANGELOG.md) shows what exists.

**Stack:** Python 3.12, FastAPI, Pydantic v2, asyncpg, Supabase Postgres with PostGIS, Upstash Redis, Google Routes and Places APIs, Vercel.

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
