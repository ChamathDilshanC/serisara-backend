-- File: 20261221150000_photo_licences.sql
-- Description: Licence and source of a photo, which licences such as CC BY ask to be shown.
-- Author: ChamathDilshanC
-- Created: 2026-12-21
-- Last Modified: 2026-12-21

-- All three stay empty for our own photos. A photo of somebody else needs all of them and a
-- credit, so that none can be published without what its licence asks for.
alter table public.place_photos
  add column license_name text check (char_length(license_name) between 1 and 60),
  add column license_url text
    check (license_url like 'https://%' and char_length(license_url) <= 500),
  add column source_url text
    check (source_url like 'https://%' and char_length(source_url) <= 1000),
  add constraint place_photos_licence_is_complete check (
    num_nonnulls(license_name, license_url, source_url) = 0
    or (num_nonnulls(license_name, license_url, source_url) = 3 and credit is not null)
  );

comment on column public.place_photos.license_name is
  'For example "CC BY-SA 4.0". Null for our own photos.';
comment on column public.place_photos.license_url is 'Page with the text of the licence.';
comment on column public.place_photos.source_url is
  'Page of the photo, for example on Wikimedia Commons.';
