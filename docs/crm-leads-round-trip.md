# crm_leads CRM Round-Trip Audit

Total columns: **230**. Total rows: 866,127.

## The round-trip test

For each column we check 4 conditions:
- **ORM** — declared on `CrmLead` class (writable via setattr loop)
- **Update** — field in `LeadUpdateRequest` Pydantic schema (PATCH accepts it)
- **Detail** — field in `LeadDetail` Pydantic schema (GET returns it)
- **UI** — `fieldKey="<col>"` or `lead.<col>` in `DetailSections.tsx` or `LeadDetailSalesforce.tsx`

`non_null` is the count of populated rows — informational only.
A column with 0 non-NULL but full round-trip wiring is still LIVE — the user just hasn't typed in it yet.

## Verdict summary

| Status | Count | Meaning |
|---|---:|---|
| `live_round_trip` | 157 | Full CRM loop wired — user CAN edit and see this column |
| `api_only`        | 16 | API accepts PATCH and returns on GET, but no CRM UI field |
| `read_only`       | 20 | GET returns it but PATCH ignores (usually computed) |
| `write_only`      | 0 | PATCH accepts but GET drops (orphan plumbing) |
| `orm_only`        | 27 | ORM-mapped but not in either Pydantic schema |
| `no_orm`          | 10 | Column exists in DB but no ORM mapping (CPTS-managed) |

## live_round_trip (157 cols)

| Column | ORM | Update | Detail | UI renders | Non-NULL rows |
|---|:-:|:-:|:-:|:-:|---:|
| `vob_verified` | Y | Y | Y | 9 | 475888 |
| `lead_status_flag` | Y | Y | Y | 8 | 866127 |
| `rate` | Y | Y | Y | 8 | 8430 |
| `contact_name` | Y | Y | Y | 6 | 390231 |
| `financial_notes` | Y | Y | Y | 6 | 0 |
| `patient_name` | Y | Y | Y | 6 | 0 |
| `status` | Y | Y | Y | 5 | 866127 |
| `admitted` | Y | Y | Y | 5 | 480425 |
| `amount_collected` | Y | Y | Y | 5 | 0 |
| `coinsurance_percent` | Y | Y | Y | 5 | 0 |
| `copay` | Y | Y | Y | 5 | 0 |
| `deductible` | Y | Y | Y | 5 | 0 |
| `deductible_met` | Y | Y | Y | 5 | 0 |
| `funds_collected` | Y | Y | Y | 5 | 0 |
| `is_refer_out` | Y | Y | Y | 5 | 0 |
| `oop_met` | Y | Y | Y | 5 | 0 |
| `out_of_pocket_max` | Y | Y | Y | 5 | 0 |
| `primary_subscriber` | Y | Y | Y | 5 | 0 |
| `total_amount_collected` | Y | Y | Y | 5 | 0 |
| `caller_is_patient` | Y | Y | Y | 4 | 866127 |
| `contact_phone` | Y | Y | Y | 4 | 384551 |
| `contact_email` | Y | Y | Y | 4 | 91187 |
| `call_note` | Y | Y | Y | 4 | 27898 |
| `contact_state` | Y | Y | Y | 4 | 18201 |
| `contact_city` | Y | Y | Y | 4 | 15201 |
| `disposition` | Y | Y | Y | 4 | 13243 |
| `facility_name` | Y | Y | Y | 4 | 12920 |
| `contact_zip` | Y | Y | Y | 4 | 7839 |
| `insurance_name` | Y | Y | Y | 4 | 6371 |
| `vob_status` | Y | Y | Y | 4 | 5567 |
| `company` | Y | Y | Y | 4 | 5101 |
| `contact_address` | Y | Y | Y | 4 | 4225 |
| `referred_by` | Y | Y | Y | 4 | 3674 |
| `policy_number` | Y | Y | Y | 4 | 394 |
| `how_did_you_hear` | Y | Y | Y | 4 | 3 |
| `group_id` | Y | Y | Y | 4 | 1 |
| `arrival_datetime` | Y | Y | Y | 4 | 0 |
| `billing_account_number` | Y | Y | Y | 4 | 0 |
| `current_legal_issues` | Y | Y | Y | 4 | 0 |
| `current_medications` | Y | Y | Y | 4 | 0 |
| `date_processed` | Y | Y | Y | 4 | 0 |
| `departure_datetime` | Y | Y | Y | 4 | 0 |
| `desired_loc` | Y | Y | Y | 4 | 0 |
| `discussed_treatment_plan` | Y | Y | Y | 4 | 0 |
| `first_name_last_initial` | Y | Y | Y | 4 | 0 |
| `flight_route` | Y | Y | Y | 4 | 0 |
| `hotlist_note` | Y | Y | Y | 4 | 0 |
| `how_pt_remaining_insured` | Y | Y | Y | 4 | 0 |
| `marketing_phone` | Y | Y | Y | 4 | 0 |
| `medical_issues` | Y | Y | Y | 4 | 0 |
| `needs_fmla_cobra` | Y | Y | Y | 4 | 0 |
| `patient_age` | Y | Y | Y | 4 | 0 |
| `patient_dob` | Y | Y | Y | 4 | 0 |
| `patient_gender` | Y | Y | Y | 4 | 0 |
| `prior_treatment` | Y | Y | Y | 4 | 0 |
| `processed_by_user_id` | Y | Y | Y | 4 | 0 |
| `projected_admit_datetime` | Y | Y | Y | 4 | 0 |
| `projected_discharge_plan` | Y | Y | Y | 4 | 0 |
| `psych_issues` | Y | Y | Y | 4 | 0 |
| `refer_out_insurance_type` | Y | Y | Y | 4 | 0 |
| `refer_out_note` | Y | Y | Y | 4 | 0 |
| `sa_or_mh` | Y | Y | Y | 4 | 0 |
| `sec_group_number` | Y | Y | Y | 4 | 0 |
| `sec_insurance_provider` | Y | Y | Y | 4 | 0 |
| `sec_member_id` | Y | Y | Y | 4 | 0 |
| `sec_plan_type` | Y | Y | Y | 4 | 0 |
| `sec_provider_phone` | Y | Y | Y | 4 | 0 |
| `sec_subscriber_employer` | Y | Y | Y | 4 | 0 |
| `sec_subscriber_name` | Y | Y | Y | 4 | 0 |
| `special_notes` | Y | Y | Y | 4 | 0 |
| `subscriber_dob` | Y | Y | Y | 4 | 0 |
| `subscriber_employer` | Y | Y | Y | 4 | 0 |
| `substance_usage` | Y | Y | Y | 4 | 0 |
| `transferred_to` | Y | Y | Y | 4 | 0 |
| `travel_notes` | Y | Y | Y | 4 | 0 |
| `travel_type` | Y | Y | Y | 4 | 0 |
| `type_of_payment` | Y | Y | Y | 4 | 0 |
| `verify_tx_link` | Y | Y | Y | 4 | 0 |
| `willing_to_travel` | Y | Y | Y | 4 | 0 |
| `is_hotlist` | Y | Y | Y | 3 | 866127 |
| `labels` | Y | Y | Y | 3 | 866127 |
| `qualifying_factors` | Y | Y | Y | 3 | 866127 |
| `utm_medium` | Y | Y | Y | 3 | 38059 |
| `utm_campaign` | Y | Y | Y | 3 | 36716 |
| `utm_source` | Y | Y | Y | 3 | 26397 |
| `utm_term` | Y | Y | Y | 3 | 21634 |
| `utm_content` | Y | Y | Y | 3 | 16027 |
| `facebook_lead_id` | Y | Y | Y | 3 | 1921 |
| `next_follow_up_at` | Y | Y | Y | 3 | 164 |
| `lead_owner_user_id` | Y | Y | Y | 3 | 5 |
| `assigned_to_user_id` | Y | Y | Y | 3 | 1 |
| `ad_campaign_name` | Y | Y | Y | 3 | 0 |
| `ad_group_assignment` | Y | Y | Y | 3 | 0 |
| `closer_user_id` | Y | Y | Y | 3 | 0 |
| `facebook_click_id` | Y | Y | Y | 3 | 0 |
| `flight_cost` | Y | Y | Y | 3 | 0 |
| `landing_url_ctm` | Y | Y | Y | 3 | 0 |
| `meta_chat_url` | Y | Y | Y | 3 | 0 |
| `email_opt_in` | Y | Y | Y | 2 | 866127 |
| `is_form` | Y | Y | Y | 2 | 866127 |
| `missed_call` | Y | Y | Y | 2 | 866127 |
| `patient_email_opt_in` | Y | Y | Y | 2 | 866127 |
| `probability` | Y | Y | Y | 2 | 7400 |
| `notes` | Y | Y | Y | 2 | 2561 |
| `additional_funds_by_user_id` | Y | Y | Y | 2 | 0 |
| `additional_funds_collected` | Y | Y | Y | 2 | 0 |
| `additional_funds_date` | Y | Y | Y | 2 | 0 |
| `adgid` | Y | Y | Y | 2 | 0 |
| `admit_alert_facility` | Y | Y | Y | 2 | 0 |
| `airline_flight` | Y | Y | Y | 2 | 0 |
| `airport_location` | Y | Y | Y | 2 | 0 |
| `alumni_followup_stage` | Y | Y | Y | 2 | 0 |
| `appearance_description` | Y | Y | Y | 2 | 0 |
| `assessment_status` | Y | Y | Y | 2 | 0 |
| `booked_date` | Y | Y | Y | 2 | 0 |
| `campid` | Y | Y | Y | 2 | 0 |
| `chat_id` | Y | Y | Y | 2 | 0 |
| `committed_length_of_stay` | Y | Y | Y | 2 | 0 |
| `confirmation_number` | Y | Y | Y | 2 | 0 |
| `conversion_time` | Y | Y | Y | 2 | 0 |
| `cost_hfa_travel` | Y | Y | Y | 2 | 0 |
| `ct_paid_for_travel` | Y | Y | Y | 2 | 0 |
| `date_of_commitment` | Y | Y | Y | 2 | 0 |
| `deductible_remaining` | Y | Y | Y | 2 | 0 |
| `did_pt_admit` | Y | Y | Y | 2 | 0 |
| `facility_buckets` | Y | Y | Y | 2 | 0 |
| `flight_number` | Y | Y | Y | 2 | 0 |
| `follow_up_notes` | Y | Y | Y | 2 | 0 |
| `gbraid` | Y | Y | Y | 2 | 0 |
| `guest_phone` | Y | Y | Y | 2 | 0 |
| `hfa_discussed_for_travel` | Y | Y | Y | 2 | 0 |
| `last_missed_call_datetime` | Y | Y | Y | 2 | 0 |
| `lead_record_type` | Y | Y | Y | 2 | 0 |
| `oop_remaining` | Y | Y | Y | 2 | 0 |
| `projected_loc` | Y | Y | Y | 2 | 0 |
| `promissory_note` | Y | Y | Y | 2 | 0 |
| `reason_for_refer_out` | Y | Y | Y | 2 | 0 |
| `referral_source` | Y | Y | Y | 2 | 0 |
| `referred_to` | Y | Y | Y | 2 | 0 |
| `rx_bin` | Y | Y | Y | 2 | 0 |
| `rx_group` | Y | Y | Y | 2 | 0 |
| `rx_pcn` | Y | Y | Y | 2 | 0 |
| `sec_subscriber_dob` | Y | Y | Y | 2 | 0 |
| `sec_subscriber_relationship` | Y | Y | Y | 2 | 0 |
| `travel_admit_alert` | Y | Y | Y | 2 | 0 |
| `travel_close_date` | Y | Y | Y | 2 | 0 |
| `travel_cost` | Y | Y | Y | 2 | 0 |
| `travel_description` | Y | Y | Y | 2 | 0 |
| `vob_priority` | Y | Y | Y | 2 | 0 |
| `vob_pulled_by_user_id` | Y | Y | Y | 2 | 0 |
| `vob_pulled_date` | Y | Y | Y | 2 | 0 |
| `vob_working` | Y | Y | Y | 2 | 0 |
| `wbraid` | Y | Y | Y | 2 | 0 |
| `website_booked_on` | Y | Y | Y | 2 | 0 |
| `facility_admit_alerts` | Y | Y | Y | 1 | 866127 |
| `facility_vob_flags` | Y | Y | Y | 1 | 866127 |
| `insurance_picklist` | Y | Y | Y | 1 | 0 |

## api_only (16 cols)

| Column | ORM | Update | Detail | UI renders | Non-NULL rows |
|---|:-:|:-:|:-:|:-:|---:|
| `custom_fields` | Y | Y | Y | 0 | 866127 |
| `facility_id` | Y | Y | Y | 0 | 866127 |
| `ctm_call_id` | Y | Y | Y | 0 | 684 |
| `discharge_date` | Y | Y | Y | 0 | 25 |
| `airline_name` | Y | Y | Y | 0 | 0 |
| `alumni_discharge_notes` | Y | Y | Y | 0 | 0 |
| `arrival_city_state` | Y | Y | Y | 0 | 0 |
| `departure_city_state` | Y | Y | Y | 0 | 0 |
| `discharge_location` | Y | Y | Y | 0 | 0 |
| `discharge_type` | Y | Y | Y | 0 | 0 |
| `flight_confirmation` | Y | Y | Y | 0 | 0 |
| `form_name` | Y | Y | Y | 0 | 0 |
| `outbound_referral_contact` | Y | Y | Y | 0 | 0 |
| `outbound_referral_org` | Y | Y | Y | 0 | 0 |
| `outbound_representative` | Y | Y | Y | 0 | 0 |
| `step_down_referral_status` | Y | Y | Y | 0 | 0 |

## read_only (20 cols)

| Column | ORM | Update | Detail | UI renders | Non-NULL rows |
|---|:-:|:-:|:-:|:-:|---:|
| `lead_source` | Y | - | Y | 4 | 496867 |
| `last_activity_at` | Y | - | Y | 4 | 2551 |
| `lead_id` | Y | - | Y | 3 | 478436 |
| `gclid` | Y | - | Y | 3 | 61781 |
| `created_at` | Y | - | Y | 2 | 866127 |
| `lead_created_at` | Y | - | Y | 2 | 858727 |
| `last_modified_at` | Y | - | Y | 2 | 8 |
| `last_modified_by_user_id` | Y | - | Y | 2 | 8 |
| `created_by_user_id` | Y | - | Y | 2 | 3 |
| `id` | Y | - | Y | 1 | 866127 |
| `lead_score` | Y | - | Y | 1 | 866127 |
| `campaign_name` | Y | - | Y | 1 | 1727 |
| `ad_group_name` | Y | - | Y | 1 | 0 |
| `is_deleted` | Y | - | Y | 0 | 866127 |
| `is_manual_entry` | Y | - | Y | 0 | 866127 |
| `score_breakdown` | Y | - | Y | 0 | 866127 |
| `updated_at` | Y | - | Y | 0 | 866127 |
| `campaign_id` | Y | - | Y | 0 | 12705 |
| `ad_group_id` | Y | - | Y | 0 | 9337 |
| `deleted_at` | Y | - | Y | 0 | 1 |

## orm_only (27 cols)

| Column | ORM | Update | Detail | UI renders | Non-NULL rows |
|---|:-:|:-:|:-:|:-:|---:|
| `admitted_at` | Y | - | - | 2 | 5889 |
| `ben_last_sync_at` | Y | - | - | 0 | 866127 |
| `embedding_model` | Y | - | - | 0 | 866127 |
| `organization_id` | Y | - | - | 0 | 866127 |
| `contact_phone_hash` | Y | - | - | 0 | 858135 |
| `contact_name_hash` | Y | - | - | 0 | 857181 |
| `attribution_channel` | Y | - | - | 0 | 478433 |
| `match_method` | Y | - | - | 0 | 478433 |
| `phone` | Y | - | - | 0 | 474059 |
| `name` | Y | - | - | 0 | 466950 |
| `salesforce_id` | Y | - | - | 0 | 387691 |
| `contact_email_hash` | Y | - | - | 0 | 166554 |
| `embedding_generated_at` | Y | - | - | 0 | 27802 |
| `ben_coverage_status` | Y | - | - | 0 | 6 |
| `ben_eligibility_check_id` | Y | - | - | 0 | 6 |
| `ben_patient_id` | Y | - | - | 0 | 6 |
| `ben_payer_name` | Y | - | - | 0 | 6 |
| `vob_checked_at` | Y | - | - | 0 | 6 |
| `ben_deductible_remaining` | Y | - | - | 0 | 1 |
| `ben_is_active` | Y | - | - | 0 | 1 |
| `ben_oop_remaining` | Y | - | - | 0 | 1 |
| `ben_plan_name` | Y | - | - | 0 | 1 |
| `deleted_by_user_id` | Y | - | - | 0 | 1 |
| `ben_coinsurance_percent` | Y | - | - | 0 | 0 |
| `ben_copay_amount` | Y | - | - | 0 | 0 |
| `ben_prior_auth_required` | Y | - | - | 0 | 0 |
| `referred_to_contact_id` | Y | - | - | 0 | 0 |

## no_orm (10 cols)

| Column | ORM | Update | Detail | UI renders | Non-NULL rows |
|---|:-:|:-:|:-:|:-:|---:|
| `source_system` | - | - | - | 0 | 475886 |
| `is_converted` | - | - | - | 0 | 109158 |
| `last_modified_date` | - | - | - | 0 | 109158 |
| `owner_id` | - | - | - | 0 | 109158 |
| `email` | - | - | - | 0 | 75367 |
| `stage_status` | - | - | - | 0 | 71382 |
| `landing_page_url` | - | - | - | 0 | 36665 |
| `keyword` | - | - | - | 0 | 25261 |
| `searchterm` | - | - | - | 0 | 1444 |
| `converted_date` | - | - | - | 0 | 262 |
