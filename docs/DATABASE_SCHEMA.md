# Database schema

Supabase Postgres 17 with PostGIS. **Implemented** in [supabase/migrations](../supabase/migrations) and **Verified** on a fresh local database by `tests/db`. No hosted project exists yet.

## Conventions

- IDs are random UUIDs, except `categories` and `api_usage`, which use identity integers.
- Locations are `geography` in WGS 84, stored as longitude then latitude. Distances are in metres.
- Text columns have length checks. Enumerations are `check` constraints.
- `updated_at` is stamped by the `set_updated_at` trigger.
- Every foreign key has an index, and every table has row level security. Tests enforce both.

## Tables

| Table | Columns | Rules |
| --- | --- | --- |
| `profiles` | `id` (the auth user), `display_name`, `avatar_url`, `locale`, timestamps | Created by a trigger on sign-up; `locale` is `en`, `si` or `ta` |
| `categories` | `id`, `slug`, `name_en`, `name_si`, `name_ta`, `icon` | Unique slug; all three languages required |
| `places` | `id`, `name`, `name_si`, `name_ta`, `aliases`, `description`, `category_id`, `location`, `district`, `google_place_id`, `is_hidden_gem`, `visit_minutes`, `status`, `created_by`, timestamps | `name` is in English, the other two are optional; `aliases` holds up to 10 other names that search also finds but never shows; `status` is `draft` or `published`; unique Google ID |
| `place_photos` | `id`, `place_id`, `storage_path`, `credit`, `license_name`, `license_url`, `source_url`, `created_at` | Files live in the `place-photos` bucket. The licence name, its link and the source page are all empty (our own photo) or all set together with `credit`; links start with `https://` |
| `place_tips` | `id`, `place_id`, `user_id`, `body`, `lang`, `upvotes`, `created_at` | Authors cannot set `upvotes` |
| `reviews` | `id`, `place_id`, `user_id`, `rating`, `body`, `created_at` | Rating 1 to 5; one per user and place |
| `favorites` | `user_id`, `place_id`, `created_at` | Composite primary key |
| `trips` | `id`, `user_id`, `title`, `travel_mode`, `depart_at`, `options`, `is_public`, timestamps | `options` is a JSON object; mode is `DRIVE`, `TWO_WHEELER`, `BICYCLE` or `WALK` |
| `trip_stops` | `id`, `trip_id`, `position`, `label`, `location`, `place_id`, `dwell_minutes` | Position 0 to 9, unique per trip; `location` is required |
| `offline_regions` | `id`, `name`, `bbox`, `places_count`, `version`, `status`, `updated_at` | Draft or published |
| `api_usage` | `id`, `user_id`, `endpoint`, `provider_sku`, `units`, `created_at` | Deleted with the account, not kept without the user |

`label` is the name of a stop. It is optional only for a stop with a `place_id`; the API enforces that. `places.google_place_id` stays for links to a place that we curate by hand. Nothing is requested with it.

The table `trip_routes` existed until migration `20261217140000`, and positions from Google until `20261221130000` ([ADR 0002](ADR/0002-google-maps-terms-compliance.md)). The extension `pg_cron` is still installed, without a job.

**Ten stops per trip** follows from two constraints, the position range and its uniqueness, so concurrent requests cannot exceed it. The unique constraint is deferrable, so a transaction can swap positions after `set constraints ... deferred`.

**Additions to the original design:** `units` in `api_usage` (the credits of a call), `status` in `offline_regions` (needed by its policy), and `created_at` or `updated_at` where ordering or syncing needs it.

## Indexes

| Index | Serves |
| --- | --- |
| `places_location_idx` (GiST), `trip_stops_location_idx` (GiST) | Distance queries |
| `places_category_status_idx` | Category filter |
| `places_name_trgm_idx` (GIN, trigram) | Fuzzy name search (not used by an endpoint; the search in our own places reads all published names, which are few) |
| `trips_user_updated_idx` (`user_id, updated_at desc, id desc`) | Trip list with a stable cursor |
| `trip_stops_position_unique` (`trip_id, position`) | Ordered stops |
| `reviews_place_created_idx`, `place_tips_place_idx`, `place_photos_place_idx` | Content of a place |
| `api_usage_created_idx`, `api_usage_user_created_idx` | Cost reports |
| Others on foreign keys | Fast cascades |

## Functions

| Function | Purpose |
| --- | --- |
| `nearby_places(lat, lng, radius_m, category, sort, hidden_gems_only)` | Published places around a point with their rating, by distance, popularity or date. Radius capped at 50 km, 50 rows |
| `places_along_route(encoded_polyline, buffer_m)` | The 50 published hidden gems closest to a route, in travel order. Buffer capped at 20 km |
| `refresh_offline_region(region_id)` | Admins: recount places and raise the version |
| `is_admin()` | True if the JWT has `app_metadata.role = admin`. Users cannot change `app_metadata` |
| `handle_new_user()`, `set_updated_at()` | Triggers |

Both search functions are `stable` and run with the caller's rights. All functions pin an empty `search_path`.

## Access rules

All default privileges are revoked, then granted explicitly. The backend connects as the table owner and **bypasses these policies**, so it checks ownership in its own queries.

| Table | Anonymous | Signed in | Admin |
| --- | --- | --- | --- |
| `categories` | Read | Read | All |
| `places`, `place_photos`, `offline_regions` | Read published | Read published | All |
| `reviews`, `place_tips` | Read | Read; write own, on published places | Same as signed in |
| `profiles` | None | Read and edit own | Own |
| `favorites` | None | Own | Own |
| `trips`, `trip_stops` | Read if the trip is public | Own, plus read public | Same as signed in |
| `api_usage` | None | None | None |

Storage: `place-photos` is publicly readable. `user-uploads` is private and has no policy yet, so only the service role can use it.

## Deleting a user

`DELETE /v1/me` and the web page delete rows in this order. The reasons are in [ADR 0003](ADR/0003-account-deletion.md).

| Step | What | How |
| --- | --- | --- |
| 1 | Files in `user-uploads` owned by the user or in a folder named after the user ID | Storage API, which removes file and row |
| 2 | `api_usage`, `favorites`, `reviews`, `place_tips`, `profiles`, `trips` | Explicit deletes in one transaction. `trip_stops` go with their trip |
| 3 | `auth.users` with sessions, refresh tokens and sign-in methods | Auth admin API, then cascades inside `auth` |
| 4 | `auth.audit_log_entries` about the user | Explicit delete, because the log keeps the email address |

As a second safety net, every column that refers to a user also has a rule for the case that the auth user is removed in another way, for example in the dashboard:

| Rule | Columns |
| --- | --- |
| `on delete cascade` | `profiles.id`, `favorites.user_id`, `reviews.user_id`, `place_tips.user_id`, `trips.user_id` |
| `on delete set null` | `api_usage.user_id`, `places.created_by` |

`places.created_by` names the admin who added a curated place. The place belongs to Serisara and stays.

A new table with data of a user needs a delete in `app/db/queries/account.py` and a row in its test.

## Seed data

[supabase/seed.sql](../supabase/seed.sql) adds six categories in English, Sinhala and Tamil, and sample places and a region marked `[SAMPLE]`. The samples are drafts with approximate, unverified coordinates, so the API never returns them. The translations need a native speaker's review (**Open Question**). The migration of the curated places adds the same six categories, because it runs before the seed and on hosted projects. `db push` does not run the seed on a hosted project unless you add `--include-seed`.

Three more categories (attraction, nature, heritage) come from the migration `20261221140000_explore_categories`, so hosted projects get them too. The maintainer approved their Sinhala names on 2026-12-21; the Tamil names need a review.

## Curated places

The migration `20261221150100_curated_places` adds 32 published places with names in three languages, aliases and a description in English. The descriptions are our own words, and nothing was copied in bulk from OpenStreetMap or Google. Each position was checked by hand against Wikidata or a single lookup in OpenStreetMap. The maintainer reviewed the Sinhala names on 2026-12-21; the Tamil names need a review (**Open Question**). Correct a place with a new migration that updates it by `id`.

## Photos of the curated places

[scripts/import_commons_photos.py](../scripts/import_commons_photos.py) adds up to three freely licensed photos from Wikimedia Commons to each published place that has none: the lead photo of its English Wikipedia article if the article lies within 8 km of the place, then files taken within 400 m whose names contain the name of the place. It accepts only JPEGs at least 1,000 pixels wide under CC0, CC BY, CC BY-SA or in the public domain, with an author, a licence link and a source page, and no maps, logos or photos of hotels. Each file is downloaded once at 1,280 pixels, stored in `place-photos` under `commons/<place id>/` with a cache lifetime of a year, and recorded with its credit, licence and source. The API returns all of them, and the app shows them with the photo.

```bash
uv run python -m scripts.import_commons_photos --dry-run   # what it would add, with authors and licences
uv run python -m scripts.import_commons_photos             # local database
uv run python -m scripts.import_commons_photos --yes       # any other database, here the one in DATABASE_URL
```

Places that already have a photo are skipped, so a second run asks Wikimedia only about the rest. Like the app, the script uses no named prepared statements, which the transaction pooler of the hosted database does not keep. To replace a photo, delete its row and its file, then run the import again or add your own. On 2026-12-23 a dry run found 84 photos for 28 of the 32 places; Ella Rock, Lipton's Seat, Nilaveli Beach and Yala (Palatupana entrance) have none yet.

## Working with migrations

```bash
npx supabase start                      # local stack on ports 553xx
npx supabase migration new <name>
npx supabase db reset                   # rebuild from migrations and seed
npx supabase db lint --schema public --level warning --fail-on warning
TEST_DATABASE_URL=postgresql://postgres:postgres@127.0.0.1:55322/postgres uv run pytest tests/db
```

1. One concern per migration. Add constraints, row level security, grants and tests in the same pull request.
2. Never edit a migration that has been applied to a hosted project. Fix forward.
3. On large tables, create indexes concurrently and add constraints as `not valid` before validating them.
4. Hosted migrations need the maintainer's explicit authorization. Take a backup first.

## Rollback

Supabase migrations only go forward. To undo one, put the SQL below in a **new** migration. Roll back in reverse order. These statements **delete data**, so restore from a backup instead if the tables hold anything of value. Those from 2026-12-17 were run on a local database on that day; those from 2026-12-21 were not run as written here.

**`20261221150100_curated_places`**: reviews, tips, photos and favourites of these places are deleted with them, and stops of trips lose their link. Setting `status` to `draft` hides them without a loss. The six categories stay.

```sql
delete from public.places where id::text like '10000000-0000-4000-8000-%';
```

**`20261221150000_photo_licences`**: licences and sources are lost, so remove the photos of others first.

```sql
alter table public.place_photos
  drop constraint place_photos_licence_is_complete,
  drop column license_name, drop column license_url, drop column source_url;
```

**`20261221140000_explore_categories`**: fails while a place uses one of the categories, so move those first.

```sql
delete from public.categories where slug in ('attraction', 'nature', 'heritage');
```

**`20261221130000_remove_google_stops`**: the migration refuses to run while a stop from Google is left, so nothing is lost. A rollback only brings back unused columns. For the scheduled job, repeat the last part of `20261217140000_google_terms_compliance`.

```sql
alter table public.trip_stops
  alter column location drop not null,
  add column google_place_id text,
  add column coords_source text not null default 'user',
  add column coords_fetched_at timestamptz;
```

**`20261221120000_place_names`**: the names are lost, so export them first.

```sql
alter table public.places drop column name_si, drop column name_ta, drop column aliases;
```

**`20261217160000_place_details`**: then repeat the function and its grants from the two older migrations.

```sql
drop function public.nearby_places(
  double precision, double precision, integer, text, text, boolean);
alter table public.places drop column visit_minutes;
```

**`20261217140000_google_terms_compliance`**: the dropped routes cannot be restored and do not need to be: compute them again. Rolling back deletes stops whose position has expired and **breaks Google's terms** if the earlier code stores routes again, so fix forward instead.

```sql
select cron.unschedule('purge-google-coordinates');
drop function public.purge_google_coordinates();
delete from public.trip_stops where location is null;
update public.trip_stops set label = 'Stop' where label is null;
alter table public.trip_stops
  drop column coords_source, drop column coords_fetched_at,
  alter column label set not null, alter column location set not null;
-- Then repeat "create table public.trip_routes" from 20261217060300_trips and its
-- grants and policies from 20261217060600_row_level_security.
```

**`20261217060700_storage_buckets`**: delete both buckets in the dashboard or through the Storage API. Supabase blocks direct deletes in `storage` tables.

**`20261217060600_row_level_security`**: removes policies and all client access; the tables stay protected.

```sql
do $$
declare p record;
begin
  for p in select policyname, tablename from pg_policies where schemaname = 'public' loop
    execute format('drop policy %I on public.%I', p.policyname, p.tablename);
  end loop;
end $$;
revoke all on all tables in schema public from anon, authenticated;
```

**`20261217060500_geo_functions`**

```sql
drop function public.refresh_offline_region(uuid);
drop function public.places_along_route(text, integer);
drop function public.nearby_places(double precision, double precision, integer, text);
```

**`20261217060400_api_usage`**

```sql
drop table public.api_usage;
```

**`20261217060300_trips`**

```sql
drop table public.trip_stops, public.trips;
```

**`20261217060200_places`**

```sql
drop table public.offline_regions, public.favorites, public.reviews, public.place_tips,
  public.place_photos, public.places, public.categories;
```

**`20261217060100_profiles`**

```sql
drop trigger on_auth_user_created on auth.users;
drop function public.handle_new_user();
drop table public.profiles;
```

**`20261217060000_extensions_and_helpers`**

```sql
drop function public.is_admin();
drop function public.set_updated_at();
drop extension pg_trgm;
drop extension postgis;
```
