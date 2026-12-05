from django.urls import path

from . import insight_views, views


urlpatterns = [
    path("snapshot/", views.snapshot_view, name="snapshot"),
    path("activity/", views.activity_view, name="activity"),
    path("insights/", insight_views.insights_view, name="insights"),
    path("propose/", views.propose_view, name="propose"),
    path("voice/", views.voice_view, name="voice"),
    path("speak/", views.speak_view, name="speak"),
    path("confirm/", views.confirm_view, name="confirm"),
    path("action/", views.action_view, name="action"),
]
