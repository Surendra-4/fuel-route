from io import StringIO
from unittest.mock import patch

from django.core.cache import cache
from django.core.management import call_command
from django.test import TestCase

from planner.services.stations import reset_station_index


class PlannerTestCase(TestCase):
    def setUp(self) -> None:
        super().setUp()
        cache.clear()
        reset_station_index()
        network = patch(
            "requests.sessions.Session.request",
            side_effect=AssertionError("network call in a test"),
        )
        network.start()
        self.addCleanup(network.stop)


class LoadedPlannerTestCase(PlannerTestCase):
    """Run against the complete local place and fuel-price datasets."""

    @classmethod
    def setUpTestData(cls) -> None:
        super().setUpTestData()
        call_command("load_places", stdout=StringIO())
        call_command("load_stations", stdout=StringIO())
