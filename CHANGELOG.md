# Changelog

The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/). Nothing has been released yet.

## [Unreleased]

### Added

- Repository created with one bootstrap commit made directly on `main` (`chore: initialize repository`), because an empty repository has no branch to open a pull request against. Every later change goes through a task branch and pull request.
- Backend governance and service documentation.
- Service foundation: typed settings that fail fast, JSON logs with request IDs, RFC 9457 errors, 100 KB body limit, CORS closed by default, liveness and readiness endpoints.
- CI: lint, format, strict types, tests with coverage, dependency audit, secret scan and OpenAPI export.
- Vercel configuration (not deployed).
- Database schema: 12 tables with constraints, indexes, row level security and explicit grants; nearby, along-route and region refresh functions; storage buckets; seed with translated categories and draft sample places.
- Supabase access token verification with cached public keys, required and optional sign-in, and trip ownership checks.
- Rate limits per user, address and in total, with `RateLimit-*` headers; a shared response cache with configurable lifetimes; usage logging for billable calls.
- Route computation through the Google Routes API: `POST /v1/routes/compute` with ranked alternatives, traffic delays and arrival times, `POST /v1/routes/matrix`, and `POST /v1/trips/{id}/route`, which saves the result. Another provider can be added behind the same interface.
- Place autocomplete and details through the Google Places API (New), discovery of curated places near a point or along a route, and reviews.
- A manual smoke script for real Google requests.
- Trips: create with idempotency keys, list with cursor pagination, read, change, replace stops and delete.
- Offline guide packs with signed photo links, `ETag` and 304 answers.
- Error reports to Sentry if a DSN is set, without user data; request counters for cache, provider and rate limits in the access log; gzip for larger answers.
- A k6 load test with a stubbed map provider, and the first measurements.
- Local Redis with an Upstash-compatible proxy (`compose.yaml`).
- Database tests for constraints, access rules and geographic functions, run in CI on a fresh database.
