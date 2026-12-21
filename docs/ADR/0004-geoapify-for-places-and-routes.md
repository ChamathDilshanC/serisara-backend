# 0004: Geoapify for places and routes

**Status:** Accepted, implemented. Supersedes [ADR 0002](0002-google-maps-terms-compliance.md), whose rule for positions from Google applies until the last of them are removed, and extends [ADR 0001](0001-redis-failure-behaviour.md) to all provider calls.

## Context

Google Maps Platform needs a billing account with a payment card, and its terms forbid storing almost everything. Version 1 is free and has no income. The maintainer decided on 2026-12-21 to use no Google Cloud billing, SDK or Platform API. The app opens Google Maps through links that carry coordinates only.

Geoapify has a free plan without a card: 3,000 credits a day and 5 requests per second. Its data comes mainly from OpenStreetMap, and it allows caching and storing results. It needs visible credits for Geoapify and OpenStreetMap.

Real requests on 2026-12-21 (32 searches, 6 routes) showed:

| Topic | Result |
| --- | --- |
| Sinhala search | 2 of 12 names were found. Wrong results have a confidence of up to 0.95, right ones exactly 1 |
| Tamil search | Mostly right, but கண்டி (Kandy) had no result |
| English search | Mostly right. The confidence of right results goes down to 0.5, and once to 0 |
| `match_type` | `full_match` for wrong results too, so it cannot be used |
| Best order | `results[0].waypoints[].original_index` lists the points in travel order |
| Unreachable point | HTTP 400 |
| Place details | One feature with name, address and position. An unknown ID gives HTTP 400 |

## Decision

1. Suggestions, place details and routes come from Geoapify. The Google adapters, the matrix endpoint, live traffic and alternative routes are removed.
2. Routes always use `traffic=approximated`, which means typical speeds. The app labels every time as an estimate without live traffic.
3. **Our own places come first.** `places` has names in Sinhala and Tamil and a list of aliases, and autocomplete returns matches as a separate list, to be shown above the provider's.
4. Suggestions below a confidence are left out, with a separate value for searches written in Sinhala: 1 for Sinhala, 0.5 for all others. The maintainer chose them from the results above.
5. A credit budget in Redis replaces the daily limits per endpoint: 150 credits per user and day, and 2,700 for everyone. The rest of the 3,000 is a reserve.
6. **Every provider call fails closed.** If Redis is down, the budget cannot be checked and nothing is spent. Until now only routes did.
7. Answers are cached: suggestions for 7 days, place details for 30 days, routes for 24 hours. Arrival times are calculated for each request and not cached.
8. The API field `google_place_id` of suggestions and details becomes `provider_place_id`. Nothing is released yet, so the contract changes within `/v1`, once.

## Alternatives

- **Google with a budget alert:** better data, but needs a card, and an alert does not stop the spending.
- **OpenStreetMap's public servers:** their usage policies exclude autocomplete and app traffic of this kind.
- **Own search and routing servers:** no limits, but a server to pay for and maintain.
- **One confidence threshold for all languages:** 1 would hide right English results, and 0.5 would show wrong Sinhala ones.
- **Limits per endpoint:** simpler, but a route can cost between 1 and 76 credits, so a number of requests says little about the cost.

## Consequences

- The service can no longer cause a bill. When the credits are used up, search and routes answer 503 `quota_exhausted` until midnight UTC, and everything else works.
- No live traffic. Times can be wrong at rush hour.
- Search in Sinhala depends on our own names. Add them with every curated place.
- Written instructions are in English only.
- The key travels in the address of each request, so addresses must never be logged. A test checks the logs.
- Place details follow Geoapify's documentation and have not been checked with a real request yet. `scripts/smoke_geoapify.py --details-only` does that.
- **Assumption:** Geoapify counts its day in UTC, as this service does.
