# AMBITION Government Job Academy — Complete User Manual

Welcome to the official **AMBITION** Coaching Institute Management & Student Learning Platform User Manual. This handbook covers every role and workflow across the **Public Website**, **Student Portal**, **Faculty Portal**, and **Admin Console**.

---

## 1. System Portals & Login URLs

| Portal / Role | Login URL | Dashboard URL | Who Can Access |
|---|---|---|---|
| **Public Website** | — | `/` | Anyone (Visitors & Prospective Students) |
| **Student Registration** | `/accounts/register/` | `/student/dashboard/` | New Students |
| **Student Login** | `/accounts/login/` (or `/login/`) | `/student/dashboard/` | Enrolled / Registered Students only |
| **Admin & Faculty Login** | `/accounts/admin-login/` (or `/admin/login/`) | `/dashboard/` (Admin/Staff) or `/faculty/dashboard/` (Faculty) | Super Admin, Administrator, Content/Marketing Manager, and Faculty (auto-routed by role; Faculty gets limited access) |
| **Admin Registration** | `/accounts/admin-register/` | `/dashboard/` | One-time initial Institute Admin registration (auto-hidden & locked once registered) |

> **Important Portal & Session Security Rules:**
> - Student accounts cannot log in through `/accounts/admin-login/` (**Admin & Faculty Login**), and Admin/Staff/Faculty accounts cannot log in through `/accounts/login/` (**Student Login**).
> - Registering a Student or Faculty member from the Admin Desk (`/dashboard/students/` or `/dashboard/faculty/`) **does not auto-login** that user. If someone is already logged in on a computer and wants to sign in with another account, they **must log out of the current session first** (using the **Log Out Current Account First** button shown on the portal page).

---

## 2. Public Visitor & Prospective Student Guide

1. **Explore Courses & Batches (`/courses/`):**
   - Browse published coaching courses, use the keyword search bar, view learning modes (`Offline`, `Online`, `Hybrid`), duration, and syllabus PDFs.
   - Switch between the **Latest Published** syllabus (e.g., `v1.0`) and **Archived Version** (e.g., `v0.9`) or click **Download Syllabus PDF**.
2. **View Verified Faculty, Results & Notices:**
   - `/faculty/` shows verified and published faculty members.
   - `/results/` displays verified student achievements with explicit consent.
   - `/exam-updates/` and `/current-affairs/` provide official recruitment notifications and current affairs notes.
   - `/test-series/` lets visitors view published mock test series previews.
3. **Submit an Admission Enquiry (`/admission/`):**
   - Enter Name, valid 10-digit Indian mobile number, email (optional), target exam, preferred course, learning mode, and communication consent.
   - After submission, a **Manual WhatsApp Hand-off** button (`wa.me/...`) opens a pre-filled enquiry message so you can send it manually if desired.

---

## 3. Student Portal User Manual (`/student/`)

After signing in at `/accounts/login/`, students land on `/student/dashboard/`.

1. **My Courses & Digital Syllabus (`/student/courses/`, `/student/syllabus/<id>/`):**
   - View enrolled courses and assigned batches.
   - Open the **Digital Syllabus PDF Viewer** inside the portal, download the PDF, and check off completed syllabus topics to track preparation progress.
2. **Batch Timetable & Attendance (`/student/timetable/`, `/student/attendance/`):**
   - View upcoming scheduled classes, timings, subject/topic, mode (`Offline` / `Online`), classroom hall or meeting link, and rescheduled/cancelled updates.
   - Open **My Attendance (`/student/attendance/`)** to track your Present, Late, Absent, Excused counts, overall attendance percentage (`%`), and class-by-class register history.
3. **Study Materials (`/student/materials/`):**
   - Download public notes and course-restricted PDFs/materials for courses where your enrolment is **Active**.
4. **Timed Mock Tests & Scorecards (`/student/tests-results/`):**
   - Click **Start Test** to open the timed exam interface.
   - Select options (`A`/`B`/`C`/`D`), use **Mark for Review**, navigate via the question palette, and click **Submit Test** before the countdown reaches zero (the system auto-submits when time expires).
   - View immediate scorecards showing **Obtained Marks**, **Negative Marking**, **Accuracy %**, **Subject-wise Breakdown**, and answer explanations.
5. **My Fee, Monthly Schedule & Receipts (`/student/payments/`):**
   - Check **Pending Monthly Arrears**, **Overdue Months**, your month-by-month **Collection Window** (e.g., `Jan 25 - Feb 7`), and **My Payment Receipts** (including `One-Time Admission Fee` and course receipts).
   - Click **View Receipt** to open and print (`Print Receipt`) your official fee receipt. Receipts show payment mode (`Online (Desk)` via Google Pay/PhonePe/UPI or `Offline` via Cash/Cheque).
6. **Class Reminders & Profile (`/student/notifications/`, `/student/profile/`):**
   - Toggle next-day class reminder channels (**In-App**, **Email**, **WhatsApp**, **SMS**) and update contact/academic profile details.

---

## 4. Faculty Portal User Manual

Click **Admin &amp; Faculty Login** in the website footer (`/accounts/admin-login/`) and sign in with your Faculty email. The unified login portal automatically routes **Faculty (`User.Role.FACULTY`)** accounts to `/faculty/dashboard/` with limited Faculty access (legacy `/accounts/faculty-login/` redirects here automatically).

Inside the **Faculty Portal (`/faculty/dashboard/`)**:
- View assigned **Batches** (`/faculty/batches/<id>/`) and enrolled student rosters.
- Mark daily **Student Attendance** (`Present`, `Absent`, `Late`, `Excused`) right inside each assigned batch page.
- Review and schedule **Class Sessions** for assigned batches only.
- Upload and manage **Study Materials** for assigned courses via **Resources** (`/faculty/resources/`).
- Admin Console (`/dashboard/...`), payment ledgers, student admissions, and unassigned batches remain restricted (`403 Forbidden`).

---

## 5. Administrator & Operations User Manual (`/dashboard/`)

### 5.1 First-Time Setup: Details, Logo & Fee Defaults
Admins can configure institute-wide identity and fees from either:
- **Website Settings (`/dashboard/settings/`):**
  - **Institute Fee Structure Defaults:** Set **Default One-Time Admission Fee (INR)** and **Default Monthly Tuition Fee (INR)** and click **Save Admission & Monthly Fees**. These values automatically pre-fill across Student Add, Enquiry Conversion, and Payments.
  - **Institute Site Settings & Logo:** Update institute name, tagline, logo, favicon, address, verified phone/email/WhatsApp, hero/about content, and social links.
- **Details & Logo Setup (`/dashboard/setup/`):**
  - Five independent sections (**1. Branding & Logo**, **2. Contact & WhatsApp**, **3. Homepage Hero & About**, **4. Social Media Links**, **5. Default Admission & Monthly Fees**) — each saves independently and updates the public site immediately.

### 5.2 Adding Students, Assigning Batches & Collecting Admission Fee (`/dashboard/students/`)
1. **Add Student Manually:**
   - Fill `Full Name`, `Email`, `Mobile`, optional `Course` and `Assigned Batch`.
   - **One-Time Admission Fee (INR)** is pre-filled from Institute Settings (edit if different, or enter `0` / leave blank to waive).
   - Choose **Admission Fee Payment Method** (`Offline — Cash`, `Online — Google Pay (GPay Desk)`, `Online — PhonePe (Desk)`, `Online — Other UPI / QR`, `Bank Transfer`, or `Cheque`) and optional **Reference** (e.g., GPay/PhonePe transaction ID).
   - Click **Create Student** — the student profile, active enrolment/batch, and **Admission Fee receipt** are created immediately (even if no course is selected yet, showing `"Institute Admission"` on the receipt).
2. **Batch Assignment:** Use the inline batch selector dropdown on any student row to assign/change their batch (`assign_batch`).

### 5.3 Enquiries & Converting to Student (`/dashboard/enquiries/`)
- Filter enquiries by keyword, status (`New`, `Contacted`, `Interested`, `Admitted`, `Closed`), or course.
- Assign staff, update internal notes, or edit enquiry fields.
- Under **Convert to Student**, select an optional Course & Batch, review the pre-filled **Admission Fee**, choose **Cash / Google Pay / PhonePe / UPI**, enter an optional reference, and click **Convert to Student** to admit the student and generate their Admission Fee receipt in one step.

### 5.4 Payments, Monthly Billing & Unified Control Form (`/dashboard/payments/`)
The Payments page uses **one Unified Payment Control Form** (`#unifiedPaymentForm`) on the left to control every fee operation, plus live **Offline (Cash/Cheque)** vs **Online (GPay/PhonePe/UPI)** collection totals and mode filters on the right.

1. **Monthly / Arrears / 1-Year Advance Mode (`Monthly / Advance` tab):**
   - Select **Student**, **Course**, **Start Month/Year**, and **Months** (or click quick preset buttons: `1 Month`, `3 Months`, `4 Months`, `6 Months`, `1 Year (12 Months)`).
   - **Monthly Fee** pre-fills from Institute Settings.
   - **Billing Window:** Defaults to `Window Opens Day = 25` (last week of fee month) and `Grace Due Day = 7` (first week of next month) — e.g., January fee is collected **25 Jan – 7 Feb**.
   - **Live Total Payable Amount Box (`#payableSummaryBox`):** Automatically calculates `Months × Monthly Fee`, shows the exact covered month range (e.g., `Aug 2026 - Jul 2027 (12 Months) × INR 850.00/month`), and pre-fills **Amount Paid Now** (you can lower it for partial payments).
   - Select **Payment Mode & Method** (`Cash`, `Google Pay`, `PhonePe`, `Other UPI / QR`, `Bank Transfer`, `Cheque`), add reference if online, and submit.
2. **Admission / Custom / Edit Receipt Mode (`Admission / Custom` tab):**
   - Select **Fee Plan** (`One-Time Admission Fee` auto-fills the configured Admission Fee and makes Course optional; or `Course / General Fee`), enter **Total Fee**, **Amount Paid**, **Status**, **Payment Method**, and save — or click **Edit** on any existing receipt row to load it here.
3. **Generate Monthly Dues Mode (`Generate Dues` tab):**
   - Select **Course**, leave **Student** blank for *all active enrolled students* (or pick one student), choose **Billing Month/Year**, confirm Monthly Fee & window (`25` / `7`), and generate pending monthly schedule entries.
4. **Settle Pending Arrears Mode (`Settle Arrears` tab):**
   - In the **Pending / Missed Months & Arrears** panel on the right, click **Load & Settle in Form** on any student row. The unified form switches to `Settle Arrears`, loads the student, course, and combined arrears total (e.g., 3–4 missed months), and settles them in one combined receipt.
5. **Printing Receipts:** Click **Receipt** on any row to open `/dashboard/payments/<id>/receipt/` and click **Print Receipt**.

### 5.5 Courses, PDF Syllabus, Batches & Timetable
- **Categories (`/dashboard/categories/`) & Courses (`/dashboard/courses/`):** Create categories and courses (`slug` auto-generates if left blank). Only `is_published=True` courses show publicly.
- **Digital Syllabus (`/dashboard/syllabus/`):** Upload **PDF-only** syllabus versions (`PUBLISHED` or `ARCHIVED`), and manage `Subject -> Chapter -> Topic` structures.
- **Batches (`/dashboard/batches/`), Timetable (`/dashboard/timetable/`) & Attendance (`/dashboard/attendance/`):** Create batches with timing/hall/online link, assign faculty, schedule `ClassSession` dates, and mark daily **Batch Attendance** with one-click `"Mark All Present"`, per-student remarks, and attendance history filters.

### 5.6 Mock Tests, Results, Notices & Automation
- **Mock Tests (`/dashboard/tests/`):** Create `MockTest` tests with duration, passing marks, negative marking settings, and add `Question` entries.
- **Verified Results (`/dashboard/results/`):** Publish results only when both **Verified** and **Consent Obtained** are checked.
- **Class Reminders (`/dashboard/reminders/`) & Notifications (`/dashboard/notifications/`):** Enable automated next-day reminders (default `Asia/Kolkata` schedule), customize templates, inspect `NotificationLog` delivery status (`SENT`, `SIMULATED`, `FAILED`), and retry failed deliveries.
- **Marketing Campaigns (`/dashboard/marketing/`):** Create email/WhatsApp/SMS campaigns targeted by segment (`Existing Students`, `Prospective Enquiries`, `Course Specific`, `Selected Batch`, `Exam Interest`). Recipients who opted out (`opted_out=True`) are strictly excluded.

### 5.7 Bulk Excel (`.xlsx`) Templates & Import
Every supported module (**Students**, **Courses**, **Categories**, **Faculty**, **Batches**, **Enrolments**, **Enquiries**, **Payments**, **Results**, **Notices**) includes a **Bulk Excel** toolbar:
1. Click **Download Excel Format (.xlsx)** to get the official workbook with `Import Data` headers and `Format Instructions`.
2. Fill your existing register records in Excel (for **Students**, optional `admission_fee` creates a one-time admission fee receipt without duplicating on re-import; for **Payments**, `payment_method` accepts `cash`, `google_pay`/`gpay`, `phonepe`, `upi_offline`/`upi`, `bank_transfer`, `cheque`).
3. Upload the `.xlsx` file via **Upload Excel to Database**. Invalid rows report exact row-level errors while valid rows import atomically.

---

## 6. Other Staff Roles (Content Manager & Marketing Manager)
- **Content Manager:** Accesses Courses, Categories, Syllabus, Materials, Notices, Current Affairs, Mock Tests, Results, Faculty directory, FAQs, and Testimonials under `/dashboard/`. Cannot access Student private records, Payments, or Super Admin Role Management.
- **Marketing Manager:** Accesses Enquiries, Marketing Campaigns, and Summary Reports (`/dashboard/reports/`). Cannot modify Courses/Tests or access Student academic/fee ledgers.

---

## 7. Quick Troubleshooting

| Issue | Resolution |
|---|---|
| `403 Forbidden` on login | Ensure you used the matching login portal (`/accounts/login/` for Students, `/accounts/faculty-login/` for Faculty, `/accounts/admin-login/` for Admins). |
| Reminders / Campaigns show `SIMULATED` | Live external WhatsApp Cloud API or SMS Gateway credentials are not configured in `.env`. Email uses configured SMTP / `Institution.sender_email`. |
| Monthly Fee / Admission Fee form starts empty | Configure defaults in `/dashboard/settings/` (**Institute Fee Structure Defaults**) or `/dashboard/setup/` (**Section 5**). |
| Cannot assign a student to a batch | Ensure the selected **Batch** belongs to the same **Course** as the student's enrolment. |
