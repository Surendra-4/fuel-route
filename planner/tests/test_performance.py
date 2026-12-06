import json
from time import perf_counter
from unittest.mock import patch

from django.core.cache import cache
from django.core.management import call_command

from planner.services.routing import fetch_route
from planner.services.trip import build_core, plan_trip
from planner.tests.base import PlannerTestCase
from planner.tests.helpers import FakeResponse, load_fixture


class PerformanceTests(PlannerTestCase):
    @classmethod
    def setUpTestData(cls):
        from io import StringIO
        call_command("load_places", stdout=StringIO())
        call_command("load_stations", stdout=StringIO())

    def test_new_york_route_processing_budget(self):
        body = load_fixture("osrm_nyc_la.json")
        with patch("planner.services.routing._http_get", return_value=FakeResponse(200, body)):
            route = fetch_route((40.7592, -73.9817), (34.0337, -118.2813))

        timings = []
        for _ in range(3):
            start = perf_counter()
            core = build_core(route, (40.7592, -73.9817), (34.0337, -118.2813))
            timings.append(perf_counter() - start)
        self.assertLess(min(timings), 0.25)
        self.assertLessEqual(len(core["map"]["features"][0]["geometry"]["coordinates"]), 7000)

        cache.clear()
        with patch("planner.services.routing._http_get", return_value=FakeResponse(200, body)):
            payload = plan_trip(
                "New York, NY", "Los Angeles, CA", lambda start, finish: "/map/"
            )
        self.assertLess(len(json.dumps(payload)), 300_000)
