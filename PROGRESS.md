# Progress

## Current status
- Current milestone: M6 — Submission complete
- Next step: final clean-status check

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

## Deviations from the plan
- Review S1: when no station is within `START_ZONE_MILES`, the optimizer may choose any station within one tank instead of forcing the nearest station; response stops buying under 0.005 gallons are omitted and the warning names the priced station.

## Blocked

## Milestone self-checks
- M0: Django 6.1.4 is the current PyPI release in the 6.1 line. The project skeleton passes checks and migrations.
- M1: A clean database loaded 29,540 places and 6,626 stations. Counts and duplicate-price checks match the plan.
- M2: Geometry, station matching and the exact optimizer pass randomized LP comparisons and the speed check. Geometry and optimizer have no Django imports.
- M3: OSRM client, recorded fixtures and location resolver pass with all test network calls blocked. Fixture distances and the 34,824-point New York geometry match the plan.
- M4: Trip orchestration, API endpoint and map page pass the full automated checks. Inline JavaScript passes `node --check`. The map was not opened in a browser, so visual behavior is verified by automated page tests and script syntax only.
- M5: New York to Los Angeles core processing measured 0.012–0.030 seconds, with 5,599 line points and a 135,884-byte plan. The full 57-test suite passes.
- M6: PyPI remains at Django 6.1.4. A fresh clone completed `uv sync`, migrations, both data loaders and all 57 tests. Clone API checks gave one routing call and a cache miss on the first Chicago to Dallas request, then zero routing calls and a cache hit on the repeat. All four documented examples were exercised twice in the clone with the same 1-to-0 miss-to-hit transition. The clone map page returned 200 and the root returned 302 to `/map/`. The browser visual check was not available.
