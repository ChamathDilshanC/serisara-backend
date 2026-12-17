# API specification

Base path `/v1`. JSON in and out. The running service publishes OpenAPI at `/openapi.json`, Swagger UI at `/docs` and ReDoc at `/redoc`. A test fails if the rows marked Implemented differ from the OpenAPI document.

## Endpoints

| Method | Path | Auth | Purpose | Status |
| --- | --- | --- | --- | --- |
| GET | `/v1/health` | None | Liveness | Implemented |
| GET | `/v1/health/ready` | None | Database and Redis readiness | Implemented |
| POST | `/v1/routes/compute` | User | Ranked routes with traffic and ETAs | Implemented |
| POST | `/v1/routes/matrix` | User | Travel times between points | Implemented |
| GET | `/v1/places/autocomplete` | User | Suggestions for a typed query | Implemented |
| GET | `/v1/places/{google_place_id}` | User | Place details | Implemented |
| POST | `/v1/places/{id}/reviews` | User | Review a curated place | Implemented |
| GET | `/v1/discover/nearby` | Optional | Published places near a point | Implemented |
| GET | `/v1/discover/places/{id}` | Optional | One curated place with photos, tips and rating | Implemented |
| GET | `/v1/discover/along-route` | Optional | Hidden gems along a route line | Implemented |
| GET | `/v1/trips` | User | My trips, paginated | Implemented |
| POST | `/v1/trips` | User | Create a trip with stops | Implemented |
| GET | `/v1/trips/{id}` | Owner | Read a trip with its stops | Implemented |
| PATCH | `/v1/trips/{id}` | Owner | Change trip fields | Implemented |
| DELETE | `/v1/trips/{id}` | Owner | Delete a trip | Implemented |
| PUT | `/v1/trips/{id}/stops` | Owner | Replace the ordered stops | Implemented |
| POST | `/v1/trips/{id}/route` | Owner | Compute the route | Implemented |
| GET | `/v1/offline/regions` | User | Guide packs | Implemented |
| GET | `/v1/offline/regions/{id}/bundle` | User | One pack's content | Implemented |
| POST | `/v1/me/deletion-code` | User | Email a code to delete my account | Implemented |
| DELETE | `/v1/me` | User | Delete my account | Implemented |

The web pages [`/account/delete`](#web-page-accountdelete), [`/legal/terms` and `/legal/privacy`](#web-pages-legalterms-and-legalprivacy) are HTML for people and not part of the contract.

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
| 400 | `invalid_cursor` | Pagination cursor was altered |
| 401 | `unauthorized` | Token missing or invalid |
| 403 | `forbidden` | Signed in, but not allowed |
| 404 | `not_found` | Unknown path, or the resource does not exist |
| 405 | `method_not_allowed` | Wrong method for the path |
| 404 | `route_not_found` | No route connects the points |
| 404 | `place_not_found` | Place missing or not published |
| 409 | `conflict` | Conflicts with the current state |
| 409 | `already_reviewed` | One review per user and place |
| 409 | `trip_not_routable` | Fewer than two stops, or stops this service cannot route |
| 413 | `payload_too_large` | Body above 100 KB |
| 422 | `validation_error` | Input breaks the schema or a rule |
| 422 | `departure_in_past` | Departure is more than 5 minutes ago |
| 422 | `matrix_too_large` | Too many origin-destination pairs |
| 422 | `invalid_polyline` | The route line cannot be decoded |
| 422 | `idempotency_key_reused` | The key belongs to another request body |
| 422 | `invalid_code` | The code to delete the account is wrong, used or expired |
| 422 | `unknown_place` | A stop refers to a curated place that does not exist |
| 429 | `rate_limited` | Limit reached; see `Retry-After` |
| 500 | `internal_error` | Unexpected failure; quote the request ID |
| 502 | `provider_failed` | Map provider failed or timed out |
| 503 | `auth_unavailable`, `database_unavailable`, `rate_limiter_unavailable`, `storage_unavailable`, `quota_exhausted` | A dependency is unavailable |

### Rate limits

Limited endpoints return these headers, on errors too:

| Header | Meaning |
| --- | --- |
| `RateLimit-Limit` | Requests allowed in the window closest to its limit |
| `RateLimit-Remaining` | Requests left in that window |
| `RateLimit-Reset` | Seconds until that window resets |
| `Retry-After` | On 429 and some 503 responses: seconds to wait |

Wait for `Retry-After`; do not retry in a loop. The headers are missing if limits could not be checked. Limits per group are in [PERFORMANCE.md](PERFORMANCE.md#rate-limits).

### Pagination

`GET /v1/trips` takes `limit` (1 to 50, default 20) and `cursor`. Pass the response's `next_cursor` unchanged to get the next page; it is null on the last one. Trips are sorted by last change, so a trip changed while you page moves to the front and can be missed. Reload the first page to see it. An altered cursor gets 400 `invalid_cursor`.

### Idempotent creation

Send a new UUID as `Idempotency-Key` (8 to 128 visible ASCII characters) with `POST /v1/trips`, and the same one with every retry. A retry returns the existing trip as it is now, with status 201 and `Idempotency-Replayed: true`.

- The same key with a different body gets 422 `idempotency_key_reused`, for 24 hours.
- If the trip was deleted in the meantime, a retry within 24 hours gets 409.
- A failed request does not use up its key.
- Never reuse a key for another trip, not even later: the key determines the trip's ID, so you would get the first trip back.

### Google content

Responses of `/v1/routes/*`, `/v1/places/autocomplete`, `/v1/places/{google_place_id}` and `/v1/trips/{id}/route` contain Google Maps content. They carry `Cache-Control: no-store`. Clients must not write them to disk, with two exceptions: place IDs, without a limit, and positions, for at most 30 days. The reasons are in [ADR 0002](ADR/0002-google-maps-terms-compliance.md).

`cached` in route responses is deprecated and always false.

### Versioning

Breaking changes go to `/v2`.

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
- `eta` is the arrival at the end of a leg in Asia/Colombo time: departure, plus the legs so far, plus `dwell_minutes` of earlier stops.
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
  "computed_at": "2026-12-17T02:30:00Z"
}
```

If `reachable` is false, the three values are null.

## Places

Place data comes from Google and needs Google attribution where the app shows it without a Google map. See [Google content](#google-content) for what may be stored.

### `GET /v1/places/autocomplete`

| Parameter | Rule |
| --- | --- |
| `q` | Required, 2 to 100 characters |
| `lat`, `lng` | Optional, only together. Prefers places within 50 km |
| `session_token` | Optional, up to 36 characters of `A-Z a-z 0-9 _ -` |
| `language` | `en` (default), `si` or `ta` |

```json
{"suggestions": [{"google_place_id": "ChIJ...", "main_text": "Ella Rock", "secondary_text": "Ella, Sri Lanka", "types": ["tourist_attraction"]}]}
```

At most five suggestions, only in Sri Lanka. Create a UUID when the user starts typing, send it as `session_token` with every request of that search and with the details request that ends it, then discard it. Wait for a pause of about 300 ms between keystrokes.

### `GET /v1/places/{google_place_id}`

Takes `session_token` and `language` as above.

```json
{"google_place_id": "ChIJ...", "name": "Ella Rock", "address": "Ella, Sri Lanka", "lat": 6.857, "lng": 81.047, "types": ["tourist_attraction"], "maps_url": "https://maps.google.com/?cid=1"}
```

`google_place_id` can differ from the requested one if the place moved; store the returned value. `address` and `maps_url` can be null. Ratings, opening hours and photos are not included because they cost more per request.

### `POST /v1/places/{id}/reviews`

Here `{id}` is the UUID of a curated place. Body: `rating` from 1 to 5 and an optional `body` of up to 2,000 characters. It answers 201 with `id`, `place_id`, `rating`, `body` and `created_at`.

## Discovery

Curated places only, at most 50 per response. Works without sign-in, with lower limits.

### `GET /v1/discover/nearby`

Needs `lat` and `lng`. Optional:

| Parameter | Rule |
| --- | --- |
| `radius_m` | 100 to 50,000, default 10,000 |
| `category` | A slug such as `waterfall`. An unknown one gives an empty list |
| `sort` | `distance` (default), `popular` (most reviews, then best rating) or `latest` |
| `hidden_gems_only` | Default false |

```json
{"places": [{"id": "<uuid>", "name": "Example Falls", "description": null, "category": "waterfall", "lat": 6.9, "lng": 80.5, "district": "Badulla", "google_place_id": null, "is_hidden_gem": true, "photo_url": null, "distance_m": 820, "visit_minutes": 90, "rating": 4.5, "reviews_count": 2}]}
```

`distance_m` is a straight line. `rating` is the average of our own reviews, and null without reviews. `visit_minutes` is the suggested time for a visit and can be null.

### `GET /v1/discover/places/{id}`

Here `{id}` is the UUID of a curated place. The answer has the fields of a nearby place without `distance_m` and `photo_url`, plus up to 10 `photos` (`url`, `credit`) and 20 `tips` (`body`, `lang`, `upvotes`). A draft gets 404 `place_not_found`.

### `GET /v1/discover/along-route`

Needs `polyline`, the URL-encoded line of a route (precision 5, at most 8,000 characters). Simplify longer lines first. Optional: `buffer_m` from 100 to 20,000 (default 2,000).

Returns hidden gems in the order the route passes them, with the fields of a nearby place except `visit_minutes`, `rating` and `reviews_count`, plus `route_fraction` from 0 (start) to 1 (end). If more than 50 match, the closest 50 are returned.

## Trips

Only the owner can use these endpoints, also for public trips. `is_public` lets others read the trip through Supabase.

### `POST /v1/trips`

```json
{
  "title": "Hill country",
  "travel_mode": "DRIVE",
  "depart_at": "2027-01-05T08:00:00+05:30",
  "options": {"avoid": {"tolls": false, "highways": false, "ferries": false}},
  "is_public": false,
  "stops": [
    {"label": "Colombo", "lat": 6.9271, "lng": 79.8612},
    {"lat": 7.2906, "lng": 80.6337, "google_place_id": "ChIJ...", "dwell_minutes": 60}
  ]
}
```

Only `title` is required. At most 10 stops, origin and destination included. Trip and stops are stored together or not at all. The answer is 201 with a `Location` header and the trip:

```json
{
  "id": "<uuid>",
  "title": "Hill country",
  "travel_mode": "DRIVE",
  "depart_at": "2027-01-05T02:30:00Z",
  "options": {"avoid": {"tolls": false, "highways": false, "ferries": false}},
  "is_public": false,
  "stop_count": 2,
  "created_at": "2026-12-17T02:30:00Z",
  "updated_at": "2026-12-17T02:30:00Z",
  "stops": [
    {"id": "<uuid>", "position": 0, "label": "Colombo", "place_name": null, "lat": 6.9271, "lng": 79.8612, "coords_source": "user", "google_place_id": null, "place_id": null, "dwell_minutes": 0},
    {"id": "<uuid>", "position": 1, "label": null, "place_name": null, "lat": 7.2906, "lng": 80.6337, "coords_source": "google", "google_place_id": "ChIJ...", "place_id": null, "dwell_minutes": 60}
  ],
  "route": null
}
```

| Stop field | Rule |
| --- | --- |
| `label` | Text typed by the user. Required unless the stop has a place ID. **Never send a name that came from Google** |
| `lat`, `lng` | Required together, unless the stop has `google_place_id` or `place_id` |
| `google_place_id` | Optional. Send the position from the details request that returned it |
| `place_id` | Optional UUID of a curated place. Its own position and name are then used |

The response adds `place_name`, the current name of the curated place, and `coords_source`:

| `coords_source` | Meaning |
| --- | --- |
| `user` | The user set the position |
| `serisara` | Position of a curated place |
| `google` | Position from Google. It is deleted after 29 days: `lat` and `lng` are then null until the trip is routed again |

For a stop with only a `google_place_id` and no label, request the [place details](#get-v1placesgoogle_place_id) to show its name.

`route` is deprecated and always null: Google's terms do not allow storing routes.

### `GET /v1/trips` and `GET /v1/trips/{id}`

The list returns `{"trips": [...], "next_cursor": null}` with the fields above except `stops` and `route`.

### `PATCH /v1/trips/{id}`

Send any of `title`, `travel_mode`, `depart_at`, `options`, `is_public`. Absent fields keep their value; only `depart_at` can be null. `options` is replaced as a whole.

### `PUT /v1/trips/{id}/stops`

Replaces all stops with `{"stops": [...]}` in travel order. Stop IDs change. Sending a Google position back unchanged keeps the date on which it expires.

### `DELETE /v1/trips/{id}`

Answers 204. The stops are deleted too.

### `POST /v1/trips/{id}/route`

Has no body. Computes the route through the saved stops: the first is the origin, the last the destination. Stays at those two are ignored. The order is never changed and no alternatives are requested. Written steps are included, in the language of the `language` query parameter (default `en`).

The response is the same as for `/v1/routes/compute`, with one route. It is not stored. Expired positions are looked up first, which takes one more request to Google per place. A `depart_at` in the past is treated as now.

It answers 409 `trip_not_routable` if the trip has fewer than two stops, stops outside Sri Lanka, unknown options, or a place that no longer exists on Google Maps.

## Offline packs

A pack holds Serisara's own places, tips and photos of a region. It never contains map tiles, routes or other Google content, so an app may store it.

### `GET /v1/offline/regions`

```json
{"regions": [{"id": "<uuid>", "name": "Ella", "bbox": [80.95, 6.7, 81.15, 6.95], "places_count": 12, "version": 3, "updated_at": "2026-12-17T02:30:00Z"}]}
```

`bbox` is west, south, east, north.

### `GET /v1/offline/regions/{id}/bundle`

```json
{
  "region": {"id": "<uuid>", "name": "Ella", "bbox": [80.95, 6.7, 81.15, 6.95], "places_count": 12, "version": 3, "updated_at": "2026-12-17T02:30:00Z"},
  "places": [
    {
      "id": "<uuid>", "name": "Example Falls", "description": null, "category": "waterfall", "lat": 6.9, "lng": 81.0,
      "district": "Badulla", "google_place_id": null, "is_hidden_gem": true, "visit_minutes": 90, "rating": 4.5, "reviews_count": 2,
      "photos": [{"url": "https://<project>.supabase.co/storage/v1/object/sign/...", "credit": "Name"}],
      "tips": [{"body": "Go early.", "lang": "en", "upvotes": 4}]
    }
  ],
  "urls_expire_at": "2026-12-18T02:30:00Z"
}
```

At most 500 places, 3 photos and 5 tips per place.

1. Send the stored `ETag` as `If-None-Match`. On 304, keep the pack you have.
2. On 200, download the photos before `urls_expire_at` (24 hours), then store the new `ETag`. If some photos failed, repeat the request **without** `If-None-Match` to get new links.

The version rises when an administrator runs `refresh_offline_region`. Edited places reach devices only after that.

## Account deletion

Deletion is immediate and cannot be undone. What is removed, and why in this way, is in [ADR 0003](ADR/0003-account-deletion.md).

### `POST /v1/me/deletion-code`

Has no body. Emails a 6-digit code to the account's address and answers 204. The code works once, for one hour. At most three codes per user and hour; Supabase also asks for a pause between two emails and answers 429 in the meantime.

### `DELETE /v1/me`

```json
{"code": "123456"}
```

Answers 204 when everything is gone. Then discard the session and everything stored on the device.

- A wrong, used or expired code gets 422 `invalid_code`. At most five tries per user and hour.
- **Repeating is safe.** If the account no longer exists, the answer is 204 again, whatever the code. If a step failed (503), the account still exists: ask for a new code and repeat.
- An access token stays valid until it expires. Requests that would store something then get 401.

### Web page `/account/delete`

For people who no longer have the app. `GET /account/delete` shows a form in English, Sinhala or Tamil (`?lang=en`, `si` or `ta`; otherwise the browser's language). It asks for the email address, then for the code and a confirmation. It needs no script and no cookie.

The answers are the same whether or not the address has an account. Limits per hour: three codes and five tries per email address, and ten of each per IP address.

### Web pages `/legal/terms` and `/legal/privacy`

Terms of use and privacy policy, with the same choice of language. They need no script, no cookie and no database, and may be cached for five minutes. The texts are in [legal/](../legal/README.md). **They are drafts:** each page says so until the owner marks its language as reviewed.
