import numpy as np

from planner.models import FuelStation
from planner.services.errors import PlannerError
from planner.services.geometry import path_miles, resample
from planner.services.stations import build_candidates, get_station_index, match_stations
from planner.tests.base import PlannerTestCase


class StationMatchingTests(PlannerTestCase):
    def station(self, opis_id, lat, lon, price=3.0):
        FuelStation.objects.create(
            opis_id=opis_id, name=f"Station {opis_id}", address="Exit 1", city="Town",
            state="KS", latitude=lat, longitude=lon, rack_id=1, price=price, price_rows=1,
        )

    def candidates(self, width):
        points = np.array([[40.0, -100.0], [40.0, -99.0]])
        samples = resample(points, path_miles(points)[-1])
        index = get_station_index()
        matches = match_stations(index, *samples, 25.0)
        return build_candidates(index, *matches, width)

    def test_distance_and_route_mile(self):
        self.station(1, 40.03, -99.5)
        (candidate,) = self.candidates(5)
        self.assertAlmostEqual(candidate.off_route_miles, 2.07, delta=0.1)
        self.assertAlmostEqual(candidate.route_mile, 26.5, delta=0.6)

    def test_corridor_filters_distant_station(self):
        self.station(1, 40.2, -99.5)
        self.assertEqual(self.candidates(5), [])
        (candidate,) = self.candidates(25)
        self.assertAlmostEqual(candidate.off_route_miles, 13.8, delta=0.1)

    def test_cheapest_colocated_station(self):
        self.station(5, 40.01, -99.8, 3.60)
        self.station(9, 40.01, -99.8, 3.10)
        (candidate,) = self.candidates(5)
        self.assertEqual(get_station_index().opis_id[candidate.station], 9)
        self.assertEqual(candidate.price, 3.10)

    def test_route_mile_sort_order(self):
        self.station(1, 40, -99.1)
        self.station(2, 40, -99.9)
        self.station(3, 40, -99.5)
        candidates = self.candidates(5)
        opis_ids = get_station_index().opis_id
        self.assertEqual([opis_ids[c.station] for c in candidates], [2, 3, 1])

    def test_empty_station_table(self):
        with self.assertRaises(PlannerError) as caught:
            get_station_index()
        self.assertEqual(caught.exception.code, "DATA_NOT_LOADED")
        self.assertEqual(caught.exception.status, 503)
