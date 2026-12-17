# Security

**Status: Proposed** unless marked otherwise.

## Authentication and authorization

Users sign in with Supabase Auth. The API verifies the bearer token against the project's public keys (JWKS) and checks signature, expiry, audience `authenticated` and issuer. It holds no password and no signing secret. The API checks trip ownership in code, and row level security protects direct database access from the app.

## Secrets

| Secret | Where it lives |
| --- | --- |
| Google server key, restricted to the Routes and Places APIs | Vercel environment variables |
| Supabase service role key, database URL | Vercel environment variables |
| Upstash REST token | Vercel environment variables |

Rotate the Google key every 6 months. `.env.example` holds placeholders only. CI scans for committed secrets.

## Input and transport

Coordinates must be in Sri Lanka plus a margin; at most 10 stops; strings are capped; bodies are limited to 100 KB; CORS is closed by default; the server never fetches a URL supplied by a user.

## Logging and privacy

Never log tokens, keys, query strings, bodies or user coordinates. Trips are private by default.

## Google data

Google's terms, checked on 2026-12-17, expressly permit caching place IDs indefinitely and coordinates for up to 30 days. They do not expressly permit caching route lines, durations or place names. The planned caches therefore need a decision before launch (**Open Question** OQ-003 in the main PRD). Every lifetime will be configurable down to zero.
