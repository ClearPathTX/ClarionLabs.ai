# SMS Inbox Update v2 — Time-Aware Welcome Messages + Salesforce Button Trigger

## Overview

Replace the current hardcoded welcome message with **time-aware template selection** and add a new **Salesforce button trigger** for rep-initiated messages. Leads get different messages depending on when their form comes in, and reps can manually trigger a personalized outreach message from Salesforce.

---

## Current State (What Exists Today)

- `send_welcome_message` in `app/workers/mac_mini_polling_tasks.py` uses **one hardcoded template** regardless of time of day
- It checks `in_business_hours` (10a-6p ET) but **ignores the result** — sends the same message always
- The hardcoded message is the "courage" template (lines 417-425)
- `MessageTemplate` model and CRUD API exist (`app/routes/message_templates_api.py`) but `send_welcome_message` doesn't use them
- Welcome messages are triggered from: Meta webhook (`meta_leads_api.py` lines 422, 643, 850), Zapier webhook (`power_dialer_leads_api.py`), and manual scripts

---

## Updated Mac Mini Fleet IPs

Devices 1, 3, 4, 5 have new IPs. Update `.env` on the EC2 server:

| Device | State | Phone | Old IP | New IP |
|--------|-------|-------|--------|--------|
| 1 | IL (Chicago) | 312-805-4995 | 10.1.10.206 | **10.1.10.169** |
| 2 | CA (Los Angeles) | 424-522-2712 | 10.1.10.111 | 10.1.10.111 (unchanged) |
| 3 | FL (West Palm Beach) | 561-936-9640 | 10.1.10.39 | **10.1.10.162** |
| 4 | NY (Manhattan) | 917-565-1372 | 10.1.10.137 | **10.1.10.53** |
| 5 | FL (West Palm Beach) | 561-938-5869 | 10.1.10.9 | **10.1.10.146** |

---

## Business Hours Definition

- **Business hours**: Monday–Friday, 10:00 AM – 6:00 PM Eastern
- **After-hours weekday**: Sunday–Thursday nights (before 10 AM or after 6 PM)
- **Friday after-hours / Weekend**: Friday after 6 PM through Sunday end-of-day

---

## Message Templates (4 Total)

### Template 1: Business Hours Auto-Welcome (Mon–Fri 10a–6p ET)
**Trigger**: Lead form submission during business hours — fires automatically, no button needed.

> Hey, this is {facility_name} — we saw you submitted a form. A live representative will reach out to you shortly.

### Template 2: After-Hours Auto-Welcome (Sun night – Thu night)
**Trigger**: Lead form submission after hours on Sun–Thu — fires automatically, no button needed.

> Hi {first_name}, I'm with {facility_name}. I just saw your form come through and wanted to reach out.
>
> We're outside of calling hours right now, but I'll be giving you a call tomorrow to talk through your options and answer any questions.
>
> What would be the best time to call you? (Morning, Afternoon, Evening)
>
> If there's anything you want to share before then, you can text me here anytime 🤍

### Template 3: Friday After-Hours / Saturday Auto-Welcome
**Trigger**: Lead form submission Friday after 6 PM through Saturday — fires automatically, no button needed.

> Hi {first_name}, I'm with {facility_name}. I just received your form and wanted to reach out right away.
>
> We're outside of office hours for the weekend, but I'll be calling you on Monday to go over your options and help you figure out next steps.
>
> What time on Monday would be best for a quick call — morning, afternoon, or evening?
>
> If there's anything you want to share before then, you can text me here anytime 🤍

### Template 4: Salesforce Rep Button — Manual Trigger
**Trigger**: Rep presses a button in Salesforce → Salesforce Outbound Message hits our webhook → sends this message. Only during business hours — after hours, Templates 2 or 3 fire automatically instead.

> Hey, thank you for reaching out to {facility_name} and taking the first step toward your recovery. That takes real courage, and we're honored you contacted us.
>
> Our team is available Monday–Friday, 10 AM–6 PM EST. One of our admissions specialists will try calling soon. Is there a best time to reach you?
>
> You can reply to this message anytime, and someone will follow up shortly. We're here to help.

---

## Implementation Steps

### Step 1: Update Mac Mini IPs in `.env`

**File**: `.env` (on EC2 production server)

Update these 4 values:
```
MAC_MINI_DEVICE_1_HOST=10.1.10.169
MAC_MINI_DEVICE_3_HOST=10.1.10.162
MAC_MINI_DEVICE_4_HOST=10.1.10.53
MAC_MINI_DEVICE_5_HOST=10.1.10.146
```

After updating, restart the backend so `MacMiniFleetManager` reloads the device configs. (Note: the IPs are only used for legacy SSH methods — the agent-based system uses device_id from the DB, so agents will continue working. But keep the .env accurate for consistency.)

---

### Step 2: Add Time-Aware Template Selection Logic

**File**: `app/workers/mac_mini_polling_tasks.py`

Replace the hardcoded message in `send_welcome_message` (lines 417-425) with a function that selects the correct template based on current Eastern time:

```
Logic:
1. Get current time in America/New_York
2. Determine day_of_week (0=Mon ... 6=Sun) and hour

if Friday and hour >= 18:
    → Template 3 (Friday after-hours)
elif Saturday (all day):
    → Template 3 (Weekend)
elif Sunday and hour < 10:
    → Template 3 (still weekend, before Sunday business resumes...
      actually Sunday is never business hours per the schedule)
elif Sunday and hour >= 10:
    → Template 2 (Sun night after-hours, call "tomorrow" = Monday)
elif weekday (Mon-Thu) and 10 <= hour < 18:
    → Template 1 (Business hours)
elif weekday (Mon-Thu) and (hour < 10 or hour >= 18):
    → Template 2 (After-hours weekday, call "tomorrow")
elif Friday and hour < 10:
    → Template 2 (Friday morning before business hours)
elif Friday and 10 <= hour < 18:
    → Template 1 (Business hours)
```

Simplified:
```python
def get_welcome_template(facility_name: str, first_name: str = "") -> str:
    now = datetime.now(ZoneInfo("America/New_York"))
    weekday = now.weekday()  # 0=Mon, 4=Fri, 5=Sat, 6=Sun
    hour = now.hour
    is_business_hours = (0 <= weekday <= 4) and (10 <= hour < 18)
    is_friday_after = (weekday == 4 and hour >= 18)
    is_saturday = (weekday == 5)
    is_sunday = (weekday == 6)

    if is_friday_after or is_saturday or is_sunday:
        return TEMPLATE_3_FRIDAY_WEEKEND.format(...)
    elif is_business_hours:
        return TEMPLATE_1_BUSINESS_HOURS.format(...)
    else:
        return TEMPLATE_2_AFTER_HOURS_WEEKDAY.format(...)
```

The `first_name` should be extracted from the lead's `full_name` field (split on space, take first element).

---

### Step 3: Create Salesforce Button Webhook Endpoint

**File**: `app/routes/messenger_api.py` (or new file `app/routes/salesforce_sms_api.py`)

Add a new endpoint that Salesforce Outbound Messages can call when a rep presses the button:

```
POST /messenger/salesforce-trigger
```

**Request payload** (Salesforce Outbound Message sends XML, so we need to parse it — or use a Salesforce Flow + HTTP callout that sends JSON):

```json
{
  "lead_phone": "+15551234567",
  "lead_name": "John Doe",
  "facility_name": "Flagler Health",
  "salesforce_lead_id": "00Q...",
  "organization_id": "..."
}
```

**Auth**: Use `SALESFORCE_WEBHOOK_SECRET` header validation (already exists in `.env`).

**Logic**:
1. Find lead by phone number in `power_dialer_leads`
2. If not found, return 404
3. Check if lead already has a welcome message sent (prevent duplicates)
4. Queue Template 4 (Salesforce rep button message) as a `LeadMessage` with `status='queued'`
5. Use same conversation pinning + geographic routing as existing send flow
6. Return success

**Salesforce Setup**:
- Create a custom button or Flow action on the Lead/Contact object
- The button sets a field (e.g., `Send_Welcome_SMS__c = true`) or calls an HTTP endpoint directly via Salesforce Flow
- If using Outbound Message: configure the outbound message to POST to `https://api.clarionlabs.ai/api/v1/messenger/salesforce-trigger`

---

### Step 4: Seed the 4 Templates in the Database

Use the existing `MessageTemplate` model and `message_templates` table. Create a migration script or seed script:

```python
templates = [
    {
        "name": "Business Hours Welcome",
        "template_type": "business_hours",
        "content": "Hey, this is {facility_name} — we saw you submitted a form. A live representative will reach out to you shortly.",
        "is_active": True,
        "priority": 10,
    },
    {
        "name": "After-Hours Weekday Welcome",
        "template_type": "after_hours_weekday",
        "content": "Hi {first_name}, I'm with {facility_name}. I just saw your form come through and wanted to reach out.\n\nWe're outside of calling hours right now, but I'll be giving you a call tomorrow to talk through your options and answer any questions.\n\nWhat would be the best time to call you? (Morning, Afternoon, Evening)\n\nIf there's anything you want to share before then, you can text me here anytime 🤍",
        "is_active": True,
        "priority": 10,
    },
    {
        "name": "Friday/Weekend Welcome",
        "template_type": "friday_weekend",
        "content": "Hi {first_name}, I'm with {facility_name}. I just received your form and wanted to reach out right away.\n\nWe're outside of office hours for the weekend, but I'll be calling you on Monday to go over your options and help you figure out next steps.\n\nWhat time on Monday would be best for a quick call — morning, afternoon, or evening?\n\nIf there's anything you want to share before then, you can text me here anytime 🤍",
        "is_active": True,
        "priority": 10,
    },
    {
        "name": "Salesforce Rep Outreach",
        "template_type": "salesforce_button",
        "content": "Hey, thank you for reaching out to {facility_name} and taking the first step toward your recovery. That takes real courage, and we're honored you contacted us.\n\nOur team is available Monday–Friday, 10 AM–6 PM EST. One of our admissions specialists will try calling soon. Is there a best time to reach you?\n\nYou can reply to this message anytime, and someone will follow up shortly. We're here to help.",
        "is_active": True,
        "priority": 20,
    },
]
```

**Note**: The `MessageTemplate` model may need a new `template_type` column (alembic migration) to differentiate between auto-welcome types vs Salesforce button. Currently templates are matched by `facility_name`/`form_id`/`campaign_id` — adding `template_type` makes the time-based selection cleaner.

---

### Step 5: Add `template_type` Column to `MessageTemplate`

**File**: New alembic migration

```python
# alembic/versions/049_add_template_type_to_message_templates.py
op.add_column('message_templates', sa.Column('template_type', sa.String(50), nullable=True))
```

Valid values: `business_hours`, `after_hours_weekday`, `friday_weekend`, `salesforce_button`

Update `MessageTemplate` model in `app/models/sqlalchemy_models.py` to include the new column.

---

### Step 6: Wire `send_welcome_message` to Use DB Templates

Instead of hardcoded strings, query `MessageTemplate` by:
1. `organization_id` + `facility_name` + `template_type` (computed from time)
2. Fall back to the hardcoded template strings if no DB template found (backward compatibility)

This allows templates to be edited per-facility in the UI without code deploys.

---

### Step 7: Update Frontend Template Management (Optional)

**File**: `Front_End_UI/clearpath-ui/src/pages/SMSInbox.tsx` or the template management UI

Add a `template_type` dropdown when creating/editing templates so admins can assign templates to time slots. Low priority — can be managed via direct DB inserts initially.

---

## File Change Summary

| File | Change |
|------|--------|
| `.env` (production) | Update 4 Mac Mini IPs |
| `app/workers/mac_mini_polling_tasks.py` | Replace hardcoded message with `get_welcome_template()` time-aware selector |
| `app/models/sqlalchemy_models.py` | Add `template_type` column to `MessageTemplate` |
| `alembic/versions/049_*.py` | New migration for `template_type` column |
| `app/routes/messenger_api.py` | Add `POST /messenger/salesforce-trigger` endpoint |
| `app/models/messenger_schemas.py` | Add `SalesforceTriggerRequest` schema |
| DB seed script | Insert the 4 default templates |
| `app/routes/message_templates_api.py` | No changes needed (CRUD already works) |
| `app/models/message_template_schemas.py` | Add `template_type` to create/update/response schemas |

---

## Execution Order

1. **Update .env IPs** — Zero downtime, agents use device_id not IP
2. **Alembic migration** — Add `template_type` column
3. **Seed templates** — Insert 4 templates into DB
4. **Update `send_welcome_message`** — Time-aware template selection
5. **Add Salesforce webhook endpoint** — `POST /messenger/salesforce-trigger`
6. **Configure Salesforce** — Create button/flow to call the webhook
7. **Deploy** — Push to main, ECS force-new-deployment
8. **Test** — Send test leads at different times, press Salesforce button

---

## Testing Checklist

- [ ] Lead form during business hours (Mon-Fri 10a-6p ET) → Template 1
- [ ] Lead form after hours weekday (e.g., Tuesday 8 PM) → Template 2 ("call tomorrow")
- [ ] Lead form Friday 7 PM → Template 3 ("call Monday")
- [ ] Lead form Saturday → Template 3 ("call Monday")
- [ ] Lead form Sunday → Template 3 ("call Monday")
- [ ] Salesforce button press → Template 4 ("courage" message)
- [ ] Duplicate prevention — pressing SF button twice doesn't send two messages
- [ ] Conversation pinning — subsequent messages to same lead use same device
- [ ] Geographic routing — CA lead gets 424 number, FL lead gets 561, etc.
- [ ] Template placeholder substitution — `{first_name}`, `{facility_name}` resolve correctly
