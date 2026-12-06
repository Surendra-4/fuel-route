"""OSRM route client returning route distances and encoded geometry."""

from dataclasses import dataclass
from numbers import Real
import time

import requests
from django.conf import settings

from planner.services.errors import PlannerError
from planner.services.http import MinInterval, log_request, session

_limiter = MinInterval(lambda: settings.FUEL_PLANNER["ROUTING_MIN_INTERVAL_SECONDS"])


@dataclass(frozen=True)
class Route:
    distance_miles: float
    duration_hours: float
    polyline: str
    snap_metres: tuple[float, float]


def _http_get(url, params, timeout):
    """Perform one logged OSRM HTTP request."""
    _limiter.wait()
    started = time.perf_counter()
    try:
        response = session.get(
            url,
            params=params,
            timeout=timeout,
            headers={"User-Agent": settings.FUEL_PLANNER["HTTP_USER_AGENT"]},
        )
    except Exception:
        log_request(url, "failed", started)
        raise
    log_request(url, response.status_code, started)
    return response


def _unavailable(message="Routing service is unavailable."):
    return PlannerError(502, "ROUTING_UNAVAILABLE", message)


def _is_number(value) -> bool:
    return isinstance(value, Real) and not isinstance(value, bool)


def fetch_route(start: tuple[float, float], finish: tuple[float, float]) -> Route:
    """Fetch one OSRM driving route for latitude/longitude pairs."""
    base = settings.FUEL_PLANNER["OSRM_BASE_URL"].rstrip("/")
    url = (
        f"{base}/route/v1/driving/{start[1]:.6f},{start[0]:.6f};"
        f"{finish[1]:.6f},{finish[0]:.6f}"
    )
    params = {
        "overview": "full",
        "geometries": "polyline",
        "steps": "false",
        "alternatives": "false",
    }
    timeout = (3.05, settings.FUEL_PLANNER["ROUTING_TIMEOUT_SECONDS"])
    try:
        response = _http_get(url, params=params, timeout=timeout)
    except requests.Timeout as exc:
        raise PlannerError(504, "ROUTING_TIMEOUT", "The routing service timed out.") from exc
    except requests.RequestException as exc:
        raise PlannerError(502, "ROUTING_UNAVAILABLE", "The routing service is unavailable.") from exc

    if response.status_code == 429 or response.status_code >= 500:
        raise _unavailable()
    try:
        body = response.json()
    except (ValueError, TypeError, AttributeError) as exc:
        raise _unavailable("The routing service returned invalid JSON.") from exc
    if not isinstance(body, dict):
        raise _unavailable("The routing service returned an invalid response.")
    if body.get("code") == "NoRoute":
        raise PlannerError(422, "NO_ROUTE", "No drivable route was found between the locations.")

    routes = body.get("routes")
    waypoints = body.get("waypoints")
    if response.status_code != 200 or body.get("code") != "Ok":
        raise _unavailable()
    if not isinstance(routes, list) or not routes:
        raise _unavailable("The routing service returned no route.")
    route = routes[0]
    if not isinstance(route, dict):
        raise _unavailable("The routing service returned an invalid route.")
    geometry = route.get("geometry")
    if not isinstance(geometry, str) or not geometry:
        raise _unavailable("The routing service returned no route geometry.")
    if not _is_number(route.get("distance")) or not _is_number(route.get("duration")):
        raise _unavailable("The routing service returned an invalid route distance.")
    if not isinstance(waypoints, list) or len(waypoints) < 2:
        raise _unavailable("The routing service returned invalid waypoints.")
    snaps = []
    for waypoint in waypoints[:2]:
        if not isinstance(waypoint, dict) or not _is_number(waypoint.get("distance")):
            raise _unavailable("The routing service returned invalid waypoints.")
        snaps.append(float(waypoint["distance"]))

    max_snap = settings.FUEL_PLANNER["MAX_SNAP_METERS"]
    if snaps[0] > max_snap:
        raise PlannerError(422, "NOT_NEAR_ROAD", "The start location is too far from a drivable road.", "start")
    if snaps[1] > max_snap:
        raise PlannerError(422, "NOT_NEAR_ROAD", "The finish location is too far from a drivable road.", "finish")
    return Route(
        distance_miles=float(route["distance"]) / 1609.344,
        duration_hours=float(route["duration"]) / 3600,
        polyline=geometry,
        snap_metres=(snaps[0], snaps[1]),
    )
