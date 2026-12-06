"""Geometry for geographic coordinates in degrees and route distances in miles."""

import numpy as np

EARTH_RADIUS_MILES = 3958.7613
METERS_PER_MILE = 1609.344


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


def path_miles(points: np.ndarray) -> np.ndarray:
    """Return cumulative great-circle miles for latitude/longitude points in degrees."""
    lat, lon = np.radians(points).T
    if not lat.size:
        return np.empty(0)
    haversine = (
        np.sin(np.diff(lat) / 2) ** 2
        + np.cos(lat[:-1]) * np.cos(lat[1:]) * np.sin(np.diff(lon) / 2) ** 2
    )
    segments = 2 * EARTH_RADIUS_MILES * np.arcsin(np.sqrt(np.clip(haversine, 0, 1)))
    return np.concatenate(([0.0], np.cumsum(segments)))


def resample(
    points: np.ndarray, total_miles: float
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Sample latitudes and longitudes in degrees at evenly spaced route miles."""
    if len(points) < 2 or total_miles <= 0:
        raise ValueError("A route needs two points and a positive distance.")
    cumulative = path_miles(points)
    if cumulative[-1] == 0:
        raise ValueError("Route geometry has zero length.")
    cumulative *= total_miles / cumulative[-1]
    cumulative[-1] = total_miles
    step = min(0.5, max(0.05, total_miles / 2000))
    targets = np.append(np.arange(0, total_miles, step), total_miles)
    return (
        np.interp(targets, cumulative, points[:, 0]),
        np.interp(targets, cumulative, points[:, 1]),
        targets,
    )


def to_unit_xyz(lat_deg: np.ndarray, lon_deg: np.ndarray) -> np.ndarray:
    """Convert geographic degrees to unit-sphere Cartesian coordinates."""
    lat, lon = np.radians(lat_deg), np.radians(lon_deg)
    return np.column_stack((np.cos(lat) * np.cos(lon), np.cos(lat) * np.sin(lon), np.sin(lat)))


def chord(miles: float) -> float:
    """Convert surface miles to unit-sphere chord length."""
    return float(2 * np.sin(miles / (2 * EARTH_RADIUS_MILES)))


def miles_from_chord(c: np.ndarray) -> np.ndarray:
    """Convert unit-sphere chord lengths to surface miles."""
    return 2 * EARTH_RADIUS_MILES * np.arcsin(c / 2)
