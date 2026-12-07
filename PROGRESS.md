# Progress

## Current status
- Finished: M0–M6 and the must-fix/should-fix review. Nice-to-have items remain outside this pass.

## Done
- M0.1 repository hygiene and initial required files — 61348b7
- M0.2 Python 3.13 environment, pinned dependencies, lockfile and requirements export — 40322d9
- M0.3 Django project, planner app, settings, URLs and environment template — 4ded69e
- M1.1 place-name normalization, state table and network-blocking test base — f11d5d8
- M1.2 Place and FuelStation models, admin and initial migration — 21ed3b1
- M1.3 GeoNames place builder and committed US place table — 02734af
- M1.4 transactional place loader — 7759192
- M1.5 station loader with duplicate-price averaging and rollback checks — 53886de
- M2.1 geometry decoding, distance calculations and resampling — e3d7f37
- M2.2 station index, corridor matching and planner errors — 32eadca
- M2.3 exact fuel optimizer, purchase amounts and randomized LP verification — 1024abd
- M3.1 HTTP limiter, OSRM client, error mapping and request tests — 2244c55
- M3.2 recorded OSRM fixtures and fixture loader — 299f29a
- M3.3 local/coordinate/Nominatim location resolver with caching and tests — 20882e1
- M4.1 trip orchestration, fuel-plan response and GeoJSON map core — d174247
- M4.2 DRF route endpoint, validation and JSON error handling — 7fc187e
- M4.3 Leaflet map page, safe DOM rendering and root redirect — 8c564d8 + 6770fa2
- M5.1 performance budget test and measured route timings — eff3138
- M5.2 named edge case coverage — 8e4f50c
- M6.1 README with setup, operation, attribution and limitations — 104a523 + 4a6c99c
- M6.2 Postman v2.1 collection with seven requests — 2c307cc + dcdc1ec
- M6.3 final verification and fresh-clone run — 35485fb

## Repository cleanup
- M5.2 — 420954d. Three integration suites share the same dataset setup. All 71 tests passed before cleanup and after each milestone. Ruff's F checks, compilation, Django system checks and migration checks passed.
- Tracked Python and map-template source fell from 3,068 to 2,990 nonblank, non-comment-only lines, counting docstrings. Application code fell from 1,946 to 1,890 and tests from 1,047 to 1,025. Generated migration and entrypoint code remained at 75. All 78 net lines came from removing dead or duplicated code. Applying the same Ruff formatter to both Python snapshots for measurement gave a reduction of 84 lines.
- M4.1 — 396ebb9. Fuel summaries now share one response definition and map points share one GeoJSON builder. All 71 tests passed, including sparse and infeasible routes. The HTTP comparison matched the baseline. Chrome verified the map, purchase table and suggestions at desktop and phone widths.
- M3.3 — ffb42f7. Routing and geocoding share the rate-limited GET implementation. Both clients retain independent limiters and error responses. The full 71-test suite passed. A local HTTP comparison matched the original route responses, errors, cache behavior and upstream calls.

## Review fixes
- Map form padding review — 9ce8c7f. Chrome measured 8 px vertical and 12 px horizontal field padding at 390 px and 1440 px viewport widths. The shared Impeccable config suppresses the false positive for this template. The detector rerun was clean and all four map-page tests passed.
- Local place suggestions — 989eb03. All 71 tests passed, including first-letter lookup, state filtering, aliases, empty results and form wiring. Django system and migration checks and the rendered script syntax check passed. Chrome verified keyboard selection, Escape, mobile tap selection, direct address and coordinate entry, and submission of Chicago to Dallas with a $297.17 estimate.
- Driver-first map page — c814455. Verified example and submitted routes, purchase disclosure, marker popup, price-only, no-plan and API-error states in Chrome. Checked phone and desktop layouts; the four visual review findings were resolved. All 67 tests pass.
- Submission documentation — c9ccd0c. Removed the superseded timing note and retained the review with the corrected map verdict. All 67 tests pass; Django system and migration checks are clean.
- Endpoint pointers — 0834295. Chrome verified the finish badge and price-source marker together in Las Vegas.
- M1 marker visibility — 43bc725; S1 sparse-start pricing — 9a77895.
- S2 regression coverage — 071abd8; S3 README corrections — fe070b1.
- S4 linked map attribution — 64211fe; S5 slashless POST alias — 71b565a.
- S6 viewport and endpoint markers — 021bded. Verified the seven-stop New York → Los Angeles route in Chrome at 1440 × 800.
- S7 live measurements and test mapping — 502401c. Final verification: all 66 tests passed; the system check and migration check were clean.
- S1 follow-up — a704fe5. Both sparse California starts were verified over HTTP and in Chrome: the source of the start-fuel price is visible on the map and in the table without counting a purchase.

## Deviations from the plan
- M6.3 — b21b497. The request to push all workspace changes included the existing Gemini hooks and Postman workspace configuration. The hook commands passed shell syntax checks, and the Postman workspace resolves to the committed collection.
- At the user's request, both M4.3 location fields query `GET /api/places/?q=…` for up to eight matches from the local place table as the driver types. This reuses the loaded city names and requires no new dependency or external service.
- At the user's request, M4.3 now groups the form and estimates in a desktop rail and places the summary before the map on phones. Purchase details use native disclosure. `PRODUCT.md` records the driver-first brief for the requested Impeccable workflow; neither the API nor its dependencies changed.
- At the reviewed revision, the M4 trip/API checks, M5 traceability and timing records, and parts of the M6 README were incomplete. S2, S3 and S7 close those gaps. The map previously used a minimum height and unlinked attribution; S4 and S6 restore the planned behavior.
- Endpoint coordinates in the response's `start` and `finish` objects retain resolver precision rather than being rounded to five decimals (nice-to-have N5).
- The build used extra bookkeeping/follow-up commits rather than exactly one per step. Small additions included the shared request logger, numeric response validation helper and a non-positive trip length test.
- S5 adds an unnamed slashless route alias without changing the named canonical URL.
- Review S1: when no station is within `START_ZONE_MILES`, the optimizer may choose any station within one tank instead of forcing the nearest station; response stops buying under 0.005 gallons are omitted and the warning names the priced station.
- On request, feasible plans now include `start_fuel.station`. A station used only for pricing has its own unnumbered GeoJSON feature. The trip cache key was versioned so older cached plans cannot omit this information.

## Blocked

## Live HTTP timings (M5.1)
New York, NY → Los Angeles, CA on 2026-12-07, local development server, compressed HTTP response, empty temporary file cache. After opening the map page, the first API call took **1.211 s** (miss; one OSRM call of 1.124 s) and the immediate repeat **0.0126 s** (hit; zero OSRM calls). With a completely fresh process and no map-page warmup, the pair took 1.503 s and 0.0123 s. These are end-to-end times, not the isolated core measurements below.

## Runtime case coverage (M5.2)
Each row follows one case in `PLAN.md` §12.1, in order. References are `module.test_method` under `planner/tests/`.

| Runtime case | Named regression tests |
|---|---|
| OSRM server down, slow or rate-limiting | `test_routing.test_upstream_errors` |
| Calls spaced out | `test_routing.test_min_interval` |
| OSRM snaps a far-off point to a road | `test_routing.test_snap_distances_are_checked` |
| No drivable route (for example to Hawaii) | `test_api.test_routing_errors` |
| OSRM answers with a route line that cannot be decoded | `test_edge_cases.test_route_geometry_decode_failure_is_routing_unavailable` |
| No station near the route (San Francisco → Los Angeles) | `test_trip.test_san_francisco_los_angeles_has_no_fuel_plan` |
| First station far from the start (Los Angeles → anywhere) | `test_trip.test_los_angeles_las_vegas_assumes_start_fuel` |
| A stretch over 500 miles without stations | `test_optimizer.test_infeasible_reasons` |
| Canadian rows | `test_loaders.test_duplicates_non_us_bad_prices_and_padded_city` |
| Duplicate station IDs with different prices | `test_loaders.test_duplicates_non_us_bad_prices_and_padded_city` |
| Several stations in one city share coordinates | `test_stations.test_cheapest_colocated_station` |
| Price ties and co-located stations in the optimiser | `test_optimizer.test_subset_oracle_with_colocated_stations_and_price_ties` |
| City typed without a state | `test_geocoding.test_local_forms_and_state_guess` |
| Unknown place, typo, or non-US place | `test_geocoding.test_not_found_is_cached`; `test_geocoding.test_remote_outside_usa` |
| Nominatim down or slow | `test_geocoding.test_geocoder_errors_are_not_cached` |
| Repeated geocoder lookup | `test_geocoding.test_geocoder_success_and_cache`; `test_geocoding.test_not_found_is_cached` |
| Start equals finish, or a route under 0.1 mile | `test_trip.test_same_location_is_rejected_before_routing`; `test_edge_cases.test_routing_distance_under_point_one_is_same_location` |
| Very short trip (a few miles) | `test_edge_cases.test_short_trip_with_station_has_small_plan`; `test_edge_cases.test_short_trip_without_near_station_reports_no_stations` |
| Blank, missing or over-long inputs; malformed JSON; unsupported body type; wrong method | `test_api.test_validation`; `test_api.test_errors_and_methods` |
| Station table empty (loader not run) | `test_api.test_no_stations` |
| Large payload | `test_performance.test_new_york_route_processing_budget`; `test_api.test_gzip_response` |
| Stale cache after reloading stations or changing settings | `test_loaders.test_load_clears_cached_results`; `test_edge_cases.test_cache_key_changes_when_planner_setting_changes` |
| Tests reaching the network | `test_base.test_real_request_fails` |
| NumPy types in JSON | `test_edge_cases.test_json_serialization_contains_no_numpy_scalars` |
| Station names or query text injected into the page | `test_map_page.test_root_redirects_and_query_is_escaped`; `test_map_page.test_map_page_assets_and_form` |

## Milestone self-checks
- M0: Django 6.1.4 is the current PyPI release in the 6.1 line. The project skeleton passes checks and migrations.
- M1: A clean database loaded 29,540 places and 6,626 stations. Counts and duplicate-price checks match the plan.
- M2: Geometry, station matching and the exact optimizer pass randomized LP comparisons and the speed check. Geometry and optimizer have no Django imports.
- M3: OSRM client, recorded fixtures and location resolver pass with all test network calls blocked. Fixture distances and the 34,824-point New York geometry match the plan.
- M4: Trip orchestration, API endpoint and map page pass the full automated checks. Inline JavaScript passes `node --check`. The map was not opened in a browser, so visual behavior is verified by automated page tests and script syntax only.
- M5: New York to Los Angeles core processing measured 0.012–0.030 seconds, with 5,599 line points and a 135,884-byte plan. The full 57-test suite passes.
- M6: PyPI remains at Django 6.1.4. A fresh clone completed `uv sync`, migrations, both data loaders and all 57 tests. Clone API checks gave one routing call and a cache miss on the first Chicago to Dallas request, then zero routing calls and a cache hit on the repeat. All four documented examples were exercised twice in the clone with the same 1-to-0 miss-to-hit transition. The clone map page returned 200 and the root returned 302 to `/map/`. The browser visual check was not available.
