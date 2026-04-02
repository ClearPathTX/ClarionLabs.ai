# Salesforce Field & Stage Mapping — Implementation Plan

## Context

Every org customizes Salesforce differently. Our current auto-mapping approach fails for external clients like Flagler Health & Wellness:
- **Phone matching failure**: Flagler's `Phone` is a general number, not the caller's phone. Caller phone is in `Patient_Phone_Number__c` → zero CTM matches despite 372k leads + 1M CTM calls.
- **Stage/status failure**: Flagler has no `Stage_Status__c` — uses standard `Status` picklist with different values → `stage_status`/`vob_status` always null, `admitted`/`vob_verified` always false.

**Solution**: A blocking wizard during SF setup where users map their custom fields to our standard concepts and their picklist values to our standard pipeline stages. This enables any Salesforce org to work correctly with ClarionLabs without code changes.

---

## Key Design Decisions

| Question | Decision |
|---|---|
| **Trigger point** | Post-OAuth redirect goes to `/saas/salesforce-mapping?new=true`. Banner on Connections page for unmapped orgs. "Configure Mapping" button for remapping. |
| **"Same as Phone" for caller_phone** | Checkbox in UI. If checked, set `mapped_to_standard='caller_phone'` on the `Phone` field record itself. One field, one `mapped_to_standard` value. |
| **Auto-mapped fields** | Pre-populated and editable. Show "(auto-detected)" badge + confidence score. |
| **Object scope** | Phase 1: Lead object only. UI filters to `object_api_name='Lead'`. Schema supports extension later. |
| **Re-mapping** | Always accessible via "Configure Mapping" button on SF connection card + Settings. When re-mapping (not first time), show warning modal: "Changing mappings will re-process all your Salesforce data. This may take several minutes and temporarily affect reporting." Requires explicit confirmation before saving. |
| **Gate sync?** | No. Sync runs after OAuth as-is. After mapping save, dispatch `saas.salesforce_apply_mappings` Celery task to CPTS for re-enrichment. |
| **CPTS re-enrichment** | `POST /complete` dispatches `celery_app.send_task('saas.salesforce_apply_mappings', ...)` — same pattern as `saas.salesforce_initial_setup` in `saas_api.py:1984`. |

---

## Step 1: Database — Models for Existing Tables

**Files**: `app/models/sqlalchemy_models.py`

The `organization_salesforce_objects` and `organization_salesforce_fields` tables exist in prod (migration 065) but have **no SQLAlchemy models**. Add them near line ~3930 after `OrganizationSalesforceCampaignMember`.

### `OrganizationSalesforceObject` model
- Table: `organization_salesforce_objects`
- Columns: `id`, `organization_id` (FK organizations), `object_api_name`, `object_label`, `object_label_plural`, `is_custom`, `is_queryable`, `is_searchable`, `is_createable`, `is_updateable`, `is_deletable`, `record_count`, `record_count_updated_at`, `sync_enabled`, `sync_priority`, `last_sync_at`, `last_sync_record_count`, `last_sync_status`, `historical_sync_status`, `historical_sync_completed_at`, `discovered_at`, `updated_at`
- Relationship: `fields = relationship("OrganizationSalesforceField", back_populates="sf_object", cascade="all, delete-orphan")`

### `OrganizationSalesforceField` model
- Table: `organization_salesforce_fields`
- Columns: `id`, `organization_id` (FK), `object_id` (FK organization_salesforce_objects), `field_api_name`, `field_label`, `field_type`, `field_length`, `is_custom`, `is_required`, `is_unique`, `is_filterable`, `is_sortable`, `reference_to`, `picklist_values` (JSONB), `mapped_to_standard`, `is_auto_mapped`, `mapping_confidence`, `sync_enabled`, `include_in_query`, `discovered_at`, `updated_at`
- Relationships: `sf_object = relationship("OrganizationSalesforceObject", back_populates="fields")`, `stage_mappings = relationship("OrganizationStageMapping", back_populates="source_field")`

Add back-references on `Organization` model: `salesforce_objects`, `salesforce_fields`

---

## Step 2: Database — New Migration `101_add_stage_mappings_and_sf_completed`

**File**: `alembic/versions/101_add_stage_mappings_and_sf_completed.py` (revises: `100_add_good_call_chunks`)

### New table: `organization_stage_mappings`

| Column | Type | Notes |
|---|---|---|
| `id` | Integer PK | autoincrement |
| `organization_id` | String(36) FK organizations | NOT NULL, CASCADE delete |
| `source_field_id` | Integer FK organization_salesforce_fields | NOT NULL, CASCADE delete |
| `source_value` | String(255) | NOT NULL — raw SF picklist value |
| `standard_stage` | String(100) | NOT NULL — normalized stage |
| `display_order` | Integer | default 0 |
| `is_active` | Boolean | default True |
| `created_at` | DateTime(tz) | default NOW() |
| `updated_at` | DateTime(tz) | default NOW() |

- UniqueConstraint: `(organization_id, source_field_id, source_value)`
- Index: `(organization_id, standard_stage)`
- RLS policy on `organization_id` for `app_user`

### New column on `organizations`
- `sf_mapping_completed_at` — DateTime(timezone=True), nullable

### New model: `OrganizationStageMapping`
Add to `app/models/sqlalchemy_models.py` alongside the other SF models.

---

## Step 3: Constants — `app/constants/salesforce_mapping.py`

New file defining shared constants:

### `STANDARD_FIELD_CONCEPTS` dict (10 concepts)

**Required:**
| Concept | Label | Why | Source |
|---|---|---|---|
| `caller_phone` | Caller Phone | The phone number of the person who calls tracking numbers. Used to match CTM calls to SF leads. Flagler's caller phone is in `Patient_Phone_Number__c`, not the standard `Phone` field. | CPTS CTM→SF phone matching logic |
| `lead_status` | Lead Status / Pipeline Stage | The primary status/disposition picklist that tracks where a lead is in the intake pipeline. Powers all synth_report funnel metrics. | `synth_report_api.py` hardcoded `VOB_STAGE_STATUSES` / `ADMIT_STAGE_STATUSES` |

**Optional:**
| Concept | Label | Why | Source |
|---|---|---|---|
| `phone` | General Phone | Standard phone field (may differ from caller phone). Display in CRM. | CRM lead detail pages |
| `mobile_phone` | Mobile Phone | Mobile/cell for SMS (SendBlue). | SMS inbox, CRM |
| `vob_status` | VOB Status | Separate insurance VOB tracking field (some orgs have dedicated `VOB_Status__c`). | `synth_report_api.py` VOB metrics |
| `rate` | Rate / Revenue | Expected revenue / insurance rate. | `synth_report_api.py` revenue calculations |
| `call_note` | Call Notes | Call disposition notes written back to SF. | Auto-dialer claim modal, `salesforce_service.py` note sync |
| `gclid` | Google Click ID | Google Ads click ID for offline conversion attribution. | CPTS Google Ads conversion sync |
| `patient_name` | Patient Name | Behavioral health: patient is often not the caller (family member calls). | CRM lead display |
| `admit_date` | Admission Date | Many orgs track admit date in a custom field (Admit_Date__c, Admission_Date__c) rather than ConvertedDate. Needed for time-to-admit metrics. | Clinical reporting |

**Removed:**
- `referral_source` — Salesforce standard `LeadSource` is already pulled into `OrganizationSalesforceLead.lead_source` by CPTS. Not a custom field, doesn't need mapping.

### `STANDARD_STAGES` dict (12 stages)

Derived from the behavioral health treatment center intake funnel and the hardcoded values in `synth_report_api.py`.

| Stage | Order | Color | Why | Derived From |
|---|---|---|---|---|
| `new` | 1 | Blue | Fresh lead, no contact yet. | Universal CRM concept |
| `contacted` | 2 | Green | Attempted or made contact. | Universal CRM concept |
| `qualified` | 3 | Purple | Lead is qualified and seeking treatment. | `synth_report_api.py` "Pitched" concept |
| `pending_vob` | 4 | Yellow | Insurance VOB submitted, waiting for results. | `_DEFAULT_VOB_STAGE_STATUSES`: "Pending VOB" |
| `vob_approved` | 5 | Cyan | VOB approved / viable insurance. | `_DEFAULT_VOB_STAGE_STATUSES`: "Viable VOB", "Viable_VOB" |
| `vob_denied` | 6 | Red | VOB denied or no usable insurance. | Inverse of vob_approved |
| `pending_admit` | 7 | Light purple | Cleared for admission, arranging logistics. | `_DEFAULT_VOB_STAGE_STATUSES`: "Pending Admit" |
| `admitted` | 8 | Bright green | Patient admitted to facility. **The conversion event.** | `_DEFAULT_ADMIT_STAGE_STATUSES`: "Admitted" |
| `referred_out` | 9 | Orange | Lead referred to partner facility. Positive outcome (patient got help) but not at this facility. Distinct from closed/disqualified — tracks capacity and referral patterns, not lead quality. | Internal org has 308 "Referred Out" leads; was in `_DEFAULT_VOB_STAGE_STATUSES` as "Referred Out" |
| `closed` | 10 | Slate | Lead closed (any reason). | Universal CRM concept |
| `disqualified` | 11 | Dark red | Not seeking treatment, wrong number, spam. | Universal CRM concept |
| `unmapped` | 99 | Gray | Catch-all for values that don't fit any standard stage. | Safety net for unmapped picklist values |

### Stage Groups (for synth_report funnel metrics)
- `VOB_STARTED_STAGES` = {pending_vob, vob_approved, vob_denied, pending_admit, admitted}
- `VIABLE_VOB_STAGES` = {vob_approved, pending_admit, admitted}
- `QUALIFIED_STAGES` = {qualified, pending_vob, vob_approved, vob_denied, pending_admit, admitted}
- `ADMIT_STAGES` = {admitted}

---

## Step 4: Backend API — `app/routes/salesforce_mapping_api.py`

New flat route file. Router prefix: `/saas/salesforce-mapping`. Tags: `["Salesforce Mapping"]`. Auth: `get_current_saas_user` + `get_db()`.

### Endpoint 1: `GET /saas/salesforce-mapping/fields`
- Query params: `object_name` (default "Lead")
- Returns: all discovered SF fields for that object, current mappings, standard concepts list, mapping status
- Joins `organization_salesforce_fields` → `organization_salesforce_objects`

### Endpoint 2: `PUT /saas/salesforce-mapping/field-mappings`
- Body: `{"mappings": [{"field_id": 42, "mapped_to_standard": "caller_phone"}, ...], "same_as_phone": false}`
- Validates field ownership, concept validity, no duplicate concepts
- Updates `mapped_to_standard`, sets `is_auto_mapped=False`, `mapping_confidence=1.0`
- Clears `mapped_to_standard` on previously-mapped fields not in request (only for user-mapped, preserve auto-mapped)

### Endpoint 3: `GET /saas/salesforce-mapping/picklist-values`
- Query param: `field_id`
- Returns: picklist values from `organization_salesforce_fields.picklist_values` JSONB + any existing stage mappings from `organization_stage_mappings`

### Endpoint 4: `PUT /saas/salesforce-mapping/stage-mappings`
- Body: `{"source_field_id": 42, "mappings": [{"source_value": "VOB", "standard_stage": "pending_vob"}, ...]}`
- Upserts `organization_stage_mappings` — delete removed, insert/update new
- Validates `standard_stage` against constants

### Endpoint 5: `GET /saas/salesforce-mapping/status`
- Returns: `{field_mapping_complete, stage_mapping_complete, completed_at, missing_required_fields, total_picklist_values, mapped_picklist_values}`

### Endpoint 6: `POST /saas/salesforce-mapping/complete`
- Sets `organizations.sf_mapping_completed_at = now()`
- Dispatches `saas.salesforce_apply_mappings` Celery task via `celery_app.send_task()`
- Returns success

### Register in `app/main.py`
Import and `app.include_router(salesforce_mapping_router)`

### RLS Fix
CPTS-created SF tables use `app.organization_id` in their RLS policies, while our `activate_rls()` sets `app.current_org_id`. The `_get_user_org_id()` helper sets both config values to ensure queries work on SF tables.

---

## Step 5: Frontend — Searchable Select Component

**File**: `Front_End_UI/clearpath-ui/src/components/ui/SearchableSelect.tsx`

Custom combobox built with native HTML + Tailwind (no new dependencies). Text input that filters a dropdown list. Navy/cyan theme matching existing `Select.tsx`. Props: `options`, `value`, `onChange`, `placeholder`, `groupBy?`. Keyboard navigation. Essential because the current Radix Select has no search capability and SF orgs can have 200+ fields.

---

## Step 6: Frontend — Mapping Wizard Page

**File**: `Front_End_UI/clearpath-ui/src/pages/saas/SalesforceMappingWizard.tsx`

3-step wizard (full-page, not modal):

### Step 1: Field Mapping
- Header: "Map Your Salesforce Fields" with explanation text
- **Required section** (red asterisks): `caller_phone` and `lead_status`
  - `caller_phone` row: SearchableSelect of SF phone/string fields + "Same as standard Phone" checkbox + callout explaining this is for CTM matching
  - `lead_status` row: SearchableSelect of SF picklist fields
- **Optional section**: remaining concepts, each with SearchableSelect
- Pre-populated from auto-mapped fields with "(auto-detected)" badge
- "Next" button disabled until required fields mapped

### Step 2: Stage Mapping
- Triggered only if `lead_status` field has picklist values
- Header: "Map Your Lead Statuses"
- Each SF picklist value as a row with SimpleSelect dropdown of standard stages (colored dots)
- Pre-populate obvious matches (fuzzy name matching client-side)
- Allow "Unmapped/Other" for values that don't fit
- Progress indicator: "X of Y values mapped"

### Step 3: Confirmation
- Summary of all field + stage mappings
- "Save & Apply" button → calls field-mappings PUT, stage-mappings PUT, then POST /complete
- **Re-mapping warning**: If `sf_mapping_completed_at` is already set (i.e., this is a re-map, not first time), show confirmation modal before saving: "Changing mappings will re-process all your Salesforce data. This may take several minutes and temporarily affect reporting." with "Confirm Changes" / "Cancel" buttons.
- Success state → redirect to `/saas/connections?salesforce=mapped`
- Loading state with "Applying mappings to your existing data..." message

---

## Step 7: Frontend — API Layer & Types

**File**: `Front_End_UI/clearpath-ui/src/services/saasApi.ts`

Add TypeScript interfaces:
- `SalesforceFieldsResponse`, `SalesforceFieldOut`, `StandardConcept`, `CurrentMapping`
- `PicklistValuesResponse`, `PicklistValueOut`, `StandardStageInfo`
- `SalesforceMappingStatusResponse`

Add methods:
- `getSalesforceFields(objectName?)`
- `saveSalesforceFieldMappings(mappings, sameAsPhone)`
- `getSalesforcePicklistValues(fieldId)`
- `saveSalesforceStageMappings(sourceFieldId, mappings)`
- `getSalesforceMappingStatus()`
- `completeSalesforceMapping()`

---

## Step 8: Frontend — Routing & Integration

### `App.tsx`
Add route: `/saas/salesforce-mapping` → `SalesforceMappingWizard`

### `SaaSConnections.tsx`
- After SF connection card, check mapping status
- If connected but `sf_mapping_completed_at` is null → show amber banner: "Salesforce field mapping required" with "Configure Mapping" button
- Add "Reconfigure Mapping" button on SF connection card for mapped orgs (navigates to same wizard page, but wizard detects existing mappings and shows them pre-filled + enables the re-mapping warning on save)

### `saas_api.py` (OAuth callback, line 1994)
Change redirect from `/saas/connections?salesforce=connected` to `/saas/salesforce-mapping?new=true`

---

## Step 9: Make `synth_report_api.py` Stage-Aware

**File**: `app/routes/synth_report_api.py` (lines 47-56, 252-267, 1003-1053)

Currently hardcoded:
```python
VOB_STAGE_STATUSES = ("Pending VOB", "Referred Out", "Viable VOB", ...)
ADMIT_STAGE_STATUSES = ("Admitted",)
```

Changed to org-aware helper functions:
- `_get_org_stage_values()` — queries `organization_stage_mappings` for org-specific source_values mapped to a set of standard stages
- `get_stage_statuses()` — org-aware lookup with fallback to hardcoded defaults for backward compatibility

Hardcoded constants renamed to `_DEFAULT_*` prefix. Module-level aliases preserved for backward compat.

---

## Step 10: Tests

**File**: `tests/test_salesforce_mapping.py`

13 tests covering all 6 API endpoints:
- Test field retrieval + 404 for missing objects
- Test field mapping save + same_as_phone logic
- Test duplicate concept rejection + invalid concept rejection (Pydantic validation)
- Test picklist value retrieval + 404 for missing field
- Test stage mapping save + invalid stage rejection
- Test mapping status computation (incomplete state)
- Test complete rejection when required fields missing
- Test successful complete with Celery mock

SQLite in-memory DB with JSONB/ARRAY/BigInteger compat wrappers. Dependency overrides for `get_db` and `get_current_saas_user`. Autouse fixture to mock `activate_rls`.

---

## Critical Files Summary

| File | Action |
|---|---|
| `app/models/sqlalchemy_models.py` | Add 3 models (Object, Field, StageMapping) + Organization column |
| `alembic/versions/101_add_stage_mappings_and_sf_completed.py` | New migration (revises: 100_add_good_call_chunks) |
| `app/constants/salesforce_mapping.py` | New constants file |
| `app/routes/salesforce_mapping_api.py` | New route file (6 endpoints) |
| `app/main.py` | Register new router |
| `app/routes/saas_api.py` (line 1994) | Change OAuth redirect |
| `app/routes/synth_report_api.py` (lines 47-56, 252-267, 1003-1053) | Make stage queries org-aware |
| `Front_End_UI/.../components/ui/SearchableSelect.tsx` | New component |
| `Front_End_UI/.../pages/saas/SalesforceMappingWizard.tsx` | New page (3-step wizard) |
| `Front_End_UI/.../services/saasApi.ts` | Add 6 API methods + types |
| `Front_End_UI/.../src/App.tsx` | Add route |
| `Front_End_UI/.../pages/saas/SaaSConnections.tsx` | Add mapping banner + button |
| `tests/test_salesforce_mapping.py` | New test file |

---

## Issues Found During Implementation

### 1. RLS Config Name Mismatch
- **Problem**: CPTS created RLS policies on `organization_salesforce_objects` and `organization_salesforce_fields` using `app.organization_id`, but our `activate_rls()` in `app/db/session.py` sets `app.current_org_id`.
- **Fix**: `_get_user_org_id()` in `salesforce_mapping_api.py` sets both config values after calling `activate_rls()`.

### 2. JSONB as TEXT in SQLite Tests
- **Problem**: `picklist_values` stored as JSONB in Postgres but TEXT in SQLite (test env). Pydantic `model_validate` and the picklist endpoint iterated characters instead of parsed JSON.
- **Fix**: Added `model_validate` override on `SalesforceFieldOut` to parse JSON strings, and added `isinstance(raw_values, str)` check in the picklist endpoint.

### 3. saasApi.ts Methods Outside Class
- **Problem**: The 6 new API methods were accidentally placed after the class closing brace, causing esbuild syntax errors.
- **Fix**: Moved the closing brace so methods are inside the class.

---

## Verification

1. **Migration**: Applied to prod via ECS one-off task (raw SQL, no code deploy needed)
2. **Tests**: 13/13 passing via `docker exec clearpath-backend python -m pytest tests/test_salesforce_mapping.py -v`
3. **Frontend**: Dev server (`npm run dev`), navigate to `/saas/salesforce-mapping`
4. **Integration**: Connect SF on staging org → verify redirect to wizard → map fields → confirm stage mapping → verify `sf_mapping_completed_at` set
5. **Backward compat**: Verify internal org's `synth_report_api` funnel queries still work (no mappings → falls back to hardcoded)
6. **Flagler test**: After mapping `Patient_Phone_Number__c` → `caller_phone` and `Status` picklist → standard stages, verify CPTS re-enrichment produces non-null `stage_status` and phone matches
