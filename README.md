# Fuel Route Planner

Fuel Route Planner is a Django 6.1.4 API checked on December 7, 2026. It accepts two US locations, fetches one OSRM driving route, and chooses cost-effective fuel stops using the supplied fuel-price file. It returns route geometry, fuel quantities, costs, warnings, cache metadata, and a GeoJSON map.

On `/map/`, type a city in either field to see matching US places. Choose one by clicking, tapping, or using the arrow keys and Enter. You can also enter coordinates or an address directly, or try an example route. The map shows the drive and numbered stops. The summary gives the next fuel stop and total fuel cost. Open **Fuel breakdown** for gallons, prices and costs by station, including the fuel assumed on board at departure.

## Requirements and setup

Python 3.13 and `uv` are used by the checked workflow. From a clean checkout:

```sh
uv sync
cp .env.example .env
uv run python manage.py migrate
uv run python manage.py load_places
uv run python manage.py load_stations
```

Without `uv`, use Python 3.12 or newer:

```sh
python3.13 -m venv .venv
. .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
python manage.py migrate
python manage.py load_places
python manage.py load_stations
python manage.py runserver
```

Start the server with `uv run python manage.py runserver` in the `uv` setup, or `python manage.py runserver` in the `pip` setup, then open `http://127.0.0.1:8000/map/`.

## API examples

```sh
curl -s --compressed "http://127.0.0.1:8000/api/route/?start=Chicago,%20IL&finish=Dallas,%20TX"
curl -s --compressed "http://127.0.0.1:8000/api/route/?start=New%20York,%20NY&finish=Los%20Angeles,%20CA"
curl -s --compressed "http://127.0.0.1:8000/api/route/?start=41.85,-87.68&finish=32.79,-96.79"
curl -s --compressed -X POST http://127.0.0.1:8000/api/route/ -H "Content-Type: application/json" -d '{"start": "Seattle, WA", "finish": "Miami, FL"}'
```

A typical Chicago to Dallas response reports about 966.9 miles, 17.0 hours, two stops, 96.69 gallons, and about `$297.17` in fuel cost. The full response also includes the route line and GeoJSON stop features.

Trimmed response shape:

```json
{"route":{"distance_miles":966.9,"duration_hours":17.0},"fuel_plan":{"feasible":true,"stop_count":2,"total_gallons":96.69,"total_fuel_cost":297.17},"meta":{"routing_api_calls":1,"cache":"miss"}}
```

## Inputs

Both `start` and `finish` accept `City, ST`, `City ST`, a bare city name, `lat,lon` coordinates, or a free-text address. City names and coordinates resolve locally with no geocoding call. If the local place table cannot resolve an input, the service makes one Nominatim fallback call for that location and caches the result for 30 days. An uncached route therefore makes one OSRM call plus zero, one, or two geocoding calls; a cached route makes no external calls.

## How it works

1. Validate the two request fields.
2. Load the process-local station index and resolve coordinates from the offline place table, using Nominatim only as a fallback.
3. Use cached route results when the coordinate and settings fingerprint match.
4. On a miss, make one OSRM request for distance, duration, snap distances, and an encoded full route line.
5. Decode and resample the line into evenly spaced route-mile samples.
6. Match station coordinates to the route with a spherical KD-tree.
7. Try the 5, 10, and 25 mile corridors and run the exact fuel optimizer.
8. Build rounded fuel, warning, and GeoJSON response fields and cache the core result.
9. Add request-specific location, map URL, and metadata fields.

One OSRM call is enough because its full response contains both the distance and complete route geometry. Station coordinates and prices are local, so the normal request does not need a station or geocoding call; only an unresolved input uses Nominatim.

## Assumptions

On a feasible route, `fuel_plan.start_fuel.station` identifies the listed station used to price fuel already on board: its OPIS ID, name, address, city, state, coordinates and price per gallon. If the vehicle buys no fuel there, the map shows it as a separate `start_fuel_station` ($) rather than a numbered stop. A trip can therefore have a fuel cost and zero refueling stops.

The tank starts empty. Start fuel is the amount needed to reach the first selected station and is charged at that station's price. The optimizer adds a `$5` stop penalty to discourage unnecessary stops. Set `FUEL_STOP_PENALTY_USD=0` to remove it. The default corridor is 5 miles, widening to 10 and 25 only when necessary. Station coordinates are city-level postal-place means. Duplicate OPIS IDs use the mean of their valid price rows. Canadian rows are skipped.

## Configuration

Optional `.env` variables are `DJANGO_DEBUG`, `DJANGO_SECRET_KEY`, `DJANGO_ALLOWED_HOSTS`, `OSRM_BASE_URL`, `FUEL_STOP_PENALTY_USD`, `GEOCODER_FALLBACK_ENABLED`, and `HTTP_USER_AGENT`. There are no API keys.

## Performance

Measured locally on the recorded New York to Los Angeles route, core processing took 0.012–0.030 seconds, the resampled line had 5,599 points, and the serialized plan was 135,884 bytes. In a fresh clone, cold end-to-end requests took 0.38–0.83 seconds for Chicago → Dallas, 1.20–2.22 seconds for New York → Los Angeles, and 2.25–2.38 seconds for Seattle → Miami. Warm end-to-end requests took about 10 ms, 13 ms, and 13 ms respectively.

## OSRM and attribution

OSRM and OpenStreetMap provide the free, keyless routing and map services. Nominatim provides the free, keyless fallback geocoder for inputs the local table cannot resolve. The client identifies itself, spaces upstream calls by one second, caches results, and makes no retry call. Public OSRM has reasonable non-commercial-use terms and no uptime guarantee. Responses and the map credit OpenStreetMap contributors and Project OSRM. Place coordinates come from GeoNames, licensed CC BY 4.0.

## Tests

```sh
uv run python manage.py check
uv run python manage.py makemigrations --check --dry-run
uv run python manage.py test
```

The test suite blocks real HTTP requests and uses recorded fixtures. It covers normalization, loaders, geometry, station matching, optimizer LP comparisons, routing and geocoding failures, trip planning, API protocols, map rendering, performance, and runtime edge cases.

## Limitations

The public OSRM server has no uptime guarantee. Routes remain available from the cache while entries are valid. The corridor and station coordinates are approximate, and the US boundary check is a geographic box. California has only eight listed stations, all in the far south-east, so San Francisco → Los Angeles returns a route with no fuel plan or fuel cost. Routes crossing Canada have no Canadian fuel rows. Reloading stations while a server is running requires restarting the server so its in-memory index is refreshed. `build_places` is a one-time data-generation command and its derived CSV is committed.

## Data and files

The supplied price file is `data/fuel-prices-for-be-assessment.csv`. The derived `data/us_places.csv` and its source details are documented in `data/README.md`. The Postman v2.1 collection is `docs/fuel-route.postman_collection.json`.
