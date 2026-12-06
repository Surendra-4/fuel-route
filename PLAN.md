# Fuel Route Planner — Build Plan

Planned 2026-12-07. Read `ASSIGNMENT.md` (the requirements) and `AGENTS.md` (the working rules) first. This file is self-contained: it holds everything needed to build, test and submit the project. Numbers marked "measured" come from trials run during planning against the real price file and the live routing server.

## 1. What we are building

A Django project with one JSON endpoint and one web page.

- `GET /api/route/?start=<place>&finish=<place>` (also `POST` with a JSON or form body) returns the driving route between two US locations, the fuel stops that minimise fuel spend for a vehicle with a 500-mile range at 10 mpg, the total fuel cost, and a GeoJSON map of the route and stops.
- `GET /map/` draws the same result on an interactive map.

Each uncached request makes exactly one call to the routing API (OSRM). A cached request makes none. A location that the local place table cannot resolve costs one extra call to a geocoder (Nominatim), so no request ever makes more than three external calls. Fuel prices come only from `data/fuel-prices-for-be-assessment.csv`.

### Terms used in this plan

| Term | Meaning |
|---|---|
| Route line | The driving path returned by OSRM, as a list of points |
| Route mile | Distance along the route line from the start, in miles. The finish is at route mile = total distance |
| Off-route distance | Straight-line miles from a station to the nearest point of the route line |
| Corridor | The band around the route line inside which a station counts as "on the route" (5 miles by default) |
| Candidate | A station inside the corridor that the optimiser may choose |
| Stop | A candidate where the plan buys fuel |
| Start zone | The first 25 route miles. The first stop must be in it whenever a candidate is |
| Start fuel | Fuel assumed on board at the start: exactly enough to reach the first stop. It is charged at the first stop's price |
| Stop penalty | A fixed $5 added to the optimiser's objective for each stop, so a stop is made only when it saves at least that much. It is never part of the reported cost |
| Core result | The part of a response that depends only on the two coordinates and the settings. It is what the cache stores |

## 2. Key decisions

| # | Decision | Choice | Reason |
|---|---|---|---|
| 1 | Django version | 6.1.4, pinned | Latest stable on PyPI on 2026-12-07; the brief requires latest stable |
| 2 | Python | 3.13, managed by `uv` | Django 6.1 needs 3.12+; the machine's default `python3` is 3.11 |
| 3 | API layer | Django REST Framework 3.18.3, JSON renderer only | Standard parsing and validation; the HTML browsable API is off because it renders a 100 KB payload slowly |
| 4 | Routing API | OSRM public server, `overview=full`, encoded polyline | Free, no key, one call returns full geometry and distance, about 1 s coast to coast |
| 5 | Station coordinates | Looked up offline by postal city name from a GeoNames-derived file committed to the repo | The price file has no coordinates; geocoding at request time would break the one-call rule; this source matched 100% of the file's US cities |
| 6 | Start/finish lookup | The same local place table first; Nominatim only when that fails | Normal requests stay at one external call; worst case is three, which the brief accepts |
| 7 | Storage | SQLite plus in-memory NumPy arrays and a KD-tree | Zero setup for a reviewer; 6,626 stations fit in memory; matching takes about 10 ms |
| 8 | "On the route" | Station within 5 miles of the route line, widened to 10 then 25 only when no plan is possible | City-level coordinates are good to a few miles: 95% of stations known to be on I-80 were located within 5 miles of the route (measured) |
| 9 | Tank at start | Empty | User decision: the total then covers every gallon burned (distance ÷ 10) |
| 10 | Optimiser | Exact minimum of fuel cost + $5 per stop | User decision: pure minimum cost gives 17–22 stops coast to coast; $5 per stop gives 7–9 for under 1% more fuel cost (measured) |
| 11 | Map | GeoJSON FeatureCollection in the response plus a Leaflet page | User decision; the page adds no routing-API calls |
| 12 | Cache | Django file-based cache keyed by resolved coordinates, 24 h | Repeat requests make no external call and survive a restart |
| 13 | Duplicate station IDs | One station per OPIS ID, price = mean of its rows | 568 IDs repeat at the same address, 487 of them with different prices; a mean does not favour stations that happen to have more rows |
| 14 | Canadian rows | Skipped (620 rows) | The brief is US-only |
| 15 | Tests | Django's test runner, HTTP always mocked | No extra dependencies; tests run offline; call counts are asserted |
| 16 | Failures upstream | No retry and no second provider; return a clear 502/504 | Keeps "one call per request" exact; the only other keyless OSRM host is the same server |

### Why OSRM, and what was rejected

- `router.project-osrm.org` is run by FOSSGIS. `routing.openstreetmap.de/routed-car` is the same server and returns byte-identical results, so it is not a fallback.
- Terms: reasonable non-commercial use, at most 1 request per second, send a User-Agent that names the application, credit OpenStreetMap and OSRM. No uptime guarantee.
- Rejected: OpenRouteService (free key, 2,000 routes a day, 6,000 km cap; every reviewer would need a key), Geoapify and Mapbox (keys), GraphHopper and Stadia (free plans are non-commercial and keyed), HERE (card required), MapQuest (free tier ends 2027-01-01).

## 3. Facts to rely on (measured during planning)

### 3.1 The price file

- Path `data/fuel-prices-for-be-assessment.csv`. UTF-8, no BOM, CRLF line endings, a header and 8,151 rows, always 7 fields: `OPIS Truckstop ID, Truckstop Name, Address, City, State, Rack ID, Retail Price`. IDs and rack IDs are integers; every price parses as a float.
- There are no coordinates. Addresses are highway descriptions such as `I-44, EXIT 283 & US-69`; only 8 US rows look like street addresses.
- `State` has 57 values: the 48 contiguous states (no AK, HI or DC) and 9 Canadian provinces (AB, BC, MB, NB, NS, ON, QC, SK, YT; 620 rows).
- US rows: 7,531. Distinct OPIS IDs among them: 6,626. 568 IDs appear on more than one row (up to 6). Within one ID the address, city, state and rack never differ; the name differs for 226 (`PILOT TRAVEL CENTER #1243` / `PILOT #1243`) and the price for 487 (median spread $0.10, largest $0.90). 26 rows are exact duplicates.
- `City` has trailing spaces on 1,256 rows, `Address` on 97. One name contains mojibake: `Stuckeyâ€™s`.
- US prices run from 2.687 to 6.399 $/gal, mean 3.432. Longest name 45 characters, address 53, city 25.
- After normalisation (section 7.1) the US rows hold 3,808 distinct (city, state) pairs. All 3,808 exist in the GeoNames postal file.
- Coverage is thin in places. California has 8 stations, all in the far south-east (Coachella, Thermal, Westmorland, Brawley, El Centro ×2, Calexico, Jacumba). San Francisco → Los Angeles has no station within 50 miles of the route.
- Check values: OPIS ID 105 has six rows (3.269, 3.339, 3.429, 3.289, 3.399, 3.299), mean 3.3373333. OPIS ID 7 has one row at 3.00733333 in Big Cabin, OK, near (36.534, −95.225).

### 3.2 GeoNames postal file (source of all coordinates)

- URL `https://download.geonames.org/export/zip/US.zip` (634 KB). Member `US.txt`: UTF-8, tab-separated, no header, 41,490 rows. Fields by index: 0 country, 1 postal code, 2 place name, 3 state name, 4 state code, 5 county, 6 county code, 7–8 unused, 9 latitude, 10 longitude, 11 accuracy.
- State codes present: the 50 states, DC, a blank code (511 military rows) and `MH`. Keep only the 50 states and DC.
- Licence: Creative Commons Attribution 4.0. Credit GeoNames with a link to `www.geonames.org`.
- Grouping rows by (normalised place name, state code) gives about 29,540 places. A place's coordinates are the mean latitude and longitude of its rows.
- Postal city names are unique within a state, which is why this source is used instead of the Census place list (93.9% match, with same-name clashes).

### 3.3 OSRM

- Request: `GET https://router.project-osrm.org/route/v1/driving/{lon1},{lat1};{lon2},{lat2}?overview=full&geometries=polyline&steps=false&alternatives=false`. Longitude comes first.
- Success: HTTP 200, `{"code": "Ok", "routes": [{"geometry": "<encoded polyline, precision 5>", "distance": <metres>, "duration": <seconds>, ...}], "waypoints": [{"location": [lon, lat], "distance": <metres from the input to the snapped road point>, ...}, ...]}`.
- No route: HTTP 400, `{"code": "NoRoute", "message": "Impossible route between points"}`. Bad coordinates: HTTP 400, `{"code": "InvalidValue", ...}`.
- A point far from any road is snapped silently and still returns 200, so `waypoints[i].distance` must be checked.
- New York → Los Angeles: 34,837 points, 121 KB (83 KB with gzip), 0.9–1.1 s. `overview=simplified` returns 53 points and is miles off the road: never use it. `geometries=geojson` is 810 KB: never use it.

### 3.4 Nominatim (fallback geocoder only)

- Request: `GET https://nominatim.openstreetmap.org/search` with exactly these four query parameters: `q=<the location text>`, `format=jsonv2`, `limit=1`, `countrycodes=us`.
- Response: HTTP 200 and a JSON list. Each item has `lat` and `lon` as strings and a `display_name`. An empty list means not found. Only the first item is used. Because of `countrycodes=us` every result is in the USA, so no country field is checked.
- Policy: at most 1 request per second, a User-Agent that identifies the application (library defaults are refused), results must be cached, no bulk use.

### 3.5 Leaflet and map tiles

- Leaflet 1.9.4 from jsDelivr:
  - `https://cdn.jsdelivr.net/npm/leaflet@1.9.4/dist/leaflet.css`, `integrity="sha256-p4NxAoJBhIIN+hmNHrzRCf9tD/miZyoHS5obTRR9BMY="`
  - `https://cdn.jsdelivr.net/npm/leaflet@1.9.4/dist/leaflet.js`, `integrity="sha256-20nQCchB9co0qIjJZRGuk2/Z9VM+kNiyxNV1lvTlZBo="`
  - both with `crossorigin="anonymous"`.
- Tiles: `https://tile.openstreetmap.org/{z}/{x}/{y}.png`, attribution `© OpenStreetMap contributors` linking to `https://www.openstreetmap.org/copyright`. The tile servers need a Referer header, and Django's default `Referrer-Policy: same-origin` suppresses it, so settings must set `SECURE_REFERRER_POLICY = "strict-origin-when-cross-origin"`.

### 3.6 Versions (resolved together on Python 3.13 on 2026-12-07)

`django==6.1.4`, `djangorestframework==3.18.3`, `numpy==2.5.5`, `scipy==1.18.1`, `requests==2.34.2`. Django 6.1 supports Python 3.12–3.15 and needs SQLite 3.37+.

## 4. How a request is processed

1. Validate `start` and `finish`: present, not blank, at most 200 characters. The serializer in the view does this (step M4.2). Everything from here on happens inside `plan_trip` (section 7.6), which first makes sure the station data is loaded (`get_station_index()`); if the table is empty, it answers 503 `DATA_NOT_LOADED` before any lookup or external call.
2. Resolve `start`, then `finish`, to a latitude and longitude (section 7.2). Local lookups cost no external call. A Nominatim lookup costs one call and is cached for 30 days. If the two points are less than 0.1 mile apart (haversine), answer 422 `SAME_LOCATION` here, before the cache and before OSRM.
3. Build the cache key from the two coordinate pairs rounded to 4 decimals plus a settings fingerprint. On a hit, skip to step 9.
4. Call OSRM once. Read distance, duration, the encoded polyline and the snap distances. If OSRM's distance is under 0.1 mile, answer 422 `SAME_LOCATION`.
5. Decode the polyline with NumPy, compute cumulative miles along it, scale them so the last value equals OSRM's distance, and resample to evenly spaced points (section 7.3).
6. Build a KD-tree over the sample points and find each station's nearest sample. That gives the station's distance from the route and its route mile.
7. For corridor widths 5, 10, 25 miles in turn: keep stations within the width, keep the cheapest per location, run the optimiser (section 7.5). Stop at the first width that yields a plan.
8. Build the core result (route summary, fuel plan, GeoJSON map, plan warnings) and store it in the cache for 24 hours. A result with `feasible: false` is cached like any other. Errors are never cached.
9. Add the request-specific fields (`start`, `finish`, `map_url`, `meta`, resolver warnings) and respond. `GZipMiddleware` compresses the body.

Measured local work for steps 5–8: 8–38 ms. The OSRM call takes 0.5–1.1 s and dominates an uncached request.

## 5. Data model

Two models in `planner/models.py`. Use Django's default `BigAutoField` primary key.

**`Place`**: a US postal place name with coordinates. Used to locate stations and to resolve typed locations.

| Field | Type | Notes |
|---|---|---|
| `key` | `CharField(max_length=64)` | `normalize_place(name)`; indexed |
| `name` | `CharField(max_length=64)` | Display spelling, e.g. `Saint Louis` |
| `state` | `CharField(max_length=2)` | USPS code |
| `latitude`, `longitude` | `FloatField` | Mean of the place's postal rows |
| `zip_count` | `PositiveSmallIntegerField` | Number of postal rows; ranks same-name places when no state is given |

`key` has `db_index=True`. `Meta.constraints` holds `UniqueConstraint(fields=["key", "state"], name="unique_place_key_state")`. `__str__` returns `"{name}, {state}"`.

**`FuelStation`**: one row per OPIS ID from the US rows of the price file.

| Field | Type | Notes |
|---|---|---|
| `opis_id` | `PositiveIntegerField(unique=True)` | From `OPIS Truckstop ID` |
| `name` | `CharField(max_length=100)` | First row's name, cleaned |
| `address` | `CharField(max_length=120)` | |
| `city` | `CharField(max_length=64)` | Stripped |
| `state` | `CharField(max_length=2, db_index=True)` | |
| `rack_id` | `PositiveIntegerField` | |
| `price` | `FloatField` | USD per gallon; mean of the ID's rows, not rounded |
| `price_rows` | `PositiveSmallIntegerField` | How many rows were averaged |
| `latitude`, `longitude` | `FloatField` | Copied from the matching `Place` |

`FuelStation.__str__` returns `"{name} ({city}, {state})"`.

Register both in `planner/admin.py`. `Place`: `list_display = ("name", "state", "latitude", "longitude", "zip_count")`, `search_fields = ("name", "key")`. `FuelStation`: `list_display = ("opis_id", "name", "city", "state", "price", "price_rows")`, `search_fields = ("name", "city", "address")`. Both: `list_filter = ("state",)`.

At request time the stations are not read from the database. `planner/services/stations.py` loads them once per process into a `StationIndex` (section 7.4).

## 6. API contract

### 6.1 Request

`GET /api/route/?start=<text>&finish=<text>`, or `POST /api/route/` with `{"start": "...", "finish": "..."}` as JSON or form data. No authentication.

Each location may be:

- `City, ST` or `City, State name`: `Chicago, IL`, `St. Louis, Missouri`. Resolved locally.
- `City ST` without a comma: `Dallas TX`. Resolved locally.
- A city name alone: `Portland`. Resolved locally to the same-named place with the most postal codes, and a warning names the choice.
- `lat,lon` in decimal degrees: `41.85,-87.68`.
- Anything else (street address, landmark): resolved by Nominatim when `GEOCODER_FALLBACK_ENABLED` is on.

### 6.2 Success response (HTTP 200)

Values below are from the planning trial for Chicago, IL → Dallas, TX (the route line is cut to two points here); treat them as illustrative. Station 70108 has two rows in the price file, 3.199 and 3.099, hence 3.149.

```json
{
  "start":  {"query": "Chicago, IL", "name": "Chicago, IL", "lat": 41.8542, "lon": -87.676, "resolved_by": "local"},
  "finish": {"query": "Dallas, TX",  "name": "Dallas, TX",  "lat": 32.7886, "lon": -96.7872, "resolved_by": "local"},
  "route": {"distance_miles": 966.9, "duration_hours": 17.0},
  "fuel_plan": {
    "feasible": true,
    "reason": null,
    "stop_count": 2,
    "total_gallons": 96.69,
    "total_fuel_cost": 297.18,
    "start_fuel": {"gallons": 2.13, "cost": 6.71},
    "stops": [
      {
        "stop": 1,
        "opis_id": 70108,
        "name": "RICKY ROCKETS FUEL CENTER",
        "address": "SR-50 & SR-83",
        "city": "Midlothian",
        "state": "IL",
        "lat": 41.6253,
        "lon": -87.7175,
        "route_mile": 21.3,
        "off_route_miles": 2.6,
        "price_per_gallon": 3.149,
        "gallons": 45.93,
        "cost": 144.63,
        "fuel_on_arrival_gallons": 0.0,
        "fuel_after_gallons": 45.93
      },
      {
        "stop": 2,
        "opis_id": 64617,
        "name": "SHELL",
        "address": "I-55, EXIT 48",
        "city": "Osceola",
        "state": "AR",
        "lat": 35.705,
        "lon": -89.9695,
        "route_mile": 480.5,
        "off_route_miles": 3.3,
        "price_per_gallon": 2.999,
        "gallons": 48.63,
        "cost": 145.84,
        "fuel_on_arrival_gallons": 0.0,
        "fuel_after_gallons": 48.63
      }
    ],
    "assumptions": {
      "max_range_miles": 500,
      "miles_per_gallon": 10,
      "tank_gallons": 50,
      "start_tank": "empty",
      "stop_penalty_usd": 5.0,
      "corridor_miles": 5
    }
  },
  "map": {
    "type": "FeatureCollection",
    "features": [
      {"type": "Feature", "properties": {"kind": "route", "distance_miles": 966.9, "duration_hours": 17.0},
       "geometry": {"type": "LineString", "coordinates": [[-87.676, 41.8542], [-87.6761, 41.8471]]}},
      {"type": "Feature", "properties": {"kind": "start"},  "geometry": {"type": "Point", "coordinates": [-87.676, 41.8542]}},
      {"type": "Feature", "properties": {"kind": "finish"}, "geometry": {"type": "Point", "coordinates": [-96.7872, 32.7886]}},
      {"type": "Feature", "properties": {"kind": "fuel_stop", "stop": 1, "name": "RICKY ROCKETS FUEL CENTER", "address": "SR-50 & SR-83", "city": "Midlothian", "state": "IL", "price_per_gallon": 3.149, "gallons": 45.93, "cost": 144.63},
       "geometry": {"type": "Point", "coordinates": [-87.7175, 41.6253]}},
      {"type": "Feature", "properties": {"kind": "fuel_stop", "stop": 2, "name": "SHELL", "address": "I-55, EXIT 48", "city": "Osceola", "state": "AR", "price_per_gallon": 2.999, "gallons": 48.63, "cost": 145.84},
       "geometry": {"type": "Point", "coordinates": [-89.9695, 35.705]}}
    ]
  },
  "map_url": "http://127.0.0.1:8000/map/?start=Chicago%2C+IL&finish=Dallas%2C+TX",
  "warnings": [],
  "meta": {
    "routing_api_calls": 1,
    "geocoding_api_calls": 0,
    "cache": "miss",
    "elapsed_ms": 742,
    "attribution": "Route data © OpenStreetMap contributors (ODbL); routing by Project OSRM; place coordinates © GeoNames (CC BY 4.0)."
  }
}
```

Field rules:

- Keys appear in the order shown.
- `start` and `finish`: `query` is the text as received (the serializer has trimmed it). `name`, `lat`, `lon` and `resolved_by` come from the resolver (section 7.2). `resolved_by` is `"local"`, `"coordinates"` or `"geocoder"`.
- `route.distance_miles` is OSRM's distance in metres ÷ 1609.344. `route.duration_hours` is OSRM's duration in seconds ÷ 3600, which is OSRM's estimate for a car.
- `total_gallons` is the unrounded distance in miles ÷ mpg. `start_fuel.gallons` plus the sum of `stops[].gallons` equals `total_gallons` (within rounding).
- Each `cost` is unrounded gallons × the unrounded price, then rounded. `total_fuel_cost` is `start_fuel.cost` plus the sum of `stops[].cost`, added from the rounded figures and rounded once more to 2 decimals, so the figures a reader sees add up exactly.
- `start_fuel` is the fuel assumed on board to reach stop 1, charged at stop 1's price (section 7.5). A feasible plan always has it as an object; when stop 1 is at route mile 0 it is `{"gallons": 0.0, "cost": 0.0}`.
- `stops` are in route order and `stop` counts from 1. `opis_id`, `name`, `address`, `city`, `state`, `lat`, `lon` and `price_per_gallon` are the station's stored values. `fuel_on_arrival_gallons` and `fuel_after_gallons` are the tank level just before and just after buying. `stop_count` is the length of `stops`.
- `assumptions` repeats the settings in use; a number may appear as `500.0` instead of `500`. `tank_gallons` is range ÷ mpg. `corridor_miles` is the corridor width the plan used, or the widest width tried when no plan was found.
- `map.features` order: route line, start, finish, then fuel stops in order. All GeoJSON coordinates are `[lon, lat]`, rounded to 5 decimals. The route line is the resampled line of section 7.3 (about 2,000–6,700 points). A fuel-stop feature carries `kind`, `stop`, `name`, `address`, `city`, `state`, `price_per_gallon`, `gallons` and `cost`, with the same values as the matching entry of `stops`. The start and finish points are the resolved input coordinates, not OSRM's snapped ones.
- `map_url` is the absolute URL of the map page with the two `query` texts as its `start` and `finish` parameters.
- `warnings` is a list of `{"code": "...", "message": "..."}`: resolver warnings first (start, then finish), then plan warnings. The table below gives every code.
- `meta.cache` is `"hit"` or `"miss"`. `routing_api_calls` is 1 on a miss and 0 on a hit. `geocoding_api_calls` is the number of Nominatim calls this request made (0, 1 or 2). `elapsed_ms` is the whole number of milliseconds spent inside `plan_trip`. `attribution` is exactly the string shown.
- Rounding happens only when building the response: money and gallons to 2 decimals, `price_per_gallon` to 3, miles to 1, hours to 1, coordinates to 5. Clamp tiny negatives to `0.0` before rounding.

| Warning code | Added when | Message (fill in the braces) |
|---|---|---|
| `STATE_GUESSED` | A city was typed without a state (section 7.2) | `{field}: no state given for "{text}"; used {name}` |
| `CORRIDOR_WIDENED` | A plan was found, but only at a corridor wider than the first | `No fuel plan was possible with stations within {first} miles of the route, so stations up to {used} miles away were used.` |
| `START_FUEL_ASSUMED` | A plan was found and its first stop is beyond the start zone | `The price list has no station within {zone} miles of the start. The plan assumes the vehicle sets off with {gallons} gallons, enough to reach the first listed station, and charges that fuel at that station's price.` |
| `NO_FUEL_PLAN` | `feasible` is false | For `no_stations`: `The price list has no station within {widest} miles of this route, so no fuel plan can be made.` For `first_station_out_of_range`: `The first listed station is {miles} miles from the start, beyond the vehicle's {range}-mile range.` For `gap_exceeds_range`: `The route has a stretch of more than {range} miles with no listed station, so no fuel plan can be made.` |

In messages, write corridor widths, the zone and the range with the `g` format (5, not 5.0) and gallons and other distances with one decimal. When no plan is found, `CORRIDOR_WIDENED` is not added.

When no fuel plan is possible the response is still HTTP 200 with the route and map:

```json
"fuel_plan": {"feasible": false, "reason": "no_stations", "stop_count": 0, "total_gallons": 38.1,
              "total_fuel_cost": null, "start_fuel": null, "stops": [], "assumptions": {"...": "..."}}
```

`reason` is `no_stations` (none within 25 miles of the route), `first_station_out_of_range` (the first is more than 500 miles from the start) or `gap_exceeds_range` (a stretch longer than 500 miles has none). A `NO_FUEL_PLAN` warning carries the explanation. The `map` then holds only the route line, the start and the finish.

### 6.3 Errors

Body: `{"error": {"code": "...", "message": "...", "field": "start"}}`. The `field` key is present only for the rows marked "the input" below, and holds `"start"` or `"finish"`. `message` is one plain sentence a person can act on; its wording is free except where this plan gives it.

| HTTP | `code` | `field` | When |
|---|---|---|---|
| 400 | `MISSING_PARAMETER` | the input | `start` or `finish` absent or blank |
| 400 | `INVALID_PARAMETER` | the input | Longer than 200 characters, or a list or object instead of text (a bare number is accepted and read as text) |
| 400 | `PARSE_ERROR` | — | Malformed JSON body (raised by DRF) |
| 405 | `METHOD_NOT_ALLOWED` | — | Any method other than GET, POST, OPTIONS or HEAD (raised by DRF) |
| 415 | `UNSUPPORTED_MEDIA_TYPE` | — | POST body that is not JSON, a URL-encoded form or a multipart form (raised by DRF) |
| 422 | `INVALID_COORDINATES` | the input | Latitude outside ±90 or longitude outside ±180 |
| 422 | `LOCATION_NOT_FOUND` | the input | Not resolvable locally or by the geocoder |
| 422 | `OUTSIDE_USA` | the input | Coordinates outside the US boxes in section 7.2 |
| 422 | `SAME_LOCATION` | — | Start and finish less than 0.1 mile apart, or a route shorter than 0.1 mile |
| 422 | `NO_ROUTE` | — | OSRM answered `NoRoute` |
| 422 | `NOT_NEAR_ROAD` | the input | OSRM moved that point more than 25 km to reach a road |
| 502 | `ROUTING_UNAVAILABLE` | — | OSRM: connection error, HTTP 429 or 5xx, or an unexpected or undecodable answer |
| 502 | `GEOCODER_UNAVAILABLE` | the input | Nominatim: connection error, a status other than 200, or an unexpected answer |
| 503 | `DATA_NOT_LOADED` | — | The station table is empty; the message names the two load commands |
| 504 | `ROUTING_TIMEOUT` | — | OSRM did not answer in time |
| 504 | `GEOCODER_TIMEOUT` | the input | Nominatim did not answer in time |

When both inputs are bad, the error is about `start`. URLs other than `/api/route/`, `/map/`, `/` and `/admin/` get Django's default 404 page, and an unexpected exception gets Django's default 500 response.

### 6.4 Map page

`GET /map/` returns an HTML page; `GET /` redirects to it. Optional `start` and `finish` query parameters prefill the form and trigger a fetch of `/api/route/` on load. Details in step M4.3.

## 7. Fuel model and algorithms

Units everywhere: miles, US gallons, US dollars. `EARTH_RADIUS_MILES = 3958.7613`. `METERS_PER_MILE = 1609.344`. Internal coordinate order is (lat, lon); GeoJSON and OSRM URLs use (lon, lat).

### 7.1 Place-name normalisation (`planner/services/textnorm.py`)

One function is used for the GeoNames names, the price file's cities and typed input. Reference code, tested during planning:

```python
import re

_ABBREV = {"saint": "st", "sainte": "ste", "mount": "mt", "fort": "ft", "township": "twp",
           "heights": "hts", "junction": "jct", "springs": "spgs", "spring": "spg"}
_PREFIX = re.compile(r"^(mc|mac|de|la|le|el|du) (?=\w)")


def normalize_place(name: str) -> str:
    s = name.lower().strip().replace("&", " and ")
    s = re.sub(r"[.'’`]", "", s)
    s = re.sub(r"[-/]", " ", s)
    s = re.sub(r"\s+", " ", s).strip()
    s = " ".join(_ABBREV.get(t, t) for t in s.split())
    return _PREFIX.sub(lambda m: m.group(1), s)
```

Expected results: `Mc Calla` and `McCalla` → `mccalla`; `St. Louis` and `Saint Louis` → `st louis`; `Fort Worth` → `ft worth`; `Winston-Salem` → `winston salem`; `Coeur d'Alene` → `coeur dalene`; `  Big Cabin   ` → `big cabin`; `De Forest` and `DeForest` → `deforest`; `La Salle` → `lasalle`; `Mount Vernon` and `Mt. Vernon` → `mt vernon`; `Hot Springs` → `hot spgs`; `Los Angeles` → `los angeles`; `El Paso` → `elpaso`; `Sault Ste. Marie` and `Sault Sainte Marie` → `sault ste marie`.

The same module holds `US_STATES`, a dict of code → name for the 50 states and DC (`"DC": "District of Columbia"`), and `state_code(text) -> str | None`. `state_code` removes periods, trims, collapses runs of spaces and ignores case; it returns the code when what is left is a two-letter code in `US_STATES` or a full state name, and `None` otherwise. So `TX`, `tx`, `Texas` and ` texas ` give `TX`; `D.C.` gives `DC`; `New  York` gives `NY`; `ZZ`, `ON` and an empty string give `None`.

### 7.2 Resolving a typed location (`planner/services/geocoding.py`)

`resolve_location(text: str, field: str) -> ResolvedLocation`. `field` is `"start"` or `"finish"`, and every `PlannerError` raised here carries it. `ResolvedLocation` is a dataclass with `query` (the text as given), `name`, `lat`, `lon`, `resolved_by`, `api_calls` (0 or 1) and `warnings` (a list of `{"code", "message"}` dicts, usually empty).

First set `text = " ".join(text.split())`. Then try the following in order and return on the first success:

1. **Coordinates.** Pattern `^(-?\d{1,3}(?:\.\d+)?)\s*[, ]\s*(-?\d{1,3}(?:\.\d+)?)$`, read as latitude then longitude. Latitude outside ±90 or longitude outside ±180 → `INVALID_COORDINATES`. Otherwise apply the US check below. Name is `"{lat:.5f}, {lon:.5f}"`, `resolved_by="coordinates"`, `api_calls=0`.
2. **Local place.** Let `t` be `text` with one trailing country removed, using the pattern `,\s*(USA|US|United States)\.?$` and ignoring case. Then:
   - If `t` contains a comma: the city is the part before the last comma and the region the part after. If `state_code(region)` gives a code, look up `Place.objects.filter(key=normalize_place(city), state=code).first()`. Whether or not that finds a place, a text with a comma never takes the whole-text lookup below.
   - If `t` has no comma and at least two words, and `state_code(last word)` gives a code: look up the place whose key is `normalize_place(the words before the last)` in that state.
   - If `t` has no comma and nothing has been found yet: `Place.objects.filter(key=normalize_place(t)).order_by("-zip_count", "state").first()`. On success add a `STATE_GUESSED` warning (wording in section 6.2), for example `start: no state given for "Portland"; used Portland, OR`.
   - A place found by any of these gives the name `"{place.name}, {place.state}"`, `resolved_by="local"` and `api_calls=0`. It needs no US check.
3. **Geocoder**, only when `GEOCODER_FALLBACK_ENABLED` is true. The cache key is `"geo:" + hashlib.sha1(text.lower().encode("utf-8")).hexdigest()` and entries live for `GEOCODE_CACHE_SECONDS`.
   - A cached place: use it; `api_calls=0`.
   - A cached "not found": raise `LOCATION_NOT_FOUND` without calling.
   - Nothing cached: call Nominatim (section 3.4, with `q=text`) through `_http_get`; `api_calls=1`. An empty list: cache "not found" and raise `LOCATION_NOT_FOUND`. Otherwise take the first item: `lat = float(item["lat"])`, `lon = float(item["lon"])`, `name = item["display_name"][:120]`, and cache those three values.
   - A timeout or any other failure raises the geocoder error of section 7.7 and caches nothing.
   - Apply the US check to the place, cached or fresh. `resolved_by="geocoder"`.
4. Nothing worked → `LOCATION_NOT_FOUND` with the message `Could not find "<text>" in the USA. Try "City, ST" or "lat,lon".`

**US check** for coordinates and geocoder results: the point must fall in one of these boxes, else `OUTSIDE_USA`.

| Region | Latitude | Longitude |
|---|---|---|
| Contiguous states | 24.3 to 49.5 | −125.0 to −66.9 |
| Alaska | 51.0 to 71.6 | −180.0 to −129.9 |
| Hawaii | 18.8 to 22.4 | −160.6 to −154.7 |

This is a box test, so some border areas of Canada and Mexico pass. That is a documented limitation.

### 7.3 Route geometry (`planner/services/geometry.py`; no Django imports)

**Decode.** Reference code, tested against a plain-Python decoder on a 34,837-point route (identical output, 5 ms instead of 60 ms):

```python
import numpy as np


def decode_polyline(encoded: str, precision: int = 5) -> np.ndarray:
    """Return an (N, 2) array of [lat, lon]."""
    if not encoded:
        return np.empty((0, 2))
    b = np.frombuffer(encoded.encode("ascii"), dtype=np.uint8).astype(np.int64) - 63
    ends = np.flatnonzero(b < 0x20)
    starts = np.empty_like(ends)
    starts[0] = 0
    starts[1:] = ends[:-1] + 1
    pos = np.arange(b.size) - np.repeat(starts, ends - starts + 1)
    vals = np.add.reduceat((b & 0x1F) << (5 * pos), starts)
    vals = np.where(vals & 1, ~(vals >> 1), vals >> 1)
    return vals.reshape(-1, 2).cumsum(axis=0) / 10 ** precision
```

Test vector (the string contains one backtick):

```
_p~iF~ps|U_ulLnnqC_mqNvxq`@   ->   [[38.5, -120.2], [40.7, -120.95], [43.252, -126.453]]
```

A string that is not a valid encoded polyline makes `decode_polyline` raise `ValueError` or `IndexError`. It validates nothing else; the caller handles those two exceptions (section 7.6).

**Cumulative miles.** `path_miles(points) -> ndarray (N,)`: `points` is an (N, 2) array of [lat, lon] in degrees, as `decode_polyline` returns it. The result is the haversine distance between consecutive points, using `EARTH_RADIUS_MILES`, as a cumulative sum starting at 0. It does no scaling.

**Resample.** `resample(points, total_miles) -> (sample_lat, sample_lon, sample_miles)`, three arrays of equal length. `total_miles` is OSRM's distance (`metres / 1609.344`). It raises `ValueError` for fewer than 2 points, for `total_miles <= 0`, or when the path has zero length.

```
cum     = path_miles(points)
cum     = cum * (total_miles / cum[-1])      # the line's length now equals OSRM's distance
step    = min(0.5, max(0.05, total_miles / 2000))
targets = append(arange(0, total_miles, step), total_miles)
lat     = interp(targets, cum, points[:, 0])
lon     = interp(targets, cum, points[:, 1])
return lat, lon, targets
```

`sample_miles[i]` is the route mile of sample `i`. The samples serve both the matching and the output line.

**Sphere helpers.** `to_unit_xyz(lat_deg, lon_deg)` takes two arrays in degrees and returns an (N, 3) array of unit vectors `(cos lat·cos lon, cos lat·sin lon, sin lat)`. `chord(miles) = 2·sin(miles / (2·R))`. `miles_from_chord(c) = 2·R·arcsin(c / 2)`. `R` is `EARTH_RADIUS_MILES`.

### 7.4 Stations near the route (`planner/services/stations.py`)

- `StationIndex`: a dataclass of parallel arrays `opis_id` (int64), `lat`, `lon`, `price` (float64) and `xyz` (N×3, from `to_unit_xyz`), plus `info`, a list of `(name, address, city, state)` tuples, all in the same row order. `get_station_index()` builds it from `FuelStation.objects.values_list(...)` ordered by `opis_id` and is wrapped in `functools.lru_cache(maxsize=1)`. `reset_station_index()` clears that cache. An empty table raises `PlannerError(503, "DATA_NOT_LOADED", ...)`. The index lives as long as the process, so a running server must be restarted after `load_stations` is run again.
- `match_stations(index, sample_lat, sample_lon, sample_miles, max_off_route_miles)`:

  ```
  tree    = cKDTree(to_unit_xyz(sample_lat, sample_lon))
  dist, j = tree.query(index.xyz, k=1, distance_upper_bound=chord(max_off_route_miles))
  hit     = isfinite(dist)
  return flatnonzero(hit), sample_miles[j[hit]], miles_from_chord(dist[hit])
  ```

  It returns three arrays of equal length: the `StationIndex` row numbers of the stations within `max_off_route_miles` of the line, their route miles, and their off-route distances in miles. Call it once per request, with the largest corridor width (25).
- `build_candidates(index, station_idx, route_mile, off_route, width) -> list[Candidate]`: keep entries with `off_route <= width`; group by exact `(lat, lon)` (stations in one city share coordinates) and keep the lowest `(price, opis_id)` per group; sort by `(route_mile, price, opis_id)`. `Candidate` is a small dataclass: `station` (row number in the `StationIndex` arrays), `route_mile`, `off_route_miles`, `price`. This loses nothing, because a dearer station at the same point is never useful. The optimiser receives `pos = [c.route_mile ...]` and `price = [c.price ...]`.

### 7.5 Fuel model and optimiser (`planner/services/optimizer.py`; no Django imports)

**Model.**

- Tank capacity is `range_miles / mpg` = 50 gallons. The vehicle burns `miles / mpg` gallons.
- The tank is empty at the start. The vehicle carries only the fuel needed to reach its first stop (the start fuel), arrives there with zero, and that fuel is charged at the first stop's price. So the trip pays for exactly `total_miles / mpg` gallons.
- The first stop must lie within `zone_limit = min(max(START_ZONE_MILES, mile of the first candidate), range_miles)`. With stations inside the 25-mile start zone the first stop is one of them. With none, it is the first station on the route and a `START_FUEL_ASSUMED` warning is added.
- At any stop the vehicle may buy any amount. The tank never goes below zero and never above capacity.
- Objective: minimise fuel cost (including the start fuel) plus `STOP_PENALTY_USD` for each stop. The reported `total_fuel_cost` excludes the penalty.

The optimiser works in miles of fuel: positions in route miles, price per mile = price per gallon ÷ mpg.

**Step 1: choose the stops.** A dynamic programme over two tables: `E[v]`, the best cost to arrive at `v` with an empty tank, and `F[u]`, the best cost to leave `u` with a full tank. It rests on a known property of the problem: between consecutive stops, if the next stop is cheaper you arrive there empty, otherwise you leave full. Reference code, tested during planning against brute force (every subset of stations, each priced by linear programming) on 1,200 random cases with co-located stations, price ties, several ranges, penalties and zone sizes: 0 mismatches. It runs in 1–6 ms for 180–360 candidates.

```python
INF = float("inf")
EPS = 1e-9


def choose_stops(pos, price, total_miles, range_miles, mpg, stop_penalty, zone_limit):
    """Exact minimiser of fuel cost + stop_penalty * (number of stops).

    pos: route miles, ascending. price: $/gal. Returns (objective, [stop indices, ascending]) or (INF, []).
    """
    n = len(pos)
    c = [p / mpg for p in price]
    E = [INF] * n
    E_from = [None] * n
    F = [INF] * n
    F_from = [None] * n
    for v in range(n):
        if pos[v] <= zone_limit + EPS:
            E[v] = pos[v] * c[v]          # start fuel, charged at v's price
            E_from[v] = "START"
    best = INF
    best_from = None
    lo = 0
    for u in range(n):
        while pos[u] - pos[lo] > range_miles + EPS:
            lo += 1
        f = E[u] + range_miles * c[u]
        f_from = "E"
        preds = []                        # earlier stations, not dearer than u, within one tank of u
        for w in range(lo, u):
            if c[w] <= c[u] and F[w] < INF:
                preds.append(w)
                val = F[w] + (pos[u] - pos[w]) * c[u]
                if val < f:
                    f = val
                    f_from = w
        if f < INF:
            F[u] = f + stop_penalty
            F_from[u] = f_from
        if E[u] == INF and not preds:
            continue                      # u cannot be reached
        ptr = 0
        pm = INF
        pm_w = None
        for v in range(u + 1, n):         # arrive empty at a cheaper station v
            d = pos[v] - pos[u]
            if d > range_miles + EPS:
                break
            if c[v] < c[u]:
                limit = pos[v] - range_miles
                while ptr < len(preds) and pos[preds[ptr]] <= limit + EPS:
                    w = preds[ptr]
                    a = F[w] - (pos[w] + range_miles) * c[u]
                    if a < pm:
                        pm = a
                        pm_w = w
                    ptr += 1
                cand = E[u] + d * c[u]
                cand_from = (u, "E")
                t = pm + pos[v] * c[u]
                if t < cand:
                    cand = t
                    cand_from = (u, pm_w)
                cand += stop_penalty
                if cand < E[v]:
                    E[v] = cand
                    E_from[v] = cand_from
        d_end = total_miles - pos[u]      # finish from u
        if d_end <= range_miles + EPS:
            cand = E[u] + d_end * c[u]
            cand_from = (u, "E")
            for w in preds:
                val = F[w] + max(0.0, total_miles - pos[w] - range_miles) * c[u]
                if val < cand:
                    cand = val
                    cand_from = (u, w)
            cand += stop_penalty
            if cand < best:
                best = cand
                best_from = cand_from
    if best_from is None:
        return INF, []
    stops = []
    s, mode = best_from
    while True:
        stops.append(s)
        if mode == "E":
            prev = E_from[s]
            if prev == "START":
                break
            s, mode = prev
        else:
            s = mode
            mode = F_from[s]
    stops.reverse()
    return best, stops
```

**Step 2: amounts at the chosen stops.** Run on the chosen stops only. The rule is the classic one: at each stop, if a cheaper stop is within range buy just enough to reach it, otherwise fill up (or buy just enough to finish).

```python
def fill_amounts(pos, price, total_miles, range_miles, mpg):
    """Cheapest purchases when every station given is available and the first purchase is at index 0.

    Returns (fuel_cost_usd, {index: miles_of_fuel_bought}) or (INF, {}).
    The purchase at the first buying index includes the start fuel (pos[0] miles).
    """
    n = len(pos)
    i = 0
    level = -pos[0]                       # miles of fuel on arrival; negative = start fuel owed
    bought = {}
    while True:
        j = None
        for k in range(i + 1, n):
            if pos[k] - pos[i] > range_miles + EPS:
                break
            if price[k] < price[i]:
                j = k
                break
        if j is not None:
            need = pos[j] - pos[i]
            buy = max(0.0, need - level)
            level = level + buy - need
            if buy > EPS:
                bought[i] = buy
            i = j
        elif total_miles - pos[i] <= range_miles + EPS:
            buy = max(0.0, (total_miles - pos[i]) - level)
            if buy > EPS:
                bought[i] = buy
            return sum(b * price[k] / mpg for k, b in bought.items()), bought
        else:
            if i + 1 >= n or pos[i + 1] - pos[i] > range_miles + EPS:
                return INF, {}
            buy = range_miles - level
            if buy > EPS:
                bought[i] = buy
            level = range_miles - (pos[i + 1] - pos[i])
            i += 1
```

**Step 3: `plan_fuel(pos, price, total_miles, *, range_miles, mpg, stop_penalty, start_zone_miles) -> FuelPlan`.**

1. No candidates → infeasible, reason `no_stations`.
2. `pos[0] > range_miles` → infeasible, reason `first_station_out_of_range`.
3. `zone_limit = min(max(start_zone_miles, pos[0]), range_miles)`. Call `choose_stops`. An empty result → infeasible, reason `gap_exceeds_range`.
4. Call `fill_amounts([pos[i] for i in chosen], [price[i] for i in chosen], total_miles, range_miles, mpg)`. Its `bought` dict is keyed by position in `chosen`, so the candidate index of entry `k` is `chosen[k]`. Let `order = sorted(bought)` and `first = order[0]`. `start_fuel_miles = pos[chosen[first]]`.
5. Walk `order`, keeping the tank level in miles of fuel. At the first stop the arrival level is 0. At each later stop the arrival level is the previous departure level minus the miles driven since the previous stop. `pumped = bought[k]`, minus `start_fuel_miles` at the first stop only. Departure level = arrival level + pumped.
6. Convert miles of fuel to gallons by dividing by `mpg`. Stop cost = pumped gallons × that station's price. Start-fuel cost = (`start_fuel_miles / mpg`) × the first stop's price. `fuel_cost` is the cost returned by `fill_amounts`, and `objective` is the value returned by `choose_stops`.

`FuelPlan` is a dataclass: `feasible`, `reason`, `stops` (a list of `PlannedStop`, each with `index` into the list passed in as `pos`, `arrive_gallons`, `gallons`, `depart_gallons` and `cost`), `start_fuel_gallons`, `start_fuel_cost`, `fuel_cost`, `objective`. Nothing in it is rounded. A feasible plan has `reason=None`. An infeasible plan has `feasible=False`, `reason` set, `stops=[]` and the four numeric fields `None`. `plan_fuel` raises `ValueError` when `total_miles <= 0`; the trip service rejects trips under 0.1 mile before calling it, so `bought` is never empty.

Invariants (asserted in tests): the first stop arrives with 0; every arrival ≥ 0; every departure ≤ tank capacity; start fuel + pumped = `total_miles / mpg`; the level at the destination is 0; `fuel_cost` = start-fuel cost + the sum of stop costs.

### 7.6 Orchestration (`planner/services/trip.py`)

`plan_trip(start_text: str, finish_text: str, map_url_builder) -> dict` returns the response of section 6.2 or raises `PlannerError`. The caller has already validated the two texts and supplies `map_url_builder(start_query, finish_query) -> str`. The order of work is fixed:

1. `get_station_index()`, which raises 503 `DATA_NOT_LOADED` when the table is empty.
2. `start = resolve_location(start_text, "start")`, then `finish = resolve_location(finish_text, "finish")`.
3. If the haversine distance between the two points is under 0.1 mile, raise 422 `SAME_LOCATION`.
4. Look the cache key up. On a hit, use the stored core result. On a miss: `route = fetch_route((start.lat, start.lon), (finish.lat, finish.lon))`; if `route.distance_miles < 0.1`, raise 422 `SAME_LOCATION`; `core = build_core(route, (start.lat, start.lon), (finish.lat, finish.lon))`; store `core` for `ROUTE_CACHE_SECONDS`.
5. Return the response: `start` and `finish` built from the two resolved locations, `route`, `fuel_plan` and `map` taken from `core`, `map_url = map_url_builder(start.query, finish.query)`, `warnings = start.warnings + finish.warnings + core["warnings"]`, and `meta`.

Details:

- `build_core(route, start_latlon, finish_latlon) -> dict` does steps 5–8 of section 4 with no network access. It returns a dict with the keys `route`, `fuel_plan`, `map` and `warnings`, each exactly as it appears in the response: already rounded, and holding plain Python types only.
- In `build_core`, a `ValueError` or `IndexError` raised while decoding or resampling the line, or a decoded line of fewer than 2 points, becomes 502 `ROUTING_UNAVAILABLE`.
- Corridor loop: call `match_stations` once with the widest width. Then, `for width in CORRIDOR_MILES:` build the candidates for that width, call `plan_fuel`, and stop at the first feasible plan. If the width used is not the first, add `CORRIDOR_WIDENED`. If no width gives a plan, report the reason found at the widest width, add `NO_FUEL_PLAN`, and do not add `CORRIDOR_WIDENED`.
- A `PlannedStop` refers to a candidate by `index`. That candidate's `station` is the row of the `StationIndex` that supplies `opis_id`, `lat`, `lon`, the price and the `info` tuple. `fuel_on_arrival_gallons` is the stop's `arrive_gallons` and `fuel_after_gallons` its `depart_gallons`.
- `START_FUEL_ASSUMED` is added when a plan was found and its first stop's route mile exceeds `START_ZONE_MILES`.
- The route line in `map` is `[[lon, lat], ...]` built from the resampled points and rounded to 5 decimals.
- Cache key: `"trip:" + sha1(f"{lat1:.4f},{lon1:.4f};{lat2:.4f},{lon2:.4f}|{fingerprint}").hexdigest()`, where the fingerprint is `repr()` of the tuple of these `FUEL_PLANNER` values: `RANGE_MILES`, `MPG`, `STOP_PENALTY_USD`, `START_ZONE_MILES`, `CORRIDOR_MILES`, `OSRM_BASE_URL`, `MAX_SNAP_METERS`.
- `meta`: `routing_api_calls` is 1 on a miss and 0 on a hit; `geocoding_api_calls` is `start.api_calls + finish.api_calls`; `cache` is `"miss"` or `"hit"`; `elapsed_ms` is measured by `plan_trip` itself with `time.perf_counter()` and given as an `int`; `attribution` is the fixed string of section 6.2.
- Convert NumPy scalars to Python `int` and `float` before returning; `numpy.int64` is not JSON-serialisable.

### 7.7 HTTP clients (`planner/services/http.py`, `routing.py`, `geocoding.py`)

- Read `settings.FUEL_PLANNER[...]` inside functions at call time, never at import time, in every service module. Tests rely on `override_settings`.
- `http.py`: one module-level `requests.Session` (shared so connections are reused), and `MinInterval(get_seconds)`, a small lock-based limiter. `get_seconds` is a zero-argument callable returning the current interval; `wait()` sleeps so that consecutive calls start at least that many seconds apart, and does nothing when the interval is 0.
- `routing.py` and `geocoding.py` each hold their own module-level limiter, `MinInterval(lambda: settings.FUEL_PLANNER["ROUTING_MIN_INTERVAL_SECONDS"])` and `MinInterval(lambda: settings.FUEL_PLANNER["GEOCODER_MIN_INTERVAL_SECONDS"])`. Each exposes a module-level `_http_get(url, params, timeout)` that waits on its limiter, then calls `session.get(url, params=params, timeout=timeout, headers={"User-Agent": <HTTP_USER_AGENT from settings>})`. Tests patch `_http_get`; nothing else touches the network.
- `routing.fetch_route(start, finish) -> Route`. `start` and `finish` are `(lat, lon)` tuples. `Route` is a dataclass with `distance_miles` (metres ÷ 1609.344), `duration_hours` (seconds ÷ 3600), `polyline` (the encoded string) and `snap_metres` (a pair: the `distance` of `waypoints[0]` and of `waypoints[1]`), none of them rounded. The URL is `OSRM_BASE_URL` with any trailing slash removed, plus `/route/v1/driving/{lon1:.6f},{lat1:.6f};{lon2:.6f},{lat2:.6f}`. The four query parameters of section 3.3 are passed as `params`. The timeout is `(3.05, ROUTING_TIMEOUT_SECONDS)`. It calls `_http_get` once and never retries. Apply these rules in order:
  1. `requests.Timeout` → 504 `ROUTING_TIMEOUT`. Any other `requests.RequestException` → 502 `ROUTING_UNAVAILABLE`. Catch `Timeout` first, because a connect timeout is both.
  2. HTTP status 429, or 500 and above → 502 `ROUTING_UNAVAILABLE`.
  3. The body is not JSON, or is not a JSON object → 502.
  4. The body's `code` is `"NoRoute"` → 422 `NO_ROUTE`. (OSRM sends this with HTTP 400.)
  5. The HTTP status is not 200, or `code` is not `"Ok"`, or `routes` is empty, or the first route lacks a non-empty `geometry` string or a numeric `distance` or `duration`, or there are not two `waypoints` each with a numeric `distance` → 502.
  6. `waypoints[0].distance > MAX_SNAP_METERS` → 422 `NOT_NEAR_ROAD` with `field="start"`; otherwise the same test on `waypoints[1]` with `field="finish"`.
- The Nominatim call in `geocoding.py` uses the URL `NOMINATIM_BASE_URL` with any trailing slash removed plus `/search`, the four parameters of section 3.4, and the timeout `(3.05, GEOCODER_TIMEOUT_SECONDS)`. In order: `requests.Timeout` → 504 `GEOCODER_TIMEOUT`; any other `requests.RequestException` → 502 `GEOCODER_UNAVAILABLE`; a status other than 200 → 502; a body that is not a JSON list, or a first item whose `lat` or `lon` does not convert to a float → 502. All of these carry the `field`, and none of them is cached. A clean "not found" (an empty list) is cached, as section 7.2 says.
- Each `_http_get` writes one INFO line to the logger `planner.external` after the call: `GET {host} {status} {elapsed} ms`, where `host` is the hostname of the URL. A call that raised writes `GET {host} failed {elapsed} ms` and re-raises.

### 7.8 Errors (`planner/services/errors.py`)

`class PlannerError(Exception)` with the constructor `PlannerError(status: int, code: str, message: str, field: str | None = None)` and the same four attributes. Services raise it; the view turns it into the error body of section 6.3 with HTTP status `status`.

## 8. Settings (`config/settings.py`)

- `TESTING = sys.argv[1:2] == ["test"]`.
- Unless `TESTING`, load an optional `.env` file without a dependency: for each non-comment `KEY=VALUE` line in `BASE_DIR / ".env"`, call `os.environ.setdefault(key, value)` after stripping whitespace and surrounding quotes.
- When `TESTING`, ignore `.env` and the `FUEL_PLANNER` environment overrides in the table below, so tests always run with the defaults.
- `DEBUG = os.environ.get("DJANGO_DEBUG", "0") == "1"`.
- `SECRET_KEY = os.environ.get("DJANGO_SECRET_KEY") or get_random_secret_key()` (`from django.core.management.utils import get_random_secret_key`). This replaces the key that `startproject` writes into the file. No key is committed.
- `ALLOWED_HOSTS` from `DJANGO_ALLOWED_HOSTS` (comma-separated), default `127.0.0.1,localhost`.
- `INSTALLED_APPS`: Django's defaults plus `rest_framework` and `planner`.
- `MIDDLEWARE`: `django.middleware.gzip.GZipMiddleware` first, then Django's defaults.
- `DATABASES`: SQLite at `BASE_DIR / "db.sqlite3"`.
- `CACHES["default"]`: `django.core.cache.backends.filebased.FileBasedCache` with `LOCATION = str(BASE_DIR / ".cache")`, `TIMEOUT` 86400 and `OPTIONS = {"MAX_ENTRIES": 500}`. When `TESTING`, use `django.core.cache.backends.locmem.LocMemCache` instead.
- `SECURE_REFERRER_POLICY = "strict-origin-when-cross-origin"`.
- `REST_FRAMEWORK` and `LOGGING` exactly as below. The multipart parser is there because Postman's "form-data" body is multipart. The `EXCEPTION_HANDLER` line is added in step M4.2, not before.

  ```
  REST_FRAMEWORK = {
      "DEFAULT_RENDERER_CLASSES": ["rest_framework.renderers.JSONRenderer"],
      "DEFAULT_PARSER_CLASSES": [
          "rest_framework.parsers.JSONParser",
          "rest_framework.parsers.FormParser",
          "rest_framework.parsers.MultiPartParser",
      ],
      "DEFAULT_AUTHENTICATION_CLASSES": [],
      "DEFAULT_PERMISSION_CLASSES": [],
      "UNAUTHENTICATED_USER": None,
      "EXCEPTION_HANDLER": "planner.views.api_exception_handler",
  }

  LOGGING = {
      "version": 1,
      "disable_existing_loggers": False,
      "handlers": {"console": {"class": "logging.StreamHandler"}},
      "loggers": {"planner": {"handlers": ["console"], "level": "INFO"}},
  }
  ```
- `FUEL_CSV_PATH = BASE_DIR / "data" / "fuel-prices-for-be-assessment.csv"`, `PLACES_CSV_PATH = BASE_DIR / "data" / "us_places.csv"`.
- `FUEL_PLANNER`, a dict with these keys:

| Key | Default | Env override |
|---|---|---|
| `RANGE_MILES` | 500.0 | — |
| `MPG` | 10.0 | — |
| `STOP_PENALTY_USD` | 5.0 | `FUEL_STOP_PENALTY_USD` |
| `START_ZONE_MILES` | 25.0 | — |
| `CORRIDOR_MILES` | (5.0, 10.0, 25.0) | — |
| `ROUTE_CACHE_SECONDS` | 86400 | — |
| `GEOCODE_CACHE_SECONDS` | 2592000 | — |
| `OSRM_BASE_URL` | `https://router.project-osrm.org` | `OSRM_BASE_URL` |
| `ROUTING_TIMEOUT_SECONDS` | 15.0 | — |
| `ROUTING_MIN_INTERVAL_SECONDS` | 1.0 (0.0 when `TESTING`) | — |
| `MAX_SNAP_METERS` | 25000 | — |
| `GEOCODER_FALLBACK_ENABLED` | True | `GEOCODER_FALLBACK_ENABLED` (`0`/`1`) |
| `NOMINATIM_BASE_URL` | `https://nominatim.openstreetmap.org` | — |
| `GEOCODER_TIMEOUT_SECONDS` | 10.0 | — |
| `GEOCODER_MIN_INTERVAL_SECONDS` | 1.0 (0.0 when `TESTING`) | — |
| `HTTP_USER_AGENT` | `fuel-route-planner/1.0 (Django take-home project)` | `HTTP_USER_AGENT` |

Reading the overrides: `FUEL_STOP_PENALTY_USD` with `float()`; `GEOCODER_FALLBACK_ENABLED` is true unless the value is `0`; the other two are used as given. `CORRIDOR_MILES` is in ascending order. The User-Agent must not contain personal contact details by default.

`.env.example` has exactly this content. There are no API keys in this project.

```
# Copy to .env for local development. Every line is optional.
DJANGO_DEBUG=1
# DJANGO_SECRET_KEY=change-me-in-production
DJANGO_ALLOWED_HOSTS=127.0.0.1,localhost
# OSRM_BASE_URL=https://router.project-osrm.org
# FUEL_STOP_PENALTY_USD=5.0
# GEOCODER_FALLBACK_ENABLED=1
# HTTP_USER_AGENT=fuel-route-planner/1.0 (Django take-home project)
```

## 9. File structure

```
fuel-route/
├── AGENTS.md  ASSIGNMENT.md  CLAUDE.md  PLAN.md  PROGRESS.md  README.md
├── .gitignore  .env.example  .python-version  pyproject.toml  uv.lock  requirements.txt
├── manage.py
├── config/
│   ├── __init__.py  settings.py  urls.py  asgi.py  wsgi.py
├── planner/
│   ├── __init__.py  apps.py  models.py  admin.py  serializers.py  views.py  urls.py
│   ├── migrations/            0001_initial.py
│   ├── services/
│   │   ├── __init__.py
│   │   ├── errors.py          PlannerError
│   │   ├── textnorm.py        normalize_place, US_STATES, state_code
│   │   ├── geometry.py        decode_polyline, path_miles, resample, sphere helpers
│   │   ├── stations.py        StationIndex, match_stations, build_candidates
│   │   ├── optimizer.py       choose_stops, fill_amounts, plan_fuel, FuelPlan
│   │   ├── http.py            shared Session, MinInterval
│   │   ├── routing.py         fetch_route (OSRM)
│   │   ├── geocoding.py       resolve_location (local table, Nominatim fallback)
│   │   └── trip.py            plan_trip, build_core
│   ├── management/            __init__.py
│   │   └── commands/          __init__.py  build_places.py  load_places.py  load_stations.py
│   ├── templates/planner/     map.html
│   └── tests/
│       ├── __init__.py  base.py  helpers.py
│       ├── test_base.py  test_textnorm.py  test_models.py  test_loaders.py  test_geometry.py
│       ├── test_stations.py  test_optimizer.py  test_routing.py  test_geocoding.py
│       ├── test_trip.py  test_api.py  test_map_page.py  test_performance.py  test_edge_cases.py
│       └── fixtures/          osrm_chicago_dallas.json  osrm_nyc_la.json  osrm_sf_la.json  osrm_la_vegas.json
├── data/
│   ├── fuel-prices-for-be-assessment.csv   (given; never edit)
│   ├── us_places.csv                       (generated once in M1.3, committed)
│   └── README.md                           (where each file came from, licence)
└── docs/
    └── fuel-route.postman_collection.json
```

Not committed: `.venv/`, `db.sqlite3`, `.env`, `.cache/`, `__pycache__/`, `.DS_Store`.

## 10. Milestones and steps

Work through the steps in order. For each step:

1. Do the work under "Do".
2. Run everything under "Check". Where a check lists tests, write them in the step's test file and run `uv run python manage.py test`; the whole suite must pass, not only the new tests.
3. Commit with the message `M<x>.<y>: <summary>`. A fix to a file from an earlier step goes into the commit of the step that found the problem.
4. Update `PROGRESS.md`: add one line under "Done" (step number, what was built, the commit hash) and bring "Current milestone" and "Next step" up to date. That edit is committed together with the next step; after the last step, commit it on its own.

At the end of each milestone, add an entry under "Milestone self-checks" in `PROGRESS.md`: what was built, gaps found and fixed, and anything uncertain. Where a milestone below ends with a "Milestone self-check" line, do what it says first and put the result in that entry.

All commands run from the repo root through `uv run`. `uv` must be installed (`uv --version` prints a version); if it is not, stop and record it under "Blocked".

Allowed without stopping, but record under "Deviations": using a newer patch release of a pinned package if the pinned one cannot be installed; renaming a private helper. Anything else that does not work as written: stop and record it under "Blocked", as `AGENTS.md` says.

Clearing the cache: the file cache in `.cache/` survives server restarts, so a route requested earlier is still cached a day later. Before any live check that expects a fresh routing call, run `uv run python manage.py shell -c "from django.core.cache import cache; cache.clear()"`.

Live checks call the public OSRM server. Keep them at least 2 seconds apart and do not loop over them.

Conventions for tests: every test class extends `PlannerTestCase` (created in M1.1). A test that needs the real data loads it once per class in `setUpTestData` with `call_command("load_places", stdout=StringIO())` and `call_command("load_stations", stdout=StringIO())`. To change one planner setting in a test, use `override_settings(FUEL_PLANNER={**settings.FUEL_PLANNER, "KEY": value})`. A mocked HTTP answer is a `FakeResponse` (created in M3.1) returned by a `unittest.mock.patch` of `planner.services.routing._http_get` or `planner.services.geocoding._http_get`.

### M0 — Project setup

**M0.1 Repo hygiene**
- Files: `.gitignore`.
- Do: create `.gitignore` with `.venv/`, `__pycache__/`, `*.py[cod]`, `db.sqlite3`, `.env`, `.cache/`, `.DS_Store`, `staticfiles/`. Stage `AGENTS.md`, `ASSIGNMENT.md`, `CLAUDE.md`, `PLAN.md`, `PROGRESS.md`, `.gitignore` and `data/fuel-prices-for-be-assessment.csv`.
- Check: before committing, `git status --short` lists no `.DS_Store` and `git diff --cached --name-only` lists exactly those seven files. After committing, `git ls-files | grep -c DS_Store` prints 0 and `git log --oneline` shows one commit.

**M0.2 Python environment and dependencies**
- Files: `.python-version`, `pyproject.toml`, `uv.lock`, `requirements.txt`.
- Do:
  1. Confirm the latest stable Django: `curl -s https://pypi.org/pypi/Django/json | python3 -c "import json,sys; print(json.load(sys.stdin)['info']['version'])"`. If it prints `6.1.4`, carry on. If it prints a newer 6.1.x, use that version wherever this plan says 6.1.4 and record a deviation. If it prints a version outside the 6.1 line, stop and record it under "Blocked".
  2. Write `.python-version` containing the single line `3.13`.
  3. Write `pyproject.toml` by hand with exactly the content below. Do not run `uv init`.
  4. Run `uv sync` (it creates `.venv/` and `uv.lock`), then `uv export --format requirements.txt --no-hashes -o requirements.txt` (if that fails, `uv pip freeze > requirements.txt`).

  ```toml
  [project]
  name = "fuel-route"
  version = "1.0.0"
  description = "Django API that plans a US driving route with cost-optimal fuel stops"
  requires-python = ">=3.12"
  dependencies = [
      "django==6.1.4",
      "djangorestframework==3.18.3",
      "numpy==2.5.5",
      "requests==2.34.2",
      "scipy==1.18.1",
  ]

  [tool.uv]
  package = false
  ```
- Check: `uv run python -c "import sys, django, rest_framework, numpy, scipy, requests; print(sys.version_info[:2], django.get_version())"` prints `(3, 13)` followed by the Django version chosen in step 1 (`6.1.4` unless a deviation was recorded). `grep -i "^django==" requirements.txt` prints the same version.

**M0.3 Django project, app and settings**
- Files: `manage.py`, `config/__init__.py`, `config/settings.py`, `config/urls.py`, `config/asgi.py`, `config/wsgi.py`, `planner/__init__.py`, `planner/apps.py`, `planner/models.py`, `planner/admin.py`, `planner/views.py`, `planner/urls.py`, `planner/migrations/__init__.py`, `planner/services/__init__.py`, `planner/tests/__init__.py`, `.env.example`.
- Do: run `uv run django-admin startproject config .` and `uv run python manage.py startapp planner`. Delete the generated `planner/tests.py`. Create the packages `planner/tests/` and `planner/services/`, each with an empty `__init__.py`. Edit `config/settings.py` to match section 8, leaving out the `EXCEPTION_HANDLER` entry of `REST_FRAMEWORK` (step M4.2 adds it together with the function it names). Write `.env.example` as given in section 8. Create `planner/urls.py` with `app_name = "planner"` and `urlpatterns = []`. `config/urls.py` has `path("admin/", admin.site.urls)` and `path("", include("planner.urls"))`.
- Check: `uv run python manage.py check` reports no issues. `uv run python manage.py migrate` succeeds. `git status --short` does not list `db.sqlite3`, `.venv/` or `.env`. `uv run python -c "import os; os.environ['DJANGO_SETTINGS_MODULE']='config.settings'; from django.conf import settings; print(settings.SECURE_REFERRER_POLICY, settings.MIDDLEWARE[0], settings.FUEL_PLANNER['STOP_PENALTY_USD'])"` prints `strict-origin-when-cross-origin django.middleware.gzip.GZipMiddleware 5.0`.

### M1 — Data

**M1.1 Place-name normalisation and state table**
- Files: `planner/services/textnorm.py`, `planner/tests/base.py`, `planner/tests/test_base.py`, `planner/tests/test_textnorm.py`.
- Do: section 7.1. Also create `planner/tests/base.py` with `PlannerTestCase(django.test.TestCase)`: its `setUp` calls `django.core.cache.cache.clear()` and patches `requests.sessions.Session.request` with a mock whose side effect is `AssertionError("network call in a test")`, undoing the patch with `addCleanup`. Every test class in the project extends it. `planner/tests/test_base.py` holds one test: `requests.get("http://example.com")` raises that `AssertionError`.
- Check: tests assert every expected result listed in section 7.1; `len(US_STATES) == 51`; `state_code` returns `TX` for `TX`, `tx`, `Texas` and ` texas `, `DC` for `D.C.`, `NY` for `New  York`, and `None` for `ZZ`, `ON` and an empty string.

**M1.2 Models, migration and admin**
- Files: `planner/models.py`, `planner/admin.py`, `planner/migrations/0001_initial.py`, `planner/tests/test_models.py`.
- Do: section 5.
- Check: `uv run python manage.py makemigrations --check --dry-run` reports no changes. Tests: creating two `Place` rows with the same (`key`, `state`) raises `IntegrityError`; two `FuelStation` rows with the same `opis_id` raise `IntegrityError`.

**M1.3 Build the places file (one-time; needs the network)**
- Files: `planner/management/__init__.py`, `planner/management/commands/__init__.py`, `planner/management/commands/build_places.py`, `data/us_places.csv`, `data/README.md`.
- Do: the command `build_places` takes no arguments and does this:
  1. Download the zip of section 3.2 with `requests.get(url, headers={"User-Agent": <HTTP_USER_AGENT from settings>}, timeout=60)` and read `US.txt` from it in memory.
  2. Keep the rows whose state code (field 4) is in `US_STATES` and whose latitude and longitude parse as floats.
  3. Group them by (`normalize_place(place name)`, state code). For each group, `name` is the most common original spelling (ties: the alphabetically first), `latitude` and `longitude` are the means rounded to 5 decimals, and `zip_count` is the number of rows.
  4. Write `settings.PLACES_CSV_PATH` with `csv.writer(..., lineterminator="\n")` in UTF-8: the header `name,state,latitude,longitude,zip_count`, then the groups sorted by state, then name.
  5. Read the price file and print `fuel cities covered: X / Y`. Y is the number of distinct (`normalize_place(City)`, `State`) pairs among its rows whose state is in `US_STATES`. X is how many of those pairs are groups in the new file. Print each uncovered pair on its own line.

  Then write `data/README.md` by hand: the source URL, the download date, how `us_places.csv` was derived, the CC BY 4.0 licence with a link to `www.geonames.org`, and a line saying the price file was supplied with the assignment.
- Check: run `uv run python manage.py build_places`. The file has between 29,000 and 30,500 data rows. It prints `fuel cities covered: 3808 / 3808`; accept X ≥ 0.99·Y and list any missing cities in `PROGRESS.md`. `grep -c "^New York,NY," data/us_places.csv` prints 1 and that row's coordinates are near (40.76, −73.98) with `zip_count` above 100. `grep "^Big Cabin,OK," data/us_places.csv` shows about (36.534, −95.225). If the download fails three times a minute apart, stop and record it under "Blocked".

**M1.4 Load places**
- Files: `planner/management/commands/load_places.py`, `planner/tests/test_loaders.py`.
- Do: `load_places [--path P]`, where `P` defaults to `settings.PLACES_CSV_PATH`. It reads the CSV with `csv.DictReader`, then inside one transaction deletes all `Place` rows and bulk-creates the new ones (`key = normalize_place(name)`, batches of 2,000), and prints the count.
- Check: tests with a 4-row temporary CSV: the count is 4, keys are normalised, and running twice still gives 4. Then `uv run python manage.py load_places` prints the same number as the file's data-row count, and `uv run python manage.py shell -c "from planner.models import Place; p=Place.objects.get(key='st louis', state='MO'); print(p.name, round(p.latitude,1), round(p.longitude,1))"` prints `Saint Louis 38.6 -90.3`.

**M1.5 Load stations**
- Files: `planner/management/commands/load_stations.py`, `planner/tests/test_loaders.py`.
- Do: `load_stations [--path P] [--max-unmatched-pct N]`, where `P` defaults to `settings.FUEL_CSV_PATH` and `N` to 1.0:
  1. Read with `csv.DictReader(open(path, newline="", encoding="utf-8-sig"))`. Strip every field. Upper-case the state.
  2. Skip rows whose state is not in `US_STATES` (count them as non-US). Of the rest, skip rows whose price is not a number greater than 0 and less than 20 (count them as bad prices). The rows left are the US rows.
  3. Group the rest by `int(OPIS Truckstop ID)`, keeping file order. For each group take name, address, city, state and rack from the first row; `price` = mean of the rows' prices; `price_rows` = number of rows. In the name, replace `â€™` with `'` and collapse runs of spaces.
  4. Look up `(normalize_place(city), state)` in a dictionary built from `Place`. A station with no match is unmatched and will not be loaded.
  5. Before writing anything, raise `CommandError` if `Place` is empty, or if the unmatched stations are more than N percent of all stations, matched and unmatched together (the message lists up to 10 unmatched cities). Nothing is changed in that case.
  6. Otherwise, in one transaction, delete all `FuelStation` rows and bulk-create the matched ones. Then call `cache.clear()`. (Step M2.2 adds a `reset_station_index()` call here once that function exists.)
  7. Print: rows read, non-US skipped, bad prices, US rows, stations created, unmatched, and the unmatched cities if any.
- Check: tests with a few `Place` rows and temporary CSVs: (a) a file with a duplicated ID carrying two prices, a Canadian row and a city with trailing spaces loads with the right mean, skips the Canadian row and matches the padded city; (b) the same file plus a station in an unknown city raises `CommandError` and leaves the table as it was; (c) that file with `max_unmatched_pct=100` loads the other stations, skips the unknown one and names its city in the output; (d) a value set in the cache beforehand is gone after a successful load. Then against the real file, `uv run python manage.py load_stations` prints rows read 8151, non-US skipped 620, bad prices 0, US rows 7531, stations created 6626, unmatched 0. A test or shell check confirms `FuelStation.objects.count() == 6626`; OPIS 105 has `price_rows == 6` and price 3.3373333 (±1e-6); OPIS 7 is in Big Cabin, OK at about (36.534, −95.225) with price 3.00733333; `FuelStation.objects.filter(state="CA").count() == 8`; no station has a Canadian province as its state. If step M1.3 listed missing cities, "stations created" is 6,626 less the stations in those cities and "unmatched" is that number; if the command raises because more than 1% are unmatched, stop and record it under "Blocked".

*Milestone self-check:* delete `db.sqlite3` (it is not tracked), then run `migrate`, `load_places` and `load_stations`. All three succeed and print the counts given above.

### M2 — Engine (pure functions)

**M2.1 Geometry**
- Files: `planner/services/geometry.py`, `planner/tests/helpers.py`, `planner/tests/test_geometry.py`.
- Do: section 7.3. `planner/tests/helpers.py` holds test-only helpers; later steps add to it. Start it with `encode_polyline(points, precision=5) -> str`, a plain-Python version of the standard polyline encoding (the inverse of `decode_polyline`): for each point, for latitude then longitude, take `round(value × 10**precision)`, subtract the same coordinate's integer from the previous point (0 for the first point), shift the difference left by one bit and invert every bit if the difference was negative, then write it out in 5-bit chunks, lowest first, adding 0x20 to every chunk except the last and 63 to every chunk, one character per chunk.
- Check: tests: the decode test vector; a round trip through `encode_polyline` for 500 random points (equal to 5 decimals); an empty string returns shape (0, 2); two points one degree of latitude apart measure 69.09 miles (±0.01) with `path_miles`; `resample` keeps the first and last points, has `sample_miles[0] == 0` and `sample_miles[-1] == total_miles`, has spacing no larger than the step (+1e-9), gives 2,001 points (±1) for a 100-mile path and 5,599 (±1) for a 2,799-mile path, and raises `ValueError` for a single point or a zero total.

**M2.2 Station index and matching**
- Files: `planner/services/errors.py`, `planner/services/stations.py`, `planner/management/commands/load_stations.py`, `planner/tests/base.py`, `planner/tests/test_stations.py`.
- Do: section 7.4 and `PlannerError` (section 7.8). Add a `reset_station_index()` call after `cache.clear()` in `load_stations`, and another in `PlannerTestCase.setUp`.
- Check: tests build the samples with `resample(np.array([[40.0, -100.0], [40.0, -99.0]]), total)`, where `total` is the `path_miles` length of those two points (52.93 miles), create `FuelStation` rows, and use `get_station_index()`:
  - a station at (40.03, −99.5) matches with off-route distance 2.07 miles (±0.1) and route mile 26.5 (±0.6);
  - a station at (40.2, −99.5), 13.8 miles off the line, is absent from `build_candidates` at width 5 and present at width 25;
  - of two stations that both sit at (40.01, −99.8) with different prices, only the cheaper is a candidate;
  - candidates come back sorted by route mile;
  - with no `FuelStation` rows, `get_station_index()` raises `PlannerError` with status 503 and code `DATA_NOT_LOADED`.

**M2.3 Optimiser**
- Files: `planner/services/optimizer.py`, `planner/tests/test_optimizer.py`.
- Do: section 7.5. Copy the two reference functions unchanged and write `plan_fuel` and `FuelPlan` around them.
- Check: tests, all with range 500 and mpg 10 unless stated:
  - Hand cases (positions, prices, trip length → fuel cost with penalty 0 and zone 0): `[0]`, `[3.00]`, 300 → 90.00. `[0, 100]`, `[4.00, 3.00]`, 400 → 130.00. `[0, 100]`, `[3.00, 4.00]`, 400 → 120.00. `[0, 450]`, `[3.00, 4.00]`, 700 → 230.00. `[0]`, `[3.00]`, 600 → infeasible `gap_exceeds_range`. `[]` → `no_stations`. `[600]` → `first_station_out_of_range`.
  - Brute-force oracle: for 300 random instances from a fixed seed, with 1–9 stations, zone in {0, 25, 100} and penalty in {0, 0.5, 2, 5, 12}. Each instance: trip length uniform between 30 and 2,000 miles; positions uniform along the trip, rounded to 0.1 mile and sorted; prices uniform between 2.70 and 4.40, rounded to 3 decimals. In 30% of instances with more than two stations, give the second station the first's position and the last station the second-last's. In 30% of instances draw every price from {3.0, 3.2, 3.4} instead. For each instance enumerate every subset whose first station is within the zone limit and within range, whose gaps are all ≤ range and whose last station is within range of the end. Price each subset with `scipy.optimize.linprog` (method `highs`): variables are miles bought at each station; for each station after the first, purchases before it ≥ its position; for each station, purchases up to and including it ≤ range + its position; total purchases ≥ trip length; minimise Σ price/mpg × miles. The oracle value is the minimum of LP cost + penalty × subset size. `plan_fuel` must agree on feasibility and match `fuel_cost + penalty × stop count` within 1e-6 relative.
  - Invariants of section 7.5 on 200 random instances with 20–300 stations, trip lengths between 600 and 3,000 miles, penalty 5 and zone 25. Skip the instances that have no plan.
  - With penalty 0 and zone 0, `fuel_cost` equals the LP optimum over all stations (60 instances). Generate these instances with distinct positions, the first station within range of the start, every gap at most the range, and the last station within range of the end. (One LP over all stations cannot model a choice between co-located first stations or reject a first station beyond the range; the subset oracle above covers those cases.)
  - Stop count never increases as the penalty rises through 0, 1, 5, 20 (200 instances).
  - Speed: 400 random stations over 3,000 miles plan in under 100 ms (best of three runs).

*Milestone self-check:* `optimizer.py` and `geometry.py` import nothing from Django.

### M3 — External services

**M3.1 HTTP helpers and routing client**
- Files: `planner/services/http.py`, `planner/services/routing.py`, `planner/tests/helpers.py`, `planner/tests/test_routing.py`.
- Do: the parts of section 7.7 about `http.py` and `routing.py`. Add two helpers to `planner/tests/helpers.py` and use them for every mocked HTTP answer from here on:
  - `FakeResponse(status_code, payload)`: it has a `status_code` attribute and a `json()` method that returns the payload, or raises `ValueError` when the payload is not a dict or a list.
  - `osrm_body(distance_m, duration_s, geometry, snap=(10.0, 10.0))`: it returns a dict shaped like the success body of section 3.3, with the two snap distances as the waypoints' `distance` values.
- Check: tests patch `planner.services.routing._http_get` and call `fetch_route((41.8542, -87.676), (32.7886, -96.7872))`:
  - the URL passed ends with `/route/v1/driving/-87.676000,41.854200;-96.787200,32.788600`, the `params` are exactly the four of section 3.3, and `_http_get` is called exactly once;
  - a body with `distance` 1609344 and `duration` 7200 gives `distance_miles == 1000.0` and `duration_hours == 2.0`;
  - HTTP 400 with body code `NoRoute` → 422 `NO_ROUTE`; HTTP 400 with body code `InvalidValue` → 502; HTTP 500 → 502; HTTP 429 → 502; `requests.Timeout` → 504 `ROUTING_TIMEOUT`; `requests.ConnectionError` → 502; a payload that is not JSON → 502; code `Ok` with an empty `routes` list → 502;
  - a 30,000 m snap on the first waypoint → 422 `NOT_NEAR_ROAD` with `field == "start"`, and on the second → `field == "finish"`;
  - `MinInterval(lambda: 0.2)`: two `wait()` calls take at least 0.2 s in total. `MinInterval(lambda: 0)`: two calls take under 0.05 s.

**M3.2 Record OSRM fixtures (needs the network)**
- Files: `planner/tests/fixtures/osrm_chicago_dallas.json`, `planner/tests/fixtures/osrm_nyc_la.json`, `planner/tests/fixtures/osrm_sf_la.json`, `planner/tests/fixtures/osrm_la_vegas.json`, `planner/tests/helpers.py`.
- Do: run these commands as they are. They save four real OSRM answers: Chicago → Dallas, New York → Los Angeles, San Francisco → Los Angeles and Los Angeles → Las Vegas.

  ```
  mkdir -p planner/tests/fixtures
  UA="fuel-route-planner/1.0 (Django take-home project)"
  BASE="https://router.project-osrm.org/route/v1/driving"
  Q="overview=full&geometries=polyline&steps=false&alternatives=false"
  curl -sS --compressed -A "$UA" "$BASE/-87.676000,41.854200;-96.787200,32.788600?$Q" -o planner/tests/fixtures/osrm_chicago_dallas.json; sleep 2
  curl -sS --compressed -A "$UA" "$BASE/-73.981700,40.759200;-118.281300,34.033700?$Q" -o planner/tests/fixtures/osrm_nyc_la.json; sleep 2
  curl -sS --compressed -A "$UA" "$BASE/-122.424400,37.768700;-118.281300,34.033700?$Q" -o planner/tests/fixtures/osrm_sf_la.json; sleep 2
  curl -sS --compressed -A "$UA" "$BASE/-118.281300,34.033700;-115.187500,36.160000?$Q" -o planner/tests/fixtures/osrm_la_vegas.json
  ```

  Then add `load_fixture(name)` to `planner/tests/helpers.py`: it returns the parsed JSON of `planner/tests/fixtures/<name>`.
- Check: each file parses as JSON with `code == "Ok"`. `routes[0].distance / 1609.344` is within 3% of 967, 2799, 381 and 273, in the order the files are listed. `decode_polyline` on the New York file's geometry returns more than 20,000 points. If the server fails three times a minute apart, stop and record it under "Blocked".

**M3.3 Location resolver**
- Files: `planner/services/geocoding.py`, `planner/tests/test_geocoding.py`.
- Do: section 7.2 and the Nominatim part of section 7.7.
- Check: tests create `Place` rows for New York NY (`zip_count` 146), Portland OR (60), Portland ME (14), Saint Louis MO (68) and Mc Calla AL (1), each with `key=normalize_place(name)`, and patch `planner.services.geocoding._http_get`:
  - `New York, NY`, `new york ny` and `New York, NY, USA` → `resolved_by == "local"`, name `New York, NY`, and the mock is never called;
  - `St. Louis, Missouri` → name `Saint Louis, MO`; `McCalla, AL` → name `Mc Calla, AL`;
  - `Portland` → name `Portland, OR` with one `STATE_GUESSED` warning; `Portland, ME` → name `Portland, ME` with no warning;
  - `40.7,-74.0` and `40.7 -74.0` → `resolved_by == "coordinates"`; `95,10` → 422 `INVALID_COORDINATES`; `51.5,-0.12` → 422 `OUTSIDE_USA`;
  - `Times Square` with the mock returning `FakeResponse(200, [{"lat": "40.7570095", "lon": "-73.9859724", "display_name": "Times Square, Manhattan, New York, United States"}])` → `resolved_by == "geocoder"`, `api_calls == 1`, and the `params` passed are the four of section 3.4 with `q == "Times Square"`; the same text again → no further call and `api_calls == 0`;
  - the mock returning `FakeResponse(200, [])` → 422 `LOCATION_NOT_FOUND` with the right `field`; the same text again → the same error with no further call;
  - `GEOCODER_FALLBACK_ENABLED` false and an unknown text → 422 `LOCATION_NOT_FOUND`, and the mock is never called;
  - the mock raising `requests.Timeout` → 504 `GEOCODER_TIMEOUT`; the mock returning `FakeResponse(500, {})` → 502 `GEOCODER_UNAVAILABLE`; neither is cached, so a good answer for the same text afterwards is used;
  - the mock returning a place at latitude 51.5 and longitude −0.12 → 422 `OUTSIDE_USA`.

*Milestone self-check:* run the whole suite. Because `PlannerTestCase` makes any real request fail, a pass shows that no test used the network.

### M4 — API and map

**M4.1 Trip service**
- Files: `planner/services/trip.py`, `planner/tests/test_trip.py`.
- Do: sections 4 and 7.6, and the response shape of section 6.2.
- Check: tests call `plan_trip(start_text, finish_text, lambda s, f: "http://testserver/map/")` with `planner.services.routing._http_get` patched to return `FakeResponse(200, <body>)`. Write one helper, `assert_plan_invariants(payload)`, and use it on every feasible result. It asserts:
  - `total_gallons` equals `distance_miles / 10` (±0.05), and `start_fuel.gallons` plus the stops' `gallons` equals `total_gallons` (±0.05);
  - each stop's `cost` equals `gallons × price_per_gallon` within 0.07, `start_fuel.cost` equals `start_fuel.gallons × stops[0].price_per_gallon` within 0.07, and `total_fuel_cost` equals `start_fuel.cost` plus the stops' `cost` (±0.005);
  - the `route_mile` gap between consecutive stops, and from the last stop to `distance_miles`, is at most 500.1; every `fuel_on_arrival_gallons` is at least 0 and every `fuel_after_gallons` at most 50;
  - `stop` numbers run 1, 2, 3 and so on; `stop_count == len(stops)`; each stop's `price_per_gallon` equals the stored price of the `FuelStation` with that `opis_id`, rounded to 3 decimals; every `off_route_miles` is at most `assumptions.corridor_miles`;
  - `map.features[0]` is a `LineString` with 1,500–7,000 coordinates, the first of which is a longitude between −125 and −66 followed by a latitude between 24 and 50; the features' `kind` values are `route`, `start`, `finish`, then one `fuel_stop` per stop;
  - `json.dumps(payload)` succeeds.

  Tests in a class that loads the real data (see the conventions at the start of this section), with bodies from `load_fixture(...)`:
  - Chicago, IL → Dallas, TX with `osrm_chicago_dallas.json`: feasible; 1–5 stops; `distance_miles` within 3% of 967; `total_fuel_cost` between 250 and 350, and below `total_gallons ×` the mean `price` of all `FuelStation` rows; the first stop's `route_mile` is at most 25; every `off_route_miles` is at most 5; `meta.routing_api_calls == 1`, `meta.geocoding_api_calls == 0` and `meta.cache == "miss"`; the invariants hold.
  - The same request again: `meta.cache == "hit"`, `meta.routing_api_calls == 0`, the mock has still been called only once, and `route`, `fuel_plan` and `map` equal the first answer's.
  - New York, NY → Los Angeles, CA with `osrm_nyc_la.json`: feasible; 6–12 stops; `total_fuel_cost` between 780 and 950; the invariants hold.
  - San Francisco, CA → Los Angeles, CA with `osrm_sf_la.json`: `plan_trip` returns normally with `feasible` false, `reason == "no_stations"`, `stops == []`, `total_fuel_cost` and `start_fuel` both `None`, one `NO_FUEL_PLAN` warning, no `CORRIDOR_WIDENED` warning, and a `map` of exactly three features (route, start, finish).
  - Los Angeles, CA → Las Vegas, NV with `osrm_la_vegas.json`: feasible; one `START_FUEL_ASSUMED` warning; `start_fuel.gallons` above 20; the invariants hold.
  - Setting `STOP_PENALTY_USD` to 0 with `override_settings` and repeating the Chicago request makes a second routing call, because the cache key changed.
  - Chicago, IL → Chicago, IL raises `PlannerError` with status 422 and code `SAME_LOCATION`, and the routing mock is never called.

  Tests in a second class with synthetic data only. The inputs are coordinates, so no `Place` rows are needed, and the bodies come from `osrm_body(...)`:
  - Corridor widening: inputs `40.0,-100.0` and `40.0,-99.0`; the body has `distance` 85183 (52.93 miles), `duration` 3600 and the geometry `encode_polyline([(40.0, -100.0), (40.0, -99.0)])`; three `FuelStation` rows at latitude 40.1 (6.9 miles off the line) and longitudes −99.9, −99.5 and −99.1, with any prices. Expect a feasible plan with `assumptions.corridor_miles == 10` and one `CORRIDOR_WIDENED` warning.
  - The same with the three stations at latitude 41.0: `feasible` false and `reason == "no_stations"`.
  - Inputs `40.0,-100.0` and `40.0,-99.99` with a body whose `distance` is 50: `PlannerError` 422 `SAME_LOCATION`.
  - A body whose `geometry` is `"~~~~"`, which is not a valid polyline: `PlannerError` 502 `ROUTING_UNAVAILABLE`.

**M4.2 API endpoint**
- Files: `planner/serializers.py`, `planner/views.py`, `planner/urls.py`, `config/settings.py`, `planner/tests/test_api.py`.
- Do:
  - `RouteRequestSerializer(serializers.Serializer)` with `start` and `finish` as `CharField(max_length=200)`.
  - `RoutePlanView(APIView)` with `get` (validates `request.query_params`) and `post` (validates `request.data`). On valid input it calls `plan_trip(start, finish, builder)` and returns `Response(payload)`. `builder(start_query, finish_query)` returns `request.build_absolute_uri(reverse("planner:map") + "?" + urlencode({"start": start_query, "finish": finish_query}))`.
  - A validation failure returns 400 with the body of section 6.3: look at `start` first, then `finish`; take that field's first error; the DRF error codes `required`, `blank` and `null` give `MISSING_PARAMETER` and any other code gives `INVALID_PARAMETER`; `message` is the text of that DRF error; `field` is the field name.
  - A `PlannerError` from `plan_trip` becomes `Response({"error": {...}}, status=exc.status)` with `code` and `message`, plus `field` only when it is not `None`.
  - `api_exception_handler(exc, context)` in `planner/views.py` calls `rest_framework.views.exception_handler(exc, context)`. When that returns a response, it sets the response's `data` to `{"error": {"code": getattr(exc, "default_code", "error").upper(), "message": str(getattr(exc, "detail", exc))}}` and returns it; otherwise it returns `None`. Add `"EXCEPTION_HANDLER": "planner.views.api_exception_handler"` to `REST_FRAMEWORK`.
  - In `planner/urls.py`: `path("api/route/", RoutePlanView.as_view(), name="route")` and `path("map/", map_page, name="map")`. `map_page` is needed already because `reverse("planner:map")` is used above; in this step it returns a one-line placeholder `HttpResponse`, and step M4.3 replaces its body.
- Check: tests with `rest_framework.test.APIClient`. The tests that expect a plan are in a class that loads the real data and patches `planner.services.routing._http_get` with the Chicago → Dallas fixture; the 503 test is in a class with no stations.
  - `GET /api/route/?start=Chicago, IL&finish=Dallas, TX` → 200, a `Content-Type` of `application/json`, and exactly the eight top-level keys `start`, `finish`, `route`, `fuel_plan`, `map`, `map_url`, `warnings` and `meta`; `map_url` starts with `http://testserver/map/?` and contains `start=` and `finish=`.
  - POST returns 200 for a JSON body (`client.post(url, {...}, format="json")`), for a URL-encoded body (`client.post(url, urlencode({...}), content_type="application/x-www-form-urlencoded")`) and for a multipart body (`client.post(url, {...})`).
  - Missing `finish` → 400 `MISSING_PARAMETER` with `field == "finish"`; blank `start` → 400 `MISSING_PARAMETER` with `field == "start"`; both missing → `field == "start"`; a 201-character `start` → 400 `INVALID_PARAMETER`.
  - An unknown place, with `planner.services.geocoding._http_get` patched to return `FakeResponse(200, [])` → 422 `LOCATION_NOT_FOUND` with the right `field`.
  - The routing mock raising `requests.Timeout` → 504 `ROUTING_TIMEOUT`; the routing mock returning `FakeResponse(400, {"code": "NoRoute"})` → 422 `NO_ROUTE`.
  - A malformed JSON body (`client.post(url, "{bad", content_type="application/json")`) → 400 `PARSE_ERROR`; a body sent with `content_type="application/xml"` → 415 `UNSUPPORTED_MEDIA_TYPE`; `PUT` → 405 `METHOD_NOT_ALLOWED`; all three with a JSON `error` body.
  - With no `FuelStation` rows → 503 `DATA_NOT_LOADED`, and neither `_http_get` mock is called.
  - With `HTTP_ACCEPT_ENCODING="gzip"` on the request, the plan response has `Content-Encoding: gzip`.

**M4.3 Map page**
- Files: `planner/templates/planner/map.html`, `planner/views.py`, `config/urls.py`, `planner/tests/test_map_page.py`.
- Do: `map_page(request)` renders the template with three context values: `api_url = reverse("planner:route")`, and `start` and `finish` taken from the query string (empty strings when absent). In `config/urls.py`, add `path("", RedirectView.as_view(pattern_name="planner:map", permanent=False))`. The template is one self-contained file (inline CSS and JS, no build step):
  - A header with the title "Fuel Route Planner" and a `<form method="get">` with no `action`, so it submits to the page itself. The form holds two text inputs named `start` and `finish` (placeholders `Start, e.g. Chicago, IL` and `Finish, e.g. Dallas, TX`, values prefilled with `{{ start }}` and `{{ finish }}` through Django's auto-escaping) and a "Plan route" button.
  - A map area (`<div id="map">`) beside a sidebar 360 px wide; below 800 px of page width the sidebar goes under the map. Give `#map` an explicit height (`calc(100vh - 64px)`, and `60vh` below 800 px): a Leaflet map without a height is invisible.
  - Leaflet 1.9.4 loaded with the tags of section 3.5. The map starts at `setView([39.5, -98.35], 4)`. It uses the tile layer and attribution of section 3.5, and adds `Routing by <a href="https://project-osrm.org/">OSRM</a>` and `<a href="https://www.openstreetmap.org/fixthemap">Fix the map</a>` to the attribution.
  - The three context values reach the script through `{{ api_url|json_script:"api-url" }}`, `{{ start|json_script:"init-start" }}` and `{{ finish|json_script:"init-finish" }}`. The page's own script is in one plain `<script>` tag with no attributes. On load, if both texts are non-empty, it fetches `apiUrl + "?" + new URLSearchParams({start, finish})` and shows "Planning…" meanwhile. If the answer is not 200, it shows the body's `error.message` in a visible box; if the request itself fails, it shows "Could not reach the server."
  - On success it draws `map.features[0]` as a line (weight 4), then markers made with `L.divIcon` only, never Leaflet's default image marker: the start labelled A, the finish labelled B, and the stops numbered from 1. Each stop marker has a popup with name, address, city and state, price per gallon, gallons and cost. Then it fits the map to the line.
  - The sidebar shows distance (as `966.9 mi`), drive time (`17.0 h`), total gallons, total fuel cost (`$297.18`) and stop count; the warnings as a list; a table of stops (number, station, city and state, route mile, price, gallons, cost) with a first row for the start fuel and a last row for the total; and the line `Routing API calls: N · cache: hit · X ms` (or `miss`). When `fuel_plan.feasible` is false, it shows the route figures, the warnings and "No fuel plan for this route." in place of the table.
  - Every piece of dynamic text is inserted with `textContent` or `createTextNode`, never `innerHTML`.
- Check:
  - Tests: `GET /map/` → 200 and the body contains `id="map"`, both integrity hashes of section 3.5, `tile.openstreetmap.org` and `/api/route/`; `GET /` → 302 with the `Location` `/map/`; `GET /map/?start=<script>alert(1)</script>&finish=x` → the body does not contain the raw string `<script>alert(1)</script>`; the template file does not contain `innerHTML`.
  - Script syntax: with the server running, `curl -s http://127.0.0.1:8000/map/ | python3 -c "import re,sys; print('\n'.join(re.findall(r'<script>(.*?)</script>', sys.stdin.read(), re.S)))" > /tmp/map_page.js && node --check /tmp/map_page.js` exits with status 0, and `/tmp/map_page.js` is not empty. If `node` is not installed, skip this item and say so in `PROGRESS.md`.
  - Live check: clear the cache, run the server, open `http://127.0.0.1:8000/map/?start=Chicago, IL&finish=Dallas, TX` in a browser and confirm that the line, the markers, the table and the total appear and the console shows no errors. If no browser tool is available, the two items above are the gate for this step: record under "Milestone self-checks" that the page has not been seen in a browser (step M6.3 passes that on to the user), and confirm with `curl` that the page and the API both answer 200.

*Milestone self-check:* clear the cache (see the start of section 10). Then, with the server running, `curl -s "http://127.0.0.1:8000/api/route/?start=Chicago,%20IL&finish=Dallas,%20TX"` returns a plan and the server log shows exactly one `planner.external` line for `router.project-osrm.org`; the same command again logs none.

### M5 — Speed and robustness

**M5.1 Performance**
- Files: `planner/tests/test_performance.py`; small changes in `planner/services/` only if a budget is missed.
- Do: measure and, if needed, tune. Do not add a second routing call, and do not change the algorithms of section 7.
- Check: a test with the real data and the New York fixture: build the `Route` once by calling `fetch_route` with `_http_get` patched to the fixture, then time `build_core` on it three times; the best run takes under 0.25 s (expected about 0.04 s); the route line has at most 7,000 points; `json.dumps` of the `plan_trip` response for the same route is under 300 KB. Live, with the server running: clear the cache, then run `curl -s -o /dev/null -w "%{time_total}\n" --compressed "http://127.0.0.1:8000/api/route/?start=New%20York,%20NY&finish=Los%20Angeles,%20CA"` twice. The first run is the cold request and the second the warm one. The warm request takes under 0.1 s, and the cold request takes no more than 0.3 s longer than the elapsed time on the `planner.external` log line for that call. Record both numbers in `PROGRESS.md`; they go into the README.

**M5.2 Edge cases**
- Files: `planner/tests/test_edge_cases.py`; fixes wherever a test exposes a gap.
- Do: add a test for each row of table 12.1 that the earlier steps did not already cover, and fix what fails. Table 12.2 needs no tests.
- Check: `uv run python manage.py test` passes in full, and each row of table 12.1 can be pointed to a named test (list the mapping in `PROGRESS.md`).

### M6 — Submission

**M6.1 README**
- Files: `README.md`.
- Do: write these sections: what it does (three sentences, plus two on what the map page shows); requirements and setup with `uv`, and the same with `pip` (`python3.13 -m venv .venv`, `pip install -r requirements.txt`); the run commands; example requests (the `curl` lines of section 13) with one trimmed real response; how it works (the nine steps of section 4 in plain words, and why one routing call is enough); assumptions (empty tank at start, start fuel, $5 stop penalty and how to set it to 0, 5-mile corridor, city-level station coordinates, mean price for duplicate IDs, Canada skipped); measured timings from M5.1; why OSRM was chosen and its terms; configuration (the variables of `.env.example`); tests; limitations (table 12.2 in brief, including that a running server must be restarted after `load_stations` is run again); data and attribution (OpenStreetMap, OSRM, GeoNames CC BY 4.0).
- Check: run every command in the README as written, in the working copy, and confirm each one works (step M6.3 repeats them in a fresh clone). The README names the Django version and the date it was checked.

**M6.2 Postman collection**
- Files: `docs/fuel-route.postman_collection.json`.
- Do: write a Postman v2.1 collection named "Fuel Route Planner". Its `info.schema` is `https://schema.getpostman.com/json/collection/v2.1.0/collection.json`. It has a collection variable `base_url` with the value `http://127.0.0.1:8000` and these seven requests, in this order:
  1. "City pair": GET `{{base_url}}/api/route/?start=Chicago, IL&finish=Dallas, TX`
  2. "Coast to coast": GET `{{base_url}}/api/route/?start=New York, NY&finish=Los Angeles, CA`
  3. "Coordinates": GET `{{base_url}}/api/route/?start=41.85,-87.68&finish=32.79,-96.79`
  4. "City without a state": GET `{{base_url}}/api/route/?start=Portland&finish=Seattle, WA`
  5. "POST JSON": POST `{{base_url}}/api/route/` with the raw JSON body `{"start": "Seattle, WA", "finish": "Miami, FL"}`
  6. "Missing parameter": GET `{{base_url}}/api/route/?start=Chicago, IL`
  7. "No stations on the route": GET `{{base_url}}/api/route/?start=San Francisco, CA&finish=Los Angeles, CA`
- Check: `uv run python -c "import json; d=json.load(open('docs/fuel-route.postman_collection.json')); print(d['info']['schema'], len(d['item']))"` prints `https://schema.getpostman.com/json/collection/v2.1.0/collection.json 7`. With the server running, the same seven requests sent with `curl` (at least 2 seconds apart) return the statuses 200, 200, 200, 200, 200, 400 and 200; the fourth carries a `STATE_GUESSED` warning and the seventh has `fuel_plan.feasible` false.

**M6.3 Final verification**
- Files: `PROGRESS.md`; fixes if anything fails.
- Do and check:
  1. Run the PyPI command of step M0.2 again. If Django now has a newer 6.1.x release than the pinned one, change the pin in `pyproject.toml`, run `uv lock --upgrade-package django` and `uv sync`, export `requirements.txt` again, run the whole test suite, update the version named in the README, and record a deviation. If it shows a version outside the 6.1 line, stop and record it under "Blocked".
  2. Commit all work and stop any running server. Clone the repo into a new directory outside the working copy (for example `git clone . "$(mktemp -d)/fuel-route"`). Inside the clone, follow the README from the top: `uv sync`, `cp .env.example .env`, `migrate`, `load_places`, `load_stations`, `test`, `runserver`. Everything must work without touching the original working copy. The clone starts with an empty cache.
  3. With the clone's server running, run the four `curl` examples of section 13, each one twice, at least 2 seconds apart. For each, `meta.routing_api_calls` is 1 on the first call and 0 on the second, and `meta.cache` goes from `miss` to `hit`.
  4. Compare the New York → Los Angeles and Chicago → Dallas results with section 14. They should be close; explain any large difference in `PROGRESS.md`.
  5. Go through the table in section 11 and confirm each requirement by its named check. If the map page was never opened in a browser, say so plainly in `PROGRESS.md` and in the final message to the user: the page is then verified by the automated tests and the script syntax check only.
  6. Confirm with `git ls-files` that `.env`, `db.sqlite3`, `.cache/` and `.venv/` are not tracked. After the last commit (the final `PROGRESS.md` update), confirm `git status` is clean.

## 11. Requirement traceability

Every line of `ASSIGNMENT.md` is in this table. Its six assignment bullets are R1–R7 (the second bullet is split into R2 and R3), its three requirement bullets are R8–R10, and its note about the file is R11.

| # | Requirement, quoted from `ASSIGNMENT.md` | Built in | Verified by |
|---|---|---|---|
| R1 | "Build an API that takes inputs of start and finish location both within the USA" | M3.3, M4.2 | `test_geocoding`: every accepted input form resolves, and a point outside the USA gives `OUTSIDE_USA`. `test_api`: GET and POST return 200; a missing or blank input returns 400. M6.3 step 3 live |
| R2 | "Return a map of the route" | M4.1 (`map` GeoJSON), M4.3 (page) | `test_trip`: `map` is a FeatureCollection whose first feature is a LineString of 1,500–7,000 `[lon, lat]` points, followed by start, finish and stop points. `test_map_page`. The script syntax check and the browser check of M4.3 (if the browser check could not be done, M6.3 step 5 tells the user) |
| R3 | "along with optimal location to fuel up along the route -- optimal mostly means cost effective based on fuel prices" | M2.2, M2.3, M4.1 | `test_optimizer`: the brute-force oracle and the LP comparison show the stops and amounts are the cheapest the model allows. `test_trip`: every stop's price is the price file's price for that station, and the total is below the same gallons bought at the mean station price |
| R4 | "Assume the vehicle has a maximum range of 500 miles so multiple fuel ups might need to be displayed on the route" | M2.3, M4.1, M4.3 | `test_optimizer` invariants: the tank never holds more than 50 gallons or less than 0. `test_trip`: no gap above 500 miles; New York → Los Angeles has 6–12 stops; each stop is a `fuel_stop` point in `map`. Numbered markers on the page (M4.3) |
| R5 | "Also return the total money spent on fuel assuming the vehicle achieves 10 miles per gallon" | M2.3, M4.1 | `test_trip`: `total_fuel_cost` is returned; `total_gallons == distance / 10`; each cost equals gallons × price; the total equals the sum of its parts |
| R6 | "Use the attached file below for a list of fuel prices" | M1.5 | The M1.5 run against the real file (8,151 rows read, 6,626 stations, the mean price for ID 105). `test_trip`: every stop's `price_per_gallon` equals the stored price for its `opis_id`. The code has no other source of prices |
| R7 | "Find a free API yourself for the map and routing" | M3.1 (OSRM), M4.3 (OpenStreetMap tiles) | `test_routing`: the request goes to the OSRM server with only the four query parameters, so no key is sent. `.env.example` holds no key. `test_map_page`: the tiles are OpenStreetMap's. The README explains the choice. M6.3 step 3 succeeds with no credential |
| R8 | "Build the app in latest stable Django" | M0.2 | M0.2 step 1 and M6.3 step 1 compare the pinned version with the latest on PyPI. The M0.2 check prints the installed version. The README states the version and the date it was checked |
| R9 | "The API should return results quickly, the quicker the better" | M4.1 (cache), M5.1, gzip in M0.3 | `test_performance`: local work under 0.25 s on the longest fixture, payload under 300 KB. `test_trip`: a repeat request is answered from the cache with no external call. `test_api`: gzip. M5.1 live timings: warm under 0.1 s, cold within 0.3 s of the OSRM call itself |
| R10 | "The API shouldn't need to call the free map/routing API you found too much. One call to the map/route API is ideal, two or three is acceptable" | M3.1, M3.3, M4.1 | `test_routing`: one call per route and no retry. `test_trip`: `routing_api_calls` is 1 on a miss and 0 on a hit, and the mock's call count agrees. `test_geocoding`: no call for the local input forms, at most one per location otherwise, none on a repeat. The response `meta` reports both counts. The M4 self-check counts the log lines |
| R11 | "The fuel price file is in the `data/` folder." | M1.5 | `FUEL_CSV_PATH` points into `data/`; M1.5 runs against that file |

## 12. Risks and edge cases

### 12.1 Runtime cases (each must have a named test; see step M5.2)

| Case | What happens | First tested in |
|---|---|---|
| OSRM server down, slow or rate-limiting | 15 s timeout; 502 or 504 with a clear message | M3.1 |
| Calls spaced out | The `MinInterval` limiter keeps consecutive upstream calls at least 1 s apart | M3.1 |
| OSRM snaps a far-off point to a road | `waypoints[i].distance` above 25 km → 422 `NOT_NEAR_ROAD` | M3.1 |
| No drivable route (for example to Hawaii) | 422 `NO_ROUTE` | M3.1 |
| OSRM answers with a route line that cannot be decoded | 502 `ROUTING_UNAVAILABLE` | M4.1 |
| No station near the route (San Francisco → Los Angeles) | Corridor widens to 10 then 25 miles; then 200 with `feasible: false` and `NO_FUEL_PLAN` | M4.1 |
| First station far from the start (Los Angeles → anywhere) | Start fuel covers the distance; `START_FUEL_ASSUMED` warning states the gallons | M4.1 |
| A stretch over 500 miles without stations | `feasible: false`, reason `gap_exceeds_range` | M2.3 |
| Canadian rows | Never loaded | M1.5 |
| Duplicate station IDs with different prices | Mean price, one station | M1.5 |
| Several stations in one city share coordinates | Only the cheapest is a candidate | M2.2 |
| Price ties and co-located stations in the optimiser | Covered by the brute-force test generator | M2.3 |
| City typed without a state | Largest same-named place, `STATE_GUESSED` warning, resolved name echoed | M3.3 |
| Unknown place, typo, or non-US place | Nominatim fallback, then 422 `LOCATION_NOT_FOUND` or `OUTSIDE_USA` | M3.3 |
| Nominatim down or slow | 502 or 504 naming the geocoder; local formats are unaffected | M3.3 |
| Repeated geocoder lookup | Served from the cache with no call, for a found place and for "not found" alike | M3.3 |
| Start equals finish, or a route under 0.1 mile | 422 `SAME_LOCATION`, before any routing call where possible | M4.1 |
| Very short trip (a few miles) | One small stop when a station lies within the corridor; otherwise `feasible: false`, `no_stations` | M5.2 |
| Blank, missing or over-long inputs; malformed JSON; unsupported body type; wrong method | 400, 415 or 405 with the JSON error body | M4.2 |
| Station table empty (loader not run) | 503 `DATA_NOT_LOADED` naming the commands, with no external call | M4.2 |
| Large payload | Resampled line (at most 7,000 points), 5-decimal coordinates, under 300 KB, gzip | M4.2, M5.1 |
| Stale cache after reloading stations or changing settings | `load_stations` clears the cache; the key includes a settings fingerprint | M1.5, M4.1 |
| Tests reaching the network | `PlannerTestCase` makes any real request fail | M1.1 |
| NumPy types in JSON | Converted to Python types in `build_core`; `json.dumps(payload)` works | M4.1 |
| Station names or query text injected into the page | DOM built with `textContent`; Django auto-escaping in the form | M4.3 |

### 12.2 Project and documentation risks (no test; handled as stated)

| Risk | Handling | Where |
|---|---|---|
| The public OSRM server has no uptime guarantee | Cached routes keep working; `OSRM_BASE_URL` can point at any OSRM server; stated in the README | M6.1 |
| OSRM terms: 1 request per second, identify the app, attribution | Limiter and User-Agent in the client; attribution in the response `meta`, on the map page and in the README | M3.1, M4.3, M6.1 |
| Nominatim terms: 1 request per second, caching, identify the app | Limiter, 30-day cache and User-Agent in the client | M3.3 |
| Station coordinates are city-level | 5-mile corridor; README says markers are approximate | M6.1 |
| Coordinates in Canada or Mexico pass the box test | Accepted; README limitation | M6.1 |
| Route crosses Canada (Detroit → Buffalo) | Works, but no stations are offered on the Canadian stretch; README limitation | M6.1 |
| Tile requests blocked for lack of a Referer | `SECURE_REFERRER_POLICY` setting, confirmed by the M0.3 check | M0.3 |
| GeoNames file changes upstream | The derived file is committed; `build_places` is never needed again | M1.3 |
| Pinned version unavailable | Use the next patch release and record a deviation | M0.2 |
| The builder cannot open a browser | The page tests and the script syntax check are the gate; M6.3 tells the user the page was not seen | M4.3, M6.3 |
| Stations reloaded while a server is running | The server keeps its old in-memory index until it is restarted; stated in the README | M6.1 |

## 13. Submission

**Setup and run (goes into the README):**

```
uv sync
cp .env.example .env
uv run python manage.py migrate
uv run python manage.py load_places
uv run python manage.py load_stations
uv run python manage.py runserver
```

Without `uv`: Python 3.12 or newer, `python -m venv .venv`, activate it, `pip install -r requirements.txt`, then the same `python manage.py` commands.

**Example requests:**

```
curl -s --compressed "http://127.0.0.1:8000/api/route/?start=Chicago,%20IL&finish=Dallas,%20TX"
curl -s --compressed "http://127.0.0.1:8000/api/route/?start=New%20York,%20NY&finish=Los%20Angeles,%20CA"
curl -s --compressed "http://127.0.0.1:8000/api/route/?start=41.85,-87.68&finish=32.79,-96.79"
curl -s --compressed -X POST http://127.0.0.1:8000/api/route/ -H "Content-Type: application/json" -d '{"start": "Seattle, WA", "finish": "Miami, FL"}'
```

Map page: `http://127.0.0.1:8000/map/?start=Chicago,%20IL&finish=Dallas,%20TX`.

**Tests:** `uv run python manage.py test`.

**Deliverables:** the repository with `README.md`, `PLAN.md`, `PROGRESS.md`, the code, `data/us_places.csv`, the Postman collection, and a clean `git log` with one commit per step.

## 14. Reference results from the planning trial (2026-12-07)

Start and finish were resolved from the place table; settings were the defaults (range 500, 10 mpg, $5 stop penalty, 25-mile start zone, 5-mile corridor). Live results will drift a little as OpenStreetMap changes.

| Route | Miles | Stations within 5 mi | Distinct locations | Stops | Start fuel (gal) | Total fuel cost |
|---|---|---|---|---|---|---|
| New York, NY → Los Angeles, CA | 2,799.0 | 370 | 180 | 7 | 0.65 | $864.92 |
| Los Angeles, CA → New York, NY | 2,800.1 | 370 | 180 | 8 | 23.95 | $875.84 |
| Chicago, IL → Dallas, TX | 966.9 | 152 | 66 | 2 | 2.13 | $297.18 |
| Seattle, WA → Miami, FL | 3,304.5 | 344 | 153 | 9 | 0.00 | $1,034.85 |
| Boston, MA → Washington, DC | 439.4 | 122 | 67 | 3 | 1.82 | $148.72 |
| Austin, TX → Houston, TX | 162.6 | 5 | 3 | 1 | 0.00 | $47.67 |
| Los Angeles, CA → Las Vegas, NV | 272.7 | 7 | 2 | 1 | 23.94 | $94.32 |
| San Francisco, CA → Los Angeles, CA | 381.0 | 0 | 0 | none | — | no plan (`no_stations`) |

New York → Los Angeles stops: Palisades Park NJ (mile 6.5, $3.099, 38.90 gal), Youngstown OH (395.5, $3.059, 45.85), Utica IL (854.0, $3.042, 50.00), Henderson NE (1354.0, $2.899, 50.00), Keenesburg CO (1739.5, $3.149, 38.55), Green River UT (2121.0, $3.282, 38.15), North Las Vegas NV (2521.0, $3.282, 17.80).

Local processing time (decode, resample, match, optimise, serialise): 8–38 ms. OSRM call: 0.5–1.1 s.
