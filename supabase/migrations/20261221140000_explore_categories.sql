-- File: 20261221140000_explore_categories.sql
-- Description: Kinds of places that the Explore tab adds to the six from the seed.
-- Author: ChamathDilshanC
-- Created: 2026-12-21
-- Last Modified: 2026-12-21

-- In a migration and not only in the seed, because the seed is never run on a hosted project.
insert into public.categories (slug, name_en, name_si, name_ta, icon)
values
  ('attraction', 'Attractions', 'ආකර්ෂණීය ස්ථාන', 'சுற்றுலா இடங்கள்', 'camera'),
  ('nature', 'Parks and nature', 'උද්‍යාන සහ ස්වභාවය', 'பூங்காக்கள், இயற்கை', 'trees'),
  ('heritage', 'Museums and heritage', 'කෞතුකාගාර සහ උරුමය', 'அருங்காட்சியகங்கள், பாரம்பரியம்', 'castle')
on conflict (slug) do nothing;
