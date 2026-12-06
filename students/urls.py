from django.urls import path

from . import views

app_name = "students"

urlpatterns = [
    path("dashboard/", views.student_dashboard_view, name="dashboard"),
    path("courses/", views.student_courses_view, name="courses"),
    path("syllabus/<int:course_id>/", views.student_syllabus_view, name="syllabus"),
    path("syllabus/<int:course_id>/toggle-topic/<int:topic_id>/", views.toggle_topic_progress_api, name="toggle_topic_progress"),
    path("timetable/", views.student_timetable_view, name="timetable"),
    path("attendance/", views.student_attendance_view, name="attendance"),
    path("materials/", views.student_materials_view, name="materials"),
    path("tests-results/", views.student_tests_and_results_view, name="tests_results"),
    path("payments/", views.student_payments_view, name="payments"),
    path("notifications/", views.student_notifications_view, name="notifications"),
    path("profile/", views.student_profile_view, name="profile"),
]
