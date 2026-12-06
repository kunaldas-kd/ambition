# AMBITION — User Roles & Permissions

All role restrictions are enforced server-side via `core/permissions.py` (`role_required`, `RoleRequiredMixin`) and per-object ownership checks.

| Role | Code | Permitted Areas | Restricted From |
|---|---|---|---|
| **Super Admin / Owner** | `super_admin` | Full access to all 20 admin modules, staff role management, site settings, Django Admin | — |
| **Administrator** | `admin` | Daily operations: students, courses, syllabus, batches, timetable, enquiries, enrolments, reminders, marketing, payments, reports | Modifying Super Admin privileges |
| **Content Manager** | `content_manager` | Courses, Categories, Syllabus, Study Materials, Exam Updates & Current Affairs, Faculty, Results, Website FAQs/Testimonials | Private student profiles, enrolments, payments, reminders, marketing campaigns |
| **Teacher / Faculty** | `faculty` | Faculty Portal (`/faculty/dashboard/`): assigned batches, student lists in assigned batches, batch timetable, course resource upload, batch test performance | Unassigned batches, admin settings, enquiries, payments, marketing |
| **Marketing Manager** | `marketing_manager` | Marketing Campaigns, Communication Consents, Reports (campaign & enquiry counts) | Private student academic profiles, test results, payments, class reminders |
| **Student** | `student` | Student Portal (`/student/dashboard/`): own enrolments, syllabi, timetable, materials, mock tests, own results, own receipts, communication preferences | Other students' records, admin console, faculty portal |
