# AMBITION — Automated Test Report

**Execution Command:** `.\.venv\Scripts\python.exe manage.py test tests -v 2`  
**Result:** `Ran 35 tests in 40.567s — OK` (0 failures, 0 errors, 0 skipped)  
**Static Assets Check:** `manage.py collectstatic --noinput` (`132 static files copied`)  
**Production Security Check:** `DJANGO_ENV=production python manage.py check --deploy` — Passed all HTTPS, HSTS, CSRF, Session, and `DEBUG=False` checks.

## Executed Test Coverage

| Test Module | Test Case | Status | Scope Verified |
|---|---|---|---|
| `tests.test_public_website` | `test_all_public_pages_render_ok` | Pass | All 16 public routes return HTTP 200 |
| `tests.test_public_website` | `test_custom_404_page` | Pass | Unknown route returns HTTP 404 |
| `tests.test_public_website` | `test_course_search_and_no_results_state` | Pass | Keyword search & empty-state message |
| `tests.test_public_website` | `test_truthfulness_unpublished_and_unverified_records_hidden` | Pass | Unpublished courses & unverified/unconsented faculty/results/testimonials hidden |
| `tests.test_public_website` | `test_admission_enquiry_validation_and_whatsapp_draft` | Pass | Server-side validation, DB save, WhatsApp draft URL & manual-send wording |
| `tests.test_public_website` | `test_material_download_permissions` | Pass | Public vs enrolled-only file download enforcement |
| `tests.test_auth_and_roles` | `test_student_registration_and_login_flow` | Pass | Student registration, profile/consent creation, logout, invalid login rejection, `/login/`, `/register/`, `/admin/` |
| `tests.test_auth_and_roles` | `test_cross_portal_login_isolation` | Pass | Blocks Student on Admin/Faculty login and blocks Admin/Super Admin/Content/Marketing/Faculty on Student login |
| `tests.test_auth_and_roles` | `test_unified_admin_faculty_login_and_limited_faculty_access` | Pass | Unified Admin & Faculty login (`/accounts/admin-login/` placed in website footer), role-based routing (`Admin -> /dashboard/`, `Faculty -> /faculty/dashboard/` with limited access), and Student blocked (`403`) |
| `tests.test_auth_and_roles` | `test_admin_desk_registration_does_not_auto_login_and_requires_admin_logout_first` | Pass | Admin creating Student/Faculty from Admin Desk preserves Admin session (no auto-login); Student/Faculty login & registration require logging out Admin first (`403` + `"Log Out Current Account First"`) |
| `tests.test_auth_and_roles` | `test_admin_registration_disappears_once_institute_registered` | Pass | One-time Admin Registration (`/accounts/admin-register/`) disappears from `/accounts/admin-login/` and locks (`403`) once the institute administrator registers |
| `tests.test_auth_and_roles` | `test_faculty_creation_requires_mandatory_email_and_password` | Pass | Enforces mandatory Faculty Email ID & Password (`min_length=6`) when adding Faculty on `/dashboard/faculty/`, keeps password optional on edit, and verifies Faculty login via `/accounts/admin-login/` |
| `tests.test_automation` | `test_admin_registration_sets_institution_sender_email_for_reminders_and_campaigns` | Pass | Institution Admin registration sets `sender_email` & `reply_to` for reminders and marketing campaigns |
| `tests.test_auth_and_roles` | `test_role_based_access_enforcement` | Pass | Backend RBAC across Student, Content Manager, Marketing Manager, Faculty, Super Admin |
| `tests.test_syllabus_and_operations` | `test_digital_syllabus_hierarchy_and_version_switching` | Pass | Course -> Subject -> Chapter -> Topic, v1.0/v0.9 switching, PDF download |
| `tests.test_syllabus_and_operations` | `test_enquiry_conversion_to_student_and_payment_receipt_privacy` | Pass | Enquiry-to-student conversion, fee balance calculation, student receipt isolation (403) |
| `tests.test_syllabus_and_operations` | `test_payment_form_validation_and_course_auto_slug_crud` | Pass | Overpayment validation rejection, payment creation/filtering, auto-slug course creation |
| `tests.test_syllabus_and_operations` | `test_monthly_billing_window_arrears_and_one_year_advance` | Pass | Monthly collection window (25th last week to 7th next month), missed 4-month arrears settlement, 12-month (1-year) advance payment, receipt & student fee ledger |
| `tests.test_syllabus_and_operations` | `test_one_time_admission_fee_collected_on_student_add_convert_and_excel` | Pass | One-time Admission Fee collected on Student creation (with/without course), Enquiry conversion, and Excel bulk import (idempotent), plus `"Institute Admission"` receipt & portal rendering |
| `tests.test_syllabus_and_operations` | `test_online_and_offline_desk_payment_methods_gpay_phonepe_cash` | Pass | Online (Google Pay / PhonePe / UPI / Bank Transfer at desk, no gateway module) & Offline (Cash / Cheque) across Student add, Enquiry convert, Monthly collection, mode filter (`?mode=online`/`offline`), receipts & Student Portal |
| `tests.test_syllabus_and_operations` | `test_institute_fee_settings_prefill_and_unified_payment_form` | Pass | Institute Settings & Setup fee defaults (`default_admission_fee`, `default_monthly_fee`), auto pre-fill in Students/Enquiries/Payments, Unified single-form Payment Control workflow (`#unifiedPaymentForm`), and live Total Payable Amount box (`#payableSummaryBox`) |
| `tests.test_syllabus_and_operations` | `test_attendance_system_admin_faculty_and_student_isolation` | Pass | Daily Batch Attendance (`StudentAttendance`) marked by Admin (`/dashboard/attendance/`) and assigned Faculty (`/faculty/batches/<id>/`), plus isolated Student Attendance summary (`/student/attendance/`) |
| `tests.test_syllabus_and_operations` | `test_syllabus_pdf_only_upload_and_student_viewer` | Pass | Admin PDF-only syllabus upload (`SyllabusVersion`), inline PDF streaming (`X-Frame-Options: SAMEORIGIN`), PDF download, and student/public PDF-only viewer |
| `tests.test_syllabus_and_operations` | `test_website_excel_templates_and_bulk_imports` | Pass | Website-provided `.xlsx` template downloads (10 modules) and bulk Excel imports (`courses`, `students`, `payments`, `enquiries`, `faculty`, `results`, `notices`) with RBAC enforcement |
| `tests.test_syllabus_and_operations` | `test_admin_full_edit_capabilities_across_website` | Pass | Admin Edit flows across SiteSetting (Hero/About/Branding), FAQs, Testimonials, Syllabus Versions, Students, Enrolments, Enquiries, Notices, Current Affairs, Mock Tests, Questions, Results, Templates, and Campaigns |
| `tests.test_automation` | `test_next_day_reminder_matching_deduplication_and_simulation_honesty` | Pass | Next-day class matching, preference check, `dedup_key` duplicate prevention, simulation status |
| `tests.test_automation` | `test_cancelled_session_not_reminded_and_retry_failed` | Pass | Cancelled sessions excluded; failed log retry succeeds |
| `tests.test_automation` | `test_celery_beat_dispatch_respects_enabled_flag` | Pass | Celery Beat task skips when reminders are disabled |
| `tests.test_automation` | `test_marketing_consent_opt_out_and_duplicate_prevention` | Pass | Segment filtering, opt-out exclusion, simulation mode, duplicate prevention, unsubscribe endpoint |
| `tests.test_assessments` | `test_correct_answers_not_leaked_and_scoring_with_negative_marking` | Pass | Correct answers protected during attempt, negative marking math, duplicate submit blocked, peer result 403 |
| `tests.test_assessments` | `test_expired_attempt_auto_submits` | Pass | Expired attempt auto-submits and evaluates |
| `tests.test_portals_and_templates` | `test_student_portal_pages_render_ok` | Pass | All 9 Student Portal routes render HTTP 200 |
| `tests.test_portals_and_templates` | `test_faculty_portal_pages_render_ok` | Pass | All 3 Faculty Portal routes render HTTP 200 |
| `tests.test_portals_and_templates` | `test_all_20_admin_dashboard_routes_render_ok` | Pass | All 20 Admin Dashboard sidebar routes render HTTP 200, `/admin/` & `?q=` search |
| `tests.test_portals_and_templates` | `test_ambition_details_and_logo_upload_setup` | Pass | Uploading AMBITION logo & institute details via `/dashboard/setup/` updates `SiteSetting` and renders logo in navbar |

## Notes on Environment Scope
- Tests ran against Django's in-memory SQLite test database with `CELERY_TASK_ALWAYS_EAGER=True` and `locmem` email backend; external WhatsApp Cloud API and SMS Gateway calls ran in Simulation Mode because live API credentials are not configured in `.env`.
- Browser visual width checks (`360px`, `390px`, `768px`, `1024px`, `1440px`) and live PostgreSQL/Redis Docker daemon runs should be verified when starting the Docker Compose stack or local server.
