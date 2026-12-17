# Performance and cost

No measurement exists yet. Targets are goals, not results.

## Latency budgets (Proposed targets)

| Path | p95 target |
| --- | --- |
| Cached route | 300 ms |
| Uncached route | 3 s |
| Discover, trips | 500 ms |
| Any request | Under 10 s |

## Cache

The cache module, key rules and lifetimes are **Implemented**. All rows are in use.

| What | Key is built from | Lifetime | Setting |
| --- | --- | --- | --- |
| Routes with traffic | Rounded coordinates, order, options, 5-minute departure bucket | 5 min | `CACHE_TTL_ROUTES_TRAFFIC_S` |
| Routes without traffic | Same, without the bucket | 24 h | `CACHE_TTL_ROUTES_STATIC_S` |
| Autocomplete | Query without case and extra spaces, location rounded to 2 decimals (1 km), language | 1 h | `CACHE_TTL_AUTOCOMPLETE_S` |
| Place details | Place ID, field mask, language | 24 h | `CACHE_TTL_PLACE_DETAILS_S` |
| Nearby places | Rounded point, radius, category | 10 min | `CACHE_TTL_NEARBY_S` |

- A lifetime of 0 turns that cache off.
- Unless stated otherwise, coordinates are rounded to 4 decimals, about 11 m. Keys are hashed, so locations and search text are not readable in them.
- An entry that no longer fits its model counts as a miss, so a deploy cannot break on old data.
- Labels and arrival times are calculated after the cache, so they are always current. "No route" is cached as well, failures are not.
- The matrix uses the two route lifetimes.
- Idempotency keys for new trips are kept for 24 hours in the same store. Duplicates are prevented by the primary key, so this works during a Redis outage too.
- Trips are not cached: they are private, cheap to read and must be current. Offline packs are cached by the app through `ETag` and `Cache-Control`.
- Entries expire; nothing is invalidated by hand. Newly published places can take up to 10 minutes to appear nearby.

## Rate limits

**Implemented** in `app/core/ratelimit.py`, shared by all instances through Redis. Values are starting points, set with `RATE_LIMIT_*`.

| Group | Signed in | Anonymous (per address) | When Redis is down |
| --- | --- | --- | --- |
| Routes | 30 per minute and 300 per day | Sign-in required | Refuse with 503 |
| Autocomplete | 120 per minute | Sign-in required | Allow |
| Place details | 60 per minute | Sign-in required | Allow |
| Discover | 120 per minute | 60 per minute | Allow |
| Writes (trips, reviews) | 60 per minute | Sign-in required | Allow |
| Everything except health | 2,000 per minute in total | Included | As its group |

- Minute limits are sliding windows. The daily and global limits are fixed windows; the day is a UTC day.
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
| `places.autocomplete` | Every autocomplete request. Google bills less if the session ends with a details request |
| `places.details.pro` | Every details request |

The names are this service's own. The tiers follow Google's documentation as read on 2026-12-17; check them against the first invoice.

A details answer from the cache does not reach Google, so it does not end an autocomplete session; Google then bills that session per request. Which is cheaper depends on how often places repeat. Compare both on the first invoice, and set `CACHE_TTL_PLACE_DETAILS_S=0` if sessions are cheaper.

Google quotas and budget alerts are set up by hand, see [deployment](DEPLOYMENT.md).

Usage rows are written to `api_usage` in one batch after the response has been sent, so they add no latency (**Implemented**). If the write fails, the log line keeps the SKUs.
