from django.urls import path

from . import views

app_name = "notices"

urlpatterns = [
    path("exam-updates/", views.exam_updates_view, name="exam_updates"),
    path("current-affairs/", views.current_affairs_list_view, name="current_affairs"),
    path("current-affairs/<slug:slug>/", views.current_affairs_detail_view, name="current_affairs_detail"),
    path("current-affairs/<slug:slug>/pdf/", views.current_affairs_pdf_view, name="current_affairs_pdf"),
]
