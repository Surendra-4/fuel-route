from unittest.mock import patch

import requests
from django.core.cache import cache
from django.test import override_settings
from django.conf import settings

from planner.models import Place
from planner.services.errors import PlannerError
from planner.services.geocoding import resolve_location
from planner.services.textnorm import normalize_place
from planner.tests.base import PlannerTestCase
from planner.tests.helpers import FakeResponse


class GeocodingTests(PlannerTestCase):
    @classmethod
    def setUpTestData(cls):
        rows = [
            ("New York", "NY", 40.7592, -73.9817, 146),
            ("Portland", "OR", 45.52, -122.68, 60),
            ("Portland", "ME", 43.66, -70.25, 14),
            ("Saint Louis", "MO", 38.63, -90.2, 68),
            ("Mc Calla", "AL", 33.3, -87.1, 1),
        ]
        Place.objects.bulk_create([
            Place(key=normalize_place(name), name=name, state=state,
                  latitude=lat, longitude=lon, zip_count=count)
            for name, state, lat, lon, count in rows
        ])

    def test_local_forms_and_state_guess(self):
        for query in ("New York, NY", "new york ny", "New York, NY, USA"):
            with self.subTest(query=query):
                result = resolve_location(query, "start")
                self.assertEqual(result.resolved_by, "local")
                self.assertEqual(result.name, "New York, NY")
        self.assertEqual(resolve_location("St. Louis, Missouri", "start").name, "Saint Louis, MO")
        self.assertEqual(resolve_location("McCalla, AL", "start").name, "Mc Calla, AL")
        guessed = resolve_location("Portland", "start")
        self.assertEqual(guessed.name, "Portland, OR")
        self.assertEqual(guessed.warnings[0]["code"], "STATE_GUESSED")
        self.assertEqual(resolve_location("Portland, ME", "start").warnings, [])

    def test_coordinates(self):
        for query in ("40.7,-74.0", "40.7 -74.0"):
            result = resolve_location(query, "finish")
            self.assertEqual(result.resolved_by, "coordinates")
            self.assertEqual(result.api_calls, 0)
        for query, code in (("95,10", "INVALID_COORDINATES"), ("51.5,-0.12", "OUTSIDE_USA")):
            with self.subTest(query=query), self.assertRaises(PlannerError) as raised:
                resolve_location(query, "finish")
            self.assertEqual(raised.exception.code, code)
            self.assertEqual(raised.exception.field, "finish")

    def test_geocoder_success_and_cache(self):
        body = [{"lat": "40.7570095", "lon": "-73.9859724", "display_name": "Times Square, Manhattan, New York, United States"}]
        with patch("planner.services.geocoding._http_get", return_value=FakeResponse(200, body)) as get:
            first = resolve_location("Times Square", "start")
            second = resolve_location("Times Square", "start")
        self.assertEqual(first.resolved_by, "geocoder")
        self.assertEqual(first.api_calls, 1)
        self.assertEqual(second.api_calls, 0)
        self.assertEqual(get.call_count, 1)
        self.assertEqual(get.call_args.kwargs["params"], {
            "q": "Times Square", "format": "jsonv2", "limit": 1, "countrycodes": "us"
        })

    def test_not_found_is_cached(self):
        with patch("planner.services.geocoding._http_get", return_value=FakeResponse(200, [])) as get:
            for _ in range(2):
                with self.assertRaises(PlannerError) as raised:
                    resolve_location("Unknown Landmark", "finish")
                self.assertEqual(raised.exception.code, "LOCATION_NOT_FOUND")
                self.assertEqual(raised.exception.field, "finish")
        self.assertEqual(get.call_count, 1)

    def test_disabled_fallback(self):
        with override_settings(FUEL_PLANNER={**settings.FUEL_PLANNER, "GEOCODER_FALLBACK_ENABLED": False}), patch(
            "planner.services.geocoding._http_get"
        ) as get:
            with self.assertRaises(PlannerError) as raised:
                resolve_location("Unknown", "start")
        self.assertEqual(raised.exception.code, "LOCATION_NOT_FOUND")
        get.assert_not_called()

    def test_geocoder_errors_are_not_cached(self):
        with patch("planner.services.geocoding._http_get", side_effect=requests.Timeout):
            with self.assertRaises(PlannerError) as raised:
                resolve_location("Timeout Place", "start")
        self.assertEqual(raised.exception.code, "GEOCODER_TIMEOUT")
        with patch("planner.services.geocoding._http_get", return_value=FakeResponse(500, {})):
            with self.assertRaises(PlannerError) as raised:
                resolve_location("Unavailable Place", "start")
        self.assertEqual(raised.exception.code, "GEOCODER_UNAVAILABLE")
        good = FakeResponse(200, [{"lat": "40.7", "lon": "-74.0", "display_name": "Good Place"}])
        with patch("planner.services.geocoding._http_get", return_value=good) as get:
            result = resolve_location("Timeout Place", "start")
        self.assertEqual(result.name, "Good Place")
        get.assert_called_once()

    def test_remote_outside_usa(self):
        body = [{"lat": "51.5", "lon": "-0.12", "display_name": "London"}]
        with patch("planner.services.geocoding._http_get", return_value=FakeResponse(200, body)):
            with self.assertRaises(PlannerError) as raised:
                resolve_location("London", "finish")
        self.assertEqual(raised.exception.code, "OUTSIDE_USA")
        self.assertEqual(raised.exception.field, "finish")
