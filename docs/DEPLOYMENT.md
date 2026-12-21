# Deployment

**Status: Proposed.** No production release yet. The maintainer has set up the hosted sign-in settings in Supabase and `GEOAPIFY_API_KEY` in Vercel (2026-12-21). Production deployments and hosted migrations need the maintainer's explicit authorization.

| Environment | API | Database | Redis |
| --- | --- | --- | --- |
| Development | `uvicorn` | Supabase CLI in Docker | Upstash development database or local proxy |
| Staging | Vercel preview | Supabase staging | Upstash staging |
| Production | Vercel from `main` | Supabase production | Upstash production |

## Configuration in the repository (Implemented)

- [vercel.json](../vercel.json): Fluid compute, region `sin1`, 30 second limit, tests and docs left out of the bundle
- `pyproject.toml`: `[tool.vercel] entrypoint = "app.main:app"`
- `.python-version`: 3.12
- [.env.example](../.env.example): every variable

None of this has been exercised on Vercel yet.

## Hosting notes

Vercel runs the Python runtime with Fluid compute in `sin1`. Create Supabase and Upstash in Singapore too. The Hobby plan is for non-commercial use, so move to Pro before launch.

## Setup by hand

These steps need your accounts. Do them once per environment, staging first.

1. **Supabase:** create a project in Singapore and switch it to asymmetric JWT signing keys. Link it with `npx supabase link`, review `npx supabase db push --dry-run`, then run `npx supabase db push`. Do not push `seed.sql`: it holds sample places. All nine categories and the first 32 places come with the migrations. The migration `20261221130000_remove_google_stops` stops with an error if a saved stop still has a position from Google; delete or replace those stops first. On a database that is already in use, deploy the code before this migration, because the earlier code reads the columns it removes.
2. **Sign-in:** the hosted project does not read `supabase/config.toml`. In the dashboard under Authentication:
   - Put the content of [confirm_signup_code.html](../supabase/templates/confirm_signup_code.html) into the template "Confirm sign up", with the subject "Welcome to Serisara: your code", and the content of [sign_in_code.html](../supabase/templates/sign_in_code.html) into "Magic link or OTP", with the subject "Your Serisara code". With the default templates people get a link instead of the code that the app asks for. The account deletion uses the "Magic link or OTP" email.
   - Turn on "Confirm email" for the email provider. While it is off, Supabase confirms new addresses by itself and sends them the "Magic link or OTP" email instead of the welcome email.
   - Set "Email OTP Length" to 6 and "Email OTP Expiration" to 3600 seconds. A hosted project can start with 8 digits, which the app and the page for deleting an account refuse, and the emails promise one hour.
   - Configure your own SMTP server. Supabase's built-in one is meant for tests and sends only a few emails per hour.
   - Add `serisara://auth` to the redirect URLs.
   - Under Audit Logs, turn off writing to the database, or leave it on: account deletion clears the user's entries either way.
   - For Google: create an OAuth client of the type "Web application" in Google Cloud with the callback address that Supabase shows, then enter its ID and secret in the Google provider.
3. **Upstash:** create a regional Redis database in Singapore.
4. **Geoapify:** create a project on the free plan at <https://myprojects.geoapify.com>, one per environment, and copy its key into `GEOAPIFY_API_KEY`. No payment card is needed, so there is nothing to bill. The service stops at 2,700 of the 3,000 credits a day; if two environments share a key, lower `GEOAPIFY_CREDITS_PER_DAY` in both. Check the key and the answers from your own computer:

   ```bash
   GEOAPIFY_API_KEY=<key> uv run python -m scripts.smoke_geoapify --details-only
   ```
5. **Vercel:** import `serisara-backend`, set every required variable from `.env.example` for Preview and Production separately, and set `ENV` to `staging` or `production`. The API documentation at `/docs` is closed in production and open in staging; `API_DOCS` with `true` or `false` overrides that.
   For the weather, set `MET_NORWAY_CONTACT` to an address where MET Norway can reach you. It is optional: without it `/v1/weather` answers 503 `weather_unavailable`.
6. **Sentry** (optional): create a project, set `SENTRY_DSN`, and create alerts. Used-up credits are logged as `provider.budget_exhausted` (our limit) or `provider.quota_exhausted` (Geoapify's), not reported to Sentry. `provider.rejected` with `met_norway` and 403 or 429 means that MET Norway refuses requests; read its terms before anything else.
7. Open `/`, which names the environment and shows the live status. Check `/v1/health/ready`, sign in with a test user and compute one route. Then delete that user at `/account/delete`.
8. **Terms and privacy policy:** finish the steps in [legal/README.md](../legal/README.md). Without them the pages are marked as drafts and must not be used for a store listing.
9. **Stores:** enter `https://<api-host>/legal/privacy` as the privacy policy and `https://<api-host>/account/delete` as the account deletion link. Both must open without signing in, from any country.

## Release and rollback

- Apply migrations first, then deploy the code that needs them. Migrations must stay compatible with the running version.
- Roll back code with Vercel's instant rollback. Roll back the database with a new migration; see [database schema](DATABASE_SCHEMA.md).
