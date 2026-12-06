from time import perf_counter
from unittest.mock import patch

import requests
from django.test import override_settings

from planner.services.errors import PlannerError
from planner.services.http import MinInterval
from planner.services.routing import fetch_route
from planner.tests.base import PlannerTestCase
from planner.tests.helpers import FakeResponse, osrm_body


class RoutingTests(PlannerTestCase):
    start = (41.8542, -87.676)
    finish = (32.7886, -96.7872)

    def test_request_url_params_and_single_call(self):
        response = FakeResponse(200, osrm_body(1609344, 7200, "abc"))
        with patch("planner.services.routing._http_get", return_value=response) as get:
            route = fetch_route(self.start, self.finish)
        url = get.call_args.args[0]
        self.assertTrue(url.endswith("/route/v1/driving/-87.676000,41.854200;-96.787200,32.788600"))
        self.assertEqual(get.call_args.kwargs["params"], {
            "overview": "full", "geometries": "polyline", "steps": "false", "alternatives": "false",
        })
        self.assertEqual(route.distance_miles, 1000.0)
        self.assertEqual(route.duration_hours, 2.0)
        get.assert_called_once()

    def test_upstream_errors(self):
        cases = [
            (FakeResponse(400, {"code": "NoRoute"}), 422, "NO_ROUTE"),
            (FakeResponse(400, {"code": "InvalidValue"}), 502, "ROUTING_UNAVAILABLE"),
            (FakeResponse(500, {}), 502, "ROUTING_UNAVAILABLE"),
            (FakeResponse(429, {}), 502, "ROUTING_UNAVAILABLE"),
            (FakeResponse(200, "not-json"), 502, "ROUTING_UNAVAILABLE"),
            (FakeResponse(200, {"code": "Ok", "routes": [], "waypoints": []}), 502, "ROUTING_UNAVAILABLE"),
        ]
        for response, status, code in cases:
            with self.subTest(code=code, status=status), patch("planner.services.routing._http_get", return_value=response):
                with self.assertRaises(PlannerError) as raised:
                    fetch_route(self.start, self.finish)
                self.assertEqual((raised.exception.status, raised.exception.code), (status, code))
        for error, status, code in ((requests.Timeout(), 504, "ROUTING_TIMEOUT"), (requests.ConnectionError(), 502, "ROUTING_UNAVAILABLE")):
            with self.subTest(code=code), patch("planner.services.routing._http_get", side_effect=error):
                with self.assertRaises(PlannerError) as raised:
                    fetch_route(self.start, self.finish)
                self.assertEqual((raised.exception.status, raised.exception.code), (status, code))

    def test_snap_distances_are_checked(self):
        for snap, field in (((30000, 10), "start"), ((10, 30000), "finish")):
            with self.subTest(field=field), patch(
                "planner.services.routing._http_get",
                return_value=FakeResponse(200, osrm_body(1000, 100, "abc", snap)),
            ):
                with self.assertRaises(PlannerError) as raised:
                    fetch_route(self.start, self.finish)
                self.assertEqual(raised.exception.code, "NOT_NEAR_ROAD")
                self.assertEqual(raised.exception.field, field)

    def test_min_interval(self):
        limiter = MinInterval(lambda: 0.2)
        before = perf_counter()
        limiter.wait()
        limiter.wait()
        self.assertGreaterEqual(perf_counter() - before, 0.2)
        limiter = MinInterval(lambda: 0)
        before = perf_counter()
        limiter.wait()
        limiter.wait()
        self.assertLess(perf_counter() - before, 0.05)
