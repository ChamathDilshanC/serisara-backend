# Testing strategy

Unit, API, database and Redis tests are **Implemented**. Load tests are **Proposed**.

| Level | Scope | Dependencies |
| --- | --- | --- |
| Unit | Ranking, keys, mapping, limits | None |
| API | Endpoints through the ASGI app | Providers mocked with `respx`, fake Redis |
| Database | Constraints, row level security, functions, queries | Local Supabase in Docker |
| Redis | Limiter scripts under concurrency, cache expiry | `compose.yaml` in Docker |
| Load | Latency under concurrency | Local server, mocked providers |

API tests call the ASGI application in process through `httpx`, with fakes from `tests/fakes.py` in place of Redis and the database. `tests/conftest.py` sets placeholder settings, so tests never read your `.env`.

Database tests act as the owner, another user, an anonymous caller and an admin by switching role and JWT claims, the way the Supabase API does. Each test runs in a transaction that is rolled back. They need `TEST_DATABASE_URL`; without it they are reported as skipped.

Redis tests run the real limiter scripts against Redis behind an Upstash-compatible proxy. The scripts start with a flag only Upstash accepts, so the local client removes that line (`UPSTASH_EMULATOR`). They need `TEST_UPSTASH_URL`. Behaviour on hosted Upstash itself is **not verified** yet.

No test calls a paid API. The manual script below sends three real, billed requests to Google. It does nothing unless `GOOGLE_MAPS_SERVER_KEY` is set in the shell, CI never runs it, and it has **not been run** against Google yet.

```bash
uv run python -m scripts.smoke_google
```
