-- File: places.sql
-- Description: 5,000 generated places and one region for load tests on the LOCAL database.
--   Remove them with: npx supabase db reset
-- Author: ChamathDilshanC
-- Created: 2026-12-17
-- Last Modified: 2026-12-17

select setseed(0.5);

insert into public.places (name, description, category_id, location, status, is_hidden_gem)
select '[LOAD] Place ' || n, repeat('Generated text. ', 12),
  (select id from public.categories order by id limit 1 offset n % 6),
  extensions.st_point(79.9 + random() * 1.7, 6.0 + random() * 3.0)::extensions.geography,
  'published', n % 3 = 0
from generate_series(1, 5000) as n;

insert into public.offline_regions (name, bbox, status)
values (
  '[LOAD] Region',
  extensions.st_makeenvelope(80.4, 6.7, 80.8, 7.1, 4326)::extensions.geography,
  'published'
);

analyze public.places;
