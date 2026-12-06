import requests

from planner.tests.base import PlannerTestCase


class TestNetworkGuard(PlannerTestCase):
    def test_real_request_fails(self):
        with self.assertRaisesRegex(AssertionError, "network call in a test"):
            requests.get("http://example.com")
