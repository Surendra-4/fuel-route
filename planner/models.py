from django.db import models


class Place(models.Model):
    key = models.CharField(max_length=64, db_index=True)
    name = models.CharField(max_length=64)
    state = models.CharField(max_length=2)
    latitude = models.FloatField()
    longitude = models.FloatField()
    zip_count = models.PositiveSmallIntegerField()

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["key", "state"], name="unique_place_key_state")
        ]

    def __str__(self) -> str:
        return f"{self.name}, {self.state}"


class FuelStation(models.Model):
    opis_id = models.PositiveIntegerField(unique=True)
    name = models.CharField(max_length=100)
    address = models.CharField(max_length=120)
    city = models.CharField(max_length=64)
    state = models.CharField(max_length=2, db_index=True)
    rack_id = models.PositiveIntegerField()
    price = models.FloatField()
    price_rows = models.PositiveSmallIntegerField()
    latitude = models.FloatField()
    longitude = models.FloatField()

    def __str__(self) -> str:
        return f"{self.name} ({self.city}, {self.state})"
