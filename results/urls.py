from django.urls import path

from . import views

app_name = "results"

urlpatterns = [
    path("", views.public_results_view, name="list"),
    path("alumni/", views.public_alumni_view, name="alumni_list"),
]
