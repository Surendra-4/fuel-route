"""Load US truck stops and their mean retail prices in dollars per gallon."""

import csv
from argparse import ArgumentParser
from collections import defaultdict
from statistics import mean

from django.conf import settings
from django.core.cache import cache
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from planner.models import FuelStation, Place
from planner.services.stations import reset_station_index
from planner.services.textnorm import US_STATES, normalize_place


class Command(BaseCommand):
    help = "Replace fuel stations with prices matched to the local US place table."

    def add_arguments(self, parser: ArgumentParser) -> None:
        parser.add_argument("--path", default=settings.FUEL_CSV_PATH)
        parser.add_argument("--max-unmatched-pct", type=float, default=1.0)

    def handle(self, *args, **options) -> None:
        places = {
            (key, state): (lat, lon)
            for key, state, lat, lon in Place.objects.values_list(
                "key", "state", "latitude", "longitude"
            )
        }
        if not places:
            raise CommandError("No places loaded. Run load_places before load_stations.")

        rows_read = non_us = bad_prices = 0
        first_rows = {}
        prices = defaultdict(list)
        with open(options["path"], newline="", encoding="utf-8-sig") as source:
            for raw in csv.DictReader(source):
                rows_read += 1
                row = {key: value.strip() for key, value in raw.items()}
                row["State"] = row["State"].upper()
                if row["State"] not in US_STATES:
                    non_us += 1
                    continue
                try:
                    price = float(row["Retail Price"])
                except ValueError:
                    price = float("nan")
                if not 0 < price < 20:
                    bad_prices += 1
                    continue
                opis_id = int(row["OPIS Truckstop ID"])
                first_rows.setdefault(opis_id, row)
                prices[opis_id].append(price)

        stations = []
        unmatched = 0
        missing_cities = set()
        for opis_id, row in first_rows.items():
            city, state = row["City"], row["State"]
            coords = places.get((normalize_place(city), state))
            if coords is None:
                unmatched += 1
                missing_cities.add(f"{city}, {state}")
                continue
            stations.append(FuelStation(
                opis_id=opis_id,
                name=" ".join(row["Truckstop Name"].replace("â€™", "'").split()),
                address=row["Address"],
                city=city,
                state=state,
                rack_id=int(row["Rack ID"]),
                price=mean(prices[opis_id]),
                price_rows=len(prices[opis_id]),
                latitude=coords[0],
                longitude=coords[1],
            ))

        if unmatched * 100 > options["max_unmatched_pct"] * len(first_rows):
            examples = "; ".join(sorted(missing_cities)[:10])
            raise CommandError(f"{unmatched} stations unmatched. Unmatched cities: {examples}")

        with transaction.atomic():
            FuelStation.objects.all().delete()
            FuelStation.objects.bulk_create(stations, batch_size=2000)
        cache.clear()
        reset_station_index()
        for label, count in (
            ("rows read", rows_read),
            ("non-US skipped", non_us),
            ("bad prices", bad_prices),
            ("US rows", rows_read - non_us - bad_prices),
            ("stations created", len(stations)),
            ("unmatched", unmatched),
        ):
            self.stdout.write(f"{label}: {count}")
        for city in sorted(missing_cities):
            self.stdout.write(city)
