"""Load postal places from the generated US places CSV."""

import csv
from argparse import ArgumentParser

from django.conf import settings
from django.core.management.base import BaseCommand
from django.db import transaction

from planner.models import Place
from planner.services.textnorm import normalize_place


class Command(BaseCommand):
    help = "Replace the US place table with places from the supplied CSV."

    def add_arguments(self, parser: ArgumentParser) -> None:
        parser.add_argument("--path", default=settings.PLACES_CSV_PATH)

    def handle(self, *args, **options) -> None:
        with open(options["path"], newline="", encoding="utf-8") as source:
            places = [
                Place(
                    key=normalize_place(row["name"]),
                    name=row["name"],
                    state=row["state"],
                    latitude=float(row["latitude"]),
                    longitude=float(row["longitude"]),
                    zip_count=int(row["zip_count"]),
                )
                for row in csv.DictReader(source)
            ]
        with transaction.atomic():
            Place.objects.all().delete()
            Place.objects.bulk_create(places, batch_size=2000)
        self.stdout.write(f"Places loaded: {len(places)}")
