from django.urls import path

from planner.views import RoutePlanView, map_page, place_suggestions

app_name = "planner"
urlpatterns = [
    path("api/route/", RoutePlanView.as_view(), name="route"),
    path("api/route", RoutePlanView.as_view()),
    path("api/places/", place_suggestions, name="places"),
    path("map/", map_page, name="map"),
]
