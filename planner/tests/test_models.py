from django.db import IntegrityError, transaction

from planner.models import FuelStation, Place
from planner.tests.base import PlannerTestCase


class ModelConstraintTests(PlannerTestCase):
    def test_unique_place_key_within_state(self):
        fields = dict(key="dallas", name="Dallas", state="TX",
                      latitude=32.78, longitude=-96.8, zip_count=1)
        Place.objects.create(**fields)
        with self.assertRaises(IntegrityError), transaction.atomic():
            Place.objects.create(**fields)

    def test_unique_fuel_station_opis_id(self):
        fields = dict(opis_id=7, name="Truck stop", address="Exit 1",
                      city="Dallas", state="TX", rack_id=10, price=3.0,
                      price_rows=1, latitude=32.78, longitude=-96.8)
        FuelStation.objects.create(**fields)
        with self.assertRaises(IntegrityError), transaction.atomic():
            FuelStation.objects.create(**fields)
