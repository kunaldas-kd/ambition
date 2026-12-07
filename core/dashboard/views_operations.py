"""Admin Dashboard views for Students, Enrolments, Enquiries, Mock Tests, Results, and Payments."""
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Count, ProtectedError, Q, Sum
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.crypto import get_random_string
from django.views.decorators.http import require_http_methods

from academics.models import Batch
from accounts.models import User
from admissions.models import Enquiry
from assessments.models import MockTest, Question, TestAttempt
from core.models import AuditLog, SiteSetting
from core.permissions import role_required
from core.validators import parse_int_id
from courses.models import Course
from marketing.models import CommunicationConsent
from notifications.models import NotificationLog, NotificationPreference
from payments.models import MonthlyFeeSchedule, PaymentRecord
from payments.razorpay_service import get_razorpay_config
from payments.services import (
    auto_generate_monthly_bills_as_of,
    clear_single_generated_due,
    generate_monthly_dues,
    get_enabled_payment_methods,
    is_payment_method_enabled,
    record_multi_month_payment,
    settle_pending_monthly_dues,
)
from results.models import Alumni, PublishedResult
from students.models import Enrolment, StudentProfile

from .forms import (
    AdminEnquiryEditForm,
    AdminStudentCreateForm,
    AdminStudentEditForm,
    AlumniForm,
    EnrolmentForm,
    GenerateMonthlyDueForm,
    MockTestForm,
    MonthlyPaymentForm,
    PaymentRecordForm,
    PublishedResultForm,
    QuestionForm,
)

OPS_ROLES = (User.Role.SUPER_ADMIN, User.Role.ADMIN)
CONTENT_OR_OPS = (User.Role.SUPER_ADMIN, User.Role.ADMIN, User.Role.CONTENT_MANAGER)


def _sync_student_course_and_batch(student: StudentProfile, course: Course | None, batch: Batch | None):
    """Create or update an active Enrolment so student batch assignment stays synced with StudentProfile."""
    target_course = course or (batch.course if batch else None)
    if not target_course:
        return None
    enr, created = Enrolment.objects.get_or_create(
        student=student,
        course=target_course,
        defaults={"batch": batch, "status": Enrolment.Status.ACTIVE},
    )
    if not created:
        enr.batch = batch
        enr.status = Enrolment.Status.ACTIVE
        enr.save(update_fields=["batch", "status", "updated_at"])
    return enr


def _record_admission_fee(
    *,
    student: StudentProfile,
    course: Course | None,
    enrolment: Enrolment | None,
    amount,
    method: str,
    reference: str,
    recorded_by,
):
    """Collect the one-time Admission Fee immediately when a student is added."""
    from decimal import Decimal

    if not amount or Decimal(amount) <= Decimal("0.00"):
        return None
    amt = Decimal(amount)
    return PaymentRecord.objects.create(
        student=student,
        enrolment=enrolment,
        course=course,
        payment_plan=PaymentRecord.PaymentPlan.ADMISSION_FEE,
        coverage_label="One-Time Admission Fee (Collected at Admission)",
        total_fee=amt,
        amount_paid=amt,
        payment_date=timezone.localdate(),
        payment_method=method or PaymentRecord.Method.CASH,
        payment_reference=reference or "",
        status=PaymentRecord.Status.PAID,
        notes="Collected at student admission.",
        recorded_by=recorded_by,
    )


@role_required(*OPS_ROLES)
@require_http_methods(["GET", "POST"])
def students_manage_view(request):
    edit_id = parse_int_id(request.GET.get("edit"))
    editing_student = get_object_or_404(StudentProfile.objects.select_related("user"), pk=edit_id) if edit_id else None
    if editing_student:
        latest_enr = (
            editing_student.enrolments.filter(status=Enrolment.Status.ACTIVE).select_related("course", "batch").first()
            or editing_student.enrolments.select_related("course", "batch").first()
        )
        form = AdminStudentEditForm(
            student_instance=editing_student,
            initial={
                "full_name": editing_student.full_name,
                "email": editing_student.user.email,
                "mobile": editing_student.mobile,
                "course_interest": editing_student.course_interest_id or (latest_enr.course_id if latest_enr else None),
                "batch": latest_enr.batch_id if latest_enr else None,
                "education_info": editing_student.education_info,
                "address": editing_student.address,
                "is_active": editing_student.is_active,
            },
        )
    else:
        site = SiteSetting.get_solo()
        create_initial = {}
        if site.default_admission_fee and site.default_admission_fee > 0:
            create_initial["admission_fee"] = site.default_admission_fee
        form = AdminStudentCreateForm(initial=create_initial)

    if request.method == "POST":
        action = request.POST.get("action")
        if action == "edit_student":
            editing_student = get_object_or_404(StudentProfile.objects.select_related("user"), pk=parse_int_id(request.POST.get("student_id")))
            form = AdminStudentEditForm(request.POST, student_instance=editing_student)
            if form.is_valid():
                with transaction.atomic():
                    u = editing_student.user
                    u.full_name = form.cleaned_data["full_name"]
                    u.email = form.cleaned_data["email"]
                    u.mobile_number = form.cleaned_data["mobile"]
                    u.is_active = form.cleaned_data["is_active"]
                    if form.cleaned_data.get("new_password"):
                        u.set_password(form.cleaned_data["new_password"])
                    u.save()

                    selected_course = form.cleaned_data.get("course_interest")
                    selected_batch = form.cleaned_data.get("batch")
                    editing_student.full_name = form.cleaned_data["full_name"]
                    editing_student.mobile = form.cleaned_data["mobile"]
                    editing_student.course_interest = selected_course
                    editing_student.education_info = form.cleaned_data.get("education_info", "")
                    editing_student.address = form.cleaned_data.get("address", "")
                    editing_student.is_active = form.cleaned_data["is_active"]
                    editing_student.save()
                    enr = _sync_student_course_and_batch(editing_student, selected_course, selected_batch)
                    adm_amt = form.cleaned_data.get("admission_fee")
                    adm_pr = None
                    if adm_amt and adm_amt > 0:
                        adm_pr = _record_admission_fee(
                            student=editing_student,
                            course=selected_course,
                            enrolment=enr,
                            amount=adm_amt,
                            method=form.cleaned_data.get("admission_fee_method") or PaymentRecord.Method.CASH,
                            reference=form.cleaned_data.get("admission_fee_reference") or "",
                            recorded_by=request.user,
                        )
                    AuditLog.record(request, "STUDENT_UPDATED", f"Admin updated student {editing_student.student_code}", "StudentProfile", editing_student.id)
                extra_msg = f" Admission Fee {adm_pr.receipt_number} recorded." if adm_pr else ""
                messages.success(request, f"Student '{editing_student.full_name}' updated.{extra_msg}")
                return redirect("dashboard:students")
        elif action == "assign_batch":
            student = get_object_or_404(StudentProfile, pk=parse_int_id(request.POST.get("student_id")))
            batch_id_val = parse_int_id(request.POST.get("batch_id"))
            batch_obj = get_object_or_404(Batch.objects.select_related("course"), pk=batch_id_val) if batch_id_val else None
            enr_id_val = parse_int_id(request.POST.get("enrolment_id"))
            if enr_id_val:
                enr = get_object_or_404(Enrolment, pk=enr_id_val, student=student)
                if batch_obj and batch_obj.course_id != enr.course_id:
                    messages.error(request, f"Batch '{batch_obj.name}' belongs to '{batch_obj.course.title}', not '{enr.course.title}'.")
                else:
                    enr.batch = batch_obj
                    enr.save(update_fields=["batch", "updated_at"])
                    AuditLog.record(request, "STUDENT_BATCH_ASSIGNED", f"Assigned batch {batch_obj} to {student.student_code}", "Enrolment", enr.id)
                    messages.success(request, f"Updated batch for {student.full_name}.")
            elif batch_obj:
                _sync_student_course_and_batch(student, batch_obj.course, batch_obj)
                if not student.course_interest_id:
                    student.course_interest = batch_obj.course
                    student.save(update_fields=["course_interest", "updated_at"])
                AuditLog.record(request, "STUDENT_BATCH_ASSIGNED", f"Enrolled & assigned batch {batch_obj} to {student.student_code}", "StudentProfile", student.id)
                messages.success(request, f"Assigned '{batch_obj.name}' to {student.full_name}.")
            return redirect("dashboard:students")
        elif action == "create_student":
            form = AdminStudentCreateForm(request.POST)
            if form.is_valid():
                with transaction.atomic():
                    pw = form.cleaned_data["password"] or get_random_string(16)
                    user = User.objects.create_user(
                        email=form.cleaned_data["email"],
                        password=pw,
                        full_name=form.cleaned_data["full_name"],
                        mobile_number=form.cleaned_data["mobile"],
                        role=User.Role.STUDENT,
                    )
                    selected_course = form.cleaned_data.get("course_interest")
                    selected_batch = form.cleaned_data.get("batch")
                    student = StudentProfile.objects.create(
                        user=user,
                        full_name=form.cleaned_data["full_name"],
                        mobile=form.cleaned_data["mobile"],
                        course_interest=selected_course,
                        education_info=form.cleaned_data.get("education_info", ""),
                        privacy_acknowledged_at=timezone.now(),
                    )
                    NotificationPreference.objects.create(user=user, whatsapp_number=student.mobile)
                    enr = _sync_student_course_and_batch(student, selected_course, selected_batch)
                    adm_pr = _record_admission_fee(
                        student=student,
                        course=selected_course,
                        enrolment=enr,
                        amount=form.cleaned_data.get("admission_fee"),
                        method=form.cleaned_data.get("admission_fee_method") or PaymentRecord.Method.CASH,
                        reference=form.cleaned_data.get("admission_fee_reference") or "",
                        recorded_by=request.user,
                    )
                    AuditLog.record(request, "STUDENT_CREATED", f"Admin created student {student.student_code}", "StudentProfile", student.id)
                if adm_pr:
                    messages.success(
                        request,
                        f"Student '{student.full_name}' created ({student.student_code}). "
                        f"One-Time Admission Fee receipt {adm_pr.receipt_number} (INR {adm_pr.amount_paid}) recorded.",
                    )
                else:
                    messages.success(request, f"Student '{student.full_name}' created ({student.student_code}).")
                return redirect("dashboard:students")
        elif action == "toggle_active":
            student = get_object_or_404(StudentProfile, pk=parse_int_id(request.POST.get("student_id")))
            student.is_active = not student.is_active
            student.save(update_fields=["is_active", "updated_at"])
            student.user.is_active = student.is_active
            student.user.save(update_fields=["is_active", "updated_at"])
            AuditLog.record(request, "STUDENT_TOGGLE_ACTIVE", f"Toggled active={student.is_active} for {student.student_code}", "StudentProfile", student.id)
            messages.success(request, f"Updated account status for {student.full_name}.")
            return redirect("dashboard:students")
        elif action == "delete_student":
            student = get_object_or_404(StudentProfile.objects.select_related("user"), pk=parse_int_id(request.POST.get("student_id")))
            if student.is_active:
                messages.error(request, f"Deactivate '{student.full_name}' first before deleting the student record.")
                return redirect("dashboard:students")
            stu_id = student.id
            stu_code = student.student_code
            stu_name = student.full_name
            stu_user = student.user
            stu_email = stu_user.email if stu_user else ""
            with transaction.atomic():
                # Clear PROTECT-linked payments first so deleting the deactivated student succeeds cleanly
                PaymentRecord.objects.filter(student=student).delete()
                student.delete()
                if stu_user and stu_user.role == User.Role.STUDENT:
                    stu_user.delete()
                AuditLog.record(
                    request,
                    "STUDENT_DELETED",
                    f"Deleted deactivated student {stu_code} ({stu_name}, {stu_email}).",
                    "StudentProfile",
                    stu_id,
                )
            messages.info(request, f"Deactivated student '{stu_name}' ({stu_code}) has been deleted permanently.")
            return redirect("dashboard:students")

    q = (request.GET.get("q") or "").strip()
    course_id = (request.GET.get("course") or "").strip()
    course_id_int = parse_int_id(course_id)
    batch_id = (request.GET.get("batch") or "").strip()
    batch_id_int = parse_int_id(batch_id)
    alumni_filter = (request.GET.get("type") or "current").strip().lower()
    if alumni_filter not in {"current", "alumni", "all"}:
        alumni_filter = "current"

    qs = StudentProfile.objects.select_related("user", "course_interest").prefetch_related("enrolments__course", "enrolments__batch")
    if alumni_filter == "current":
        qs = qs.filter(is_alumni=False)
    elif alumni_filter == "alumni":
        qs = qs.filter(is_alumni=True)
    if q:
        qs = qs.filter(Q(full_name__icontains=q) | Q(mobile__icontains=q) | Q(student_code__icontains=q) | Q(user__email__icontains=q))
    if course_id_int:
        qs = qs.filter(Q(enrolments__course_id=course_id_int) | Q(course_interest_id=course_id_int)).distinct()
    if batch_id == "unassigned":
        qs = qs.filter(Q(enrolments__isnull=True) | Q(enrolments__batch__isnull=True)).distinct()
    elif batch_id_int:
        qs = qs.filter(enrolments__batch_id=batch_id_int).distinct()

    batches_qs = Batch.objects.filter(is_archived=False).select_related("course")
    if course_id_int:
        filter_batches = batches_qs.filter(course_id=course_id_int)
    else:
        filter_batches = batches_qs

    paginator = Paginator(qs, 15)
    return render(
        request,
        "admin_dashboard/students.html",
        {
            "page_obj": paginator.get_page(request.GET.get("page")),
            "form": form,
            "editing": editing_student,
            "courses": Course.objects.filter(is_active=True),
            "batches": filter_batches,
            "all_batches": batches_qs,
            "q": q,
            "selected_course": course_id,
            "selected_batch": batch_id,
            "alumni_filter": alumni_filter,
            "current_count": StudentProfile.objects.filter(is_alumni=False).count(),
            "alumni_count": StudentProfile.objects.filter(is_alumni=True).count(),
        },
    )


@role_required(*OPS_ROLES)
@require_http_methods(["GET", "POST"])
def enrolments_manage_view(request):
    edit_id = parse_int_id(request.GET.get("edit"))
    editing = get_object_or_404(Enrolment, pk=edit_id) if edit_id else None
    form = EnrolmentForm(instance=editing)

    if request.method == "POST":
        action = request.POST.get("action", "create")
        if action == "update_enrolment":
            enr = get_object_or_404(Enrolment.objects.select_related("course"), pk=parse_int_id(request.POST.get("enrolment_id")))
            batch_id_val = parse_int_id(request.POST.get("batch_id"))
            if batch_id_val:
                batch_obj = get_object_or_404(Batch.objects.select_related("course"), pk=batch_id_val)
                if batch_obj.course_id != enr.course_id:
                    messages.error(request, f"Batch '{batch_obj.name}' belongs to '{batch_obj.course.title}', not '{enr.course.title}'.")
                    return redirect("dashboard:enrolments")
                enr.batch = batch_obj
            else:
                enr.batch = None
            new_status = request.POST.get("status")
            if new_status in dict(Enrolment.Status.choices):
                enr.status = new_status
            enr.save()
            messages.success(request, "Enrolment updated.")
            return redirect("dashboard:enrolments")
        if action == "delete_enrolment":
            try:
                get_object_or_404(Enrolment, pk=parse_int_id(request.POST.get("enrolment_id"))).delete()
                messages.info(request, "Enrolment deleted.")
            except ProtectedError:
                messages.warning(request, "This enrolment has linked records and cannot be deleted.")
            return redirect("dashboard:enrolments")
        target_id = parse_int_id(request.POST.get("instance_id"))
        target = get_object_or_404(Enrolment, pk=target_id) if target_id else None
        editing = target
        form = EnrolmentForm(request.POST, instance=target)
        if form.is_valid():
            enr = form.save()
            AuditLog.record(
                request,
                "ENROLMENT_UPDATED" if target else "ENROLMENT_CREATED",
                f"{'Updated' if target else 'Enrolled'} {enr.student.full_name} in {enr.course.title}",
                "Enrolment",
                enr.id,
            )
            messages.success(request, "Enrolment updated successfully." if target else "Student enrolled successfully.")
            return redirect("dashboard:enrolments")

    enrolments = Enrolment.objects.select_related("student", "course", "batch").all()
    return render(
        request,
        "admin_dashboard/enrolments.html",
        {
            "enrolments": enrolments,
            "form": form,
            "editing": editing,
            "batches": Batch.objects.filter(is_archived=False),
            "status_choices": Enrolment.Status.choices,
        },
    )


@role_required(*OPS_ROLES)
@require_http_methods(["GET", "POST"])
def enquiries_manage_view(request):
    edit_id = parse_int_id(request.GET.get("edit"))
    editing_enquiry = get_object_or_404(Enquiry, pk=edit_id) if edit_id else None
    edit_form = AdminEnquiryEditForm(instance=editing_enquiry) if editing_enquiry else None

    if request.method == "POST":
        enquiry = get_object_or_404(Enquiry, pk=parse_int_id(request.POST.get("enquiry_id")))
        action = request.POST.get("action")
        if action == "save_enquiry":
            editing_enquiry = enquiry
            edit_form = AdminEnquiryEditForm(request.POST, instance=enquiry)
            if edit_form.is_valid():
                enq = edit_form.save()
                AuditLog.record(request, "ENQUIRY_EDITED", f"Edited enquiry #{enq.id} ({enq.student_name})", "Enquiry", enq.id)
                messages.success(request, f"Enquiry for {enq.student_name} updated.")
                return redirect("dashboard:enquiries")
        elif action == "delete":
            name = enquiry.student_name
            enquiry.delete()
            messages.info(request, f"Enquiry for {name} deleted.")
            return redirect("dashboard:enquiries")
        elif action == "update":
            new_status = request.POST.get("status")
            if new_status in dict(Enquiry.Status.choices):
                enquiry.status = new_status
            enquiry.internal_notes = (request.POST.get("internal_notes") or "").strip()
            assigned_id = parse_int_id(request.POST.get("assigned_to"))
            if assigned_id:
                staff_user = User.objects.filter(
                    pk=assigned_id,
                    role__in=[User.Role.SUPER_ADMIN, User.Role.ADMIN],
                ).first()
                enquiry.assigned_to = staff_user
            else:
                enquiry.assigned_to = None
            enquiry.save()
            AuditLog.record(request, "ENQUIRY_UPDATED", f"Updated enquiry #{enquiry.id} -> {enquiry.status}", "Enquiry", enquiry.id)
            messages.success(request, f"Enquiry for {enquiry.student_name} updated.")
        elif action == "convert_to_student":
            if enquiry.converted_student:
                messages.info(request, "This enquiry is already linked to a student profile.")
            else:
                course_id = parse_int_id(request.POST.get("convert_course_id")) or (enquiry.preferred_course_id if enquiry.preferred_course_id else None)
                batch_id = parse_int_id(request.POST.get("convert_batch_id"))
                course_obj = Course.objects.filter(pk=course_id).first() if course_id else None
                batch_obj = Batch.objects.select_related("course").filter(pk=batch_id).first() if batch_id else None
                if batch_obj and not course_obj:
                    course_obj = batch_obj.course
                if course_obj and batch_obj and batch_obj.course_id != course_obj.id:
                    messages.error(request, f"Selected batch belongs to '{batch_obj.course.title}', not '{course_obj.title}'.")
                    return redirect("dashboard:enquiries")

                raw_adm_fee = (request.POST.get("admission_fee") or "").strip()
                adm_fee_amt = None
                if raw_adm_fee:
                    from decimal import Decimal, InvalidOperation
                    try:
                        adm_fee_amt = Decimal(raw_adm_fee)
                        if adm_fee_amt < 0:
                            raise ValueError("Admission fee cannot be negative.")
                    except (InvalidOperation, ValueError):
                        messages.error(request, "Enter a valid non-negative Admission Fee amount.")
                        return redirect("dashboard:enquiries")

                with transaction.atomic():
                    email = enquiry.email.strip().lower() if enquiry.email else f"student.{enquiry.mobile_number}@ambition.local"
                    user = User.objects.filter(email__iexact=email).first()
                    if user and user.role != User.Role.STUDENT:
                        messages.error(request, f"Email '{email}' belongs to a {user.get_role_display()} account and cannot be converted to a Student.")
                        return redirect("dashboard:enquiries")
                    if not user:
                        user = User.objects.create_user(
                            email=email,
                            password=get_random_string(16),
                            full_name=enquiry.student_name,
                            mobile_number=enquiry.mobile_number,
                            role=User.Role.STUDENT,
                        )
                    student, _ = StudentProfile.objects.get_or_create(
                        user=user,
                        defaults={
                            "full_name": enquiry.student_name,
                            "mobile": enquiry.mobile_number,
                            "course_interest": course_obj or enquiry.preferred_course,
                            "privacy_acknowledged_at": enquiry.consent_at or timezone.now(),
                        },
                    )
                    NotificationPreference.for_user(user)
                    enr = None
                    if course_obj:
                        enr, created_enr = Enrolment.objects.get_or_create(
                            student=student,
                            course=course_obj,
                            defaults={"batch": batch_obj, "status": Enrolment.Status.ACTIVE},
                        )
                        if not created_enr:
                            updates = []
                            if batch_obj and enr.batch_id != batch_obj.id:
                                enr.batch = batch_obj
                                updates.append("batch")
                            if enr.status != Enrolment.Status.ACTIVE:
                                enr.status = Enrolment.Status.ACTIVE
                                updates.append("status")
                            if updates:
                                updates.append("updated_at")
                                enr.save(update_fields=updates)
                    adm_pr = _record_admission_fee(
                        student=student,
                        course=course_obj,
                        enrolment=enr,
                        amount=adm_fee_amt,
                        method=request.POST.get("admission_fee_method") or PaymentRecord.Method.CASH,
                        reference=(request.POST.get("admission_fee_reference") or "").strip(),
                        recorded_by=request.user,
                    )
                    enquiry.converted_student = student
                    enquiry.status = Enquiry.Status.ADMITTED
                    enquiry.save()
                    if not CommunicationConsent.objects.filter(user=user).exists():
                        CommunicationConsent.objects.filter(enquiry=enquiry, user__isnull=True).update(user=user)
                    else:
                        # Avoid creating duplicate consent rows for the same user; keep enquiry attached cleanly
                        existing_user_consent = CommunicationConsent.objects.filter(user=user).first()
                        enq_consents = CommunicationConsent.objects.filter(enquiry=enquiry, user__isnull=True)
                        if existing_user_consent and enq_consents.exists():
                            if enq_consents.filter(opted_out=True).exists():
                                existing_user_consent.opted_out = True
                                existing_user_consent.allow_email = False
                                existing_user_consent.allow_whatsapp = False
                                existing_user_consent.allow_sms = False
                                existing_user_consent.save()
                            enq_consents.delete()
                    AuditLog.record(request, "ENQUIRY_CONVERTED", f"Converted enquiry #{enquiry.id} to student {student.student_code}", "Enquiry", enquiry.id)
                    extra_adm = f" Admission Fee {adm_pr.receipt_number} (INR {adm_pr.amount_paid}) recorded." if adm_pr else ""
                    messages.success(request, f"Converted enquiry to student '{student.full_name}' ({student.student_code}).{extra_adm}")
        if action != "save_enquiry":
            return redirect("dashboard:enquiries")

    q = (request.GET.get("q") or "").strip()
    status_filter = request.GET.get("status") or ""
    course_filter = (request.GET.get("course") or "").strip()
    course_filter_id = parse_int_id(course_filter)

    qs = Enquiry.objects.select_related("preferred_course", "assigned_to", "converted_student")
    if q:
        qs = qs.filter(Q(student_name__icontains=q) | Q(mobile_number__icontains=q) | Q(interested_exam__icontains=q))
    if status_filter:
        qs = qs.filter(status=status_filter)
    if course_filter_id:
        qs = qs.filter(preferred_course_id=course_filter_id)

    counts = {
        "total": Enquiry.objects.count(),
        "new": Enquiry.objects.filter(status=Enquiry.Status.NEW).count(),
        "contacted": Enquiry.objects.filter(status=Enquiry.Status.CONTACTED).count(),
        "interested": Enquiry.objects.filter(status=Enquiry.Status.INTERESTED).count(),
        "admitted": Enquiry.objects.filter(status=Enquiry.Status.ADMITTED).count(),
        "closed": Enquiry.objects.filter(status=Enquiry.Status.CLOSED).count(),
    }
    paginator = Paginator(qs, 15)
    return render(
        request,
        "admin_dashboard/enquiries.html",
        {
            "page_obj": paginator.get_page(request.GET.get("page")),
            "counts": counts,
            "courses": Course.objects.filter(is_active=True),
            "batches": Batch.objects.filter(is_archived=False),
            "staff_users": User.objects.filter(role__in=[User.Role.SUPER_ADMIN, User.Role.ADMIN]),
            "status_choices": Enquiry.Status.choices,
            "payment_methods": get_enabled_payment_methods(include_razorpay=False),
            "default_admission_fee": SiteSetting.get_solo().default_admission_fee,
            "editing_enquiry": editing_enquiry,
            "edit_form": edit_form,
            "q": q,
            "selected_status": status_filter,
            "selected_course": course_filter,
        },
    )


@role_required(*CONTENT_OR_OPS)
@require_http_methods(["GET", "POST"])
def tests_manage_view(request):
    edit_test_id = parse_int_id(request.GET.get("edit_test"))
    edit_question_id = parse_int_id(request.GET.get("edit_question"))
    editing_test = get_object_or_404(MockTest, pk=edit_test_id) if edit_test_id else None
    editing_question = get_object_or_404(Question, pk=edit_question_id) if edit_question_id else None

    test_id = parse_int_id(request.GET.get("test") or request.POST.get("test_context") or request.POST.get("test_id"))
    if editing_question and not test_id:
        test_id = editing_question.mock_test_id
    if editing_test and not test_id:
        test_id = editing_test.id
    selected_test = MockTest.objects.filter(pk=test_id).first() if test_id else MockTest.objects.first()

    test_form = MockTestForm(instance=editing_test)
    question_form = QuestionForm(instance=editing_question)

    if request.method == "POST":
        action = request.POST.get("action")
        if action == "save_test":
            tid = parse_int_id(request.POST.get("test_id"))
            target = get_object_or_404(MockTest, pk=tid) if tid else None
            editing_test = target
            test_form = MockTestForm(request.POST, instance=target)
            if test_form.is_valid():
                mt = test_form.save()
                messages.success(request, f"Mock test '{mt.title}' saved.")
                return redirect(f"/dashboard/tests/?test={mt.id}")
        elif action == "delete_test":
            mt = get_object_or_404(MockTest, pk=parse_int_id(request.POST.get("test_id")))
            title = mt.title
            mt.delete()
            messages.info(request, f"Mock test '{title}' deleted.")
            return redirect("dashboard:tests")
        elif action == "toggle_publish":
            mt = get_object_or_404(MockTest, pk=parse_int_id(request.POST.get("test_id")))
            mt.is_published = not mt.is_published
            mt.save(update_fields=["is_published", "updated_at"])
            messages.success(request, f"Updated publish status for '{mt.title}'.")
            return redirect(f"/dashboard/tests/?test={mt.id}")
        elif action in {"add_question", "save_question"}:
            qid = parse_int_id(request.POST.get("question_id"))
            target_q = get_object_or_404(Question, pk=qid) if qid else None
            editing_question = target_q
            mt = target_q.mock_test if target_q else get_object_or_404(MockTest, pk=parse_int_id(request.POST.get("test_id")))
            question_form = QuestionForm(request.POST, instance=target_q)
            if question_form.is_valid():
                q = question_form.save(commit=False)
                q.mock_test = mt
                q.save()
                mt.recalculate_total_marks()
                messages.success(request, "Question updated in question bank." if target_q else "Question added to question bank.")
                return redirect(f"/dashboard/tests/?test={mt.id}")
        elif action == "delete_question":
            q = get_object_or_404(Question, pk=parse_int_id(request.POST.get("question_id")))
            mt = q.mock_test
            q.delete()
            mt.recalculate_total_marks()
            messages.info(request, "Question removed.")
            return redirect(f"/dashboard/tests/?test={mt.id}")

    tests = MockTest.objects.annotate(question_count=Count("questions")).select_related("course", "category")
    questions = selected_test.questions.all() if selected_test else Question.objects.none()
    return render(
        request,
        "admin_dashboard/tests.html",
        {
            "tests": tests,
            "selected_test": selected_test,
            "questions": questions,
            "test_form": test_form,
            "question_form": question_form,
            "editing_test": editing_test,
            "editing_question": editing_question,
        },
    )


@role_required(*CONTENT_OR_OPS)
@require_http_methods(["GET", "POST"])
def results_manage_view(request):
    edit_id = parse_int_id(request.GET.get("edit"))
    editing = get_object_or_404(PublishedResult, pk=edit_id) if edit_id else None
    form = PublishedResultForm(instance=editing)
    if request.method == "POST":
        action = request.POST.get("action", "save")
        if action == "delete":
            get_object_or_404(PublishedResult, pk=parse_int_id(request.POST.get("result_id"))).delete()
            messages.info(request, "Published result deleted.")
            return redirect("dashboard:results")
        target_id = parse_int_id(request.POST.get("instance_id"))
        target = get_object_or_404(PublishedResult, pk=target_id) if target_id else None
        editing = target
        form = PublishedResultForm(request.POST, request.FILES, instance=target)
        if form.is_valid():
            r = form.save()
            messages.success(request, f"Published result for '{r.student_name}' saved.")
            return redirect("dashboard:results")

    published_results = PublishedResult.objects.select_related("course").all()
    attempts = []
    if request.user.is_admin_staff:
        attempts = TestAttempt.objects.select_related("student", "mock_test").filter(
            status__in=[TestAttempt.Status.SUBMITTED, TestAttempt.Status.AUTO_SUBMITTED]
        )[:30]
    return render(
        request,
        "admin_dashboard/results.html",
        {
            "published_results": published_results,
            "attempts": attempts,
            "form": form,
            "editing": editing,
            "show_attempts": request.user.is_admin_staff,
        },
    )


@role_required(*OPS_ROLES)
@require_http_methods(["GET", "POST"])
def payments_manage_view(request):
    from decimal import Decimal

    site = SiteSetting.get_solo()
    if request.method == "GET":
        auto_generate_monthly_bills_as_of()
    monthly_initial = {"monthly_fee": site.default_monthly_fee} if site.default_monthly_fee and site.default_monthly_fee > 0 else {}

    edit_id = parse_int_id(request.GET.get("edit"))
    instance = get_object_or_404(PaymentRecord, pk=edit_id) if edit_id else None
    form = PaymentRecordForm(instance=instance)
    monthly_form = MonthlyPaymentForm(initial=monthly_initial)
    due_form = GenerateMonthlyDueForm(initial=monthly_initial)
    active_action = "save_record" if instance else "record_monthly"

    if request.method == "POST":
        action = request.POST.get("action") or "save_record"
        active_action = action
        if action == "record_monthly":
            monthly_form = MonthlyPaymentForm(request.POST)
            if monthly_form.is_valid():
                cd = monthly_form.cleaned_data
                paid_val = cd.get("amount_paid")
                if paid_val is None:
                    paid_val = cd["monthly_fee"] * cd["months_count"]
                try:
                    pr = record_multi_month_payment(
                        student=cd["student"],
                        course=cd["course"],
                        start_year=cd["start_year"],
                        start_month=cd["start_month"],
                        months_count=cd["months_count"],
                        monthly_fee=cd["monthly_fee"],
                        amount_paid=paid_val,
                        payment_date=cd["payment_date"],
                        payment_method=cd["payment_method"],
                        payment_reference=cd.get("payment_reference", ""),
                        notes=cd.get("notes", ""),
                        recorded_by=request.user,
                        window_start_day=cd["window_start_day"],
                        next_month_due_day=cd["next_month_due_day"],
                    )
                    AuditLog.record(
                        request,
                        "MONTHLY_PAYMENT_RECORDED",
                        f"Saved {pr.coverage_label} ({pr.receipt_number}, INR {pr.amount_paid})",
                        "PaymentRecord",
                        pr.id,
                    )
                    messages.success(request, f"Recorded {pr.coverage_label} payment ({pr.receipt_number}).")
                    return redirect("dashboard:payments")
                except ValueError as exc:
                    monthly_form.add_error("amount_paid", str(exc))
            messages.error(request, "Could not record monthly/advance fee payment. Please check the form.")
        elif action == "generate_dues":
            due_form = GenerateMonthlyDueForm(request.POST)
            if due_form.is_valid():
                cd = due_form.cleaned_data
                res = generate_monthly_dues(
                    cd["course"],
                    cd["billing_year"],
                    cd["billing_month"],
                    cd["monthly_fee"],
                    student=cd.get("student"),
                    window_start_day=cd["window_start_day"],
                    next_month_due_day=cd["next_month_due_day"],
                )
                messages.success(
                    request,
                    f"Generated {res['created']} monthly fee schedule(s) ({res['skipped']} already existed). "
                    f"Collection window: {res['window_start'].strftime('%d %b')} - {res['due_date'].strftime('%d %b %Y')}.",
                )
                return redirect("dashboard:payments")
            messages.error(request, "Could not generate monthly fee dues. Please check the fields.")
        elif action == "settle_dues":
            from decimal import Decimal, InvalidOperation

            stu_pk = parse_int_id(request.POST.get("student_id") or request.POST.get("student"))
            crs_pk = parse_int_id(request.POST.get("course_id") or request.POST.get("course"))
            if not stu_pk or not crs_pk:
                messages.error(request, "Please select both a student and a course to settle pending arrears.")
            else:
                stu = get_object_or_404(StudentProfile, pk=stu_pk)
                crs = get_object_or_404(Course, pk=crs_pk)
                raw_amt = (request.POST.get("amount_paid") or "").strip()
                method = request.POST.get("payment_method") or PaymentRecord.Method.CASH
                if not is_payment_method_enabled(method, site=site):
                    messages.error(request, "Selected payment option is currently turned off in Payment Switches.")
                    return redirect("dashboard:payments")
                ref = (request.POST.get("payment_reference") or "").strip()
                try:
                    paid_arg = Decimal(raw_amt) if raw_amt else None
                    pr = settle_pending_monthly_dues(
                        student=stu,
                        course=crs,
                        amount_paid=paid_arg,
                        payment_method=method,
                        payment_reference=ref,
                        recorded_by=request.user,
                    )
                    AuditLog.record(
                        request,
                        "ARREARS_SETTLED",
                        f"Settled pending monthly dues {pr.coverage_label} for {stu.student_code} (INR {pr.amount_paid})",
                        "PaymentRecord",
                        pr.id,
                    )
                    messages.success(request, f"Settled {pr.coverage_label} for {stu.full_name} ({pr.receipt_number}).")
                    return redirect("dashboard:payments")
                except (InvalidOperation, ValueError) as exc:
                    monthly_form = MonthlyPaymentForm(request.POST)
                    messages.error(request, f"Could not settle pending dues: {exc}")
        elif action == "verify_activate_purchase":
            pr_id = parse_int_id(request.POST.get("payment_id"))
            pr = get_object_or_404(
                PaymentRecord.objects.select_related("student", "student__user", "course", "enrolment"),
                pk=pr_id,
            )
            if pr.status != PaymentRecord.Status.PENDING:
                messages.info(request, f"Payment {pr.receipt_number} is already marked as {pr.get_status_display()}.")
                return redirect("dashboard:payments")

            verified_ref = (request.POST.get("payment_reference") or "").strip()
            with transaction.atomic():
                if verified_ref:
                    pr.payment_reference = verified_ref
                pr.amount_paid = pr.total_fee
                pr.status = PaymentRecord.Status.PAID
                pr.payment_date = timezone.localdate()
                pr.recorded_by = request.user
                verify_stamp = f"Verified by {request.user.email} on {timezone.localdate().isoformat()}."
                pr.notes = f"{pr.notes}\n{verify_stamp}".strip() if pr.notes else verify_stamp
                pr.save()

                enr = pr.enrolment
                if not enr and pr.course_id:
                    enr, _ = Enrolment.objects.get_or_create(
                        student=pr.student,
                        course=pr.course,
                        defaults={"status": Enrolment.Status.ACTIVE},
                    )
                if enr:
                    enr.status = Enrolment.Status.ACTIVE
                    enr.notes = f"Activated after institute verification ({pr.receipt_number}, Ref: {pr.payment_reference or 'Desk'})."
                    enr.save(update_fields=["status", "notes", "updated_at"])
                    if pr.enrolment_id != enr.id:
                        pr.enrolment = enr
                        pr.save(update_fields=["enrolment", "updated_at"])

                if pr.student and pr.student.user_id:
                    course_title = pr.course.title if pr.course_id else "Course Enrolment"
                    NotificationLog.objects.create(
                        recipient_user=pr.student.user,
                        student=pr.student,
                        notification_type=NotificationLog.NotificationType.ADMISSION,
                        channel=NotificationLog.Channel.IN_APP,
                        recipient_address=pr.student.user.email,
                        subject=f"Course Activated: {course_title}",
                        message_body=(
                            f"Your payment (Receipt {pr.receipt_number}, Ref: {pr.payment_reference or 'Desk'}) "
                            f"has been verified by AMBITION. Your enrolment in {course_title} is now Active."
                        ),
                        status=NotificationLog.Status.SENT,
                        sent_at=timezone.now(),
                    )

                AuditLog.record(
                    request,
                    "PURCHASE_VERIFIED_ACTIVATED",
                    f"Verified payment {pr.receipt_number} (Ref: {pr.payment_reference or 'Desk'}) and activated course for {pr.student.student_code}.",
                    "PaymentRecord",
                    pr.id,
                )

            messages.success(
                request,
                f"Verified payment {pr.receipt_number} and activated {pr.course_display} for {pr.student.full_name}.",
            )
            return redirect("dashboard:payments")
        elif action == "clear_single_due_desk":
            sched_id = parse_int_id(request.POST.get("schedule_id"))
            schedule = get_object_or_404(MonthlyFeeSchedule.objects.select_related("student", "course"), pk=sched_id)
            method = (request.POST.get("payment_method") or PaymentRecord.Method.CASH).strip()
            if not is_payment_method_enabled(method, site=site):
                messages.error(request, "Selected payment option is currently disabled by Admin.")
                return redirect("dashboard:payments")
            ref = (request.POST.get("payment_reference") or "").strip()
            try:
                pr = clear_single_generated_due(
                    schedule=schedule,
                    payment_method=method,
                    payment_reference=ref,
                    notes=f"Cleared generated bill at Institute Desk ({method}).",
                    recorded_by=request.user,
                )
                AuditLog.record(
                    request,
                    "GENERATED_BILL_CLEARED_DESK",
                    f"Cleared generated bill {schedule.month_label} for {schedule.student.student_code} at Desk ({pr.receipt_number}).",
                    "PaymentRecord",
                    pr.id,
                )
                messages.success(
                    request,
                    f"Cleared bill {schedule.month_label} for {schedule.student.full_name} ({pr.receipt_number}).",
                )
            except ValueError as exc:
                messages.error(request, str(exc))
            return redirect("dashboard:payments")
        else:
            target_id = parse_int_id(request.POST.get("instance_id"))
            target = get_object_or_404(PaymentRecord, pk=target_id) if target_id else None
            instance = target
            form = PaymentRecordForm(request.POST, instance=target)
            if form.is_valid():
                with transaction.atomic():
                    p = form.save(commit=False)
                    if not p.recorded_by:
                        p.recorded_by = request.user
                    p.save()
                    if target and p.status in {PaymentRecord.Status.REFUNDED, PaymentRecord.Status.FAILED}:
                        p.monthly_entries.update(
                            amount_paid=Decimal("0.00"),
                            status=MonthlyFeeSchedule.Status.PENDING,
                            payment_record=None,
                        )
                AuditLog.record(
                    request,
                    "PAYMENT_RECORDED",
                    f"Saved payment {p.receipt_number} (INR {p.amount_paid})",
                    "PaymentRecord",
                    p.id,
                )
                messages.success(request, f"Payment receipt {p.receipt_number} saved.")
                return redirect("dashboard:payments")

    q = (request.GET.get("q") or "").strip()
    status_filter = request.GET.get("status") or ""
    mode_filter = request.GET.get("mode") or ""
    payments_qs = PaymentRecord.objects.select_related("student", "course", "enrolment")
    if q:
        payments_qs = payments_qs.filter(
            Q(receipt_number__icontains=q)
            | Q(student__full_name__icontains=q)
            | Q(student__student_code__icontains=q)
            | Q(payment_reference__icontains=q)
            | Q(coverage_label__icontains=q)
        )
    if status_filter:
        payments_qs = payments_qs.filter(status=status_filter)
    if mode_filter == "online":
        payments_qs = payments_qs.filter(payment_method__in=PaymentRecord.ONLINE_METHODS)
    elif mode_filter == "offline":
        payments_qs = payments_qs.filter(payment_method__in=PaymentRecord.OFFLINE_METHODS)

    collected_statuses = [PaymentRecord.Status.PAID, PaymentRecord.Status.PARTIAL]
    online_collected_total = (
        PaymentRecord.objects.filter(
            status__in=collected_statuses,
            payment_method__in=PaymentRecord.ONLINE_METHODS,
        ).aggregate(total=Sum("amount_paid"))["total"]
        or Decimal("0.00")
    )
    offline_collected_total = (
        PaymentRecord.objects.filter(
            status__in=collected_statuses,
            payment_method__in=PaymentRecord.OFFLINE_METHODS,
        ).aggregate(total=Sum("amount_paid"))["total"]
        or Decimal("0.00")
    )
    razorpay_collected_total = (
        PaymentRecord.objects.filter(
            status__in=collected_statuses,
            payment_method=PaymentRecord.Method.RAZORPAY,
        ).aggregate(total=Sum("amount_paid"))["total"]
        or Decimal("0.00")
    )

    today = timezone.localdate()
    monthly_schedules = MonthlyFeeSchedule.objects.select_related("student", "course", "payment_record").all()[:40]
    pending_all = list(
        MonthlyFeeSchedule.objects.filter(
            status__in=[MonthlyFeeSchedule.Status.PENDING, MonthlyFeeSchedule.Status.PARTIAL]
        )
        .select_related("student", "course")
        .order_by("student__full_name", "billing_year", "billing_month")
    )

    arrears_groups: dict[tuple[int, int], dict] = {}
    overdue_count = 0
    window_open_count = 0
    for item in pending_all:
        if item.is_overdue_as_of(today):
            overdue_count += 1
        elif item.is_window_open_as_of(today):
            window_open_count += 1
        key = (item.student_id, item.course_id)
        grp = arrears_groups.setdefault(
            key,
            {
                "student": item.student,
                "course": item.course,
                "months": [],
                "overdue_months": 0,
                "pending_total": Decimal("0.00"),
            },
        )
        grp["months"].append(item.month_label)
        if item.is_overdue_as_of(today):
            grp["overdue_months"] += 1
        grp["pending_total"] += item.pending_amount

    active_form = (
        form if active_action == "save_record"
        else (due_form if active_action == "generate_dues" else monthly_form)
    )
    pending_verifications = list(
        PaymentRecord.objects.filter(
            status=PaymentRecord.Status.PENDING,
            enrolment__isnull=False,
        )
        .select_related("student", "course", "enrolment")
        .order_by("created_at")
    )

    paginator = Paginator(payments_qs, 15)
    page_obj = paginator.get_page(request.GET.get("page"))
    return render(
        request,
        "admin_dashboard/payments.html",
        {
            "page_obj": page_obj,
            "payments": page_obj,
            "pending_verifications": pending_verifications,
            "form": form,
            "monthly_form": monthly_form,
            "due_form": due_form,
            "active_form": active_form,
            "active_action": active_action,
            "default_admission_fee": site.default_admission_fee,
            "default_monthly_fee": site.default_monthly_fee,
            "billing_start_date": site.billing_start_date,
            "pending_bills": pending_all,
            "editing": instance,
            "monthly_schedules": monthly_schedules,
            "arrears_groups": list(arrears_groups.values()),
            "overdue_count": overdue_count,
            "window_open_count": window_open_count,
            "payment_methods": get_enabled_payment_methods(site, include_razorpay=False),
            "q": q,
            "selected_status": status_filter,
            "selected_mode": mode_filter,
            "online_collected_total": online_collected_total,
            "offline_collected_total": offline_collected_total,
            "razorpay_collected_total": razorpay_collected_total,
            "razorpay_cfg": get_razorpay_config(),
            "status_choices": PaymentRecord.Status.choices,
        },
    )


@login_required
def payment_receipt_view(request, pk):
    payment = get_object_or_404(PaymentRecord.objects.select_related("student", "course", "recorded_by"), pk=pk)
    if request.user.is_student_user:
        if not hasattr(request.user, "student_profile") or payment.student_id != request.user.student_profile.id:
            from django.core.exceptions import PermissionDenied
            raise PermissionDenied("Cannot view another student's receipt.")
    elif not request.user.is_admin_staff:
        from django.core.exceptions import PermissionDenied
        raise PermissionDenied("Unauthorized.")
    return render(request, "admin_dashboard/payment_receipt.html", {"payment": payment})


@role_required(*CONTENT_OR_OPS)
@require_http_methods(["GET", "POST"])
def alumni_manage_view(request):
    """Separate Alumni Directory & Promotional Poster Management (Form + Excel + Student Promotion)."""
    edit_id = parse_int_id(request.GET.get("edit"))
    promote_id = parse_int_id(request.GET.get("promote"))
    editing = get_object_or_404(Alumni, pk=edit_id) if edit_id else None

    initial = {}
    if not editing and promote_id:
        stu_obj = get_object_or_404(StudentProfile.objects.select_related("user", "course_interest"), pk=promote_id)
        latest_enr = stu_obj.enrolments.select_related("course", "batch").first()
        initial = {
            "student": stu_obj.id,
            "student_name": stu_obj.full_name,
            "phone_number": stu_obj.mobile,
            "email": stu_obj.user.email if stu_obj.user_id else "",
            "course": (latest_enr.course_id if latest_enr else stu_obj.course_interest_id),
            "batch_label": latest_enr.batch.name if latest_enr and latest_enr.batch else "",
            "passing_year": timezone.localdate().year,
        }
    elif not editing:
        initial = {"passing_year": timezone.localdate().year}

    form = AlumniForm(instance=editing, initial=initial if not editing else None)

    if request.method == "POST":
        action = request.POST.get("action", "save")
        if action == "delete":
            obj = get_object_or_404(Alumni, pk=parse_int_id(request.POST.get("alumni_id")))
            linked_stu = obj.student
            name = obj.student_name
            obj.delete()
            if linked_stu:
                linked_stu.is_alumni = False
                linked_stu.save(update_fields=["is_alumni", "updated_at"])
            AuditLog.record(request, "ALUMNI_DELETED", f"Removed alumni record '{name}'", "Alumni", 0)
            messages.info(request, f"Alumni record '{name}' deleted.")
            return redirect("dashboard:alumni")
        if action == "verify_publish":
            obj = get_object_or_404(Alumni, pk=parse_int_id(request.POST.get("alumni_id")))
            obj.is_verified = True
            obj.consent_obtained = True
            obj.is_published = not obj.is_published
            obj.save()
            AuditLog.record(
                request,
                "ALUMNI_PUBLISH_TOGGLE",
                f"Toggled alumni publish ({obj.is_published}) for '{obj.student_name}'",
                "Alumni",
                obj.id,
            )
            messages.success(
                request,
                f"Alumni '{obj.student_name}' is now {'Published' if obj.is_published else 'Unpublished'}.",
            )
            return redirect("dashboard:alumni")

        target_id = parse_int_id(request.POST.get("instance_id"))
        target = get_object_or_404(Alumni, pk=target_id) if target_id else None
        editing = target
        prev_student = target.student if target else None
        form = AlumniForm(request.POST, request.FILES, instance=target)
        if form.is_valid():
            with transaction.atomic():
                a = form.save(commit=False)
                if not a.submitted_by:
                    a.submitted_by = request.user
                a.save()
                if prev_student and prev_student != a.student:
                    prev_student.is_alumni = False
                    prev_student.save(update_fields=["is_alumni", "updated_at"])
                AuditLog.record(
                    request,
                    "ALUMNI_SAVED",
                    f"Saved alumni '{a.student_name}' ({a.job_title}, {a.passing_year})",
                    "Alumni",
                    a.id,
                )
            messages.success(request, f"Alumni profile for '{a.student_name}' saved in the Alumni Directory.")
            return redirect("dashboard:alumni")

    q = (request.GET.get("q") or "").strip()
    cat_filter = (request.GET.get("category") or "").strip()
    year_filter = parse_int_id(request.GET.get("year"))

    alumni_qs = Alumni.objects.select_related("student", "course").all()
    if q:
        alumni_qs = alumni_qs.filter(
            Q(student_name__icontains=q)
            | Q(phone_number__icontains=q)
            | Q(email__icontains=q)
            | Q(job_title__icontains=q)
            | Q(organization__icontains=q)
            | Q(exam_cleared__icontains=q)
            | Q(student__student_code__icontains=q)
        )
    if cat_filter:
        alumni_qs = alumni_qs.filter(job_category__iexact=cat_filter)
    if year_filter:
        alumni_qs = alumni_qs.filter(passing_year=year_filter)

    paginator = Paginator(alumni_qs, 15)
    categories_list = list(
        Alumni.objects.exclude(job_category="")
        .values_list("job_category", flat=True)
        .distinct()
        .order_by("job_category")
    )
    years_list = list(
        Alumni.objects.values_list("passing_year", flat=True).distinct().order_by("-passing_year")
    )
    return render(
        request,
        "admin_dashboard/alumni.html",
        {
            "page_obj": paginator.get_page(request.GET.get("page")),
            "form": form,
            "editing": editing,
            "is_ops": request.user.is_admin_staff,
            "total_alumni": Alumni.objects.count(),
            "published_alumni": Alumni.objects.filter(is_published=True, is_verified=True, consent_obtained=True).count(),
            "pending_alumni": Alumni.objects.filter(Q(is_verified=False) | Q(is_published=False)).count(),
            "categories_list": categories_list,
            "years_list": years_list,
            "q": q,
            "selected_category": cat_filter,
            "selected_year": str(year_filter or ""),
        },
    )
