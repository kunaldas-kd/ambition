from django.urls import path

from . import views

app_name = "materials"

urlpatterns = [
    path("", views.material_list_view, name="list"),
    path("<int:pk>/download/", views.material_download_view, name="download"),
]
