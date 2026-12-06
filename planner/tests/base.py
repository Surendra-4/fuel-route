from unittest.mock import patch

from django.core.cache import cache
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
