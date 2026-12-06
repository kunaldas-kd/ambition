# AMBITION — Marketing & Promotional Automation Guide

## Privacy & Consent Architecture
- Marketing consent is stored in `marketing.CommunicationConsent` — completely separate from academic `NotificationPreference`.
- Contacts with `opted_out=True` or `allow_<channel>=False` are **strictly excluded** from campaign targeting.
- Every campaign message includes an unsubscribe link (`/marketing/opt-out/<unsubscribe_token>/`).

## Campaign Lifecycle
1. **Create**: Choose one of 10 campaign types (New Batch Admission, New Course Launch, Free Demo Class, Admission Deadline, Special Offers, Upcoming Mock Tests, Exam Prep, Festival Greetings, Course Promotion, Enquiry Follow-up), select an audience segment, choose Email/WhatsApp/SMS, and compose the message.
2. **Preview & Test**: Inspect eligible opted-in recipient count and send a test message to your own address/number.
3. **Schedule / Execute / Pause / Cancel**:
   - Set `scheduled_for` to let Celery Beat (`process_due_campaigns`) run automatically, or execute immediately from `/dashboard/marketing/`.
   - **Simulation Mode**: When external SMTP/WhatsApp/SMS API credentials are not configured (or when clicking **Run Simulation**), deliveries are logged as `Simulated (Dry Run)` and the campaign is tagged `is_simulation=True`.
4. **Duplicate Send Prevention**: Enforced via unique constraint `(campaign, recipient_address)` on `CampaignRecipient`.
