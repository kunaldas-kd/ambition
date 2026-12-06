"""Study materials public listing and permission-checked safe download."""
import os

from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.db.models import F, Q
from django.http import FileResponse
from django.shortcuts import get_object_or_404, redirect, render

from courses.models import Category, Course
from students.models import Enrolment

from .models import Material


def material_list_view(request):
    category_slug = (request.GET.get("category") or "").strip()
    course_slug = (request.GET.get("course") or "").strip()
    keyword = (request.GET.get("q") or "").strip()

    materials_qs = Material.objects.select_related("course", "category", "subject").filter(is_active=True)

    # Non-enrolled/anonymous visitors only see public materials; enrolled students also see their course materials
    enrolled_course_ids = []
    if request.user.is_authenticated:
        if request.user.is_admin_staff or request.user.is_content_manager or request.user.is_faculty_member:
            pass  # Authorized academic staff/faculty can browse active materials
        elif hasattr(request.user, "student_profile"):
            enrolled_course_ids = list(
                Enrolment.objects.filter(
                    student=request.user.student_profile,
                    status=Enrolment.Status.ACTIVE,
                ).values_list("course_id", flat=True)
            )
            materials_qs = materials_qs.filter(Q(is_public=True) | Q(course_id__in=enrolled_course_ids))
        else:
            materials_qs = materials_qs.filter(is_public=True)
    else:
        materials_qs = materials_qs.filter(is_public=True)

    if category_slug:
        materials_qs = materials_qs.filter(Q(category__slug=category_slug) | Q(course__category__slug=category_slug))
    if course_slug:
        materials_qs = materials_qs.filter(course__slug=course_slug)
    if keyword:
        materials_qs = materials_qs.filter(Q(title__icontains=keyword) | Q(description__icontains=keyword))

    return render(
        request,
        "public/materials.html",
        {
            "materials": materials_qs,
            "categories": Category.objects.filter(is_active=True),
            "courses": Course.objects.filter(is_published=True, is_active=True),
            "selected_category": category_slug,
            "selected_course": course_slug,
            "keyword": keyword,
        },
    )


def material_download_view(request, pk):
    material = get_object_or_404(Material, pk=pk, is_active=True)
    if not material.is_public:
        if not request.user.is_authenticated:
            return redirect(f"/accounts/login/?next={request.path}")
        authorized = False
        if request.user.is_admin_staff or request.user.is_content_manager:
            authorized = True
        elif request.user.is_faculty_member and hasattr(request.user, "faculty_profile") and material.course_id:
            from academics.models import Batch
            fac = request.user.faculty_profile
            authorized = (
                fac.courses.filter(pk=material.course_id).exists()
                or Batch.objects.filter(faculty=fac, course_id=material.course_id).exists()
            )
        elif hasattr(request.user, "student_profile") and material.course_id:
            authorized = Enrolment.objects.filter(
                student=request.user.student_profile,
                course_id=material.course_id,
                status=Enrolment.Status.ACTIVE,
            ).exists()
        if not authorized:
            raise PermissionDenied("This study material is restricted to actively enrolled students of this course.")

    if not material.has_file or not os.path.exists(material.file.path):
        messages.error(request, "This study material file is currently unavailable. Please contact the institute.")
        return redirect("materials:list")

    if request.method == "GET":
        Material.objects.filter(pk=material.pk).update(download_count=F("download_count") + 1)
    filename = os.path.basename(material.file.name)
    return FileResponse(open(material.file.path, "rb"), as_attachment=True, filename=filename)
