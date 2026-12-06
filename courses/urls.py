from django.urls import path

from . import views

app_name = "courses"

urlpatterns = [
    path("", views.course_list_view, name="list"),
    path("syllabus/", views.syllabus_directory_view, name="syllabus_directory"),
    path("syllabus/view/<int:version_id>/", views.syllabus_pdf_inline_view, name="syllabus_pdf_view"),
    path("syllabus/download/<int:version_id>/", views.syllabus_pdf_download_view, name="syllabus_pdf_download"),
    path("<slug:slug>/", views.course_detail_view, name="detail"),
]
