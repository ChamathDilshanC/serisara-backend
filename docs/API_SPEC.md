# API specification

Base path `/v1`. JSON in and out. The running service publishes OpenAPI at `/openapi.json`, Swagger UI at `/docs` and ReDoc at `/redoc`. A test fails if the rows marked Implemented differ from the OpenAPI document.

## Endpoints

| Method | Path | Auth | Purpose | Status |
| --- | --- | --- | --- | --- |
| GET | `/v1/health` | None | Liveness | Implemented |
| GET | `/v1/health/ready` | None | Database and Redis readiness | Implemented |
| POST | `/v1/routes/compute` | User | Ranked routes with traffic and ETAs | Proposed |
| POST | `/v1/routes/matrix` | User | Travel times between points | Proposed |
| GET | `/v1/places/autocomplete` | User | Suggestions for a typed query | Proposed |
| GET | `/v1/places/{google_place_id}` | User | Place details | Proposed |
| POST | `/v1/places/{id}/reviews` | User | Review a curated place | Proposed |
| GET | `/v1/discover/nearby` | Optional | Published places near a point | Proposed |
| GET | `/v1/discover/along-route` | Optional | Hidden gems along a route line | Proposed |
| GET | `/v1/trips` | User | My trips, paginated | Proposed |
| POST | `/v1/trips` | User | Create a trip with stops | Proposed |
| GET | `/v1/trips/{id}` | Owner | Read a trip with its stops and last route | Proposed |
| PATCH | `/v1/trips/{id}` | Owner | Change trip fields | Proposed |
| DELETE | `/v1/trips/{id}` | Owner | Delete a trip | Proposed |
| PUT | `/v1/trips/{id}/stops` | Owner | Replace the ordered stops | Proposed |
| POST | `/v1/trips/{id}/route` | Owner | Compute and save the route | Proposed |
| GET | `/v1/offline/regions` | User | Guide packs | Proposed |
| GET | `/v1/offline/regions/{id}/bundle` | User | One pack's content | Proposed |

## Conventions

### Request ID

Every response carries `X-Request-ID`. Send your own (letters, digits, `.`, `_`, `-`, at most 64 characters) to trace a call; anything else is replaced.

### Authentication

Send the Supabase access token as `Authorization: Bearer <token>`. In the endpoint table, **User** means a valid token is required, **Owner** means the resource must also belong to the caller, and **Optional** means the endpoint works without one.

A missing or invalid token gets 401 with `WWW-Authenticate: Bearer`. Refresh the session and retry once. On 503 `auth_unavailable`, keep the session and retry later.

### Errors

Every error is [RFC 9457](https://www.rfc-editor.org/rfc/rfc9457) problem details with media type `application/problem+json`. Branch on `type`, not on the text.

```json
{
  "type": "validation_error",
  "title": "Invalid input",
  "status": 422,
  "detail": "One or more fields are invalid.",
  "request_id": "5f0c6f0e7a7b4d0f9e0f2f6f7c1b2a3d",
  "errors": [{"location": "body.origin.lat", "message": "Field required"}]
}
```

`errors` appears only for validation failures and never repeats the rejected value.

| Status | `type` | Meaning |
| --- | --- | --- |
| 400 | `bad_request` | The request cannot be interpreted |
| 401 | `unauthorized` | Token missing or invalid |
| 403 | `forbidden` | Signed in, but not allowed |
| 404 | `not_found` | Unknown path, or the resource does not exist |
| 405 | `method_not_allowed` | Wrong method for the path |
| 409 | `conflict` | Conflicts with the current state |
| 413 | `payload_too_large` | Body above 100 KB |
| 422 | `validation_error` | Input breaks the schema or a rule |
| 429 | `rate_limited` | Limit reached; see `Retry-After` |
| 500 | `internal_error` | Unexpected failure; quote the request ID |
| 502 | `provider_failed` | Map provider failed or timed out |
| 503 | `auth_unavailable`, `database_unavailable`, `rate_limiter_unavailable`, `quota_exhausted` | A dependency is unavailable |

### Rate limits

Limited endpoints return these headers, on errors too:

| Header | Meaning |
| --- | --- |
| `RateLimit-Limit` | Requests allowed in the window closest to its limit |
| `RateLimit-Remaining` | Requests left in that window |
| `RateLimit-Reset` | Seconds until that window resets |
| `Retry-After` | On 429 and some 503 responses: seconds to wait |

Wait for `Retry-After`; do not retry in a loop. The headers are missing if limits could not be checked. Limits per group are in [PERFORMANCE.md](PERFORMANCE.md#rate-limits).

### Planned conventions (Proposed)

- **Pagination:** `?limit=20&cursor=<opaque>`; the response carries `next_cursor`.
- **Idempotency:** `POST /v1/trips` accepts `Idempotency-Key`.
- **Versioning:** breaking changes go to `/v2`.

## Health

`GET /v1/health` answers 200 `{"status": "ok"}` while the process runs. Use it for uptime monitoring.

`GET /v1/health/ready` checks the database and Redis with a 2 second limit each. It answers 200, or 503 with the same body:

```json
{"status": "error", "checks": {"database": "ok", "redis": "error"}}
```
