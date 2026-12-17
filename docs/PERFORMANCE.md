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

The cache module, key rules and lifetimes are **Implemented**. Each row becomes active with its endpoint; see the [API specification](API_SPEC.md).

| What | Key is built from | Lifetime | Setting |
| --- | --- | --- | --- |
| Routes with traffic | Rounded coordinates, order, options, 5-minute departure bucket | 5 min | `CACHE_TTL_ROUTES_TRAFFIC_S` |
| Routes without traffic | Same, without the bucket | 24 h | `CACHE_TTL_ROUTES_STATIC_S` |
| Autocomplete | Query, rounded location, language | 1 h | `CACHE_TTL_AUTOCOMPLETE_S` |
| Place details | Place ID, field mask, language | 24 h | `CACHE_TTL_PLACE_DETAILS_S` |
| Nearby places | Rounded point, radius, category | 10 min | `CACHE_TTL_NEARBY_S` |

- A lifetime of 0 turns that cache off.
- Coordinates are rounded to 4 decimals, about 11 m. Keys are hashed, so locations and search text are not readable in them.
- An entry that no longer fits its model counts as a miss, so a deploy cannot break on old data.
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

## Cost controls (Proposed)

Strict field masks, traffic only for near-term departures, opt-in stop optimisation, autocomplete session tokens, per-user caps, Google quotas and budget alerts, and a usage record for every billable call.

Usage rows are written to `api_usage` in one batch after the response has been sent, so they add no latency (**Implemented**, not yet used by an endpoint). If the write fails, the log line keeps the SKUs.
