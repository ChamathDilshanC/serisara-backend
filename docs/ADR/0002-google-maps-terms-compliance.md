# 0002: Store no Google Maps content

**Status:** Superseded by [ADR 0004](0004-geoapify-for-places-and-routes.md), because this service no longer calls Google. Its rules for stored positions ended with migration `20261221130000_remove_google_stops`. This ADR itself superseded the caching of routes, matrices, autocomplete and place details, and the saved route of a trip. Answers OQ-003 of the main PRD.

## Context

The first version cached Google's answers in Redis for up to 24 hours and stored a trip's last route in Postgres. The official terms, read on **2026-12-17**, do not allow either:

| Source | Says |
| --- | --- |
| [Platform terms, 3.2.3(b)](https://cloud.google.com/maps-platform/terms) | "Customer will not cache Google Maps Content except as expressly permitted under the Maps Service Specific Terms." |
| [Platform terms, 3.2.3(a)](https://cloud.google.com/maps-platform/terms) | No pre-fetching, indexing, storing, resharing or rehosting of Google Maps Content outside the services |
| [Service Specific Terms, 15.3 and 20.3](https://cloud.google.com/maps-platform/terms/maps-service-terms) | Latitude and longitude from the Places and Routes APIs may be cached "for up to 30 consecutive calendar days", then must be deleted |
| [Service Specific Terms, 3](https://cloud.google.com/maps-platform/terms/maps-service-terms), [Routes policies](https://developers.google.com/maps/documentation/routes/policies), [Places policies](https://developers.google.com/maps/documentation/places/web-service/policies) | Place IDs may be stored indefinitely |

No exception covers route lines, distances, durations, instructions, names, addresses or suggestions.

## Decision

1. Every route, matrix, autocomplete and details request goes to Google. Nothing from the answer is written to Redis or Postgres, and the responses carry `Cache-Control: no-store`.
2. The table `trip_routes` is dropped. A trip keeps its stops, and its route is computed when asked for.
3. `trip_stops.coords_source` records where a position came from. The server derives it from the stop: a curated place is `serisara`, any other stop with a Google place ID is `google`, the rest is `user`. A client cannot choose it.
4. Positions from Google carry `coords_fetched_at`. A daily `pg_cron` job clears them after 29 days, so none can pass 30 between two runs. Saving an unchanged stop again keeps the original date.
5. A cleared position is looked up by place ID when the trip is routed, with a request for the position only.
6. `trip_stops.label` holds only text the user typed. It is optional for stops with a place, so that no client needs to store Google's name.
7. The Redis cache stays for nearby curated places and idempotency records, which contain no Google content.

`cached` in route responses and `route` in trips stay in the API as deprecated fields, always `false` and `null`, so the contract does not break.

## Alternatives

- **Keep short caches:** the terms make no exception for short lifetimes.
- **Clear positions from an API endpoint with a secret:** needs an outside scheduler and another secret. `pg_cron` is part of Supabase.
- **Never store Google positions:** simplest, but every map of a saved trip would cost a details request per stop.
- **Send place IDs to the Routes API instead of positions:** removes the lookup, but ties the provider interface to Google.

## Consequences

- More billable calls. Cost is now held down by rate limits, debouncing, session tokens, field masks and quotas only; see [PERFORMANCE.md](../PERFORMANCE.md#cost-controls).
- A saved trip shows no route without a connection. The app offers its stops and our own places offline.
- A trip opened after 30 days has stops without a position until it is routed. Clients must handle null.
- The server cannot recognise a Google name typed into `label` by a client. Our own app must never prefill it.
- The app still needs Google attribution, and terms of use and a privacy policy that refer to the [Google Maps End User Additional Terms](https://maps.google.com/help/terms_maps/) and the [Google Privacy Policy](https://policies.google.com/privacy) (platform terms, 3.2.2). **Open Question:** these pages must exist before launch.
