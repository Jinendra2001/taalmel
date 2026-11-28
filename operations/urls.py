from django.urls import path

from . import views


urlpatterns = [
    path("snapshot/", views.snapshot_view, name="snapshot"),
    path("propose/", views.propose_view, name="propose"),
    path("voice/", views.voice_view, name="voice"),
    path("speak/", views.speak_view, name="speak"),
    path("confirm/", views.confirm_view, name="confirm"),
    path("action/", views.action_view, name="action"),
]
