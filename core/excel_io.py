"""Website-provided Excel (.xlsx) format generator and bulk data importer for AMBITION."""
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
import io
import re

from django.db import transaction
from django.utils import timezone
from django.utils.crypto import get_random_string
import openpyxl
from openpyxl.styles import Alignment, Font, PatternFill

from academics.models import Batch
from accounts.models import User
from admissions.models import Enquiry
from core.models import AuditLog, Institution
from core.validators import normalize_indian_mobile
from courses.models import Category, Course
from faculty.models import FacultyProfile
from notices.models import Notice
from notifications.models import NotificationPreference
from payments.models import PaymentRecord
from results.models import Alumni, PublishedResult
from students.models import Enrolment, StudentProfile

OPS_ROLES = (User.Role.SUPER_ADMIN, User.Role.ADMIN)
CONTENT_ROLES = (User.Role.SUPER_ADMIN, User.Role.ADMIN, User.Role.CONTENT_MANAGER)


@dataclass(frozen=True)
class ExcelModuleSpec:
    key: str
    title: str
    redirect_url_name: str
    allowed_roles: tuple[str, ...]
    columns: list[str]
    required_columns: list[str]
    sample_row: list[str]
    notes: str


EXCEL_MODULES: dict[str, ExcelModuleSpec] = {
    "students": ExcelModuleSpec(
        key="students",
        title="Students",
        redirect_url_name="dashboard:students",
        allowed_roles=OPS_ROLES,
        columns=["full_name", "email", "mobile", "password", "course_code", "batch_code", "admission_fee", "education_info", "address", "is_active"],
        required_columns=["full_name", "email", "mobile"],
        sample_row=[
            "Rahul Sharma",
            "rahul.sharma@example.com",
            "9832011223",
            "",
            "SSC-CGL-2026",
            "SSC-MORN-A",
            "1500",
            "B.Sc. Mathematics",
            "Alipurduar, West Bengal",
            "TRUE",
        ],
        notes="Existing users matched by email are updated. If course_code/batch_code matches existing records, an active enrolment and batch assignment are linked. Optional admission_fee records a one-time Admission Fee receipt once.",
    ),
    "courses": ExcelModuleSpec(
        key="courses",
        title="Courses",
        redirect_url_name="dashboard:courses",
        allowed_roles=CONTENT_ROLES,
        columns=[
            "category_name", "title", "code", "short_summary", "description",
            "duration", "learning_mode", "fee", "show_fee_publicly",
            "is_active", "is_featured", "is_published",
        ],
        required_columns=["category_name", "title"],
        sample_row=[
            "SSC Examinations",
            "SSC CGL Tier 1 & 2 Complete Batch",
            "SSC-CGL-2026",
            "Comprehensive preparation for SSC CGL Quantitative Aptitude, Reasoning, English & GA.",
            "Full classroom + test series program covering Tier 1 and Tier 2 papers.",
            "6 Months",
            "hybrid",
            "8500",
            "TRUE",
            "TRUE",
            "FALSE",
            "TRUE",
        ],
        notes="learning_mode values: offline, online, hybrid. Missing categories are created automatically. Existing courses match by code or title.",
    ),
    "categories": ExcelModuleSpec(
        key="categories",
        title="Exam Categories",
        redirect_url_name="dashboard:categories",
        allowed_roles=CONTENT_ROLES,
        columns=["name", "short_code", "exams_covered", "description", "display_order", "is_active"],
        required_columns=["name"],
        sample_row=[
            "West Bengal PSC",
            "WBPSC",
            "WBCS, Clerkship, Miscellaneous Services, Food SI",
            "State-level civil services and administrative recruitment exams.",
            "3",
            "TRUE",
        ],
        notes="Existing categories are matched by name and updated cleanly.",
    ),
    "faculty": ExcelModuleSpec(
        key="faculty",
        title="Faculty",
        redirect_url_name="dashboard:faculty",
        allowed_roles=CONTENT_ROLES,
        columns=["name", "subject", "email", "password", "qualification", "experience_summary", "biography", "course_codes", "is_verified", "is_published"],
        required_columns=["name", "subject"],
        sample_row=[
            "Prof. Anirban Sen",
            "Quantitative Aptitude",
            "anirban.sen@ambitionacademy.in",
            "Faculty@2026",
            "M.Sc. Mathematics",
            "9+ years teaching SSC & Banking Maths",
            "Focused on shortcut arithmetic and data interpretation techniques.",
            "SSC-CGL-2026",
            "TRUE",
            "TRUE",
        ],
        notes="Provide email and password so Faculty can sign in via Admin & Faculty Login. course_codes can contain comma-separated Course codes or titles.",
    ),
    "batches": ExcelModuleSpec(
        key="batches",
        title="Batches",
        redirect_url_name="dashboard:batches",
        allowed_roles=OPS_ROLES,
        columns=["course_code", "name", "code", "timing_label", "learning_mode", "classroom_or_link", "start_date", "end_date", "is_active"],
        required_columns=["course_code", "name", "code", "timing_label", "start_date"],
        sample_row=[
            "SSC-CGL-2026",
            "Morning Batch A",
            "SSC-MORN-A",
            "Mon-Sat, 08:00 AM - 10:00 AM",
            "offline",
            "Room 101, AMBITION Campus",
            "2026-07-01",
            "2026-12-31",
            "TRUE",
        ],
        notes="Dates should use YYYY-MM-DD format. learning_mode values: offline, online, hybrid.",
    ),
    "enrolments": ExcelModuleSpec(
        key="enrolments",
        title="Enrolments",
        redirect_url_name="dashboard:enrolments",
        allowed_roles=OPS_ROLES,
        columns=["student_email_or_mobile", "course_code", "batch_code", "status", "notes"],
        required_columns=["student_email_or_mobile", "course_code"],
        sample_row=[
            "rahul.sharma@example.com",
            "SSC-CGL-2026",
            "SSC-MORN-A",
            "active",
            "Migrated from old register",
        ],
        notes="status values: pending, active, completed, suspended, cancelled.",
    ),
    "enquiries": ExcelModuleSpec(
        key="enquiries",
        title="Admission Enquiries",
        redirect_url_name="dashboard:enquiries",
        allowed_roles=OPS_ROLES,
        columns=["student_name", "mobile_number", "email", "interested_exam", "course_code", "learning_mode", "message", "status", "internal_notes"],
        required_columns=["student_name", "mobile_number", "interested_exam"],
        sample_row=[
            "Puja Das",
            "9832044556",
            "puja@example.com",
            "RRB NTPC",
            "SSC-CGL-2026",
            "offline",
            "Looking for morning batch fee details.",
            "new",
            "Imported from old enquiry sheet",
        ],
        notes="status values: new, contacted, interested, admitted, closed. learning_mode: offline, online, hybrid.",
    ),
    "payments": ExcelModuleSpec(
        key="payments",
        title="Fee Payments",
        redirect_url_name="dashboard:payments",
        allowed_roles=OPS_ROLES,
        columns=["student_email_or_mobile", "course_code", "total_fee", "amount_paid", "payment_date", "payment_method", "payment_reference", "status", "notes"],
        required_columns=["student_email_or_mobile", "course_code", "total_fee", "amount_paid"],
        sample_row=[
            "rahul.sharma@example.com",
            "SSC-CGL-2026",
            "8500",
            "4500",
            "2026-07-05",
            "upi",
            "UPI-REF-9012",
            "partial",
            "First instalment from old register",
        ],
        notes="payment_method: cash, google_pay (or gpay), phonepe, upi_offline (or upi), bank_transfer, cheque. status: pending, partial, paid, refunded.",
    ),
    "results": ExcelModuleSpec(
        key="results",
        title="Published Results",
        redirect_url_name="dashboard:results",
        allowed_roles=CONTENT_ROLES,
        columns=["student_name", "exam_name", "rank_or_score", "year", "course_code", "remarks", "is_verified", "consent_obtained", "is_published"],
        required_columns=["student_name", "exam_name", "rank_or_score", "year"],
        sample_row=[
            "Subhojit Roy",
            "SSC CGL 2025",
            "AIR 412",
            "2025",
            "SSC-CGL-2026",
            "Selected as Inspector (CBIC)",
            "TRUE",
            "TRUE",
            "TRUE",
        ],
        notes="is_published is enabled only when both is_verified and consent_obtained are TRUE.",
    ),
    "notices": ExcelModuleSpec(
        key="notices",
        title="Exam Notices",
        redirect_url_name="dashboard:notices",
        allowed_roles=CONTENT_ROLES,
        columns=["title", "exam_name", "description", "issuing_authority", "official_url", "notice_date", "deadline", "status", "is_published", "is_verified"],
        required_columns=["title", "exam_name", "description", "issuing_authority"],
        sample_row=[
            "SSC CGL 2026 Official Notification",
            "SSC CGL 2026",
            "Combined Graduate Level Examination notification released.",
            "Staff Selection Commission",
            "https://ssc.gov.in/",
            "2026-06-15",
            "2026-07-15",
            "active",
            "TRUE",
            "TRUE",
        ],
        notes="is_verified is set TRUE only when official_url is present. Dates use YYYY-MM-DD.",
    ),
    "alumni": ExcelModuleSpec(
        key="alumni",
        title="Alumni & Placements",
        redirect_url_name="dashboard:alumni",
        allowed_roles=CONTENT_ROLES,
        columns=[
            "student_name", "phone_number", "email", "student_code",
            "course_code", "batch_label", "passing_year", "exam_cleared",
            "job_title", "organization", "job_category", "rank_or_roll",
            "testimonial_quote", "is_verified", "consent_obtained",
            "is_published", "is_featured",
        ],
        required_columns=["student_name", "passing_year", "exam_cleared", "job_title"],
        sample_row=[
            "Rohan Chatterjee",
            "9832011223",
            "rohan.alumni@example.com",
            "",
            "SSC-CGL-2026",
            "Morning Batch A",
            "2025",
            "SSC CGL",
            "Tax Assistant",
            "CBIC (Ministry of Finance)",
            "SSC",
            "AIR 342",
            "AMBITION mock tests and daily practice helped me clear Tier-2 confidently.",
            "TRUE",
            "TRUE",
            "TRUE",
            "TRUE",
        ],
        notes="If student_code, email, or phone_number matches an existing student, the student is automatically registered as Alumni and separated from active students. is_published requires both is_verified and consent_obtained to be TRUE.",
    ),
}


def _clean_str(val) -> str:
    if val is None:
        return ""
    if isinstance(val, float) and val.is_integer():
        return str(int(val))
    return str(val).strip()


def _parse_bool(val, default: bool = False) -> bool:
    if val is None or val == "":
        return default
    if isinstance(val, bool):
        return val
    s = str(val).strip().lower()
    if s in {"1", "true", "yes", "y", "on"}:
        return True
    if s in {"0", "false", "no", "n", "off"}:
        return False
    return default


def _parse_int(val, default: int = 0) -> int:
    s = _clean_str(val)
    if not s:
        return default
    return int(float(s))


def _parse_decimal(val) -> Decimal | None:
    s = _clean_str(val)
    if not s:
        return None
    try:
        return Decimal(s)
    except InvalidOperation:
        raise ValueError(f"Invalid number '{s}'.")


def _parse_date(val, default: date | None = None) -> date | None:
    if val is None or val == "":
        return default
    if isinstance(val, datetime):
        return val.date()
    if isinstance(val, date):
        return val
    s = _clean_str(val)
    for fmt in ("%Y-%m-%d", "%d-%m-%Y", "%d/%m/%Y", "%Y/%m/%d"):
        try:
            return datetime.strptime(s, fmt).date()
        except ValueError:
            continue
    raise ValueError(f"Invalid date '{s}' (expected YYYY-MM-DD).")


def _resolve_course(identifier: str) -> Course | None:
    ident = identifier.strip()
    if not ident:
        return None
    return (
        Course.objects.filter(code__iexact=ident).first()
        or Course.objects.filter(title__iexact=ident).first()
        or Course.objects.filter(slug__iexact=ident).first()
    )


def _resolve_student(identifier: str) -> StudentProfile | None:
    ident = identifier.strip()
    if not ident:
        return None
    by_email = StudentProfile.objects.filter(user__email__iexact=ident).first()
    if by_email:
        return by_email
    by_code = StudentProfile.objects.filter(student_code__iexact=ident).first()
    if by_code:
        return by_code
    try:
        mobile = normalize_indian_mobile(ident)
        return StudentProfile.objects.filter(mobile=mobile).first()
    except Exception:
        return StudentProfile.objects.filter(mobile=ident).first()


def _resolve_institution(user) -> Institution | None:
    return (
        getattr(user, "administered_institution", None)
        or getattr(user, "institution", None)
        or Institution.objects.filter(slug="ambition-academy").first()
    )


def build_excel_template(module_key: str) -> bytes:
    """Generate a styled .xlsx workbook matching the expected schema for module_key."""
    spec = EXCEL_MODULES[module_key]
    wb = openpyxl.Workbook()

    ws = wb.active
    ws.title = "Import Data"
    ws.freeze_panes = "A2"

    header_fill = PatternFill(start_color="1B2A4A", end_color="1B2A4A", fill_type="solid")
    header_font = Font(color="FFFFFF", bold=True, size=11)
    sample_fill = PatternFill(start_color="F8FAFC", end_color="F8FAFC", fill_type="solid")

    for col_idx, col_name in enumerate(spec.columns, start=1):
        cell = ws.cell(row=1, column=col_idx, value=col_name)
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = Alignment(horizontal="left", vertical="center")

        sample_val = spec.sample_row[col_idx - 1] if col_idx - 1 < len(spec.sample_row) else ""
        scell = ws.cell(row=2, column=col_idx, value=sample_val)
        scell.fill = sample_fill

        width = max(len(col_name) + 4, min(len(str(sample_val)) + 4, 34), 16)
        col_letter = openpyxl.utils.get_column_letter(col_idx)
        ws.column_dimensions[col_letter].width = width

    ws_help = wb.create_sheet("Format Instructions")
    ws_help.append(["AMBITION Excel Import Format", spec.title])
    ws_help.append(["Required Columns", ", ".join(spec.required_columns)])
    ws_help.append(["All Columns (in order)", ", ".join(spec.columns)])
    ws_help.append(["Notes", spec.notes])
    ws_help.append(["Row 2 in 'Import Data'", "Replace or edit the sample row with your old records before uploading."])
    ws_help.column_dimensions["A"].width = 28
    ws_help.column_dimensions["B"].width = 85

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def _import_student_row(row: dict[str, str], user) -> str:
    full_name = row.get("full_name", "")
    email = row.get("email", "").lower()
    raw_mobile = row.get("mobile", "")
    if not full_name or not email or not raw_mobile:
        raise ValueError("full_name, email, and mobile are required.")
    mobile = normalize_indian_mobile(raw_mobile)
    course = _resolve_course(row.get("course_code", ""))
    batch_ident = row.get("batch_code", "").strip()
    batch = None
    if batch_ident:
        if course:
            batch = (
                Batch.objects.filter(code__iexact=batch_ident, course=course).select_related("course").first()
                or Batch.objects.filter(name__iexact=batch_ident, course=course).select_related("course").first()
            )
        if not batch:
            batch = (
                Batch.objects.filter(code__iexact=batch_ident).select_related("course").first()
                or Batch.objects.filter(name__iexact=batch_ident).select_related("course").first()
            )
        if not batch:
            raise ValueError(f"Batch '{batch_ident}' was not found.")
    if batch and not course:
        course = batch.course
    elif batch and course and batch.course_id != course.id:
        raise ValueError(f"Batch '{batch.name}' belongs to '{batch.course.title}', not '{course.title}'.")
    is_active = _parse_bool(row.get("is_active"), default=True)
    education_info = row.get("education_info", "")
    address = row.get("address", "")
    raw_pw = row.get("password", "")
    raw_adm = row.get("admission_fee", "").strip()
    adm_fee = _parse_decimal(raw_adm) if raw_adm else None
    if raw_adm and (adm_fee is None or adm_fee < Decimal("0.00")):
        raise ValueError("admission_fee must be a valid non-negative number.")

    existing_user = User.objects.filter(email__iexact=email).first()
    if existing_user:
        if existing_user.role != User.Role.STUDENT:
            raise ValueError(f"Email '{email}' belongs to a non-student staff account.")
        existing_user.full_name = full_name
        existing_user.mobile_number = mobile
        existing_user.is_active = is_active
        if raw_pw:
            existing_user.set_password(raw_pw)
        existing_user.save()
        existing_student = StudentProfile.objects.filter(user=existing_user).first()
        if existing_student:
            existing_student.full_name = full_name
            existing_student.mobile = mobile
            if education_info:
                existing_student.education_info = education_info
            if address:
                existing_student.address = address
            if course:
                existing_student.course_interest = course
            existing_student.is_active = is_active
            existing_student.save()
            student = existing_student
        else:
            student = StudentProfile.objects.create(
                user=existing_user,
                full_name=full_name,
                mobile=mobile,
                education_info=education_info,
                address=address,
                course_interest=course,
                privacy_acknowledged_at=timezone.now(),
                is_active=is_active,
            )
        outcome = "updated"
    else:
        inst = _resolve_institution(user)
        new_user = User.objects.create_user(
            email=email,
            password=raw_pw or get_random_string(16),
            full_name=full_name,
            mobile_number=mobile,
            role=User.Role.STUDENT,
            institution=inst,
            is_active=is_active,
        )
        student = StudentProfile.objects.create(
            user=new_user,
            full_name=full_name,
            mobile=mobile,
            education_info=education_info,
            address=address,
            course_interest=course,
            privacy_acknowledged_at=timezone.now(),
            is_active=is_active,
        )
        NotificationPreference.objects.get_or_create(user=new_user, defaults={"whatsapp_number": mobile})
        outcome = "created"

    enr_obj = None
    if course:
        enr_obj, created_enr = Enrolment.objects.get_or_create(
            student=student,
            course=course,
            defaults={"batch": batch, "status": Enrolment.Status.ACTIVE, "notes": "Imported via Excel"},
        )
        if not created_enr and batch and enr_obj.batch_id != batch.id:
            enr_obj.batch = batch
            enr_obj.save(update_fields=["batch", "updated_at"])

    if adm_fee and adm_fee > Decimal("0.00"):
        already_adm = PaymentRecord.objects.filter(
            student=student,
            payment_plan=PaymentRecord.PaymentPlan.ADMISSION_FEE,
        ).exists()
        if not already_adm:
            PaymentRecord.objects.create(
                student=student,
                enrolment=enr_obj,
                course=course,
                payment_plan=PaymentRecord.PaymentPlan.ADMISSION_FEE,
                coverage_label="One-Time Admission Fee (Collected at Admission)",
                total_fee=adm_fee,
                amount_paid=adm_fee,
                payment_date=timezone.localdate(),
                payment_method=PaymentRecord.Method.CASH,
                status=PaymentRecord.Status.PAID,
                notes="Imported at admission via Excel",
                recorded_by=user,
            )
    return outcome


def _import_course_row(row: dict[str, str], user) -> str:
    cat_name = row.get("category_name", "")
    title = row.get("title", "")
    if not cat_name or not title:
        raise ValueError("category_name and title are required.")
    category, _ = Category.objects.get_or_create(name=cat_name, defaults={"is_active": True})
    code = row.get("code", "")
    existing = (Course.objects.filter(code__iexact=code).first() if code else None) or Course.objects.filter(title__iexact=title).first()

    valid_modes = dict(Course.LearningMode.choices)
    mode = (row.get("learning_mode", "") or Course.LearningMode.HYBRID).lower()
    if mode not in valid_modes:
        mode = Course.LearningMode.HYBRID

    defaults = {
        "category": category,
        "institution": _resolve_institution(user),
        "title": title,
        "code": code,
        "short_summary": row.get("short_summary") or title,
        "description": row.get("description") or row.get("short_summary") or title,
        "duration": row.get("duration") or "6 Months",
        "learning_mode": mode,
        "fee": _parse_decimal(row.get("fee")),
        "show_fee_publicly": _parse_bool(row.get("show_fee_publicly"), default=True),
        "is_active": _parse_bool(row.get("is_active"), default=True),
        "is_featured": _parse_bool(row.get("is_featured"), default=False),
        "is_published": _parse_bool(row.get("is_published"), default=True),
    }
    if existing:
        existing.category = category
        existing.institution = _resolve_institution(user)
        existing.title = title
        if code:
            existing.code = code
        if row.get("short_summary"):
            existing.short_summary = row["short_summary"]
        if row.get("description"):
            existing.description = row["description"]
        if row.get("duration"):
            existing.duration = row["duration"]
        if row.get("learning_mode"):
            existing.learning_mode = mode
        if row.get("fee"):
            parsed_fee = _parse_decimal(row.get("fee"))
            if parsed_fee is not None and parsed_fee < Decimal("0.00"):
                raise ValueError("Course fee cannot be negative.")
            existing.fee = parsed_fee
        if row.get("show_fee_publicly"):
            existing.show_fee_publicly = _parse_bool(row.get("show_fee_publicly"), default=True)
        if row.get("is_active"):
            existing.is_active = _parse_bool(row.get("is_active"), default=True)
        if row.get("is_featured"):
            existing.is_featured = _parse_bool(row.get("is_featured"), default=False)
        if row.get("is_published"):
            existing.is_published = _parse_bool(row.get("is_published"), default=True)
        existing.save()
        return "updated"
    Course.objects.create(**defaults)
    return "created"


def _import_category_row(row: dict[str, str], user) -> str:
    name = row.get("name", "")
    if not name:
        raise ValueError("name is required.")
    _, created = Category.objects.update_or_create(
        name=name,
        defaults={
            "short_code": row.get("short_code", ""),
            "exams_covered": row.get("exams_covered", ""),
            "description": row.get("description", ""),
            "display_order": _parse_int(row.get("display_order"), default=0),
            "is_active": _parse_bool(row.get("is_active"), default=True),
        },
    )
    return "created" if created else "updated"


def _import_faculty_row(row: dict[str, str], user) -> str:
    name = row.get("name", "")
    subject = row.get("subject", "")
    if not name or not subject:
        raise ValueError("name and subject are required.")

    raw_opt = row.get("access_option", "").lower().strip()
    if raw_opt in {"administration", "admin", "1"}:
        access_opt = FacultyProfile.AccessOption.ADMINISTRATION
    else:
        access_opt = FacultyProfile.AccessOption.STAFF_FACULTY

    if access_opt == FacultyProfile.AccessOption.ADMINISTRATION and not getattr(user, "is_admin_staff", False):
        raise ValueError("Only Administrators can assign 'administration' access option.")

    existing = FacultyProfile.objects.filter(name__iexact=name).first()
    defaults = {
        "access_option": access_opt,
        "subject": subject,
        "qualification": row.get("qualification", ""),
        "experience_summary": row.get("experience_summary", ""),
        "biography": row.get("biography", ""),
        "is_verified": _parse_bool(row.get("is_verified"), default=True),
        "is_published": _parse_bool(row.get("is_published"), default=True),
    }

    email = row.get("email", "").strip().lower()
    raw_pw = row.get("password", "").strip()
    if email:
        target_role = User.Role.ADMIN if access_opt == FacultyProfile.AccessOption.ADMINISTRATION else User.Role.FACULTY
        u = User.objects.filter(email__iexact=email).first()
        if u and u.role != User.Role.FACULTY and not getattr(user, "is_admin_staff", False):
            raise ValueError(f"Email '{email}' belongs to a {u.get_role_display()} account and cannot be modified via Faculty import.")
        if u and u.is_student_user:
            raise ValueError(f"Email '{email}' belongs to a Student account.")
        if u and hasattr(u, "faculty_profile") and u.faculty_profile != existing:
            raise ValueError(f"Email '{email}' is already linked to another faculty profile.")
        if not u:
            u = User.objects.create_user(
                email=email,
                password=raw_pw or get_random_string(16),
                full_name=name,
                role=target_role,
                institution=_resolve_institution(user),
            )
        else:
            if not u.is_super_admin and not u.is_admin_staff:
                u.role = target_role
            if raw_pw:
                u.set_password(raw_pw)
            u.save()
        defaults["user"] = u

    if existing:
        for k, v in defaults.items():
            setattr(existing, k, v)
        existing.save()
        obj = existing
        outcome = "updated"
    else:
        obj = FacultyProfile.objects.create(name=name, **defaults)
        outcome = "created"

    raw_courses = row.get("course_codes", "")
    if raw_courses:
        matched = [c for token in raw_courses.split(",") if (c := _resolve_course(token))]
        if matched:
            obj.courses.set(matched)
    return outcome


def _import_batch_row(row: dict[str, str], user) -> str:
    course = _resolve_course(row.get("course_code", ""))
    name = row.get("name", "")
    code = row.get("code", "")
    timing_label = row.get("timing_label", "")
    start_date = _parse_date(row.get("start_date"))
    if not course or not name or not code or not timing_label or not start_date:
        raise ValueError("Valid course_code, name, code, timing_label, and start_date are required.")
    end_date = _parse_date(row.get("end_date"))
    if end_date and end_date < start_date:
        raise ValueError("end_date must be on or after start_date.")
    mode = (row.get("learning_mode", "") or Course.LearningMode.OFFLINE).lower()
    if mode not in dict(Course.LearningMode.choices):
        mode = Course.LearningMode.OFFLINE
    _, created = Batch.objects.update_or_create(
        code=code,
        defaults={
            "course": course,
            "name": name,
            "timing_label": timing_label,
            "learning_mode": mode,
            "classroom_or_link": row.get("classroom_or_link", ""),
            "start_date": start_date,
            "end_date": end_date,
            "is_active": _parse_bool(row.get("is_active"), default=True),
        },
    )
    return "created" if created else "updated"


def _import_enrolment_row(row: dict[str, str], user) -> str:
    student = _resolve_student(row.get("student_email_or_mobile", ""))
    course = _resolve_course(row.get("course_code", ""))
    if not student or not course:
        raise ValueError("Valid student_email_or_mobile and course_code matching existing records are required.")
    batch_code = row.get("batch_code", "")
    batch = None
    if batch_code:
        batch = (
            Batch.objects.filter(code__iexact=batch_code, course=course).first()
            or Batch.objects.filter(name__iexact=batch_code, course=course).first()
            or Batch.objects.filter(code__iexact=batch_code).first()
        )
        if not batch:
            raise ValueError(f"Batch '{batch_code}' not found.")
        if batch.course_id != course.id:
            raise ValueError(f"Batch '{batch.name}' belongs to '{batch.course.title}', not '{course.title}'.")
    status = (row.get("status", "") or Enrolment.Status.ACTIVE).lower()
    if status not in dict(Enrolment.Status.choices):
        status = Enrolment.Status.ACTIVE
    _, created = Enrolment.objects.update_or_create(
        student=student,
        course=course,
        defaults={"batch": batch, "status": status, "notes": row.get("notes", "")},
    )
    return "created" if created else "updated"


def _import_enquiry_row(row: dict[str, str], user) -> str:
    student_name = row.get("student_name", "")
    raw_mobile = row.get("mobile_number", "")
    interested_exam = row.get("interested_exam", "")
    if not student_name or not raw_mobile or not interested_exam:
        raise ValueError("student_name, mobile_number, and interested_exam are required.")
    mobile = normalize_indian_mobile(raw_mobile)
    course = _resolve_course(row.get("course_code", ""))
    mode = (row.get("learning_mode", "") or Course.LearningMode.OFFLINE).lower()
    if mode not in dict(Course.LearningMode.choices):
        mode = Course.LearningMode.OFFLINE
    status = (row.get("status", "") or Enquiry.Status.NEW).lower()
    if status not in dict(Enquiry.Status.choices):
        status = Enquiry.Status.NEW
    Enquiry.objects.create(
        student_name=student_name,
        mobile_number=mobile,
        email=row.get("email", ""),
        interested_exam=interested_exam,
        preferred_course=course,
        learning_mode=mode,
        message=row.get("message", ""),
        status=status,
        internal_notes=row.get("internal_notes", ""),
        consent_given=True,
        consent_at=timezone.now(),
    )
    return "created"


def _import_payment_row(row: dict[str, str], user) -> str:
    student = _resolve_student(row.get("student_email_or_mobile", ""))
    course = _resolve_course(row.get("course_code", ""))
    total_fee = _parse_decimal(row.get("total_fee"))
    amount_paid = _parse_decimal(row.get("amount_paid"))
    if not student or not course or total_fee is None or amount_paid is None:
        raise ValueError("Valid student_email_or_mobile, course_code, total_fee, and amount_paid are required.")
    if total_fee <= 0 or amount_paid < 0 or amount_paid > total_fee:
        raise ValueError("Payment amounts must satisfy 0 <= amount_paid <= total_fee and total_fee > 0.")
    raw_method = (row.get("payment_method", "") or PaymentRecord.Method.CASH).strip().lower()
    method_aliases = {
        "upi": PaymentRecord.Method.UPI_OFFLINE,
        "online": PaymentRecord.Method.UPI_OFFLINE,
        "gpay": PaymentRecord.Method.GOOGLE_PAY,
        "googlepay": PaymentRecord.Method.GOOGLE_PAY,
        "google pay": PaymentRecord.Method.GOOGLE_PAY,
        "phone_pe": PaymentRecord.Method.PHONEPE,
        "phone pe": PaymentRecord.Method.PHONEPE,
        "offline": PaymentRecord.Method.CASH,
    }
    method = method_aliases.get(raw_method, raw_method)
    if method not in dict(PaymentRecord.Method.choices):
        method = PaymentRecord.Method.CASH
    raw_status = (row.get("status", "") or "").strip().lower()
    if raw_status in dict(PaymentRecord.Status.choices):
        status = raw_status
    else:
        status = PaymentRecord.Status.PARTIAL if amount_paid < total_fee else PaymentRecord.Status.PAID
    PaymentRecord.objects.create(
        student=student,
        course=course,
        enrolment=Enrolment.objects.filter(student=student, course=course).first(),
        total_fee=total_fee,
        amount_paid=amount_paid,
        payment_date=_parse_date(row.get("payment_date"), default=timezone.localdate()),
        payment_method=method,
        payment_reference=row.get("payment_reference", ""),
        status=status,
        notes=row.get("notes", ""),
        recorded_by=user,
    )
    return "created"


def _import_result_row(row: dict[str, str], user) -> str:
    student_name = row.get("student_name", "")
    exam_name = row.get("exam_name", "")
    rank_or_score = row.get("rank_or_score", "")
    year = _parse_int(row.get("year"))
    if not student_name or not exam_name or not rank_or_score or not year or year < 1900:
        raise ValueError("student_name, exam_name, rank_or_score, and a valid year (>= 1900) are required.")
    is_verified = _parse_bool(row.get("is_verified"), default=False)
    consent = _parse_bool(row.get("consent_obtained"), default=False)
    want_pub = _parse_bool(row.get("is_published"), default=False)
    PublishedResult.objects.create(
        student_name=student_name,
        exam_name=exam_name,
        rank_or_score=rank_or_score,
        year=year,
        course=_resolve_course(row.get("course_code", "")),
        remarks=row.get("remarks", ""),
        is_verified=is_verified,
        consent_obtained=consent,
        is_published=bool(want_pub and is_verified and consent),
    )
    return "created"


def _import_notice_row(row: dict[str, str], user) -> str:
    title = row.get("title", "")
    exam_name = row.get("exam_name", "")
    description = row.get("description", "")
    issuing_authority = row.get("issuing_authority", "")
    if not title or not exam_name or not description or not issuing_authority:
        raise ValueError("title, exam_name, description, and issuing_authority are required.")
    official_url = row.get("official_url", "")
    status = (row.get("status", "") or Notice.Status.ACTIVE).lower()
    if status not in dict(Notice.Status.choices):
        status = Notice.Status.ACTIVE
    want_verified = _parse_bool(row.get("is_verified"), default=bool(official_url))
    Notice.objects.create(
        title=title,
        exam_name=exam_name,
        description=description,
        issuing_authority=issuing_authority,
        official_url=official_url,
        notice_date=_parse_date(row.get("notice_date"), default=timezone.localdate()),
        deadline=_parse_date(row.get("deadline")),
        status=status,
        is_published=_parse_bool(row.get("is_published"), default=True),
        is_verified=bool(want_verified and official_url),
        created_by=user,
    )
    return "created"


def _import_alumni_row(row: dict[str, str], user) -> str:
    student_name = row.get("student_name", "").strip()
    exam_cleared = row.get("exam_cleared", "").strip()
    job_title = row.get("job_title", "").strip()
    passing_year = _parse_int(row.get("passing_year"))
    if not student_name or not exam_cleared or not job_title or not passing_year or passing_year < 1990:
        raise ValueError("student_name, passing_year (>= 1990), exam_cleared, and job_title are required.")

    raw_phone = row.get("phone_number", "").strip()
    phone = normalize_indian_mobile(raw_phone) if raw_phone else ""
    email = row.get("email", "").strip().lower()
    student_code = row.get("student_code", "").strip()

    linked_student = None
    if student_code:
        linked_student = StudentProfile.objects.filter(student_code__iexact=student_code).select_related("user").first()
    if not linked_student and email:
        linked_student = StudentProfile.objects.filter(user__email__iexact=email).select_related("user").first()
    if not linked_student and phone:
        linked_student = StudentProfile.objects.filter(mobile=phone).select_related("user").first()

    if linked_student:
        if not phone and linked_student.mobile:
            phone = linked_student.mobile
        if not email and linked_student.user_id:
            email = linked_student.user.email

    course = _resolve_course(row.get("course_code", ""))
    if not course and linked_student and linked_student.course_interest_id:
        course = linked_student.course_interest

    is_verified = _parse_bool(row.get("is_verified"), default=False)
    consent = _parse_bool(row.get("consent_obtained"), default=False)
    want_pub = _parse_bool(row.get("is_published"), default=False)
    is_featured = _parse_bool(row.get("is_featured"), default=False)

    existing = Alumni.objects.filter(student=linked_student).first() if linked_student else None
    if not existing:
        existing = Alumni.objects.filter(
            student_name__iexact=student_name,
            passing_year=passing_year,
            exam_cleared__iexact=exam_cleared,
        ).first()

    defaults = {
        "student": linked_student,
        "student_name": student_name,
        "phone_number": phone,
        "email": email,
        "course": course,
        "batch_label": row.get("batch_label", ""),
        "passing_year": passing_year,
        "exam_cleared": exam_cleared,
        "job_title": job_title,
        "organization": row.get("organization", ""),
        "job_category": row.get("job_category", ""),
        "rank_or_roll": row.get("rank_or_roll", ""),
        "testimonial_quote": row.get("testimonial_quote", ""),
        "is_verified": is_verified,
        "consent_obtained": consent,
        "is_published": bool(want_pub and is_verified and consent),
        "is_featured": is_featured,
        "submitted_by": user,
    }
    if existing:
        for k, v in defaults.items():
            setattr(existing, k, v)
        existing.save()
        return "updated"
    Alumni.objects.create(**defaults)
    return "created"


ROW_HANDLERS = {
    "students": _import_student_row,
    "courses": _import_course_row,
    "categories": _import_category_row,
    "faculty": _import_faculty_row,
    "batches": _import_batch_row,
    "enrolments": _import_enrolment_row,
    "enquiries": _import_enquiry_row,
    "payments": _import_payment_row,
    "results": _import_result_row,
    "notices": _import_notice_row,
    "alumni": _import_alumni_row,
}


def import_excel_for_module(module_key: str, uploaded_file, user) -> dict:
    """Parse an uploaded .xlsx file and import rows for the given module into the database."""
    spec = EXCEL_MODULES[module_key]
    handler = ROW_HANDLERS[module_key]

    filename = getattr(uploaded_file, "name", "")
    if not filename.lower().endswith(".xlsx"):
        return {"ok": False, "error": "Please upload a valid .xlsx Excel file (download the template first).", "created": 0, "updated": 0, "errors": []}

    try:
        wb = openpyxl.load_workbook(uploaded_file, read_only=True, data_only=True)
    except Exception as exc:
        return {"ok": False, "error": f"Unable to read Excel workbook: {exc}", "created": 0, "updated": 0, "errors": []}

    ws = wb["Import Data"] if "Import Data" in wb.sheetnames else wb.active
    try:
        rows_iter = ws.iter_rows(values_only=True)
        try:
            raw_headers = next(rows_iter)
        except StopIteration:
            return {"ok": False, "error": "The uploaded Excel sheet is empty.", "created": 0, "updated": 0, "errors": []}

        headers = [re.sub(r"[^a-z0-9_]", "", _clean_str(h).lower().replace(" ", "_")) for h in raw_headers]
        missing = [req for req in spec.required_columns if req not in headers]
        if missing:
            return {
                "ok": False,
                "error": f"Missing required column(s): {', '.join(missing)}. Please use the website's Excel template.",
                "created": 0,
                "updated": 0,
                "errors": [],
            }

        created_count = 0
        updated_count = 0
        row_errors: list[str] = []

        for row_num, raw_vals in enumerate(rows_iter, start=2):
            row_dict = {headers[idx]: _clean_str(raw_vals[idx]) if idx < len(raw_vals) else "" for idx in range(len(headers)) if headers[idx]}
            if not any(row_dict.values()):
                continue
            try:
                with transaction.atomic():
                    outcome = handler(row_dict, user)
                if outcome == "updated":
                    updated_count += 1
                else:
                    created_count += 1
            except Exception as exc:
                row_errors.append(f"Row {row_num}: {exc}")
    finally:
        wb.close()

    if created_count or updated_count:
        AuditLog.record(
            user,
            f"EXCEL_IMPORT_{module_key.upper()}",
            f"Imported Excel for {spec.title}: {created_count} created, {updated_count} updated, {len(row_errors)} skipped.",
            spec.title,
            module_key,
        )

    return {
        "ok": True,
        "created": created_count,
        "updated": updated_count,
        "errors": row_errors,
    }
