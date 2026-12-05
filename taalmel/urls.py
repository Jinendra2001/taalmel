from urllib.parse import quote

from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.contrib.auth.views import LoginView, LogoutView
from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from django.db import connection
from django.http import JsonResponse
from django.urls import include, path
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_safe
from django.views.generic import TemplateView

from operations import trial


landing = TemplateView.as_view(
    template_name="operations/landing.html",
    extra_context={"page_key": "product"},
)
workspace = login_required(never_cache(TemplateView.as_view(template_name="operations/app.html")))


class ContactView(TemplateView):
    template_name = "operations/contact.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        email = settings.TAALMEL_CONTACT_EMAIL
        try:
            validate_email(email)
        except ValidationError:
            email = ""
        context.update(
            page_key="contact",
            contact_email=email,
            contact_href=f"mailto:{quote(email, safe='@+')}" if email else "",
        )
        return context


@require_safe
def health(request):
    with connection.cursor() as cursor:
        cursor.execute("SELECT 1")
        cursor.fetchone()
    return JsonResponse({"ok": True})


urlpatterns = [
    path("", landing, name="home"),
    path("product/", landing, name="product"),
    path(
        "idea/",
        TemplateView.as_view(template_name="operations/idea.html", extra_context={"page_key": "idea"}),
        name="idea",
    ),
    path(
        "about/",
        TemplateView.as_view(template_name="operations/founder.html", extra_context={"page_key": "founder"}),
        name="founder",
    ),
    path("contact/", ContactView.as_view(), name="contact"),
    path("app/", workspace, name="workspace"),
    path("demo/", trial.picker, name="demo"),
    path("demo/start/", trial.start, name="demo_start"),
    path("demo/workspace/", trial.workspace, name="demo_workspace"),
    path("login/", LoginView.as_view(template_name="operations/login.html"), name="login"),
    path("logout/", LogoutView.as_view(), name="logout"),
    path("health/", health, name="health"),
    path("api/", include("operations.urls")),
]
