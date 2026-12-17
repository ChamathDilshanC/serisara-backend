-- File: 20261217060600_row_level_security.sql
-- Description: Grants and row level security for every table.
-- Author: ChamathDilshanC
-- Created: 2026-12-17
-- Last Modified: 2026-12-17

-- Start from nothing, whatever the project's default privileges are.
revoke all on all tables in schema public from anon, authenticated;
revoke all on all sequences in schema public from anon, authenticated;
revoke all on all functions in schema public from public, anon, authenticated;

grant all on all tables in schema public to service_role;
grant all on all sequences in schema public to service_role;
grant execute on all functions in schema public to service_role;

grant execute on function public.is_admin() to authenticated;
grant execute on function public.refresh_offline_region(uuid) to authenticated;
grant execute on function
  public.nearby_places(double precision, double precision, integer, text),
  public.places_along_route(text, integer)
to anon, authenticated;

alter table public.profiles enable row level security;
alter table public.categories enable row level security;
alter table public.places enable row level security;
alter table public.place_photos enable row level security;
alter table public.place_tips enable row level security;
alter table public.reviews enable row level security;
alter table public.favorites enable row level security;
alter table public.trips enable row level security;
alter table public.trip_stops enable row level security;
alter table public.trip_routes enable row level security;
alter table public.offline_regions enable row level security;
-- No policy and no grant: api_usage is reachable only by the backend.
alter table public.api_usage enable row level security;

-- auth.uid() and is_admin() are wrapped in a select so they run once per statement.

-- Profiles: private to their owner.
grant select, update (display_name, avatar_url, locale) on public.profiles to authenticated;
create policy profiles_select_own on public.profiles
  for select to authenticated using (id = (select auth.uid()));
create policy profiles_update_own on public.profiles
  for update to authenticated
  using (id = (select auth.uid())) with check (id = (select auth.uid()));

-- Catalogue: everyone reads published rows, admins manage everything.
grant select on public.categories, public.places, public.place_photos, public.offline_regions
  to anon, authenticated;
grant insert, update, delete
  on public.categories, public.places, public.place_photos, public.offline_regions
  to authenticated;

create policy categories_select_all on public.categories
  for select to anon, authenticated using (true);
create policy places_select_published on public.places
  for select to anon, authenticated using (status = 'published');
create policy place_photos_select_published on public.place_photos
  for select to anon, authenticated using (
    exists (select 1 from public.places p where p.id = place_id and p.status = 'published')
  );
create policy offline_regions_select_published on public.offline_regions
  for select to anon, authenticated using (status = 'published');

create policy categories_admin_all on public.categories
  for all to authenticated
  using ((select public.is_admin())) with check ((select public.is_admin()));
create policy places_admin_all on public.places
  for all to authenticated
  using ((select public.is_admin())) with check ((select public.is_admin()));
create policy place_photos_admin_all on public.place_photos
  for all to authenticated
  using ((select public.is_admin())) with check ((select public.is_admin()));
create policy offline_regions_admin_all on public.offline_regions
  for all to authenticated
  using ((select public.is_admin())) with check ((select public.is_admin()));

-- Reviews and tips: everyone reads, authors write about published places. Column grants
-- stop authors from setting upvotes or moving a row to another place.
grant select on public.reviews, public.place_tips to anon, authenticated;
grant insert (place_id, user_id, rating, body), update (rating, body), delete
  on public.reviews to authenticated;
grant insert (place_id, user_id, body, lang), update (body, lang), delete
  on public.place_tips to authenticated;

create policy reviews_select_all on public.reviews
  for select to anon, authenticated using (true);
create policy reviews_insert_own on public.reviews
  for insert to authenticated with check (
    user_id = (select auth.uid())
    and exists (select 1 from public.places p where p.id = place_id and p.status = 'published')
  );
create policy reviews_update_own on public.reviews
  for update to authenticated
  using (user_id = (select auth.uid())) with check (user_id = (select auth.uid()));
create policy reviews_delete_own on public.reviews
  for delete to authenticated using (user_id = (select auth.uid()));

create policy place_tips_select_all on public.place_tips
  for select to anon, authenticated using (true);
create policy place_tips_insert_own on public.place_tips
  for insert to authenticated with check (
    user_id = (select auth.uid())
    and exists (select 1 from public.places p where p.id = place_id and p.status = 'published')
  );
create policy place_tips_update_own on public.place_tips
  for update to authenticated
  using (user_id = (select auth.uid())) with check (user_id = (select auth.uid()));
create policy place_tips_delete_own on public.place_tips
  for delete to authenticated using (user_id = (select auth.uid()));

-- Favourites: owner only.
grant select, insert, delete on public.favorites to authenticated;
create policy favorites_select_own on public.favorites
  for select to authenticated using (user_id = (select auth.uid()));
create policy favorites_insert_own on public.favorites
  for insert to authenticated with check (user_id = (select auth.uid()));
create policy favorites_delete_own on public.favorites
  for delete to authenticated using (user_id = (select auth.uid()));

-- Trips and their children: owner writes, public trips are readable by anyone.
grant select on public.trips, public.trip_stops, public.trip_routes to anon, authenticated;
grant insert, update, delete on public.trips, public.trip_stops, public.trip_routes
  to authenticated;

create policy trips_select_own_or_public on public.trips
  for select to anon, authenticated using (is_public or user_id = (select auth.uid()));
create policy trips_insert_own on public.trips
  for insert to authenticated with check (user_id = (select auth.uid()));
create policy trips_update_own on public.trips
  for update to authenticated
  using (user_id = (select auth.uid())) with check (user_id = (select auth.uid()));
create policy trips_delete_own on public.trips
  for delete to authenticated using (user_id = (select auth.uid()));

create policy trip_stops_select_own_or_public on public.trip_stops
  for select to anon, authenticated using (
    exists (
      select 1 from public.trips t
      where t.id = trip_id and (t.is_public or t.user_id = (select auth.uid()))
    )
  );
create policy trip_stops_insert_own on public.trip_stops
  for insert to authenticated with check (
    exists (select 1 from public.trips t where t.id = trip_id and t.user_id = (select auth.uid()))
  );
create policy trip_stops_update_own on public.trip_stops
  for update to authenticated
  using (
    exists (select 1 from public.trips t where t.id = trip_id and t.user_id = (select auth.uid()))
  )
  with check (
    exists (select 1 from public.trips t where t.id = trip_id and t.user_id = (select auth.uid()))
  );
create policy trip_stops_delete_own on public.trip_stops
  for delete to authenticated using (
    exists (select 1 from public.trips t where t.id = trip_id and t.user_id = (select auth.uid()))
  );

create policy trip_routes_select_own_or_public on public.trip_routes
  for select to anon, authenticated using (
    exists (
      select 1 from public.trips t
      where t.id = trip_id and (t.is_public or t.user_id = (select auth.uid()))
    )
  );
create policy trip_routes_insert_own on public.trip_routes
  for insert to authenticated with check (
    exists (select 1 from public.trips t where t.id = trip_id and t.user_id = (select auth.uid()))
  );
create policy trip_routes_update_own on public.trip_routes
  for update to authenticated
  using (
    exists (select 1 from public.trips t where t.id = trip_id and t.user_id = (select auth.uid()))
  )
  with check (
    exists (select 1 from public.trips t where t.id = trip_id and t.user_id = (select auth.uid()))
  );
create policy trip_routes_delete_own on public.trip_routes
  for delete to authenticated using (
    exists (select 1 from public.trips t where t.id = trip_id and t.user_id = (select auth.uid()))
  );
