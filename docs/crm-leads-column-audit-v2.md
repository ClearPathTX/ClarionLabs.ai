# crm_leads Column Audit v2 (UI-traced)

Total columns: **231**. Total rows: **866,127**.
Source: clarion_postgres on clarion-crm-postgres-local + AST/grep refs (2026-05-20).

Generator: `scripts/audit_crm_leads_v2.py`. Re-run after every batch drop
to keep buckets fresh.

## Recommendations (Phase 2.9c batch picks)

### Decision posture

The "easy" drops (subscriber_ssn, live_vob_*, admit_alert_*, ec1_/ec2_*)
already shipped in batches 1–3. The remaining 231 cols split into three
practical buckets for follow-up batches:

1. **Truly safe (no UI, no data, no active code) — ~12 cols.** Drop in
   a small batch 4 *only* after confirming each one has zero `func.X(...)`
   or `lead.X` reads in workers/services/analyst fetchers. The audit's
   "schema_only" bucket is the candidate set, *minus* `deleted_at`,
   `deleted_by_user_id`, `score_breakdown` (soft-delete + scoring
   plumbing).

2. **Empty but UI-rendered — 116 cols. PRODUCT CALL.** Every column in
   the `empty_ui` bucket has 0 non-NULL rows but is editable in the
   CRM detail page (`DetailSections.tsx` / `LeadDetailSalesforce.tsx`).
   Dropping these creates silent-save regressions: user types a value,
   PATCH succeeds (Pydantic ignores unknown extras), value disappears
   on refresh.
   - Path A (retire the feature): remove the UI section + Pydantic
     schema fields + column. Examples: travel/flight (the "we book
     your patient's travel" feature was never used), `sec_*` family
     (secondary insurance never enabled), `ben_*` numeric fields
     (BEN integration deferred).
   - Path B (keep the columns): hands-off — leave columns until
     product confirms feature deprecation.

3. **Has data, untouchable — 80 cols.** `active_ui` (56) + `active_data`
   (24). Includes `id`, `status`, `vob_verified`, all `utm_*`, all
   `contact_*`, etc. Plus the externally-populated `no_model` set
   (`email`, `keyword`, `landing_page_url`, etc.) that has hundreds of
   thousands of rows but no SQLAlchemy ORM mapping (CPTS Backend
   manages them).

### Suggested batch 4 (audit-validated)

After per-column code-ref verification, the following 12 columns are
candidates:

- `referred_to_contact_id` — 0 rows, 2 refs (model + audit doc only).
- `airline_name`, `arrival_city_state`, `departure_city_state`,
  `flight_confirmation` — 0 rows, schema-only (the user-visible
  travel UI columns like `travel_type`/`airline_flight` are in
  `empty_ui` and need a product call).
- `alumni_discharge_notes`, `discharge_location`, `discharge_type`,
  `step_down_referral_status` — 0 rows, schema-only refer-out/discharge
  workflow that was never wired up.
- `outbound_referral_contact`, `outbound_referral_org`,
  `outbound_representative` — 0 rows, schema-only outbound tracking
  that uses the `referred_by`/`referral_source` (active) columns
  instead.

Skip from singleton_dead: the 5 BEN per-policy fields
(`ben_payer_name`, `ben_deductible_remaining`, `ben_oop_remaining`,
`ben_plan_name`, `ben_is_active`, `ben_copay_amount`,
`ben_coinsurance_percent`, `ben_prior_auth_required`) — analyst
fetcher does `func.avg(CrmLead.ben_deductible_remaining)` and the
column is referenced in `vob_records.py`. Dropping these means
deleting the analyst aggregate path too.

Skip from no_model: all 10 have real data populated by CPTS Backend.

### Net realistic floor

If all 116 `empty_ui` columns were dropped via Path A (retire features):
**~115 cols remaining** (the 80 keep-list + ~12 safe schema_only +
~24 `no_model` data cols — minus deduplications).

A pragmatic stopping point: **~150 cols** if we drop batch 4 + the
8-cell `sec_*` family + the travel/flight family. Anything further
needs Flagler-specific product input on which fields they actually
use.

## Buckets

| Bucket | Count | Meaning |
|---|---:|---|
| `empty_dead`     | 4 | 0 non-NULL + no UI renders + no schema refs → safe drop |
| `empty_ui`       | 116 | 0 non-NULL but rendered in CRM UI → product call needed |
| `singleton_dead` | 7 | all same value + no UI renders → safe drop |
| `schema_only`    | 14 | in Pydantic schemas but no UI render → likely safe drop |
| `active_ui`      | 56 | has data variance AND rendered in CRM UI → keep |
| `active_data`    | 24 | has data variance, no UI render → keep (used in API or workers) |
| `no_model`       | 10 | exists in DB but not in CrmLead ORM (already half-retired) |

## empty_dead (4 cols)

| Column | Type | Non-NULL | Distinct | Singleton | Total refs | UI renders | Schema refs |
|---|---|---:|---:|---|---:|---:|---:|
| `ben_coinsurance_percent` | numeric | 0 | 0 |  | 8 | 0 | 0 |
| `ben_copay_amount` | numeric | 0 | 0 |  | 12 | 0 | 0 |
| `ben_prior_auth_required` | boolean | 0 | 0 |  | 11 | 0 | 0 |
| `referred_to_contact_id` | character varying | 0 | 0 |  | 2 | 0 | 0 |

## singleton_dead (7 cols)

| Column | Type | Non-NULL | Distinct | Singleton | Total refs | UI renders | Schema refs |
|---|---|---:|---:|---|---:|---:|---:|
| `embedding_model` | character varying | 866127 | 1 | text-embedding-3-small | 2 | 0 | 0 |
| `ben_payer_name` | character varying | 6 | 1 | Aetna | 15 | 0 | 0 |
| `ben_deductible_remaining` | numeric | 1 | 1 | 652.66 | 15 | 0 | 0 |
| `ben_is_active` | boolean | 1 | 1 | True | 17 | 0 | 0 |
| `ben_oop_remaining` | numeric | 1 | 1 | 4252.83 | 15 | 0 | 0 |
| `ben_plan_name` | character varying | 1 | 1 | Aetna Choice POS II | 12 | 0 | 0 |
| `call_note_embedding` | USER-DEFINED | None | None |  | 19 | 0 | 0 |

## schema_only (14 cols)

| Column | Type | Non-NULL | Distinct | Singleton | Total refs | UI renders | Schema refs |
|---|---|---:|---:|---|---:|---:|---:|
| `score_breakdown` | jsonb | 866127 | 1 | {} | 3 | 0 | 1 |
| `deleted_at` | timestamp without time zone | 1 | 1 | 2026-05-12 13:14:02.092421 | 52 | 0 | 2 |
| `deleted_by_user_id` | integer | 1 | 1 | 82 | 23 | 0 | 1 |
| `airline_name` | character varying | 0 | 0 |  | 5 | 0 | 2 |
| `alumni_discharge_notes` | text | 0 | 0 |  | 5 | 0 | 2 |
| `arrival_city_state` | character varying | 0 | 0 |  | 5 | 0 | 2 |
| `departure_city_state` | character varying | 0 | 0 |  | 5 | 0 | 2 |
| `discharge_location` | character varying | 0 | 0 |  | 5 | 0 | 2 |
| `discharge_type` | character varying | 0 | 0 |  | 5 | 0 | 2 |
| `flight_confirmation` | character varying | 0 | 0 |  | 6 | 0 | 2 |
| `outbound_referral_contact` | character varying | 0 | 0 |  | 5 | 0 | 2 |
| `outbound_referral_org` | character varying | 0 | 0 |  | 13 | 0 | 2 |
| `outbound_representative` | character varying | 0 | 0 |  | 9 | 0 | 2 |
| `step_down_referral_status` | character varying | 0 | 0 |  | 5 | 0 | 2 |

## no_model (10 cols)

| Column | Type | Non-NULL | Distinct | Singleton | Total refs | UI renders | Schema refs |
|---|---|---:|---:|---|---:|---:|---:|
| `source_system` | character varying | 475886 | 2 |  | 0 | 0 | 0 |
| `is_converted` | boolean | 109158 | 2 |  | 14 | 0 | 0 |
| `last_modified_date` | timestamp without time zone | 109158 | 37758 |  | 56 | 0 | 0 |
| `owner_id` | character varying | 109158 | 51 |  | 30 | 0 | 0 |
| `email` | character varying | 75367 | 75367 |  | 1310 | 0 | 0 |
| `stage_status` | character varying | 71382 | 16 |  | 71 | 0 | 0 |
| `landing_page_url` | text | 36665 | 18235 |  | 33 | 0 | 1 |
| `keyword` | character varying | 25261 | 720 |  | 584 | 0 | 1 |
| `searchterm` | character varying | 1444 | 234 |  | 9 | 0 | 0 |
| `converted_date` | timestamp without time zone | 262 | 106 |  | 8 | 0 | 0 |

## empty_ui (116 cols)

| Column | Type | Non-NULL | Distinct | Singleton | Total refs | UI renders | Schema refs |
|---|---|---:|---:|---|---:|---:|---:|
| `financial_notes` | text | 0 | 0 |  | 14 | 6 | 2 |
| `patient_name` | character varying | 0 | 0 |  | 96 | 6 | 3 |
| `primary_subscriber` | character varying | 0 | 0 |  | 30 | 5 | 2 |
| `amount_collected` | numeric | 0 | 0 |  | 7 | 4 | 2 |
| `arrival_datetime` | timestamp without time zone | 0 | 0 |  | 8 | 4 | 2 |
| `billing_account_number` | character varying | 0 | 0 |  | 7 | 4 | 2 |
| `coinsurance_percent` | numeric | 0 | 0 |  | 81 | 4 | 4 |
| `copay` | numeric | 0 | 0 |  | 51 | 4 | 2 |
| `current_legal_issues` | text | 0 | 0 |  | 10 | 4 | 2 |
| `current_medications` | text | 0 | 0 |  | 21 | 4 | 2 |
| `date_processed` | timestamp without time zone | 0 | 0 |  | 7 | 4 | 2 |
| `deductible` | numeric | 0 | 0 |  | 63 | 4 | 2 |
| `deductible_met` | numeric | 0 | 0 |  | 37 | 4 | 2 |
| `departure_datetime` | timestamp without time zone | 0 | 0 |  | 8 | 4 | 2 |
| `desired_loc` | character varying | 0 | 0 |  | 8 | 4 | 2 |
| `discussed_treatment_plan` | character varying | 0 | 0 |  | 9 | 4 | 2 |
| `first_name_last_initial` | character varying | 0 | 0 |  | 29 | 4 | 2 |
| `flight_route` | character varying | 0 | 0 |  | 10 | 4 | 2 |
| `funds_collected` | numeric | 0 | 0 |  | 13 | 4 | 2 |
| `hotlist_note` | text | 0 | 0 |  | 17 | 4 | 3 |
| `how_pt_remaining_insured` | character varying | 0 | 0 |  | 10 | 4 | 2 |
| `is_refer_out` | boolean | 0 | 0 |  | 12 | 4 | 2 |
| `marketing_phone` | character varying | 0 | 0 |  | 7 | 4 | 2 |
| `medical_issues` | text | 0 | 0 |  | 11 | 4 | 2 |
| `needs_fmla_cobra` | character varying | 0 | 0 |  | 9 | 4 | 2 |
| `oop_met` | numeric | 0 | 0 |  | 37 | 4 | 2 |
| `out_of_pocket_max` | numeric | 0 | 0 |  | 39 | 4 | 2 |
| `patient_age` | integer | 0 | 0 |  | 13 | 4 | 2 |
| `patient_dob` | date | 0 | 0 |  | 45 | 4 | 2 |
| `patient_gender` | character varying | 0 | 0 |  | 32 | 4 | 2 |
| `prior_treatment` | text | 0 | 0 |  | 20 | 4 | 2 |
| `processed_by_user_id` | integer | 0 | 0 |  | 7 | 4 | 2 |
| `projected_admit_datetime` | timestamp without time zone | 0 | 0 |  | 16 | 4 | 2 |
| `projected_discharge_plan` | character varying | 0 | 0 |  | 13 | 4 | 2 |
| `psych_issues` | text | 0 | 0 |  | 11 | 4 | 2 |
| `refer_out_insurance_type` | character varying | 0 | 0 |  | 7 | 4 | 2 |
| `refer_out_note` | text | 0 | 0 |  | 11 | 4 | 2 |
| `sa_or_mh` | character varying | 0 | 0 |  | 8 | 4 | 2 |
| `sec_group_number` | character varying | 0 | 0 |  | 12 | 4 | 2 |
| `sec_insurance_provider` | character varying | 0 | 0 |  | 14 | 4 | 2 |
| `sec_member_id` | character varying | 0 | 0 |  | 12 | 4 | 2 |
| `sec_plan_type` | character varying | 0 | 0 |  | 7 | 4 | 2 |
| `sec_provider_phone` | character varying | 0 | 0 |  | 7 | 4 | 2 |
| `sec_subscriber_employer` | character varying | 0 | 0 |  | 7 | 4 | 2 |
| `sec_subscriber_name` | character varying | 0 | 0 |  | 7 | 4 | 2 |
| `special_notes` | text | 0 | 0 |  | 29 | 4 | 2 |
| `subscriber_dob` | date | 0 | 0 |  | 57 | 4 | 3 |
| `subscriber_employer` | character varying | 0 | 0 |  | 19 | 4 | 2 |
| `substance_usage` | character varying | 0 | 0 |  | 11 | 4 | 2 |
| `total_amount_collected` | numeric | 0 | 0 |  | 7 | 4 | 2 |
| `transferred_to` | character varying | 0 | 0 |  | 9 | 4 | 2 |
| `travel_notes` | text | 0 | 0 |  | 9 | 4 | 2 |
| `travel_type` | character varying | 0 | 0 |  | 10 | 4 | 2 |
| `type_of_payment` | character varying | 0 | 0 |  | 7 | 4 | 2 |
| `verify_tx_link` | character varying | 0 | 0 |  | 11 | 4 | 2 |
| `willing_to_travel` | character varying | 0 | 0 |  | 7 | 4 | 2 |
| `ad_campaign_name` | character varying | 0 | 0 |  | 7 | 3 | 2 |
| `ad_group_assignment` | character varying | 0 | 0 |  | 7 | 3 | 2 |
| `closer_user_id` | integer | 0 | 0 |  | 17 | 3 | 3 |
| `facebook_click_id` | character varying | 0 | 0 |  | 7 | 3 | 2 |
| `landing_url_ctm` | text | 0 | 0 |  | 7 | 3 | 2 |
| `meta_chat_url` | text | 0 | 0 |  | 7 | 3 | 2 |
| `additional_funds_by_user_id` | integer | 0 | 0 |  | 6 | 2 | 2 |
| `additional_funds_collected` | numeric | 0 | 0 |  | 6 | 2 | 2 |
| `additional_funds_date` | timestamp without time zone | 0 | 0 |  | 6 | 2 | 2 |
| `adgid` | character varying | 0 | 0 |  | 7 | 2 | 2 |
| `admit_alert_facility` | character varying | 0 | 0 |  | 6 | 2 | 2 |
| `airline_flight` | character varying | 0 | 0 |  | 6 | 2 | 2 |
| `airport_location` | character varying | 0 | 0 |  | 6 | 2 | 2 |
| `alumni_followup_stage` | character varying | 0 | 0 |  | 10 | 2 | 3 |
| `appearance_description` | text | 0 | 0 |  | 7 | 2 | 2 |
| `assessment_status` | character varying | 0 | 0 |  | 16 | 2 | 2 |
| `booked_date` | timestamp without time zone | 0 | 0 |  | 5 | 2 | 2 |
| `campid` | character varying | 0 | 0 |  | 7 | 2 | 2 |
| `chat_id` | character varying | 0 | 0 |  | 18 | 2 | 3 |
| `committed_length_of_stay` | character varying | 0 | 0 |  | 7 | 2 | 2 |
| `confirmation_number` | character varying | 0 | 0 |  | 8 | 2 | 2 |
| `conversion_time` | timestamp without time zone | 0 | 0 |  | 6 | 2 | 2 |
| `cost_hfa_travel` | numeric | 0 | 0 |  | 6 | 2 | 2 |
| `ct_paid_for_travel` | boolean | 0 | 0 |  | 5 | 2 | 2 |
| `date_of_commitment` | timestamp without time zone | 0 | 0 |  | 8 | 2 | 2 |
| `deductible_remaining` | numeric | 0 | 0 |  | 15 | 2 | 2 |
| `did_pt_admit` | boolean | 0 | 0 |  | 6 | 2 | 2 |
| `facility_buckets` | character varying | 0 | 0 |  | 6 | 2 | 2 |
| `flight_cost` | numeric | 0 | 0 |  | 6 | 2 | 2 |
| `flight_number` | character varying | 0 | 0 |  | 7 | 2 | 2 |
| `follow_up_notes` | text | 0 | 0 |  | 18 | 2 | 2 |
| `gbraid` | character varying | 0 | 0 |  | 8 | 2 | 2 |
| `guest_phone` | character varying | 0 | 0 |  | 7 | 2 | 2 |
| `hfa_discussed_for_travel` | boolean | 0 | 0 |  | 6 | 2 | 2 |
| `last_missed_call_datetime` | timestamp without time zone | 0 | 0 |  | 6 | 2 | 2 |
| `lead_record_type` | character varying | 0 | 0 |  | 6 | 2 | 2 |
| `oop_remaining` | numeric | 0 | 0 |  | 13 | 2 | 2 |
| `projected_loc` | character varying | 0 | 0 |  | 9 | 2 | 2 |
| `promissory_note` | text | 0 | 0 |  | 5 | 2 | 2 |
| `reason_for_refer_out` | text | 0 | 0 |  | 10 | 2 | 2 |
| `referral_source` | character varying | 0 | 0 |  | 25 | 2 | 3 |
| `referred_to` | character varying | 0 | 0 |  | 6 | 2 | 2 |
| `rx_bin` | character varying | 0 | 0 |  | 9 | 2 | 2 |
| `rx_group` | character varying | 0 | 0 |  | 9 | 2 | 2 |
| `rx_pcn` | character varying | 0 | 0 |  | 9 | 2 | 2 |
| `sec_subscriber_dob` | character varying | 0 | 0 |  | 6 | 2 | 2 |
| `sec_subscriber_relationship` | character varying | 0 | 0 |  | 6 | 2 | 2 |
| `travel_admit_alert` | boolean | 0 | 0 |  | 5 | 2 | 2 |
| `travel_close_date` | timestamp without time zone | 0 | 0 |  | 5 | 2 | 2 |
| `travel_cost` | numeric | 0 | 0 |  | 5 | 2 | 2 |
| `travel_description` | text | 0 | 0 |  | 6 | 2 | 2 |
| `vob_priority` | character varying | 0 | 0 |  | 8 | 2 | 2 |
| `vob_pulled_by_user_id` | integer | 0 | 0 |  | 6 | 2 | 2 |
| `vob_pulled_date` | timestamp without time zone | 0 | 0 |  | 6 | 2 | 2 |
| `vob_working` | boolean | 0 | 0 |  | 6 | 2 | 2 |
| `wbraid` | character varying | 0 | 0 |  | 8 | 2 | 2 |
| `website_booked_on` | character varying | 0 | 0 |  | 5 | 2 | 2 |
| `ad_group_name` | character varying | 0 | 0 |  | 132 | 1 | 2 |
| `form_name` | character varying | 0 | 0 |  | 139 | 1 | 3 |
| `insurance_picklist` | character varying | 0 | 0 |  | 19 | 1 | 2 |

## active_ui (56 cols)

| Column | Type | Non-NULL | Distinct | Singleton | Total refs | UI renders | Schema refs |
|---|---|---:|---:|---|---:|---:|---:|
| `id` | integer | 866127 | 866127 |  | 7609 | 33 | 2 |
| `status` | character varying | 866127 | 81 |  | 4633 | 16 | 5 |
| `vob_verified` | boolean | 475888 | 2 |  | 194 | 16 | 6 |
| `contact_name` | text | 390231 | 390231 |  | 191 | 10 | 4 |
| `facility_name` | character varying | 12920 | 18 |  | 761 | 9 | 4 |
| `admitted` | boolean | 480425 | 2 |  | 574 | 8 | 6 |
| `lead_status_flag` | character varying | 866127 | 1 | none | 30 | 6 | 4 |
| `contact_phone` | text | 384551 | 384551 |  | 124 | 6 | 4 |
| `rate` | double precision | 8430 | 61 |  | 446 | 6 | 3 |
| `last_activity_at` | timestamp without time zone | 2551 | 2551 |  | 98 | 6 | 2 |
| `lead_source` | character varying | 496867 | 425 |  | 256 | 5 | 3 |
| `lead_id` | character varying | 478436 | 311507 |  | 1159 | 5 | 2 |
| `disposition` | character varying | 13243 | 89 |  | 92 | 5 | 4 |
| `campaign_name` | character varying | 1727 | 6 |  | 747 | 5 | 6 |
| `caller_is_patient` | boolean | 866127 | 1 | False | 13 | 4 | 2 |
| `contact_email` | text | 91187 | 91187 |  | 93 | 4 | 3 |
| `call_note` | text | 27898 | 22322 |  | 91 | 4 | 3 |
| `contact_state` | character varying | 18201 | 135 |  | 52 | 4 | 3 |
| `contact_city` | text | 15201 | 15201 |  | 41 | 4 | 3 |
| `contact_zip` | text | 7839 | 7839 |  | 41 | 4 | 3 |
| `insurance_name` | character varying | 6371 | 613 |  | 36 | 4 | 3 |
| `vob_status` | character varying | 5567 | 12 |  | 43 | 4 | 3 |
| `company` | character varying | 5101 | 244 |  | 65 | 4 | 2 |
| `contact_address` | text | 4225 | 4225 |  | 38 | 4 | 3 |
| `referred_by` | character varying | 3674 | 241 |  | 16 | 4 | 3 |
| `policy_number` | character varying | 394 | 393 |  | 30 | 4 | 2 |
| `how_did_you_hear` | text | 3 | 3 |  | 14 | 4 | 3 |
| `assigned_to_user_id` | integer | 1 | 1 | 41 | 59 | 4 | 3 |
| `group_id` | character varying | 1 | 1 | . | 126 | 4 | 2 |
| `is_hotlist` | boolean | 866127 | 1 | False | 21 | 3 | 4 |
| `lead_score` | integer | 866127 | 6 |  | 46 | 3 | 2 |
| `lead_created_at` | timestamp without time zone | 858727 | 678558 |  | 94 | 3 | 2 |
| `gclid` | character varying | 61781 | 43263 |  | 155 | 3 | 4 |
| `utm_medium` | character varying | 38059 | 74 |  | 43 | 3 | 2 |
| `utm_campaign` | character varying | 36716 | 120 |  | 43 | 3 | 2 |
| `utm_source` | character varying | 26397 | 32 |  | 70 | 3 | 2 |
| `utm_term` | character varying | 21634 | 559 |  | 13 | 3 | 2 |
| `utm_content` | character varying | 16027 | 18 |  | 23 | 3 | 2 |
| `facebook_lead_id` | character varying | 1921 | 1907 |  | 14 | 3 | 2 |
| `next_follow_up_at` | timestamp without time zone | 164 | 14 |  | 38 | 3 | 3 |
| `lead_owner_user_id` | integer | 5 | 2 |  | 32 | 3 | 3 |
| `created_at` | timestamp without time zone | 866127 | 866120 |  | 1337 | 2 | 1 |
| `email_opt_in` | boolean | 866127 | 1 | False | 12 | 2 | 3 |
| `is_form` | boolean | 866127 | 1 | False | 15 | 2 | 3 |
| `missed_call` | boolean | 866127 | 1 | False | 6 | 2 | 2 |
| `patient_email_opt_in` | boolean | 866127 | 1 | False | 7 | 2 | 2 |
| `probability` | numeric | 7400 | 9 |  | 74 | 2 | 2 |
| `admitted_at` | timestamp without time zone | 5889 | 2957 |  | 23 | 2 | 0 |
| `notes` | text | 2561 | 76 |  | 627 | 2 | 4 |
| `last_modified_at` | timestamp without time zone | 8 | 8 |  | 12 | 2 | 1 |
| `last_modified_by_user_id` | integer | 8 | 1 | 82 | 13 | 2 | 1 |
| `created_by_user_id` | integer | 3 | 1 | 82 | 76 | 2 | 1 |
| `facility_admit_alerts` | jsonb | 866127 | 1 | {} | 14 | 1 | 3 |
| `facility_vob_flags` | jsonb | 866127 | 1 | {} | 14 | 1 | 3 |
| `labels` | jsonb | 866127 | 1 | [] | 107 | 1 | 4 |
| `qualifying_factors` | jsonb | 866127 | 70 |  | 13 | 1 | 4 |

## active_data (24 cols)

| Column | Type | Non-NULL | Distinct | Singleton | Total refs | UI renders | Schema refs |
|---|---|---:|---:|---|---:|---:|---:|
| `ben_last_sync_at` | timestamp without time zone | 866127 | 866107 |  | 3 | 0 | 0 |
| `custom_fields` | jsonb | 866127 | 166804 |  | 73 | 0 | 2 |
| `facility_id` | character varying | 866127 | 6 |  | 487 | 0 | 3 |
| `is_deleted` | boolean | 866127 | 2 |  | 206 | 0 | 2 |
| `is_manual_entry` | boolean | 866127 | 2 |  | 15 | 0 | 2 |
| `organization_id` | character varying | 866127 | 4 |  | 3079 | 0 | 0 |
| `updated_at` | timestamp without time zone | 866127 | 866107 |  | 515 | 0 | 1 |
| `contact_phone_hash` | character varying | 858135 | 506662 |  | 24 | 0 | 0 |
| `contact_name_hash` | character varying | 857181 | 279228 |  | 12 | 0 | 0 |
| `attribution_channel` | character varying | 478433 | 8 |  | 11 | 0 | 0 |
| `match_method` | character varying | 478433 | 4 |  | 22 | 0 | 0 |
| `phone` | text | 474059 | 474059 |  | 852 | 0 | 0 |
| `name` | text | 466950 | 466950 |  | 4213 | 0 | 0 |
| `salesforce_id` | character varying | 387691 | 387691 |  | 61 | 0 | 0 |
| `contact_email_hash` | character varying | 166554 | 131167 |  | 23 | 0 | 0 |
| `embedding_generated_at` | timestamp without time zone | 27802 | 57 |  | 5 | 0 | 0 |
| `campaign_id` | bigint | 12705 | 59 |  | 1485 | 0 | 8 |
| `ad_group_id` | bigint | 9337 | 70 |  | 153 | 0 | 2 |
| `ctm_call_id` | character varying | 684 | 684 |  | 121 | 0 | 2 |
| `discharge_date` | timestamp without time zone | 25 | 20 |  | 5 | 0 | 2 |
| `ben_coverage_status` | character varying | 6 | 2 |  | 19 | 0 | 0 |
| `ben_eligibility_check_id` | character varying | 6 | 6 |  | 27 | 0 | 0 |
| `ben_patient_id` | character varying | 6 | 6 |  | 16 | 0 | 0 |
| `vob_checked_at` | timestamp without time zone | 6 | 6 |  | 11 | 0 | 0 |
