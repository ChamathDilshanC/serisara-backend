# Database schema

Supabase Postgres with PostGIS. **Status: Proposed.** No migration exists yet.

| Table | Purpose |
| --- | --- |
| `profiles` | One row per user, created on sign-up |
| `categories` | Place categories in English, Sinhala and Tamil |
| `places` | Curated places, draft or published |
| `place_photos`, `place_tips`, `reviews` | Content attached to places |
| `favorites` | A user's saved places |
| `trips`, `trip_stops`, `trip_routes` | Trips, ordered stops, last computed route |
| `offline_regions` | Downloadable guide packs |
| `api_usage` | Billable provider calls |

Planned functions: `nearby_places` and `places_along_route`.

## Migration rules

1. Create with `npx supabase migration new <name>`; one concern per file.
2. Every table gets keys, constraints, row level security and explicit grants in the same pull request.
3. Test with `npx supabase db reset` on a local database.
4. Never edit a migration that has been applied to a hosted project. Fix forward.
5. Document the rollback here.
6. Hosted migrations need the maintainer's explicit authorization.
