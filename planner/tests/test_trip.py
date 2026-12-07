"""Trip orchestration tests using recorded, network-free OSRM answers."""

import json
from io import StringIO
from unittest.mock import patch

from django.core.management import call_command
from django.test import override_settings

from planner.models import FuelStation, Place
from planner.services.errors import PlannerError
from planner.services.trip import plan_trip
from planner.tests.base import PlannerTestCase
from planner.tests.helpers import FakeResponse, encode_polyline, load_fixture, osrm_body


def assert_plan_invariants(test_case, payload, line_minimum=0):
    route = payload["route"]
    fuel_plan = payload["fuel_plan"]
    stops = fuel_plan["stops"]
    total_gallons = route["distance_miles"] / 10
    test_case.assertAlmostEqual(fuel_plan["total_gallons"], total_gallons, delta=0.05)
    test_case.assertAlmostEqual(
        fuel_plan["start_fuel"]["gallons"] + sum(stop["gallons"] for stop in stops),
        fuel_plan["total_gallons"],
        delta=0.05,
    )
    start_fuel = fuel_plan["start_fuel"]
    station = start_fuel["station"]
    stored = FuelStation.objects.get(opis_id=station["opis_id"])
    test_case.assertEqual((station["name"], station["city"], station["state"]),
                          (stored.name, stored.city, stored.state))
    test_case.assertEqual([station["lon"], station["lat"]],
                          [round(stored.longitude, 5), round(stored.latitude, 5)])
    test_case.assertEqual(station["price_per_gallon"], round(stored.price, 3))
    test_case.assertAlmostEqual(
        start_fuel["cost"], start_fuel["gallons"] * station["price_per_gallon"], delta=0.07
    )
    for stop in stops:
        test_case.assertAlmostEqual(
            stop["cost"], stop["gallons"] * stop["price_per_gallon"], delta=0.07
        )
        test_case.assertGreaterEqual(stop["fuel_on_arrival_gallons"], 0)
        test_case.assertLessEqual(stop["fuel_after_gallons"], 50)
        stored = FuelStation.objects.get(opis_id=stop["opis_id"])
        test_case.assertEqual(stop["price_per_gallon"], round(stored.price, 3))
        test_case.assertLessEqual(stop["off_route_miles"], fuel_plan["assumptions"]["corridor_miles"])
    test_case.assertAlmostEqual(
        fuel_plan["total_fuel_cost"],
        fuel_plan["start_fuel"]["cost"] + sum(stop["cost"] for stop in stops),
        delta=0.005,
    )
    test_case.assertEqual(fuel_plan["stop_count"], len(stops))
    test_case.assertEqual([stop["stop"] for stop in stops], list(range(1, len(stops) + 1)))
    previous_mile = 0
    for stop in stops:
        test_case.assertLessEqual(stop["route_mile"] - previous_mile, 500.1)
        previous_mile = stop["route_mile"]
    test_case.assertLessEqual(route["distance_miles"] - previous_mile, 500.1)

    features = payload["map"]["features"]
    line = features[0]
    test_case.assertEqual(line["geometry"]["type"], "LineString")
    test_case.assertGreaterEqual(len(line["geometry"]["coordinates"]), line_minimum)
    first_lon, first_lat = line["geometry"]["coordinates"][0]
    test_case.assertTrue(-125 <= first_lon <= -66)
    test_case.assertTrue(24 <= first_lat <= 50)
    kinds = ["route", "start", "finish"] + ["fuel_stop"] * len(stops)
    if not any(stop["opis_id"] == station["opis_id"] for stop in stops):
        kinds.append("start_fuel_station")
        test_case.assertEqual(
            features[-1]["geometry"], {"type": "Point", "coordinates": [station["lon"], station["lat"]]}
        )
        test_case.assertEqual(features[-1]["properties"]["name"], station["name"])
        test_case.assertEqual(features[-1]["properties"]["price_per_gallon"], station["price_per_gallon"])
    test_case.assertEqual([feature["properties"]["kind"] for feature in features], kinds)
    json.dumps(payload)


class RealTripTests(PlannerTestCase):
    @classmethod
    def setUpTestData(cls):
        call_command("load_places", stdout=StringIO())
        call_command("load_stations", stdout=StringIO())

    def test_chicago_dallas_and_cache(self):
        body = load_fixture("osrm_chicago_dallas.json")
        with patch("planner.services.routing._http_get", return_value=FakeResponse(200, body)) as get:
            first = plan_trip("Chicago, IL", "Dallas, TX", lambda a, b: "http://testserver/map/")
            second = plan_trip("Chicago, IL", "Dallas, TX", lambda a, b: "http://testserver/map/")
        self.assertTrue(first["fuel_plan"]["feasible"])
        self.assertEqual(first["meta"]["routing_api_calls"], 1)
        self.assertEqual(first["meta"]["cache"], "miss")
        self.assertEqual(second["meta"]["routing_api_calls"], 0)
        self.assertEqual(second["meta"]["cache"], "hit")
        self.assertEqual(get.call_count, 1)
        self.assertEqual(first["route"]["distance_miles"], 966.9)
        self.assertEqual(first["map"]["features"][0]["geometry"]["type"], "LineString")
        self.assertGreaterEqual(first["fuel_plan"]["stop_count"], 1)
        self.assertLessEqual(first["fuel_plan"]["stop_count"], 5)
        self.assertTrue(250 <= first["fuel_plan"]["total_fuel_cost"] <= 350)
        mean_price = FuelStation.objects.all().values_list("price", flat=True)
        self.assertLess(first["fuel_plan"]["total_fuel_cost"], first["fuel_plan"]["total_gallons"] * sum(mean_price) / len(mean_price))
        self.assertLessEqual(first["fuel_plan"]["stops"][0]["route_mile"], 25)
        self.assertTrue(all(stop["off_route_miles"] <= 5 for stop in first["fuel_plan"]["stops"]))
        self.assertEqual(first["meta"]["geocoding_api_calls"], 0)
        assert_plan_invariants(self, first)

    def test_nyc_la_is_feasible_with_multiple_stops(self):
        body = load_fixture("osrm_nyc_la.json")
        with patch("planner.services.routing._http_get", return_value=FakeResponse(200, body)):
            result = plan_trip("New York, NY", "Los Angeles, CA", lambda a, b: "map")
        self.assertTrue(result["fuel_plan"]["feasible"])
        self.assertGreaterEqual(result["fuel_plan"]["stop_count"], 6)
        self.assertLessEqual(result["fuel_plan"]["stop_count"], 12)
        self.assertTrue(780 <= result["fuel_plan"]["total_fuel_cost"] <= 950)
        self.assertEqual(len(result["map"]["features"]), 3 + result["fuel_plan"]["stop_count"])
        assert_plan_invariants(self, result, line_minimum=1500)

    def test_san_francisco_los_angeles_has_no_fuel_plan(self):
        body = load_fixture("osrm_sf_la.json")
        with patch("planner.services.routing._http_get", return_value=FakeResponse(200, body)):
            result = plan_trip("San Francisco, CA", "Los Angeles, CA", lambda a, b: "map")
        self.assertFalse(result["fuel_plan"]["feasible"])
        self.assertEqual(result["fuel_plan"]["reason"], "no_stations")
        self.assertEqual(result["fuel_plan"]["stops"], [])
        self.assertIsNone(result["fuel_plan"]["total_fuel_cost"])
        self.assertIsNone(result["fuel_plan"]["start_fuel"])
        self.assertEqual([warning["code"] for warning in result["warnings"]], ["NO_FUEL_PLAN"])
        self.assertEqual(len(result["map"]["features"]), 3)

    def test_los_angeles_las_vegas_assumes_start_fuel(self):
        body = load_fixture("osrm_la_vegas.json")
        with patch("planner.services.routing._http_get", return_value=FakeResponse(200, body)):
            result = plan_trip("Los Angeles, CA", "Las Vegas, NV", lambda a, b: "map")
        self.assertTrue(result["fuel_plan"]["feasible"])
        self.assertEqual([warning["code"] for warning in result["warnings"]], ["START_FUEL_ASSUMED"])
        self.assertGreater(result["fuel_plan"]["start_fuel"]["gallons"], 20)
        plan = result["fuel_plan"]
        self.assertEqual(plan["total_fuel_cost"], 91.50)
        self.assertEqual(plan["stops"], [])
        self.assertEqual(plan["start_fuel"]["station"]["opis_id"], 71449)
        warning = result["warnings"][0]["message"]
        self.assertIn("MAVERIK COUNTRY STORE #628", warning)
        self.assertNotIn("first listed station", warning)
        assert_plan_invariants(self, result)

    def test_same_location_is_rejected_before_routing(self):
        with patch("planner.services.routing._http_get") as get:
            with self.assertRaises(PlannerError) as raised:
                plan_trip("Chicago, IL", "Chicago, IL", lambda a, b: "map")
        self.assertEqual(raised.exception.code, "SAME_LOCATION")
        get.assert_not_called()


class SyntheticTripTests(PlannerTestCase):
    def test_corridor_widens(self):
        FuelStation.objects.bulk_create([
            FuelStation(opis_id=i, name="station", address="road", city="Town", state="NE",
                         rack_id=1, price=3.0 + i / 10, price_rows=1, latitude=40.1,
                         longitude=lon)
            for i, lon in enumerate((-99.9, -99.5, -99.1), 1)
        ])
        geometry = encode_polyline(((40.0, -100.0), (40.0, -99.0)))
        from planner.services.stations import reset_station_index
        reset_station_index()
        with patch("planner.services.routing._http_get", return_value=FakeResponse(
            200, osrm_body(85183, 3600, geometry)
        )):
            result = plan_trip("40.0,-100.0", "40.0,-99.0", lambda a, b: "map")
        self.assertTrue(result["fuel_plan"]["feasible"])
        self.assertEqual(result["fuel_plan"]["assumptions"]["corridor_miles"], 10.0)
        self.assertEqual(result["warnings"][0]["code"], "CORRIDOR_WIDENED")
