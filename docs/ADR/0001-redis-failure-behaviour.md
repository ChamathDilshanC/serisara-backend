# 0001: Behaviour when Redis is unavailable

**Status:** Accepted, implemented. [ADR 0004](0004-geoapify-for-places-and-routes.md) extends failing closed to every call to the map provider, so the first consequence below no longer applies.

## Context

Rate limits and the cache both live in Redis. If it is down, refusing every request turns a small outage into a full one, while allowing everything lets unlimited paid calls through.

## Decision

- **Routing endpoints fail closed.** They are the most expensive calls. They answer 503 `rate_limiter_unavailable` with `Retry-After: 10`.
- **Everything else fails open.** The request continues without a limit, and a `rate_limit.unavailable` warning is logged for alerting.
- **The cache degrades to a miss.** It never fails a request.
- Every Redis operation is limited to 1 second. After three failures in a row, an instance skips Redis for 5 seconds, so requests do not each wait for the timeout.

## Alternatives

- **Fail closed everywhere:** safest for cost, but saved trips and discovery would go down with Redis.
- **Fail open everywhere:** best availability, but leaves routing cost unbounded.
- **Per-instance fallback limits:** some protection, but the real limit would depend on the number of instances.

## Consequences

- Autocomplete and place details are also paid and fail open. They are cheaper per call and need sign-in. Google's own daily quotas are the backstop, so those quotas must be set before launch.
- A brief Redis problem can make routing unavailable for a few seconds.
- The pause is kept in memory per instance. That is acceptable because it affects latency only, not correctness.
