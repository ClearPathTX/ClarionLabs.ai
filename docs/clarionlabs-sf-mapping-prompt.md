# Salesforce Field & Stage Mapping — ClarionLabs Implementation Prompt

## Context

ClarionLabs.ai is our SaaS frontend. CPTS-backend is our data pipeline that syncs Salesforce leads, CTM calls, Google Ads, and Meta Ads data, then cross-enriches them into a `crm_enhancement` table for attribution reporting.

We've hit a fundamental problem: **every org's Salesforce is different**, and our current auto-mapping approach can't reliably figure out which SF fields map to our standard concepts. This causes two concrete failures:

### Failure 1: Phone Matching

Our cross-enrichment service matches SF leads to CTM calls by phone number. Currently it uses the standard `Phone` field on the Lead object. For our internal org, `Phone` is the caller's personal phone — it works. For Flagler Health & Wellness (our first external client), `Phone` is a general contact number (provider line, facility number, etc.), NOT the patient/caller's actual phone. The patient's phone is in a custom field called `Patient_Phone_Number__c` stored in JSONB `custom_fields`. Result: **zero phone matches** for Flagler despite having 372k leads and 1M+ CTM calls.

The data proves this — hash-based analysis shows 0 overlap between `Lead.Phone` and CTM `caller_phone`, but `Patient_Phone_Number__c` has 3,691 entries that likely do match.

### Failure 2: Stage/Status Mapping

Our `crm_enhancement` table has columns like `stage_status`, `vob_status`, `admitted`, and `vob_verified`. For our internal org, these map to `Stage_Status__c` and `VOB_Status__c` because the auto-mapper finds them by name. Flagler doesn't have `Stage_Status__c` at all — their stages are in the standard `Status` picklist with completely different values (`Qualified`, `VOB`, `No Funds/State Insurance`, etc.). Result: `stage_status` and `vob_status` are always null for Flagler, and the `admitted`/`vob_verified` booleans are always false.

### Why Auto-Mapping Fails

The existing `OrganizationSalesforceField` table has an auto-mapper (`mapped_to_standard` with `is_auto_mapped=True`, `mapping_confidence` scores). It handles obvious fields fine:
- `Phone` → `phone` (confidence 1.0)
- `Email` → `email` (confidence 1.0)
- `GCLID__c` → `gclid` (confidence 1.0)

But it cannot know:
- That `Patient_Phone_Number__c` is the field we should match against CTM callers
- That Flagler's `Status` picklist value `VOB` means the same as our internal org's `Stage_Status__c` value `Pending VOB`
- That `Qualified` in Flagler's SF means the lead has progressed past initial screening
- That a field called `Phone__c` labeled "Caller Phone" on the Opportunity object is actually the caller's phone

Every treatment center, clinic, and healthcare org customizes Salesforce differently. We cannot guess our way through this.

---

## Solution: Required Field & Stage Mapping During Salesforce OAuth Setup

When an org connects their Salesforce account through OAuth on ClarionLabs, we need to require them to map their SF fields to our standardized field set before they can proceed. This is a **blocking step** — without it, the cross-enrichment will produce garbage data.

### The Flow

1. Org clicks "Connect Salesforce" → OAuth flow completes
2. CPTS-backend automatically discovers all SF objects and fields (this already happens — populates `organization_salesforce_fields`)
3. **NEW**: ClarionLabs presents the mapping UI
4. User maps their SF fields to our standard fields and maps their picklist values to our standard stages
5. Mappings are saved (see schema section below)
6. Only after mapping is complete does the org's data sync begin

### What Needs to Be Mapped

There are two types of mapping needed:

#### Type 1: Field Mapping (which SF field = which concept)

These are the standard fields CPTS-backend needs. Group them by category in the UI:

**Required Fields** (must map before proceeding):
| Standard Field | Description | Expected SF Field Type | Example: Internal Org | Example: Flagler |
|---|---|---|---|---|
| `caller_phone` | The phone number of the person who calls/inquires. This is matched against CTM caller data for attribution. | phone, string | `Phone` | `Patient_Phone_Number__c` |
| `lead_status` | The primary status/disposition field used to track where a lead is in the pipeline. | picklist | `Stage_Status__c` | `Status` |

**Optional Fields** (enhance data if mapped):
| Standard Field | Description | Expected SF Field Type |
|---|---|---|
| `phone` | Standard/general lead phone (may differ from caller_phone) | phone |
| `mobile_phone` | Mobile phone | phone |
| `vob_status` | VOB/verification of benefits status | picklist, string |
| `rate` | Insurance rate or payment amount | currency, double |
| `call_note` | Short call notes or disposition notes | string, textarea |
| `gclid` | Google Click ID (usually auto-mapped fine) | string |
| `patient_name` | Patient/client name (may differ from lead name) | string |
| `referral_source` | How the lead was referred | picklist, string |

**Note on `caller_phone`**: This is the most critical mapping. The UI should explain: *"Which field contains the phone number of the person who actually calls your tracking numbers? This is used to match calls to leads for attribution. This may NOT be the standard Phone field — it could be a custom field like 'Patient Phone', 'Caller Phone', 'Guest Phone', etc."*

#### Type 2: Stage/Value Mapping (which picklist values = which pipeline stages)

Once the user maps their `lead_status` field, we need them to map the picklist values from that field to our standardized pipeline stages. Our standard stages represent the treatment center intake funnel:

| Standard Stage | Description | Example: Internal Org Values | Example: Flagler Values |
|---|---|---|---|
| `new` | Fresh lead, no contact yet | `Open` | `New` |
| `contacted` | Attempted or made contact | `Attempted Contact`, `Engaged` | `Follow-Up` |
| `qualified` | Lead is qualified/seeking treatment | `Needs Assessment`, `Pitched` | `Qualified` |
| `pending_vob` | VOB submitted, waiting for results | `Pending VOB` | `VOB` |
| `vob_approved` | VOB came back approved | `Viable_VOB`, `Viable VOB Responsive` | *(no direct equivalent)* |
| `vob_denied` | VOB denied or patient has no usable insurance | *(handled via vob_status field)* | `No Funds/State Insurance` |
| `pending_admit` | Cleared for admission, arranging logistics | `Pending Admit` | *(no direct equivalent)* |
| `admitted` | Patient admitted to facility | `Admitted` | *(no direct equivalent)* |
| `closed` | Lead closed (any reason) | `Closed` | *(no direct equivalent)* |
| `disqualified` | Not seeking treatment, wrong number, etc. | *(handled via status field)* | `Not Seeking Help`, `NOT SA/MH`, `Hang Up`, `Unqualified` |

**The UI for stage mapping should:**
1. After the user selects their `lead_status` field, fetch its picklist values (already stored in `organization_salesforce_fields.picklist_values`)
2. Present each picklist value with a dropdown to map to one of our standard stages (or "Unmapped/Other")
3. Allow multiple picklist values to map to the same standard stage (e.g., both `Viable_VOB` and `Viable VOB Responsive` → `vob_approved`)
4. Pre-populate obvious mappings where the name clearly matches (e.g., `Admitted` → `admitted`)

---

## Schema

### Existing Table: `organization_salesforce_fields`

This table already exists and has the `mapped_to_standard` column. Currently it's populated by the auto-mapper. The field mapping UI should **update this table** — set `mapped_to_standard` to the user's chosen standard field name, `is_auto_mapped = false`, and `mapping_confidence = 1.0`.

Key columns:
```
id, organization_id, object_id, field_api_name, field_label, field_type,
is_custom, mapped_to_standard, is_auto_mapped, mapping_confidence, picklist_values
```

The `mapped_to_standard` values we care about (used by CPTS-backend enrichment):
- `caller_phone` — **NEW** — the phone to match against CTM callers
- `phone` — standard lead phone
- `mobile_phone` — mobile phone
- `stage_status` — the primary status/stage field
- `vob_status` — VOB status field
- `rate` — rate/payment field
- `call_note` — call notes field
- `gclid` — Google Click ID
- `email` — email
- `first_name`, `last_name` — name fields

### New Table: `organization_stage_mappings`

This is needed to map picklist values to our standard stages. Suggested schema:

```sql
CREATE TABLE organization_stage_mappings (
    id SERIAL PRIMARY KEY,
    organization_id VARCHAR(36) NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,

    -- Which SF field this mapping is for (FK to the field that is mapped_to_standard='lead_status')
    salesforce_field_id INTEGER NOT NULL REFERENCES organization_salesforce_fields(id) ON DELETE CASCADE,

    -- The raw Salesforce picklist value
    salesforce_value VARCHAR(255) NOT NULL,

    -- Our standardized stage
    standard_stage VARCHAR(50) NOT NULL,  -- new, contacted, qualified, pending_vob, vob_approved, vob_denied, pending_admit, admitted, closed, disqualified

    -- Metadata
    created_at TIMESTAMPTZ DEFAULT NOW(),
    updated_at TIMESTAMPTZ DEFAULT NOW(),

    UNIQUE(organization_id, salesforce_field_id, salesforce_value)
);
```

### New Column on `organizations` (or a flag table)

We need a way to know whether an org has completed their SF mapping. Either:
- Add `sf_mapping_completed_at TIMESTAMPTZ` to the `organizations` table, OR
- Check if any `mapped_to_standard = 'caller_phone'` AND `mapped_to_standard = 'lead_status'` fields exist with `is_auto_mapped = false`

---

## API Endpoints Needed (ClarionLabs)

### 1. `GET /api/organizations/{org_id}/salesforce/fields`
Return all discovered SF fields for the Lead object, grouped by type. Include current `mapped_to_standard` values so the UI can show what's already mapped. Filter to show primarily Lead object fields (object_api_name = 'Lead'), but allow seeing other objects too.

### 2. `PUT /api/organizations/{org_id}/salesforce/field-mappings`
Save field mappings. Request body:
```json
{
  "mappings": [
    {"field_id": 123, "mapped_to_standard": "caller_phone"},
    {"field_id": 456, "mapped_to_standard": "lead_status"},
    {"field_id": 789, "mapped_to_standard": "vob_status"}
  ]
}
```
This updates `organization_salesforce_fields.mapped_to_standard`, sets `is_auto_mapped = false`, `mapping_confidence = 1.0`.

### 3. `GET /api/organizations/{org_id}/salesforce/fields/{field_id}/picklist-values`
Return the picklist values for a specific field (from `organization_salesforce_fields.picklist_values`). Used after the user selects their `lead_status` field to populate the stage mapping UI.

### 4. `PUT /api/organizations/{org_id}/salesforce/stage-mappings`
Save stage value mappings. Request body:
```json
{
  "field_id": 456,
  "mappings": [
    {"salesforce_value": "New", "standard_stage": "new"},
    {"salesforce_value": "Qualified", "standard_stage": "qualified"},
    {"salesforce_value": "VOB", "standard_stage": "pending_vob"},
    {"salesforce_value": "No Funds/State Insurance", "standard_stage": "vob_denied"},
    {"salesforce_value": "Not Seeking Help", "standard_stage": "disqualified"},
    {"salesforce_value": "Hang Up", "standard_stage": "disqualified"}
  ]
}
```

### 5. `GET /api/organizations/{org_id}/salesforce/mapping-status`
Return whether the org has completed the required mappings. Used to gate the sync start.
```json
{
  "field_mapping_complete": true,
  "stage_mapping_complete": false,
  "missing_required_fields": ["lead_status"],
  "unmapped_stages": ["Comp Call", "LTFU Potential"]
}
```

---

## How CPTS-Backend Will Use the Mappings

Once ClarionLabs saves these mappings, CPTS-backend's `CrossEnrichmentService` will use them during enrichment. The changes on our side are straightforward:

### Phone Matching
Currently `_match_by_phone()` checks `lead.phone` and `lead.mobile_phone`. After this change, it will:
1. Query `organization_salesforce_fields` for the field mapped to `caller_phone`
2. If it's a custom field (like `Patient_Phone_Number__c`), extract the value from `lead.custom_fields[field_api_name]`
3. If it's a standard field (`Phone`, `MobilePhone`), use the existing ORM attribute
4. Still check standard `phone` and `mobile_phone` as fallbacks

### Stage Resolution
Currently `_load_crm_field_mappings()` returns a dict like `{'stage_status': 'Stage_Status__c', 'vob_status': 'VOB_Status__c'}`. The enrichment then reads `lead.custom_fields['Stage_Status__c']` and uses it directly. After this change:
1. The `stage_status` mapping tells us WHICH field to read
2. The `organization_stage_mappings` table tells us how to INTERPRET the values
3. For example, if a Flagler lead has `Status = 'VOB'`, we look up the mapping and know that means `pending_vob` in our standard stages
4. The `admitted` boolean on `crm_enhancement` becomes: `standard_stage == 'admitted'`
5. The `vob_verified` boolean becomes: `standard_stage == 'vob_approved'`

This means the CRM enhancement table will have consistent, comparable data across all orgs regardless of how their Salesforce is configured.

---

## UI/UX Considerations

1. **Make it a wizard/stepper**: Step 1 = Field Mapping, Step 2 = Stage Mapping, Step 3 = Confirmation
2. **Show field metadata**: When listing SF fields for mapping, show the field label, API name, type, and whether it's custom. This helps the user identify the right field.
3. **Pre-populate obvious mappings**: The auto-mapper already handles `Phone` → `phone`, `Email` → `email`, etc. Show these as pre-filled but editable.
4. **Highlight the critical question**: The `caller_phone` mapping needs a clear explanation. Something like: *"When a potential patient calls one of your tracking numbers, which Salesforce field stores their phone number? This is often a custom field like 'Patient Phone' or 'Caller Phone' — it may not be the standard Phone field."*
5. **Allow "Same as Phone"**: If an org's standard `Phone` field IS the caller's phone (like our internal org), they should be able to just say "same as Phone" rather than mapping a separate field.
6. **Stage mapping should show examples**: When mapping stages, show the count of leads in each picklist value so the user can see which values are actually used. The `picklist_values` JSONB has `active` flags too.
7. **Allow re-mapping**: Orgs should be able to come back and change mappings later (settings page). After a re-mapping, the next sync will use the new mappings.

---

## Migration Notes

- The `organization_salesforce_fields` table already exists — no migration needed for field mappings, just UI to update `mapped_to_standard`.
- The `organization_stage_mappings` table is new and needs a migration. Since ClarionLabs manages its own migrations, create this in ClarionLabs. CPTS-backend will read from it (shared database).
- Add the standard stage values as an enum or constant list that both ClarionLabs and CPTS-backend reference: `new`, `contacted`, `qualified`, `pending_vob`, `vob_approved`, `vob_denied`, `pending_admit`, `admitted`, `closed`, `disqualified`.

---

## Real Data for Testing

**Internal org** (`00000000-0000-4000-a000-000000000001`):
- `Phone` = caller's phone (standard field works)
- `Stage_Status__c` = primary pipeline stage (custom field, 10+ values)
- `VOB_Status__c` = VOB status (Approved, Not Approved, Sent for VOB, etc.)
- Auto-mapping works fine for this org

**Flagler Health & Wellness** (`cf436d1f-fe96-4a84-a15e-7530d8eb6b90`):
- `Phone` = general contact number (NOT the caller) — 369k leads with this
- `Patient_Phone_Number__c` = patient's actual phone — 3,691 leads (in custom_fields JSONB)
- No `Stage_Status__c` field at all
- `Status` (standard picklist) = primary pipeline field with 24 values
- No `VOB_Status__c` — VOB tracking appears to be in the `Status` picklist value `VOB`
- 372k total leads, 1M+ CTM calls
