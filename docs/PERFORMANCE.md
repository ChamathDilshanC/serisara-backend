# Performance and cost

Targets are goals. The measurements below come from one development machine, not from Vercel.

## Latency budgets (Proposed targets)

| Path | p95 target |
| --- | --- |
| Route | 3 s |
| Discover, trips | 500 ms |
| Any request | Under 10 s |

## Cache

**Implemented** in Redis.

| What | Key is built from | Lifetime | Setting |
| --- | --- | --- | --- |
| Nearby curated places | Point rounded to 4 decimals (11 m), radius, category, sort | 10 min | `CACHE_TTL_NEARBY_S` |
| Suggestions | Text in lower case, language, position rounded to 1 decimal (11 km) | 7 days | `CACHE_TTL_SUGGESTIONS_S` |
| Place details | Place ID, language | 30 days | `CACHE_TTL_PLACE_DETAILS_S` |
| Places to explore | Centre rounded to 2 decimals (1 km), distance, kind | 30 days | `CACHE_TTL_EXPLORE_S` |
| Routes | All points rounded to 4 decimals, mode, best order, what to avoid | 24 h | `CACHE_TTL_ROUTES_S` |
| Weather | Centre of an area of 0.05 degrees (5.5 km) | Fresh for 3 h, or longer if MET Norway says so; kept for 12 h | `CACHE_TTL_WEATHER_S`, `CACHE_MAX_AGE_WEATHER_S` |
| Pause after MET Norway refused a request | One for all | 10 min | Fixed |
| Idempotency record of a new trip | Trip ID | 24 h | Fixed |

- A cached answer costs no credits, and works when the credits of the day are used up.
- Suggestions are stored with their confidence and filtered when read, so a new threshold applies at once.
- The departure is not part of a route's key: arrival times are calculated for each request.
- A lifetime of 0 turns a cache off, except for the weather, where 3 hours is the least. Keys are hashed, so locations are not readable in them.
- An entry that no longer fits its model counts as a miss, so a deploy cannot break on old data.
- Duplicate trips are prevented by the primary key, so retries are safe during a Redis outage too.
- Trips are not cached: they are private, cheap to read and must be current. Offline packs are cached by the app through `ETag` and `Cache-Control`.
- Entries expire; nothing is invalidated by hand. Newly published places can take up to 10 minutes to appear nearby.

## Rate limits

**Implemented** in `app/core/ratelimit.py`, shared by all instances through Redis. Values are starting points, set with `RATE_LIMIT_*`.

| Group | Signed in | Anonymous (per address) | When Redis is down |
| --- | --- | --- | --- |
| Routes | 30 per minute | Sign-in required | Refuse with 503 |
| Autocomplete | 120 per minute | Sign-in required | Refuse with 503, see below |
| Place details | 60 per minute | Sign-in required | Refuse with 503, see below |
| Discover | 120 per minute | 60 per minute | Allow |
| Explore | 20 per minute | 20 per minute | Allow, with our own places only |
| Weather at a point | 60 per minute | 60 per minute | Allow, but there is no weather then |
| Weather at several points | 30 per minute | 30 per minute | As above |
| Requests to MET Norway | 10 per second for everyone together | Included | No weather |
| Writes (trips, reviews) | 60 per minute | Sign-in required | Allow |
| Geoapify credits | 150 per day, and 2,700 for everyone together | None | Refuse with 503 |
| Deletion codes | 3 per hour | 3 per hour and email address, 10 per hour and IP address | Refuse with 503 |
| Deletion tries | 5 per hour | 5 per hour and email address, 10 per hour and IP address | Refuse with 503 |
| Everything except health | 2,000 per minute in total | Included | As its group |

- Credits are counted only for calls to Geoapify, not for cached answers. How the values were chosen is in [cost](#cost). Because they cannot be counted without Redis, every request that needs Geoapify is then refused.
- Minute and hour limits are sliding windows. The credits and the global limit are fixed windows; the day is a UTC day.
- The caller's own limits are checked before the global one, so one blocked caller cannot use up the shared budget.
- The original design also listed anonymous limits for autocomplete and place details, but its endpoint table requires sign-in there. Sign-in wins, because these calls cost money.
- The reasons for the last column are in [ADR 0001](ADR/0001-redis-failure-behaviour.md) and [ADR 0004](ADR/0004-geoapify-for-places-and-routes.md).

## Provider calls

**Implemented.** Each attempt is limited to 6 seconds and a call to 9 seconds in total. Timeouts, connection errors and 5xx answers are retried once after 50 to 250 ms. Any 4xx answer, including 429, is final. A request to MET Norway is limited to 3 seconds and not retried, because weather is an extra. Every attempt is logged as `provider.call` with operation, outcome and duration.

## Cost

Geoapify's free plan has 3,000 credits a day and 5 requests per second, and needs no payment card, so it cannot cause a bill. Prices are from its [documentation](https://apidocs.geoapify.com/docs/routing/), read on 2026-12-21.

| Call | Credits | `provider_sku` in `api_usage` |
| --- | --- | --- |
| Search | 1 | `geoapify.autocomplete` |
| Place details | 1 | `geoapify.place_details` |
| Places to explore | 3 for 5 and 10 km, 4 for 25 km, 6 for 50 km | `geoapify.places` |
| Route | 1 per leg, plus 1 per feature to avoid | `geoapify.routing` |
| Route with the best order of *n* stops in between | As above, plus *n* × *n* | `geoapify.routing` |

`units` holds the credits. A route with 8 stops in the best order costs 73 credits with nothing to avoid; without the best order it costs 9.

**Implemented** controls, in order of effect:

1. **The budget:** 150 credits per user and day, and 2,700 for everyone. It is checked before each call. The remaining 300 are for what it does not count: one more credit per full 500 km of a route, a retry that Geoapify charges for, and calls made outside this service.
2. **The caches.**
3. **Best order only on request** and with at least 2 stops.
4. **Our own places** need no credits, but a search always asks both sources.

With 20 searches and three routes with two stops per person and day, 2,700 credits are enough for about 90 active users a day, not counting cached answers. The values are **Proposed**; adjust them with real numbers from `api_usage`.

- A refused call still counts, so an expensive one can end the day a little early.
- Geoapify's limit of 5 requests per second is not enforced here. More at the same moment get a 503 `quota_exhausted`.

### Suggestion quality

Geoapify gives each suggestion a confidence from 0 to 1. `SUGGESTION_MIN_CONFIDENCE` and `SUGGESTION_MIN_CONFIDENCE_SINHALA` leave out what is below. The second one is for searches with Sinhala letters, whatever the language of the app. The maintainer chose **1 for Sinhala and 0.5 for all others**. In the measurement below, this hides every wrong Sinhala result and one right English one. The value for Sinhala rests on only two right results, so check it again when more names are known.

Measured on 2026-12-21 with 32 searches; "wrong" means farther than 5 km from the expected place:

| Search in | Right results | Wrong results |
| --- | --- | --- |
| Sinhala | 1 (2 results) | 54 results: 20 at 0.95, one at 0.598, 9 at 0.5, 24 at 0 |
| English | Mostly 1; also 0.9, 0.81, 0.667, 0.5, and one at 0 | 7 results, all at 1: other places with that name |
| Tamil | 1 (14 results) | 3 results, all at 1: other places with that name |

Usage rows are written to `api_usage` in one batch after the response has been sent, so they add no latency (**Implemented**). If the write fails, the log line keeps the SKUs.

## Measurements

> These runs are from before Geoapify. Routes and suggestions were cached then, as they are again now, with other lifetimes. The search in our own places is newer than these runs and **not measured**.

**Verified** on 2026-12-17 with the [load test](TESTING_STRATEGY.md#load-test): Windows 11 laptop, one Uvicorn process, Supabase and Redis in Docker, 5,000 generated places, 20 virtual users for 75 seconds. The map provider is a stub that answers after 300 ms. Two runs each, no failed request in any of them.

These numbers compare versions of the code on the same machine. They do **not** predict production: there is no network distance, cold start or second instance, and k6, the databases and the service share one laptop.

| | Before, run 1 / 2 | After, run 1 / 2 |
| --- | --- | --- |
| Requests per second | 39.2 / 32.6 | 48.6 / 48.9 |
| All requests, p50 | 148 / 226 ms | 90 / 100 ms |
| All requests, p95 | 509 / 736 ms | 268 / 285 ms |

The only change was adding `sniffio`. The HTTP library imports it on every call if it is installed. If not, Python searched the whole path each time, which a profile showed as about 40 percent of the CPU time.

| Endpoint (after) | p50, run 1 / 2 | p95, run 1 / 2 |
| --- | --- | --- |
| `GET /v1/discover/nearby` | 118 / 123 ms | 313 / 339 ms |
| `GET /v1/discover/along-route` | 80 / 102 ms | 194 / 231 ms |
| `POST /v1/routes/compute`, mostly cached | 86 / 94 ms | 250 / 258 ms |
| `GET /v1/places/autocomplete`, mostly cached | 67 / 77 ms | 198 / 215 ms |
| `GET /v1/trips` | 68 / 81 ms | 183 / 190 ms |
| `POST /v1/trips` | 145 / 159 ms | 304 / 324 ms |
| `GET /v1/trips/{id}` | 81 / 91 ms | 221 / 212 ms |

Without load, a single call to the local services took (p50): limiter check for a trip read 4 ms, for a route 14 ms (three counters one after the other), nearby query 10 ms, page of trips 11 ms.

### Payload size

Answers of 1 KB or more are compressed with gzip level 5.

| Answer | Plain | gzip |
| --- | --- | --- |
| Nearby, 50 places | 22.3 KB | 3.1 KB |
| Offline pack, 161 places without photos | 69.8 KB | 8.8 KB |

The generated descriptions repeat, so real text will compress less.

### Cold start

Importing the application with production dependencies took a median of 1.7 and 1.8 seconds (two series of 15 fresh processes). Importing Sentry as well took 2.0 and 2.2 seconds, so it is loaded only if `SENTRY_DSN` is set. Almost all of the rest is FastAPI, Pydantic, PyJWT and asyncpg, which every request needs. Cold starts on Vercel are **not measured** yet.

### Query review

- The page at `/` is built once per process and kept by Vercel for a day, until the next deployment. It asks neither the database nor Redis; only its status does, once per visit.
- No endpoint runs a query per row. The trip page counts stops in a subquery on an index; offline packs read photos and tips in one statement.
- `EXPLAIN ANALYZE` on 5,000 places and 281 trips shows index use for nearby places (`places_location_idx`), region places (same index) and the trip page (`trips_user_updated_idx`).
- Reading one trip takes three queries. Merging them would save two short round trips inside the region; it is not worth the complexity yet.

## Counters in the logs

**Implemented.** Each `request.completed` line contains the counters that are not zero. They need no shared state, so add them up over all instances.

| Field | Meaning |
| --- | --- |
| `cache_hits`, `cache_misses` | Lookups in all caches above. Redis outages count as misses |
| `provider_calls`, `provider_ms` | Geoapify and MET Norway requests including retries, and their total time |
| `rate_limited` | 1 if a limit refused the request |

`provider.call` and `rate_limit.rejected` give the details per call.
