# Changelog

The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/). Nothing has been released yet.

## [Unreleased]

### Changed

- People who sign in with an email code for the first time get a welcome email with their code. Email confirmations are on for this; the hosted project needs "Confirm email" turned on and the new template, see [DEPLOYMENT.md](docs/DEPLOYMENT.md#setup-by-hand).
- Sign-in emails say that the code can also confirm an account deletion.
- `api_usage` rows are deleted with the account instead of being kept without the user.
- Daily limits per user for billed Google calls: 30 routes instead of 300, and new ones for autocomplete (150) and place details (30). They are proposed values for the free version 1 and can be set with `RATE_LIMIT_*_PER_DAY`.
- Sign-in emails of the local Supabase carry a 6-digit code instead of a link, and the app's address `serisara://auth` is an allowed redirect.
- Stops of a trip: `label` is optional for stops with a place, `lat` and `lng` can be null, and `place_name` and `coords_source` are new.
- Autocomplete sends the query to Google as typed, apart from extra spaces.

### Removed

- Everything that stored Google Maps content, because Google's terms do not allow it: the caches for routes, matrices, autocomplete and place details with their `CACHE_TTL_*` settings, and the table `trip_routes`. `cached` and a trip's `route` stay in the API as deprecated fields, always `false` and `null`. See [ADR 0002](docs/ADR/0002-google-maps-terms-compliance.md).

### Fixed

- `api_usage` records a details request that ends a search as `places.details.enterprise_atmosphere`, the tier in which Google bills it.
- Positions that came from Google are deleted after 29 days and looked up again when a trip is routed.

### Added

- Guide for reaching the local backend from a phone in the same Wi-Fi.
- Review file for the Sinhala and Tamil texts with export and import (`scripts/i18n_review.py`).
- Drafts of the terms of use and the privacy policy in English, Sinhala and Tamil, served at `/legal/terms` and `/legal/privacy`. They wait for the owner's review.
- Account deletion: `POST /v1/me/deletion-code`, `DELETE /v1/me` and the web page `/account/delete` in English, Sinhala and Tamil. Removes files, all rows, Redis entries, the sign-in user and its audit log. See [ADR 0003](docs/ADR/0003-account-deletion.md).
- `GET /v1/discover/places/{id}`: one curated place with photos, tips and rating.
- Nearby places: `sort`, `hidden_gems_only`, and the fields `rating`, `reviews_count` and `visit_minutes`. Offline packs carry the same three fields.
- Repository created with one bootstrap commit made directly on `main` (`chore: initialize repository`), because an empty repository has no branch to open a pull request against. Every later change goes through a task branch and pull request.
- Backend governance and service documentation.
- Service foundation: typed settings that fail fast, JSON logs with request IDs, RFC 9457 errors, 100 KB body limit, CORS closed by default, liveness and readiness endpoints.
- CI: lint, format, strict types, tests with coverage, dependency audit, secret scan and OpenAPI export.
- Vercel configuration (not deployed).
- Database schema: 12 tables with constraints, indexes, row level security and explicit grants; nearby, along-route and region refresh functions; storage buckets; seed with translated categories and draft sample places.
- Supabase access token verification with cached public keys, required and optional sign-in, and trip ownership checks.
- Rate limits per user, address and in total, with `RateLimit-*` headers; a shared response cache with configurable lifetimes; usage logging for billable calls.
- Route computation through the Google Routes API: `POST /v1/routes/compute` with ranked alternatives, traffic delays and arrival times, `POST /v1/routes/matrix`, and `POST /v1/trips/{id}/route`. Another provider can be added behind the same interface.
- Place autocomplete and details through the Google Places API (New), discovery of curated places near a point or along a route, and reviews.
- A manual smoke script for real Google requests.
- Trips: create with idempotency keys, list with cursor pagination, read, change, replace stops and delete.
- Offline guide packs with signed photo links, `ETag` and 304 answers.
- Error reports to Sentry if a DSN is set, without user data; request counters for cache, provider and rate limits in the access log; gzip for larger answers.
- A k6 load test with a stubbed map provider, and the first measurements.
- Local Redis with an Upstash-compatible proxy (`compose.yaml`).
- Database tests for constraints, access rules and geographic functions, run in CI on a fresh database.
