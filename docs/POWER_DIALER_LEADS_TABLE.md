# Power Dialer Leads Table Documentation

## Overview

The `power_dialer_leads` table stores Meta Ads leads ingested from Google Sheets via Zapier webhooks. Each row represents a lead from a Meta (Facebook/Instagram) advertising campaign, captured through lead generation forms.

**Database**: `clarion_postgres` (marketing database)
**Table**: `power_dialer_leads`

---

## Data Flow

```
Meta Ads Lead Form → Google Sheets → Zapier → Webhook API → power_dialer_leads table
```

1. User submits a lead form on Facebook/Instagram
2. Meta Ads automatically syncs leads to Google Sheets
3. Zapier detects new rows and sends them to our webhook
4. The webhook processes, normalizes, and stores the lead

---

## Column Reference

### Primary Key

| Column | Type | Description |
|--------|------|-------------|
| `id` | `SERIAL` | Auto-incrementing primary key |

### Meta Ads Identifiers

These IDs link back to Meta Ads for attribution and tracking. Original values have prefixes stripped (e.g., `l:814220214765488` → `814220214765488`).

| Column | Type | Description |
|--------|------|-------------|
| `meta_lead_id` | `VARCHAR(50)` | Unique lead ID from Meta (original prefix: `l:`) |
| `form_id` | `VARCHAR(50)` | Lead form ID (original prefix: `f:`) |
| `ad_id` | `VARCHAR(50)` | Ad ID that generated the lead (original prefix: `ag:`) |
| `adset_id` | `VARCHAR(50)` | Ad set ID (original prefix: `as:`) |
| `campaign_id` | `VARCHAR(50)` | Campaign ID (original prefix: `c:`) |

### Ad Information

Human-readable names for the ad hierarchy.

| Column | Type | Description |
|--------|------|-------------|
| `ad_name` | `VARCHAR(500)` | Name of the ad |
| `adset_name` | `VARCHAR(500)` | Name of the ad set |
| `campaign_name` | `VARCHAR(500)` | Name of the campaign |
| `form_name` | `VARCHAR(500)` | Name of the lead form |

### Contact Information

| Column | Type | Description |
|--------|------|-------------|
| `full_name` | `VARCHAR(500)` | Lead's full name |
| `phone_number` | `VARCHAR(50)` | **NOT NULL** - Normalized phone (E.164 format: `+1XXXXXXXXXX`) |
| `phone_raw` | `VARCHAR(100)` | Original phone value with prefix (e.g., `p:+14423321412`) |

### Location

| Column | Type | Description |
|--------|------|-------------|
| `state` | `VARCHAR(50)` | US state (normalized to 2-letter code, e.g., `CA`, `TX`) |

### Lead Metadata

| Column | Type | Description |
|--------|------|-------------|
| `created_time` | `TIMESTAMPTZ` | When the lead was created in Meta Ads |
| `platform` | `VARCHAR(20)` | Source platform: `fb` (Facebook) or `ig` (Instagram) |
| `is_organic` | `BOOLEAN` | `false` = paid ad, `true` = organic (default: `false`) |

### Customer/Facility Identification

| Column | Type | Description |
|--------|------|-------------|
| `sheet_name` | `VARCHAR(255)` | **NOT NULL** - Google Sheet tab name (identifies customer/form) |
| `facility_name` | `VARCHAR(255)` | Derived facility name (e.g., "Forward Recovery MH") |

### Status Tracking

| Column | Type | Description |
|--------|------|-------------|
| `meta_lead_status` | `VARCHAR(50)` | Status from Meta Ads (e.g., `CREATED`, `OPENED`) |
| `dialer_status` | `VARCHAR(50)` | **NOT NULL** - Our internal status (default: `new`) |

#### Dialer Status Values

| Status | Description |
|--------|-------------|
| `new` | Just ingested, not yet processed |
| `queued` | Added to dialer queue |
| `calling` | Currently being called |
| `called` | Call attempt made |
| `connected` | Successfully spoke with lead |
| `voicemail` | Left voicemail |
| `no_answer` | No answer, no voicemail |
| `bad_number` | Invalid/disconnected number |
| `do_not_call` | Lead requested no calls |
| `converted` | Lead converted to patient/client |

### Form Responses (JSONB)

| Column | Type | Description |
|--------|------|-------------|
| `form_responses` | `JSONB` | Custom form questions and answers |

This flexible field stores all non-standard form fields as key-value pairs. Keys are cleaned (lowercase, underscores for spaces).

**Example value:**
```json
{
  "who_are_you_seeking_help_for": "myself",
  "which_mental_health_struggles_are_you_experiencing": "anxiety, depression",
  "how_long_has_this_been_a_struggle": "1-2 years",
  "have_you_ever_received_mental_health_treatment_before": "yes",
  "when_are_you_hoping_to_begin_receiving_care": "as soon as possible",
  "do_you_actively_have_health_insurance": "yes",
  "who_is_your_insurance_provider": "Blue Cross Blue Shield"
}
```

### Deduplication

| Column | Type | Description |
|--------|------|-------------|
| `is_duplicate` | `BOOLEAN` | `true` if this is a duplicate lead (default: `false`) |
| `duplicate_of_id` | `INTEGER` | FK to original lead's `id` if duplicate |

### Timestamps

| Column | Type | Description |
|--------|------|-------------|
| `created_at` | `TIMESTAMP` | When record was inserted (auto-set) |
| `updated_at` | `TIMESTAMP` | When record was last modified |

---

## Indexes

The table has optimized indexes for common query patterns:

| Index | Columns | Use Case |
|-------|---------|----------|
| `ix_power_dialer_leads_phone_number` | `phone_number` | Lookup by phone |
| `ix_power_dialer_leads_facility_name` | `facility_name` | Filter by facility |
| `ix_power_dialer_leads_dialer_status` | `dialer_status` | Filter by status |
| `ix_power_dialer_leads_created_at` | `created_at` | Sort by newest |
| `ix_power_dialer_lead_phone_facility` | `phone_number, facility_name` | Duplicate detection |
| `ix_power_dialer_lead_status_created` | `dialer_status, created_at` | Status dashboard |
| `ix_power_dialer_lead_sheet_status` | `sheet_name, dialer_status` | Per-customer stats |

---

## Unique Constraints

| Constraint | Columns | Purpose |
|------------|---------|---------|
| `uq_power_dialer_lead_source` | `meta_lead_id, form_id` | Prevent duplicate imports of same Meta lead |

---

## API Endpoints

Base path: `https://www.clarionlabs.ai/power-dialer-leads`

| Method | Path | Auth | Description |
|--------|------|------|-------------|
| `POST` | `/webhook` | Webhook Secret | Ingest single lead from Zapier |
| `POST` | `/webhook/bulk` | Webhook Secret | Batch ingest multiple leads |
| `GET` | `/` | JWT | List leads with filtering/pagination |
| `GET` | `/stats` | JWT | Aggregate stats by status/facility |
| `PATCH` | `/{id}/status` | JWT | Update lead's dialer status |
| `GET` | `/facilities` | JWT | List facilities with lead counts |

---

## Frontend Display Recommendations

### Lead List View

**Primary columns to display:**
- `full_name` - Lead name
- `phone_number` - Click-to-call
- `facility_name` - Which customer
- `dialer_status` - Current status (with color coding)
- `created_time` - When lead came in
- `state` - Location
- `platform` - FB/IG icon

**Filter options:**
- `facility_name` - Dropdown of facilities
- `dialer_status` - Multi-select status filter
- `state` - State filter
- `platform` - FB/IG toggle
- `created_time` - Date range picker

### Lead Detail View

**Contact section:**
- Full name, phone (with call button), state

**Source section:**
- Campaign name, ad set name, ad name, form name
- Platform icon, organic badge if applicable

**Form responses section:**
- Render `form_responses` JSONB as key-value pairs
- Format keys: `who_are_you_seeking_help_for` → "Who are you seeking help for?"

**Status section:**
- Current dialer status with ability to update
- Status history timeline (if tracking)

**Meta section:**
- Meta lead ID, timestamps, duplicate info

### Dashboard/Stats View

**KPI cards:**
- Total leads today/this week
- Leads by status (new, called, converted)
- Conversion rate

**Charts:**
- Leads by facility (bar chart)
- Leads by day (line chart)
- Status breakdown (pie/donut chart)
- Leads by state (map or bar chart)

---

## Sample Data

```json
{
  "id": 1,
  "meta_lead_id": "814220214765488",
  "form_id": "2241015843061336",
  "ad_id": "23851407564400796",
  "adset_id": "23851407564410796",
  "campaign_id": "23850979891130796",
  "ad_name": "MH Lead Form - Anxiety Focus",
  "adset_name": "Mental Health - 25-54 - California",
  "campaign_name": "Forward Recovery MH - Lead Gen",
  "form_name": "Mental Health Intake Form",
  "full_name": "John Smith",
  "phone_number": "+14423321412",
  "phone_raw": "p:+14423321412",
  "state": "CA",
  "created_time": "2026-01-08T14:32:00Z",
  "platform": "fb",
  "is_organic": false,
  "sheet_name": "Forward Recovery MH",
  "facility_name": "Forward Recovery MH",
  "meta_lead_status": "CREATED",
  "dialer_status": "new",
  "form_responses": {
    "who_are_you_seeking_help_for": "myself",
    "has_insurance": "yes",
    "insurance_provider": "Aetna"
  },
  "is_duplicate": false,
  "duplicate_of_id": null,
  "created_at": "2026-01-08T14:32:15Z",
  "updated_at": null
}
```

---

## Notes for Frontend Development

1. **Phone formatting**: Display `phone_number` in friendly format `(442) 332-1412` but use raw E.164 for click-to-call links

2. **Status colors**: Suggest color scheme:
   - `new` → Blue
   - `queued` → Yellow
   - `calling` → Orange
   - `connected` → Green
   - `converted` → Purple
   - `bad_number` / `do_not_call` → Red

3. **Form responses**: Keys vary by form - render dynamically, not hardcoded

4. **Real-time updates**: Consider WebSocket for live lead notifications

5. **Duplicate handling**: Show badge/icon for duplicates, link to original

---

**Last Updated**: 2026-01-08
**Table Location**: `clarion_postgres.public.power_dialer_leads`
