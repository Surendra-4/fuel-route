from planner.tests.base import PlannerTestCase
from django.urls import reverse


class MapPageTests(PlannerTestCase):
    def test_location_fields_offer_local_suggestions(self):
        response = self.client.get("/map/")
        self.assertContains(response, f'data-places-url="{reverse("planner:places")}"')
        self.assertContains(response, 'role="combobox"', count=2)
        for field in ("start", "finish"):
            self.assertContains(response, f'aria-controls="{field}-places"')
            self.assertContains(response, f'id="{field}-places" role="listbox"')

    def test_start_fuel_row_uses_its_own_price_source(self):
        body = self.client.get("/map/").content.decode()
        self.assertIn("const source = plan.start_fuel.station;", body)
        self.assertIn("Number(source.price_per_gallon).toFixed(3)", body)
        self.assertIn('start_fuel_station: "$"', body)
        self.assertNotIn("plan.stops[0].price_per_gallon", body)

    def test_map_page_assets_and_form(self):
        response = self.client.get("/map/")
        body = response.content.decode()
        self.assertEqual(response.status_code, 200)
        self.assertIn('id="map"', body)
        self.assertIn("sha256-p4NxAoJBhIIN+hmNHrzRCf9tD/miZyoHS5obTRR9BMY=", body)
        self.assertIn("sha256-20nQCchB9co0qIjJZRGuk2/Z9VM+kNiyxNV1lvTlZBo=", body)
        self.assertIn("tile.openstreetmap.org", body)
        self.assertIn('href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors', body)
        self.assertIn("/api/route/", body)
        self.assertContains(response, "Starting point")
        self.assertContains(response, "Destination")
        self.assertContains(response, 'role="status"')
        self.assertContains(response, '<h3 id="next-title">Next fuel stop</h3>', html=True)
        self.assertContains(response, '<details id="breakdown">')
        self.assertNotContains(response, '<details id="breakdown" open')
        self.assertIn(".route-marker { display: flex; align-items: center; justify-content: center;", body)
        self.assertIn(".route-marker-start, .route-marker-finish { background: #b34d2e; }", body)
        self.assertIn("const iconAnchor = endpoint ? [15, 47] : [15, 15];", body)
        self.assertIn("zIndexOffset: endpoint ? 1000 : 0", body)
        self.assertNotIn("innerHTML", body)

    def test_root_redirects_and_query_is_escaped(self):
        response = self.client.get("/")
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response["Location"], "/map/")
        body = self.client.get("/map/?start=<script>alert(1)</script>&finish=x").content.decode()
        self.assertNotIn("<script>alert(1)</script>", body)
