"""Build the offline US place table from GeoNames postal coordinates."""

import csv
from collections import Counter, defaultdict
from io import BytesIO, TextIOWrapper
from statistics import mean
from zipfile import ZipFile

import requests
from django.conf import settings
from django.core.management.base import BaseCommand

from planner.services.textnorm import US_STATES, normalize_place

SOURCE = "https://download.geonames.org/export/zip/US.zip"


class Command(BaseCommand):
    help = "Download GeoNames postal coordinates and build the US places CSV."

    def handle(self, *args, **options) -> None:
        response = requests.get(
            SOURCE,
            headers={"User-Agent": settings.FUEL_PLANNER["HTTP_USER_AGENT"]},
            timeout=60,
        )
        response.raise_for_status()
        groups = defaultdict(list)
        with ZipFile(BytesIO(response.content)) as archive:
            with archive.open("US.txt") as raw, TextIOWrapper(raw, encoding="utf-8") as lines:
                for row in csv.reader(lines, delimiter="\t"):
                    name, state = row[2], row[4]
                    if state not in US_STATES:
                        continue
                    try:
                        lat, lon = float(row[9]), float(row[10])
                    except ValueError:
                        continue
                    groups[normalize_place(name), state].append((name, lat, lon))

        places = []
        for (_, state), entries in groups.items():
            names, lats, lons = zip(*entries)
            counts = Counter(names)
            display = min(counts, key=lambda name: (-counts[name], name))
            places.append((display, state, round(mean(lats), 5), round(mean(lons), 5), len(entries)))
        with settings.PLACES_CSV_PATH.open("w", newline="", encoding="utf-8") as output:
            writer = csv.writer(output, lineterminator="\n")
            writer.writerow(("name", "state", "latitude", "longitude", "zip_count"))
            writer.writerows(sorted(places, key=lambda place: (place[1], place[0])))

        with settings.FUEL_CSV_PATH.open(newline="", encoding="utf-8-sig") as prices:
            fuel_cities = {
                (normalize_place(row["City"]), row["State"])
                for row in csv.DictReader(prices)
                if row["State"] in US_STATES
            }
        missing = fuel_cities.difference(groups)
        self.stdout.write(f"fuel cities covered: {len(fuel_cities) - len(missing)} / {len(fuel_cities)}")
        for city, state in sorted(missing):
            self.stdout.write(f"{city}, {state}")
