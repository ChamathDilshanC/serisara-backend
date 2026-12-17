-- File: 20261217060000_extensions_and_helpers.sql
-- Description: Extensions and shared helper functions.
-- Author: ChamathDilshanC
-- Created: 2026-12-17
-- Last Modified: 2026-12-17

create extension if not exists postgis with schema extensions;
create extension if not exists pg_trgm with schema extensions;

create function public.set_updated_at()
returns trigger
language plpgsql
set search_path = ''
as $$
begin
  new.updated_at := now();
  return new;
end;
$$;

comment on function public.set_updated_at() is 'Trigger: stamps updated_at on every update.';

-- app_metadata can be changed only with the service role, never by the user.
create function public.is_admin()
returns boolean
language sql
stable
set search_path = ''
as $$
  select coalesce((select auth.jwt()) -> 'app_metadata' ->> 'role' = 'admin', false);
$$;

comment on function public.is_admin() is 'True when the caller''s JWT has app_metadata.role = admin.';
