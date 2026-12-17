# Testing strategy

Unit and API tests are **Implemented**. Database and load tests are **Proposed**.

| Level | Scope | Dependencies |
| --- | --- | --- |
| Unit | Ranking, keys, mapping, limits | None |
| API | Endpoints through the ASGI app | Providers mocked with `respx`, fake Redis |
| Database | Constraints, row level security, functions, queries | Local Supabase in Docker |
| Load | Latency under concurrency | Local server, mocked providers |

API tests call the ASGI application in process through `httpx`, with fakes from `tests/fakes.py` in place of Redis and the database. `tests/conftest.py` sets placeholder settings, so tests never read your `.env`.

No test calls a paid API. An optional smoke test against Google runs only when started by hand with a local key.
