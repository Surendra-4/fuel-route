import json
from unittest.mock import patch

import requests
from rest_framework.test import APIClient

from planner.models import FuelStation, Place
from planner.tests.base import PlannerTestCase
from planner.tests.helpers import FakeResponse, load_fixture
from planner.services.textnorm import normalize_place


class ApiTests(PlannerTestCase):
    @classmethod
    def setUpTestData(cls):
        from django.core.management import call_command
        from io import StringIO
        call_command("load_places", stdout=StringIO())
        call_command("load_stations", stdout=StringIO())

    def setUp(self):
        super().setUp()
        self.client = APIClient()

    def test_suggest_places_from_first_letter(self):
        labels = self.client.get("/api/places/", {"q": "c"}).json()["places"]
        self.assertEqual(len(labels), 8)
        self.assertIn("Chicago, IL", labels)
        self.assertTrue(all(label.startswith("C") for label in labels))
        labels = self.client.get("/api/places/", {"q": "  las VEGAS "}).json()["places"]
        self.assertEqual(labels[:2], ["Las Vegas, NV", "Las Vegas, NM"])

    def test_suggest_places_with_state_and_city_aliases(self):
        for query, label in [
            ("Springfield, Ill", "Springfield, IL"),
            ("St. Lou, Missouri", "Saint Louis, MO"),
            ("Las Vegas NM", "Las Vegas, NM"),
            ("Sai, MO", "Saint Louis, MO"),
        ]:
            with self.subTest(query=query):
                labels = self.client.get("/api/places/", {"q": query}).json()["places"]
                self.assertEqual(labels[0], label)

    def test_empty_place_suggestions(self):
        for query in ("", " ", "41.85,-87.68", "x" * 201, "Chicago, ZZ", "Qzqzqz"):
            with self.subTest(query=query):
                response = self.client.get("/api/places/", {"q": query})
                self.assertEqual(response.json(), {"places": []})

    def test_get_and_post_success(self):
        body = FakeResponse(200, load_fixture("osrm_chicago_dallas.json"))
        with patch("planner.services.routing._http_get", return_value=body):
            response = self.client.get("/api/route/", {"start": "Chicago, IL", "finish": "Dallas, TX"})
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response["Content-Type"], "application/json")
            self.assertEqual(set(response.data), {"start", "finish", "route", "fuel_plan", "map", "map_url", "warnings", "meta"})
            self.assertTrue(response.data["map_url"].startswith("http://testserver/map/?"))
            self.assertIn("start=", response.data["map_url"])
            self.assertIn("finish=", response.data["map_url"])
            for method in ("json", "form", "multipart"):
                if method == "json":
                    result = self.client.post("/api/route/", {"start": "Chicago, IL", "finish": "Dallas, TX"}, format="json")
                elif method == "form":
                    result = self.client.post("/api/route/", "start=Chicago%2C+IL&finish=Dallas%2C+TX", content_type="application/x-www-form-urlencoded")
                else:
                    result = self.client.post("/api/route/", {"start": "Chicago, IL", "finish": "Dallas, TX"})
                self.assertEqual(result.status_code, 200)

    def test_post_without_trailing_slash(self):
        with patch(
            "planner.services.routing._http_get",
            return_value=FakeResponse(200, load_fixture("osrm_chicago_dallas.json")),
        ):
            response = self.client.post(
                "/api/route",
                {"start": "Chicago, IL", "finish": "Dallas, TX"},
                format="json",
            )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "application/json")
        self.assertNotIn("<html", response.content.decode().lower())

    def test_validation(self):
        for query, field, code in (({"start": "Chicago, IL"}, "finish", "MISSING_PARAMETER"), ({"start": ""}, "start", "MISSING_PARAMETER"), ({}, "start", "MISSING_PARAMETER"), ({"start": "x" * 201, "finish": "Dallas"}, "start", "INVALID_PARAMETER")):
            response = self.client.get("/api/route/", query)
            self.assertEqual(response.status_code, 400)
            self.assertEqual(response.data["error"]["field"], field)
            self.assertEqual(response.data["error"]["code"], code)

    def test_errors_and_methods(self):
        for response, code in ((self.client.post("/api/route/", "{bad", content_type="application/json"), "PARSE_ERROR"), (self.client.post("/api/route/", "x", content_type="application/xml"), "UNSUPPORTED_MEDIA_TYPE"), (self.client.put("/api/route/", {}), "METHOD_NOT_ALLOWED")):
            self.assertEqual(response.status_code, {"PARSE_ERROR": 400, "UNSUPPORTED_MEDIA_TYPE": 415, "METHOD_NOT_ALLOWED": 405}[code])
            self.assertEqual(response["Content-Type"], "application/json")
            self.assertEqual(response.data["error"]["code"], code)

    def test_unknown_place_returns_location_not_found(self):
        with patch(
            "planner.services.geocoding._http_get",
            return_value=FakeResponse(200, []),
        ):
            response = self.client.get(
                "/api/route/",
                {"start": "Not A Real Place 94731", "finish": "Dallas, TX"},
            )
        self.assertEqual(response.status_code, 422)
        self.assertEqual(response.data["error"]["code"], "LOCATION_NOT_FOUND")
        self.assertEqual(response.data["error"]["field"], "start")

    def test_routing_errors(self):
        with patch(
            "planner.services.routing._http_get",
            side_effect=requests.Timeout,
        ):
            timeout = self.client.get(
                "/api/route/",
                {"start": "Chicago, IL", "finish": "Dallas, TX"},
            )
        self.assertEqual(timeout.status_code, 504)
        self.assertEqual(timeout.data["error"]["code"], "ROUTING_TIMEOUT")

        with patch(
            "planner.services.routing._http_get",
            return_value=FakeResponse(400, {"code": "NoRoute"}),
        ):
            no_route = self.client.get(
                "/api/route/",
                {"start": "Chicago, IL", "finish": "Dallas, TX"},
            )
        self.assertEqual(no_route.status_code, 422)
        self.assertEqual(no_route.data["error"]["code"], "NO_ROUTE")

    def test_gzip_response(self):
        with patch(
            "planner.services.routing._http_get",
            return_value=FakeResponse(200, load_fixture("osrm_chicago_dallas.json")),
        ):
            response = self.client.get(
                "/api/route/",
                {"start": "Chicago, IL", "finish": "Dallas, TX"},
                HTTP_ACCEPT_ENCODING="gzip",
            )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Encoding"], "gzip")

    def test_no_stations(self):
        FuelStation.objects.all().delete()
        with patch("planner.services.routing._http_get") as route, patch("planner.services.geocoding._http_get") as geo:
            response = self.client.get("/api/route/", {"start": "Chicago, IL", "finish": "Dallas, TX"})
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.data["error"]["code"], "DATA_NOT_LOADED")
        route.assert_not_called(); geo.assert_not_called()
