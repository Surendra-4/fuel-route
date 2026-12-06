import numpy as np

from planner.services.geometry import decode_polyline, path_miles, resample
from planner.tests.base import PlannerTestCase
from planner.tests.helpers import encode_polyline


class GeometryTests(PlannerTestCase):
    def test_decode_standard_vector(self):
        points = decode_polyline("_p~iF~ps|U_ulLnnqC_mqNvxq`@")
        np.testing.assert_array_equal(
            points, [[38.5, -120.2], [40.7, -120.95], [43.252, -126.453]]
        )

    def test_decode_empty(self):
        self.assertEqual(decode_polyline("").shape, (0, 2))

    def test_round_trip_random_points(self):
        rng = np.random.default_rng(42)
        points = rng.uniform((-90, -180), (90, 180), size=(500, 2))
        decoded = decode_polyline(encode_polyline(points))
        np.testing.assert_array_equal(decoded, np.round(points, 5))

    def test_path_miles_degree_of_latitude(self):
        cumulative = path_miles(np.array([[40.0, -100.0], [41.0, -100.0]]))
        self.assertEqual(cumulative[0], 0)
        self.assertAlmostEqual(cumulative[1], 69.09, delta=0.01)

    def test_resample_endpoints_counts_and_spacing(self):
        points = np.array([[30.0, -100.0], [31.0, -99.5], [32.0, -98.0]])
        for total, step, count in [(100.0, 0.05, 2001), (2799.0, 0.5, 5599)]:
            with self.subTest(total=total):
                lat, lon, miles = resample(points, total)
                np.testing.assert_allclose([lat[0], lon[0]], points[0])
                np.testing.assert_allclose([lat[-1], lon[-1]], points[-1])
                self.assertEqual(miles[0], 0)
                self.assertEqual(miles[-1], total)
                self.assertAlmostEqual(len(miles), count, delta=1)
                self.assertLessEqual(np.max(np.diff(miles)), step + 1e-9)

    def test_resample_invalid_paths(self):
        points = np.array([[40.0, -100.0], [41.0, -100.0]])
        for path, total in [(points[:1], 100), (points, 0), (points[[0, 0]], 100)]:
            with self.subTest(path=path.tolist(), total=total):
                with self.assertRaises(ValueError):
                    resample(path, total)
