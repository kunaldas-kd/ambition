from django.urls import path

from . import views

app_name = "marketing"

urlpatterns = [
    path("opt-out/<uuid:token>/", views.opt_out_view, name="opt_out"),
    path("t/<slug:slug>/", views.campaign_track_view, name="track"),
]
