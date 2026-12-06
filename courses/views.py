"""Public course catalog, search/filter, digital syllabus PDF viewer, and PDF download."""
import os

from django.db.models import Q
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404, render
from django.views.decorators.clickjacking import xframe_options_sameorigin

from students.models import Enrolment

from .models import Category, Course, SyllabusVersion


def course_list_view(request):
    keyword = (request.GET.get("q") or "").strip()
    category_slug = (request.GET.get("category") or "").strip()
    mode = (request.GET.get("mode") or "").strip()

    courses = (
        Course.objects.select_related("category")
        .filter(is_published=True, is_active=True)
        .order_by("-is_featured", "title")
    )

    if keyword:
        courses = courses.filter(
            Q(title__icontains=keyword)
            | Q(short_summary__icontains=keyword)
            | Q(description__icontains=keyword)
            | Q(category__name__icontains=keyword)
            | Q(category__exams_covered__icontains=keyword)
        )
    if category_slug:
        courses = courses.filter(category__slug=category_slug)
    if mode:
        courses = courses.filter(learning_mode=mode)

    categories = Category.objects.filter(is_active=True)
    return render(
        request,
        "courses/course_list.html",
        {
            "courses": courses,
            "categories": categories,
            "keyword": keyword,
            "selected_category": category_slug,
            "selected_mode": mode,
            "learning_modes": Course.LearningMode.choices,
        },
    )


def course_detail_view(request, slug):
    course = get_object_or_404(
        Course.objects.select_related("category"),
        slug=slug,
        is_published=True,
        is_active=True,
    )
    version_param = request.GET.get("version")
    published_versions = list(
        course.syllabus_versions.filter(
            status__in=[SyllabusVersion.Status.PUBLISHED, SyllabusVersion.Status.ARCHIVED]
        ).order_by("-published_at", "-updated_at")
    )

    selected_syllabus = None
    if version_param:
        selected_syllabus = next((v for v in published_versions if v.version_label == version_param), None)
    if not selected_syllabus:
        selected_syllabus = next(
            (v for v in published_versions if v.status == SyllabusVersion.Status.PUBLISHED),
            published_versions[0] if published_versions else None,
        )

    faculty_members = course.faculty_members.filter(is_published=True, is_verified=True)
    public_materials = course.materials.filter(is_active=True, is_public=True)[:6]
    batches = course.batches.filter(is_active=True, is_archived=False)

    return render(
        request,
        "courses/course_detail.html",
        {
            "course": course,
            "selected_syllabus": selected_syllabus,
            "published_versions": published_versions,
            "faculty_members": faculty_members,
            "public_materials": public_materials,
            "batches": batches,
        },
    )


def syllabus_directory_view(request):
    """Public digital syllabus browser listing all published course syllabus PDFs."""
    courses = (
        Course.objects.select_related("category")
        .filter(is_published=True, is_active=True)
        .prefetch_related("syllabus_versions")
    )
    return render(request, "courses/syllabus_directory.html", {"courses": courses})


def _get_accessible_syllabus_pdf(request, version_id) -> SyllabusVersion:
    syllabus = get_object_or_404(SyllabusVersion.objects.select_related("course"), pk=version_id)
    user = request.user
    is_staff = bool(
        user.is_authenticated
        and (getattr(user, "is_admin_staff", False) or getattr(user, "is_content_manager", False))
    )
    is_enrolled = bool(
        user.is_authenticated
        and getattr(user, "is_student_user", False)
        and Enrolment.objects.filter(
            student__user=user,
            course=syllabus.course,
            status=Enrolment.Status.ACTIVE,
        ).exists()
    )
    if not is_staff:
        allowed_status = syllabus.status in {SyllabusVersion.Status.PUBLISHED, SyllabusVersion.Status.ARCHIVED}
        if not allowed_status or not syllabus.course.is_active or (not syllabus.course.is_published and not is_enrolled):
            raise Http404("Syllabus PDF is not available.")
    if not syllabus.syllabus_pdf or not os.path.exists(syllabus.syllabus_pdf.path):
        raise Http404("Syllabus PDF file is not available yet.")
    return syllabus


@xframe_options_sameorigin
def syllabus_pdf_inline_view(request, version_id):
    """Stream syllabus PDF inline for in-browser PDF viewing."""
    syllabus = _get_accessible_syllabus_pdf(request, version_id)
    filename = f"{syllabus.course.slug}-syllabus-{syllabus.version_label}.pdf"
    return FileResponse(
        open(syllabus.syllabus_pdf.path, "rb"),
        as_attachment=False,
        filename=filename,
        content_type="application/pdf",
    )


def syllabus_pdf_download_view(request, version_id):
    """Download syllabus PDF file."""
    syllabus = _get_accessible_syllabus_pdf(request, version_id)
    filename = f"{syllabus.course.slug}-syllabus-{syllabus.version_label}.pdf"
    return FileResponse(
        open(syllabus.syllabus_pdf.path, "rb"),
        as_attachment=True,
        filename=filename,
        content_type="application/pdf",
    )
