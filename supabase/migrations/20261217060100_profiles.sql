-- File: 20261217060100_profiles.sql
-- Description: User profiles, created automatically on sign-up.
-- Author: ChamathDilshanC
-- Created: 2026-12-17
-- Last Modified: 2026-12-17

create table public.profiles (
  id uuid primary key references auth.users (id) on delete cascade,
  display_name text check (char_length(display_name) between 1 and 80),
  avatar_url text check (char_length(avatar_url) <= 2048),
  locale text not null default 'en' check (locale in ('en', 'si', 'ta')),
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

create trigger profiles_set_updated_at
before update on public.profiles
for each row execute function public.set_updated_at();

-- Security definer: the sign-up runs as the auth service, which has no rights on public.
-- Provider metadata is untrusted, so it is trimmed to the column limits; a sign-up must
-- never fail because of a long display name.
create function public.handle_new_user()
returns trigger
language plpgsql
security definer
set search_path = ''
as $$
begin
  insert into public.profiles (id, display_name, avatar_url)
  values (
    new.id,
    nullif(left(trim(coalesce(
      new.raw_user_meta_data ->> 'full_name', new.raw_user_meta_data ->> 'name', ''
    )), 80), ''),
    case
      when char_length(new.raw_user_meta_data ->> 'avatar_url') <= 2048
        then new.raw_user_meta_data ->> 'avatar_url'
    end
  )
  on conflict (id) do nothing;
  return new;
end;
$$;

create trigger on_auth_user_created
after insert on auth.users
for each row execute function public.handle_new_user();
