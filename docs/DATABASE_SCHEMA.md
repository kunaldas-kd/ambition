# AMBITION — Database Schema

## Core Entities & Relationships
- **accounts.User** (`id`, `email` unique, `username`, `full_name`, `mobile_number`, `role`, `is_active`, `is_staff`, `date_joined`)
- **students.StudentProfile** (1:1 `User`, `student_code` unique, `full_name`, `mobile`, `privacy_acknowledged_at`, `is_active`)
- **courses.Category** (`name`, `slug` unique, `exams_covered`, `is_active`)
- **courses.Course** (FK `Category` `PROTECT`, `title`, `slug` unique, `duration`, `learning_mode`, `fee`, `show_fee_publicly`, `is_published`, `is_featured`, `is_active`)
- **courses.Subject** (FK `Course` `CASCADE`, unique `(course, name)`)
- **courses.SyllabusVersion** (FK `Course` `CASCADE`, `version_label`, `status` [draft/published/archived], `syllabus_pdf`, unique `(course, version_label)`)
- **courses.SyllabusChapter** (FK `SyllabusVersion` `CASCADE`, FK `Subject` `CASCADE`)
- **courses.SyllabusTopic** (FK `SyllabusChapter` `CASCADE`)
- **faculty.FacultyProfile** (optional 1:1 `User` `SET_NULL`, M2M `Course`, `is_verified`, `is_published`)
- **academics.Batch** (FK `Course` `PROTECT`, `code` unique, M2M `FacultyProfile`, `start_date`, `end_date`, `is_active`, `is_archived`)
- **academics.ClassSession** (FK `Batch` `CASCADE`, FK `Subject` `PROTECT`, FK `FacultyProfile` `SET_NULL`, `session_date`, `start_time`, `end_time`, `status`)
- **students.Enrolment** (FK `StudentProfile` `CASCADE`, FK `Course` `PROTECT`, FK `Batch` `SET_NULL`, unique `(student, course)`)
- **admissions.Enquiry** (FK `Course` `SET_NULL`, FK `User` `SET_NULL`, FK `StudentProfile` `SET_NULL`, `consent_at`, `status`)
- **materials.Material** (FK `Course`/`Subject`/`Category` `SET_NULL`, `is_public`, `is_active`)
- **notices.Notice** & **notices.CurrentAffairsArticle**
- **assessments.MockTest**, **Question** (`correct_option` server-side only), **TestAttempt**, **Answer** (unique `(attempt, question)`)
- **results.PublishedResult** (`is_verified`, `consent_obtained`, `is_published`)
- **notifications.ReminderSetting**, **NotificationPreference** (1:1 `User`), **NotificationTemplate**, **NotificationLog** (`dedup_key` unique)
- **marketing.CommunicationConsent** (`unsubscribe_token` UUID unique, `opted_out`), **MarketingCampaign**, **CampaignRecipient** (unique `(campaign, recipient_address)`)
- **payments.PaymentRecord** (FK `StudentProfile` `PROTECT`, FK `Course` `PROTECT`, `receipt_number` unique)
- **core.SiteSetting**, **FAQ**, **Testimonial**, **AuditLog**
