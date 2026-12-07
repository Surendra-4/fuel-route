"""Named regression tests for runtime edge cases in the planner."""

import json
from unittest.mock import patch

from django.conf import settings
from django.core.cache import cache
from django.test import override_settings

from planner.models import FuelStation, Place
from planner.services.errors import PlannerError
from planner.services.geometry import decode_polyline
from planner.services.routing import Route
from planner.services.stations import reset_station_index
from planner.services.textnorm import normalize_place
from planner.services.trip import build_core, plan_trip
from planner.tests.base import PlannerTestCase
from planner.tests.helpers import FakeResponse, encode_polyline, osrm_body


class EdgeCaseTests(PlannerTestCase):
    def station(self, *, opis_id=1, latitude=40.0, longitude=-99.95, price=3.0):
        return FuelStation.objects.create(
            opis_id=opis_id,
            name="Edge Station",
            address="I-80",
            city="Edgeville",
            state="NE",
            rack_id=opis_id,
            price=price,
            price_rows=1,
            latitude=latitude,
            longitude=longitude,
        )

    def route(self, distance_miles=5.0, geometry=None):
        geometry = geometry or encode_polyline([(40.0, -100.0), (40.0, -99.9)])
        return Route(distance_miles, 0.1, geometry, (10.0, 10.0))

    def test_short_trip_with_station_has_small_plan(self):
        self.station()
        core = build_core(self.route(), (40.0, -100.0), (40.0, -99.9))
        self.assertTrue(core["fuel_plan"]["feasible"])
        self.assertEqual(core["fuel_plan"]["stop_count"], 1)
        self.assertLess(core["fuel_plan"]["total_gallons"], 1.0)

    def test_short_trip_without_near_station_reports_no_stations(self):
        self.station(latitude=41.0, longitude=-100.0)
        core = build_core(self.route(), (40.0, -100.0), (40.0, -99.9))
        self.assertFalse(core["fuel_plan"]["feasible"])
        self.assertEqual(core["fuel_plan"]["reason"], "no_stations")
        self.assertEqual(core["warnings"][0]["code"], "NO_FUEL_PLAN")

    def test_zero_purchase_start_stop_is_omitted_and_named_in_warning(self):
        self.station(latitude=40.0, longitude=-99.9)
        core = build_core(self.route(50.0), (40.0, -100.0), (40.0, -99.9))

        fuel_plan = core["fuel_plan"]
        self.assertTrue(fuel_plan["feasible"])
        self.assertEqual(fuel_plan["stop_count"], 0)
        self.assertEqual(fuel_plan["stops"], [])
        warning = core["warnings"][0]
        self.assertEqual(warning["code"], "START_FUEL_ASSUMED")
        self.assertIn("Edge Station", warning["message"])

    def test_route_geometry_decode_failure_is_routing_unavailable(self):
        self.station()
        with self.assertRaises(PlannerError) as raised:
            build_core(self.route(geometry="~~~~"), (40.0, -100.0), (40.0, -99.9))
        self.assertEqual((raised.exception.status, raised.exception.code), (502, "ROUTING_UNAVAILABLE"))

    def test_routing_distance_under_point_one_is_same_location(self):
        Place.objects.create(key="alpha", name="Alpha", state="NE", latitude=40.0, longitude=-100.0, zip_count=1)
        Place.objects.create(key="beta", name="Beta", state="NE", latitude=40.0, longitude=-99.9, zip_count=1)
        self.station()
        body = osrm_body(50, 1, encode_polyline([(40.0, -100.0), (40.0, -99.9)]))
        with patch("planner.services.routing._http_get", return_value=FakeResponse(200, body)):
            with self.assertRaises(PlannerError) as raised:
                plan_trip("Alpha, NE", "Beta, NE", lambda start, finish: "")
        self.assertEqual(raised.exception.code, "SAME_LOCATION")

    def test_cache_key_changes_when_planner_setting_changes(self):
        Place.objects.create(key="alpha", name="Alpha", state="NE", latitude=40.0, longitude=-100.0, zip_count=1)
        Place.objects.create(key="beta", name="Beta", state="NE", latitude=40.0, longitude=-99.9, zip_count=1)
        self.station()
        body = osrm_body(50000, 3600, encode_polyline([(40.0, -100.0), (40.0, -99.9)]))
        with patch("planner.services.routing._http_get", return_value=FakeResponse(200, body)) as get:
            first = plan_trip("Alpha, NE", "Beta, NE", lambda start, finish: "")
            changed = {**settings.FUEL_PLANNER, "STOP_PENALTY_USD": 0.0}
            with override_settings(FUEL_PLANNER=changed):
                second = plan_trip("Alpha, NE", "Beta, NE", lambda start, finish: "")
        self.assertEqual(first["meta"]["cache"], "miss")
        self.assertEqual(second["meta"]["cache"], "miss")
        self.assertEqual(get.call_count, 2)

    def test_json_serialization_contains_no_numpy_scalars(self):
        self.station()
        core = build_core(self.route(), (40.0, -100.0), (40.0, -99.9))
        json.dumps(core)
