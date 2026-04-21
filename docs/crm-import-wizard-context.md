# CRM Import Wizard — Mapping Analysis & Next Steps

## What Was Built
A CRM data import wizard that accepts Salesforce Weekly Export ZIPs (or standalone CSVs), auto-detects objects, maps fields, and imports with custom field auto-creation.

### Files Created
- `app/services/crm_import_mapper.py` — Field mapping algorithm, SF known-field dicts, fuzzy matching, type inference
- `app/services/crm_import_service.py` — Import orchestrator (Account→Contact→Lead), custom field auto-creation, PII hashing
- `app/routes/crm/import_wizard.py` — 3 API endpoints (analyze, execute, target-fields), Redis session storage
- `Front_End_UI/clearpath-ui/src/pages/DataImportWizard.tsx` — 4-step wizard UI with upload progress bar
- `tests/test_crm_import_wizard.py` — 45 tests (all passing)

### Files Modified
- `app/routes/crm/__init__.py` — Added import_wizard_router
- `app/main.py` — Exempted `/crm/import-wizard/analyze` from 10MB body limit
- `nginx/nginx.conf` + `nginx/nginx-ecs.conf` — `client_max_body_size 0` on `/crm/` location
- `Front_End_UI/clearpath-ui/src/App.tsx` — Added `/crm/import` + `/saas/crm/import` routes
- `Front_End_UI/clearpath-ui/src/services/crmApi.ts` — Added `importWizardApi` with XHR progress tracking + `X-Requested-With` on `_authHeaders`
- `Front_End_UI/clearpath-ui/src/components/crm/CRMLayout.tsx` — Added "Import" nav tab
- `Front_End_UI/clearpath-ui/src/components/crm/index.ts` — Re-exported CRMLayout, GlassCard etc.

---

## Test File: WE_00D4x0000030CtOEAU_1.ZIP (258MB)

Salesforce Weekly Export from org `00D4x0000030CtOEAU`. Contains 440+ CSVs. The wizard extracts only 3:

---

## ACCOUNT.csv — 46,407 rows, 81 columns

This is a **PersonAccount** org (Accounts have FirstName/LastName/Salutation — not typical).

### Auto-Mapped (12 fields)
| SF Column | Clarion Field | Confidence | Notes |
|---|---|---|---|
| Type | account_type | 1.0 | |
| BillingStreet | billing_address | 1.0 | |
| BillingCity | billing_city | 1.0 | |
| BillingState | billing_state | 1.0 | |
| BillingPostalCode | billing_zip | 1.0 | |
| Phone | phone | 1.0 | |
| Website | website | 1.0 | |
| Industry | industry | 1.0 | |
| Description | description | 1.0 | |
| CreatedDate | _created_at | 1.0 | Special: preserved as timestamp |
| LastModifiedDate | _updated_at | 1.0 | Special: preserved as timestamp |
| **FirstName** | **name** | **0.7** | **BUG: Should be `Name` column, not `FirstName`. This is a PersonAccount org where `Name` = "Adam Hicks" (full name). FirstName alone = "Adam"** |

### Issues to Fix
1. **`Name` is going to custom fields** — it should map to `name` (the Account name). The known-field map has `"Name": "name"` but `FirstName` fuzzy-matched first and consumed the `name` target. The `Name` column has values like "All In solutions", "Banyan", "Boca Recovery" — these are the actual account names.
2. **`LastName` going to custom** — In PersonAccount orgs, this is the patient last name on the account. Could map to a custom field or be concatenated with FirstName.
3. **Insurance fields on Account** — `Insurance_Provider__c`, `Member_ID__c`, `Group_Number__c`, `Subscriber_Name__c`, `Emergency_Contact_*__c`, `Secondary_Insurance_*__c` — these are PersonAccount fields storing patient data. They should map to Clarion fields or become well-labeled custom fields.

### Custom Fields Worth Mapping (43 total, key ones):
| SF Column | Suggested Clarion Mapping | Why |
|---|---|---|
| Name | `name` (should be auto-mapped) | Account display name |
| PersonContactId | skip or custom | SF internal cross-ref |
| AccountSource | custom "Account Source" | Lead source attribution |
| In_Network_Insurance__c | custom | Facility network status |
| Specialties__c | custom | Facility specialties |
| Insurance_Provider__c | custom "Insurance Provider" | Patient insurance (PersonAccount) |
| Member_ID__c | custom "Member ID" | Insurance member ID |
| Group_Number__c | custom "Group Number" | Insurance group |
| Subscriber_Name__c | custom "Subscriber Name" | Insurance subscriber |
| Birthdate__c | custom "Date of Birth" | Patient DOB |
| Emergency_Contact_Name__c | custom "Emergency Contact" | |
| Emergency_Contact_Phone__c | custom "Emergency Phone" | |
| Secondary_Insurance_*__c | custom fields | Secondary insurance set |

---

## CONTACT.csv — 56,360 rows, 69 columns

### Auto-Mapped (23 fields) — EXCELLENT COVERAGE
All core contact fields mapped perfectly:
- Name parts: Salutation, FirstName, LastName, MiddleName, Suffix
- Contact info: Email, Phone, MobilePhone, Fax, Title, Department
- Address: MailingStreet/City/State/PostalCode/Country
- References: AccountId → _account_ref (resolved to Clarion account_id during import)
- Attribution: LeadSource → source, GCLID__c → gclid
- Timestamps: CreatedDate, LastModifiedDate, LastActivityDate

### Custom Fields (28 total, key ones):
| SF Column | Notes |
|---|---|
| IsPersonAccount | checkbox — all `1` (this is a PersonAccount org) |
| HomePhone | Could map to `phone` as alternate |
| HasOptedOutOfEmail | checkbox — email opt-out flag |
| DoNotCall | checkbox — DNC flag |
| tdc_tsw__* fields | TalkDesk/SMS integration fields — likely skip |

### No Issues — Contact mapping is solid.

---

## LEAD.csv — 404,737 rows, 111 columns

### Auto-Mapped (23 fields)
| SF Column | Clarion Field | Confidence | Notes |
|---|---|---|---|
| FirstName | _first_name | 1.0 | Special: concatenated with LastName → contact_name |
| LastName | _last_name | 1.0 | Special: concatenated |
| Company | company | 1.0 | |
| Street | contact_address | 1.0 | |
| City | contact_city | 1.0 | |
| State | contact_state | 1.0 | |
| PostalCode | contact_zip | 1.0 | |
| Phone | contact_phone | 1.0 | |
| Email | contact_email | 1.0 | |
| Description | notes | 1.0 | |
| LeadSource | lead_source | 1.0 | Values: Alumni, Marketing Refer, etc. |
| Status | status | 1.0 | Values: New, etc. |
| CreatedDate | lead_created_at | 1.0 | |
| GCLID__c | gclid | 1.0 | |
| Group_Number__c | group_id | 1.0 | Insurance group |
| Subscriber_Name__c | primary_subscriber | 1.0 | |
| Insurance_Provider__c | insurance_name | 1.0 | |
| How_did_you_hear_about_us__c | how_did_you_hear | 0.7 | |
| No_Disposition__c | disposition | 0.7 | |
| Score__c | lead_score | 0.7 | |
| **MiddleName** | **contact_name** | **0.7** | **BUG: MiddleName fuzzy-matched to contact_name. Should be custom or skip. contact_name should come from FirstName+LastName concat.** |

### Issues to Fix
1. **`MiddleName` → `contact_name` is wrong** — The mapper's fuzzy match picked this up because "name" substring matched. `contact_name` should only come from the `_first_name` + `_last_name` concatenation (which is already handled by the import service). MiddleName should go to custom fields.
2. **`Name` column (full name) is in the skip list** — It's marked as skip because the SF known-field map says `"Name": "contact_name"` but `MiddleName` already consumed that target. Since FirstName+LastName handles it, `Name` should indeed be skipped. But the MiddleName bug needs fixing.
3. **`MobilePhone` going to custom** — Should map to `contact_phone` (or a secondary phone field). Currently `Phone` already took `contact_phone`.
4. **`Disposition__c` going to custom** — There are TWO disposition fields: `No_Disposition__c` (mapped) and `Disposition__c` (custom). Need to decide which is the real disposition. Likely `Disposition__c` is the correct one.
5. **`Patient_Phone__c` going to custom** — This might be the actual patient phone (vs the caller phone). Important for behavioral health.

### Custom Fields Worth Mapping (62 total, key behavioral health ones):
| SF Column | Suggested Mapping | Why |
|---|---|---|
| Disposition__c | `disposition` (should replace No_Disposition__c) | Real disposition field |
| Member_ID__c | custom "Member ID" or `policy_number` | Insurance ID |
| Provider_Phone__c | custom "Insurance Phone" | |
| Birthdate__c / Date_of_Birth__c | custom "DOB" | Patient demographics |
| Gender__c | custom "Gender" | Patient demographics |
| Patient_Phone__c | custom or `contact_phone` alt | Patient's own phone |
| Patient_Email__c | custom or `contact_email` alt | Patient's own email |
| Emergency_Contact_Name__c | custom "Emergency Contact" | |
| Emergency_Contact_Phone__c | custom "Emergency Phone" | |
| Qualifying_Factors__c | `qualifying_factors` | Should map to native JSONB field! |
| Ad_Campaign__c | `campaign_name` | Google Ads campaign |
| Ad_Group__c | `ad_group_name` | Google Ads ad group |
| Keyword__c | custom "Keyword" | Search keyword |
| CTM_UPSERT_ID__c | custom "CTM ID" | Call tracking metrics ID |
| CTM_Recording_Link__c | custom "Recording URL" | Call recording |
| Referent_Organization__c | `referred_by` | Referral source |
| Referent_Contact__c | custom "Referral Contact" | |
| Talk_Time__c | custom "Talk Time" (number) | Call duration |
| Total_Time__c | custom "Total Time" (number) | Total call time |
| QA_Score__c | custom "QA Score" | Quality assurance |

---

## Mapping Bugs to Fix

### Bug 1: MiddleName → contact_name (Lead)
**Root cause**: Fuzzy matcher matches "middle name" to "contact name" because "name" is a substring. The `_first_name` + `_last_name` special handling already builds `contact_name`.
**Fix**: Add `"MiddleName"` to the SF_LEAD_FIELD_MAP as `None` (skip) since Lead doesn't have a middle_name native field, or map it to a custom field.

### Bug 2: Name → name not working (Account)
**Root cause**: `FirstName` fuzzy-matched to `name` (conf=0.7) before `Name` was processed. `Name` is in the known-field map as `"Name": "name"` but the target `name` was already consumed.
**Fix**: Process known-field map entries BEFORE fuzzy matches. The current code checks known map first, but `FirstName` is also in the known map (mapped to `None` for Accounts — wait, it's not in the Account map). Actually `FirstName` is NOT in `SF_ACCOUNT_FIELD_MAP`, so it falls through to fuzzy matching which matches "first name" → "name" (substring). Fix: add `"FirstName": None` and `"LastName": None` to `SF_ACCOUNT_FIELD_MAP` to explicitly skip them (they're PersonAccount fields, not the account name).

### Bug 3: Disposition__c vs No_Disposition__c (Lead)
Two disposition fields exist. `No_Disposition__c` fuzzy-matched to `disposition` but `Disposition__c` is likely the real one. 
**Fix**: Add `"Disposition__c": "disposition"` to `SF_LEAD_FIELD_MAP` (higher priority than fuzzy match of `No_Disposition__c`).

### Bug 4: Qualifying_Factors__c not mapped
This should map to the native `qualifying_factors` JSONB field on CRMLead.
**Fix**: Add to SF_LEAD_FIELD_MAP and add `qualifying_factors` to CLARION_LEAD_FIELDS.

### Bug 5: Ad_Campaign__c and Ad_Group__c not mapped
Should map to `campaign_name` and `ad_group_name`.
**Fix**: Add to SF_LEAD_FIELD_MAP.

---

## Architecture Summary

```
Frontend (DataImportWizard.tsx)
  Step 1: Upload ZIP → XHR with progress bar
  Step 2: Object overview (Account/Contact/Lead cards with row counts)
  Step 3: Field mapping table per object (tabbed), user adjusts Map/Custom/Skip
  Step 4: Execute import → results per object

Backend Flow:
  POST /crm/import-wizard/analyze
    → Extract only Lead.csv, Contact.csv, Account.csv from ZIP (skip 437 others)
    → Parse 100 sample rows per CSV (fast, even for 281MB Lead.csv)
    → Count rows via newline counting (no full parse)
    → Run field mapping algorithm (known SF map → fuzzy match → custom field)
    → Store extracted CSVs in Redis (session_id, 30min TTL)
    → Return analysis with mappings + available targets

  POST /crm/import-wizard/execute  
    → Load CSVs from Redis session
    → Import in order: Account → Contact → Lead (FK resolution)
    → Auto-create CRMCustomFieldDefinition for "custom" columns
    → PII encryption + HMAC hashing for name/phone/email
    → Dedup by email_hash/phone_hash
    → Return per-object results (created/updated/skipped/errors)
```

## Performance
- 258MB ZIP (440+ CSVs) → analyzed in **4 seconds**
- Only 3 CSVs extracted (Lead 281MB, Contact 24MB, Account 26MB)
- Only 100 sample rows parsed per CSV for analysis
- Row counts via fast newline counting

## Key Implementation Details
- Auto-creates org for users without one (no setup friction)
- CSRF header (`X-Requested-With: XMLHttpRequest`) required on all POST endpoints
- Body size limit exempted for import-wizard/analyze endpoint
- Custom fields prefixed with `sf_` and grouped under "Imported Fields" section
- Redis session stores extracted CSV bytes (not full ZIP) with 30-min TTL
- In-memory fallback dict when Redis unavailable (dev only)
