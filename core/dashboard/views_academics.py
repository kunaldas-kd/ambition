"""Admin Dashboard CRUD views for Categories, Courses, Syllabus, Batches, Timetable, Materials, Notices, Faculty."""
from django.contrib import messages
from django.core.paginator import Paginator
from django.db.models import Count, ProtectedError, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_http_methods

from academics.models import Batch, ClassSession, StudentAttendance
from academics.services import save_batch_attendance
from accounts.models import User
from core.models import AuditLog
from core.permissions import role_required
from core.validators import parse_int_id
from courses.models import Category, Course, SyllabusVersion
from faculty.models import FacultyProfile
from materials.models import Material
from notices.models import CurrentAffairsArticle, Notice

from .forms import (
    BatchForm,
    CategoryForm,
    ClassSessionForm,
    CourseForm,
    CurrentAffairsForm,
    FacultyForm,
    MaterialForm,
    NoticeForm,
    SyllabusVersionForm,
)

CONTENT_ROLES = (User.Role.SUPER_ADMIN, User.Role.ADMIN, User.Role.CONTENT_MANAGER)
OPS_ROLES = (User.Role.SUPER_ADMIN, User.Role.ADMIN)


@role_required(*CONTENT_ROLES)
@require_http_methods(["GET", "POST"])
def categories_view(request):
    edit_id = parse_int_id(request.GET.get("edit"))
    instance = get_object_or_404(Category, pk=edit_id) if edit_id else None
    form = CategoryForm(instance=instance)

    if request.method == "POST":
        action = request.POST.get("action", "save")
        if action == "toggle":
            cat = get_object_or_404(Category, pk=parse_int_id(request.POST.get("cat_id")))
            cat.is_active = not cat.is_active
            cat.save(update_fields=["is_active", "updated_at"])
            messages.success(request, f"Category '{cat.name}' updated.")
            return redirect("dashboard:categories")

        target_id = parse_int_id(request.POST.get("instance_id"))
        target = get_object_or_404(Category, pk=target_id) if target_id else None
        instance = target
        form = CategoryForm(request.POST, instance=target)
        if form.is_valid():
            cat = form.save()
            AuditLog.record(request, "CATEGORY_SAVED", f"Saved category '{cat.name}'", "Category", cat.id)
            messages.success(request, f"Category '{cat.name}' saved.")
            return redirect("dashboard:categories")

    categories = Category.objects.annotate(course_count=Count("courses")).order_by("display_order", "name")
    return render(request, "admin_dashboard/categories.html", {"categories": categories, "form": form, "editing": instance})


@role_required(*CONTENT_ROLES)
@require_http_methods(["GET", "POST"])
def courses_view(request):
    edit_id = parse_int_id(request.GET.get("edit"))
    instance = get_object_or_404(Course, pk=edit_id) if edit_id else None
    form = CourseForm(instance=instance)

    if request.method == "POST":
        action = request.POST.get("action", "save")
        if action == "toggle_publish":
            c = get_object_or_404(Course, pk=parse_int_id(request.POST.get("course_id")))
            c.is_published = not c.is_published
            c.save(update_fields=["is_published", "updated_at"])
            AuditLog.record(request, "COURSE_PUBLISH_TOGGLE", f"Toggled publish for '{c.title}' -> {c.is_published}", "Course", c.id)
            messages.success(request, f"Course '{c.title}' publication status updated.")
            return redirect("dashboard:courses")
        if action == "delete":
            c = get_object_or_404(Course, pk=parse_int_id(request.POST.get("course_id")))
            title = c.title
            try:
                c.delete()
                messages.info(request, f"Course '{title}' deleted.")
            except Exception:
                c.is_active = False
                c.is_published = False
                c.save()
                messages.warning(request, f"Course '{title}' has linked records, so it was archived instead.")
            return redirect("dashboard:courses")

        target_id = parse_int_id(request.POST.get("instance_id"))
        target = get_object_or_404(Course, pk=target_id) if target_id else None
        instance = target
        form = CourseForm(request.POST, request.FILES, instance=target)
        if form.is_valid():
            c = form.save(commit=False)
            if not c.institution:
                c.institution = getattr(request.user, "administered_institution", None) or request.user.institution
            c.save()
            AuditLog.record(request, "COURSE_SAVED", f"Saved course '{c.title}'", "Course", c.id)
            messages.success(request, f"Course '{c.title}' saved.")
            return redirect("dashboard:courses")

    q = (request.GET.get("q") or "").strip()
    cat = (request.GET.get("category") or "").strip()
    cat_id = parse_int_id(cat)
    courses_qs = Course.objects.select_related("category").all()
    if q:
        courses_qs = courses_qs.filter(Q(title__icontains=q) | Q(code__icontains=q))
    if cat_id:
        courses_qs = courses_qs.filter(category_id=cat_id)
    paginator = Paginator(courses_qs, 12)
    page_obj = paginator.get_page(request.GET.get("page"))
    return render(
        request,
        "admin_dashboard/courses.html",
        {
            "page_obj": page_obj,
            "categories": Category.objects.all(),
            "form": form,
            "editing": instance,
            "q": q,
            "selected_category": cat,
        },
    )


@role_required(*CONTENT_ROLES)
@require_http_methods(["GET", "POST"])
def syllabus_view(request):
    """PDF-Only Course Syllabus Upload & Version Management."""
    selected_course_id = parse_int_id(request.GET.get("course") or request.POST.get("course_context"))
    selected_version_id = parse_int_id(request.GET.get("version") or request.POST.get("version_context"))

    edit_version_id = parse_int_id(request.GET.get("edit_version"))
    editing_version = get_object_or_404(SyllabusVersion, pk=edit_version_id) if edit_version_id else None
    if editing_version:
        selected_course_id = editing_version.course_id
        selected_version_id = editing_version.id

    version_form = SyllabusVersionForm(
        instance=editing_version,
        initial={"course": selected_course_id} if (not editing_version and selected_course_id) else None,
    )

    if request.method == "POST":
        action = request.POST.get("action")
        if action in {"add_version", "save_version"}:
            vid = parse_int_id(request.POST.get("version_id"))
            target_ver = get_object_or_404(SyllabusVersion, pk=vid) if vid else None
            editing_version = target_ver
            version_form = SyllabusVersionForm(request.POST, request.FILES, instance=target_ver)
            if version_form.is_valid():
                v = version_form.save(commit=False)
                v.last_updated_by = request.user
                if v.status == SyllabusVersion.Status.PUBLISHED and not v.published_at:
                    v.published_at = timezone.now()
                v.save()
                AuditLog.record(
                    request,
                    "SYLLABUS_PDF_UPDATED" if target_ver else "SYLLABUS_PDF_UPLOADED",
                    f"{'Updated' if target_ver else 'Uploaded'} syllabus PDF {v}",
                    "SyllabusVersion",
                    v.id,
                )
                messages.success(request, f"Syllabus PDF '{v.version_label}' {'updated' if target_ver else 'uploaded'} successfully.")
                return redirect(f"/dashboard/syllabus/?course={v.course_id}&version={v.id}")
        elif action == "delete_version":
            v = get_object_or_404(SyllabusVersion, pk=parse_int_id(request.POST.get("version_id")))
            cid = v.course_id
            label = v.version_label
            try:
                v.delete()
                messages.info(request, f"Syllabus PDF '{label}' deleted.")
            except ProtectedError:
                messages.warning(request, f"Syllabus '{label}' has linked records and cannot be deleted.")
            return redirect(f"/dashboard/syllabus/?course={cid}")
        elif action == "set_version_status":
            v = get_object_or_404(SyllabusVersion, pk=parse_int_id(request.POST.get("version_id")))
            new_status = request.POST.get("status")
            if new_status in dict(SyllabusVersion.Status.choices):
                v.status = new_status
                v.last_updated_by = request.user
                if new_status == SyllabusVersion.Status.PUBLISHED:
                    v.published_at = timezone.now()
                v.save()
                messages.success(request, f"Syllabus PDF '{v.version_label}' marked as {v.get_status_display()}.")
            return redirect(f"/dashboard/syllabus/?course={v.course_id}&version={v.id}")

    courses = Course.objects.prefetch_related("syllabus_versions").order_by("title")
    selected_course = Course.objects.filter(pk=selected_course_id).first() if selected_course_id else courses.first()
    versions = selected_course.syllabus_versions.all() if selected_course else SyllabusVersion.objects.none()
    selected_version = (
        versions.filter(pk=selected_version_id).first()
        if selected_version_id
        else versions.first()
    )

    coverage_rows = []
    for c in courses:
        pub = c.latest_published_syllabus
        coverage_rows.append(
            {
                "course": c,
                "versions_count": c.syllabus_versions.count(),
                "published_version": pub,
                "has_pdf": bool(pub and pub.syllabus_pdf),
            }
        )

    return render(
        request,
        "admin_dashboard/syllabus.html",
        {
            "courses": courses,
            "selected_course": selected_course,
            "versions": versions,
            "selected_version": selected_version,
            "version_form": version_form,
            "editing_version": editing_version,
            "coverage_rows": coverage_rows,
        },
    )


@role_required(*OPS_ROLES)
@require_http_methods(["GET", "POST"])
def batches_view(request):
    edit_id = parse_int_id(request.GET.get("edit"))
    instance = get_object_or_404(Batch, pk=edit_id) if edit_id else None
    form = BatchForm(instance=instance)

    if request.method == "POST":
        action = request.POST.get("action", "save")
        if action == "toggle_archive":
            b = get_object_or_404(Batch, pk=parse_int_id(request.POST.get("batch_id")))
            b.is_archived = not b.is_archived
            b.is_active = not b.is_archived
            b.save()
            messages.success(request, f"Batch '{b.name}' status updated.")
            return redirect("dashboard:batches")

        target_id = parse_int_id(request.POST.get("instance_id"))
        target = get_object_or_404(Batch, pk=target_id) if target_id else None
        instance = target
        form = BatchForm(request.POST, instance=target)
        if form.is_valid():
            b = form.save()
            AuditLog.record(request, "BATCH_SAVED", f"Saved batch '{b.name}'", "Batch", b.id)
            messages.success(request, f"Batch '{b.name}' saved.")
            return redirect("dashboard:batches")

    batches = Batch.objects.select_related("course").prefetch_related("faculty").annotate(
        student_count=Count("enrolments", filter=Q(enrolments__status="active"))
    )
    return render(request, "admin_dashboard/batches.html", {"batches": batches, "form": form, "editing": instance})


@role_required(*OPS_ROLES)
@require_http_methods(["GET", "POST"])
def timetable_view(request):
    from datetime import date as dt_date

    edit_id = parse_int_id(request.GET.get("edit"))
    instance = get_object_or_404(ClassSession, pk=edit_id) if edit_id else None
    form = ClassSessionForm(instance=instance)

    if request.method == "POST":
        action = request.POST.get("action", "save")
        if action == "update_status":
            s = get_object_or_404(ClassSession, pk=parse_int_id(request.POST.get("session_id")))
            new_status = request.POST.get("status")
            if new_status in dict(ClassSession.Status.choices):
                s.status = new_status
                s.save(update_fields=["status", "updated_at"])
                messages.success(request, "Class session status updated.")
            return redirect("dashboard:timetable")
        if action == "delete":
            s = get_object_or_404(ClassSession, pk=parse_int_id(request.POST.get("session_id")))
            s.delete()
            messages.info(request, "Class session deleted.")
            return redirect("dashboard:timetable")

        target_id = parse_int_id(request.POST.get("instance_id"))
        target = get_object_or_404(ClassSession, pk=target_id) if target_id else None
        instance = target
        form = ClassSessionForm(request.POST, instance=target)
        if form.is_valid():
            s = form.save()
            messages.success(request, f"Class session scheduled for {s.session_date}.")
            return redirect("dashboard:timetable")

    batch_filter = (request.GET.get("batch") or "").strip()
    batch_filter_id = parse_int_id(batch_filter)
    raw_date_filter = (request.GET.get("date") or "").strip()
    date_filter = ""
    sessions_qs = ClassSession.objects.select_related("batch", "batch__course", "subject", "faculty")
    if batch_filter_id:
        sessions_qs = sessions_qs.filter(batch_id=batch_filter_id)
    if raw_date_filter:
        try:
            dt_date.fromisoformat(raw_date_filter)
            date_filter = raw_date_filter
            sessions_qs = sessions_qs.filter(session_date=date_filter)
        except ValueError:
            date_filter = ""
    paginator = Paginator(sessions_qs.order_by("-session_date", "start_time"), 15)

    return render(
        request,
        "admin_dashboard/timetable.html",
        {
            "page_obj": paginator.get_page(request.GET.get("page")),
            "batches": Batch.objects.filter(is_archived=False),
            "form": form,
            "editing": instance,
            "selected_batch": batch_filter,
            "selected_date": date_filter,
            "status_choices": ClassSession.Status.choices,
        },
    )


@role_required(*OPS_ROLES)
@require_http_methods(["GET", "POST"])
def attendance_manage_view(request):
    from datetime import date as dt_date

    from students.models import Enrolment

    batches = list(Batch.objects.filter(is_archived=False).select_related("course").order_by("name"))
    raw_batch_id = parse_int_id(request.POST.get("batch_id") or request.GET.get("batch"))
    selected_batch = None
    if raw_batch_id:
        selected_batch = get_object_or_404(Batch.objects.select_related("course"), pk=raw_batch_id)
    elif batches:
        selected_batch = batches[0]

    raw_date = (request.POST.get("attendance_date") or request.GET.get("date") or "").strip()
    try:
        selected_date = dt_date.fromisoformat(raw_date) if raw_date else timezone.localdate()
    except ValueError:
        selected_date = timezone.localdate()

    if request.method == "POST":
        if not selected_batch:
            messages.error(request, "Please create or select an active batch before marking attendance.")
            return redirect("dashboard:attendance")
        session_id = parse_int_id(request.POST.get("session_id"))
        session_obj = get_object_or_404(ClassSession, pk=session_id, batch=selected_batch) if session_id else None
        count = save_batch_attendance(
            batch=selected_batch,
            attendance_date=selected_date,
            post_data=request.POST,
            marked_by=request.user,
            session=session_obj,
        )
        AuditLog.record(
            request,
            "ATTENDANCE_MARKED",
            f"Marked attendance for {count} student(s) in {selected_batch.code} on {selected_date}",
            "Batch",
            selected_batch.id,
        )
        messages.success(request, f"Saved attendance for {count} student(s) in {selected_batch.name} ({selected_date.strftime('%d %b %Y')}).")
        return redirect(f"{request.path}?batch={selected_batch.id}&date={selected_date.isoformat()}")

    student_rows = []
    batch_sessions = []
    if selected_batch:
        enrolments = (
            Enrolment.objects.filter(batch=selected_batch, status=Enrolment.Status.ACTIVE, student__is_active=True)
            .select_related("student", "student__user")
            .order_by("student__full_name")
        )
        existing_map = {
            a.student_id: a
            for a in StudentAttendance.objects.filter(batch=selected_batch, attendance_date=selected_date)
        }
        for enr in enrolments:
            rec = existing_map.get(enr.student_id)
            student_rows.append(
                {
                    "student": enr.student,
                    "status": rec.status if rec else StudentAttendance.Status.PRESENT,
                    "remarks": rec.remarks if rec else "",
                    "is_marked": rec is not None,
                }
            )
        batch_sessions = list(ClassSession.objects.filter(batch=selected_batch, session_date=selected_date).order_by("start_time"))

    q = (request.GET.get("q") or "").strip()
    status_filter = request.GET.get("status") or ""
    history_qs = StudentAttendance.objects.select_related("batch", "batch__course", "student", "session", "marked_by")
    if selected_batch and request.GET.get("batch"):
        history_qs = history_qs.filter(batch=selected_batch)
    if q:
        history_qs = history_qs.filter(Q(student__full_name__icontains=q) | Q(student__student_code__icontains=q) | Q(batch__name__icontains=q))
    if status_filter:
        history_qs = history_qs.filter(status=status_filter)

    date_records = StudentAttendance.objects.filter(attendance_date=selected_date)
    if selected_batch:
        date_records = date_records.filter(batch=selected_batch)

    paginator = Paginator(history_qs, 20)
    return render(
        request,
        "admin_dashboard/attendance.html",
        {
            "batches": batches,
            "selected_batch": selected_batch,
            "selected_date": selected_date,
            "student_rows": student_rows,
            "batch_sessions": batch_sessions,
            "status_choices": StudentAttendance.Status.choices,
            "page_obj": paginator.get_page(request.GET.get("page")),
            "q": q,
            "selected_status": status_filter,
            "date_present": date_records.filter(status=StudentAttendance.Status.PRESENT).count(),
            "date_absent": date_records.filter(status=StudentAttendance.Status.ABSENT).count(),
            "date_late": date_records.filter(status=StudentAttendance.Status.LATE).count(),
        },
    )


@role_required(*CONTENT_ROLES)
@require_http_methods(["GET", "POST"])
def faculty_manage_view(request):
    edit_id = parse_int_id(request.GET.get("edit"))
    instance = get_object_or_404(FacultyProfile, pk=edit_id) if edit_id else None
    form = FacultyForm(instance=instance)

    if request.method == "POST":
        action = request.POST.get("action", "save")
        if action == "delete":
            f = get_object_or_404(FacultyProfile, pk=parse_int_id(request.POST.get("faculty_id")))
            linked_u = f.user
            try:
                f.delete()
                if linked_u and linked_u.role == User.Role.FACULTY:
                    linked_u.is_active = False
                    linked_u.save(update_fields=["is_active", "updated_at"])
                messages.info(request, "Faculty profile deleted.")
            except ProtectedError:
                messages.warning(request, f"Faculty '{f.name}' has linked records and cannot be deleted.")
            return redirect("dashboard:faculty")
        target_id = parse_int_id(request.POST.get("instance_id"))
        target = get_object_or_404(FacultyProfile, pk=target_id) if target_id else None
        instance = target
        form = FacultyForm(request.POST, request.FILES, instance=target)
        if form.is_valid():
            f = form.save(commit=False)
            f.access_option = FacultyProfile.AccessOption.STAFF_FACULTY
            target_role = User.Role.FACULTY

            account_email = (form.cleaned_data.get("account_email") or "").strip().lower()
            account_password = form.cleaned_data.get("account_password") or ""

            linked_user = f.user
            existing_by_email = User.objects.filter(email__iexact=account_email).first()
            if existing_by_email and existing_by_email != linked_user and existing_by_email.role != User.Role.FACULTY:
                form.add_error(
                    "account_email",
                    f"This email belongs to a {existing_by_email.get_role_display()} account and cannot be linked or modified via Faculty Management.",
                )
                faculty_list = FacultyProfile.objects.select_related("user").prefetch_related("courses").all()
                return render(request, "admin_dashboard/faculty.html", {"faculty_list": faculty_list, "form": form, "editing": instance})
            if existing_by_email and hasattr(existing_by_email, "faculty_profile") and existing_by_email.faculty_profile != f:
                form.add_error("account_email", "This user is already linked to another faculty profile.")
                faculty_list = FacultyProfile.objects.select_related("user").prefetch_related("courses").all()
                return render(request, "admin_dashboard/faculty.html", {"faculty_list": faculty_list, "form": form, "editing": instance})

            if linked_user and (not existing_by_email or existing_by_email == linked_user):
                if linked_user.role != User.Role.FACULTY and not request.user.is_admin_staff:
                    form.add_error("account_email", "Only Administrators can modify credentials for non-faculty staff accounts.")
                    faculty_list = FacultyProfile.objects.select_related("user").prefetch_related("courses").all()
                    return render(request, "admin_dashboard/faculty.html", {"faculty_list": faculty_list, "form": form, "editing": instance})
                linked_user.email = account_email
                linked_user.full_name = f.name
                if not linked_user.is_super_admin and not linked_user.is_admin_staff:
                    linked_user.role = target_role
                if account_password:
                    linked_user.set_password(account_password)
                linked_user.save()
            elif existing_by_email:
                existing_by_email.role = target_role
                if account_password:
                    existing_by_email.set_password(account_password)
                existing_by_email.save()
                f.user = existing_by_email
            else:
                f.user = User.objects.create_user(
                    email=account_email,
                    password=account_password,
                    full_name=f.name,
                    role=target_role,
                    institution=getattr(request.user, "administered_institution", None) or request.user.institution,
                )

            f.save()
            form.save_m2m()
            AuditLog.record(
                request,
                "FACULTY_SAVED",
                f"Saved faculty '{f.name}' ({f.user.email})",
                "FacultyProfile",
                f.id,
            )
            messages.success(request, f"Faculty profile '{f.name}' saved (Login Email: {f.user.email}).")
            return redirect("dashboard:faculty")

    faculty_list = FacultyProfile.objects.select_related("user").prefetch_related("courses").all()
    return render(request, "admin_dashboard/faculty.html", {"faculty_list": faculty_list, "form": form, "editing": instance})


@role_required(*CONTENT_ROLES)
@require_http_methods(["GET", "POST"])
def materials_manage_view(request):
    edit_id = parse_int_id(request.GET.get("edit"))
    instance = get_object_or_404(Material, pk=edit_id) if edit_id else None
    form = MaterialForm(instance=instance)

    if request.method == "POST":
        action = request.POST.get("action", "save")
        if action == "delete":
            m = get_object_or_404(Material, pk=parse_int_id(request.POST.get("material_id")))
            m.delete()
            messages.info(request, "Study material removed.")
            return redirect("dashboard:materials")
        target_id = parse_int_id(request.POST.get("instance_id"))
        target = get_object_or_404(Material, pk=target_id) if target_id else None
        instance = target
        form = MaterialForm(request.POST, request.FILES, instance=target)
        if form.is_valid():
            m = form.save(commit=False)
            if not m.uploaded_by:
                m.uploaded_by = request.user
            m.save()
            messages.success(request, f"Study material '{m.title}' saved.")
            return redirect("dashboard:materials")

    materials_list = Material.objects.select_related("course", "subject", "category").all()
    return render(request, "admin_dashboard/materials.html", {"materials_list": materials_list, "form": form, "editing": instance})


@role_required(*CONTENT_ROLES)
@require_http_methods(["GET", "POST"])
def notices_manage_view(request):
    edit_notice_id = parse_int_id(request.GET.get("edit_notice"))
    edit_ca_id = parse_int_id(request.GET.get("edit_ca"))
    editing_notice = get_object_or_404(Notice, pk=edit_notice_id) if edit_notice_id else None
    editing_ca = get_object_or_404(CurrentAffairsArticle, pk=edit_ca_id) if edit_ca_id else None
    notice_form = NoticeForm(instance=editing_notice)
    ca_form = CurrentAffairsForm(instance=editing_ca)

    if request.method == "POST":
        action = request.POST.get("action")
        if action == "save_notice":
            nid = parse_int_id(request.POST.get("notice_id"))
            target = get_object_or_404(Notice, pk=nid) if nid else None
            editing_notice = target
            notice_form = NoticeForm(request.POST, instance=target)
            if notice_form.is_valid():
                n = notice_form.save(commit=False)
                if not n.created_by:
                    n.created_by = request.user
                n.save()
                messages.success(request, f"Notice '{n.title}' saved.")
                return redirect("dashboard:notices")
        elif action == "delete_notice":
            get_object_or_404(Notice, pk=parse_int_id(request.POST.get("notice_id"))).delete()
            messages.info(request, "Notice deleted.")
            return redirect("dashboard:notices")
        elif action == "save_ca":
            ca_id = parse_int_id(request.POST.get("ca_id"))
            target_ca = get_object_or_404(CurrentAffairsArticle, pk=ca_id) if ca_id else None
            editing_ca = target_ca
            ca_form = CurrentAffairsForm(request.POST, request.FILES, instance=target_ca)
            if ca_form.is_valid():
                ca = ca_form.save(commit=False)
                if not ca.created_by:
                    ca.created_by = request.user
                ca.save()
                messages.success(request, f"Current affairs article '{ca.title}' {'updated' if target_ca else 'published'}.")
                return redirect("dashboard:notices")
        elif action == "delete_ca":
            get_object_or_404(CurrentAffairsArticle, pk=parse_int_id(request.POST.get("ca_id"))).delete()
            messages.info(request, "Current affairs article deleted.")
            return redirect("dashboard:notices")

    notices = Notice.objects.select_related("category").all()
    articles = CurrentAffairsArticle.objects.all()[:20]
    return render(
        request,
        "admin_dashboard/notices.html",
        {
            "notices": notices,
            "articles": articles,
            "notice_form": notice_form,
            "ca_form": ca_form,
            "editing_notice": editing_notice,
            "editing_ca": editing_ca,
        },
    )
