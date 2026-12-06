# AMBITION — Complete System Flowchart & Algorithms

This document details the end-to-end execution flows (Mermaid flowcharts) and step-by-step backend/frontend algorithms for **AMBITION Government Job Academy** (`Django 6.1`, `PostgreSQL / SQLite`, `Redis`, `Celery`).

---

## 1. Overall System Architecture Flowchart

```mermaid
flowchart TD
    U["User / Visitor Browser"] --> R["Django URL Router (config/urls.py)"]

    R --> PUB["Public Website (Courses, Syllabus PDFs, Notices, Results, Faculty, Admission)"]
    R --> AUTH["Portal Auth & Role Isolation (/accounts/)"]
    R --> STU["Student Portal (/student/)"]
    R --> FAC["Faculty Portal (/faculty/dashboard/)"]
    R --> ADM["Custom Admin Console (/dashboard/)"]

    AUTH --> DB[("PostgreSQL / SQLite ORM")]
    PUB --> DB
    STU --> DB
    FAC --> DB
    ADM --> DB

    ADM --> EX["Excel I/O Engine (openpyxl .xlsx)"]
    EX --> DB

    ADM --> MEDIA["Media Storage (Logos, Syllabus PDFs, Materials)"]
    STU --> MEDIA
    FAC --> MEDIA

    CELERY["Celery Beat & Worker (Asia/Kolkata)"] --> REDIS[("Redis Broker")]
    CELERY --> REM["Next-Day Class Reminder Engine"]
    CELERY --> MKT["Marketing Campaign Dispatcher"]
    REM --> DB
    MKT --> DB
```

---

## 2. Authentication & Strict Portal Isolation Algorithm

### 2.1 Flowchart

```mermaid
flowchart TD
    L["Login Request"] --> P{"Which Login Portal?"}
    P -->|"/accounts/login/"| STU_CHK{"User role == STUDENT?"}
    STU_CHK -->|"Yes"| STU_OK["Redirect to /student/dashboard/"]
    STU_CHK -->|"No"| FORBID1["403 Forbidden (Cross-Portal Isolation)"]

    P -->|"/accounts/admin-login/ (Unified Admin & Faculty)"| STAFF_CHK{"User role?"}
    STAFF_CHK -->|"SUPER_ADMIN / ADMIN / CONTENT / MARKETING"| ADM_OK["Redirect to /dashboard/"]
    STAFF_CHK -->|"FACULTY"| FAC_OK["Redirect to /faculty/dashboard/ (Limited Faculty Access)"]
    STAFF_CHK -->|"STUDENT"| FORBID2["403 Forbidden (Student Blocked)"]
```

### 2.2 Step-by-Step Algorithm (`accounts` + `faculty` + `core.permissions`)
1. Authenticate credentials using custom `User` model (`USERNAME_FIELD = "email"`).
2. Check user status (`is_active == True`); inactive accounts are rejected before session creation, and any active browser session attempting a `POST` login must log out first (`403` + `"Log Out Current Account First"`).
3. Enforce strict portal isolation (`login_view`, `admin_login_view`, `faculty_login_view`):
   - **Student Login (`/accounts/login/`)**: allows only `User.Role.STUDENT`; Admin, Staff, and Faculty receive HTTP `403 Forbidden`.
   - **Unified Admin & Faculty Login (`/accounts/admin-login/`, with `/accounts/faculty-login/` GET redirecting here)**: allows `SUPER_ADMIN`, `ADMIN`, `CONTENT_MANAGER`, `MARKETING_MANAGER`, and `FACULTY`; `STUDENT` accounts receive HTTP `403 Forbidden`. On successful login, Admin/Staff are routed to `/dashboard/`, while `FACULTY` users are routed strictly to `/faculty/dashboard/` with limited access to their assigned batches, sessions, attendance, and course resources (blocked `403` from `/dashboard/...`).
4. On every protected route, `@role_required(*allowed_roles)` verifies `request.user.is_authenticated` and `request.user.role in allowed_roles` (or `is_superuser`), returning `PermissionDenied` (`403`) on unauthorized access.
5. Initial Admin Registration (`/accounts/admin-register/`) creates `User(role=ADMIN)` linked to `Institution` (`sender_email`, `reply_to`) and automatically locks (`403`) & hides itself from `/accounts/admin-login/` once the first institute administrator is registered.

---

## 3. Admission Enquiry, WhatsApp Hand-off & Conversion Algorithm

### 3.1 Flowchart

```mermaid
flowchart TD
    V["Visitor Opens /admission/"] --> F["Fill Enquiry Form + Consent"]
    F --> VAL["Server-Side Validation & normalize_indian_mobile"]
    VAL -->|"Invalid"| ERR["Show Field Validation Errors"]
    VAL -->|"Valid"| SAVE["Create Enquiry + CommunicationConsent"]
    SAVE --> WA["Build Manual WhatsApp Draft Link (wa.me/...)"]
    WA --> CONF["Show Confirmation Page (Manual Send Notice)"]

    ADM["Admin Opens /dashboard/enquiries/"] --> CONV["Click Convert to Student"]
    CONV --> TXN["Atomic Transaction"]
    TXN --> USR["Get/Create Student User & StudentProfile"]
    USR --> ENR["Enrol in Selected Course & Batch (Optional)"]
    ENR --> FEE{"admission_fee > 0?"}
    FEE -->|"Yes"| PAY["Create ADMISSION_FEE PaymentRecord (PAID)"]
    FEE -->|"No"| LINK
    PAY --> LINK["Link converted_student + Set status = ADMITTED + AuditLog"]
```

### 3.2 Conversion Algorithm (`enquiries_manage_view` -> `convert_to_student`)
1. Validate student email uniqueness or resolve existing `User(role=STUDENT)` matched by `email`.
2. Inside `transaction.atomic()`:
   - Create `User(role=STUDENT)` (auto-generating temporary password if none supplied) and `StudentProfile` (`privacy_acknowledged_at` inherited from `enquiry.consent_at`).
   - Initialize `NotificationPreference.for_user(user)`.
   - If `convert_course_id` or `convert_batch_id` is chosen, call `_sync_student_course_and_batch(student, course, batch)` (verifying batch belongs to course; auto-resolving course from batch if only batch was selected).
   - If `admission_fee > 0` (pre-filled from `SiteSetting.default_admission_fee`), call `_record_admission_fee(...)` to create a `PaymentRecord` with:
     - `payment_plan = PaymentPlan.ADMISSION_FEE`
     - `coverage_label = "One-Time Admission Fee (Collected at Admission)"`
     - `payment_method` = chosen Online (`google_pay`, `phonepe`, `upi_offline`, `bank_transfer`) or Offline (`cash`, `cheque`)
     - `status = Status.PAID`
   - Update `enquiry.converted_student = student`, `enquiry.status = Enquiry.Status.ADMITTED`, transfer orphan `CommunicationConsent` records to `user`, and write an `AuditLog` entry.

---

## 4. Student Creation, Batch Sync & Bulk Excel Import Algorithm

### 4.1 Student Creation & Batch Sync (`_sync_student_course_and_batch`)
1. On Admin Student Create (`/dashboard/students/`, `action="create_student"`), pre-fill `admission_fee` from `SiteSetting.get_solo().default_admission_fee` if `> 0`.
2. Validate mobile number via `normalize_indian_mobile` (accepts 10-digit numbers starting `6–9` or `+91` prefixed).
3. Inside `transaction.atomic()`:
   - Create `User`, `StudentProfile`, and `NotificationPreference`.
   - Resolve `target_course = course or (batch.course if batch else None)`.
   - If `target_course` exists:
     - Reject cross-course mismatches (`batch.course_id != target_course.id`).
     - `Enrolment.objects.get_or_create(student=student, course=target_course, defaults={"batch": batch, "status": ACTIVE})`; if an enrolment already existed and `batch` is provided, update `enrolment.batch`.
   - Call `_record_admission_fee(...)` if `admission_fee > 0` (works even when `course=None`, displaying `"Institute Admission"` via `PaymentRecord.course_display`).

### 4.2 Bulk Excel `.xlsx` Template & Import (`core/excel_io.py`)
Supports **10 modules**: `students`, `courses`, `categories`, `faculty`, `batches`, `enrolments`, `enquiries`, `payments`, `results`, `notices`.
1. **Template Generation (`build_excel_template(module_key)`)**:
   - Creates `Import Data` sheet with styled navy header row (`spec.columns`), frozen header pane (`A2`), and sample data row.
   - Creates `Format Instructions` sheet listing required columns, allowed enum values, and formatting rules.
2. **Import Algorithm (`import_excel_for_module(module_key, uploaded_file, user)`)**:
   - Reads `"Import Data"` (or active) worksheet via `openpyxl`.
   - Maps column headers case-insensitively and validates that all `spec.required_columns` are present.
   - Processes each non-empty row inside a per-row `transaction.atomic()` savepoint so valid rows succeed cleanly while invalid rows record row-numbered error messages.
   - **Idempotency & Aliases**:
     - For `students`: matches existing student by email, syncs course/batch, and records `ADMISSION_FEE` only if `.filter(student=student, payment_plan=ADMISSION_FEE).exists()` is `False` (prevents duplicate admission fee on re-import).
     - For `payments`: normalizes method aliases (`gpay`/`googlepay` -> `google_pay`, `phonepe`/`phone_pe` -> `phonepe`, `upi`/`online` -> `upi_offline`, `offline` -> `cash`) and validates `0 <= amount_paid <= total_fee`.

---

## 5. Fee Settings, Unified Single-Form Control & Billing Window Algorithm

### 5.1 Unified Payments Control & Billing Flowchart

```mermaid
flowchart TD
    SET["Institute Settings (/dashboard/settings/ or /setup/)"] --> DEF["Save default_admission_fee & default_monthly_fee"]
    DEF --> FORM["Unified Payment Control Form (/dashboard/payments/)"]

    FORM --> MODE{"Selected Operation Mode"}
    MODE -->|"record_monthly"| MON["Select Student, Course, Start Month/Year, Months Count"]
    MON --> CALC["Live JS Calculator: Total Payable = Months * Monthly Fee"]
    CALC --> ALLOC["record_multi_month_payment()"]

    MODE -->|"save_record"| CUST["Admission Fee / Custom / Edit Receipt"]
    CUST --> PREF{"Plan == admission_fee?"}
    PREF -->|"Yes"| AUTOF["Auto-fill default_admission_fee (Course Optional)"]
    PREF -->|"No"| SAVEPR["Validate 0 <= paid <= total & Save PaymentRecord"]

    MODE -->|"generate_dues"| DUE["generate_monthly_dues() for 1 Student or All Enrolled"]
    DUE --> WIN["compute_month_billing_window(year, month, 25, 7)"]

    MODE -->|"settle_dues"| SETL["Load Pending Arrears Row -> settle_pending_monthly_dues()"]

    ALLOC --> RCPT["Create PaymentRecord (Online GPay/PhonePe/UPI or Offline Cash/Cheque)"]
    SAVEPR --> RCPT
    SETL --> RCPT
```

### 5.2 Collection Window Algorithm (`compute_month_billing_window`)
Given `(year, month, window_start_day=25, next_month_due_day=7)`:
1. Clamp `start_day = min(window_start_day, days_in_month(year, month))`.
   `window_start = date(year, month, start_day)` (last week of the fee month, e.g., **25 Jan 2026** for January).
2. Advance one calendar month (`if month == 12: (year + 1, 1) else (year, month + 1)`).
3. Clamp `end_day = min(next_month_due_day, days_in_month(next_year, next_month))`.
   `due_date = date(next_year, next_month, end_day)` (first week of the following month, e.g., **7 Feb 2026** for January).
4. Status evaluation as of `today`:
   - Window Open: `status in (PENDING, PARTIAL) and window_start_date <= today <= due_date`
   - Overdue Arrears: `status in (PENDING, PARTIAL) and today > due_date`

### 5.3 Multi-Month, Arrears & 1-Year Advance Allocation Algorithm (`record_multi_month_payment`)
1. Generate consecutive `(year, month)` list for `months_count` (1, 3–4 missed months, or 12+ months for 1-year advance) via `iter_billing_months`.
2. For each `(y, m)`, `get_or_create` a `MonthlyFeeSchedule` entry with its computed `(window_start, due_date)` and `fee_amount = monthly_fee`.
3. Compute `total_due` as sum of `entry.pending_amount` across unpaid/partial entries (falling back to `monthly_fee * months_count` if zero).
4. Determine `payment_plan` automatically:
   - `months_count >= 12` or (`pay_date < entry.window_start_date` and `months_count > 1`) -> `ANNUAL_ADVANCE`
   - `pay_date > entry.due_date` and `months_count > 1` -> `ARREARS_SETTLEMENT`
   - `months_count > 1` -> `MULTI_MONTH`
   - Otherwise -> `SINGLE_MONTH`
5. Reject overpayment (`if amount_paid > total_due: raise ValueError`), create the single `PaymentRecord`, and allocate `remaining = amount_paid` chronologically (FIFO) across each unpaid `MonthlyFeeSchedule`:
   - `alloc = min(remaining, entry.pending_amount)`
   - Update `entry.amount_paid += alloc`, `entry.payment_record = pr`, set `status = PAID` when `entry.amount_paid >= entry.fee_amount` (else `PARTIAL`), and decrement `remaining -= alloc`.

### 5.4 Combined Arrears Settlement Algorithm (`settle_pending_monthly_dues`)
1. Fetch all `MonthlyFeeSchedule` records for `(student, course)` with `status in (PENDING, PARTIAL)` ordered chronologically (`billing_year`, `billing_month`).
2. Sum `total_due = sum(e.pending_amount)`. Validate `0 < paid_val <= total_due`.
3. Create one `PaymentRecord` (`ARREARS_SETTLEMENT` if any entry is overdue, `coverage_label = "<First> - <Last> (N Months Arrears)"`) and allocate `paid_val` FIFO across pending entries.

### 5.5 Online vs Offline Desk Modes & Live Calculator
- **Offline Methods**: `cash`, `cheque` (`is_online_method == False`, `collection_mode == "Offline"`).
- **Online Desk Methods** (no external gateway checkout module required): `google_pay`, `phonepe`, `upi_offline`, `bank_transfer` (`is_online_method == True`, `collection_mode == "Online (Desk)"`).
- **Admin Dashboard Totals**: Sums `amount_paid` for `status in (PAID, PARTIAL)` partitioned by `ONLINE_METHODS` vs `OFFLINE_METHODS`, supporting `?mode=online` and `?mode=offline` filtering.
- **Unified Form Live Calculator (JS)**: Computes `Total Payable = months_count * monthly_fee` in real time as `months_count`, preset pills (`1/3/4/6/12`), `monthly_fee`, or `start_month/year` change, displaying the exact month span (`Jan 2026 - Dec 2026 (12 Months)`) and syncing `amount_paid` unless manually overridden.

---

## 6. Digital Syllabus (PDF-Only) & Study Material Access Algorithm

1. **Course Auto-Slug**: Leaving `slug` blank on course save generates a unique `slug` automatically (`slugify(title)` with collision suffixing).
2. **PDF Syllabus Versioning (`SyllabusVersion`)**:
   - Uploads enforce `.pdf` MIME/extension validation.
   - Public and Student views stream PDFs inline with `X-Frame-Options: SAMEORIGIN` and provide direct PDF download.
   - Supports switching between `PUBLISHED` (`Latest Published`, e.g., `v1.0`) and `ARCHIVED` (`Archived Version`, e.g., `v0.9`) versions; `DRAFT` versions are hidden from public/students.
3. **Topic Completion Tracking**: Enrolled students toggle topic completion via `/student/syllabus/<course_id>/toggle-topic/<topic_id>/` updating `StudentTopicProgress`.
4. **Material Download Guard (`materials/views.py`)**:
   - Public preview materials allow direct download; course-restricted materials verify active `Enrolment(student=student, course=material.course, status=ACTIVE)` (or staff/faculty ownership), otherwise raising HTTP `403`.

---

## 7. Timed Mock Test & Atomic Evaluation Algorithm

```mermaid
flowchart TD
    START["Student Starts Test"] --> ATT["Create TestAttempt (started_at, expires_at)"]
    ATT --> ANS["Student Selects Options / Marks for Review (save_answer_api)"]
    ANS --> EXP{"now >= expires_at?"}
    EXP -->|"Yes"| AUTO["Auto-Submit & Evaluate"]
    EXP -->|"No"| SUB["Manual Submit (submit_test_view)"]
    AUTO --> EVAL["evaluate_attempt (Atomic Lock)"]
    SUB --> EVAL
    EVAL --> RES["Result Scorecard (403 for Other Students)"]
```

1. **Answer Leak Prevention**: While `attempt.is_completed == False`, question payloads and APIs never expose `correct_option` or `explanation`.
2. **Atomic Evaluation (`assessments/services.py` -> `evaluate_attempt`)**:
   - Acquires row lock via `TestAttempt.objects.select_for_update()` inside `transaction.atomic()` and returns immediately if already completed (prevents duplicate submission scoring).
   - For each question ordered by `(display_order, id)`:
     - Unanswered -> `marks_awarded = 0.00`, `unanswered_count += 1`.
     - Exact match (`selected_option == q.correct_option`) -> `marks_awarded = q.marks`, `total_score += q.marks`, `correct_count += 1`.
     - Wrong option -> `neg = q.negative_marks or mock_test.default_negative_marks` (if `negative_marking_enabled`), `marks_awarded = -neg`, `total_score -= neg`, `incorrect_count += 1`.
   - `accuracy_percent = (correct_count / (correct_count + incorrect_count)) * 100` (0.00 if zero attempted).
   - `is_passed = (total_score >= mock_test.passing_marks)`.
   - Sets `status = AUTO_SUBMITTED` or `SUBMITTED` and computes `build_subject_breakdown(attempt)`.
3. **Result Privacy**: `attempt_result_view` verifies `attempt.student_id == request.user.student_profile.id` for student accounts (returning `403` to peers).

---

## 8. Automated Reminders & Consent-Gated Marketing Algorithms

### 8.1 Next-Day Class Reminder Engine (`notifications/services.py`)
1. Check `ReminderSetting.get_solo().is_enabled` (unless `force=True`); abort if disabled.
2. Compute `target_date = timezone.localdate() + timedelta(days=1)` (in `Asia/Kolkata`).
3. Query `ClassSession` where `session_date == target_date`, `status in (SCHEDULED, RESCHEDULED)`, `batch__is_active=True`, and `batch__is_archived=False` (cancelled sessions are excluded).
4. For each session:
   - Resolve institution `sender_email` / `from_email` via `resolve_institution_sender(course=session.batch.course)`.
   - Iterate over active enrolled students (`Enrolment.status == ACTIVE`, `student.is_active`, `user.is_active`).
   - For each enabled channel (`IN_APP`, `EMAIL`, `WHATSAPP`, `SMS`):
     - Check student `NotificationPreference` (`skipped_preference` if opted off).
     - Check uniqueness key `dedup_key = f"reminder:{student.id}:{session.id}:{channel}"` (`skipped_duplicate` if already logged).
     - Dispatch via channel provider (`get_provider(channel)`), recording real `SENT`, `SIMULATED` (when live WhatsApp/SMS credentials are absent), or `FAILED` (retriable from `/dashboard/reminders/`).

### 8.2 Marketing Campaign Engine (`marketing/services.py`)
1. `resolve_campaign_consents(campaign)` filters `CommunicationConsent.objects.filter(opted_out=False)` and channel flag (`allow_email` / `allow_whatsapp` / `allow_sms`).
2. Filters by `audience_segment` (`EXISTING_STUDENTS`, `PROSPECTIVE_ENQUIRIES`, `INTERESTED_ENQUIRIES`, `COURSE_SPECIFIC`, `SELECTED_BATCH`, `EXAM_INTEREST`) and deduplicates target addresses case-insensitively.
3. Dispatches per recipient via `CampaignRecipient` with opt-out unsubscribe support and simulation-mode honesty flags.

---

## 9. Website Setup, Branding & Settings Sync Algorithm

1. `/dashboard/setup/` (`ambition_setup_view`) divides institute configuration into **5 independent POST sections**:
   - `branding` (`SiteBrandingForm`: Institute Name, Tagline, Descriptor, Logo, Favicon)
   - `contact` (`SiteContactForm`: Phone, Email, WhatsApp digits normalized with `91` prefix, Address, Office Hours, Contact Verified)
   - `homepage` (`SiteHomepageContentForm`: Hero Title, Hero Subtitle, About Summary, About Mission)
   - `social` (`SiteSocialLinksForm`: YouTube, Telegram, Facebook URLs)
   - `fees` (`SiteFeeSettingsForm`: `default_admission_fee`, `default_monthly_fee`)
2. Saving any section runs `_sync_ambition_site_and_institution(request, updated_site)` to mark `is_setup_completed = True` (once phone & email are verified) and synchronize `Institution` sender contact fields used by email reminders and campaigns.
