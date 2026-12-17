-- File: 20261217060300_trips.sql
-- Description: Trips, ordered stops and the last computed route.
-- Author: ChamathDilshanC
-- Created: 2026-12-17
-- Last Modified: 2026-12-17

create table public.trips (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references auth.users (id) on delete cascade,
  title text not null check (char_length(title) between 1 and 120),
  travel_mode text not null default 'DRIVE'
    check (travel_mode in ('DRIVE', 'TWO_WHEELER', 'BICYCLE', 'WALK')),
  depart_at timestamptz,
  options jsonb not null default '{}' check (jsonb_typeof(options) = 'object'),
  is_public boolean not null default false,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

-- The ID breaks ties, which keeps cursor pagination stable.
create index trips_user_updated_idx on public.trips (user_id, updated_at desc, id desc);

create trigger trips_set_updated_at
before update on public.trips
for each row execute function public.set_updated_at();

-- A position from 0 to 9, unique within a trip, caps a trip at 10 stops without a trigger.
-- The unique constraint is deferrable so that a reorder can swap positions.
create table public.trip_stops (
  id uuid primary key default gen_random_uuid(),
  trip_id uuid not null references public.trips (id) on delete cascade,
  position smallint not null check (position between 0 and 9),
  label text not null check (char_length(label) between 1 and 200),
  location extensions.geography (point, 4326) not null,
  google_place_id text check (char_length(google_place_id) between 1 and 300),
  place_id uuid references public.places (id) on delete set null,
  dwell_minutes integer not null default 0 check (dwell_minutes between 0 and 10080),
  constraint trip_stops_position_unique unique (trip_id, position) deferrable initially immediate
);

create index trip_stops_location_idx on public.trip_stops using gist (location);
create index trip_stops_place_idx on public.trip_stops (place_id);

create table public.trip_routes (
  id uuid primary key default gen_random_uuid(),
  trip_id uuid not null unique references public.trips (id) on delete cascade,
  provider text not null check (provider in ('google', 'mapbox')),
  polyline text not null,
  distance_m integer not null check (distance_m >= 0),
  duration_s integer not null check (duration_s >= 0),
  static_duration_s integer not null check (static_duration_s >= 0),
  legs jsonb not null check (jsonb_typeof(legs) = 'array'),
  computed_at timestamptz not null default now()
);
