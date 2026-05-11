# CRM Review Implementation Plan

**Meeting**: CRM REVIEW — May 8, 2026
**Client**: Michelle Lago (Admissions Director), Sheldon Goldstein (Operations)
**Team**: Benjamin Castro, Horacio Monteiro, Kyle Ingram, Kevin Trujillo

---

## Table of Contents

1. [Merge Prospects into Single Workspace](#1-merge-prospects-into-single-workspace)
2. [Disable Delete — Enforce Disposition](#2-disable-delete--enforce-disposition)
3. [VOB Queue — 6-Stage Workflow](#3-vob-queue--6-stage-workflow)
4. [VOB — PDF Generation & Auto-Parse](#4-vob--pdf-generation--auto-parse)
5. [VOB — Biller External User Role](#5-vob--biller-external-user-role)
6. [Insurance Form Field Changes](#6-insurance-form-field-changes)
7. [Notification & Email Triggers](#7-notification--email-triggers)
8. [Welcome Letters & Admin Alerts](#8-welcome-letters--admin-alerts)
9. [Refer Out Feature](#9-refer-out-feature)
10. [Pitch Notes](#10-pitch-notes)
11. [Custom Stage Names](#11-custom-stage-names)
12. [Internal Messaging Email on @Mention](#12-internal-messaging-email-on-mention)

---

## 1. Merge Prospects into Single Workspace

### What Was Requested

Michelle wants ONE workspace, not two. She hated the Salesforce lead/opportunity split. Everything should be a "lead" (or whatever it's called) with stages handling progression. No separate "Prospects" landing zone.

> *"The biggest thing I wanted was to have opportunities in my world shouldn't have even existed. It should have just been leads."* — Michelle

Multiple admits for the same person = separate records (episodes).

### Current State

**Frontend (11 nav tabs):**
```
Home | Prospects | My Prospects | Contacts | VOB Queue | Calendar | Dashboards | Reports | Activity | Import | Settings
```

- `Prospects` tab → `Opportunities.tsx` — Kanban/list view of ALL pipeline records
- `My Prospects` tab → `MyLeads.tsx` — Activity-bucketed personal view
- `ProspectDetail.tsx` (aka `OpportunityDetail`) — Detail page with stages

**Backend:**
- `CRMEnhancement` model serves BOTH prospects (status='prospect') and pipeline records
- `prospects.py` has a `POST /prospects/{id}/convert` endpoint that changes status from 'prospect' → 'new'
- `leads.py` is the primary CRUD router for all CRMEnhancement records

**The Problem:**
- Currently, CTM webhook creates records with `status='prospect'` (pre-pipeline)
- User must manually "Convert to Opportunity" before the record enters the kanban pipeline
- Michelle's team doesn't want this extra step — calls should flow directly into the pipeline with stages

### Implementation Plan

#### A. Backend Changes

**File: `app/routes/crm/ctm_lead_sync.py`**
- When a new lead is created from a CTM webhook, set `status='new'` instead of `status='prospect'`
- This makes every inbound call immediately appear in the pipeline

**File: `app/routes/crm/prospects.py`**
- Keep the `convert` endpoint for SaaS clients that DO want the prospect→opportunity flow
- No deletions — this is a per-org behavioral toggle

**File: `app/models/sqlalchemy_models.py`**
- No schema changes needed — CRMEnhancement already handles both flows
- The `status` field is free-text, not enum-constrained

**File: `app/core/config.py` or org settings**
- Add per-org config flag: `skip_prospect_stage` (boolean, default False)
- When True: CTM webhook sets status='new', "Convert to Opportunity" button is hidden
- When False: Current behavior preserved for other SaaS clients

#### B. Frontend Changes

**File: `Front_End_UI/clearpath-ui/src/components/crm/CRMLayout.tsx`**
- Conditionally hide the `Prospects` tab if org has `skip_prospect_stage=True`
- Rename `My Prospects` → something like `My Pipeline` or `My Leads` (per client preference)
- OR: Keep both tabs but both point to the same pipeline view (all records, not just status='prospect')

**File: `Front_End_UI/clearpath-ui/src/pages/Opportunities.tsx`**
- This already shows pipeline records (not just prospects) — no major changes
- Remove the "Convert to Opportunity" button when `skip_prospect_stage=True`
- All inbound calls will already appear here since they'll have `status='new'`

**File: `Front_End_UI/clearpath-ui/src/pages/ProspectDetail.tsx`**
- Hide the "Convert to Opportunity" action button when org flag is set
- The detail page already handles pipeline records, so no structural changes needed

**File: `Front_End_UI/clearpath-ui/src/pages/MyLeads.tsx`**
- No changes — this page shows "my assigned" records regardless of how they entered the pipeline

#### C. Multi-Admit (Episodes)

**Already supported.** Dedup logic in CTM webhook matches by phone hash. If the same person calls again:
- If an active record exists → updates `last_activity_at`, adds a call note
- If the previous record is closed (admitted/lost) → creates a NEW record (new episode)
- Multiple records for the same person is the expected behavior

#### D. Effort Estimate

- Backend: ~2 hours (org config flag + CTM webhook change)
- Frontend: ~3 hours (conditional tab hiding + button hiding)
- Testing: ~2 hours (verify CTM flow, verify existing SaaS clients unaffected)

---

## 2. Disable Delete — Enforce Disposition

### What Was Requested

Michelle: *"I don't want to delete them... if a lead source is giving us 50 calls and 20 are wrong, there's no way to track that."*

Keep all records. Disposition them (spam, wrong number, not qualified) instead of deleting.

### Current State

**Backend:**
- `DELETE /crm/leads/{lead_id}` — Soft delete (sets `is_deleted=True`)
- `DELETE /crm/leads/bulk` — Bulk soft delete (admin only)
- `POST /crm/leads/{lead_id}/restore` — Restore soft-deleted

**Frontend:**
- `ProspectDetail.tsx` has a Trash2 icon delete button
- `Opportunities.tsx` bulk actions include "Delete"
- `MyLeads.tsx` does NOT have delete in bulk actions

**Disposition field:**
- `CRMEnhancement.disposition` exists (String(100), free-text)
- No picklist validation — free-text field
- Disposition values currently come from CTM mapping (contacted, left_voicemail, no_answer, etc.)

### Implementation Plan

#### A. Backend Changes

**File: `app/routes/crm/leads.py`**
- Add per-org config check: `disable_lead_delete` (boolean)
- When True: `DELETE /crm/leads/{lead_id}` returns `403 Forbidden` with message "Deletion disabled for this organization. Use disposition instead."
- Bulk delete also blocked
- Restore endpoint remains available (for previously deleted records)

**File: `app/routes/crm/picklists.py`**
- Seed default disposition picklist values for this org:
  - `spam` — Spam/robocall
  - `wrong_number` — Wrong number
  - `not_qualified` — Not qualified (wrong service type)
  - `duplicate` — Duplicate record
  - `no_answer` — No answer
  - `left_voicemail` — Left voicemail
  - `contacted` — Contacted
  - `not_interested` — Not interested
  - `callback_scheduled` — Callback scheduled
  - `appointment_set` — Appointment set
  - `admitted` — Admitted

#### B. Frontend Changes

**File: `Front_End_UI/clearpath-ui/src/pages/ProspectDetail.tsx`**
- Hide delete button (Trash2 icon) when org has `disable_lead_delete=True`
- Ensure disposition dropdown is prominent in the detail header or status section

**File: `Front_End_UI/clearpath-ui/src/pages/Opportunities.tsx`**
- Remove "Delete" from bulk actions dropdown when flag is set
- Keep other bulk actions (Change Status, Send Email, Assign Label)

**File: `Front_End_UI/clearpath-ui/src/components/crm/CreateLeadModal.tsx`**
- Disposition dropdown already exists — ensure it uses org-specific picklist values

#### C. Effort Estimate

- Backend: ~1 hour (config flag + guard on delete endpoints + seed dispositions)
- Frontend: ~1 hour (conditional hide of delete buttons)
- Testing: ~30 min

---

## 3. VOB Queue — 6-Stage Workflow

### What Was Requested

Replace the current 4-status VOB workflow with 6 stages:

| # | Stage | Description | Notification |
|---|-------|-------------|-------------|
| 1 | **Sent** | VOB request sent to billing company | Email to biller |
| 2 | **In Progress** | Biller actively working (on phone with insurance) | Notify managers |
| 3 | **Pending Approval** | Biller completed, uploaded PDF, awaiting manager | Notify everyone |
| 4 | **Approved** | Manager approved (insurance OK but no upfront funds) | Notify assigned rep |
| 5 | **Approved with Funds** | Manager approved with confirmed financial backing | Notify assigned rep |
| 6 | **Denied** | Manager denied | Notify assigned rep |

### Current State

**Backend (`CRMVOBRecord`):**
```
Statuses: working | pending_approval | complete | denied | expired
```

**Frontend (`VOBDashboard.tsx`):**
```
Kanban columns: Working | Pending Approval | Complete | Denied | Expired
```

**Frontend (`VOBDetailDrawer.tsx`):**
- Status=Working → buttons: "Mark Complete", "Submit for Approval", "Deny"
- Status=Pending Approval → buttons: "Approve", "Deny"
- Status=Complete/Denied → button: "Reopen VOB"

### Implementation Plan

#### A. Database Migration

**New Alembic migration: `161_vob_status_expansion.py`**

No schema change needed — `status` is String, not enum. But update the API validation regex:

**File: `app/routes/crm/vob_records.py`**
- Update status validation pattern:
  ```
  OLD: ^(working|complete|denied|pending_approval|expired)$
  NEW: ^(sent|in_progress|pending_approval|approved|approved_with_funds|denied|expired)$
  ```
- Map old → new for backward compatibility:
  - `working` → `in_progress` (or keep `working` as alias)
  - `complete` → `approved` (semantic change)

**Data migration** for existing VOB records:
```sql
UPDATE crm_vob_records SET status = 'in_progress' WHERE status = 'working';
UPDATE crm_vob_records SET status = 'approved' WHERE status = 'complete';
```

#### B. Backend Notification Triggers

**File: `app/routes/crm/vob_records.py`**

Add notification firing on each status transition:

```python
# Status transition notifications
if old_status != new_status:
    if new_status == 'sent':
        # Email to billing company user
        notify_biller(vob_record, db)
    elif new_status == 'in_progress':
        # Notify managers that biller started
        notify_managers(org_id, 'vob_in_progress', vob_record, db)
    elif new_status == 'pending_approval':
        # Notify everyone that VOB is ready for review
        notify_all_assigned(org_id, 'vob_pending_approval', vob_record, db)
    elif new_status in ('approved', 'approved_with_funds'):
        # Notify assigned rep(s)
        notify_lead_owner(vob_record.lead_id, 'vob_approved', vob_record, db)
    elif new_status == 'denied':
        # Notify assigned rep(s)
        notify_lead_owner(vob_record.lead_id, 'vob_denied', vob_record, db)
```

**File: `app/services/crm_notification_service.py`**
- Add new event types: `vob_sent`, `vob_in_progress`, `vob_pending_approval`, `vob_approved`
- Set default preferences: all high-priority (in_app + email)

#### C. Frontend — VOB Dashboard

**File: `Front_End_UI/clearpath-ui/src/pages/VOBDashboard.tsx`**

Update kanban columns from 5 → 6:
```typescript
// OLD
const VOB_STATUSES = ['working', 'pending_approval', 'complete', 'denied', 'expired'];

// NEW
const VOB_STATUSES = [
  { key: 'sent',                 label: 'Sent',                icon: Send,          color: 'blue'   },
  { key: 'in_progress',         label: 'In Progress',         icon: Clock,         color: 'amber'  },
  { key: 'pending_approval',    label: 'Pending Approval',    icon: AlertCircle,   color: 'orange' },
  { key: 'approved',            label: 'Approved',            icon: CheckCircle,   color: 'green'  },
  { key: 'approved_with_funds', label: 'Approved w/ Funds',   icon: DollarSign,    color: 'emerald'},
  { key: 'denied',              label: 'Denied',              icon: XCircle,       color: 'red'    },
];
```

Update metrics bar from 5 → 6 KPI tiles.
Update filter dropdown with new status values.

#### D. Frontend — VOB Detail Drawer

**File: `Front_End_UI/clearpath-ui/src/components/crm/VOBDetailDrawer.tsx`**

Update action buttons per status:

| Current Status | Available Actions |
|---------------|-------------------|
| `sent` | "Mark In Progress" |
| `in_progress` | "Submit for Approval", "Deny" |
| `pending_approval` | "Approve", "Approve with Funds", "Deny" |
| `approved` | "Reopen" |
| `approved_with_funds` | "Reopen" |
| `denied` | "Reopen" |

The drawer already has "Mark Complete" and "Submit for Approval" buttons — rename and rewire:
- "Mark Complete" → "Submit for Approval" (moves to `pending_approval`)
- "Approve" modal → add radio: "Approved" vs "Approved with Funds"
- Add "Mark In Progress" button for `sent` status

#### E. Effort Estimate

- Backend: ~3 hours (status validation, migration, notification wiring)
- Frontend VOBDashboard: ~3 hours (columns, filters, metrics)
- Frontend VOBDetailDrawer: ~2 hours (button logic, status badges)
- Testing: ~2 hours
- **Total: ~10 hours**

---

## 4. VOB — PDF Generation & Auto-Parse

### What Was Requested

Two features:
1. **Generate PDF** from VOB fields (deductible, OOP, copay, etc.) so billers can download and send to facilities
2. **Auto-parse uploaded PDF** from billing company → extract fields into VOB record

### Current State

- VOB fields exist on both `CRMVOBRecord` (biller review) and `CRMEnhancement` (B.E.N. auto-sync)
- File upload via `CRMLeadFile` model (S3-backed)
- No PDF generation or PDF parsing exists

### Implementation Plan

#### A. PDF Generation (Priority — simpler)

**New file: `app/services/vob_pdf_service.py`**

Use `reportlab` or `weasyprint` to generate a branded VOB summary PDF:

```python
def generate_vob_pdf(vob_record: CRMVOBRecord, lead: CRMEnhancement) -> bytes:
    """Generate a downloadable VOB verification PDF from CRM fields."""
    # Template sections:
    # 1. Patient Info: name, DOB, gender, phone
    # 2. Insurance: payer, member ID, group #, subscriber, employer
    # 3. Benefits: deductible, deductible met, OOP max, OOP met, copay, coinsurance
    # 4. Coverage: active/inactive, plan type, prior auth required
    # 5. Notes: biller notes, approval notes
    # 6. Metadata: verified by, verification date, facility
    return pdf_bytes
```

**New endpoint: `GET /crm/leads/{lead_id}/vobs/{vob_id}/pdf`**
- Returns PDF as `StreamingResponse` with `content-type: application/pdf`
- Filename: `VOB_{patient_name}_{date}.pdf`

**Frontend: `VOBDetailDrawer.tsx`**
- Add "Download PDF" button in footer (available at any status)
- Opens PDF in new tab or triggers download

**Blocking dependency:** Need VOB form layout from client (coming via WhatsApp). Can build generic template first, customize later.

#### B. PDF Auto-Parse (Lower priority — more complex)

**New file: `app/services/vob_pdf_parser.py`**

Use `pdfplumber` or `PyMuPDF` to extract text from uploaded PDFs:

```python
def parse_vob_pdf(file_bytes: bytes, template_id: str = 'default') -> dict:
    """Extract VOB fields from a billing company's PDF."""
    # Step 1: Extract all text from PDF
    # Step 2: Apply template-specific regex patterns
    # Step 3: Map extracted values to VOB fields
    # Return dict of {field_name: extracted_value}
```

**Approach:**
- Start with ONE template (the current billing company's format)
- Use regex/positional extraction (not AI — deterministic, auditable)
- If form changes, create a new template config (JSON-based field positions)
- Fallback: manual entry if parsing fails

**Endpoint: `POST /crm/leads/{lead_id}/vobs/{vob_id}/parse-pdf`**
- Accepts uploaded PDF
- Returns extracted fields for user confirmation before saving
- User reviews extracted values, confirms, then saves

#### C. Effort Estimate

- PDF Generation: ~4 hours (template + endpoint + frontend button)
- PDF Auto-Parse: ~8 hours (parser + template config + confirmation UI)
- **Total: ~12 hours** (PDF generation first, auto-parse as Phase 2)

---

## 5. VOB — Biller External User Role

### What Was Requested

Billing company gets a login. They work within the VOB queue. They can see assigned VOBs, update status, upload documents, and use internal messaging.

### Current State

- Users are in `saas_users` table with role field
- Roles: admin, user, viewer (per org)
- No "biller" role exists
- VOB queue is accessible to all authenticated org users

### Implementation Plan

#### A. Backend

**File: `app/models/sqlalchemy_models.py`**
- Add `biller` to the user role options (no schema change — role is String)

**File: `app/routes/crm/vob_records.py`**
- Biller role users:
  - CAN see VOB queue (only VOBs assigned to them or unassigned)
  - CAN update VOB status (sent → in_progress → pending_approval)
  - CAN upload documents
  - CAN add notes
  - CANNOT approve/deny (manager only)
  - CANNOT see other CRM pages (leads, contacts, etc.)

**File: `app/core/security.py`**
- Add `require_role('biller')` dependency
- Add route-level guards: biller can only access `/crm/vob-*` endpoints

#### B. Frontend

**File: `CRMLayout.tsx`**
- If user role = 'biller': only show "VOB Queue" tab (hide all others)
- Biller lands directly on VOB Dashboard

**File: `VOBDetailDrawer.tsx`**
- Biller can: change status to "In Progress", "Submit for Approval", add notes, upload docs
- Biller cannot: "Approve", "Deny" buttons hidden (manager-only actions)

#### C. Effort Estimate

- Backend: ~3 hours (role guard, filtered VOB queries)
- Frontend: ~2 hours (conditional nav, button visibility)
- **Total: ~5 hours**

---

## 6. Insurance Form Field Changes

### What Was Requested

1. Remove "Optional" label from Group Number — make it appear required
2. Add "Employer" field to insurance section
3. Subscriber info toggle ("Patient is not the subscriber") already works — confirmed

### Current State

- `group_id` (String(100)) exists on CRMEnhancement — no "optional" constraint in DB
- `subscriber_employer` (String(255)) already exists on CRMEnhancement
- Frontend `ProspectDetail.tsx` renders the insurance section with field labels

### Implementation Plan

#### A. Frontend Only (No backend changes needed)

**File: `Front_End_UI/clearpath-ui/src/pages/ProspectDetail.tsx`**

In the insurance section:
1. Find the Group Number field — remove `(Optional)` from the placeholder/label text
2. Add "Employer" field rendering after Group Number, mapped to `subscriber_employer`
3. Verify "Patient is not the subscriber" toggle correctly shows subscriber fields (first name, last name, DOB)

**File: `Front_End_UI/clearpath-ui/src/components/crm/VOBDetailDrawer.tsx`**
- The drawer already shows "Employer" in the Patient & Insurance section — verify it's populated correctly

#### B. Effort Estimate

- Frontend: ~1 hour (label change + add employer field)
- Testing: ~30 min
- **Total: ~1.5 hours**

---

## 7. Notification & Email Triggers

### What Was Requested

All notifications should fire BOTH in-app + email:

| # | Trigger | Recipients |
|---|---------|-----------|
| 1 | VOB → Sent | Billing company (email) |
| 2 | VOB → In Progress | Managers |
| 3 | VOB → Pending Approval | Everyone on the org's admissions team |
| 4 | VOB → Approved/Approved with Funds/Denied | Assigned rep(s) on the file |
| 5 | Pre-screen completed (submitted) | Managers (needs review/approval) |
| 6 | Pre-screen cleared/rejected | Assigned rep |
| 7 | Pitch note completed | Managers |
| 8 | Refer out | Email notification |
| 9 | Admin alert (booking/admit) | Facility email + welcome letter to patient/EC |
| 10 | Internal message @mention | Email to @mentioned user |

### Current State

**Implemented notification types (17 total):**
`lead_assigned`, `status_changed`, `task_due`, `task_overdue`, `no_activity`, `lead_created`, `note_added`, `vob_complete`, `vob_denied`, `vob_assigned`, `mention`, `admit_pending`, `clinical_review`, `clinical_cleared`, `workflow_action`, `lead_followed_update`, `messenger_message`

**What's missing:**
- VOB sent/in_progress/pending_approval notifications (covered in Item 3)
- Pitch note notification (new)
- Refer out notification (new)
- Welcome letter / admin alert emails to EXTERNAL recipients (facility, patient, EC)
- @mention email trigger (partially exists but needs verification)

### Implementation Plan

#### A. New Notification Event Types

**File: `app/services/crm_notification_service.py`**

Add new event types:
```python
# New events
'vob_sent'              # VOB sent to biller
'vob_in_progress'       # Biller started working
'vob_pending_approval'  # Ready for manager review
'vob_approved'          # Manager approved
'pitch_note_complete'   # Closer submitted pitch note
'refer_out'             # Lead referred to external facility
'admit_alert'           # Booking confirmed → facility + patient emails
```

Set default preferences for all new events: `in_app_enabled=True, email_enabled=True`

#### B. External Email Templates

**New file: `app/services/email_templates/`**

Create HTML email templates for:
1. `vob_sent_to_biller.html` — "New VOB request for [Patient] — please verify"
2. `welcome_letter.html` — Patient welcome letter (facility-specific branding)
3. `admin_alert.html` — Facility admin alert with patient details
4. `refer_out.html` — Referral out notification to external org
5. `pitch_note_alert.html` — Manager alert for completed pitch note

**These require templates from the client** (Salesforce email templates, coming via WhatsApp).

#### C. Wire Up Triggers

**File: `app/routes/crm/vob_records.py`** — VOB status transitions (covered in Item 3)

**File: `app/routes/crm/leads.py`** — On status change to "refer_out":
```python
if new_status == 'refer_out':
    fire_notification('refer_out', lead, db)
    # Also send external email to referred facility if contact exists
```

**File: `app/routes/crm/notes.py`** — On note_type='pitch_note' creation:
```python
if note.note_type == 'pitch_note':
    fire_notification('pitch_note_complete', lead, db, recipients='managers')
```

**File: `app/routes/crm/leads.py`** — On status change to "admitted":
```python
if new_status == 'admitted':
    send_welcome_letter(lead, db)      # To patient + EC
    send_admin_alert(lead, db)         # To facility
    fire_notification('admit_alert', lead, db)
```

#### D. Effort Estimate

- New notification types + defaults: ~2 hours
- Email templates (generic, before client templates arrive): ~3 hours
- Wire up triggers in routes: ~3 hours
- External email sending (facility, patient): ~3 hours
- Testing: ~2 hours
- **Total: ~13 hours** (can ship incrementally — VOB notifications first, then external emails)

---

## 8. Welcome Letters & Admin Alerts

### What Was Requested

When a case is approved and booked:
- **Welcome letter** → patient + emergency contact with facility-specific content
- **Admin alert email** → facility with patient details (who, when, insurance)
- Must be custom per facility (multi-facility SaaS support)

### Current State

- `CRMEnhancement` has all the fields: patient name, DOB, insurance, travel info, admit date, EC contacts (ec1_*, ec2_*)
- `patient_email_opt_in` field exists
- No email template system for outbound patient/facility emails
- SES is configured and working for internal notifications

### Implementation Plan

#### A. Email Template Model

**New migration: `162_email_templates.py`**

```python
class CRMEmailTemplate(Base):
    __tablename__ = 'crm_email_templates'
    id = Column(Integer, primary_key=True)
    organization_id = Column(String(36), ForeignKey('organizations.id'))
    template_type = Column(String(50))  # welcome_letter, admin_alert, refer_out
    facility_name = Column(String(255), nullable=True)  # Per-facility override
    subject = Column(String(500))
    body_html = Column(Text)  # HTML with {{variable}} placeholders
    is_active = Column(Boolean, default=True)
    created_at = Column(DateTime, server_default=func.now())
```

#### B. Template Rendering Service

**New file: `app/services/crm_email_template_service.py`**

```python
def render_template(template: CRMEmailTemplate, lead: CRMEnhancement) -> str:
    """Replace {{placeholders}} with lead data."""
    # Variables: patient_name, patient_dob, facility_name, insurance_name,
    #           admit_date, ec1_name, ec1_phone, ec1_email, etc.
```

#### C. Trigger Points

**File: `app/routes/crm/leads.py`**

On status change to admitted (or custom stage that triggers booking):
```python
# 1. Find welcome_letter template for this facility
# 2. Render with lead data
# 3. Send to patient email (if opt-in) + EC emails
# 4. Find admin_alert template for this facility
# 5. Render with lead data
# 6. Send to facility contact email
# 7. Log as system note on lead timeline
```

#### D. Frontend — Template Management (Phase 2)

**File: `CRMSettings.tsx`**
- Add "Email Templates" section
- CRUD for templates per facility
- Preview with sample data
- Variable picker ({{patient_name}}, etc.)

#### E. Effort Estimate

- Migration + model: ~1 hour
- Template rendering service: ~2 hours
- Trigger wiring: ~2 hours
- Default templates (before client sends theirs): ~2 hours
- Frontend template management: ~6 hours (Phase 2)
- **Total: ~7 hours Phase 1 (backend + default templates), ~6 hours Phase 2 (UI management)**

---

## 9. Refer Out Feature

### What Was Requested

When VOB is denied or case isn't a fit:
- "Refer Out" action on the lead
- Send PDF of patient info to another treatment center
- Track refer-ins/refer-outs per Contact (referral source reporting)
- Currently handled via lead status → "Refer Out" + entering facility name

### Current State

- `CRMEnhancement` already has refer-out fields:
  - `is_refer_out` (Boolean)
  - `refer_out_insurance_type` (String)
  - `refer_out_note` (Text)
  - `outbound_referral_org` (String)
  - `outbound_representative` (String)
  - `step_down_referral_status` (String)
- `CRMContact` exists for referral source tracking (account_type = 'referral_source')
- No "Refer Out" button in the UI
- No external email sending for refer-outs

### Implementation Plan

#### A. Backend

**File: `app/routes/crm/leads.py`**

Add `POST /crm/leads/{lead_id}/refer-out`:
```python
{
    "referral_org": "ClearPath TX",
    "representative": "John Doe",
    "note": "Patient not a fit for our facility, referring to ClearPath",
    "send_email": true,
    "recipient_email": "intake@clearpathx.com"
}
```

This endpoint:
1. Sets `is_refer_out=True`, populates referral fields
2. Changes status to a refer-out stage
3. Generates patient summary PDF (reuse VOB PDF service)
4. Sends email with PDF attachment to referral org
5. Links to Contact record if referral org exists as a Contact
6. Fires `refer_out` notification
7. Logs system note: "Referred out to [org] by [user]"

#### B. Frontend

**File: `ProspectDetail.tsx`**
- Add "Refer Out" button in the actions bar
- Opens modal: Referral Org (autocomplete from Contacts), Representative, Note, Email, checkbox "Send patient summary PDF"
- On submit, lead moves to refer-out status

#### C. Referral Tracking (Phase 2)

**File: `ContactDetail.tsx`**
- Add "Referral Activity" section showing:
  - Count of cases referred OUT to this contact/org
  - Count of cases referred IN from this contact/org
  - List of linked leads

#### D. Effort Estimate

- Backend endpoint + PDF: ~3 hours
- Frontend modal + button: ~2 hours
- Referral tracking on contacts: ~3 hours (Phase 2)
- **Total: ~5 hours Phase 1, ~3 hours Phase 2**

---

## 10. Pitch Notes

### What Was Requested

After VOB is approved, case gets assigned to a "closer" who pitches the patient. Closer fills out structured pitch note with details on how the pitch went. Managers get immediate notification.

### Current State

- `CRMLeadNote` has `note_type` field (comment, call_note, status_change, system, assignment, follow_up)
- No `pitch_note` type
- No structured pitch note fields
- Notes are free-text with optional metadata_json

### Implementation Plan

#### A. Backend

**File: `app/routes/crm/notes.py`**

Add `pitch_note` as a valid `note_type`. Pitch notes use `metadata_json` for structured fields:

```python
# Pitch note metadata_json schema:
{
    "pitch_outcome": "successful|unsuccessful|callback|no_answer",
    "patient_interest_level": "high|medium|low",
    "objections": "text describing objections",
    "next_steps": "text describing next steps",
    "travel_discussed": true/false,
    "admit_date_discussed": "2026-05-15",
    "closer_user_id": 123
}
```

On pitch note creation:
- Fire `pitch_note_complete` notification to managers (in-app + email)
- Log as system note if pitch_outcome is "successful" or "unsuccessful"

#### B. Frontend

**File: `ProspectDetail.tsx`**

Add "Log Pitch Note" button (visible when lead has an approved VOB):
- Opens structured form modal:
  - Pitch Outcome (dropdown: Successful, Unsuccessful, Callback, No Answer)
  - Patient Interest Level (High/Medium/Low radio)
  - Objections (textarea)
  - Next Steps (textarea)
  - Travel Discussed? (checkbox)
  - Projected Admit Date (date picker)
  - General Notes (textarea)
- On submit: creates note with type='pitch_note' and structured metadata

**File: `CRMHome.tsx`**
- Add "Recent Pitch Notes" card to the Seller Hub dashboard (for managers)

#### C. Effort Estimate

- Backend: ~2 hours (note type + notification trigger)
- Frontend modal: ~3 hours (structured form + validation)
- Dashboard card: ~1 hour
- **Total: ~6 hours**

---

## 11. Custom Stage Names

### What Was Requested

Michelle will send their specific stage names via WhatsApp. Kevin mentioned future ability for orgs to create their own stages.

### Current State

**Already built.** `CRMPicklistValue` table supports per-org stage configuration:
- `picklist_name = 'pipeline_stage'`
- Per-org values with `label`, `display_order`, `color`, `is_active`
- `POST /crm/picklists/seed` populates defaults
- Frontend reads picklists dynamically

### Implementation Plan

#### A. When Client Sends Stage Names

**File: `app/routes/crm/picklists.py`**

Seed the client's org with their specific stages via API or migration:
```python
stages = [
    {"value": "new_inquiry", "label": "New Inquiry", "display_order": 1},
    {"value": "pending_vob", "label": "Pending VOB", "display_order": 2},
    {"value": "needs_assessment", "label": "Needs Assessment", "display_order": 3},
    # ... whatever they send
]
```

#### B. Frontend

**File: `Opportunities.tsx`**
- Already reads stages from picklist API — verify it uses org-specific values
- Kanban columns should dynamically render from picklist response

#### C. Effort Estimate

- Seed data: ~30 min (once client provides names)
- Verification: ~30 min
- **Total: ~1 hour**

---

## 12. Internal Messaging Email on @Mention

### What Was Requested

When someone @mentions a user in internal messaging, that user gets an email notification (not every message — only @mentions).

### Current State

- `mention` notification type exists in `crm_notification_service.py`
- Default preference: `in_app_enabled=True, email_enabled=True`
- `MentionAutocomplete` component exists in frontend
- Lead messenger (`CRMLeadChatRoom`) exists

### Implementation Plan

#### A. Verify Current Behavior

**File: `app/routes/crm/lead_messenger.py`**
- Check if @mention detection fires `mention` notification
- Verify email_enabled=True actually sends email via SES

**File: `app/routes/crm/notes.py`**
- Check if @mention in notes fires notification

#### B. If Not Wired Up

**File: `app/routes/crm/notes.py` and `lead_messenger.py`**

Add @mention detection:
```python
import re

def extract_mentions(content: str) -> list[str]:
    """Extract @mentioned usernames from note/message content."""
    return re.findall(r'@(\w+)', content)

# On note/message creation:
mentions = extract_mentions(content)
for username in mentions:
    user = get_user_by_username(username, db)
    if user:
        fire_notification('mention', lead, db, recipient_user_id=user.id)
```

#### C. Effort Estimate

- Verification + wiring: ~2 hours
- Testing: ~1 hour
- **Total: ~3 hours**

---

## Implementation Priority & Phasing

### Phase 1 — Ship First (Critical Path for Client Go-Live)

| # | Item | Hours | Blocked By |
|---|------|-------|-----------|
| 1 | Merge Prospects (single workspace) | 7 | Nothing |
| 2 | Disable Delete | 2 | Nothing |
| 6 | Insurance Field Changes (employer, group#) | 1.5 | Nothing |
| 11 | Custom Stage Names | 1 | Client sending names |
| **Total** | | **~11.5 hrs** | |

### Phase 2 — VOB Workflow (Core Operations)

| # | Item | Hours | Blocked By |
|---|------|-------|-----------|
| 3 | VOB 6-Stage Workflow | 10 | Nothing |
| 5 | Biller External User Role | 5 | Nothing |
| 4a | VOB PDF Generation | 4 | VOB form layout from client |
| **Total** | | **~19 hrs** | |

### Phase 3 — Notifications & Workflows

| # | Item | Hours | Blocked By |
|---|------|-------|-----------|
| 7 | All Notification Triggers | 13 | Phase 2 (VOB statuses) |
| 10 | Pitch Notes | 6 | Nothing |
| 12 | @Mention Email | 3 | Nothing |
| **Total** | | **~22 hrs** | |

### Phase 4 — External Communications

| # | Item | Hours | Blocked By |
|---|------|-------|-----------|
| 8 | Welcome Letters & Admin Alerts | 13 | Email templates from client |
| 9 | Refer Out | 8 | Nothing |
| 4b | VOB PDF Auto-Parse | 8 | Sample PDF from client |
| **Total** | | **~29 hrs** | |

---

## Pending from Client (via WhatsApp)

- [ ] Stage names / verbiage (for Item 11)
- [ ] VOB form layout (for Item 4a — PDF generation)
- [ ] Sample billing company PDF (for Item 4b — auto-parse)
- [ ] Welcome letter templates from Salesforce (for Item 8)
- [ ] Admin alert email template (for Item 8)
- [ ] Staff names for user accounts (8 + Michelle = 9 users)
- [ ] Billing company contact info for user account setup (for Item 5)

---

## Files Changed Summary

### Backend
| File | Changes |
|------|---------|
| `app/routes/crm/vob_records.py` | 6-stage statuses, notification triggers |
| `app/routes/crm/leads.py` | Refer-out endpoint, admit trigger emails, delete guard |
| `app/routes/crm/notes.py` | Pitch note type, @mention notification |
| `app/routes/crm/ctm_lead_sync.py` | Skip prospect stage (status='new' directly) |
| `app/routes/crm/prospects.py` | Conditional convert button |
| `app/services/crm_notification_service.py` | New event types + defaults |
| `app/services/vob_pdf_service.py` | **NEW** — PDF generation |
| `app/services/vob_pdf_parser.py` | **NEW** — PDF auto-parse (Phase 4) |
| `app/services/crm_email_template_service.py` | **NEW** — Template rendering |
| `app/core/security.py` | Biller role guard |
| `app/core/config.py` | Per-org config flags |
| `alembic/versions/161_*` | VOB status migration |
| `alembic/versions/162_*` | Email templates table |

### Frontend
| File | Changes |
|------|---------|
| `CRMLayout.tsx` | Conditional tab hiding (prospect, biller role) |
| `Opportunities.tsx` | Remove delete from bulk, hide convert button |
| `ProspectDetail.tsx` | Hide delete, hide convert, add refer-out, add pitch note |
| `VOBDashboard.tsx` | 6 columns, new statuses, new metrics |
| `VOBDetailDrawer.tsx` | New action buttons per status, download PDF |
| `CreateLeadModal.tsx` | Disposition from picklist |
| `CRMHome.tsx` | Pitch notes dashboard card |
