# crm_leads Usage Trace — empty_ui Columns

Columns probed: **116**.

Goal: for the 116 `empty_ui` columns (0 non-NULL data + rendered in CRM UI), determine if the column is *actively used by code* or just wired through the UI ↔ DB write-path without any service / analyst / worker code reading it back.

## Method

For each column count attribute-access reads:
- `svc` — `lead.<col>` in `app/services/`
- `llm` — `lead.<col>` in `app/llm/` (analyst fetchers)
- `worker` — `lead.<col>` in `app/workers/` (Celery)
- `orm` — `CrmLead.<col>` anywhere (ORM query/aggregate)
- `crm` — `lead.<col>` in `app/routes/crm/` (informational; this includes the generic setattr loop and schema mapping, not used in the verdict)

Verdict buckets:

| Bucket | Count | Meaning |
|---|---:|---|
| `truly_dead`     | 0 | No code use AND not in Pydantic schemas → safe drop now |
| `ui_passthrough` | 101 | In LeadUpdateRequest/LeadDetail but no code reads → safe to drop column + UI section together |
| `minor_use`      | 13 | 1-2 code references → review individually |
| `active_code`    | 2 | 3+ code references → keep |

## ui_passthrough (101 cols)

| Column | In LeadUpdate | In LeadDetail | svc | llm | worker | orm | crm |
|---|:-:|:-:|:-:|:-:|:-:|:-:|:-:|
| `ad_campaign_name` | Y | Y | 0 | 0 | 0 | 0 | 0 |
| `ad_group_assignment` | Y | Y | 0 | 0 | 0 | 0 | 0 |
| `additional_funds_by_user_id` | Y | Y | 0 | 0 | 0 | 0 | 0 |
| `additional_funds_collected` | Y | Y | 0 | 0 | 0 | 0 | 0 |
| `additional_funds_date` | Y | Y | 0 | 0 | 0 | 0 | 0 |
| `adgid` | Y | Y | 0 | 0 | 0 | 0 | 0 |
| `admit_alert_facility` | Y | Y | 0 | 0 | 0 | 0 | 0 |
| `airline_flight` | Y | Y | 0 | 0 | 0 | 0 | 0 |
| `airport_location` | Y | Y | 0 | 0 | 0 | 0 | 0 |
| `alumni_followup_stage` | Y | Y | 0 | 0 | 0 | 0 | 0 |
| `amount_collected` | Y | Y | 0 | 0 | 0 | 0 | 0 |
| `appearance_description` | Y | Y | 0 | 0 | 0 | 0 | 0 |
| `arrival_datetime` | Y | Y | 0 | 0 | 0 | 0 | 0 |
| `assessment_status` | Y | Y | 0 | 0 | 0 | 0 | 3 |
| `billing_account_number` | Y | Y | 0 | 0 | 0 | 0 | 0 |
| `booked_date` | Y | Y | 0 | 0 | 0 | 0 | 0 |
| `campid` | Y | Y | 0 | 0 | 0 | 0 | 0 |
| `chat_id` | Y | Y | 0 | 0 | 0 | 0 | 0 |
| `coinsurance_percent` | Y | Y | 0 | 0 | 0 | 0 | 0 |
| `committed_length_of_stay` | Y | Y | 0 | 0 | 0 | 0 | 0 |
| `confirmation_number` | Y | Y | 0 | 0 | 0 | 0 | 0 |
| `conversion_time` | Y | Y | 0 | 0 | 0 | 0 | 0 |
| `copay` | Y | Y | 0 | 0 | 0 | 0 | 0 |
| `cost_hfa_travel` | Y | Y | 0 | 0 | 0 | 0 | 0 |
| `ct_paid_for_travel` | Y | Y | 0 | 0 | 0 | 0 | 0 |
| `current_legal_issues` | Y | Y | 0 | 0 | 0 | 0 | 0 |
| `current_medications` | Y | Y | 0 | 0 | 0 | 0 | 0 |
| `date_of_commitment` | Y | Y | 0 | 0 | 0 | 0 | 0 |
| `date_processed` | Y | Y | 0 | 0 | 0 | 0 | 0 |
| `deductible` | Y | Y | 0 | 0 | 0 | 0 | 0 |
| `deductible_met` | Y | Y | 0 | 0 | 0 | 0 | 0 |
| `deductible_remaining` | Y | Y | 0 | 0 | 0 | 0 | 0 |
| `departure_datetime` | Y | Y | 0 | 0 | 0 | 0 | 0 |
| `desired_loc` | Y | Y | 0 | 0 | 0 | 0 | 0 |
| `did_pt_admit` | Y | Y | 0 | 0 | 0 | 0 | 0 |
| `discussed_treatment_plan` | Y | Y | 0 | 0 | 0 | 0 | 0 |
| `facebook_click_id` | Y | Y | 0 | 0 | 0 | 0 | 0 |
| `facility_buckets` | Y | Y | 0 | 0 | 0 | 0 | 0 |
| `financial_notes` | Y | Y | 0 | 0 | 0 | 0 | 0 |
| `first_name_last_initial` | Y | Y | 0 | 0 | 0 | 0 | 0 |
| `flight_cost` | Y | Y | 0 | 0 | 0 | 0 | 0 |
| `flight_number` | Y | Y | 0 | 0 | 0 | 0 | 0 |
| `flight_route` | Y | Y | 0 | 0 | 0 | 0 | 0 |
| `funds_collected` | Y | Y | 0 | 0 | 0 | 0 | 0 |
| `gbraid` | Y | Y | 0 | 0 | 0 | 0 | 0 |
| `guest_phone` | Y | Y | 0 | 0 | 0 | 0 | 0 |
| `hfa_discussed_for_travel` | Y | Y | 0 | 0 | 0 | 0 | 0 |
| `hotlist_note` | Y | Y | 0 | 0 | 0 | 0 | 0 |
| `how_pt_remaining_insured` | Y | Y | 0 | 0 | 0 | 0 | 0 |
| `is_refer_out` | Y | Y | 0 | 0 | 0 | 0 | 1 |
| `landing_url_ctm` | Y | Y | 0 | 0 | 0 | 0 | 0 |
| `last_missed_call_datetime` | Y | Y | 0 | 0 | 0 | 0 | 0 |
| `lead_record_type` | Y | Y | 0 | 0 | 0 | 0 | 0 |
| `marketing_phone` | Y | Y | 0 | 0 | 0 | 0 | 0 |
| `medical_issues` | Y | Y | 0 | 0 | 0 | 0 | 0 |
| `meta_chat_url` | Y | Y | 0 | 0 | 0 | 0 | 0 |
| `needs_fmla_cobra` | Y | Y | 0 | 0 | 0 | 0 | 0 |
| `oop_met` | Y | Y | 0 | 0 | 0 | 0 | 0 |
| `oop_remaining` | Y | Y | 0 | 0 | 0 | 0 | 0 |
| `out_of_pocket_max` | Y | Y | 0 | 0 | 0 | 0 | 0 |
| `patient_age` | Y | Y | 0 | 0 | 0 | 0 | 0 |
| `prior_treatment` | Y | Y | 0 | 0 | 0 | 0 | 0 |
| `processed_by_user_id` | Y | Y | 0 | 0 | 0 | 0 | 0 |
| `projected_discharge_plan` | Y | Y | 0 | 0 | 0 | 0 | 0 |
| `projected_loc` | Y | Y | 0 | 0 | 0 | 0 | 0 |
| `promissory_note` | Y | Y | 0 | 0 | 0 | 0 | 0 |
| `psych_issues` | Y | Y | 0 | 0 | 0 | 0 | 0 |
| `reason_for_refer_out` | Y | Y | 0 | 0 | 0 | 0 | 1 |
| `refer_out_insurance_type` | Y | Y | 0 | 0 | 0 | 0 | 0 |
| `refer_out_note` | Y | Y | 0 | 0 | 0 | 0 | 1 |
| `referral_source` | Y | Y | 0 | 0 | 0 | 0 | 1 |
| `referred_to` | Y | Y | 0 | 0 | 0 | 0 | 0 |
| `rx_bin` | Y | Y | 0 | 0 | 0 | 0 | 0 |
| `rx_group` | Y | Y | 0 | 0 | 0 | 0 | 0 |
| `rx_pcn` | Y | Y | 0 | 0 | 0 | 0 | 0 |
| `sa_or_mh` | Y | Y | 0 | 0 | 0 | 0 | 0 |
| `sec_plan_type` | Y | Y | 0 | 0 | 0 | 0 | 0 |
| `sec_provider_phone` | Y | Y | 0 | 0 | 0 | 0 | 0 |
| `sec_subscriber_dob` | Y | Y | 0 | 0 | 0 | 0 | 0 |
| `sec_subscriber_employer` | Y | Y | 0 | 0 | 0 | 0 | 0 |
| `sec_subscriber_name` | Y | Y | 0 | 0 | 0 | 0 | 0 |
| `sec_subscriber_relationship` | Y | Y | 0 | 0 | 0 | 0 | 0 |
| `special_notes` | Y | Y | 0 | 0 | 0 | 0 | 0 |
| `substance_usage` | Y | Y | 0 | 0 | 0 | 0 | 0 |
| `total_amount_collected` | Y | Y | 0 | 0 | 0 | 0 | 0 |
| `transferred_to` | Y | Y | 0 | 0 | 0 | 0 | 0 |
| `travel_admit_alert` | Y | Y | 0 | 0 | 0 | 0 | 0 |
| `travel_close_date` | Y | Y | 0 | 0 | 0 | 0 | 0 |
| `travel_cost` | Y | Y | 0 | 0 | 0 | 0 | 0 |
| `travel_description` | Y | Y | 0 | 0 | 0 | 0 | 0 |
| `travel_notes` | Y | Y | 0 | 0 | 0 | 0 | 0 |
| `travel_type` | Y | Y | 0 | 0 | 0 | 0 | 0 |
| `type_of_payment` | Y | Y | 0 | 0 | 0 | 0 | 0 |
| `verify_tx_link` | Y | Y | 0 | 0 | 0 | 0 | 0 |
| `vob_priority` | Y | Y | 0 | 0 | 0 | 0 | 0 |
| `vob_pulled_by_user_id` | Y | Y | 0 | 0 | 0 | 0 | 0 |
| `vob_pulled_date` | Y | Y | 0 | 0 | 0 | 0 | 0 |
| `vob_working` | Y | Y | 0 | 0 | 0 | 0 | 0 |
| `wbraid` | Y | Y | 0 | 0 | 0 | 0 | 0 |
| `website_booked_on` | Y | Y | 0 | 0 | 0 | 0 | 0 |
| `willing_to_travel` | Y | Y | 0 | 0 | 0 | 0 | 0 |

## minor_use (13 cols)

| Column | In LeadUpdate | In LeadDetail | svc | llm | worker | orm | crm |
|---|:-:|:-:|:-:|:-:|:-:|:-:|:-:|
| `ad_group_name` | - | Y | 0 | 0 | 0 | 1 | 3 |
| `closer_user_id` | Y | Y | 0 | 0 | 0 | 1 | 1 |
| `follow_up_notes` | Y | Y | 0 | 0 | 0 | 1 | 1 |
| `insurance_picklist` | Y | Y | 2 | 0 | 0 | 0 | 1 |
| `patient_dob` | Y | Y | 1 | 0 | 0 | 0 | 1 |
| `patient_gender` | Y | Y | 1 | 0 | 0 | 0 | 1 |
| `primary_subscriber` | Y | Y | 1 | 0 | 0 | 0 | 1 |
| `projected_admit_datetime` | Y | Y | 2 | 0 | 0 | 0 | 0 |
| `sec_group_number` | Y | Y | 1 | 0 | 0 | 0 | 1 |
| `sec_insurance_provider` | Y | Y | 2 | 0 | 0 | 0 | 1 |
| `sec_member_id` | Y | Y | 1 | 0 | 0 | 0 | 1 |
| `subscriber_dob` | Y | Y | 1 | 0 | 0 | 0 | 1 |
| `subscriber_employer` | Y | Y | 1 | 0 | 0 | 0 | 1 |

## active_code (2 cols)

| Column | In LeadUpdate | In LeadDetail | svc | llm | worker | orm | crm |
|---|:-:|:-:|:-:|:-:|:-:|:-:|:-:|
| `form_name` | Y | Y | 2 | 0 | 1 | 0 | 0 |
| `patient_name` | Y | Y | 4 | 0 | 1 | 0 | 15 |
