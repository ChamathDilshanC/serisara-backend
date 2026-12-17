# Deployment

**Status: Proposed.** Nothing is deployed, and no hosted project has been created. Production deployments and hosted migrations need the maintainer's explicit authorization.

| Environment | API | Database | Redis |
| --- | --- | --- | --- |
| Development | `uvicorn` | Supabase CLI in Docker | Upstash development database or local proxy |
| Staging | Vercel preview | Supabase staging | Upstash staging |
| Production | Vercel from `main` | Supabase production | Upstash production |

Vercel runs the Python runtime with Fluid compute in `sin1`. Create Supabase and Upstash in Singapore too. The Hobby plan is for non-commercial use, so move to Pro before launch.
