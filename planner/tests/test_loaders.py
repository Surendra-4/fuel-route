from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory

from django.core.management import call_command

from planner.models import Place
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
