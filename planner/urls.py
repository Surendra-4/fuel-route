from django.urls import path

from planner.views import RoutePlanView, map_page

app_name = "planner"
urlpatterns = [
    path("api/route/", RoutePlanView.as_view(), name="route"),
    path("api/route", RoutePlanView.as_view()),
    path("map/", map_page, name="map"),
]
