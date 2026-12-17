-- File: 20261217160000_place_details.sql
-- Description: Suggested visit time, and ratings, sorting and a hidden gem filter for nearby
--   places.
-- Author: ChamathDilshanC
-- Created: 2026-12-17
-- Last Modified: 2026-12-17

alter table public.places
  add column visit_minutes integer check (visit_minutes between 5 and 1440);

comment on column public.places.visit_minutes is 'Suggested time for a visit, set by a curator.';

-- The columns of a function's result cannot be changed, so it is created again.
drop function public.nearby_places(double precision, double precision, integer, text);

create function public.nearby_places(
  lat double precision,
  lng double precision,
  radius_m integer,
  category text default null,
  sort text default 'distance',
  hidden_gems_only boolean default false
)
returns table (
  id uuid,
  name text,
  description text,
  category_slug text,
  place_lat double precision,
  place_lng double precision,
  district text,
  google_place_id text,
  is_hidden_gem boolean,
  visit_minutes integer,
  photo_path text,
  rating double precision,
  reviews_count integer,
  distance_m double precision
)
language sql
stable
set search_path = ''
as $$
  with origin as (
    select extensions.st_point(lng, lat)::extensions.geography as point
  )
  select
    p.id, p.name, p.description, c.slug,
    extensions.st_y(p.location::extensions.geometry),
    extensions.st_x(p.location::extensions.geometry),
    p.district, p.google_place_id, p.is_hidden_gem, p.visit_minutes,
    (
      select ph.storage_path from public.place_photos ph
      where ph.place_id = p.id order by ph.created_at limit 1
    ),
    reviewed.rating,
    reviewed.total,
    extensions.st_distance(p.location, origin.point) as distance
  from origin
  join public.places p
    on extensions.st_dwithin(p.location, origin.point, least(greatest(radius_m, 0), 50000))
  join public.categories c on c.id = p.category_id
  cross join lateral (
    select round(avg(r.rating), 1)::double precision as rating, count(*)::integer as total
    from public.reviews r where r.place_id = p.id
  ) reviewed
  where p.status = 'published'
    and (nearby_places.category is null or c.slug = nearby_places.category)
    and (not hidden_gems_only or p.is_hidden_gem)
  order by
    case when sort = 'popular' then reviewed.total end desc,
    case when sort = 'popular' then reviewed.rating end desc nulls last,
    case when sort = 'latest' then p.created_at end desc,
    distance, p.id
  limit 50;
$$;

comment on function public.nearby_places is
  'Published places within radius_m (at most 50 km) of a point, at most 50. Sort is distance, '
  'popular (most reviews, then best rating) or latest.';

revoke all on function
  public.nearby_places(double precision, double precision, integer, text, text, boolean)
from public, anon, authenticated;
grant execute on function
  public.nearby_places(double precision, double precision, integer, text, text, boolean)
to anon, authenticated, service_role;
