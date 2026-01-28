# CRM Enhancement Plan

> **Roadmap to bring ClearPath CRM closer to enterprise-grade functionality while maintaining vertical-specific advantages for behavioral health marketing.**

**Created:** 2026-01-26
**Status:** Planning
**Priority Areas:** Lead Management, Reporting & Analytics, Customization

---

## Table of Contents

1. [Executive Summary](#executive-summary)
2. [Phase 1: Lead Management](#phase-1-lead-management)
3. [Phase 2: Reporting & Analytics](#phase-2-reporting--analytics)
4. [Phase 3: Customization Engine](#phase-3-customization-engine)
5. [Database Schema Summary](#database-schema-summary)
6. [Implementation Timeline](#implementation-timeline)

---

## Executive Summary

### Current State
| Area | Current | Gap |
|------|---------|-----|
| Editable Fields | 5 fields (Google Ads), 1 field (Meta) | Very limited |
| Lead Creation | Webhook/import only | No manual entry |
| Bulk Operations | None | Single record editing only |
| Custom Reports | None | Pre-built dashboards only |
| Customization | Hardcoded fields/picklists | Zero flexibility |

### Target State
- Full lead lifecycle management (create, bulk edit, merge, delete)
- Custom report builder with scheduling and exports
- Admin-configurable custom fields, picklists, and layouts
- Lead scoring and automated assignment rules

---

## Phase 1: Lead Management

### 1.1 Manual Lead Creation

**Problem:** Users cannot manually add leads.

**Solution:** Add "Create Lead" UI for both Google Ads and Meta leads.

#### Database Changes
```sql
-- Track manual entries
ALTER TABLE crm_enhancement ADD COLUMN is_manual_entry BOOLEAN DEFAULT FALSE;
ALTER TABLE crm_enhancement ADD COLUMN created_by_user_id INTEGER REFERENCES users(id);
ALTER TABLE power_dialer_leads ADD COLUMN is_manual_entry BOOLEAN DEFAULT FALSE;
ALTER TABLE power_dialer_leads ADD COLUMN created_by_user_id INTEGER REFERENCES users(id);
```

#### API Endpoints
```
POST /crm/leads
  Body: {
    lead_source: str,
    campaign_id?: int,
    campaign_name?: str,
    status?: str (default: "new"),
    contact_name?: str,
    contact_phone?: str,
    contact_email?: str,
    notes?: str
  }
  Returns: LeadDetail

POST /power-dialer-leads/manual
  Body: {
    full_name: str,
    phone_number: str,
    state?: str,
    facility_name: str,
    notes?: str
  }
  Returns: PowerDialerLeadResponse
```

#### Frontend Components
- `CreateLeadModal.tsx` - Modal form for creating leads
- `CampaignSelector.tsx` - Searchable campaign dropdown

---

### 1.2 Bulk Edit

**Problem:** Must edit leads one at a time.

**Solution:** Multi-select with bulk update capabilities.

#### API Endpoints
```
POST /crm/leads/bulk-update
  Body: {
    lead_ids: int[] (max 100),
    updates: {
      status?: str,
      vob_verified?: bool,
      admitted?: bool,
      rate?: float,
      add_note?: str
    }
  }
  Returns: {
    updated_count: int,
    failed_ids: int[],
    errors: str[]
  }
```

#### Frontend Components
- `BulkSelectToolbar.tsx` - Floating toolbar when items selected
- `BulkEditModal.tsx` - Modal for bulk field updates

#### UI Concept
```
┌─────────────────────────────────────────────────────────────┐
│ ☑ 23 leads selected                                         │
│ [📝 Bulk Edit] [🏷️ Status] [✓ Mark VOB] [🗑️ Delete] [✕]    │
└─────────────────────────────────────────────────────────────┘
```

---

### 1.3 Lead Deletion & Audit Trail

**Problem:** No UI to delete leads, no audit trail.

**Solution:** Soft-delete with audit logging.

#### Database Changes
```sql
-- Soft delete
ALTER TABLE crm_enhancement ADD COLUMN deleted_at TIMESTAMP NULL;
ALTER TABLE crm_enhancement ADD COLUMN deleted_by_user_id INTEGER;

-- Audit log
CREATE TABLE crm_audit_log (
  id SERIAL PRIMARY KEY,
  table_name VARCHAR(100) NOT NULL,
  record_id INTEGER NOT NULL,
  action VARCHAR(20) NOT NULL, -- CREATE, UPDATE, DELETE, RESTORE
  changed_fields JSONB,
  old_values JSONB,
  new_values JSONB,
  user_id INTEGER REFERENCES users(id),
  created_at TIMESTAMP DEFAULT NOW()
);
```

#### API Endpoints
```
DELETE /crm/leads/{lead_id}
DELETE /crm/leads/bulk
POST /crm/leads/{lead_id}/restore
GET /crm/leads/deleted
```

---

### 1.4 Duplicate Management & Merge

**Problem:** Duplicates flagged but cannot be merged.

**Solution:** Duplicate detection dashboard and merge functionality.

#### Database Changes
```sql
CREATE TABLE crm_potential_duplicates (
  id SERIAL PRIMARY KEY,
  lead_type VARCHAR(20) NOT NULL,
  lead_id_1 INTEGER NOT NULL,
  lead_id_2 INTEGER NOT NULL,
  match_score FLOAT NOT NULL,
  match_reasons JSONB,
  status VARCHAR(20) DEFAULT 'pending', -- pending, merged, not_duplicate
  reviewed_at TIMESTAMP,
  created_at TIMESTAMP DEFAULT NOW()
);

CREATE TABLE crm_merge_history (
  id SERIAL PRIMARY KEY,
  primary_lead_id INTEGER NOT NULL,
  merged_lead_ids INTEGER[] NOT NULL,
  merge_strategy JSONB,
  merged_by_user_id INTEGER,
  created_at TIMESTAMP DEFAULT NOW()
);
```

#### API Endpoints
```
GET /crm/duplicates
POST /crm/leads/merge
  Body: {
    primary_lead_id: int,
    secondary_lead_ids: int[],
    field_selections: { field_name: lead_id_to_use }
  }
POST /crm/duplicates/scan  -- Celery background task
```

#### UI Concept - Merge Interface
```
┌───────────────────────────────────────────────────────────────┐
│  Merge Duplicates                              Match: 92%     │
├───────────────────────────────────────────────────────────────┤
│  ┌─────────────────┐    ┌─────────────────┐                   │
│  │ LEAD A (Keep) ◉ │    │ LEAD B (Merge) ○│                   │
│  │ ID: 1234        │    │ ID: 5678        │                   │
│  ├─────────────────┤    ├─────────────────┤                   │
│  │ Phone: 555-1234 │    │ Phone: 555-1234 │  ✓ Match          │
│  │ Name: John    ◉ │    │ Name: J.Smith ○ │                   │
│  │ VOB: Yes      ◉ │    │ VOB: No       ○ │                   │
│  │ Rate: $850    ○ │    │ Rate: $900    ◉ │  ← Pick higher    │
│  └─────────────────┘    └─────────────────┘                   │
│                                                               │
│        [Not a Duplicate]    [Skip]    [Merge Leads]           │
└───────────────────────────────────────────────────────────────┘
```

---

### 1.5 Lead Scoring

**Problem:** No way to prioritize leads.

**Solution:** Configurable scoring based on engagement signals.

#### Database Changes
```sql
CREATE TABLE lead_scoring_rules (
  id SERIAL PRIMARY KEY,
  name VARCHAR(100) NOT NULL,
  rule_type VARCHAR(50) NOT NULL, -- field_value, activity, time_based
  conditions JSONB NOT NULL,
  score_adjustment INTEGER NOT NULL,
  is_active BOOLEAN DEFAULT TRUE,
  facility_id INTEGER REFERENCES facilities(id)
);

ALTER TABLE crm_enhancement ADD COLUMN lead_score INTEGER DEFAULT 0;
ALTER TABLE crm_enhancement ADD COLUMN score_breakdown JSONB DEFAULT '{}';
```

#### Default Scoring Rules
| Rule | Condition | Score |
|------|-----------|-------|
| Has Phone Call | call_count > 0 | +20 |
| Call > 2min | max_call_duration > 120 | +15 |
| VOB Verified | vob_verified == true | +40 |
| Has Rate | rate is not null | +30 |
| Created < 24h | created_within_hours(24) | +15 |
| No Activity 14d | no_activity_days(14) | -20 |
| Status: Lost | status == 'lost' | -50 |

#### UI Concept - Score Badge
```
┌─────────┐
│   85    │  ← Color-coded (green=hot, yellow=warm, red=cold)
│  HOT 🔥 │
└─────────┘

Hover breakdown:
+ 20  Has phone call
+ 25  Multiple calls
+ 40  VOB Verified
+ 15  Created < 24h
- 15  No recent activity
─────────────────────
= 85  Total Score
```

---

### 1.6 Lead Assignment Rules

**Problem:** No automatic lead assignment.

**Solution:** Configurable assignment rules with multiple strategies.

#### Database Changes
```sql
CREATE TABLE lead_assignment_rules (
  id SERIAL PRIMARY KEY,
  name VARCHAR(100) NOT NULL,
  priority INTEGER DEFAULT 0,
  conditions JSONB NOT NULL,
  strategy VARCHAR(50) NOT NULL, -- round_robin, load_balanced, territory
  strategy_config JSONB,
  rep_pool INTEGER[],
  is_active BOOLEAN DEFAULT TRUE
);

CREATE TABLE rep_assignment_metrics (
  id SERIAL PRIMARY KEY,
  user_id INTEGER REFERENCES users(id),
  date DATE NOT NULL,
  leads_assigned INTEGER DEFAULT 0,
  leads_contacted INTEGER DEFAULT 0,
  leads_converted INTEGER DEFAULT 0,
  UNIQUE(user_id, date)
);
```

#### Assignment Strategies
| Strategy | Description |
|----------|-------------|
| `round_robin` | Rotate through reps equally |
| `load_balanced` | Assign to rep with lowest current load |
| `territory` | Assign based on geographic state |
| `specific_rep` | Always assign to specific rep |

#### API Endpoints
```
GET /crm/assignment/rules
POST /crm/assignment/rules
POST /crm/leads/{lead_id}/assign
POST /crm/leads/auto-assign
```

---

### 1.7 Expanded Editable Fields

**Problem:** Only 5 fields editable.

**Solution:** Add contact info and tracking fields.

#### Database Changes
```sql
-- Contact fields
ALTER TABLE crm_enhancement ADD COLUMN contact_name VARCHAR(255);
ALTER TABLE crm_enhancement ADD COLUMN contact_phone VARCHAR(50);
ALTER TABLE crm_enhancement ADD COLUMN contact_email VARCHAR(255);
ALTER TABLE crm_enhancement ADD COLUMN contact_address TEXT;
ALTER TABLE crm_enhancement ADD COLUMN contact_city VARCHAR(100);
ALTER TABLE crm_enhancement ADD COLUMN contact_state VARCHAR(50);
ALTER TABLE crm_enhancement ADD COLUMN contact_zip VARCHAR(20);

-- Tracking fields
ALTER TABLE crm_enhancement ADD COLUMN assigned_to_user_id INTEGER;
ALTER TABLE crm_enhancement ADD COLUMN next_follow_up_at TIMESTAMP;
ALTER TABLE crm_enhancement ADD COLUMN follow_up_notes TEXT;

-- Custom data flexibility
ALTER TABLE crm_enhancement ADD COLUMN custom_fields JSONB DEFAULT '{}';
```

#### Updated Editable Fields (Before → After)
| Before (5 fields) | After (18+ fields) |
|-------------------|-------------------|
| status | status |
| vob_verified | vob_verified |
| admitted | admitted |
| rate | rate |
| notes | notes |
| | contact_name |
| | contact_phone |
| | contact_email |
| | contact_address |
| | contact_city |
| | contact_state |
| | contact_zip |
| | assigned_to_user_id |
| | next_follow_up_at |
| | follow_up_notes |
| | custom_fields.* |

---

## Phase 2: Reporting & Analytics

### 2.1 Custom Report Builder

**Problem:** Only pre-built dashboards exist.

**Solution:** Visual report builder with saved reports.

#### Database Changes
```sql
CREATE TABLE crm_reports (
  id SERIAL PRIMARY KEY,
  name VARCHAR(255) NOT NULL,
  description TEXT,
  report_type VARCHAR(50) NOT NULL, -- table, chart, pivot

  -- Configuration
  data_source VARCHAR(50) NOT NULL, -- leads, calls, campaigns
  columns JSONB NOT NULL,
  filters JSONB DEFAULT '[]',
  grouping JSONB DEFAULT '[]',
  sorting JSONB DEFAULT '[]',
  aggregations JSONB DEFAULT '[]',

  -- Chart settings
  chart_type VARCHAR(50),
  chart_config JSONB,

  -- Access
  is_public BOOLEAN DEFAULT FALSE,
  owner_user_id INTEGER REFERENCES users(id),
  facility_id INTEGER REFERENCES facilities(id),

  created_at TIMESTAMP DEFAULT NOW(),
  updated_at TIMESTAMP DEFAULT NOW()
);

CREATE TABLE crm_report_folders (
  id SERIAL PRIMARY KEY,
  name VARCHAR(100) NOT NULL,
  parent_folder_id INTEGER REFERENCES crm_report_folders(id),
  owner_user_id INTEGER REFERENCES users(id)
);

CREATE TABLE crm_report_schedules (
  id SERIAL PRIMARY KEY,
  report_id INTEGER REFERENCES crm_reports(id),
  schedule_type VARCHAR(20) NOT NULL, -- daily, weekly, monthly
  schedule_config JSONB NOT NULL,
  recipients JSONB NOT NULL,
  export_format VARCHAR(20) DEFAULT 'pdf',
  is_active BOOLEAN DEFAULT TRUE,
  next_run_at TIMESTAMP
);
```

#### Available Data Sources
| Source | Fields |
|--------|--------|
| `leads` | lead_id, status, campaign_name, vob_verified, admitted, rate, lead_score, created_at, state, etc. |
| `calls` | call_id, call_datetime, duration, outcome, caller_state, keyword, etc. |
| `campaigns` | campaign_name, impressions, clicks, cost, conversions, ctr, roas, etc. |
| `meta_leads` | meta_lead_id, full_name, phone, dialer_status, facility, attempts, etc. |

#### API Endpoints
```
GET /crm/reports
POST /crm/reports
GET /crm/reports/{id}
PUT /crm/reports/{id}
DELETE /crm/reports/{id}

POST /crm/reports/{id}/run
POST /crm/reports/{id}/export
  Body: { format: 'csv' | 'excel' | 'pdf' }

POST /crm/reports/preview
GET /crm/reports/schema  -- Available fields/types
```

#### UI Concept - Report Builder
```
┌────────────────────────────────────────────────────────────────────────┐
│  Report Builder                               [Preview] [Save] [Run]   │
├────────────────────────────────────────────────────────────────────────┤
│                                                                        │
│  DATA SOURCE        COLUMNS                                            │
│  ○ Leads           ┌──────────────────────────────────────────────┐   │
│  ○ Calls           │ Campaign │ Status │ VOB │ Count │ Avg Rate   │   │
│  ○ Campaigns       └──────────────────────────────────────────────┘   │
│  ○ Meta Leads                                                          │
│                     FILTERS                                            │
│  AVAILABLE FIELDS  ┌──────────────────────────────────────────────┐   │
│  □ Lead ID         │ Status [equals] [Contacted ▼]                │   │
│  □ Campaign        │ Created [between] [01/01] - [01/31]          │   │
│  □ Status          │ VOB [equals] [Yes ▼]         [+ Add Filter]  │   │
│  □ VOB Verified    └──────────────────────────────────────────────┘   │
│  □ Rate                                                                │
│  □ Lead Score      GROUP BY                                            │
│  □ Created Date    [Campaign Name ▼] then [Status ▼]                   │
│  ...                                                                   │
│                                                                        │
│  PREVIEW                                                    100 rows   │
│  ┌────────────────────────────────────────────────────────────────┐   │
│  │ Campaign Name      │ Status    │ VOB │ Count │ Avg Rate        │   │
│  ├────────────────────────────────────────────────────────────────┤   │
│  │ Forward Recovery   │ Contacted │ Yes │ 45    │ $875.00         │   │
│  │ Forward Recovery   │ New       │ No  │ 67    │ $0.00           │   │
│  │ Wellness Haven     │ Contacted │ Yes │ 31    │ $920.00         │   │
│  └────────────────────────────────────────────────────────────────┘   │
└────────────────────────────────────────────────────────────────────────┘
```

---

### 2.2 Custom Dashboards

**Problem:** Single pre-built dashboard.

**Solution:** Drag-and-drop dashboard builder with widgets.

#### Database Changes
```sql
CREATE TABLE crm_dashboards (
  id SERIAL PRIMARY KEY,
  name VARCHAR(255) NOT NULL,
  description TEXT,
  layout JSONB NOT NULL,
  is_default BOOLEAN DEFAULT FALSE,
  is_public BOOLEAN DEFAULT FALSE,
  owner_user_id INTEGER REFERENCES users(id),
  facility_id INTEGER REFERENCES facilities(id),
  created_at TIMESTAMP DEFAULT NOW()
);

CREATE TABLE crm_dashboard_widgets (
  id SERIAL PRIMARY KEY,
  dashboard_id INTEGER REFERENCES crm_dashboards(id) ON DELETE CASCADE,
  widget_type VARCHAR(50) NOT NULL,
  title VARCHAR(255),

  -- Grid position
  grid_x INTEGER NOT NULL,
  grid_y INTEGER NOT NULL,
  grid_width INTEGER NOT NULL,
  grid_height INTEGER NOT NULL,

  -- Configuration
  config JSONB NOT NULL,
  report_id INTEGER REFERENCES crm_reports(id),
  refresh_interval_seconds INTEGER DEFAULT 0
);
```

#### Widget Types
| Type | Description |
|------|-------------|
| `kpi_card` | Single metric with comparison |
| `chart` | Bar, line, pie, area charts |
| `table` | Mini data table |
| `funnel` | Conversion funnel |
| `map` | Geographic heat map |
| `leaderboard` | Ranked list |

#### UI Concept - Dashboard
```
┌────────────────────────────────────────────────────────────────────────┐
│  My Dashboard                         [+ Add Widget] [Edit] [Share]    │
│  Date Range: [Last 30 Days ▼]                        Auto-refresh: 5m  │
├────────────────────────────────────────────────────────────────────────┤
│                                                                        │
│  ┌─────────────┐ ┌─────────────┐ ┌─────────────┐ ┌─────────────┐      │
│  │ Total Leads │ │ VOB Rate    │ │ Admission   │ │ Avg Rate    │      │
│  │    303      │ │    42%      │ │    28%      │ │   $875      │      │
│  │ ↑ 12%       │ │ ↑ 5%        │ │ ↓ 2%        │ │ ↑ 8%        │      │
│  └─────────────┘ └─────────────┘ └─────────────┘ └─────────────┘      │
│                                                                        │
│  ┌──────────────────────────────┐ ┌────────────────────────────┐      │
│  │ Leads by Campaign            │ │ Conversion Funnel          │      │
│  │ ████████████████ Forward     │ │ ████████████ Leads         │      │
│  │ ████████████ Wellness        │ │ ██████████ Contacted       │      │
│  │ ████████ Recovery            │ │ ██████ VOB Verified        │      │
│  └──────────────────────────────┘ └────────────────────────────┘      │
│                                                                        │
│  ┌──────────────────────────────────────────────────────────────┐     │
│  │ Leads Over Time                                               │     │
│  │    ╭─╮                                                        │     │
│  │   ╭╯ ╰╮  ╭──╮                                                 │     │
│  │ ──╯    ╰──╯  ╰───                                             │     │
│  └──────────────────────────────────────────────────────────────┘     │
└────────────────────────────────────────────────────────────────────────┘
```

---

### 2.3 Export & Scheduling

**Problem:** Cannot export data or schedule reports.

**Solution:** Multiple export formats and scheduled delivery.

#### Export Formats
| Format | Description |
|--------|-------------|
| CSV | Raw data export |
| Excel | Formatted with headers, filters, styling |
| PDF | Formatted report with rendered charts |

#### Scheduling Options
| Schedule | Configuration |
|----------|---------------|
| Daily | Time of day |
| Weekly | Day of week + time |
| Monthly | Day of month + time |

#### Celery Tasks
```python
@celery.task
def run_scheduled_report(schedule_id: int):
    schedule = get_report_schedule(schedule_id)
    result = execute_report(schedule.report_id)
    file_path = export_report(result, schedule.export_format)

    for recipient in schedule.recipients:
        send_report_email(recipient['email'], file_path)
```

---

## Phase 3: Customization Engine

### 3.1 Custom Fields

**Problem:** Fixed schema, no facility-specific fields.

**Solution:** Admin-configurable custom fields stored in JSONB.

#### Database Changes
```sql
CREATE TABLE crm_custom_field_definitions (
  id SERIAL PRIMARY KEY,
  entity_type VARCHAR(50) NOT NULL, -- lead, meta_lead, call
  field_name VARCHAR(100) NOT NULL,
  field_label VARCHAR(255) NOT NULL,
  field_type VARCHAR(50) NOT NULL,

  -- Configuration
  is_required BOOLEAN DEFAULT FALSE,
  default_value TEXT,
  placeholder TEXT,
  help_text TEXT,

  -- For picklists
  picklist_options JSONB,

  -- Validation
  validation_rules JSONB,

  -- Display
  display_order INTEGER DEFAULT 0,
  is_visible_in_list BOOLEAN DEFAULT FALSE,
  is_searchable BOOLEAN DEFAULT FALSE,

  -- Scope
  facility_id INTEGER REFERENCES facilities(id),
  is_active BOOLEAN DEFAULT TRUE,

  UNIQUE(entity_type, field_name, facility_id)
);
```

#### Field Types
| Type | Description | Validation Options |
|------|-------------|-------------------|
| `text` | Single line text | min_length, max_length, pattern |
| `textarea` | Multi-line text | min_length, max_length |
| `number` | Numeric value | min, max, decimal_places |
| `currency` | Currency amount | min, max |
| `date` | Date picker | min_date, max_date |
| `datetime` | Date and time | min_date, max_date |
| `boolean` | Yes/No toggle | - |
| `picklist` | Single select | options |
| `multi_picklist` | Multi-select | options, max_selections |
| `email` | Email address | pattern |
| `phone` | Phone number | pattern |
| `url` | URL field | pattern |

#### API Endpoints
```
GET /crm/custom-fields
POST /crm/custom-fields
PUT /crm/custom-fields/{id}
DELETE /crm/custom-fields/{id}

GET /crm/leads/{id}/custom-fields
PATCH /crm/leads/{id}/custom-fields
```

#### UI Concept - Custom Field Admin
```
┌────────────────────────────────────────────────────────────────────────┐
│  Custom Fields                                        [+ Add Field]    │
│  Entity: [Leads ▼]   Facility: [All Facilities ▼]                     │
├────────────────────────────────────────────────────────────────────────┤
│                                                                        │
│  ┌────────────────────────────────────────────────────────────────┐   │
│  │ ≡  Insurance Provider  │ Picklist  │ Required │ [Edit] [Delete]│   │
│  │    Options: Aetna, BCBS, Cigna, United, Other                  │   │
│  └────────────────────────────────────────────────────────────────┘   │
│                                                                        │
│  ┌────────────────────────────────────────────────────────────────┐   │
│  │ ≡  Policy Number       │ Text      │ Optional │ [Edit] [Delete]│   │
│  │    Max length: 50                                              │   │
│  └────────────────────────────────────────────────────────────────┘   │
│                                                                        │
│  ┌────────────────────────────────────────────────────────────────┐   │
│  │ ≡  Referral Source     │ Picklist  │ Optional │ [Edit] [Delete]│   │
│  │    Options: Google, Doctor, Family, Self, Other                │   │
│  └────────────────────────────────────────────────────────────────┘   │
│                                                                        │
│  💡 Drag to reorder. Custom fields appear below standard fields.      │
└────────────────────────────────────────────────────────────────────────┘
```

---

### 3.2 Configurable Picklists

**Problem:** Status options hardcoded.

**Solution:** Admin-configurable picklist values.

#### Database Changes
```sql
CREATE TABLE crm_picklist_definitions (
  id SERIAL PRIMARY KEY,
  picklist_name VARCHAR(100) NOT NULL,
  entity_type VARCHAR(50) NOT NULL,
  is_system BOOLEAN DEFAULT FALSE,
  allow_custom_values BOOLEAN DEFAULT FALSE
);

CREATE TABLE crm_picklist_values (
  id SERIAL PRIMARY KEY,
  picklist_id INTEGER REFERENCES crm_picklist_definitions(id),
  value VARCHAR(100) NOT NULL,
  label VARCHAR(255) NOT NULL,
  color VARCHAR(7),
  icon VARCHAR(50),
  is_active BOOLEAN DEFAULT TRUE,
  is_default BOOLEAN DEFAULT FALSE,
  display_order INTEGER DEFAULT 0,
  facility_id INTEGER REFERENCES facilities(id),
  UNIQUE(picklist_id, value, facility_id)
);

-- Seed system picklists
INSERT INTO crm_picklist_definitions (picklist_name, entity_type, is_system) VALUES
  ('lead_status', 'lead', true),
  ('vob_status', 'lead', true),
  ('dialer_status', 'meta_lead', true),
  ('call_outcome', 'call', true);
```

#### API Endpoints
```
GET /crm/picklists
GET /crm/picklists/{name}/values
POST /crm/picklists/{name}/values
PUT /crm/picklists/{name}/values/{id}
DELETE /crm/picklists/{name}/values/{id}
POST /crm/picklists/{name}/values/reorder
```

---

### 3.3 Page Layout Configuration

**Problem:** Fixed page layouts.

**Solution:** Admin-configurable field arrangements.

#### Database Changes
```sql
CREATE TABLE crm_page_layouts (
  id SERIAL PRIMARY KEY,
  name VARCHAR(255) NOT NULL,
  entity_type VARCHAR(50) NOT NULL,
  page_type VARCHAR(50) NOT NULL, -- detail, edit, list, create

  sections JSONB NOT NULL,
  /* Example:
  {
    "sections": [
      {
        "name": "Contact Information",
        "columns": 2,
        "fields": [
          { "name": "contact_name", "column": 1, "row": 1 },
          { "name": "contact_phone", "column": 2, "row": 1 }
        ]
      }
    ]
  }
  */

  facility_id INTEGER REFERENCES facilities(id),
  role VARCHAR(50),
  is_default BOOLEAN DEFAULT FALSE,
  is_active BOOLEAN DEFAULT TRUE,

  UNIQUE(entity_type, page_type, facility_id, role)
);
```

#### API Endpoints
```
GET /crm/layouts
GET /crm/layouts/{id}
POST /crm/layouts
PUT /crm/layouts/{id}
DELETE /crm/layouts/{id}
GET /crm/layouts/effective  -- Get layout for current context
```

---

## Database Schema Summary

### New Tables

| Table | Purpose | Phase |
|-------|---------|-------|
| `crm_audit_log` | Track all changes | 1.3 |
| `crm_potential_duplicates` | Duplicate review queue | 1.4 |
| `crm_merge_history` | Merged lead tracking | 1.4 |
| `lead_scoring_rules` | Scoring configuration | 1.5 |
| `lead_assignment_rules` | Assignment configuration | 1.6 |
| `rep_assignment_metrics` | Rep performance | 1.6 |
| `crm_reports` | Saved reports | 2.1 |
| `crm_report_folders` | Report organization | 2.1 |
| `crm_report_schedules` | Scheduled delivery | 2.1 |
| `crm_dashboards` | Custom dashboards | 2.2 |
| `crm_dashboard_widgets` | Dashboard widgets | 2.2 |
| `crm_custom_field_definitions` | Custom field metadata | 3.1 |
| `crm_picklist_definitions` | Picklist configuration | 3.2 |
| `crm_picklist_values` | Picklist options | 3.2 |
| `crm_page_layouts` | Layout configuration | 3.3 |

### Column Additions

| Table | New Columns |
|-------|-------------|
| `crm_enhancement` | is_manual_entry, created_by_user_id, deleted_at, contact_*, lead_score, score_breakdown, custom_fields, assigned_to_user_id, next_follow_up_at |
| `power_dialer_leads` | is_manual_entry, created_by_user_id, deleted_at, lead_score, custom_fields |

---

## Implementation Timeline

### Phase 1: Lead Management (8-10 weeks)

| Feature | Effort | Week |
|---------|--------|------|
| 1.1 Manual Lead Creation | 1 week | 1 |
| 1.2 Bulk Edit | 1.5 weeks | 2-3 |
| 1.3 Deletion & Audit | 1.5 weeks | 3-4 |
| 1.4 Duplicate Management | 2 weeks | 5-6 |
| 1.5 Lead Scoring | 2 weeks | 7-8 |
| 1.6 Assignment Rules | 2 weeks | 9-10 |
| 1.7 Expanded Fields | 1 week | 10 |

### Phase 2: Reporting (6-8 weeks)

| Feature | Effort | Week |
|---------|--------|------|
| 2.1 Report Builder | 3 weeks | 11-13 |
| 2.2 Custom Dashboards | 2.5 weeks | 14-16 |
| 2.3 Export & Scheduling | 1.5 weeks | 17-18 |

### Phase 3: Customization (5-6 weeks)

| Feature | Effort | Week |
|---------|--------|------|
| 3.1 Custom Fields | 2 weeks | 19-20 |
| 3.2 Configurable Picklists | 1.5 weeks | 21-22 |
| 3.3 Page Layouts | 2 weeks | 23-24 |

### Visual Timeline
```
Week   1  2  3  4  5  6  7  8  9  10 11 12 13 14 15 16 17 18 19 20 21 22 23 24
       ├──────────────────────────────┼────────────────────────┼───────────────┤
       │        PHASE 1               │       PHASE 2          │    PHASE 3    │
       │     Lead Management          │   Reporting/Analytics  │ Customization │
       ├──────────────────────────────┼────────────────────────┼───────────────┤
       [1.1][1.2  ][1.3  ][1.4    ][1.5    ][1.6    ][2.1       ][2.2    ][2.3]
                                                                [3.1   ][3.2][3.3  ]
```

**Total: 19-24 weeks (~5-6 months)**

---

## Priority Recommendations

### Must-Have (MVP)
1. **1.1 Manual Lead Creation** - Critical for data entry
2. **1.2 Bulk Edit** - Huge time saver
3. **1.7 Expanded Fields** - Enables contact tracking
4. **2.1 Report Builder** (basic) - Self-service analytics

### Should-Have
5. **1.3 Deletion & Audit** - Data hygiene
6. **1.5 Lead Scoring** - Prioritization
7. **2.2 Custom Dashboards** - Personalization
8. **3.1 Custom Fields** - Flexibility

### Nice-to-Have
9. **1.4 Duplicate Management** - Data quality
10. **1.6 Assignment Rules** - Automation
11. **2.3 Export & Scheduling** - Convenience
12. **3.2 Configurable Picklists** - Customization
13. **3.3 Page Layouts** - Advanced customization

---

## Next Steps

1. [ ] Review plan with stakeholders
2. [ ] Prioritize features for MVP
3. [ ] Create database migration scripts for Phase 1
4. [ ] Set up feature flags for gradual rollout
5. [ ] Begin Phase 1.1 - Manual Lead Creation

---

**Document Version:** 1.0
**Last Updated:** 2026-01-26
**Author:** Claude AI
