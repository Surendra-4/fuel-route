from unittest.mock import patch

from django.core.cache import cache
from django.test import TestCase


class PlannerTestCase(TestCase):
    def setUp(self) -> None:
        super().setUp()
        cache.clear()
        network = patch(
            "requests.sessions.Session.request",
            side_effect=AssertionError("network call in a test"),
        )
        network.start()
        self.addCleanup(network.stop)
