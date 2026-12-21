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
   - Put the content of [confirm_signup_code.html](../supabase/templates/confirm_signup_code.html) into the template "Confirm sign up", with the subject "Welcome to Serisara: your code", and the content of [sign_in_code.html](../supabase/templates/sign_in_code.html) into "Magic link or OTP", with the subject "Your Serisara code". With the default templates people get a link instead of the code that the app asks for. Set the code length to 6. The account deletion uses the "Magic link or OTP" email.
   - Turn on "Confirm email" for the email provider. While it is off, Supabase confirms new addresses by itself and sends them the "Magic link or OTP" email instead of the welcome email.
   - Set "Email OTP Length" to 6 and "Email OTP Expiration" to 3600 seconds. A hosted project can start with 8 digits, which the app and the page for deleting an account refuse, and the emails promise one hour.
   - Configure your own SMTP server. Supabase's built-in one is meant for tests and sends only a few emails per hour.
   - Add `serisara://auth` to the redirect URLs.
   - Under Audit Logs, turn off writing to the database, or leave it on: account deletion clears the user's entries either way.
   - For Google: create an OAuth client of the type "Web application" in Google Cloud with the callback address that Supabase shows, then enter its ID and secret in the Google provider.
3. **Upstash:** create a regional Redis database in Singapore.
4. **Google Cloud:** enable only the Routes API and Places API (New). Create a server key restricted to those two. Vercel has no fixed outgoing addresses by default, so an IP restriction is not possible without its paid static IP option. Set daily quotas and budget alerts **before** the key is used.

   These quotas per day are the hard limit that keeps the bill near zero (**Proposed**, from [the free amounts](PERFORMANCE.md#staying-within-googles-free-usage)). Google resets them at midnight Pacific time.

   | Quota | Value |
   | --- | --- |
   | Routes API, compute routes requests | 160 |
   | Routes API, route matrix elements | 100. The app does not use the matrix yet |
   | Places API (New), autocomplete requests | 320 |
   | Places API (New), place details requests | 32 |

   With these values the worst month costs about $60, if every route were by motorbike, the only type with a smaller free amount. Raise a value when real users reach it and the cost is acceptable. Once a quota is used up, the API answers 503 `quota_exhausted` and the app says that the limit of the day is reached. Set budget alerts at 50, 80 and 100 percent of a small amount, such as $10.
5. **Vercel:** import `serisara-backend`, set every required variable from `.env.example` for Preview and Production separately, and set `ENV` to `staging` or `production`.
6. **Sentry** (optional): create a project, set `SENTRY_DSN`, and create alerts. Provider quota problems are logged as `provider.quota_exhausted`, not reported to Sentry; use Google's own quota alerts for them.
7. Check `/v1/health/ready`, sign in with a test user and compute one route. Then delete that user at `/account/delete`.
8. **Terms and privacy policy:** finish the steps in [legal/README.md](../legal/README.md). Without them the pages are marked as drafts and must not be used for a store listing.
9. **Stores:** enter `https://<api-host>/legal/privacy` as the privacy policy and `https://<api-host>/account/delete` as the account deletion link. Both must open without signing in, from any country.

## Release and rollback

- Apply migrations first, then deploy the code that needs them. Migrations must stay compatible with the running version.
- Roll back code with Vercel's instant rollback. Roll back the database with a new migration; see [database schema](DATABASE_SCHEMA.md).
