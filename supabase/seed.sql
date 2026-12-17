-- File: seed.sql
-- Description: Categories, plus sample places and a sample region for local development.
-- Author: ChamathDilshanC
-- Created: 2026-12-17
-- Last Modified: 2026-12-17

-- The Sinhala and Tamil names need a review by a native speaker before launch.
insert into public.categories (slug, name_en, name_si, name_ta, icon)
values
  ('beach', 'Beach', 'වෙරළ', 'கடற்கரை', 'umbrella'),
  ('waterfall', 'Waterfall', 'දිය ඇල්ල', 'நீர்வீழ்ச்சி', 'droplets'),
  ('temple', 'Temple', 'විහාරය', 'கோயில்', 'landmark'),
  ('hike', 'Hike', 'කඳු නැගීම', 'மலையேற்றம்', 'mountain'),
  ('food', 'Food', 'ආහාර', 'உணவு', 'utensils'),
  ('viewpoint', 'Viewpoint', 'නැරඹුම් ස්ථානය', 'காட்சி முனை', 'binoculars')
on conflict (slug) do nothing;

-- SAMPLE DATA. Coordinates are approximate and unverified, so every row stays a draft and is
-- invisible through the API. Replace these with curated places. No tips or reviews are seeded.
insert into public.places (id, name, description, category_id, location, district, is_hidden_gem)
select s.id::uuid, '[SAMPLE] ' || s.name, 'Sample data. Coordinates are approximate and unverified.',
  c.id, extensions.st_point(s.lng, s.lat)::extensions.geography, s.district, s.gem
from (
  values
    ('00000000-0000-4000-8000-000000000001', 'Diyaluma Falls', 'waterfall', 6.733, 81.032, 'Badulla', true),
    ('00000000-0000-4000-8000-000000000002', 'Ella Rock', 'hike', 6.857, 81.047, 'Badulla', true),
    ('00000000-0000-4000-8000-000000000003', 'Unawatuna Beach', 'beach', 6.010, 80.249, 'Galle', false),
    ('00000000-0000-4000-8000-000000000004', 'Temple of the Tooth', 'temple', 7.294, 80.641, 'Kandy', false),
    ('00000000-0000-4000-8000-000000000005', 'Pidurangala Rock', 'viewpoint', 7.967, 80.763, 'Matale', true)
) as s (id, name, category, lat, lng, district, gem)
join public.categories c on c.slug = s.category
on conflict (id) do nothing;

insert into public.offline_regions (id, name, bbox)
values (
  '00000000-0000-4000-8000-000000000101',
  '[SAMPLE] Ella and surroundings',
  extensions.st_makeenvelope(80.95, 6.70, 81.15, 6.95, 4326)::extensions.geography
)
on conflict (id) do nothing;
