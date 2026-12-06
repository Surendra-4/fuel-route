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
