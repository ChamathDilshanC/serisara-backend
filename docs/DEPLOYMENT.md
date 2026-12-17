# Deployment

**Status: Proposed.** Nothing is deployed, and no hosted project has been created. Production deployments and hosted migrations need the maintainer's explicit authorization.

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

1. **Supabase:** create a project in Singapore and switch it to asymmetric JWT signing keys. Link it with `npx supabase link`, review `npx supabase db push --dry-run`, then run `npx supabase db push`. Do not push `seed.sql`: it holds sample places. Insert the categories separately. The migrations enable `pg_cron`; check that `select jobname, active from cron.job` lists `purge-google-coordinates`, because Google's terms depend on it.
2. **Sign-in:** the hosted project does not read `supabase/config.toml`. In the dashboard under Authentication:
   - Put the content of [sign_in_code.html](../supabase/templates/sign_in_code.html) into both templates, "Confirm sign up" and "Magic link or OTP". With the default templates people get a link instead of the code that the app asks for. Set the code length to 6.
   - Configure your own SMTP server. Supabase's built-in one is meant for tests and sends only a few emails per hour.
   - Add `serisara://auth` to the redirect URLs.
   - For Google: create an OAuth client of the type "Web application" in Google Cloud with the callback address that Supabase shows, then enter its ID and secret in the Google provider.
3. **Upstash:** create a regional Redis database in Singapore.
4. **Google Cloud:** enable only the Routes API and Places API (New). Create a server key restricted to those two. Vercel has no fixed outgoing addresses by default, so an IP restriction is not possible without its paid static IP option. Set a daily quota per API and budget alerts **before** the key is used.
5. **Vercel:** import `serisara-backend`, set every required variable from `.env.example` for Preview and Production separately, and set `ENV` to `staging` or `production`.
6. **Sentry** (optional): create a project, set `SENTRY_DSN`, and create alerts. Provider quota problems are logged as `provider.quota_exhausted`, not reported to Sentry; use Google's own quota alerts for them.
7. Check `/v1/health/ready`, sign in with a test user and compute one route.

## Release and rollback

- Apply migrations first, then deploy the code that needs them. Migrations must stay compatible with the running version.
- Roll back code with Vercel's instant rollback. Roll back the database with a new migration; see [database schema](DATABASE_SCHEMA.md).
