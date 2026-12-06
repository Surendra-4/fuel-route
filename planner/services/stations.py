"""Match station coordinates in degrees to distances along a route in miles."""

from dataclasses import dataclass
from functools import lru_cache

import numpy as np
from scipy.spatial import cKDTree

from planner.models import FuelStation
from planner.services.errors import PlannerError
from planner.services.geometry import chord, miles_from_chord, to_unit_xyz


@dataclass
class StationIndex:
    opis_id: np.ndarray
    lat: np.ndarray
    lon: np.ndarray
    price: np.ndarray
    xyz: np.ndarray
    info: list[tuple[str, str, str, str]]


@dataclass
class Candidate:
    station: int
    route_mile: float
    off_route_miles: float
    price: float


@lru_cache(maxsize=1)
def get_station_index() -> StationIndex:
    """Load station coordinates in degrees and prices in USD per gallon."""
    rows = list(FuelStation.objects.order_by("opis_id").values_list(
        "opis_id", "latitude", "longitude", "price", "name", "address", "city", "state"
    ))
    if not rows:
        raise PlannerError(
            503, "DATA_NOT_LOADED",
            "Fuel stations have not been loaded. Run load_places and load_stations.",
        )
    ids, lat, lon, price, *_ = zip(*rows)
    lat = np.asarray(lat, dtype=np.float64)
    lon = np.asarray(lon, dtype=np.float64)
    return StationIndex(
        np.asarray(ids, dtype=np.int64), lat, lon, np.asarray(price, dtype=np.float64),
        to_unit_xyz(lat, lon), [row[4:] for row in rows],
    )


def reset_station_index() -> None:
    """Discard the process-local station coordinates and prices."""
    get_station_index.cache_clear()


def match_stations(
    index: StationIndex,
    sample_lat: np.ndarray,
    sample_lon: np.ndarray,
    sample_miles: np.ndarray,
    max_off_route_miles: float,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Return station indices, route miles and off-route miles within the corridor."""
    tree = cKDTree(to_unit_xyz(sample_lat, sample_lon))
    distances, nearest = tree.query(
        index.xyz, k=1, distance_upper_bound=chord(max_off_route_miles)
    )
    hit = np.isfinite(distances)
    return np.flatnonzero(hit), sample_miles[nearest[hit]], miles_from_chord(distances[hit])


def build_candidates(
    index: StationIndex,
    station_idx: np.ndarray,
    route_mile: np.ndarray,
    off_route: np.ndarray,
    width: float,
) -> list[Candidate]:
    """Keep the cheapest station per location within width miles, in route order."""
    locations: dict[tuple[float, float], Candidate] = {}
    for station, mile, distance in zip(station_idx, route_mile, off_route):
        if distance > width:
            continue
        coords = index.lat[station], index.lon[station]
        price = float(index.price[station])
        previous = locations.get(coords)
        if previous is None or (price, index.opis_id[station]) < (
            previous.price, index.opis_id[previous.station]
        ):
            locations[coords] = Candidate(int(station), float(mile), float(distance), price)
    return sorted(
        locations.values(), key=lambda c: (c.route_mile, c.price, index.opis_id[c.station])
    )
