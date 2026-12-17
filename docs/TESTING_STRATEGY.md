# Testing strategy

**Status: Proposed.** No test exists yet.

| Level | Scope | Dependencies |
| --- | --- | --- |
| Unit | Ranking, keys, mapping, limits | None |
| API | Endpoints through the ASGI app | Providers mocked with `respx`, fake Redis |
| Database | Constraints, row level security, functions, queries | Local Supabase in Docker |
| Load | Latency under concurrency | Local server, mocked providers |

No test calls a paid API. An optional smoke test against Google runs only when started by hand with a local key.
