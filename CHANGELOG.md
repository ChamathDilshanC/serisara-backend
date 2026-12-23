# Changelog

The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/). Nothing has been released yet.

## [Unreleased]

### Changed

- The privacy policy describes the coming Explore tab and weather: which areas Geoapify and MET Norway receive, how long forecasts are kept, and what stays on the phone. It also names Apple Maps, which opens if a link to Google Maps cannot.
- **Breaking:** places and routes come from Geoapify instead of Google. `google_place_id` in suggestions and place details is now `provider_place_id`. `POST /v1/routes/compute` takes at most 8 stops, returns one route, and all its times are estimates without live traffic. The service needs `GEOAPIFY_API_KEY` instead of `GOOGLE_MAPS_SERVER_KEY`. See [ADR 0004](docs/ADR/0004-geoapify-for-places-and-routes.md).
- Suggestions, place details and routes are cached for 7 days, 30 days and 24 hours. `cached` in route responses is in use again.
- Place search answers 503 while Redis is down, as routes already did, because its cost cannot be limited then.
- People who sign in with an email code for the first time get a welcome email with their code. Email confirmations are on for this; the hosted project needs "Confirm email" turned on and the new template, see [DEPLOYMENT.md](docs/DEPLOYMENT.md#setup-by-hand).
- The terms of use and the privacy policy describe Geoapify and OpenStreetMap instead of Google as the source of places and routes, the caches, and what Google Maps and Waze receive when a route is opened there.
- Sign-in emails say that the code can also confirm an account deletion.
- `api_usage` rows are deleted with the account instead of being kept without the user.
- Sign-in emails of the local Supabase carry a 6-digit code instead of a link, and the app's address `serisara://auth` is an allowed redirect.
- Stops of a trip: `label` is optional for stops with a curated place, and `place_name` is new.

### Removed

- **Breaking:** `POST /v1/routes/matrix`; `traffic` and `alternatives` in route requests; `id`, `label`, `static_duration_s`, `traffic_delay_s`, `traffic_segments`, `traffic_included` and the `maneuver` of a step in route responses; `session_token` and `maps_url` in place search; `language` when routing a trip. The same field in route requests is deprecated.
- **Breaking:** `google_place_id` in the stops of a trip, with the columns and the daily job for positions from Google. A stop from the place search is saved with its name and position. The migration stops if such a stop is left.
- `ROUTING_PROVIDER`, `RATE_LIMIT_*_PER_DAY`, `TRAFFIC_*` and `MATRIX_MAX_ELEMENTS`.
- The table `trip_routes`. A trip's `route` stays in the API as a deprecated field and is always `null`.

### Added

- Photos of the curated places from Wikimedia Commons, imported once by `scripts/import_commons_photos.py` with their author, licence and source. See [DATABASE_SCHEMA.md](docs/DATABASE_SCHEMA.md#photos-of-the-curated-places).
- `photo` on places in lists, with `credit`, `license_name`, `license_url` and `source_url`. Photos of place details and offline packs carry the same licence fields.
- A page at `/` that explains the service, with its live status. It uses the new logo and heading font.
- `API_DOCS`: `/docs`, `/redoc` and `/openapi.json` are closed in production and open elsewhere, unless this setting says otherwise.
- 32 published places of our own across Sri Lanka, with names in English, Sinhala and Tamil, aliases and descriptions. The Tamil names need a review.
- Licence name, licence link and source page of a photo in the database. The API does not return them yet.
- `GET /v1/explore`: places to visit around a point, our own first, then those of Geoapify without duplicates. Three new categories: attraction, nature and heritage. See [ADR 0006](docs/ADR/0006-explore-places-around-a-point.md).
- `GET /v1/weather` and `POST /v1/weather/summaries`: forecasts of MET Norway for a point or for the stops of a trip, open to guests. They need `MET_NORWAY_CONTACT`. See [ADR 0005](docs/ADR/0005-met-norway-for-weather.md).
- `scripts/smoke_explore.py`: real requests, run by hand, that show what Geoapify Places and MET Norway return for Sri Lanka.
- Search in our own places by their English, Sinhala and Tamil names and by aliases. Autocomplete returns them as `own_places`, to be shown above the other suggestions.
- `lat` and `lng` in suggestions, so that choosing one needs no second request.
- A credit budget for the map provider per user (150) and in total (2,700) per day.
- `SUGGESTION_MIN_CONFIDENCE` and `SUGGESTION_MIN_CONFIDENCE_SINHALA` leave out weak suggestions: below 1 for searches in Sinhala, below 0.5 for all others.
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
- Route computation: `POST /v1/routes/compute` with arrival times, and `POST /v1/trips/{id}/route`. Another provider can be added behind the same interface.
- Place autocomplete and details, discovery of curated places near a point or along a route, and reviews.
- A manual smoke script for real requests to the map provider.
- Trips: create with idempotency keys, list with cursor pagination, read, change, replace stops and delete.
- Offline guide packs with signed photo links, `ETag` and 304 answers.
- Error reports to Sentry if a DSN is set, without user data; request counters for cache, provider and rate limits in the access log; gzip for larger answers.
- A k6 load test with a stubbed map provider, and the first measurements.
- Local Redis with an Upstash-compatible proxy (`compose.yaml`).
- Database tests for constraints, access rules and geographic functions, run in CI on a fresh database.
