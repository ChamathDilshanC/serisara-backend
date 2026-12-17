# Performance and cost

Targets are goals. The measurements below come from one development machine, not from Vercel.

## Latency budgets (Proposed targets)

| Path | p95 target |
| --- | --- |
| Route | 3 s |
| Discover, trips | 500 ms |
| Any request | Under 10 s |

## Cache

**Implemented** for Serisara's own data only. Google's terms forbid caching its routes, matrices, suggestions and place details, so each of those requests is computed fresh ([ADR 0002](ADR/0002-google-maps-terms-compliance.md)).

| What | Key is built from | Lifetime | Setting |
| --- | --- | --- | --- |
| Nearby curated places | Point rounded to 4 decimals (11 m), radius, category | 10 min | `CACHE_TTL_NEARBY_S` |
| Idempotency record of a new trip | Trip ID | 24 h | Fixed |

- A lifetime of 0 turns the nearby cache off. Keys are hashed, so locations are not readable in them.
- An entry that no longer fits its model counts as a miss, so a deploy cannot break on old data.
- Duplicate trips are prevented by the primary key, so retries are safe during a Redis outage too.
- Trips are not cached: they are private, cheap to read and must be current. Offline packs are cached by the app through `ETag` and `Cache-Control`.
- Entries expire; nothing is invalidated by hand. Newly published places can take up to 10 minutes to appear nearby.

## Rate limits

**Implemented** in `app/core/ratelimit.py`, shared by all instances through Redis. Values are starting points, set with `RATE_LIMIT_*`.

| Group | Signed in | Anonymous (per address) | When Redis is down |
| --- | --- | --- | --- |
| Routes | 30 per minute and 30 per day | Sign-in required | Refuse with 503 |
| Autocomplete | 120 per minute and 150 per day | Sign-in required | Allow |
| Place details | 60 per minute and 30 per day | Sign-in required | Allow |
| Discover | 120 per minute | 60 per minute | Allow |
| Writes (trips, reviews) | 60 per minute | Sign-in required | Allow |
| Deletion codes | 3 per hour | 3 per hour and email address, 10 per hour and IP address | Refuse with 503 |
| Deletion tries | 5 per hour | 5 per hour and email address, 10 per hour and IP address | Refuse with 503 |
| Everything except health | 2,000 per minute in total | Included | As its group |

- The daily values are **Proposed** for the free version 1. How they were chosen is in [staying within the free usage](#staying-within-googles-free-usage).
- Minute and hour limits are sliding windows. The daily and global limits are fixed windows; the day is a UTC day.
- The caller's own limits are checked before the global one, so one blocked caller cannot use up the shared budget.
- The original design also listed anonymous limits for autocomplete and place details, but its endpoint table requires sign-in there. Sign-in wins, because these calls cost money.
- The reason for the last column is in [ADR 0001](ADR/0001-redis-failure-behaviour.md).

## Provider calls

**Implemented.** Each attempt is limited to 6 seconds and a call to 9 seconds in total. Timeouts, connection errors and 5xx answers are retried once after 50 to 250 ms. Any 4xx answer, including 429, is final. Every attempt is logged as `provider.call` with operation, outcome and duration.

## Cost controls

**Implemented:**

- Strict field masks. Steps are requested only if asked for.
- Live traffic only for departures within `TRAFFIC_WINDOW_HOURS` (3). The slower, more accurate traffic mode is used from `TRAFFIC_OPTIMAL_MIN_KM` (100 km, straight line).
- Stop optimisation only on request and with at least 2 stops.
- At most `MATRIX_MAX_ELEMENTS` (25) pairs per matrix.
- Per-user caps and a usage record for every billable call.

| Recorded SKU | When |
| --- | --- |
| `routes.compute_routes.essentials` | No traffic, no optimisation |
| `routes.compute_routes.pro` | Live traffic or stop optimisation |
| `routes.compute_routes.enterprise` | `TWO_WHEELER` |
| `routes.compute_route_matrix.*` | Same tiers; units are origin-destination pairs |
| `places.autocomplete` | Every autocomplete request. Google charges only those of searches that do not end in a details request |
| `places.details.enterprise_atmosphere` | A details request with a session token. Google then charges nothing for the suggestions of that session, but bills this request in its highest tier, whatever the fields |
| `places.details.pro` | A details request without a session token |
| `places.details.essentials` | Looking up an expired position of a saved stop, position only |

The names are this service's own. The tiers follow Google's documentation as read on 2026-12-17; check them against the first invoice.

Without a cache, cost follows usage directly. What limits it, in order of effect:

1. **Rate limits** per user, per day and in total. The daily ones are the most one account can spend.
2. **Debounce** of about 300 ms in the app, so that typing a word is a few requests and not one per letter.
3. **Session tokens:** the suggestions of a search that ends in a details request are free. The details request then costs more; see below.
4. **Field masks**, so that a request stays in the cheapest tier that answers it.
5. **Google's own daily quotas**, as the last barrier.

Google quotas and budget alerts are set up by hand, see [deployment](DEPLOYMENT.md).

### Staying within Google's free usage

Version 1 is free and has no income, so the goal is a bill of zero while there are few users. The values are **Proposed**. Prices and free amounts are from Google's [price list](https://developers.google.com/maps/billing-and-pricing/pricing) and [session pricing](https://developers.google.com/maps/documentation/places/web-service/session-pricing), read on 2026-12-17. Google grants the free amount per billing account and month; divided by 31 it gives a safe amount per day.

| Call | Free per month | Free per day, all users | Price per 1,000 after that |
| --- | --- | --- | --- |
| Route with live traffic or optimised order | 5,000 | 161 | $10 |
| Route without traffic | 10,000 | 322 | $5 |
| Route by motorbike | 1,000 | 32 | $15 |
| Autocomplete, search abandoned | 10,000 requests | 322 | $2.83 |
| Autocomplete, search ends in details | No limit | No limit | $0 |
| Details at the end of a search | 1,000 | 32 | $25 |
| Details without a search | 5,000 | 161 | $17 |
| Map in the app | No limit | No limit | $0 |

| Limit per user and day | Value | Reason |
| --- | --- | --- |
| `RATE_LIMIT_ROUTES_PER_DAY` | 30 | Enough to plan two or three trips with changes. Five people at the limit still fit into the free amount. The earlier value, 300, let one account use up a month in 17 days |
| `RATE_LIMIT_AUTOCOMPLETE_PER_DAY` | 150 | About 25 searches with six requests each |
| `RATE_LIMIT_PLACE_DETAILS_PER_DAY` | 30 | One per opened search result |

- With three routes and one opened search result per person and day, routes are free for about 50 active users a day, and search for about 30.
- Limits per user stop one account, not many accounts together. Only Google's quotas per day do that. The values to set are in [deployment](DEPLOYMENT.md#setup-by-hand).
- **Open Question:** whether the details request should drop the session token. Then each suggestion request is billed, but the details request falls into the tier with 5,000 free calls. With six requests per search, that is about 50 free searches a day instead of 32. Decide with real numbers from `api_usage`.

Usage rows are written to `api_usage` in one batch after the response has been sent, so they add no latency (**Implemented**). If the write fails, the log line keeps the SKUs.

## Measurements

> These runs are from before the route and place caches were removed. Routing and autocomplete now always take the provider's time, 300 ms in this stub. The other rows still apply.

**Verified** on 2026-12-17 with the [load test](TESTING_STRATEGY.md#load-test): Windows 11 laptop, one Uvicorn process, Supabase and Redis in Docker, 5,000 generated places, 20 virtual users for 75 seconds. Google is a stub that answers after 300 ms. Two runs each, no failed request in any of them.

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

- No endpoint runs a query per row. The trip page counts stops in a subquery on an index; offline packs read photos and tips in one statement.
- `EXPLAIN ANALYZE` on 5,000 places and 281 trips shows index use for nearby places (`places_location_idx`), region places (same index) and the trip page (`trips_user_updated_idx`).
- Reading one trip takes three queries. Merging them would save two short round trips inside the region; it is not worth the complexity yet.

## Counters in the logs

**Implemented.** Each `request.completed` line contains the counters that are not zero. They need no shared state, so add them up over all instances.

| Field | Meaning |
| --- | --- |
| `cache_hits`, `cache_misses` | Lookups of nearby places and idempotency records. Redis outages count as misses |
| `provider_calls`, `provider_ms` | Google requests including retries, and their total time |
| `rate_limited` | 1 if a limit refused the request |

`provider.call` and `rate_limit.rejected` give the details per call.
