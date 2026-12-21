# 0005: MET Norway for weather

**Status:** Accepted, implemented. Extends the budget rules of [ADR 0004](0004-geoapify-for-places-and-routes.md) to a second provider.

## Context

The app shall show the weather near a place and along a trip. Version 1 has no income, so the source must be free and must allow commercial use later, storing the answers, and showing them with a credit.

MET Norway publishes global forecasts for 9 days under CC BY 4.0, without a key. Its [terms of service](https://api.met.no/doc/TermsOfService) ask clients to say who they are and how to reach them, to send at most 4 decimals, to stay below 20 requests per second, to ask again only after an answer has expired, and to stop when refused.

Real requests on 2026-12-21 for Colombo, Nuwara Eliya and Jaffna showed about 62 hourly steps and then steps of 6 hours, with temperature, felt temperature, rain in mm, wind and humidity in all of them. The UV index covers about three days. There is no chance of rain and there are no gusts for Sri Lanka.

## Decision

1. The service asks MET Norway; the app never does. The contact address comes from `MET_NORWAY_CONTACT` and is sent in the `User-Agent`. Without it there is no weather, and everything else works.
2. **One forecast per area of 0.05 degrees**, about 5.5 km. Everybody there shares it, and MET Norway learns only the area.
3. A forecast is asked for again after 3 hours, or later if the answer says so, with `If-Modified-Since`. An older one is used for up to 12 hours while there is no newer one.
4. **Weather never breaks a screen.** A request ends after 3 seconds without a retry. Then the answer is `weather_unavailable`, or null in a list.
5. At most 10 requests per second for all instances together, counted in Redis. Two seconds can meet, so this stays within 20. After a 403 or 429 nobody asks for 10 minutes. If Redis is down, nothing is asked.
6. The words light, moderate and heavy rain follow MET Norway's own symbol, so that word and icon agree.
7. The current weather is the forecast for this hour, not a measurement.
8. Sunrise and sunset are calculated here, to about two minutes, so no second request is needed.
9. Weather is open to guests, as discovery is. The points of a list travel in the body, so that they stay out of request logs.

## Alternatives

- **Open-Meteo:** has a chance of rain, but its free plan excludes commercial use.
- **OpenWeather and similar:** need a key and mostly a payment card, and their free plans limit storing.
- **Asking from the app:** no server load, but every phone would send its own position to MET Norway, and nobody could keep the common limits.
- **An exact position instead of an area:** more accurate in the hills, but hardly ever two people with the same forecast.

## Consequences

- In the hill country, the height within one area can differ by some hundred metres, and the temperature by a few degrees. The app says that the forecast is for the area.
- The credit must be visible wherever weather is shown: "Data from MET Norway", with links to MET Norway and to the licence, and a note that the data was changed.
- **Assumption:** MET Norway's quality for Sri Lanka is good enough. Its best models cover northern Europe only.
