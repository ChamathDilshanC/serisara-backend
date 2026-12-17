-- File: 20261217060700_storage_buckets.sql
-- Description: Storage buckets for place photos and private user uploads.
-- Author: ChamathDilshanC
-- Created: 2026-12-17
-- Last Modified: 2026-12-17

-- Photos are shown to everyone. Uploads are private and have no policy yet, so clients
-- cannot read or write them until the upload feature adds signed URLs.
insert into storage.buckets (id, name, public, file_size_limit, allowed_mime_types)
values
  ('place-photos', 'place-photos', true, 10485760, array['image/jpeg', 'image/png', 'image/webp']),
  ('user-uploads', 'user-uploads', false, 10485760, array['image/jpeg', 'image/png', 'image/webp'])
on conflict (id) do nothing;
