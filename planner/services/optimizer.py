"""Plan fuel purchases in miles, US gallons and US dollars."""

from collections.abc import Sequence
from dataclasses import dataclass, field

INF = float("inf")
EPS = 1e-9


def choose_stops(pos, price, total_miles, range_miles, mpg, stop_penalty, zone_limit):
    """Exact minimiser of fuel cost + stop_penalty * (number of stops).

    pos: route miles, ascending. price: $/gal. Returns (objective, [stop indices, ascending]) or (INF, []).
    """
    n = len(pos)
    c = [p / mpg for p in price]
    E = [INF] * n
    E_from = [None] * n
    F = [INF] * n
    F_from = [None] * n
    for v in range(n):
        if pos[v] <= zone_limit + EPS:
            E[v] = pos[v] * c[v]          # start fuel, charged at v's price
            E_from[v] = "START"
    best = INF
    best_from = None
    lo = 0
    for u in range(n):
        while pos[u] - pos[lo] > range_miles + EPS:
            lo += 1
        f = E[u] + range_miles * c[u]
        f_from = "E"
        preds = []                        # earlier stations, not dearer than u, within one tank of u
        for w in range(lo, u):
            if c[w] <= c[u] and F[w] < INF:
                preds.append(w)
                val = F[w] + (pos[u] - pos[w]) * c[u]
                if val < f:
                    f = val
                    f_from = w
        if f < INF:
            F[u] = f + stop_penalty
            F_from[u] = f_from
        if E[u] == INF and not preds:
            continue                      # u cannot be reached
        ptr = 0
        pm = INF
        pm_w = None
        for v in range(u + 1, n):         # arrive empty at a cheaper station v
            d = pos[v] - pos[u]
            if d > range_miles + EPS:
                break
            if c[v] < c[u]:
                limit = pos[v] - range_miles
                while ptr < len(preds) and pos[preds[ptr]] <= limit + EPS:
                    w = preds[ptr]
                    a = F[w] - (pos[w] + range_miles) * c[u]
                    if a < pm:
                        pm = a
                        pm_w = w
                    ptr += 1
                cand = E[u] + d * c[u]
                cand_from = (u, "E")
                t = pm + pos[v] * c[u]
                if t < cand:
                    cand = t
                    cand_from = (u, pm_w)
                cand += stop_penalty
                if cand < E[v]:
                    E[v] = cand
                    E_from[v] = cand_from
        d_end = total_miles - pos[u]      # finish from u
        if d_end <= range_miles + EPS:
            cand = E[u] + d_end * c[u]
            cand_from = (u, "E")
            for w in preds:
                val = F[w] + max(0.0, total_miles - pos[w] - range_miles) * c[u]
                if val < cand:
                    cand = val
                    cand_from = (u, w)
            cand += stop_penalty
            if cand < best:
                best = cand
                best_from = cand_from
    if best_from is None:
        return INF, []
    stops = []
    s, mode = best_from
    while True:
        stops.append(s)
        if mode == "E":
            prev = E_from[s]
            if prev == "START":
                break
            s, mode = prev
        else:
            s = mode
            mode = F_from[s]
    stops.reverse()
    return best, stops


def fill_amounts(pos, price, total_miles, range_miles, mpg):
    """Cheapest purchases when every station given is available and the first purchase is at index 0.

    Returns (fuel_cost_usd, {index: miles_of_fuel_bought}) or (INF, {}).
    The purchase at the first buying index includes the start fuel (pos[0] miles).
    """
    n = len(pos)
    i = 0
    level = -pos[0]                       # miles of fuel on arrival; negative = start fuel owed
    bought = {}
    while True:
        j = None
        for k in range(i + 1, n):
            if pos[k] - pos[i] > range_miles + EPS:
                break
            if price[k] < price[i]:
                j = k
                break
        if j is not None:
            need = pos[j] - pos[i]
            buy = max(0.0, need - level)
            level = level + buy - need
            if buy > EPS:
                bought[i] = buy
            i = j
        elif total_miles - pos[i] <= range_miles + EPS:
            buy = max(0.0, (total_miles - pos[i]) - level)
            if buy > EPS:
                bought[i] = buy
            return sum(b * price[k] / mpg for k, b in bought.items()), bought
        else:
            if i + 1 >= n or pos[i + 1] - pos[i] > range_miles + EPS:
                return INF, {}
            buy = range_miles - level
            if buy > EPS:
                bought[i] = buy
            level = range_miles - (pos[i + 1] - pos[i])
            i += 1


@dataclass
class PlannedStop:
    index: int
    arrive_gallons: float
    gallons: float
    depart_gallons: float
    cost: float


@dataclass
class FuelPlan:
    feasible: bool
    reason: str | None
    stops: list[PlannedStop] = field(default_factory=list)
    start_fuel_gallons: float | None = None
    start_fuel_cost: float | None = None
    fuel_cost: float | None = None
    objective: float | None = None


def plan_fuel(
    pos: Sequence[float],
    price: Sequence[float],
    total_miles: float,
    *,
    range_miles: float,
    mpg: float,
    stop_penalty: float,
    start_zone_miles: float,
) -> FuelPlan:
    """Choose fuel stops by route mile and price, reporting gallons and US dollars."""
    if total_miles <= 0:
        raise ValueError("Trip distance must be positive.")
    if len(pos) == 0:
        return FuelPlan(False, "no_stations")
    if pos[0] > range_miles:
        return FuelPlan(False, "first_station_out_of_range")
    if pos[0] <= start_zone_miles + EPS:
        zone_limit = min(start_zone_miles, range_miles)
    else:
        zone_limit = range_miles
    objective, chosen = choose_stops(
        pos, price, total_miles, range_miles, mpg, stop_penalty, zone_limit
    )
    if not chosen:
        return FuelPlan(False, "gap_exceeds_range")
    fuel_cost, bought = fill_amounts(
        [pos[i] for i in chosen], [price[i] for i in chosen], total_miles, range_miles, mpg
    )
    order = sorted(bought)
    first = chosen[order[0]]
    start_miles = pos[first]
    stops = []
    previous_mile = start_miles
    departure = 0.0
    for k in order:
        index = chosen[k]
        arrival = max(0.0, departure - (pos[index] - previous_mile))
        pumped = bought[k] - (start_miles if index == first else 0.0)
        departure = arrival + pumped
        gallons = pumped / mpg
        stops.append(PlannedStop(index, arrival / mpg, gallons, departure / mpg, gallons * price[index]))
        previous_mile = pos[index]
    start_gallons = start_miles / mpg
    return FuelPlan(
        True, None, stops, start_gallons, start_gallons * price[first], fuel_cost, objective
    )
