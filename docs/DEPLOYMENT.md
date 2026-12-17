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
