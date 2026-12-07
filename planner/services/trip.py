"""Orchestrate location resolution, routing and cost-optimal fuel stops."""

from __future__ import annotations

import hashlib
import time
from typing import Callable

import numpy as np
from django.conf import settings
from django.core.cache import cache

from planner.services.errors import PlannerError
from planner.services.geocoding import ResolvedLocation, resolve_location
from planner.services.geometry import path_miles, resample, decode_polyline
from planner.services.optimizer import FuelPlan, plan_fuel
from planner.services.routing import Route, fetch_route
from planner.services.stations import Candidate, StationIndex, build_candidates, get_station_index, match_stations

ATTRIBUTION = (
    "Route data © OpenStreetMap contributors (ODbL); routing by Project OSRM; "
    "place coordinates © GeoNames (CC BY 4.0)."
)


def _rounded(value: float, digits: int) -> float:
    value = float(value)
    if abs(value) < 0.5 * 10 ** (-digits):
        value = 0.0
    return round(value, digits)


def _g(value: float) -> str:
    return format(float(value), "g")


def _fingerprint() -> tuple:
    planner = settings.FUEL_PLANNER
    return tuple(planner[key] for key in (
        "RANGE_MILES", "MPG", "STOP_PENALTY_USD", "START_ZONE_MILES",
        "CORRIDOR_MILES", "OSRM_BASE_URL", "MAX_SNAP_METERS",
    ))


def _cache_key(start: ResolvedLocation, finish: ResolvedLocation) -> str:
    raw = (
        f"{start.lat:.4f},{start.lon:.4f};{finish.lat:.4f},{finish.lon:.4f}|"
        f"{repr(_fingerprint())}"
    )
    return "trip:v2:" + hashlib.sha1(raw.encode("utf-8")).hexdigest()


def _location_payload(location: ResolvedLocation) -> dict:
    return {
        "query": location.query,
        "name": location.name,
        "lat": float(location.lat),
        "lon": float(location.lon),
        "resolved_by": location.resolved_by,
    }


def _assumptions(width: float) -> dict:
    planner = settings.FUEL_PLANNER
    range_miles = float(planner["RANGE_MILES"])
    mpg = float(planner["MPG"])
    return {
        "max_range_miles": range_miles,
        "miles_per_gallon": mpg,
        "tank_gallons": range_miles / mpg,
        "start_tank": "empty",
        "stop_penalty_usd": float(planner["STOP_PENALTY_USD"]),
        "corridor_miles": float(width),
    }


def _station_payload(candidate: Candidate, index: StationIndex) -> dict:
    """Describe a listed station in degrees and USD per gallon."""
    station = candidate.station
    name, address, city, state = index.info[station]
    return {
        "opis_id": int(index.opis_id[station]),
        "name": name,
        "address": address,
        "city": city,
        "state": state,
        "lat": _rounded(index.lat[station], 5),
        "lon": _rounded(index.lon[station], 5),
        "price_per_gallon": _rounded(candidate.price, 3),
    }


def _stop_payload(stop, candidate: Candidate, index: StationIndex, number: int) -> dict:
    return {
        **_station_payload(candidate, index),
        "stop": number,
        "route_mile": _rounded(candidate.route_mile, 1),
        "off_route_miles": _rounded(candidate.off_route_miles, 1),
        "gallons": _rounded(stop.gallons, 2),
        "cost": _rounded(stop.cost, 2),
        "fuel_on_arrival_gallons": _rounded(stop.arrive_gallons, 2),
        "fuel_after_gallons": _rounded(stop.depart_gallons, 2),
    }


def _no_plan_message(reason: str, candidates: list[Candidate], total_miles: float, width: float) -> str:
    planner = settings.FUEL_PLANNER
    widest = _g(width)
    if reason == "no_stations":
        return f"The price list has no station within {widest} miles of this route, so no fuel plan can be made."
    if reason == "first_station_out_of_range":
        miles = candidates[0].route_mile if candidates else total_miles
        return (
            f"The first listed station is {miles:.1f} miles from the start, beyond the vehicle's "
            f"{_g(planner['RANGE_MILES'])}-mile range."
        )
    return (
        f"The route has a stretch of more than {_g(planner['RANGE_MILES'])} miles with no listed station, "
        "so no fuel plan can be made."
    )


def build_core(route: Route, start_latlon: tuple[float, float], finish_latlon: tuple[float, float]) -> dict:
    """Build the rounded route, fuel plan and GeoJSON map without network access."""
    try:
        decoded = decode_polyline(route.polyline)
        if len(decoded) < 2:
            raise ValueError("route geometry has fewer than two points")
        sample_lat, sample_lon, sample_miles = resample(decoded, route.distance_miles)
    except (ValueError, IndexError, UnicodeError) as exc:
        raise PlannerError(502, "ROUTING_UNAVAILABLE", "The routing service returned an unusable route geometry.") from exc

    index = get_station_index()
    planner = settings.FUEL_PLANNER
    widths = tuple(float(width) for width in planner["CORRIDOR_MILES"])
    widest = max(widths)
    station_idx, route_mile, off_route = match_stations(
        index, sample_lat, sample_lon, sample_miles, widest
    )
    selected_width = widest
    selected_candidates: list[Candidate] = []
    selected_plan: FuelPlan | None = None
    last_reason = "no_stations"
    for width in widths:
        candidates = build_candidates(index, station_idx, route_mile, off_route, width)
        positions = [candidate.route_mile for candidate in candidates]
        prices = [candidate.price for candidate in candidates]
        fuel_plan = plan_fuel(
            positions,
            prices,
            route.distance_miles,
            range_miles=float(planner["RANGE_MILES"]),
            mpg=float(planner["MPG"]),
            stop_penalty=float(planner["STOP_PENALTY_USD"]),
            start_zone_miles=float(planner["START_ZONE_MILES"]),
        )
        last_reason = fuel_plan.reason or last_reason
        if fuel_plan.feasible:
            selected_width = width
            selected_candidates = candidates
            selected_plan = fuel_plan
            break
        if width == widest:
            selected_candidates = candidates

    route_payload = {
        "distance_miles": _rounded(route.distance_miles, 1),
        "duration_hours": _rounded(route.duration_hours, 1),
    }
    line = [[_rounded(lon, 5), _rounded(lat, 5)] for lat, lon in zip(sample_lat, sample_lon)]
    features = [
        {
            "type": "Feature",
            "properties": {"kind": "route", **route_payload},
            "geometry": {"type": "LineString", "coordinates": line},
        },
        {
            "type": "Feature",
            "properties": {"kind": "start"},
            "geometry": {"type": "Point", "coordinates": [_rounded(start_latlon[1], 5), _rounded(start_latlon[0], 5)]},
        },
        {
            "type": "Feature",
            "properties": {"kind": "finish"},
            "geometry": {"type": "Point", "coordinates": [_rounded(finish_latlon[1], 5), _rounded(finish_latlon[0], 5)]},
        },
    ]
    warnings: list[dict[str, str]] = []
    total_gallons = route.distance_miles / float(planner["MPG"])
    if selected_plan is None or not selected_plan.feasible:
        reason = last_reason
        fuel_payload = {
            "feasible": False,
            "reason": reason,
            "stop_count": 0,
            "total_gallons": _rounded(total_gallons, 2),
            "total_fuel_cost": None,
            "start_fuel": None,
            "stops": [],
            "assumptions": _assumptions(widest),
        }
        warnings.append({"code": "NO_FUEL_PLAN", "message": _no_plan_message(reason, selected_candidates, route.distance_miles, widest)})
    else:
        stops = []
        for stop in selected_plan.stops:
            if stop.gallons < 0.005:
                continue
            stops.append(
                _stop_payload(
                    stop,
                    selected_candidates[stop.index],
                    index,
                    len(stops) + 1,
                )
            )
        for stop in stops:
            features.append({
                "type": "Feature",
                "properties": {
                    "kind": "fuel_stop",
                    "stop": stop["stop"],
                    "name": stop["name"],
                    "address": stop["address"],
                    "city": stop["city"],
                    "state": stop["state"],
                    "price_per_gallon": stop["price_per_gallon"],
                    "gallons": stop["gallons"],
                    "cost": stop["cost"],
                },
                "geometry": {"type": "Point", "coordinates": [stop["lon"], stop["lat"]]},
            })
        first_candidate = selected_candidates[selected_plan.stops[0].index]
        price_source = _station_payload(first_candidate, index)
        if not any(stop["opis_id"] == price_source["opis_id"] for stop in stops):
            features.append({
                "type": "Feature",
                "properties": {"kind": "start_fuel_station", **price_source},
                "geometry": {"type": "Point", "coordinates": [price_source["lon"], price_source["lat"]]},
            })
        start_fuel = {
            "station": price_source,
            "gallons": _rounded(selected_plan.start_fuel_gallons or 0.0, 2),
            "cost": _rounded(selected_plan.start_fuel_cost or 0.0, 2),
        }
        total_cost = _rounded(start_fuel["cost"] + sum(stop["cost"] for stop in stops), 2)
        fuel_payload = {
            "feasible": True,
            "reason": None,
            "stop_count": len(stops),
            "total_gallons": _rounded(total_gallons, 2),
            "total_fuel_cost": total_cost,
            "start_fuel": start_fuel,
            "stops": stops,
            "assumptions": _assumptions(selected_width),
        }
        if selected_width != widths[0]:
            warnings.append({
                "code": "CORRIDOR_WIDENED",
                "message": (
                    f"No fuel plan was possible with stations within {_g(widths[0])} miles of the route, "
                    f"so stations up to {_g(selected_width)} miles away were used."
                ),
            })
        first_mile = first_candidate.route_mile
        zone = float(planner["START_ZONE_MILES"])
        if first_mile > zone:
            gallons = first_mile / float(planner["MPG"])
            warnings.append({
                "code": "START_FUEL_ASSUMED",
                "message": (
                    f"The price list has no station within {_g(zone)} miles of the start. The plan assumes "
                    f"{gallons:.1f} gallons on board at departure, priced at the rate listed for "
                    f"{price_source['name']} ({price_source['city']}, {price_source['state']})."
                ),
            })
    return {
        "route": route_payload,
        "fuel_plan": fuel_payload,
        "map": {"type": "FeatureCollection", "features": features},
        "warnings": warnings,
    }


def plan_trip(start_text: str, finish_text: str, map_url_builder: Callable[[str, str], str]) -> dict:
    """Resolve two locations and return a rounded route and fuel plan."""
    started = time.perf_counter()
    index = get_station_index()
    start = resolve_location(start_text, "start")
    finish = resolve_location(finish_text, "finish")
    direct_distance = path_miles(np.asarray([[start.lat, start.lon], [finish.lat, finish.lon]], dtype=float))[-1]
    if direct_distance < 0.1:
        raise PlannerError(422, "SAME_LOCATION", "Start and finish are the same location.")
    key = _cache_key(start, finish)
    core = cache.get(key)
    cache_state = "hit" if core is not None else "miss"
    routing_calls = 0
    if core is None:
        route = fetch_route((start.lat, start.lon), (finish.lat, finish.lon))
        routing_calls = 1
        if route.distance_miles < 0.1:
            raise PlannerError(422, "SAME_LOCATION", "Start and finish are the same location.")
        core = build_core(route, (start.lat, start.lon), (finish.lat, finish.lon))
        cache.set(key, core, timeout=settings.FUEL_PLANNER["ROUTE_CACHE_SECONDS"])
    payload = {
        "start": _location_payload(start),
        "finish": _location_payload(finish),
        "route": core["route"],
        "fuel_plan": core["fuel_plan"],
        "map": core["map"],
        "map_url": map_url_builder(start.query, finish.query),
        "warnings": start.warnings + finish.warnings + core["warnings"],
        "meta": {
            "routing_api_calls": routing_calls,
            "geocoding_api_calls": start.api_calls + finish.api_calls,
            "cache": cache_state,
            "elapsed_ms": int((time.perf_counter() - started) * 1000),
            "attribution": ATTRIBUTION,
        },
    }
    return payload
