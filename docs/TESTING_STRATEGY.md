# Testing strategy

All levels are **Implemented**. The load test is run by hand, not in CI.

| Level | Scope | Dependencies |
| --- | --- | --- |
| Unit | Arrival times, keys, mapping, limits | None |
| API | Endpoints through the ASGI app | Providers mocked with `respx`, fake Redis |
| Database | Constraints, row level security, functions, queries | Local Supabase in Docker |
| Redis | Limiter scripts under concurrency, cache expiry | `compose.yaml` in Docker |
| Load | Latency under concurrency | Local server, mocked providers |

API tests call the ASGI application in process through `httpx`, with fakes from `tests/fakes.py` in place of Redis and the database. `tests/conftest.py` sets placeholder settings, so tests never read your `.env`.

Database tests act as the owner, another user, an anonymous caller and an admin by switching role and JWT claims, the way the Supabase API does. Each test runs in a transaction that is rolled back. They need `TEST_DATABASE_URL`; without it they are reported as skipped.

Account deletion is tested against the real tables, with Supabase Auth and Storage replaced at the HTTP level by stand-ins that change the same database. The test searches every table of the schemas `public`, `auth` and `storage` for the deleted user.

Redis tests run the real limiter scripts against Redis behind an Upstash-compatible proxy. The scripts start with a flag only Upstash accepts, so the local client removes that line (`UPSTASH_EMULATOR`). They need `TEST_UPSTASH_URL`. Behaviour on hosted Upstash itself is **not verified** yet.

No test calls a real map API. The manual script below sends real requests to Geoapify and prints the results for a person to judge. It costs about 53 credits of the free 3,000 a day, or 3 with `--details-only`. It does nothing unless `GEOAPIFY_API_KEY` is set in the shell, and CI never runs it.

```bash
uv run python -m scripts.smoke_geoapify
```

**Verified** on 2026-12-21 by the maintainer: searches and routes. The request for place details was added later and has **not been run** yet.

A second script shows what the Explore tab can expect: the places of each category around five towns, and the values of the weather forecast. It costs at most 132 credits, or none with `--weather-only`. For the forecast it needs `MET_NORWAY_CONTACT`, an email address or website that MET Norway can write to; its [terms](https://api.met.no/doc/TermsOfService) ask for that.

```bash
uv run python -m scripts.smoke_explore
```

**Verified** on 2026-12-21: both parts. The forecast has a "feels like" temperature, 62 hourly steps, then steps of 6 hours up to 9 days ahead. The UV index ends with the hourly steps, and there is no chance of rain for Sri Lanka.

## Load test

Uses the real application with the local Supabase and Redis; Geoapify is replaced by a stub with a fixed delay. Start both local services first and create `.env` from the example.

```bash
docker exec -i supabase_db_serisara psql -U postgres < tests/load/places.sql   # 5,000 places
uv run python -m tests.load.server                                             # port 8010
# In a second terminal, with PUBLISHABLE_KEY from `npx supabase status -o env`:
docker run --rm -i -e SUPABASE_PUBLISHABLE_KEY=<key> grafana/k6:1.5.0 run - < tests/load/api.js
npx supabase db reset                                                          # remove the data
```

It ramps to 20 virtual users with a mix of discovery, routing, search and trips, and fails if more than 1 percent of the requests fail or a p95 exceeds 3 seconds. The container reaches the host through Docker Desktop. On Linux use `--network host` with `-e API_URL=http://127.0.0.1:8010 -e SUPABASE_URL=http://127.0.0.1:55321`. Results are in [PERFORMANCE.md](PERFORMANCE.md#measurements).
