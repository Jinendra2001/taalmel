from django.http import JsonResponse
from django.views.decorators.http import require_GET

from . import insights
from .views import api_view


@require_GET
@api_view
def insights_view(request):
    return JsonResponse(insights.dashboard(request.user, request.GET.get("event_id")))
