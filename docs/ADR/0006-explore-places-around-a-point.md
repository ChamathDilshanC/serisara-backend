# 0006: Places to explore around a point

**Status:** Accepted, implemented. Uses the provider and the budget of [ADR 0004](0004-geoapify-for-places-and-routes.md).

## Context

The app gets a tab with places to visit around a point, in eight kinds and within 5, 10, 25 or 50 km. Our own places are few so far, so Geoapify's Places API fills the gaps. Its free plan has 3,000 credits a day, and a search costs more the more places it returns.

Real requests on 2026-12-21 around Ella, Kandy, Galle, Sigiriya and Jaffna showed:

| Topic | Result |
| --- | --- |
| Order | Without a bias, places with a name come first and are spread over the whole circle. With one, 100 results within 50 km ended at 18 km |
| Temples | Without a bias, the Temple of the Tooth is missing in Kandy. The nearest first, it is there |
| Waterfalls | Not in the documented categories, but `natural.water.whitewater` has 48 with a name within 50 km of Ella |
| Hiking | No category. Peaks come closest, and there are few |
| Quality | Places without a name, statues, names such as "View point", and second entries for the same place |
| Price | Two pages of Geoapify differ. We count the higher one: 3, 4 and 6 credits for 40, 60 and 100 places |

## Decision

1. `GET /v1/explore` returns two lists: our own places, to be shown first, and those of the provider.
2. **Our own places never depend on the provider.** `provider_status` says why its list is empty: no sign-in, no credits left, or a failure.
3. Guests get only our own places, because every credit belongs to a user.
4. Four fixed distances and a centre rounded to 2 decimals (about 1 km) let neighbours share an answer for 30 days. The names in all three languages are stored with it, so one search serves every language. Distances are calculated for each request.
5. Temples are searched nearest first, all others without a bias. A search for all kinds leaves out temples of the provider, because there are thousands.
6. Left out: places without a real name, statues and other artworks, and duplicates. Two entries are one place if they are within 150 m with similar names, or within 1 km with the same name (5 km for parks, whose points can be far apart). Our own entry wins, then one that is known.
7. A place is **known** if it has an entry in Wikipedia, Wikidata or a heritage list. The app sorts by it.
8. Three new categories (attraction, nature, heritage) are added by a migration.

## Alternatives

- **One request per kind for "All":** better balanced, but up to eight times the credits.
- **Copying OpenStreetMap into our own database:** no credits, but its licence asks for sharing the combined database under the same terms.
- **Sorting on the server:** each change of the order would need a request. The whole list is on the phone already.

## Consequences

- A user has credits for about 50 new searches a day, less what routes and place search use.
- In "All", a famous temple appears only if it is one of our own places. **Add the Temple of the Tooth and the like as curated places.** Done on 2026-12-21 with the migration `20261221150100_curated_places`.
- A new place in OpenStreetMap can take 30 days to appear.
- The rules for duplicates are a compromise: two different places close together with similar names become one.
