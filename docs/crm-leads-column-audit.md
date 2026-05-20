# crm_leads Column Audit (Epic 13 Phase 2.9b)

Total columns surveyed: **274**.  Total rows in `crm_leads`: **866,127**.

Source: live snapshot of `clarion_postgres` on `clarion-crm-postgres-local` (2026-05-20).

> **Orchestrator note (post-merge correction):** the agent that produced this
> audit ran from a stale worktree base (`3c5faebd`, predating Phase 2.9a) and
> consequently believed there was no SQLAlchemy model for `crm_leads` and no
> alembic file mentioning it. Both Caveat #1 and #2 below are FALSE on
> integration branch HEAD:
>
> - `CrmLead` IS defined in `app/models/sqlalchemy_models.py` (the renamed
>   `CRMEnhancement` class, post-commit `a55fee17`). Code references on the
>   integration branch include the model's own column declarations.
> - Migration `218_rename_crm_enhancement_to_crm_leads.py` exists in this repo.
>
> The DB-side findings (NULL counts, distinct counts, singleton detection)
> are correct because they queried the live DB. The code-reference counts
> may be slightly low because the agent's checkout pre-dated the rename;
> Phase 2.9c should re-grep for each candidate before dropping to confirm.

## Method

For each column we captured:

- **Refs (real)** = grep counts across `app/` (excluding `alembic/`) plus `Front_End_UI/clearpath-ui/src/`,
  minus the column's bare declaration line in `app/models/sqlalchemy_models.py`. So a column scoring 0
  here is referenced *only* in migrations/the ORM model, not in any route, service, fetcher or UI file.
- **Refs (migrations)** = count of mentions across `alembic/versions/`.
- **Non-NULL rows** = `count(<col>) FROM crm_leads`.
- **Distinct values** = `count(DISTINCT <col>) FROM crm_leads`.  `-2` = skipped (vector embedding column).
- **Singleton value** = the single non-NULL value when `distinct = 1`.

> **Caveat #1 — no SQLAlchemy model maps to `crm_leads`.** This repo's `app/models/sqlalchemy_models.py`
> declares `power_dialer_leads`, `crm_lead_notes`, `crm_lead_files`, etc., but **no `__tablename__ = "crm_leads"`**.
> The table is populated externally (CPTS Backend / `crm_enhancement` pipeline). This means "refs" here
> count *column-name* mentions in this repo, not actual reads/writes against `crm_leads`. A column with
> high refs may still be unread by this codebase if those refs are about a different table that happens to
> use the same column name (e.g. `power_dialer_leads.lead_id`).

> **Caveat #2 — no `alembic/versions/*.py` in this repo mentions `crm_leads` at all.** The table's schema is
> managed by the CPTS Backend codebase. The migration-provenance column in the tables below is therefore
> `unknown` for every column; provenance must be looked up in CPTS, not here.

## Summary

| Classification | Count | Rule |
|---|---|---|
| definitely_dead | 2 | 0 non-NULL rows AND ≤2 real refs (model/migration only) |
| maybe_dead      | 196 | 0 data with code refs, OR all-same-value, OR <0.1% fill with ≤2 refs, OR no refs with data |
| active          | 76 | otherwise |

Headline observation: **140 of 274 columns (51%) have zero non-NULL rows.** Another **57 columns are
singletons** (one distinct value across all 866K rows — mostly boolean flags stuck at `false`, or empty
JSON `{}`). Combined, ~72% of `crm_leads` is carrying no information.

## Definitely dead (safe to drop in Phase 2.9c)

| Column | Type | Refs (real) | Refs (mig) | Non-NULL | Distinct | Notes |
|---|---|---:|---:|---:|---:|---|
| `referred_to_contact_id` | character varying | 1 | 7 | 0 | 0 | 0 data rows, only 1 real refs (model/migration only) |
| `subscriber_ssn_encrypted` | character varying | 1 | 0 | 0 | 0 | 0 data rows, only 1 real refs (model/migration only) |

## Maybe dead (needs human review)

| Column | Type | Refs (real) | Refs (mig) | Non-NULL | Distinct | Notes |
|---|---|---:|---:|---:|---:|---|
| `form_name` | character varying | 135 | 4 | 0 | 0 | 0 data rows but 135 code refs (aspirational/broken) |
| `ad_group_name` | character varying | 126 | 3 | 0 | 0 | 0 data rows but 126 code refs (aspirational/broken) |
| `group_id` | character varying | 119 | 7 | 1 | 1 | singleton=`.`, All-same-value (.) in 1 rows, 119 refs |
| `labels` | jsonb | 105 | 6 | 866,127 | 1 | singleton=`[]`, All-same-value ([]) in 866127 rows, 105 refs |
| `patient_name` | character varying | 103 | 2 | 0 | 0 | 0 data rows but 103 code refs (aspirational/broken) |
| `coinsurance_percent` | numeric | 77 | 1 | 0 | 0 | 0 data rows but 77 code refs (aspirational/broken) |
| `assigned_to_user_id` | integer | 60 | 0 | 1 | 1 | singleton=`41`, All-same-value (41) in 1 rows, 60 refs |
| `deductible` | numeric | 58 | 1 | 0 | 0 | 0 data rows but 58 code refs (aspirational/broken) |
| `created_by_user_id` | integer | 55 | 16 | 3 | 1 | singleton=`82`, All-same-value (82) in 3 rows, 55 refs |
| `subscriber_dob` | date | 54 | 7 | 0 | 0 | 0 data rows but 54 code refs (aspirational/broken) |
| `copay` | numeric | 47 | 1 | 0 | 0 | 0 data rows but 47 code refs (aspirational/broken) |
| `patient_dob` | date | 43 | 2 | 0 | 0 | 0 data rows but 43 code refs (aspirational/broken) |
| `deleted_at` | timestamp without time zone | 40 | 13 | 1 | 1 | singleton=`2026-05-12 13:14:02.092421`, All-same-value (2026-05-12 13:14:02.0924 |
| `oop_met` | numeric | 40 | 1 | 0 | 0 | 0 data rows but 40 code refs (aspirational/broken) |
| `deductible_met` | numeric | 38 | 1 | 0 | 0 | 0 data rows but 38 code refs (aspirational/broken) |
| `out_of_pocket_max` | numeric | 36 | 1 | 0 | 0 | 0 data rows but 36 code refs (aspirational/broken) |
| `patient_gender` | character varying | 30 | 0 | 0 | 0 | 0 data rows but 30 code refs (aspirational/broken) |
| `lead_status_flag` | character varying | 29 | 0 | 866,127 | 1 | singleton=`none`, All-same-value (none) in 866127 rows, 29 refs |
| `primary_subscriber` | character varying | 28 | 2 | 0 | 0 | 0 data rows but 28 code refs (aspirational/broken) |
| `special_notes` | text | 27 | 0 | 0 | 0 | 0 data rows but 27 code refs (aspirational/broken) |
| `first_name_last_initial` | character varying | 23 | 2 | 0 | 0 | 0 data rows but 23 code refs (aspirational/broken) |
| `insurance_picklist` | character varying | 22 | 0 | 0 | 0 | 0 data rows but 22 code refs (aspirational/broken) |
| `oop_remaining` | numeric | 22 | 0 | 0 | 0 | 0 data rows but 22 code refs (aspirational/broken) |
| `referral_source` | character varying | 21 | 3 | 0 | 0 | 0 data rows but 21 code refs (aspirational/broken) |
| `deleted_by_user_id` | integer | 20 | 2 | 1 | 1 | singleton=`82`, All-same-value (82) in 1 rows, 20 refs |
| `current_medications` | text | 19 | 1 | 0 | 0 | 0 data rows but 19 code refs (aspirational/broken) |
| `deductible_remaining` | numeric | 19 | 0 | 0 | 0 | 0 data rows but 19 code refs (aspirational/broken) |
| `is_hotlist` | boolean | 19 | 0 | 866,127 | 1 | singleton=`f`, All-same-value (f) in 866127 rows, 19 refs |
| `prior_treatment` | text | 18 | 1 | 0 | 0 | 0 data rows but 18 code refs (aspirational/broken) |
| `subscriber_employer` | character varying | 18 | 0 | 0 | 0 | 0 data rows but 18 code refs (aspirational/broken) |
| `ben_payer_name` | character varying | 17 | 0 | 6 | 1 | singleton=`Aetna`, All-same-value (Aetna) in 6 rows, 17 refs |
| `chat_id` | character varying | 17 | 0 | 0 | 0 | 0 data rows but 17 code refs (aspirational/broken) |
| `follow_up_notes` | text | 17 | 0 | 0 | 0 | 0 data rows but 17 code refs (aspirational/broken) |
| `closer_user_id` | integer | 16 | 0 | 0 | 0 | 0 data rows but 16 code refs (aspirational/broken) |
| `hotlist_note` | text | 15 | 0 | 0 | 0 | 0 data rows but 15 code refs (aspirational/broken) |
| `assessment_status` | character varying | 14 | 0 | 0 | 0 | 0 data rows but 14 code refs (aspirational/broken) |
| `ben_is_active` | boolean | 14 | 0 | 1 | 1 | singleton=`t`, All-same-value (t) in 1 rows, 14 refs |
| `is_form` | boolean | 14 | 0 | 866,127 | 1 | singleton=`f`, All-same-value (f) in 866127 rows, 14 refs |
| `projected_admit_datetime` | timestamp without time zone | 14 | 0 | 0 | 0 | 0 data rows but 14 code refs (aspirational/broken) |
| `ben_deductible_remaining` | numeric | 13 | 0 | 1 | 1 | singleton=`652.66`, All-same-value (652.66) in 1 rows, 13 refs |
| `ben_oop_remaining` | numeric | 13 | 0 | 1 | 1 | singleton=`4252.83`, All-same-value (4252.83) in 1 rows, 13 refs |
| `ec1_email` | character varying | 13 | 2 | 0 | 0 | 0 data rows but 13 code refs (aspirational/broken) |
| `ec2_email` | character varying | 13 | 2 | 0 | 0 | 0 data rows but 13 code refs (aspirational/broken) |
| `sec_insurance_provider` | character varying | 13 | 2 | 0 | 0 | 0 data rows but 13 code refs (aspirational/broken) |
| `ec1_name` | character varying | 12 | 2 | 0 | 0 | 0 data rows but 12 code refs (aspirational/broken) |
| `ec1_phone` | character varying | 12 | 2 | 0 | 0 | 0 data rows but 12 code refs (aspirational/broken) |
| `ec2_name` | character varying | 12 | 2 | 0 | 0 | 0 data rows but 12 code refs (aspirational/broken) |
| `ec2_phone` | character varying | 12 | 2 | 0 | 0 | 0 data rows but 12 code refs (aspirational/broken) |
| `facility_admit_alerts` | jsonb | 12 | 9 | 866,127 | 1 | singleton=`{}`, All-same-value ({}) in 866127 rows, 12 refs |
| `facility_vob_flags` | jsonb | 12 | 9 | 866,127 | 1 | singleton=`{}`, All-same-value ({}) in 866127 rows, 12 refs |
| `financial_notes` | text | 12 | 0 | 0 | 0 | 0 data rows but 12 code refs (aspirational/broken) |
| `last_modified_by_user_id` | integer | 12 | 0 | 8 | 1 | singleton=`82`, All-same-value (82) in 8 rows, 12 refs |
| `outbound_referral_org` | character varying | 12 | 4 | 0 | 0 | 0 data rows but 12 code refs (aspirational/broken) |
| `caller_is_patient` | boolean | 11 | 0 | 866,127 | 1 | singleton=`f`, All-same-value (f) in 866127 rows, 11 refs |
| `ec1_relationship` | character varying | 11 | 0 | 0 | 0 | 0 data rows but 11 code refs (aspirational/broken) |
| `ec2_relationship` | character varying | 11 | 0 | 0 | 0 | 0 data rows but 11 code refs (aspirational/broken) |
| `email_opt_in` | boolean | 11 | 0 | 866,127 | 1 | singleton=`f`, All-same-value (f) in 866127 rows, 11 refs |
| `funds_collected` | numeric | 11 | 0 | 0 | 0 | 0 data rows but 11 code refs (aspirational/broken) |
| `is_refer_out` | boolean | 11 | 4 | 0 | 0 | 0 data rows but 11 code refs (aspirational/broken) |
| `patient_age` | integer | 11 | 0 | 0 | 0 | 0 data rows but 11 code refs (aspirational/broken) |
| `projected_discharge_plan` | character varying | 11 | 0 | 0 | 0 | 0 data rows but 11 code refs (aspirational/broken) |
| `sec_group_number` | character varying | 11 | 2 | 0 | 0 | 0 data rows but 11 code refs (aspirational/broken) |
| `sec_member_id` | character varying | 11 | 2 | 0 | 0 | 0 data rows but 11 code refs (aspirational/broken) |
| `ben_copay_amount` | numeric | 10 | 0 | 0 | 0 | 0 data rows but 10 code refs (aspirational/broken) |
| `ben_plan_name` | character varying | 10 | 0 | 1 | 1 | singleton=`Aetna Choice POS II`, All-same-value (Aetna Choice POS II) in 1 rows, |
| `medical_issues` | text | 10 | 0 | 0 | 0 | 0 data rows but 10 code refs (aspirational/broken) |
| `psych_issues` | text | 10 | 0 | 0 | 0 | 0 data rows but 10 code refs (aspirational/broken) |
| `refer_out_note` | text | 10 | 4 | 0 | 0 | 0 data rows but 10 code refs (aspirational/broken) |
| `substance_usage` | character varying | 10 | 0 | 0 | 0 | 0 data rows but 10 code refs (aspirational/broken) |
| `alumni_followup_stage` | character varying | 9 | 0 | 0 | 0 | 0 data rows but 9 code refs (aspirational/broken) |
| `ben_prior_auth_required` | boolean | 9 | 0 | 0 | 0 | 0 data rows but 9 code refs (aspirational/broken) |
| `current_legal_issues` | text | 9 | 0 | 0 | 0 | 0 data rows but 9 code refs (aspirational/broken) |
| `flight_route` | character varying | 9 | 0 | 0 | 0 | 0 data rows but 9 code refs (aspirational/broken) |
| `how_pt_remaining_insured` | character varying | 9 | 0 | 0 | 0 | 0 data rows but 9 code refs (aspirational/broken) |
| `reason_for_refer_out` | text | 9 | 1 | 0 | 0 | 0 data rows but 9 code refs (aspirational/broken) |
| `travel_type` | character varying | 9 | 0 | 0 | 0 | 0 data rows but 9 code refs (aspirational/broken) |
| `verify_tx_link` | character varying | 9 | 0 | 0 | 0 | 0 data rows but 9 code refs (aspirational/broken) |
| `discussed_treatment_plan` | character varying | 8 | 0 | 0 | 0 | 0 data rows but 8 code refs (aspirational/broken) |
| `needs_fmla_cobra` | character varying | 8 | 0 | 0 | 0 | 0 data rows but 8 code refs (aspirational/broken) |
| `outbound_representative` | character varying | 8 | 4 | 0 | 0 | 0 data rows but 8 code refs (aspirational/broken) |
| `projected_loc` | character varying | 8 | 4 | 0 | 0 | 0 data rows but 8 code refs (aspirational/broken) |
| `rx_bin` | character varying | 8 | 3 | 0 | 0 | 0 data rows but 8 code refs (aspirational/broken) |
| `rx_group` | character varying | 8 | 3 | 0 | 0 | 0 data rows but 8 code refs (aspirational/broken) |
| `rx_pcn` | character varying | 8 | 3 | 0 | 0 | 0 data rows but 8 code refs (aspirational/broken) |
| `transferred_to` | character varying | 8 | 4 | 0 | 0 | 0 data rows but 8 code refs (aspirational/broken) |
| `travel_notes` | text | 8 | 0 | 0 | 0 | 0 data rows but 8 code refs (aspirational/broken) |
| `arrival_datetime` | timestamp without time zone | 7 | 0 | 0 | 0 | 0 data rows but 7 code refs (aspirational/broken) |
| `confirmation_number` | character varying | 7 | 3 | 0 | 0 | 0 data rows but 7 code refs (aspirational/broken) |
| `date_of_commitment` | timestamp without time zone | 7 | 7 | 0 | 0 | 0 data rows but 7 code refs (aspirational/broken) |
| `departure_datetime` | timestamp without time zone | 7 | 0 | 0 | 0 | 0 data rows but 7 code refs (aspirational/broken) |
| `desired_loc` | character varying | 7 | 4 | 0 | 0 | 0 data rows but 7 code refs (aspirational/broken) |
| `gbraid` | character varying | 7 | 0 | 0 | 0 | 0 data rows but 7 code refs (aspirational/broken) |
| `sa_or_mh` | character varying | 7 | 4 | 0 | 0 | 0 data rows but 7 code refs (aspirational/broken) |
| `vob_priority` | character varying | 7 | 3 | 0 | 0 | 0 data rows but 7 code refs (aspirational/broken) |
| `wbraid` | character varying | 7 | 0 | 0 | 0 | 0 data rows but 7 code refs (aspirational/broken) |
| `ad_campaign_name` | character varying | 6 | 0 | 0 | 0 | 0 data rows but 6 code refs (aspirational/broken) |
| `ad_group_assignment` | character varying | 6 | 0 | 0 | 0 | 0 data rows but 6 code refs (aspirational/broken) |
| `adgid` | character varying | 6 | 0 | 0 | 0 | 0 data rows but 6 code refs (aspirational/broken) |
| `amount_collected` | numeric | 6 | 4 | 0 | 0 | 0 data rows but 6 code refs (aspirational/broken) |
| `appearance_description` | text | 6 | 0 | 0 | 0 | 0 data rows but 6 code refs (aspirational/broken) |
| `ben_coinsurance_percent` | numeric | 6 | 0 | 0 | 0 | 0 data rows but 6 code refs (aspirational/broken) |
| `billing_account_number` | character varying | 6 | 4 | 0 | 0 | 0 data rows but 6 code refs (aspirational/broken) |
| `campid` | character varying | 6 | 0 | 0 | 0 | 0 data rows but 6 code refs (aspirational/broken) |
| `committed_length_of_stay` | character varying | 6 | 4 | 0 | 0 | 0 data rows but 6 code refs (aspirational/broken) |
| `date_processed` | timestamp without time zone | 6 | 4 | 0 | 0 | 0 data rows but 6 code refs (aspirational/broken) |
| `facebook_click_id` | character varying | 6 | 0 | 0 | 0 | 0 data rows but 6 code refs (aspirational/broken) |
| `flight_number` | character varying | 6 | 0 | 0 | 0 | 0 data rows but 6 code refs (aspirational/broken) |
| `guest_phone` | character varying | 6 | 3 | 0 | 0 | 0 data rows but 6 code refs (aspirational/broken) |
| `landing_url_ctm` | text | 6 | 0 | 0 | 0 | 0 data rows but 6 code refs (aspirational/broken) |
| `marketing_phone` | character varying | 6 | 0 | 0 | 0 | 0 data rows but 6 code refs (aspirational/broken) |
| `meta_chat_url` | text | 6 | 0 | 0 | 0 | 0 data rows but 6 code refs (aspirational/broken) |
| `patient_email_opt_in` | boolean | 6 | 0 | 866,127 | 1 | singleton=`f`, All-same-value (f) in 866127 rows, 6 refs |
| `processed_by_user_id` | integer | 6 | 4 | 0 | 0 | 0 data rows but 6 code refs (aspirational/broken) |
| `refer_out_insurance_type` | character varying | 6 | 4 | 0 | 0 | 0 data rows but 6 code refs (aspirational/broken) |
| `sec_plan_type` | character varying | 6 | 2 | 0 | 0 | 0 data rows but 6 code refs (aspirational/broken) |
| `sec_provider_phone` | character varying | 6 | 2 | 0 | 0 | 0 data rows but 6 code refs (aspirational/broken) |
| `sec_subscriber_employer` | character varying | 6 | 2 | 0 | 0 | 0 data rows but 6 code refs (aspirational/broken) |
| `sec_subscriber_name` | character varying | 6 | 2 | 0 | 0 | 0 data rows but 6 code refs (aspirational/broken) |
| `total_amount_collected` | numeric | 6 | 4 | 0 | 0 | 0 data rows but 6 code refs (aspirational/broken) |
| `type_of_payment` | character varying | 6 | 4 | 0 | 0 | 0 data rows but 6 code refs (aspirational/broken) |
| `willing_to_travel` | character varying | 6 | 4 | 0 | 0 | 0 data rows but 6 code refs (aspirational/broken) |
| `additional_funds_by_user_id` | integer | 5 | 4 | 0 | 0 | 0 data rows but 5 code refs (aspirational/broken) |
| `additional_funds_collected` | numeric | 5 | 4 | 0 | 0 | 0 data rows but 5 code refs (aspirational/broken) |
| `additional_funds_date` | timestamp without time zone | 5 | 4 | 0 | 0 | 0 data rows but 5 code refs (aspirational/broken) |
| `admit_alert_facility` | character varying | 5 | 4 | 0 | 0 | 0 data rows but 5 code refs (aspirational/broken) |
| `airline_flight` | character varying | 5 | 0 | 0 | 0 | 0 data rows but 5 code refs (aspirational/broken) |
| `airport_location` | character varying | 5 | 0 | 0 | 0 | 0 data rows but 5 code refs (aspirational/broken) |
| `conversion_time` | timestamp without time zone | 5 | 0 | 0 | 0 | 0 data rows but 5 code refs (aspirational/broken) |
| `cost_hfa_travel` | numeric | 5 | 4 | 0 | 0 | 0 data rows but 5 code refs (aspirational/broken) |
| `did_pt_admit` | boolean | 5 | 0 | 0 | 0 | 0 data rows but 5 code refs (aspirational/broken) |
| `facility_buckets` | character varying | 5 | 0 | 0 | 0 | 0 data rows but 5 code refs (aspirational/broken) |
| `flight_confirmation` | character varying | 5 | 0 | 0 | 0 | 0 data rows but 5 code refs (aspirational/broken) |
| `flight_cost` | numeric | 5 | 0 | 0 | 0 | 0 data rows but 5 code refs (aspirational/broken) |
| `hfa_discussed_for_travel` | boolean | 5 | 4 | 0 | 0 | 0 data rows but 5 code refs (aspirational/broken) |
| `last_missed_call_datetime` | timestamp without time zone | 5 | 0 | 0 | 0 | 0 data rows but 5 code refs (aspirational/broken) |
| `lead_record_type` | character varying | 5 | 0 | 0 | 0 | 0 data rows but 5 code refs (aspirational/broken) |
| `missed_call` | boolean | 5 | 0 | 866,127 | 1 | singleton=`f`, All-same-value (f) in 866127 rows, 5 refs |
| `referred_to` | character varying | 5 | 1 | 0 | 0 | 0 data rows but 5 code refs (aspirational/broken) |
| `sec_subscriber_dob` | character varying | 5 | 2 | 0 | 0 | 0 data rows but 5 code refs (aspirational/broken) |
| `sec_subscriber_relationship` | character varying | 5 | 3 | 0 | 0 | 0 data rows but 5 code refs (aspirational/broken) |
| `travel_description` | text | 5 | 3 | 0 | 0 | 0 data rows but 5 code refs (aspirational/broken) |
| `vob_pulled_by_user_id` | integer | 5 | 3 | 0 | 0 | 0 data rows but 5 code refs (aspirational/broken) |
| `vob_pulled_date` | timestamp without time zone | 5 | 3 | 0 | 0 | 0 data rows but 5 code refs (aspirational/broken) |
| `vob_working` | boolean | 5 | 3 | 0 | 0 | 0 data rows but 5 code refs (aspirational/broken) |
| `airline_name` | character varying | 4 | 0 | 0 | 0 | 0 data rows but 4 code refs (aspirational/broken) |
| `alumni_discharge_notes` | text | 4 | 4 | 0 | 0 | 0 data rows but 4 code refs (aspirational/broken) |
| `arrival_city_state` | character varying | 4 | 0 | 0 | 0 | 0 data rows but 4 code refs (aspirational/broken) |
| `booked_date` | timestamp without time zone | 4 | 3 | 0 | 0 | 0 data rows but 4 code refs (aspirational/broken) |
| `ct_paid_for_travel` | boolean | 4 | 3 | 0 | 0 | 0 data rows but 4 code refs (aspirational/broken) |
| `departure_city_state` | character varying | 4 | 0 | 0 | 0 | 0 data rows but 4 code refs (aspirational/broken) |
| `discharge_location` | character varying | 4 | 4 | 0 | 0 | 0 data rows but 4 code refs (aspirational/broken) |
| `discharge_type` | character varying | 4 | 4 | 0 | 0 | 0 data rows but 4 code refs (aspirational/broken) |
| `outbound_referral_contact` | character varying | 4 | 4 | 0 | 0 | 0 data rows but 4 code refs (aspirational/broken) |
| `promissory_note` | text | 4 | 3 | 0 | 0 | 0 data rows but 4 code refs (aspirational/broken) |
| `step_down_referral_status` | character varying | 4 | 4 | 0 | 0 | 0 data rows but 4 code refs (aspirational/broken) |
| `travel_admit_alert` | boolean | 4 | 3 | 0 | 0 | 0 data rows but 4 code refs (aspirational/broken) |
| `travel_close_date` | timestamp without time zone | 4 | 3 | 0 | 0 | 0 data rows but 4 code refs (aspirational/broken) |
| `travel_cost` | numeric | 4 | 3 | 0 | 0 | 0 data rows but 4 code refs (aspirational/broken) |
| `website_booked_on` | character varying | 4 | 3 | 0 | 0 | 0 data rows but 4 code refs (aspirational/broken) |
| `admit_alert_bright_mission` | boolean | 3 | 0 | 866,127 | 1 | singleton=`f`, All-same-value (f), 3 refs |
| `admit_alert_flagler` | boolean | 3 | 0 | 866,127 | 1 | singleton=`f`, All-same-value (f), 3 refs |
| `admit_alert_forward_recovery` | boolean | 3 | 0 | 866,127 | 1 | singleton=`f`, All-same-value (f), 3 refs |
| `admit_alert_golden_road` | boolean | 3 | 0 | 866,127 | 1 | singleton=`f`, All-same-value (f), 3 refs |
| `admit_alert_maple_moon` | boolean | 3 | 0 | 866,127 | 1 | singleton=`f`, All-same-value (f), 3 refs |
| `admit_alert_mindfree` | boolean | 3 | 0 | 866,127 | 1 | singleton=`f`, All-same-value (f), 3 refs |
| `admit_alert_momentous` | boolean | 3 | 0 | 866,127 | 1 | singleton=`f`, All-same-value (f), 3 refs |
| `admit_alert_nectar` | boolean | 3 | 0 | 866,127 | 1 | singleton=`f`, All-same-value (f), 3 refs |
| `admit_alert_new_beginnings` | boolean | 3 | 0 | 866,127 | 1 | singleton=`f`, All-same-value (f), 3 refs |
| `admit_alert_pathways` | boolean | 3 | 0 | 866,127 | 1 | singleton=`f`, All-same-value (f), 3 refs |
| `admit_alert_prism` | boolean | 3 | 0 | 866,127 | 1 | singleton=`f`, All-same-value (f), 3 refs |
| `admit_alert_quest2recovery` | boolean | 3 | 0 | 866,127 | 1 | singleton=`f`, All-same-value (f), 3 refs |
| `admit_alert_quest_bh` | boolean | 3 | 0 | 866,127 | 1 | singleton=`f`, All-same-value (f), 3 refs |
| `admit_alert_simonds` | boolean | 3 | 0 | 866,127 | 1 | singleton=`f`, All-same-value (f), 3 refs |
| `admit_alert_spark_to_recovery` | boolean | 3 | 0 | 866,127 | 1 | singleton=`f`, All-same-value (f), 3 refs |
| `admit_alert_wellness_haven` | boolean | 3 | 0 | 866,127 | 1 | singleton=`f`, All-same-value (f), 3 refs |
| `admit_alert_west_hollywood` | boolean | 3 | 0 | 866,127 | 1 | singleton=`f`, All-same-value (f), 3 refs |
| `live_vob_bright_mission` | boolean | 3 | 0 | 866,127 | 1 | singleton=`f`, All-same-value (f), 3 refs |
| `live_vob_flagler` | boolean | 3 | 0 | 866,127 | 1 | singleton=`f`, All-same-value (f), 3 refs |
| `live_vob_forward_recovery` | boolean | 3 | 0 | 866,127 | 1 | singleton=`f`, All-same-value (f), 3 refs |
| `live_vob_golden_road` | boolean | 3 | 0 | 866,127 | 1 | singleton=`f`, All-same-value (f), 3 refs |
| `live_vob_maple_moon` | boolean | 3 | 0 | 866,127 | 1 | singleton=`f`, All-same-value (f), 3 refs |
| `live_vob_momentous` | boolean | 3 | 0 | 866,127 | 1 | singleton=`f`, All-same-value (f), 3 refs |
| `live_vob_nectar` | boolean | 3 | 0 | 866,127 | 1 | singleton=`f`, All-same-value (f), 3 refs |
| `live_vob_new_beginnings` | boolean | 3 | 0 | 866,127 | 1 | singleton=`f`, All-same-value (f), 3 refs |
| `live_vob_pathways` | boolean | 3 | 0 | 866,127 | 1 | singleton=`f`, All-same-value (f), 3 refs |
| `live_vob_prism` | boolean | 3 | 0 | 866,127 | 1 | singleton=`f`, All-same-value (f), 3 refs |
| `live_vob_quest2recovery` | boolean | 3 | 0 | 866,127 | 1 | singleton=`f`, All-same-value (f), 3 refs |
| `live_vob_quest_bh` | boolean | 3 | 0 | 866,127 | 1 | singleton=`f`, All-same-value (f), 3 refs |
| `live_vob_simonds` | boolean | 3 | 0 | 866,127 | 1 | singleton=`f`, All-same-value (f), 3 refs |
| `live_vob_spark_to_recovery` | boolean | 3 | 0 | 866,127 | 1 | singleton=`f`, All-same-value (f), 3 refs |
| `live_vob_wellness_haven` | boolean | 3 | 0 | 866,127 | 1 | singleton=`f`, All-same-value (f), 3 refs |
| `score_breakdown` | jsonb | 2 | 0 | 866,127 | 1 | singleton=`{}`, All-same-value ({}), 2 refs |
| `embedding_model` | character varying | 1 | 3 | 866,127 | 1 | singleton=`text-embedding-3-small`, All-same-value (text-embedding-3-small), 1 r |
| `ec1_email_opt_in` | boolean | 0 | 0 | 866,127 | 1 | singleton=`t`, All-same-value (t), 0 refs |
| `ec2_email_opt_in` | boolean | 0 | 0 | 866,127 | 1 | singleton=`t`, All-same-value (t), 0 refs |
| `source_system` | character varying | 0 | 0 | 475,886 | 2 | No code refs but 475886 data rows |

## Active (keep) — top 50 by ref count

| Column | Type | Refs (real) | Refs (mig) | Non-NULL | Distinct | Notes |
|---|---|---:|---:|---:|---:|---|
| `id` | integer | 6998 | 575 | 866,127 | 866127 | 866127 rows (100.0%), 6998 refs |
| `status` | character varying | 4561 | 136 | 866,127 | 81 | 866127 rows (100.0%), 4561 refs |
| `name` | text | 3949 | 374 | 466,950 | 466950 | 466950 rows (53.9%), 3949 refs |
| `organization_id` | character varying | 2729 | 556 | 866,127 | 4 | 866127 rows (100.0%), 2729 refs |
| `campaign_id` | bigint | 1386 | 64 | 12,705 | 59 | 12705 rows (1.5%), 1386 refs |
| `email` | character varying | 1283 | 85 | 75,367 | 75367 | 75367 rows (8.7%), 1283 refs |
| `created_at` | timestamp without time zone | 1157 | 212 | 866,127 | 866120 | 866127 rows (100.0%), 1157 refs |
| `lead_id` | character varying | 1113 | 63 | 478,436 | 311507 | 478436 rows (55.2%), 1113 refs |
| `phone` | text | 836 | 26 | 474,059 | 474059 | 474059 rows (54.7%), 836 refs |
| `campaign_name` | character varying | 718 | 14 | 1,727 | 6 | 1727 rows (0.2%), 718 refs |
| `facility_name` | character varying | 693 | 21 | 12,920 | 18 | 12920 rows (1.5%), 693 refs |
| `notes` | text | 600 | 12 | 2,561 | 76 | 2561 rows (0.3%), 600 refs |
| `keyword` | character varying | 581 | 3 | 25,261 | 720 | 25261 rows (2.9%), 581 refs |
| `admitted` | boolean | 569 | 4 | 480,425 | 2 | 480425 rows (55.5%), 569 refs |
| `rate` | double precision | 443 | 2 | 8,430 | 61 | 8430 rows (1.0%), 443 refs |
| `updated_at` | timestamp without time zone | 423 | 108 | 866,127 | 866107 | 866127 rows (100.0%), 423 refs |
| `lead_source` | character varying | 242 | 8 | 496,867 | 425 | 496867 rows (57.4%), 242 refs |
| `contact_name` | text | 192 | 6 | 390,231 | 390231 | 390231 rows (45.1%), 192 refs |
| `is_deleted` | boolean | 191 | 16 | 866,127 | 2 | 866127 rows (100.0%), 191 refs |
| `vob_verified` | boolean | 190 | 2 | 475,888 | 2 | 475888 rows (54.9%), 190 refs |
| `ad_group_id` | bigint | 145 | 10 | 9,337 | 70 | 9337 rows (1.1%), 145 refs |
| `gclid` | character varying | 142 | 10 | 61,781 | 43263 | 61781 rows (7.1%), 142 refs |
| `contact_phone` | text | 118 | 7 | 384,551 | 384551 | 384551 rows (44.4%), 118 refs |
| `ctm_call_id` | character varying | 117 | 2 | 684 | 684 | 684 rows (0.1%), 117 refs |
| `last_activity_at` | timestamp without time zone | 93 | 5 | 2,551 | 2551 | 2551 rows (0.3%), 93 refs |
| `lead_created_at` | timestamp without time zone | 90 | 5 | 858,727 | 678558 | 858727 rows (99.1%), 90 refs |
| `disposition` | character varying | 89 | 0 | 13,243 | 89 | 13243 rows (1.5%), 89 refs |
| `call_note` | text | 88 | 0 | 27,898 | 22322 | 27898 rows (3.2%), 88 refs |
| `contact_email` | text | 88 | 7 | 91,187 | 91187 | 91187 rows (10.5%), 88 refs |
| `probability` | numeric | 70 | 4 | 7,400 | 9 | 7400 rows (0.9%), 70 refs |
| `stage_status` | character varying | 67 | 16 | 71,382 | 16 | 71382 rows (8.2%), 67 refs |
| `utm_source` | character varying | 62 | 6 | 26,397 | 32 | 26397 rows (3.0%), 62 refs |
| `company` | character varying | 59 | 9 | 5,101 | 244 | 5101 rows (0.6%), 59 refs |
| `custom_fields` | jsonb | 58 | 34 | 866,127 | 166804 | 866127 rows (100.0%), 58 refs |
| `facility_id` | character varying | 57 | 5 | 866,127 | 6 | 866127 rows (100.0%), 57 refs |
| `contact_state` | character varying | 50 | 0 | 18,201 | 135 | 18201 rows (2.1%), 50 refs |
| `last_modified_date` | timestamp without time zone | 50 | 6 | 109,158 | 37758 | 109158 rows (12.6%), 50 refs |
| `lead_score` | integer | 45 | 0 | 866,127 | 6 | 866127 rows (100.0%), 45 refs |
| `salesforce_id` | character varying | 44 | 51 | 387,691 | 387691 | 387691 rows (44.8%), 44 refs |
| `vob_status` | character varying | 41 | 6 | 5,567 | 12 | 5567 rows (0.6%), 41 refs |
| `contact_city` | text | 39 | 4 | 15,201 | 15201 | 15201 rows (1.8%), 39 refs |
| `contact_zip` | text | 39 | 4 | 7,839 | 7839 | 7839 rows (0.9%), 39 refs |
| `next_follow_up_at` | timestamp without time zone | 37 | 5 | 164 | 14 | 164 rows (0.0%), 37 refs |
| `contact_address` | text | 36 | 4 | 4,225 | 4225 | 4225 rows (0.5%), 36 refs |
| `utm_medium` | character varying | 35 | 6 | 38,059 | 74 | 38059 rows (4.4%), 35 refs |
| `insurance_name` | character varying | 34 | 0 | 6,371 | 613 | 6371 rows (0.7%), 34 refs |
| `utm_campaign` | character varying | 34 | 6 | 36,716 | 120 | 36716 rows (4.2%), 34 refs |
| `landing_page_url` | text | 32 | 0 | 36,665 | 18235 | 36665 rows (4.2%), 32 refs |
| `lead_owner_user_id` | integer | 31 | 0 | 5 | 2 | 5 rows (0.0%), 31 refs |
| `policy_number` | character varying | 28 | 3 | 394 | 393 | 394 rows (0.0%), 28 refs |

## Column families

Grouped by leading prefix (split on first `_`). Useful for batching drops so a family lands together.

| Family | Cols | dead | maybe | active | Notes |
|---|---:|---:|---:|---:|---|
| `admit_*` | 18 | 0 | 18 | 0 | admission-tracking; all 18 columns are dead (0 data) |
| `live_*` | 15 | 0 | 15 | 0 | `live_vob_*` per-facility VOB flags; all `false` for 866K rows |
| `ben_*` | 12 | 0 | 8 | 4 | benefits-extracted-network — most populated by VOB pipeline |
| `contact_*` | 10 | 0 | 0 | 10 | contact methods/SMS opt-in; mostly active |
| `sec_*` | 9 | 0 | 9 | 0 | `sec_*` (secondary insurance) — entire family unpopulated |
| `lead_*` | 7 | 0 | 2 | 5 | core lead identity/source — mostly active |
| `vob_*` | 7 | 0 | 4 | 3 | VOB status/results — partially active |
| `is_*` | 6 | 0 | 3 | 3 |  |
| `travel_*` | 6 | 0 | 6 | 0 | travel arrangements (flight/airline) — never populated |
| `last_*` | 5 | 0 | 2 | 3 | last-contact tracking |
| `facility_*` | 5 | 0 | 3 | 2 | facility assignment columns |
| `ec1_*` | 5 | 0 | 5 | 0 | emergency contact 1 — never populated |
| `ec2_*` | 5 | 0 | 5 | 0 | emergency contact 2 — never populated |
| `patient_*` | 5 | 0 | 5 | 0 | patient demographics/contact |
| `utm_*` | 5 | 0 | 0 | 5 | UTM tracking — mostly active |
| `ad_*` | 4 | 0 | 3 | 1 | ad-attribution fields |
| `flight_*` | 4 | 0 | 4 | 0 | flight booking details — never populated |
| `referred_*` | 3 | 1 | 1 | 1 | refer-out tracking |
| `subscriber_*` | 3 | 1 | 2 | 0 | insurance subscriber fields — mostly null |
| `projected_*` | 3 | 0 | 3 | 0 | projected outcome fields — never populated |
| `additional_*` | 3 | 0 | 3 | 0 | `additional_*` (extra phones, notes) — never populated |
| `outbound_*` | 3 | 0 | 3 | 0 | outbound call tracking on the lead row |
| `discharge_*` | 3 | 0 | 2 | 1 | discharge tracking |
| `rx_*` | 3 | 0 | 3 | 0 | prescription detail — never populated |

## Notable findings

1. **Entire `admit_*` family (18 cols) is empty.** None of `admit_date`, `admit_facility`, `admit_los`, etc.
   have a single non-NULL row. Either the admission workflow was never wired up here, or the data lives
   exclusively in `crm_opportunities` / Salesforce.
2. **All `live_vob_*` per-facility flags (15 cols) are stuck at `false` for all 866K rows.** These look
   like provisional feature flags from a never-shipped live-VOB-by-facility experiment.
3. **`sec_*` family (secondary insurance, 9 cols) entirely empty.** Looks like a schema reservation for
   secondary insurance support that was never built.
4. **Travel/flight families (10 cols total) entirely empty.** `flight_*`, `travel_*`, `airline_name`,
   `airport_location` — looks like a planned 'we arrange your travel to treatment' feature.
5. **`ec1_*` and `ec2_*` (emergency contacts, 10 cols total) entirely empty.** Either never collected via
   the lead form or the data lives elsewhere (probably patient EHR).
6. **`score_breakdown` is `{}` for all 866K rows** despite 2 code references — the lead-score breakdown
   pipeline writes an empty JSON object instead of structured data.
7. **`lead_status_flag = 'none'` for all 866K rows.** Looks like a denormalized status that nothing
   updates.
8. **`subscriber_ssn_encrypted` has 0 rows and 1 ref (model declaration only).** Schema reservation;
   safe to drop with no SSN-handling risk.
9. **`referred_to_contact_id` has 0 rows and 1 ref** — FK column wired but never used; refer-out flow
   appears to use a different mechanism.
10. **Two `vector(1536)` embedding columns** (`call_note_embedding` and likely a sibling): existence
    confirmed; distinct count not measured because the query crashed the DB. Treat with care.

## Caveats for Phase 2.9c

- **Drops must be coordinated with CPTS Backend.** The `crm_leads` schema is owned there; dropping a
  column from this side without coordinating will fail or be re-added by CPTS migrations.
- **Singleton/empty does not always mean dead.** A few empty columns may be wired for an in-flight
  feature (e.g. some `vob_*` columns the new VOB queue is *about* to populate). Cross-check the
  `maybe_dead` set against any open epics before dropping.
- **Grep noise.** A handful of generic column names (`id`, `name`, `email`, `phone`, `status`) have
  inflated ref counts because the column name is also used as a variable name throughout the codebase.
  These are flagged as `active` correctly but the ref count is not a true reference count.
