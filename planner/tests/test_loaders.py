from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory

from django.core.cache import cache
from django.core.management import CommandError, call_command

from planner.models import FuelStation, Place
from planner.tests.base import PlannerTestCase


class LoadPlacesTests(PlannerTestCase):
    def test_load_places_normalizes_keys_and_replaces_rows(self) -> None:
        with TemporaryDirectory() as directory:
            path = Path(directory) / "places.csv"
            path.write_text(
                "name,state,latitude,longitude,zip_count\n"
                "Saint Louis,MO,38.6,-90.3,1\n"
                "Mc Calla,AL,33.3,-87.0,2\n"
                "Fort Worth,TX,32.7,-97.3,3\n"
                "Portland,OR,45.5,-122.7,4\n",
                encoding="utf-8",
            )
            for _ in range(2):
                out = StringIO()
                call_command("load_places", path=path, stdout=out)
                self.assertIn("4", out.getvalue())
                self.assertEqual(Place.objects.count(), 4)
                self.assertSetEqual(
                    set(Place.objects.values_list("key", flat=True)),
                    {"st louis", "mccalla", "ft worth", "portland"},
                )


class LoadStationsTests(PlannerTestCase):
    @classmethod
    def setUpTestData(cls) -> None:
        Place.objects.create(
            name="Big Cabin", key="big cabin", state="OK",
            latitude=36.534, longitude=-95.225, zip_count=1,
        )

    def setUp(self) -> None:
        super().setUp()
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "stations.csv"
        self.path.write_text(
            "OPIS Truckstop ID,Truckstop Name,Address,City,State,Rack ID,Retail Price\n"
            "7,Stuckeyâ€™s  Stop, Exit 1,Big Cabin  ,ok,3,3.10\n"
            "7,New name,Exit 1,Big Cabin,OK,3,3.50\n"
            "8,Canadian station,Main St,Kingston,ON,4,3.30\n"
            "9,Bad price,Exit 4,Big Cabin,OK,3,NaN\n",
            encoding="utf-8-sig",
        )

    def add_unmatched(self) -> None:
        with self.path.open("a", encoding="utf-8") as file:
            file.write("10,Unmatched,Exit 2,Unknown City,OK,3,4.0\n")

    def load(self, **options) -> str:
        out = StringIO()
        call_command("load_stations", path=self.path, stdout=out, **options)
        return out.getvalue()

    def test_duplicates_non_us_bad_prices_and_padded_city(self) -> None:
        self.load()
        station = FuelStation.objects.get()
        self.assertEqual(station.opis_id, 7)
        self.assertEqual(station.price_rows, 2)
        self.assertAlmostEqual(station.price, 3.30)
        self.assertEqual(station.city, "Big Cabin")
        self.assertEqual(station.state, "OK")
        self.assertEqual(station.name, "Stuckey's Stop")
        self.assertEqual(station.address, "Exit 1")
        self.assertEqual((station.latitude, station.longitude), (36.534, -95.225))

    def test_unmatched_city_aborts_and_preserves_existing_stations(self) -> None:
        self.load()
        existing = list(FuelStation.objects.values())
        self.add_unmatched()
        with self.assertRaisesRegex(CommandError, "Unknown City"):
            self.load()
        self.assertEqual(list(FuelStation.objects.values()), existing)

    def test_unmatched_city_skipped_within_tolerance(self) -> None:
        self.add_unmatched()
        self.assertIn("Unknown City", self.load(max_unmatched_pct=100))
        self.assertEqual(FuelStation.objects.get().opis_id, 7)

    def test_load_clears_cached_results(self) -> None:
        cache.set("cached-route", "old")
        self.load()
        self.assertIsNone(cache.get("cached-route"))
