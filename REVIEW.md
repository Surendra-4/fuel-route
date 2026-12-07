# Review of the finished project

Originally reviewed 2026-12-07 at commit `f92b811`. Measurements and findings describe that revision; completion notes record the subsequent fixes.

## Summary

The original review verified every requirement in `ASSIGNMENT.md` by running the project. All eight must-fix and should-fix findings are now addressed; the nice-to-have list was not part of this pass.

- **Must fix (0):** M1 is done. The start, finish and fuel-stop markers now render as visible, centered map markers with distinct endpoint colors.
- **Should fix (0):** S1–S7 are done.
- **Nice to have (12):** small code-quality and polish items.

## How this was checked

- Fresh clone, then the README's `uv` steps exactly as written. A second fresh clone for the README's `pip` steps.
- `manage.py check`, `makemigrations --check --dry-run` and the full test suite (57 tests) in both clones.
- About 180 live requests against the running server. Routing calls were counted by a small logging proxy placed in front of the OSRM server, so the count does not depend on what the app reports about itself.
- Response times measured with the cache cleared before each cold request.
- The map page opened in headless Chrome and screenshotted in six states: a mid-length route, a coast-to-coast route, a route with no fuel plan, an error, the empty page and a zoomed-in short trip.
- Independent recomputation: the station table rebuilt from the price file and compared row by row; the optimiser compared with a separate brute-force solver on 500 new random cases; every live response checked for arithmetic consistency.

## 1. Requirements

| Requirement (from `ASSIGNMENT.md`) | Met | Evidence |
|---|---|---|
| API takes start and finish locations within the USA | Yes | `GET` and `POST` (JSON, URL-encoded form, multipart form) all return 200. `City, ST`, `City ST`, a bare city, `lat,lon` and free-text addresses all resolve. A point in London returns 422 `OUTSIDE_USA` |
| Return a map of the route | Yes | `/map/` draws the GeoJSON route, endpoints, and purchase stops. M1 and S6 fixed marker visibility and overlap; S1 adds a price-source marker when no fuel is bought at the pricing station. Verified in Chrome. |
| Optimal fuel stops, cost-effective by price | Yes | The optimiser matched an independent brute-force solver on 500 random cases with 0 differences. New York → Los Angeles costs $864.92 against $956.56 for the same gallons at the average station price. One weakness in sparse areas: see S1 |
| 500-mile range, multiple fuel-ups shown | Yes | No leg exceeded 500 miles and the tank never exceeded 50 gallons in any response. New York → Los Angeles has 7 stops, Seattle → Miami 9 |
| Total money spent at 10 mpg | Yes | `total_gallons` equals distance ÷ 10 in every response (2,799.0 miles → 279.90 gallons). Each cost equals gallons × price and the total equals the sum of its parts |
| Use the supplied price file | Yes | The station table has 6,626 stations and matches my own rebuild from the file exactly: prices, row counts, names, coordinates. Every stop's price equals the file's mean for that station |
| A free API for map and routing | Yes | OSRM public server with no key; requests carry only four query parameters and a User-Agent. Map tiles come from OpenStreetMap |
| Latest stable Django | Yes | Django 6.1.4 is installed and is the latest release on PyPI today |
| Return results quickly | Yes | Repeat requests take about 10–13 ms. First requests take 0.4–2.4 s, of which all but 30–100 ms is the one OSRM call. Figures in section 2 |
| One call ideal, two or three acceptable | Yes | Exactly one routing call per uncached request and none on a repeat, confirmed by the proxy. A free-text address adds one geocoder call per location, so three at most |
| Price file is in `data/` | Yes | `FUEL_CSV_PATH` points at `data/fuel-prices-for-be-assessment.csv` and the loader read 8,151 rows from it |

## 2. Measurements

### Response time

Fresh clone, `runserver`, `DEBUG=1`, this machine. Each cold figure is three runs with the cache cleared first. "OSRM call" is the app's own log of the upstream request.

| Route | Cold, end to end | Of which OSRM call | Warm, end to end (median of 15) | Response size (gzipped) |
|---|---|---|---|---|
| Chicago, IL → Dallas, TX (967 mi) | 0.38–0.83 s | 0.34–0.75 s | 10 ms | 44 KB (15 KB) |
| New York, NY → Los Angeles, CA (2,799 mi) | 1.20–2.22 s | 1.12–2.15 s | 13 ms | 124 KB (41 KB) |
| Seattle, WA → Miami, FL (3,305 mi) | 2.25–2.38 s | 2.17–2.30 s | 13 ms | 146 KB (49 KB) |

- The app's own work on a cold coast-to-coast request is about 25 ms when each stage is timed in isolation: decode 1 ms, resample 1 ms, station matching 2 ms, optimiser 2 ms, building the response 5 ms, cache write 5 ms, JSON 3 ms, gzip 5 ms. The rest of the 30–100 ms seen live is request handling and first-use overhead.
- OSRM's latency varied by a factor of two between runs of the same route. That is outside the project's control.
- 30 warm requests sent 10 at a time all hit the cache and made no external call.

### External calls per request

| Request | Routing calls (proxy count) | Geocoder calls | Total |
|---|---|---|---|
| `Chicago, IL` → `Dallas, TX`, first time | 1 | 0 | 1 |
| The same request again | 0 | 0 | 0 |
| `41.85,-87.68` → `32.79,-96.79` | 1 | 0 | 1 |
| `Times Square` → `Dallas, TX` | 1 | 1 | 2 |
| `350 5th Ave, New York, NY` → `1600 Pennsylvania Ave NW, Washington, DC` | 1 | 2 | 3 |
| The same two addresses again | 0 | 0 | 0 |
| An unknown place, then the same again | 0 | 1, then 0 | 1, then 0 |

Across the proxied run, 16 uncached route requests produced exactly 16 routing calls, spaced at least one second apart.

## 3. Code against PLAN.md

**Matches.** Models, settings, URLs, error codes and bodies, the request flow and its order, the cache key, the corridor widening, the warnings and their wording, the loaders and their counts, and the response shape all follow the plan. The four reference routines (`normalize_place`, `decode_polyline`, `choose_stops`, `fill_amounts`) are byte-identical to the plan's text. `PLAN.md` and `AGENTS.md` were not edited during the build.

**Missing.**

- Tests the plan's steps M4.1 and M4.2 list (details in S2). The recorded fixtures `osrm_sf_la.json` and `osrm_la_vegas.json` are never used by any test.
- `PROGRESS.md` records: the table 12.1 → test mapping (M5.2) and the live coast-to-coast cold and warm timings (M5.1). Details in S7.
- README content the plan's M6.1 lists: what the two inputs accept, and the geocoder fallback with its call count. Details in S3.

**Different.**

- The `© OpenStreetMap contributors` attribution is plain text; the plan (section 3.5) has it link to the copyright page. See S4.
- `start` and `finish` coordinates are not rounded to 5 decimals; a geocoded start returned `40.7570095`. See N5.
- `#map` has a `min-height` instead of the explicit `height` the plan asked for. It displays, but see S6.
- The README's live timings are for Chicago → Dallas; the plan asked for New York → Los Angeles.
- 28 commits for 22 steps. The extra ones are progress notes and small follow-ups, which is harmless.

**Added.** Nothing beyond the plan in features. Small helpers only: `log_request()` in `http.py`, `_is_number()` in `routing.py`, and one extra optimiser test for a non-positive trip length.

## 4. Findings

### Must fix

**M1. Map markers are unstyled and almost invisible — DONE**
- File: `planner/templates/planner/map.html`, lines 32 and 150.
- Problem: the CSS styles `.leaflet-div-icon`, but the markers are created with `className: "route-marker"`, which replaces that class. In a real browser the start, finish and every stop appear as bare 12-pixel black characters with no background, drawn up and to the left of the true point. On the New York → Los Angeles map the seven stops are easy to miss entirely.
- Fix: change the selector on line 32 to `.route-marker`, and add `display: flex; align-items: center; justify-content: center;` so the label sits in the middle of the 30-pixel circle. Give A and B a different colour from the numbered stops. Then open the page in a browser and look.
- Done: focused map tests pass, and a Chrome screenshot confirms the markers are visible and centered.

### Should fix

**S1. Trips that start where the price list has no stations get a poor first stop — DONE**
- Follow-up: `start_fuel.station` preserves the pricing station even when no purchase is made there. Verified Los Angeles → Las Vegas ($91.50) and San Diego → El Centro ($48.34) over HTTP and in Chrome: both have zero refueling stops, a separate $ map marker, and the station name and price in the start-fuel row.
- File: `planner/services/optimizer.py`, line 180 (`zone_limit`), following `PLAN.md` section 7.5. The code is faithful to the plan; the weakness is in the plan's rule.
- Problem: when no station lies in the first 25 miles, the first station on the route is forced as the first stop and all fuel burned before it is charged at its price, however expensive it is. I re-ran the project's own optimiser with the first stop free to be any station within one tank:

  | Route | As built | First stop free | Difference |
  |---|---|---|---|
  | San Diego, CA → El Centro, CA | $68.75, stopping at the dearest station in the file ($6.399, Jacumba) | $48.34 | $20.41 (30%) |
  | Los Angeles, CA → New York, NY | $875.84, 8 stops | $870.93, 7 stops | $4.91 and one stop |
  | Los Angeles, CA → Las Vegas, NV | $94.32 | $91.50 | $2.82 |

- A second symptom of the same rule: San Diego, CA → Jacumba, CA returns a "fuel stop" at the destination that buys 0.00 gallons for $0.00.
- This affects starts in California, Alaska and other thin areas, and Los Angeles is a likely city for a reviewer to try.
- Fix: when the start zone is empty, let the optimiser choose its first stop from every station reachable on the first tank (`zone_limit = range_miles`) instead of forcing the nearest. With that change a stop at the destination that buys nothing becomes more common (it happens on the two short routes above), so also leave a stop out of `stops` when it buys under 0.005 gallons and name the station whose price was used in the `START_FUEL_ASSUMED` message. Add both shapes as tests. This changes a rule in `PLAN.md`, so it needs your say-so first.
- Done: the optimizer now selects among all stations reachable on the first tank when the start zone is empty; zero-purchase stops are omitted from the response and the warning names the station whose price is used. Optimizer, trip, and edge-case tests pass. This is an intentional deviation from `PLAN.md`, authorized by the requested review fix.

**S2. Tests the plan called for are missing — DONE**
- Files: `planner/tests/test_trip.py`, `planner/tests/test_api.py`.
- Problem: the suite passes, but these planned checks were never written. I ran each by hand and the code passes them, so this is about regression safety and matching the plan.
  - No `assert_plan_invariants` helper: nothing at trip level asserts that gallons add up, cost = gallons × price, the total equals its parts, legs stay under 500 miles, the tank stays within 0–50 gallons, each price equals the stored price, or the line is `[lon, lat]`.
  - San Francisco → Los Angeles (no stations) and Los Angeles → Las Vegas (start fuel assumed) are untested although their fixtures are committed.
  - Chicago → Dallas lacks the stop-count range, the cost range, the "cheaper than the average price" check, the first-stop-within-25-miles check and `geocoding_api_calls == 0`.
  - API level: `Content-Type`, the `map_url` value, 422 `LOCATION_NOT_FOUND`, 504 `ROUTING_TIMEOUT`, 422 `NO_ROUTE` and the gzip header are untested.
- Fix: add them as written in `PLAN.md` steps M4.1 and M4.2.
- Done: added the trip invariant helper and fixture cases for Chicago → Dallas, New York → Los Angeles, San Francisco → Los Angeles, and Los Angeles → Las Vegas, plus the planned API contract, error, and gzip assertions. The focused trip and API suites pass.

**S3. README gaps and one inaccurate claim — DONE**
- File: `README.md`.
- Problem:
  - It never says what `start` and `finish` accept (`City, ST`, `City ST`, a bare city, `lat,lon`, or any address).
  - It never mentions the Nominatim fallback. "How it works" says coordinates come from the offline table, so a reviewer who types an address will see two or three external calls with no explanation.
  - "Limitations" omits the most likely surprise: California has 8 stations, all in the far south-east, so San Francisco → Los Angeles returns a route with no fuel plan and no cost.
  - "A warm cache request took about 0.002 seconds" is the time inside the planner. End to end over HTTP it is about 0.010 s.
  - The `pip` block never copies `.env.example` and the only start command shown uses `uv`.
- Fix: add an "Inputs" section with the five forms and the call count for each; name Nominatim under attribution; add the sparse-coverage limitation with the San Francisco example; correct the warm figure and add the coast-to-coast timings from section 2; add `cp .env.example .env` and `python manage.py runserver` to the `pip` block.
- Done: README now documents all input forms and fallback call counts, sparse California coverage, end-to-end timings, both setup paths, and Nominatim attribution. `check` and the map-page tests pass.

**S4. OpenStreetMap attribution has no link — DONE**
- File: `planner/templates/planner/map.html`, line 75.
- Problem: the tile attribution reads `© OpenStreetMap contributors` as plain text. The plan and OpenStreetMap's attribution guidance expect a link to the copyright page.
- Fix: `&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors`.
- Done: linked attribution is present in the map page and covered by the focused map-page test.

**S5. `POST /api/route` without the trailing slash returns an HTML 500 — DONE**
- Files: `planner/urls.py`, `config/settings.py`.
- Problem: with `DEBUG=1`, which is what the README sets up, Django raises a `RuntimeError` and returns a 69 KB HTML error page. With `DEBUG` off it answers 301 and the client loses the body. `GET` without the slash redirects correctly.
- Fix: accept both forms, for example `re_path(r"^api/route/?$", ...)`, and add a test.
- Done: the route URL accepts both slash forms and the API regression test confirms a 200 JSON response for no-slash POST.

**S6. Map page layout on long routes, and overlapping markers — DONE**
- Follow-up: pointers connect the offset A/B badges to their actual coordinates. Confirmed in Chrome with B and the Las Vegas price marker at the same location.
- Verified with the map/API tests, JavaScript syntax check, and the seven-stop New York → Los Angeles route in Chrome at 1440 × 800. The route fits in the viewport and stop 1 is readable below A.
- File: `planner/templates/planner/map.html`, lines 17–19 and 147–155.
- Problem: the map only has a `min-height`, so it stretches to the height of the sidebar. With seven stops the page becomes taller than the window, the route is fitted to the oversized map, and scrolling the table scrolls the map away. Separately, when the first stop is in the start city both markers sit on the same point and their labels overprint ("A" on top of "1").
- Fix: `main { height: calc(100vh - 64px); }`, `#map { height: 100%; }`, `aside { overflow-y: auto; }`. Draw A and B with a different shape or a small offset and a higher `zIndexOffset`.

**S7. `PROGRESS.md` is missing records the plan required — DONE**
- Recorded live cold/warm HTTP timings, deviations, completion status, and named tests for all 25 cases in §12.1. Verified the case order and test references against the files. All 66 tests pass; Django reports no system issues or pending migrations.
- File: `PROGRESS.md`.
- Problem: there is no table 12.1 → test mapping (step M5.2) and no live New York → Los Angeles cold and warm timings (step M5.1). "Next step" still says "final clean-status check". "Deviations" is empty although the differences in section 3 exist.
- Fix: add the mapping and the timings, set the status to finished, and list the deviations.

### Nice to have

**N1. Unused imports and one unused variable**
- Files: `planner/services/trip.py:263` (`index` is assigned and never used), `planner/views.py:6` (`HttpResponse`), and 13 unused imports across `test_api.py`, `test_edge_cases.py`, `test_geocoding.py`, `test_map_page.py`, `test_routing.py`, `test_trip.py`.
- Fix: delete them. In `trip.py` call `get_station_index()` without assigning.

**N2. One test depends on the working directory**
- File: `planner/tests/test_map_page.py:15`.
- Problem: `open("planner/templates/planner/map.html")` fails when the tests are run from any directory other than the repo root (confirmed), and the file is never closed.
- Fix: build the path from `settings.BASE_DIR` and use `Path.read_text()`.

**N3. Hard-to-read tests**
- Files: `planner/tests/test_api.py:41`, `:48`, `:58`; `planner/tests/test_routing.py:41`, `:45`.
- Problem: several cases are packed into single lines of up to 140 characters, one with two statements joined by a semicolon.
- Fix: one case per line, or `subTest` over a list.

**N4. The route line is rounded point by point in Python**
- File: `planner/services/trip.py:163`.
- Problem: this loop takes 5 ms of the 12 ms `build_core` spends on a coast-to-coast route.
- Fix: `np.round(np.column_stack((sample_lon, sample_lat)), 5).tolist()` does the same in 0.4 ms.

**N5. `start` and `finish` coordinates are not rounded**
- File: `planner/services/trip.py:53–60`.
- Fix: round `lat` and `lon` to 5 decimals as the plan's section 6.2 says.

**N6. Small looseness in the two clients**
- Files: `planner/services/routing.py:46`, `planner/services/geocoding.py:207`.
- Problem: `_is_number` accepts `NaN` and infinity as a distance. The "not found" check compares the cached value with the same dictionary twice.
- Fix: add `math.isfinite`; keep one comparison.

**N7. `O'Fallon, MO` is not found locally**
- File: `planner/services/textnorm.py` (the plan's `normalize_place`).
- Problem: the postal spelling is `O Fallon`, so the typed form with an apostrophe falls through to the geocoder. It still works, at the cost of one extra call.
- Fix: add `o` to the joined prefixes (`mc|mac|de|la|le|el|du|o`) and a test. This edits a routine fixed by `PLAN.md`, so it needs your say-so.

**N8. `settings.py` leftovers**
- File: `config/settings.py`.
- Problem: generated comments and single-quoted blocks sit beside the hand-written double-quoted ones; the unused `MAILERS` block makes `check --deploy` report an error; `SECRET_KEY` is random per process unless set, which would break sessions across workers.
- Fix: remove `MAILERS` and the generated comments, use one quote style, and note in the README that `DJANGO_SECRET_KEY` must be set outside local use.

**N9. `_http_get` is written twice**
- Files: `planner/services/routing.py:24–39`, `planner/services/geocoding.py:36–51`.
- Fix: move one implementation that takes the limiter as an argument into `planner/services/http.py`, and keep thin module-level wrappers so the tests can still patch them.

**N10. Page wording in edge states**
- File: `planner/templates/planner/map.html`, lines 57 and 174–177.
- Problem: the "Warnings" heading shows above an empty list; the status reads "Route ready" when there is no fuel plan; an HTML error response is reported as "Could not reach the server."
- Fix: hide the heading when there are no warnings; say "Route found, no fuel plan"; show the HTTP status when the body is not JSON.

**N11. A cache failure becomes a 500**
- File: `planner/services/trip.py:270` and `:279`, `planner/services/geocoding.py`.
- Problem: a full disk or an unwritable `.cache/` would fail the whole request.
- Fix: wrap cache reads and writes so the request continues without the cache.

**N12. Conventions from `AGENTS.md` not fully followed**
- Files: `planner/services/textnorm.py` (`normalize_place` has no docstring), `planner/services/errors.py`, `planner/services/http.py` (`MinInterval.__init__` has no type hints), and 12 lines over 120 characters.
- Fix: add the docstrings and hints; wrap the long lines.

## 5. Checked and found correct

- Setup from a fresh clone by both README routes: 29,540 places and 6,626 stations loaded; 57 tests pass; no pending migrations.
- Error handling, each verified live: missing, blank and over-long inputs (400 with the field named); same place twice (422); out-of-range and non-US coordinates (422); unknown place (422, then served from cache); malformed JSON (400); XML body (415); `PUT` (405).
- Routes with no drivable path (Honolulu → Hilo, a point in the Atlantic) return 422 `NO_ROUTE`.
- Routes with no stations (San Francisco → Los Angeles, Anchorage → Fairbanks) return 200 with the route, the map and a clear warning.
- A 4.9-mile trip, a route through Canada (Detroit → Buffalo), and a start in Toronto all behave as the plan describes.
- With the routing server refusing connections the API answers 502 in 30 ms; with it unreachable, 504 after 3.1 s. Neither produced a traceback.
- The page escapes query text, uses no `innerHTML`, and showed no console errors in any of the six states.
- No secret is committed; `.env`, the database, the cache and the virtual environment are untracked.

## Not checked

- Importing the Postman collection into the Postman app (its JSON and the seven request URLs were checked).
- Clicking a marker to open its popup (the popup code was read, not exercised).
- The phone-width layout. Headless Chrome cannot lay a page out narrower than 500 pixels, so my narrow capture was inconclusive.
- Windows, and browsers other than Chrome.
