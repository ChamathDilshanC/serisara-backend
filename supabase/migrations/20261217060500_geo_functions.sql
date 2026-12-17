-- File: 20261217060500_geo_functions.sql
-- Description: Geographic search functions and the offline region refresh.
-- Author: ChamathDilshanC
-- Created: 2026-12-17
-- Last Modified: 2026-12-17

create function public.nearby_places(
  lat double precision,
  lng double precision,
  radius_m integer,
  category text default null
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
  photo_path text,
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
    p.district, p.google_place_id, p.is_hidden_gem,
    (
      select ph.storage_path from public.place_photos ph
      where ph.place_id = p.id order by ph.created_at limit 1
    ),
    extensions.st_distance(p.location, origin.point) as distance
  from origin
  join public.places p
    on extensions.st_dwithin(p.location, origin.point, least(greatest(radius_m, 0), 50000))
  join public.categories c on c.id = p.category_id
  where p.status = 'published'
    and (nearby_places.category is null or c.slug = nearby_places.category)
  order by distance, p.id
  limit 50;
$$;

comment on function public.nearby_places is
  'Published places within radius_m (at most 50 km) of a point, nearest first, at most 50.';

create function public.places_along_route(encoded_polyline text, buffer_m integer)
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
  photo_path text,
  distance_m double precision,
  route_fraction double precision
)
language sql
stable
set search_path = ''
as $$
  with route as (
    select extensions.st_linefromencodedpolyline(encoded_polyline) as line
  ),
  nearest as (
    select
      p.*, c.slug,
      extensions.st_distance(p.location, route.line::extensions.geography) as distance,
      extensions.st_linelocatepoint(route.line, p.location::extensions.geometry) as fraction
    from route
    join public.places p
      on extensions.st_dwithin(
        p.location, route.line::extensions.geography, least(greatest(buffer_m, 0), 20000)
      )
    join public.categories c on c.id = p.category_id
    where p.status = 'published' and p.is_hidden_gem
    order by distance, p.id
    limit 50
  )
  select
    n.id, n.name, n.description, n.slug,
    extensions.st_y(n.location::extensions.geometry),
    extensions.st_x(n.location::extensions.geometry),
    n.district, n.google_place_id, n.is_hidden_gem,
    (
      select ph.storage_path from public.place_photos ph
      where ph.place_id = n.id order by ph.created_at limit 1
    ),
    n.distance, n.fraction
  from nearest n
  order by n.fraction, n.id;
$$;

comment on function public.places_along_route is
  'The 50 published hidden gems closest to an encoded polyline (precision 5) within buffer_m '
  '(at most 20 km), in the order the route passes them.';

-- Runs with the caller's rights: row level security lets only admins update regions.
create function public.refresh_offline_region(region_id uuid)
returns integer
language sql
set search_path = ''
as $$
  update public.offline_regions r
  set
    version = r.version + 1,
    places_count = (
      select count(*) from public.places p
      where p.status = 'published' and extensions.st_intersects(p.location, r.bbox)
    )
  where r.id = region_id
  returning r.version;
$$;

comment on function public.refresh_offline_region is
  'Recounts a region''s published places and raises its version, so that apps download it again.';
