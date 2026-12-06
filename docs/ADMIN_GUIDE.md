# AMBITION — Administrator & Staff Guide

## Accessing the Admin Console
- Custom Admin Console: `/dashboard/` (available to Super Admin, Administrator, Content Manager, and Marketing Manager according to role).
- Django Low-Level Admin: `/django-admin/` (Super Admin & Administrator).

## Daily Workflows
1. **Courses & Digital Syllabus**:
   - Create/publish courses under **Courses** (`/dashboard/courses/`). Only `is_published=True` courses appear publicly.
   - Build `Subject -> Chapter -> Topic` structures under **Syllabus** (`/dashboard/syllabus/`), upload syllabus PDFs, publish new versions, and archive older versions.
2. **Admission Enquiries & Conversion**:
   - Review incoming enquiries under **Enquiries** (`/dashboard/enquiries/`), assign staff, add internal notes, and click **Convert to Student** to create a student profile and enrolment directly.
3. **Batches & Class Timetable**:
   - Create batches under **Batches** (`/dashboard/batches/`) and schedule sessions under **Timetable** (`/dashboard/timetable/`).
4. **Payments & Receipts**:
   - Record manual/offline fee payments under **Payments** (`/dashboard/payments/`) and generate printable receipts.
5. **Truthfulness Controls**:
   - Faculty profiles, student results, and testimonials require explicit verification/consent flags before public visibility.
   - Replace demo site details under **Website Settings** (`/dashboard/settings/`) before launch.
