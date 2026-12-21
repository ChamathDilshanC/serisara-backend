-- File: 20261221150100_curated_places.sql
-- Description: The first 32 places of our own, published, for every database.
-- Author: ChamathDilshanC
-- Created: 2026-12-21
-- Last Modified: 2026-12-21

-- The descriptions are our own words. Each position was checked by hand against Wikidata or a
-- single lookup in OpenStreetMap. A native speaker reviewed the Sinhala names on 2026-12-21. The
-- Tamil names need a review. Correct a place with a new migration, never here.

-- The same six kinds as in the seed. It runs after the migrations, and never on a hosted project.
insert into public.categories (slug, name_en, name_si, name_ta, icon)
values
  ('beach', 'Beach', 'වෙරළ', 'கடற்கரை', 'umbrella'),
  ('waterfall', 'Waterfall', 'දිය ඇල්ල', 'நீர்வீழ்ச்சி', 'droplets'),
  ('temple', 'Temple', 'විහාරය', 'கோயில்', 'landmark'),
  ('hike', 'Hike', 'කඳු නැගීම', 'மலையேற்றம்', 'mountain'),
  ('food', 'Food', 'ආහාර', 'உணவு', 'utensils'),
  ('viewpoint', 'Viewpoint', 'නැරඹුම් ස්ථානය', 'காட்சி முனை', 'binoculars')
on conflict (slug) do nothing;

-- The left join makes the insert fail if a kind is missing, instead of leaving its places out.
insert into public.places
  (id, name, name_si, name_ta, category_id, location, district, visit_minutes, is_hidden_gem,
   aliases, description, status)
select p.id::uuid, p.name, p.name_si, p.name_ta, c.id,
  extensions.st_point(p.lng, p.lat)::extensions.geography, p.district, p.minutes, p.gem,
  p.aliases, p.description, 'published'
from (
  values
    ('10000000-0000-4000-8000-000000000001', 'Sigiriya', 'සීගිරිය', 'சிகிரியா', 'heritage', 7.9570, 80.7600, 'Matale', 180, false,
      array['Lion Rock', 'Sigiriya Rock', 'Seegiriya'],
      'A palace and fortress from the 5th century on top of a huge rock. The climb passes water gardens, wall paintings and a pair of giant lion paws. Start early, because there is little shade.'),
    ('10000000-0000-4000-8000-000000000002', 'Pidurangala Rock', 'පිදුරංගල', 'பிதுரங்கல பாறை', 'viewpoint', 7.9660, 80.7620, 'Matale', 120, true,
      array['Pidurangala'],
      'A rock beside Sigiriya with a wide view of it, best at sunrise. The path starts at a temple, and the last part is a scramble over boulders.'),
    ('10000000-0000-4000-8000-000000000003', 'Dambulla Cave Temple', 'දඹුලු ලෙන් විහාරය', 'தம்புள்ளை குகைக் கோயில்', 'temple', 7.8567, 80.6485, 'Matale', 90, false,
      array['Golden Temple of Dambulla', 'Dambulla', 'දඹුල්ල ලෙන් විහාරය', 'රන්ගිරි දඹුල්ල'],
      'Five caves filled with Buddha statues and painted ceilings, in use for about two thousand years. Cover shoulders and knees, and expect many steps.'),
    ('10000000-0000-4000-8000-000000000004', 'Temple of the Tooth', 'ශ්‍රී දළදා මාළිගාව', 'தலதா மாளிகை', 'temple', 7.2936, 80.6413, 'Kandy', 90, false,
      array['Sri Dalada Maligawa', 'Dalada Maligawa', 'දළදා මාළිගාව'],
      'The most sacred Buddhist temple in Sri Lanka, home of a tooth relic of the Buddha. Drums announce the daily ceremonies. Dress modestly in light colours.'),
    ('10000000-0000-4000-8000-000000000005', 'Kandy Lake', 'මහනුවර වැව', 'கண்டி ஏரி', 'nature', 7.2920, 80.6420, 'Kandy', 60, false,
      array['Bogambara Lake', 'Kiri Muhuda', 'නුවර වැව', 'බෝගම්බර වැව', 'කිරි මුහුද'],
      'A lake in the middle of Kandy, made in 1807 by the last king. The shaded path around it is an easy walk beside the Temple of the Tooth.'),
    ('10000000-0000-4000-8000-000000000006', 'Royal Botanic Gardens, Peradeniya', 'පේරාදෙණිය රාජකීය උද්භිද උද්‍යානය', 'பேராதனை தாவரவியல் பூங்கா', 'nature', 7.2710, 80.5955, 'Kandy', 120, false,
      array['Peradeniya Gardens', 'Botanical Garden', 'පේරාදෙණිය මල්වත්ත'],
      'Large gardens in a bend of the Mahaweli River, known for orchids, spices and long avenues of palms.'),
    ('10000000-0000-4000-8000-000000000007', 'Polonnaruwa Ancient City', 'පොළොන්නරුව පුරාණ නගරය', 'பொலன்னறுவை பண்டைய நகரம்', 'heritage', 7.9400, 81.0000, 'Polonnaruwa', 240, false,
      array['Polonnaruwa', 'Gal Vihara', 'පොළොන්නරුව', 'பொலன்னறுவை'],
      'The island''s capital in the 11th to 13th centuries. Palaces, temples and the rock-cut Buddhas of Gal Vihara lie far apart, so a bicycle is a good way to see them.'),
    ('10000000-0000-4000-8000-000000000008', 'Anuradhapura Sacred City', 'අනුරාධපුර පූජා නගරය', 'அனுராதபுரம் புனித நகரம்', 'heritage', 8.3500, 80.3964, 'Anuradhapura', 240, false,
      array['Anuradhapura', 'Ruwanwelisaya', 'Sri Maha Bodhi', 'අනුරාධපුරය', 'அனுராதபுரம்'],
      'The first great capital of the island, with giant stupas, ponds and the sacred Bodhi tree. It is still a place of worship, so dress modestly. The pin is at the Ruwanwelisaya stupa.'),
    ('10000000-0000-4000-8000-000000000009', 'Mihintale', 'මිහින්තලය', 'மிகிந்தலை', 'temple', 8.3508, 80.5170, 'Anuradhapura', 120, false,
      array['Mihintale Rock', 'Missaka Pawwa'],
      'A hill of shrines where, by tradition, Buddhism came to Sri Lanka in the 3rd century BC. A long stone stairway leads up to stupas and wide views.'),
    ('10000000-0000-4000-8000-000000000010', 'Pinnawala Elephant Orphanage', 'පින්නවල අලි අනාථාගාරය', 'பின்னவல யானைகள் சரணாலயம்', 'attraction', 7.3008, 80.3880, 'Kegalle', 120, false,
      array['Pinnawala', 'Pinnawela', 'පින්නවල'],
      'A home for elephants opened in 1975, where the herd goes to the river to bathe.'),
    ('10000000-0000-4000-8000-000000000011', 'Gregory Lake, Nuwara Eliya', 'නුවරඑළිය ග්‍රෙගරි වැව', 'கிரகரி ஏரி, நுவரெலியா', 'nature', 6.9570, 80.7790, 'Nuwara Eliya', 60, false,
      array['Nuwara Eliya', 'Lake Gregory', 'නුවරඑළිය', 'நுவரெலியா'],
      'A lake from British times at the edge of Nuwara Eliya, with a path and boats. It gets cool here, so bring a jacket.'),
    ('10000000-0000-4000-8000-000000000012', 'Horton Plains National Park', 'හෝර්ටන් තැන්න ජාතික උද්‍යානය', 'ஹோர்டன் சமவெளி தேசியப் பூங்கா', 'nature', 6.8020, 80.8060, 'Nuwara Eliya', 240, false,
      array['World''s End', 'Baker''s Falls', 'Horton Plains', 'මහඑළිය තැන්න', 'ලෝකාන්තය'],
      'High grassland and cloud forest at about 2,100 metres. A loop walk leads to World''s End, a sheer cliff, and to Baker''s Falls. Clouds often hide the view later in the morning.'),
    ('10000000-0000-4000-8000-000000000013', 'Adam''s Peak', 'ශ්‍රී පාදය', 'சிவனொளிபாத மலை', 'hike', 6.8096, 80.4994, 'Ratnapura', 420, false,
      array['Sri Pada', 'Samanala Kanda', 'සමනල කන්ද', 'සිරිපාදය'],
      'A sacred mountain of 2,243 metres with a footprint-shaped mark at the top, honoured by several religions. Pilgrims climb thousands of steps at night to see the sunrise, mostly from December to May.'),
    ('10000000-0000-4000-8000-000000000014', 'Nine Arch Bridge', 'ආරුක්කු නමයේ පාලම', 'ஒன்பது வளைவுப் பாலம்', 'attraction', 6.8768, 81.0610, 'Badulla', 60, false,
      array['Nine Arches Bridge', '9 Arch Bridge', 'Demodara', 'ආරුක්කු නවයේ පාලම'],
      'A curved railway bridge of stone and brick between tea fields and forest, opened in 1921. Trains still use it, so stay off the track when one is due.'),
    ('10000000-0000-4000-8000-000000000015', 'Ella Rock', 'ඇල්ල ගල', 'எல்லா பாறை', 'hike', 6.8547, 81.0519, 'Badulla', 240, false,
      array['ඇල්ල රොක්'],
      'A half-day walk along the railway and through tea fields to a cliff above Ella Gap. The path is easy to lose, so take a guide or a map.'),
    ('10000000-0000-4000-8000-000000000016', 'Little Adam''s Peak', 'පුංචි සිරිපාදය', 'சிறிய சிவனொளிபாத மலை', 'hike', 6.8655, 81.0628, 'Badulla', 90, false,
      array['Mini Adam''s Peak', 'Punchi Sri Pada'],
      'A gentle walk through tea fields to a ridge with views of Ella Rock and the valley. Good for sunrise.'),
    ('10000000-0000-4000-8000-000000000017', 'Ravana Falls', 'රාවණා ඇල්ල', 'இராவணன் நீர்வீழ்ச்சி', 'waterfall', 6.8412, 81.0548, 'Badulla', 30, false,
      array['Rawana Falls', 'Ravana Ella', 'Bambaragama'],
      'A waterfall right beside the road south of Ella, strongest after rain. The rocks are slippery and people have died here, so do not climb or swim.'),
    ('10000000-0000-4000-8000-000000000018', 'Diyaluma Falls', 'දියලුම ඇල්ල', 'தியலும நீர்வீழ்ச்சி', 'waterfall', 6.7328, 81.0317, 'Badulla', 180, true,
      array['Diyaluma'],
      'One of the highest waterfalls in the country, about 220 metres. A walk leads to pools above the drop. Keep away from the edge, and do not go in after rain.'),
    ('10000000-0000-4000-8000-000000000019', 'Lipton''s Seat', 'ලිප්ටන් සීට්', 'லிப்டன் சீட்', 'viewpoint', 6.7806, 81.0150, 'Badulla', 120, true,
      array['Lipton Seat', 'Haputale', 'Dambatenne'],
      'A lookout high above the tea estates near Haputale, named after Thomas Lipton. Come early, before the clouds.'),
    ('10000000-0000-4000-8000-000000000020', 'Sinharaja Forest (Kudawa entrance)', 'සිංහරාජ වන රක්ෂිතය', 'சிங்கராஜ வனம்', 'nature', 6.4360, 80.4197, 'Ratnapura', 240, false,
      array['Sinharaja', 'සිංහරාජය'],
      'The largest lowland rainforest left in Sri Lanka, with many birds and plants found nowhere else. Walks go with a guide. Bring protection against leeches.'),
    ('10000000-0000-4000-8000-000000000021', 'Udawalawe National Park', 'උඩවලව ජාතික උද්‍යානය', 'உடவளவை தேசியப் பூங்கா', 'nature', 6.4403, 80.8905, 'Ratnapura', 180, false,
      array['Udawalawa', 'Uda Walawe'],
      'Open grassland around a reservoir, one of the best places to see wild elephants all year. Visits are by jeep.'),
    ('10000000-0000-4000-8000-000000000022', 'Yala National Park (Palatupana entrance)', 'යාල ජාතික උද්‍යානය', 'யால தேசியப் பூங்கா', 'nature', 6.2815, 81.4125, 'Hambantota', 240, false,
      array['Ruhuna National Park', 'Yala Safari', 'Palatupana'],
      'The best-known park for leopards, with elephants, bears and many birds. Visits are by jeep. Part of the park closes for some weeks each year, so check first.'),
    ('10000000-0000-4000-8000-000000000023', 'Mirissa Beach', 'මිරිස්ස වෙරළ', 'மிரிஸ்ஸ கடற்கரை', 'beach', 5.9450, 80.4590, 'Matara', 180, false,
      array['Mirissa', 'Coconut Tree Hill'],
      'A curved beach on the south coast with cafés, surf and a palm-covered headland. Boats go out to see whales, mostly from November to April.'),
    ('10000000-0000-4000-8000-000000000024', 'Unawatuna Beach', 'උණවටුන වෙරළ', 'உனவட்டுன கடற்கரை', 'beach', 6.0098, 80.2480, 'Galle', 180, false,
      array['Unawatuna'],
      'A sheltered bay near Galle with places to eat along the sand. Swimming is easier here than on most of the coast, though the sea can be rough from May to September.'),
    ('10000000-0000-4000-8000-000000000025', 'Galle Fort', 'ගාලු කොටුව', 'காலி கோட்டை', 'heritage', 6.0266, 80.2170, 'Galle', 180, false,
      array['Galle Dutch Fort', 'Galle Lighthouse', 'Galle', 'ගාල්ල'],
      'A walled town by the sea, begun by the Portuguese and rebuilt by the Dutch. Walk the ramparts at sunset and the lanes of old houses, shops and cafés.'),
    ('10000000-0000-4000-8000-000000000026', 'Bentota Beach', 'බෙන්තොට වෙරළ', 'பெந்தோட்டை கடற்கரை', 'beach', 6.4250, 79.9950, 'Galle', 180, false,
      array['Bentota', 'Bentota River'],
      'A long sandy beach between the sea and a calm river mouth, known for water sports and boat trips on the river.'),
    ('10000000-0000-4000-8000-000000000027', 'Gangaramaya Temple', 'ගංගාරාම විහාරය', 'கங்காராமய விகாரை', 'temple', 6.9164, 79.8563, 'Colombo', 60, false,
      array['Gangarama', 'Seema Malaka', 'ගංගාරාමය'],
      'A busy Buddhist temple beside Beira Lake, with a museum of gifts from many countries. Its small sister temple stands on the water nearby.'),
    ('10000000-0000-4000-8000-000000000028', 'Arugam Bay', 'ආරුගම් බොක්ක', 'அறுகம் குடா', 'beach', 6.8400, 81.8360, 'Ampara', 240, false,
      array['Arugambay', 'Pottuvil', 'Main Point', 'ආරුගම් බේ'],
      'A relaxed village and bay on the east coast, best known for surfing from about April to October.'),
    ('10000000-0000-4000-8000-000000000029', 'Koneswaram Temple', 'කෝණේශ්වරම් කෝවිල', 'திருக்கோணேச்சரம்', 'temple', 8.5825, 81.2455, 'Trincomalee', 60, false,
      array['Trincomalee', 'Thirukoneswaram', 'Swami Rock', 'කෝනේශ්වරම් කෝවිල', 'ත්‍රිකුණාමලය', 'திருகோணமலை'],
      'A Hindu temple of Shiva on a cliff above the sea, inside Fort Frederick in Trincomalee. Leave your shoes outside and dress modestly.'),
    ('10000000-0000-4000-8000-000000000030', 'Nilaveli Beach', 'නිලාවෙලි වෙරළ', 'நிலாவெளி கடற்கரை', 'beach', 8.7000, 81.1900, 'Trincomalee', 180, false,
      array['Nilaveli', 'Pigeon Island', 'Trincomalee Beach'],
      'A wide, quiet beach north of Trincomalee, calmest from about May to September. Boats leave here for Pigeon Island.'),
    ('10000000-0000-4000-8000-000000000031', 'Jaffna Fort', 'යාපනය කොටුව', 'யாழ்ப்பாணக் கோட்டை', 'heritage', 9.6620, 80.0083, 'Jaffna', 60, false,
      array['Jaffna Dutch Fort', 'Yalpanam Kottai'],
      'A star-shaped fort beside the lagoon, begun by the Portuguese in 1618 and enlarged by the Dutch. The walls are a good place for sunset.'),
    ('10000000-0000-4000-8000-000000000032', 'Nallur Kandaswamy Kovil', 'නල්ලූර් කන්දස්වාමි කෝවිල', 'நல்லூர் கந்தசுவாமி கோவில்', 'temple', 9.6745, 80.0294, 'Jaffna', 60, false,
      array['Nallur', 'Nallur Kovil', 'Kandaswamy Temple', 'நல்லூர்'],
      'The great Hindu temple of Jaffna, dedicated to Murugan. A festival of 25 days fills the streets, usually in July and August. Men take off their shirts inside.')
) as p (id, name, name_si, name_ta, category, lat, lng, district, minutes, gem, aliases,
  description)
left join public.categories c on c.slug = p.category
on conflict (id) do nothing;
