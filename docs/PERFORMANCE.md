# Performance and cost

**Status: Proposed.** No measurement exists yet. Targets are goals, not results.

## Latency budgets (Proposed targets)

| Path | p95 target |
| --- | --- |
| Cached route | 300 ms |
| Uncached route | 3 s |
| Discover, trips | 500 ms |
| Any request | Under 10 s |

## Cache lifetimes (Proposed)

| What | Key | Lifetime |
| --- | --- | --- |
| Routes with traffic | Rounded coordinates, order, options, 5-minute bucket | 5 min |
| Routes without traffic | Same, without the bucket | 24 h |
| Autocomplete | Query, rounded location | 1 h |
| Place details | Place ID, field mask | 24 h |
| Nearby places | Rounded point, radius, category | 10 min |

## Rate limits (Proposed)

| Group | Signed in | Anonymous |
| --- | --- | --- |
| Routes | 30 per minute, 300 per day | Blocked |
| Autocomplete | 120 per minute | 30 per minute |
| Place details | 60 per minute | 20 per minute |
| Discover | 120 per minute | 60 per minute |
| Trip writes | 60 per minute | Blocked |
| Everything | 2,000 per minute across all users | |

## Cost controls (Proposed)

Strict field masks, traffic only for near-term departures, opt-in stop optimisation, autocomplete session tokens, per-user caps, Google quotas and budget alerts, and a usage record for every billable call.
