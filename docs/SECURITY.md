# Security

Controls in the code are **Implemented** unless marked otherwise. Everything about hosted environments is **Proposed**, because none exists yet.

## Authentication and authorization

**Implemented**, and **Verified** with a real ES256 token from the local Supabase stack:

- Users sign in with Supabase Auth. The API verifies the bearer token against the project's public keys (JWKS): signature, expiry (10 seconds of clock skew), audience `authenticated`, issuer, and a UUID subject. It holds no password and no signing secret.
- Sign-in by email uses a 6-digit code that works once and for one hour. Supabase limits how often a code can be requested and tried. The email carries no link, so a mail scanner cannot use it up. The same code confirms an account deletion, and the email says so.
- Google sign-in is prepared but switched off, because no OAuth client exists (**Proposed**).
- Only ES256 and RS256 are accepted. Unsigned and HS256 tokens are refused, so the Supabase project **must use asymmetric JWT signing keys**.
- Keys are cached in memory for 10 minutes. An unknown key ID triggers a refetch at most once per 30 seconds, so forged IDs cannot cause a flood. A rotated key can therefore take up to 30 seconds to be accepted; create it as a standby key first.
- If the keys cannot be fetched, protected endpoints answer 503 `auth_unavailable`, not 401, so apps do not sign users out during an outage.
- Endpoints with optional sign-in treat an invalid or unverifiable token as anonymous.
- Trip ownership is checked in code: 404 if the trip is missing, 403 if it belongs to someone else, including public trips. IDs are random, so the difference reveals little.

**Implemented:** row level security on every table protects direct database access from the app. The exact rules are in the [database schema](DATABASE_SCHEMA.md#access-rules). Admin rights come from `app_metadata.role`, which users cannot edit; `user_metadata` is never trusted.

## Account deletion

**Implemented**, and **Verified** end to end against a local Supabase with real codes, files and sessions: afterwards no row in the schemas `public`, `auth` and `storage` mentioned the user ID or the email address. The decisions are in [ADR 0003](ADR/0003-account-deletion.md).

- The access token alone is not enough. A code from the account's email address is needed as well.
- Codes have 6 digits and work once. Tries are limited to five per hour and account, and stop completely if limits cannot be checked. The web page has its own five per email address.
- The web page never tells whether an address has an account: text, status and headers are the same, and the email is sent after the response. Locally, 10 requests each took 16.6 ms (known address) and 14.8 ms (unknown), within the noise. **Not verified** on Vercel, where the platform could hold a response back until the email is sent.
- Every request to Supabase Auth comes from the server's address, and Supabase limits requests per address. The limits for sign-in and verification of the hosted project must leave room for that.
- The pages use no script, cookie or external file. A content security policy forbids all of them, and framing.
- Email addresses are hashed before they become part of a limiter key. The log holds `account_deleted` with its time and request ID, and nothing about the user.

## Secrets

| Secret | Where it lives |
| --- | --- |
| Geoapify key | Vercel environment variables |
| Supabase service role key, database URL | Vercel environment variables |
| Upstash REST token | Vercel environment variables |

Rotate the Geoapify key every 6 months. Geoapify takes it in the address of a request, so neither addresses nor messages of HTTP errors are logged; a test checks this (**Implemented**). `.env.example` holds placeholders only, and settings hide secrets when printed. CI scans the full Git history for committed secrets (**Implemented**).

## Input and transport

**Implemented:** bodies above 100 KB are rejected before parsing, including chunked ones. CORS is closed unless `CORS_ALLOW_ORIGINS` lists an origin. Validation errors never echo the rejected value. Unexpected errors return a generic message and a request ID, never a stack trace.

Coordinates are limited to Sri Lanka plus a margin, routes to 10 stops, and unknown fields are refused. The server never fetches a URL supplied by a user. Error details from Geoapify are neither logged nor passed on, because they can repeat values of the request.

Free text is capped in length and refused if it contains NUL characters. Place IDs are restricted to letters, digits, `_` and `-`, so they cannot alter the URL of the provider call.

## Public pages

**Implemented:** `/` explains the service to anyone. It names products and purposes, but no address, variable or version, and of the API only the path of the health check, and a test checks that no setting appears in it. Its policy allows one style, one script and one font by hash or from inside the page, and requests to the service itself only. The script asks `/v1/health/ready` once per visit.

The API documentation is closed in production (`API_DOCS`). It would show strangers every endpoint, field and limit, and only our own app needs the API. This is an extra layer and no protection by itself: sign-in, ownership checks and rate limits must hold even if everybody knows the document. In staging it stays open for testing.

## Rate limiting and client addresses

**Implemented.** Signed-in callers are limited by user ID, anonymous ones by IP address. `X-Vercel-Forwarded-For` is read only when the platform sets `VERCEL=1`, because Vercel's proxy overwrites it. Anywhere else the header could be forged, so the connection's address is used. **Assumption:** nothing can reach the function except through Vercel's proxy. If another proxy is placed in front of Vercel, review this. IPv6 callers are grouped by /64 network.

Limiter keys in Redis contain the user ID, the IP address or a hash of an email address. They expire within about two minutes, two hours (account deletion) or one day (daily limits), and those of a user are removed with the account. Behaviour during an outage is in [ADR 0001](ADR/0001-redis-failure-behaviour.md).

## Logging and privacy

**Implemented:** logs are JSON lines with a request ID. The access log holds the method, route template, status and duration. It never holds the URL, query string, identifiers or body. A filter redacts fields with sensitive names as a safety net. Client-supplied request IDs are validated before they reach the logs.

Autocomplete sends Geoapify the user's position rounded to about 11 km. A route needs its points, so they are sent rounded to about 11 m. No user ID or address is sent.

Routes, suggestions, place details and places to explore are cached in Redis, routes for 24 hours. The keys are hashed and hold no user ID. A cached route does contain the line between its points, but nothing says who asked for it. It is therefore not removed with an account and expires by itself.

The `GET` endpoints for search, discovery, explore and weather carry coordinates in the query string. This service does not log it, but the hosting platform's request logs may. Vercel keeps them for one hour on Hobby and one day on Pro ([limits](https://vercel.com/docs/logs/runtime#limits), read on 2026-12-17). The privacy policy says so.

Trips are private unless the owner sets `is_public`.

Photo links in offline packs are signed with the service role key on the server and expire after 24 hours. The `place-photos` bucket is public, so the signature protects nothing today; it keeps the contract stable if the bucket becomes private.

Unexpected errors go to Sentry only if `SENTRY_DSN` is set. A report contains the error type, the stack trace with source lines, the request ID and the route template. Messages, variables, URLs, headers, bodies and user data are left out, and a test checks this. Delivery to a real Sentry project is **not verified**.

For the Explore tab, Geoapify receives the point rounded to about 1 km, the distance and the kind of place. Only signed-in users cause such requests, and the provider is not told who.

MET Norway receives the centre of an area of about 5.5 km and the contact address in `MET_NORWAY_CONTACT`, nothing about the user. The address is a person's, so it is treated as a secret: it is never logged or documented. Weather for several points is requested with `POST`, so the points of a trip stay out of the host's request logs.

## Google data

**Implemented.** This service does not call Google and stores nothing from it ([ADR 0004](ADR/0004-geoapify-for-places-and-routes.md)).

- `GET /v1/discover/along-route` carries a route line in its URL, which Vercel may log. The first app version does not call it. **Open Question:** move the line to a request body before it is used.
- **Implemented as drafts:** the [terms of use and the privacy policy](../legal/README.md), served at `/legal/terms` and `/legal/privacy`. They describe what Geoapify, MET Norway, Google and Apple receive. The Sinhala and Tamil versions need a review by native speakers. The owner must review them before launch.
