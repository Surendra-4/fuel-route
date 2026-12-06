from django.contrib import admin

from .models import FuelStation, Place


@admin.register(Place)
class PlaceAdmin(admin.ModelAdmin):
    list_display = ("name", "state", "latitude", "longitude", "zip_count")
    search_fields = ("name", "key")
    list_filter = ("state",)


@admin.register(FuelStation)
class FuelStationAdmin(admin.ModelAdmin):
    list_display = ("opis_id", "name", "city", "state", "price", "price_rows")
    search_fields = ("name", "city", "address")
    list_filter = ("state",)
