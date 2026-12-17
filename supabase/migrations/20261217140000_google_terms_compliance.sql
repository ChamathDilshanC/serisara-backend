-- File: 20261217140000_google_terms_compliance.sql
-- Description: Removes stored Google route content and limits how long coordinates from Google
--   are kept. See docs/ADR/0002-google-maps-terms-compliance.md.
-- Author: ChamathDilshanC
-- Created: 2026-12-17
-- Last Modified: 2026-12-17

-- Every column of this table except its keys held Google route content.
drop table public.trip_routes;

alter table public.trip_stops
  alter column label drop not null,
  alter column location drop not null,
  add column coords_source text not null default 'user'
    check (coords_source in ('user', 'serisara', 'google')),
  add column coords_fetched_at timestamptz;

-- Nobody recorded where the label or position of an existing stop came from. A stop with only
-- a Google place ID is therefore treated as Google content, fetched on the earliest possible
-- date. Its label may be Google's name for the place, so it is cleared.
update public.trip_stops
set coords_source = case
  when place_id is not null then 'serisara'
  when google_place_id is not null then 'google'
  else 'user'
end;

update public.trip_stops s
set coords_fetched_at = t.created_at, label = null
from public.trips t
where t.id = s.trip_id and s.coords_source = 'google';

alter table public.trip_stops
  -- The place ID is what allows a cleared position to be looked up again.
  add constraint trip_stops_google_coords check (
    coords_source <> 'google'
    or (google_place_id is not null and (location is null) = (coords_fetched_at is null))
  ),
  add constraint trip_stops_own_coords check (
    coords_source = 'google' or (location is not null and coords_fetched_at is null)
  ),
  -- The position of a Google place must not be declared the user's own.
  add constraint trip_stops_user_coords check (
    coords_source <> 'user' or google_place_id is null
  );

create index trip_stops_coords_fetched_idx on public.trip_stops (coords_fetched_at)
  where coords_fetched_at is not null;

comment on column public.trip_stops.label is
  'Text typed by the user, never a name from Google. Null: show the name of the place.';
comment on column public.trip_stops.coords_source is
  'Where location came from. Google positions are cleared by purge_google_coordinates().';

-- Google allows at most 30 consecutive days. The job runs once a day, so it clears positions
-- one day early: none can pass 30 days between two runs.
create function public.purge_google_coordinates()
returns integer
language sql
set search_path = ''
as $$
  with cleared as (
    update public.trip_stops
    set location = null, coords_fetched_at = null
    where coords_fetched_at < now() - interval '29 days'
    returning 1
  )
  select count(*)::integer from cleared;
$$;

comment on function public.purge_google_coordinates is
  'Clears stop positions fetched from Google more than 29 days ago. Returns how many.';

revoke all on function public.purge_google_coordinates() from public, anon, authenticated;

create extension if not exists pg_cron with schema pg_catalog;

-- 20:15 UTC is 01:45 in Sri Lanka.
select cron.schedule(
  'purge-google-coordinates', '15 20 * * *', 'select public.purge_google_coordinates()'
);
