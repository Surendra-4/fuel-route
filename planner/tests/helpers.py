from collections.abc import Iterable, Sequence


def encode_polyline(points: Iterable[Sequence[float]], precision: int = 5) -> str:
    """Encode latitude and longitude pairs in decimal degrees."""
    chars = []
    previous = [0, 0]
    for point in points:
        for axis, value in enumerate(point):
            coordinate = round(value * 10**precision)
            delta = coordinate - previous[axis]
            previous[axis] = coordinate
            bits = delta << 1
            if delta < 0:
                bits = ~bits
            while bits >= 32:
                chars.append(chr(((bits & 31) | 32) + 63))
                bits >>= 5
            chars.append(chr(bits + 63))
    return "".join(chars)


class FakeResponse:
    def __init__(self, status_code, payload):
        self.status_code = status_code
        self._payload = payload

    def json(self):
        if not isinstance(self._payload, (dict, list)):
            raise ValueError("invalid JSON")
        return self._payload


def osrm_body(distance_m, duration_s, geometry, snap=(10.0, 10.0)):
    return {
        "code": "Ok",
        "routes": [{"distance": distance_m, "duration": duration_s, "geometry": geometry}],
        "waypoints": [{"distance": snap[0]}, {"distance": snap[1]}],
    }


def load_fixture(name: str):
    """Load a recorded OSRM JSON response from the test fixtures directory."""
    import json
    from pathlib import Path

    path = Path(__file__).parent / "fixtures" / name
    with path.open(encoding="utf-8") as source:
        return json.load(source)
