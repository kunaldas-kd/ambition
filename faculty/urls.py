from django.urls import path

from . import views

app_name = "faculty"

urlpatterns = [
    path("", views.public_faculty_list_view, name="list"),
    path("dashboard/", views.faculty_dashboard_view, name="dashboard"),
    path("batches/<int:batch_id>/", views.faculty_batch_detail_view, name="batch_detail"),
    path("resources/", views.faculty_resources_view, name="resources"),
]
