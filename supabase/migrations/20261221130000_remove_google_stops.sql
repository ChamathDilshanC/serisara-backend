-- File: 20261221130000_remove_google_stops.sql
-- Description: Removes everything that existed only for stops with a position from Google. See
--   docs/ADR/0004-geoapify-for-places-and-routes.md.
-- Author: ChamathDilshanC
-- Created: 2026-12-21
-- Last Modified: 2026-12-21

-- Google allows keeping such a position for 30 days only, so it must not become an ordinary one.
-- A person decides what happens to these stops; this migration never deletes them.
do $$
declare
  remaining integer;
begin
  select count(*) into remaining
  from public.trip_stops where coords_source = 'google' or location is null;
  if remaining > 0 then
    raise exception '% stops still depend on Google. Remove or replace them first.', remaining;
  end if;
end $$;

select cron.unschedule('purge-google-coordinates');
drop function public.purge_google_coordinates();

-- The check constraints and the index on these columns go with them.
alter table public.trip_stops
  drop column google_place_id,
  drop column coords_source,
  drop column coords_fetched_at,
  alter column location set not null;

comment on column public.trip_stops.label is
  'Name of the stop, chosen or typed by the user. Null: show the name of the curated place.';
