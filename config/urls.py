"""Root URL configuration for AMBITION Government Job Academy."""
from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import include, path
from django.views.generic import RedirectView

urlpatterns = [
    path("admin/", RedirectView.as_view(pattern_name="dashboard:home", permanent=False), name="admin_shortcut"),
    path("admin/login/", RedirectView.as_view(pattern_name="accounts:admin_login", permanent=False, query_string=True), name="admin_login_shortcut"),
    path("admin/register/", RedirectView.as_view(pattern_name="accounts:admin_register", permanent=False, query_string=True), name="admin_register_shortcut"),
    path("faculty/login/", RedirectView.as_view(pattern_name="accounts:faculty_login", permanent=False, query_string=True), name="faculty_login_shortcut"),
    path("login/", RedirectView.as_view(pattern_name="accounts:login", permanent=False, query_string=True), name="login_shortcut"),
    path("register/", RedirectView.as_view(pattern_name="accounts:register", permanent=False, query_string=True), name="register_shortcut"),
    path("django-admin/", admin.site.urls),
    path("", include("core.urls")),
    path("accounts/", include("accounts.urls")),
    path("courses/", include("courses.urls")),
    path("admission/", include("admissions.urls")),
    path("faculty/", include("faculty.urls")),
    path("materials/", include("materials.urls")),
    path("results/", include("results.urls")),
    path("alumni/", RedirectView.as_view(pattern_name="results:alumni_list", permanent=False), name="alumni_shortcut"),
    path("student/", include("students.urls")),
    path("payments/", include("payments.urls")),
    path("marketing/", include("marketing.urls")),
    path("dashboard/", include("core.dashboard.urls")),
    path("", include("notices.urls")),
    path("", include("assessments.urls")),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)

handler404 = "core.views.custom_404_view"
handler403 = "core.views.custom_403_view"
