from django.contrib.auth.decorators import login_required
from django.contrib.auth.views import LoginView, LogoutView
from django.db import connection
from django.http import JsonResponse
from django.urls import include, path
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_safe
from django.views.generic import TemplateView


landing = TemplateView.as_view(template_name="operations/landing.html")
workspace = login_required(never_cache(TemplateView.as_view(template_name="operations/app.html")))


@never_cache
@require_safe
def home(request):
    if request.user.is_authenticated:
        return workspace(request)
    return landing(request)


@require_safe
def health(request):
    with connection.cursor() as cursor:
        cursor.execute("SELECT 1")
        cursor.fetchone()
    return JsonResponse({"ok": True})


urlpatterns = [
    path("", home, name="home"),
    path("app/", workspace, name="workspace"),
    path("login/", LoginView.as_view(template_name="operations/login.html"), name="login"),
    path("logout/", LogoutView.as_view(), name="logout"),
    path("health/", health, name="health"),
    path("api/", include("operations.urls")),
]
