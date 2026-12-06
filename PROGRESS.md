# Progress

## Current status
- Current milestone: M2 — Engine
- Current milestone: M4 — API and map
- Current milestone: M5 — Speed and robustness
- Next step: M5.2 Edge cases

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
- M6.1 README with setup, operation, attribution and limitations — 104a523
- M6.2 Postman v2.1 collection with seven requests — 2c307cc + dcdc1ec

## Deviations from the plan

## Blocked

## Milestone self-checks
- M0: Django 6.1.4 is the current PyPI release in the 6.1 line. The project skeleton passes `manage.py check`, migrations, and the settings smoke check. No gaps found.

- M1: Recreated the SQLite database from scratch, ran migrations, loaded 29,540 places and 6,626 stations, and ran the full 10-test suite. Counts and duplicate-price checks match the plan. No gaps found.
- M2: Geometry, station matching and the exact optimizer are implemented. The full 29-test suite passes, including randomized LP comparisons and the speed check. Neither geometry.py nor optimizer.py imports Django.
- M3: OSRM client, recorded fixtures and location resolver are implemented. The full 40-test suite passes with network calls blocked by PlannerTestCase. Fixture distances and the 34,824-point New York geometry match the plan.
- M4: Trip orchestration, API endpoint and map page are implemented. The full suite passes, API and map checks pass, and the inline JavaScript passes Node syntax validation. The map has not been opened in a browser.

- M5: Core processing measured at 0.012–0.030 s for New York to Los Angeles, with 5,599 line points and a 135,884-byte JSON plan. The full 57-test suite passes. Edge cases cover short trips, missing stations, malformed geometry, same-location routing, cache fingerprints and JSON serialization.
