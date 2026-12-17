-- File: 20261217060200_places.sql
-- Description: Curated places, their content, favourites and offline regions.
-- Author: ChamathDilshanC
-- Created: 2026-12-17
-- Last Modified: 2026-12-17

create table public.categories (
  id integer generated always as identity primary key,
  slug text not null unique check (slug ~ '^[a-z][a-z0-9-]{0,39}$'),
  name_en text not null check (char_length(name_en) between 1 and 80),
  name_si text not null check (char_length(name_si) between 1 and 80),
  name_ta text not null check (char_length(name_ta) between 1 and 80),
  icon text not null check (char_length(icon) between 1 and 40)
);

create table public.places (
  id uuid primary key default gen_random_uuid(),
  name text not null check (char_length(name) between 1 and 120),
  description text check (char_length(description) <= 4000),
  category_id integer not null references public.categories (id) on delete restrict,
  location extensions.geography (point, 4326) not null,
  district text check (char_length(district) between 1 and 60),
  google_place_id text unique check (char_length(google_place_id) between 1 and 300),
  is_hidden_gem boolean not null default false,
  status text not null default 'draft' check (status in ('draft', 'published')),
  created_by uuid references auth.users (id) on delete set null,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

create index places_location_idx on public.places using gist (location);
create index places_category_status_idx on public.places (category_id, status);
create index places_name_trgm_idx on public.places using gin (name extensions.gin_trgm_ops);
create index places_created_by_idx on public.places (created_by);

create trigger places_set_updated_at
before update on public.places
for each row execute function public.set_updated_at();

create table public.place_photos (
  id uuid primary key default gen_random_uuid(),
  place_id uuid not null references public.places (id) on delete cascade,
  storage_path text not null unique check (char_length(storage_path) between 1 and 500),
  credit text check (char_length(credit) <= 200),
  created_at timestamptz not null default now()
);

create index place_photos_place_idx on public.place_photos (place_id, created_at);

create table public.place_tips (
  id uuid primary key default gen_random_uuid(),
  place_id uuid not null references public.places (id) on delete cascade,
  user_id uuid not null references auth.users (id) on delete cascade,
  body text not null check (char_length(body) between 1 and 1000),
  lang text not null default 'en' check (lang in ('en', 'si', 'ta')),
  upvotes integer not null default 0 check (upvotes >= 0),
  created_at timestamptz not null default now()
);

create index place_tips_place_idx on public.place_tips (place_id, upvotes desc);
create index place_tips_user_idx on public.place_tips (user_id);

create table public.reviews (
  id uuid primary key default gen_random_uuid(),
  place_id uuid not null references public.places (id) on delete cascade,
  user_id uuid not null references auth.users (id) on delete cascade,
  rating smallint not null check (rating between 1 and 5),
  body text check (char_length(body) between 1 and 2000),
  created_at timestamptz not null default now(),
  constraint reviews_one_per_user_and_place unique (place_id, user_id)
);

create index reviews_place_created_idx on public.reviews (place_id, created_at desc);
create index reviews_user_idx on public.reviews (user_id);

create table public.favorites (
  user_id uuid not null references auth.users (id) on delete cascade,
  place_id uuid not null references public.places (id) on delete cascade,
  created_at timestamptz not null default now(),
  primary key (user_id, place_id)
);

create index favorites_place_idx on public.favorites (place_id);

create table public.offline_regions (
  id uuid primary key default gen_random_uuid(),
  name text not null unique check (char_length(name) between 1 and 120),
  bbox extensions.geography (polygon, 4326) not null,
  places_count integer not null default 0 check (places_count >= 0),
  version integer not null default 1 check (version >= 1),
  status text not null default 'draft' check (status in ('draft', 'published')),
  updated_at timestamptz not null default now()
);

create trigger offline_regions_set_updated_at
before update on public.offline_regions
for each row execute function public.set_updated_at();
