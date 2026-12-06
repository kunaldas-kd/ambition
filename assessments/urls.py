from django.urls import path

from . import views

app_name = "assessments"

urlpatterns = [
    path("test-series/", views.test_series_view, name="test_series"),
    path("tests/<slug:slug>/", views.test_instructions_view, name="instructions"),
    path("tests/<slug:slug>/start/", views.start_test_view, name="start"),
    path("tests/attempt/<int:attempt_id>/take/", views.take_test_view, name="take"),
    path("tests/attempt/<int:attempt_id>/save/", views.save_answer_api, name="save_answer"),
    path("tests/attempt/<int:attempt_id>/submit/", views.submit_test_view, name="submit"),
    path("tests/attempt/<int:attempt_id>/result/", views.attempt_result_view, name="result"),
]
