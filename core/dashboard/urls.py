from django.urls import path

from . import views_academics, views_automation, views_core, views_excel, views_operations

app_name = "dashboard"

urlpatterns = [
    path("", views_core.dashboard_home_view, name="home"),
    path("setup/", views_core.ambition_setup_view, name="setup"),
    path("excel-template/<str:module>/", views_excel.download_excel_template_view, name="excel_template"),
    path("excel-import/<str:module>/", views_excel.import_excel_view, name="excel_import"),
    path("students/", views_operations.students_manage_view, name="students"),
    path("faculty/", views_academics.faculty_manage_view, name="faculty"),
    path("courses/", views_academics.courses_view, name="courses"),
    path("categories/", views_academics.categories_view, name="categories"),
    path("syllabus/", views_academics.syllabus_view, name="syllabus"),
    path("batches/", views_academics.batches_view, name="batches"),
    path("timetable/", views_academics.timetable_view, name="timetable"),
    path("attendance/", views_academics.attendance_manage_view, name="attendance"),
    path("enquiries/", views_operations.enquiries_manage_view, name="enquiries"),
    path("enrolments/", views_operations.enrolments_manage_view, name="enrolments"),
    path("materials/", views_academics.materials_manage_view, name="materials"),
    path("notices/", views_academics.notices_manage_view, name="notices"),
    path("tests/", views_operations.tests_manage_view, name="tests"),
    path("results/", views_operations.results_manage_view, name="results"),
    path("alumni/", views_operations.alumni_manage_view, name="alumni"),
    path("reminders/", views_automation.reminders_manage_view, name="reminders"),
    path("marketing/", views_automation.marketing_manage_view, name="marketing"),
    path("notifications/", views_automation.notifications_center_view, name="notifications"),
    path("payments/", views_operations.payments_manage_view, name="payments"),
    path("payments/<int:pk>/receipt/", views_operations.payment_receipt_view, name="payment_receipt"),
    path("reports/", views_core.reports_view, name="reports"),
    path("reports/export/<str:report_type>/", views_core.export_report_csv_view, name="export_report"),
    path("settings/", views_core.site_settings_view, name="settings"),
]
