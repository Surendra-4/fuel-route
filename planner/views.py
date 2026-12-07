"""HTTP views for route planning and the map page."""

from urllib.parse import urlencode

from django.urls import reverse
from django.http import HttpRequest, JsonResponse
from django.shortcuts import render
from django.views.decorators.http import require_GET
from rest_framework.response import Response
from rest_framework.views import APIView, exception_handler

from planner.serializers import RouteRequestSerializer
from planner.services.errors import PlannerError
from planner.services.geocoding import suggest_places
from planner.services.trip import plan_trip


def _validation_error(serializer):
    for field in ("start", "finish"):
        errors = serializer.errors.get(field)
        if errors:
            detail = errors[0]
            code = getattr(detail, "code", "invalid")
            if code in {"required", "blank", "null"}:
                error_code = "MISSING_PARAMETER"
            else:
                error_code = "INVALID_PARAMETER"
            return Response({"error": {"code": error_code, "message": str(detail), "field": field}}, status=400)
    return Response({"error": {"code": "INVALID_PARAMETER", "message": "Invalid request."}}, status=400)


def api_exception_handler(exc, context):
    response = exception_handler(exc, context)
    if response is None:
        return None
    response.data = {
        "error": {
            "code": getattr(exc, "default_code", "error").upper(),
            "message": str(getattr(exc, "detail", exc)),
        }
    }
    return response


class RoutePlanView(APIView):
    """Return a route and cost-minimizing fuel plan."""

    def _handle(self, data, request):
        serializer = RouteRequestSerializer(data=data)
        if not serializer.is_valid():
            return _validation_error(serializer)
        values = serializer.validated_data

        def builder(start_query, finish_query):
            query = urlencode({"start": start_query, "finish": finish_query})
            return request.build_absolute_uri(reverse("planner:map") + "?" + query)

        try:
            payload = plan_trip(values["start"], values["finish"], builder)
        except PlannerError as exc:
            error = {"code": exc.code, "message": exc.message}
            if exc.field is not None:
                error["field"] = exc.field
            return Response({"error": error}, status=exc.status)
        return Response(payload)

    def get(self, request):
        return self._handle(request.query_params, request)

    def post(self, request):
        return self._handle(request.data, request)


@require_GET
def place_suggestions(request: HttpRequest) -> JsonResponse:
    """List matching local places for a route endpoint field."""
    return JsonResponse({"places": suggest_places(request.GET.get("q", ""))})


def map_page(request):
    """Render the interactive route map page."""
    return render(request, "planner/map.html", {
        "api_url": reverse("planner:route"),
        "start": request.GET.get("start", ""),
        "finish": request.GET.get("finish", ""),
    })
