"""Resolve US locations locally, with a cached Nominatim fallback."""

from dataclasses import dataclass, field
import hashlib
import math
import re
import time

import requests
from django.conf import settings
from django.core.cache import cache
from django.db.models import Case, Q, When

from planner.models import Place
from planner.services.errors import PlannerError
from planner.services.http import MinInterval, log_request, session
from planner.services.textnorm import US_STATES, normalize_place, state_code

_COORDINATE_RE = re.compile(r"^(-?\d{1,3}(?:\.\d+)?)\s*[, ]\s*(-?\d{1,3}(?:\.\d+)?)$")
_COUNTRY_RE = re.compile(r",\s*(USA|US|United States)\.?$", re.IGNORECASE)
_NOT_FOUND = {"not_found": True}

_limiter = MinInterval(lambda: settings.FUEL_PLANNER["GEOCODER_MIN_INTERVAL_SECONDS"])


@dataclass
class ResolvedLocation:
    query: str
    name: str
    lat: float
    lon: float
    resolved_by: str
    api_calls: int = 0
    warnings: list[dict[str, str]] = field(default_factory=list)


def _http_get(url, params, timeout):
    """Perform one logged Nominatim HTTP request."""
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


def _error(status: int, code: str, message: str, field: str) -> PlannerError:
    return PlannerError(status, code, message, field)


def _in_usa(lat: float, lon: float) -> bool:
    return (
        24.3 <= lat <= 49.5 and -125.0 <= lon <= -66.9
    ) or (
        51.0 <= lat <= 71.6 and -180.0 <= lon <= -129.9
    ) or (
        18.8 <= lat <= 22.4 and -160.6 <= lon <= -154.7
    )


def _check_usa(lat: float, lon: float, field: str) -> None:
    if not math.isfinite(lat) or not math.isfinite(lon) or not _in_usa(lat, lon):
        raise _error(422, "OUTSIDE_USA", "The location is outside the USA.", field)


def suggest_places(query: str) -> list[str]:
    """Return up to eight local city/state labels matching a typed prefix."""
    if len(query) > 200:
        return []
    city, comma, region = query.strip().partition(",")
    key = normalize_place(city)
    if not key or not any(char.isalpha() for char in key):
        return []

    matches = Q(key__startswith=key) | Q(name__istartswith=city.strip())
    if not comma:
        # Also accept a completed "City ST" without losing multiword city matches.
        words = city.rsplit(maxsplit=1)
        if len(words) == 2 and (code := state_code(words[1])):
            matches |= Q(key=normalize_place(words[0]), state=code)
    places = Place.objects.filter(matches)
    region = region.strip().lower()
    if region:
        code = state_code(region)
        states = [code] if code else [
            abbr for abbr, name in US_STATES.items()
            if abbr.lower().startswith(region) or name.lower().startswith(region)
        ]
        places = places.filter(state__in=states)

    exact_first = Case(When(key=key, then=0), default=1)
    rows = places.order_by(exact_first, "-zip_count", "name", "state")
    return [f"{name}, {state}" for name, state in rows.values_list("name", "state")[:8]]


def _location_from_place(text: str, field: str) -> ResolvedLocation | None:
    """Resolve a normalized city/state query from the local place table."""
    t = _COUNTRY_RE.sub("", text).strip()
    place = None
    guessed = False
    if "," in t:
        city, region = (part.strip() for part in t.rsplit(",", 1))
        code = state_code(region)
        if code:
            place = Place.objects.filter(key=normalize_place(city), state=code).first()
    else:
        parts = t.split()
        if len(parts) >= 2:
            code = state_code(parts[-1])
            if code:
                place = Place.objects.filter(
                    key=normalize_place(" ".join(parts[:-1])), state=code
                ).first()
        if place is None:
            place = Place.objects.filter(key=normalize_place(t)).order_by(
                "-zip_count", "state"
            ).first()
            guessed = place is not None
    if place is None:
        return None
    name = f"{place.name}, {place.state}"
    warnings = []
    if guessed:
        warnings.append({
            "code": "STATE_GUESSED",
            "message": f'{field}: no state given for "{text}"; used {name}',
        })
    return ResolvedLocation(
        query=text,
        name=name,
        lat=float(place.latitude),
        lon=float(place.longitude),
        resolved_by="local",
        warnings=warnings,
    )


def _geocode_cache_key(text: str) -> str:
    digest = hashlib.sha1(text.lower().encode("utf-8")).hexdigest()
    return "geo:" + digest


def _geocode_remote(text: str, field: str) -> ResolvedLocation:
    """Resolve a location with one Nominatim request."""
    url = settings.FUEL_PLANNER["NOMINATIM_BASE_URL"].rstrip("/") + "/search"
    params = {
        "q": text,
        "format": "jsonv2",
        "limit": 1,
        "countrycodes": "us",
    }
    timeout = (3.05, settings.FUEL_PLANNER["GEOCODER_TIMEOUT_SECONDS"])
    try:
        response = _http_get(url, params=params, timeout=timeout)
    except requests.Timeout as exc:
        raise _error(504, "GEOCODER_TIMEOUT", "The geocoding service timed out.", field) from exc
    except requests.RequestException as exc:
        raise _error(
            502, "GEOCODER_UNAVAILABLE", "The geocoding service is unavailable.", field
        ) from exc
    if response.status_code != 200:
        raise _error(
            502, "GEOCODER_UNAVAILABLE", "The geocoding service is unavailable.", field
        )
    try:
        body = response.json()
    except (ValueError, TypeError, AttributeError) as exc:
        raise _error(
            502, "GEOCODER_UNAVAILABLE", "The geocoding service returned invalid JSON.", field
        ) from exc
    if not isinstance(body, list):
        raise _error(
            502, "GEOCODER_UNAVAILABLE", "The geocoding service returned an invalid response.", field
        )
    if not body:
        cache.set(
            _geocode_cache_key(text), _NOT_FOUND,
            timeout=settings.FUEL_PLANNER["GEOCODE_CACHE_SECONDS"],
        )
        raise _error(
            422, "LOCATION_NOT_FOUND",
            f'Could not find "{text}" in the USA. Try "City, ST" or "lat,lon".', field
        )
    item = body[0]
    try:
        lat = float(item["lat"])
        lon = float(item["lon"])
        name = str(item["display_name"])[:120]
    except (KeyError, TypeError, ValueError) as exc:
        raise _error(
            502, "GEOCODER_UNAVAILABLE", "The geocoding service returned an invalid place.", field
        ) from exc
    if not math.isfinite(lat) or not math.isfinite(lon):
        raise _error(
            502, "GEOCODER_UNAVAILABLE", "The geocoding service returned an invalid place.", field
        )
    cache.set(
        _geocode_cache_key(text), {"lat": lat, "lon": lon, "name": name},
        timeout=settings.FUEL_PLANNER["GEOCODE_CACHE_SECONDS"],
    )
    _check_usa(lat, lon, field)
    return ResolvedLocation(text, name, lat, lon, "geocoder", api_calls=1)


def resolve_location(text: str, field: str) -> ResolvedLocation:
    """Resolve a US location to latitude/longitude, using degrees and one fallback call."""
    text = " ".join(text.split())
    match = _COORDINATE_RE.fullmatch(text)
    if match:
        lat, lon = float(match.group(1)), float(match.group(2))
        if not -90 <= lat <= 90 or not -180 <= lon <= 180:
            raise _error(422, "INVALID_COORDINATES", "Latitude or longitude is out of range.", field)
        _check_usa(lat, lon, field)
        return ResolvedLocation(
            text, f"{lat:.5f}, {lon:.5f}", lat, lon, "coordinates"
        )

    local = _location_from_place(text, field)
    if local is not None:
        return local

    if not settings.FUEL_PLANNER["GEOCODER_FALLBACK_ENABLED"]:
        raise _error(
            422, "LOCATION_NOT_FOUND",
            f'Could not find "{text}" in the USA. Try "City, ST" or "lat,lon".', field
        )

    key = _geocode_cache_key(text)
    cached = cache.get(key)
    if cached == _NOT_FOUND or cached == {"not_found": True}:
        raise _error(
            422, "LOCATION_NOT_FOUND",
            f'Could not find "{text}" in the USA. Try "City, ST" or "lat,lon".', field
        )
    if isinstance(cached, dict) and {"lat", "lon", "name"}.issubset(cached):
        lat, lon, name = float(cached["lat"]), float(cached["lon"]), str(cached["name"])
        _check_usa(lat, lon, field)
        return ResolvedLocation(text, name, lat, lon, "geocoder")
    return _geocode_remote(text, field)
