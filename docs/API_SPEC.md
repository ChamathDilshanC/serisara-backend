# API specification

Base path `/v1`. JSON in and out. The running service publishes OpenAPI at `/openapi.json`, Swagger UI at `/docs` and ReDoc at `/redoc`. A test fails if the rows marked Implemented differ from the OpenAPI document.

## Endpoints

| Method | Path | Auth | Purpose | Status |
| --- | --- | --- | --- | --- |
| GET | `/v1/health` | None | Liveness | Implemented |
| GET | `/v1/health/ready` | None | Database and Redis readiness | Implemented |
| POST | `/v1/routes/compute` | User | Ranked routes with traffic and ETAs | Implemented |
| POST | `/v1/routes/matrix` | User | Travel times between points | Implemented |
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
| POST | `/v1/trips/{id}/route` | Owner | Compute and save the route | Implemented |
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
| 404 | `route_not_found` | No route connects the points |
| 409 | `conflict` | Conflicts with the current state |
| 409 | `trip_not_routable` | Fewer than two stops, or stops this service cannot route |
| 413 | `payload_too_large` | Body above 100 KB |
| 422 | `validation_error` | Input breaks the schema or a rule |
| 422 | `departure_in_past` | Departure is more than 5 minutes ago |
| 422 | `matrix_too_large` | Too many origin-destination pairs |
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

## Routes

Coordinates are WGS 84 degrees within latitude 5.8 to 10.0 and longitude 79.4 to 82.0: Sri Lanka plus a small margin. Unknown fields are rejected.

### `POST /v1/routes/compute`

```json
{
  "origin": {"lat": 6.9271, "lng": 79.8612},
  "destination": {"lat": 6.8667, "lng": 81.0466},
  "stops": [{"lat": 7.2906, "lng": 80.6337, "dwell_minutes": 60}],
  "travel_mode": "DRIVE",
  "departure_time": "now",
  "traffic": true,
  "alternatives": true,
  "optimize_order": false,
  "avoid": {"tolls": false, "highways": false, "ferries": false},
  "include_steps": false,
  "language": "en"
}
```

Only `origin` and `destination` are required; the rest shows the defaults, except `stops`, which is empty.

| Field | Rule |
| --- | --- |
| `stops` | At most 10, with `dwell_minutes` from 0 to 10,080 |
| `travel_mode` | `DRIVE`, `TWO_WHEELER`, `BICYCLE` or `WALK` |
| `departure_time` | `"now"`, or a future ISO 8601 time with an offset |
| `traffic` | Live traffic needs a motorised mode and a departure within 3 hours. Otherwise it is left out and `traffic_included` is false |
| `alternatives` | Ignored if there are stops, because the provider offers none |
| `optimize_order` | Needs at least 2 stops. Origin and destination stay fixed |
| `avoid` | A preference, not a guarantee. Ignored for `BICYCLE` and `WALK` |
| `language` | `en`, `si` or `ta`, for `steps` only. The provider may answer in another language |

```json
{
  "routes": [
    {
      "id": "r0",
      "label": "fastest",
      "distance_m": 291000,
      "duration_s": 25200,
      "static_duration_s": 23400,
      "traffic_delay_s": 1800,
      "polyline": "<encoded polyline, precision 5>",
      "traffic_segments": [{"start": 0, "end": 118, "speed": "SLOW"}],
      "legs": [
        {"distance_m": 121000, "duration_s": 12600, "static_duration_s": 11400, "eta": "2026-12-17T11:30:00+05:30", "steps": null},
        {"distance_m": 170000, "duration_s": 12600, "static_duration_s": 12000, "eta": "2026-12-17T16:00:00+05:30", "steps": null}
      ],
      "stop_order": [0]
    }
  ],
  "provider": "google",
  "traffic_included": true,
  "departure_time": "2026-12-17T02:30:00Z",
  "cached": false,
  "computed_at": "2026-12-17T02:30:00Z"
}
```

There are one to three routes, the fastest first.

| Label | Meaning |
| --- | --- |
| `fastest` | Lowest duration. On a tie, the shorter route |
| `shortcut` | The shortest other route, if at least 5 percent shorter than the fastest |
| `less_traffic` | The other route with the smallest traffic delay, if smaller than the fastest route's |
| `alternative` | Any other route |

A route has one label. If the calmest route is also the shortcut, `less_traffic` is not given to a worse one.

- `traffic_delay_s` is `duration_s` minus `static_duration_s`, never below 0.
- `eta` is the arrival at the end of a leg in Asia/Colombo time: departure, plus the legs so far, plus `dwell_minutes` of earlier stops. It is calculated for every response, also for cached ones.
- `duration_s` is driving time only and excludes stays.
- `stop_order` lists indexes into the request's `stops` in travel order; `legs` follow that order.
- `traffic_segments` use indexes into the decoded polyline.

### `POST /v1/routes/matrix`

Takes 1 to 10 `origins` and `destinations`, plus `travel_mode`, `departure_time` and `traffic` (default false). Origins times destinations may be at most 25, because every pair is billed.

```json
{
  "elements": [
    {"origin_index": 0, "destination_index": 0, "reachable": true, "distance_m": 121000, "duration_s": 11400, "static_duration_s": 11400}
  ],
  "provider": "google",
  "traffic_included": false,
  "cached": false,
  "computed_at": "2026-12-17T02:30:00Z"
}
```

If `reachable` is false, the three values are null.

## Trips

### `POST /v1/trips/{id}/route`

Has no body. Computes the route through the saved stops: the first is the origin, the last the destination. Stays at those two are ignored. The order is never changed and no alternatives are requested. Written steps are included, in the language of the `language` query parameter (default `en`).

The response is the same as for `/v1/routes/compute`, with one route. It replaces the trip's earlier saved route; if anything fails, the earlier one is kept. A `depart_at` in the past is treated as now.

It answers 409 `trip_not_routable` if the trip has fewer than two stops, stops outside Sri Lanka or unknown options, and 409 `conflict` if the trip changed during the calculation.
