# Security

Sections are **Proposed** unless marked otherwise.

## Authentication and authorization

Users sign in with Supabase Auth. The API verifies the bearer token against the project's public keys (JWKS) and checks signature, expiry, audience `authenticated` and issuer. It holds no password and no signing secret. The API checks trip ownership in code.

**Implemented:** row level security on every table protects direct database access from the app. The exact rules are in the [database schema](DATABASE_SCHEMA.md#access-rules). Admin rights come from `app_metadata.role`, which users cannot edit; `user_metadata` is never trusted.

## Secrets

| Secret | Where it lives |
| --- | --- |
| Google server key, restricted to the Routes and Places APIs | Vercel environment variables |
| Supabase service role key, database URL | Vercel environment variables |
| Upstash REST token | Vercel environment variables |

Rotate the Google key every 6 months. `.env.example` holds placeholders only, and settings hide secrets when printed. CI scans the full Git history for committed secrets (**Implemented**).

## Input and transport

**Implemented:** bodies above 100 KB are rejected before parsing, including chunked ones. CORS is closed unless `CORS_ALLOW_ORIGINS` lists an origin. Validation errors never echo the rejected value. Unexpected errors return a generic message and a request ID, never a stack trace.

**Proposed:** coordinates limited to Sri Lanka plus a margin, at most 10 stops, capped strings. The server never fetches a URL supplied by a user.

## Logging and privacy

**Implemented:** logs are JSON lines with a request ID. The access log holds the method, route template, status and duration. It never holds the URL, query string, identifiers or body. A filter redacts fields with sensitive names as a safety net. Client-supplied request IDs are validated before they reach the logs.

**Proposed:** trips are private by default.

## Google data

Google's terms, checked on 2026-12-17, expressly permit caching place IDs indefinitely and coordinates for up to 30 days. They do not expressly permit caching route lines, durations or place names. The planned caches therefore need a decision before launch (**Open Question** OQ-003 in the main PRD). Every lifetime will be configurable down to zero.
