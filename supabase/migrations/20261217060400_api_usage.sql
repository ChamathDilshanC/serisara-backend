-- File: 20261217060400_api_usage.sql
-- Description: Log of billable provider calls for cost tracking and abuse checks.
-- Author: ChamathDilshanC
-- Created: 2026-12-17
-- Last Modified: 2026-12-17

create table public.api_usage (
  id bigint generated always as identity primary key,
  -- Kept without the user when an account is deleted, so cost totals stay correct.
  user_id uuid references auth.users (id) on delete set null,
  endpoint text not null check (char_length(endpoint) between 1 and 100),
  provider_sku text not null check (char_length(provider_sku) between 1 and 100),
  -- Matrix requests are billed per origin-destination pair, everything else per request.
  units integer not null default 1 check (units > 0),
  created_at timestamptz not null default now()
);

create index api_usage_created_idx on public.api_usage (created_at);
create index api_usage_user_created_idx on public.api_usage (user_id, created_at);
