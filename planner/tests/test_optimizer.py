"""Compare fuel plans with independent LPs in miles of fuel and US dollars."""

import itertools
import math
import random
from time import perf_counter

import numpy as np
from scipy.optimize import linprog

from planner.services.optimizer import plan_fuel
from planner.tests.base import PlannerTestCase


def solve(pos, prices, total, penalty=0, zone=0):
    return plan_fuel(pos, prices, total, range_miles=500, mpg=10,
                     stop_penalty=penalty, start_zone_miles=zone)


def lp_cost(pos, prices, total):
    """Find the cheapest purchases in USD for this ordered subset of stops."""
    prefix = np.tri(len(pos))
    # Reach each next stop, respect capacity at departure, and reach the finish.
    matrix = np.vstack((-prefix[:-1], prefix, -prefix[-1]))
    bounds = np.concatenate((-np.array(pos[1:]), 500 + np.array(pos), [-total]))
    result = linprog(np.array(prices) / 10, A_ub=matrix, b_ub=bounds, method="highs")
    if not result.success:
        raise AssertionError(result.message)
    return result.fun


def sparse_start_lp_cost(pos, prices, total):
    costs = [
        lp_cost(pos[index:], prices[index:], total)
        for index, position in enumerate(pos)
        if position <= 500
    ]
    return min(costs)


def subset_optimum(pos, prices, total, penalty, zone):
    zone_limit = zone if pos[0] <= zone else 500
    optimum = math.inf
    for count in range(1, len(pos) + 1):
        for indices in itertools.combinations(range(len(pos)), count):
            selected = [pos[i] for i in indices]
            if selected[0] > zone_limit or total - selected[-1] > 500:
                continue
            if any(b - a > 500 for a, b in itertools.pairwise(selected)):
                continue
            cost = lp_cost(selected, [prices[i] for i in indices], total)
            optimum = min(optimum, cost + penalty * count)
    return optimum


def random_trip(rng):
    total = rng.uniform(600, 3000)
    positions = sorted(rng.uniform(0, total) for _ in range(rng.randint(20, 300)))
    return positions, [rng.uniform(2.7, 4.4) for _ in positions], total


class OptimizerTests(PlannerTestCase):
    def test_hand_calculated_costs(self):
        for positions, prices, total, expected in (
            ([0], [3], 300, 90), ([0, 100], [4, 3], 400, 130),
            ([0, 100], [3, 4], 400, 120), ([0, 450], [3, 4], 700, 230),
        ):
            with self.subTest(positions=positions, prices=prices):
                plan = solve(positions, prices, total)
                self.assertTrue(plan.feasible)
                self.assertAlmostEqual(plan.fuel_cost, expected)

    def test_infeasible_reasons(self):
        for pos, reason in (([0], 'gap_exceeds_range'), ([], 'no_stations'),
                            ([600], 'first_station_out_of_range')):
            with self.subTest(reason=reason):
                plan = solve(pos, [3] * len(pos), 700)
                self.assertFalse(plan.feasible)
                self.assertEqual(plan.reason, reason)
                self.assertEqual(plan.stops, [])
                for value in (plan.fuel_cost, plan.start_fuel_gallons,
                              plan.start_fuel_cost, plan.objective):
                    self.assertIsNone(value)

    def test_sparse_start_can_choose_any_reachable_station(self):
        plan = solve([100, 150], [6.399, 3.0], 400, penalty=5, zone=25)

        self.assertTrue(plan.feasible)
        self.assertEqual([stop.index for stop in plan.stops], [1])
        self.assertAlmostEqual(plan.start_fuel_gallons, 15.0)
        self.assertAlmostEqual(plan.fuel_cost, 120.0)

    def test_zero_purchase_stop_is_retained_for_start_fuel_accounting(self):
        plan = solve([100], [3.0], 100, zone=25)

        self.assertTrue(plan.feasible)
        self.assertEqual(len(plan.stops), 1)
        self.assertLess(plan.stops[0].gallons, 0.005)

    def test_nonpositive_trip_length(self):
        for total in (0, -1):
            with self.assertRaises(ValueError):
                solve([], [], total)

    def test_subset_oracle_with_colocated_stations_and_price_ties(self):
        rng = random.Random(901)
        for case in range(300):
            count = rng.randint(1, 9)
            total = rng.uniform(30, 2000)
            pos = sorted(round(rng.uniform(0, total), 1) for _ in range(count))
            prices = [round(rng.uniform(2.7, 4.4), 3) for _ in pos]
            if count > 2 and rng.random() < 0.3:
                pos[1], pos[-1] = pos[0], pos[-2]
            if rng.random() < 0.3:
                prices = [rng.choice((3, 3.2, 3.4)) for _ in pos]
            zone = rng.choice((0, 25, 100))
            penalty = rng.choice((0, 0.5, 2, 5, 12))
            with self.subTest(case=case):
                expected = subset_optimum(pos, prices, total, penalty, zone)
                plan = solve(pos, prices, total, penalty, zone)
                self.assertEqual(plan.feasible, math.isfinite(expected))
                if plan.feasible:
                    actual = plan.fuel_cost + penalty * len(plan.stops)
                    self.assertTrue(math.isclose(actual, expected, rel_tol=1e-6))
                    self.assertAlmostEqual(plan.objective, expected, delta=expected * 1e-6)

    def test_tank_and_cost_invariants(self):
        rng = random.Random(902)
        for case in range(200):
            pos, prices, total = random_trip(rng)
            plan = solve(pos, prices, total, penalty=5, zone=25)
            if not plan.feasible:
                continue
            with self.subTest(case=case):
                self.assertEqual(plan.stops[0].arrive_gallons, 0)
                self.assertAlmostEqual(plan.start_fuel_gallons, pos[plan.stops[0].index] / 10)
                self.assertAlmostEqual(plan.start_fuel_gallons + sum(s.gallons for s in plan.stops),
                                       total / 10)
                self.assertAlmostEqual(plan.fuel_cost, plan.start_fuel_cost + sum(s.cost for s in plan.stops))
                previous = None
                for stop in plan.stops:
                    self.assertGreaterEqual(stop.arrive_gallons, -1e-9)
                    self.assertLessEqual(stop.depart_gallons, 50 + 1e-9)
                    self.assertAlmostEqual(stop.depart_gallons, stop.arrive_gallons + stop.gallons)
                    self.assertAlmostEqual(stop.cost, stop.gallons * prices[stop.index])
                    if previous is not None:
                        leg = pos[stop.index] - pos[previous.index]
                        self.assertAlmostEqual(stop.arrive_gallons, previous.depart_gallons - leg / 10)
                    previous = stop
                last = plan.stops[-1]
                self.assertAlmostEqual(last.depart_gallons - (total - pos[last.index]) / 10, 0)

    def test_zero_penalty_matches_full_lp(self):
        rng = random.Random(903)
        for case in range(60):
            pos = list(itertools.accumulate(rng.uniform(3, 495) for _ in range(rng.randint(2, 25))))
            total = pos[-1] + rng.uniform(1, 500)
            prices = [rng.uniform(2.7, 4.4) for _ in pos]
            with self.subTest(case=case):
                self.assertAlmostEqual(
                    solve(pos, prices, total).fuel_cost,
                    sparse_start_lp_cost(pos, prices, total),
                )

    def test_stop_count_decreases_or_holds_with_penalty(self):
        rng = random.Random(904)
        for case in range(200):
            pos, prices, total = random_trip(rng)
            counts = [len(solve(pos, prices, total, penalty=p, zone=25).stops) for p in (0, 1, 5, 20)]
            with self.subTest(case=case):
                self.assertEqual(counts, sorted(counts, reverse=True))

    def test_400_station_runtime(self):
        rng = random.Random(905)
        pos = sorted(rng.uniform(0, 3000) for _ in range(400))
        prices = [rng.uniform(2.7, 4.4) for _ in pos]
        timings = []
        for _ in range(3):
            start = perf_counter()
            plan = solve(pos, prices, 3000, penalty=5, zone=25)
            timings.append(perf_counter() - start)
            self.assertTrue(plan.feasible)
        self.assertLess(min(timings), 0.1)
