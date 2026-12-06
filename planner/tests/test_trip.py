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
        json.dumps(first)

    def test_nyc_la_is_feasible_with_multiple_stops(self):
        body = load_fixture("osrm_nyc_la.json")
        with patch("planner.services.routing._http_get", return_value=FakeResponse(200, body)):
            result = plan_trip("New York, NY", "Los Angeles, CA", lambda a, b: "map")
        self.assertTrue(result["fuel_plan"]["feasible"])
        self.assertGreaterEqual(result["fuel_plan"]["stop_count"], 6)
        self.assertLessEqual(result["fuel_plan"]["stop_count"], 12)
        self.assertTrue(780 <= result["fuel_plan"]["total_fuel_cost"] <= 950)
        self.assertEqual(len(result["map"]["features"]), 3 + result["fuel_plan"]["stop_count"])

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
