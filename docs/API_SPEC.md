# API specification

Base path `/v1`. JSON in and out. The running service publishes OpenAPI at `/openapi.json`, with Swagger UI at `/docs`.

**Status:** every endpoint is **Proposed** until its row says Implemented.

## Endpoints

| Method | Path | Auth | Purpose | Status |
| --- | --- | --- | --- | --- |
| GET | `/v1/health` | None | Liveness | Proposed |
| GET | `/v1/health/ready` | None | Database and Redis readiness | Proposed |
| POST | `/v1/routes/compute` | User | Ranked routes with traffic and ETAs | Proposed |
| POST | `/v1/routes/matrix` | User | Travel times between points | Proposed |
| GET | `/v1/places/autocomplete` | User | Suggestions for a typed query | Proposed |
| GET | `/v1/places/{google_place_id}` | User | Place details | Proposed |
| POST | `/v1/places/{id}/reviews` | User | Review a curated place | Proposed |
| GET | `/v1/discover/nearby` | Optional | Published places near a point | Proposed |
| GET | `/v1/discover/along-route` | Optional | Hidden gems along a route line | Proposed |
| GET | `/v1/trips` | User | My trips, paginated | Proposed |
| POST | `/v1/trips` | User | Create a trip with stops | Proposed |
| GET, PATCH, DELETE | `/v1/trips/{id}` | Owner | Read, update, delete | Proposed |
| PUT | `/v1/trips/{id}/stops` | Owner | Replace the ordered stops | Proposed |
| POST | `/v1/trips/{id}/route` | Owner | Compute and save the route | Proposed |
| GET | `/v1/offline/regions` | User | Guide packs | Proposed |
| GET | `/v1/offline/regions/{id}/bundle` | User | One pack's content | Proposed |

## Conventions (Proposed)

- **Errors:** RFC 9457 problem details with `type`, `title`, `status`, `detail` and `request_id`.
- **Request ID:** every response carries `X-Request-ID`.
- **Pagination:** `?limit=20&cursor=<opaque>`; the response carries `next_cursor`.
- **Limits:** `RateLimit-Limit`, `RateLimit-Remaining`, `RateLimit-Reset`, and `Retry-After` on 429.
- **Idempotency:** `POST /v1/trips` accepts `Idempotency-Key`.
- **Versioning:** breaking changes go to `/v2`.
