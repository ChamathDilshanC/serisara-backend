-- File: 20261221120000_place_names.sql
-- Description: Sinhala and Tamil names of curated places, so that a search in these languages
--   finds them.
-- Author: ChamathDilshanC
-- Created: 2026-12-21
-- Last Modified: 2026-12-21

-- Optional: a place without them is still found by its English name. The existing grants and
-- policies of the table cover new columns.
alter table public.places
  add column name_si text check (char_length(name_si) between 1 and 120),
  add column name_ta text check (char_length(name_ta) between 1 and 120);

comment on column public.places.name is 'Name in English.';
comment on column public.places.name_si is 'Name in Sinhala, for search and display.';
comment on column public.places.name_ta is 'Name in Tamil, for search and display.';
