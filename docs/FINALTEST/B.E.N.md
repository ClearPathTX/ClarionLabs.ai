# B.E.N. (Benefits Eligibility Navigator) - Comprehensive Test Plan

> **Purpose:** Verify every function, endpoint, feature, and edge case in the B.E.N. system works 100%.
> **Last Updated:** 2026-02-11
> **Total Tests:** 400+

---

## Table of Contents

1. [Patient CRUD Tests](#1-patient-crud-tests)
2. [Insurance Policy CRUD Tests](#2-insurance-policy-crud-tests)
3. [Eligibility Check Tests](#3-eligibility-check-tests)
4. [Stedi API Integration Tests](#4-stedi-api-integration-tests)
5. [Response Parsing Tests](#5-response-parsing-tests)
6. [Benefit Extraction Tests](#6-benefit-extraction-tests)
7. [CRM Sync Tests](#7-crm-sync-tests)
8. [Batch Eligibility Tests](#8-batch-eligibility-tests)
9. [Insurance Discovery Tests](#9-insurance-discovery-tests)
10. [Code Reference Tests](#10-code-reference-tests)
11. [Cache & Refresh Tests](#11-cache--refresh-tests)
12. [Payer Search Tests](#12-payer-search-tests)
13. [Smart Payer Service Tests](#13-smart-payer-service-tests)
14. [Analytics Dashboard Tests](#14-analytics-dashboard-tests)
15. [Filter Options Tests](#15-filter-options-tests)
16. [Team & Assignment Tests](#16-team--assignment-tests)
17. [Notes (CRUD) Tests](#17-notes-crud-tests)
18. [Export JSON Tests](#18-export-json-tests)
19. [Export CSV Tests](#19-export-csv-tests)
20. [Export PDF Tests](#20-export-pdf-tests)
21. [Widget Verification Tests](#21-widget-verification-tests)
22. [Backfill Plan Types Tests](#22-backfill-plan-types-tests)
23. [Celery Worker Tests](#23-celery-worker-tests)
24. [Schema Validation Tests](#24-schema-validation-tests)
25. [Multi-Tenancy & Authorization Tests](#25-multi-tenancy--authorization-tests)
26. [Helper Function Tests](#26-helper-function-tests)
27. [End-to-End Workflow Tests](#27-end-to-end-workflow-tests)

---

## 1. Patient CRUD Tests

**File:** `app/routes/ben/patients.py`
**Prefix:** `POST/GET/PATCH/DELETE /ben/patients`

### CREATE (POST /ben/patients)

| # | Test Name | Description | Expected Result |
|---|-----------|-------------|-----------------|
| 1.1 | Create patient - valid data | POST with first_name, last_name, date_of_birth | 201 Created, returns PatientResponse with UUID |
| 1.2 | Create patient - all fields | POST with all optional fields (gender, ssn_last_four, phone, email, address, city, state, zip_code, lead_id) | 201, all fields populated |
| 1.3 | Create patient - missing first_name | POST without first_name | 422 Validation Error |
| 1.4 | Create patient - missing last_name | POST without last_name | 422 Validation Error |
| 1.5 | Create patient - missing date_of_birth | POST without date_of_birth | 422 Validation Error |
| 1.6 | Create patient - invalid gender | POST with gender="X" | 422 - "Gender must be 'M', 'F', or 'U'" |
| 1.7 | Create patient - valid genders | POST with gender M, F, U separately | 201 for each, gender stored uppercase |
| 1.8 | Create patient - gender lowercase normalization | POST with gender="m" | 201, gender stored as "M" |
| 1.9 | Create patient - invalid state code | POST with state="California" | 422 - "State must be a two-letter code" |
| 1.10 | Create patient - state uppercase normalization | POST with state="tx" | 201, state stored as "TX" |
| 1.11 | Create patient - ssn_last_four too short | POST with ssn_last_four="123" | 422 - min_length=4 |
| 1.12 | Create patient - ssn_last_four too long | POST with ssn_last_four="12345" | 422 - max_length=4 |
| 1.13 | Create patient - first_name empty string | POST with first_name="" | 422 - min_length=1 |
| 1.14 | Create patient - first_name max length | POST with first_name exceeding 100 chars | 422 - max_length=100 |
| 1.15 | Create patient - future date_of_birth | POST with date_of_birth=2030-01-01 | Should succeed (no validator for future dates) |
| 1.16 | Create patient - org_id auto-assigned | POST as authenticated user | Patient.organization_id matches ctx.org_id |
| 1.17 | Create patient - with lead_id | POST with lead_id="some-crm-id" | 201, lead_id set on patient |

### READ (GET /ben/patients)

| # | Test Name | Description | Expected Result |
|---|-----------|-------------|-----------------|
| 1.18 | List patients - default | GET /patients with no params | Returns list, ordered by last_name, first_name |
| 1.19 | List patients - search by first name | GET /patients?search=John | Returns patients with first_name matching "John" |
| 1.20 | List patients - search by last name | GET /patients?search=Smith | Returns patients with last_name matching "Smith" |
| 1.21 | List patients - search case insensitive | GET /patients?search=john | Returns same as "John" (ilike) |
| 1.22 | List patients - search partial match | GET /patients?search=Smi | Returns "Smith", "Smithson", etc. |
| 1.23 | List patients - limit param | GET /patients?limit=5 | Returns max 5 patients |
| 1.24 | List patients - offset param | GET /patients?offset=10 | Skips first 10 patients |
| 1.25 | List patients - limit bounds | GET /patients?limit=0 | 422 - ge=1 |
| 1.26 | List patients - limit max | GET /patients?limit=101 | 422 - le=100 |
| 1.27 | List patients - org scoped | GET as org A user | Only returns org A patients |
| 1.28 | Get patient by ID | GET /patients/{valid_id} | Returns PatientWithPolicies |
| 1.29 | Get patient - not found | GET /patients/{invalid_id} | 404 "Patient {id} not found" |
| 1.30 | Get patient - includes policies | GET /patients/{id} for patient with 2 policies | Returns patient + 2 policies in response |
| 1.31 | Get patient - wrong org | GET /patients/{id} where patient belongs to different org | 404 |

### UPDATE (PATCH /ben/patients/{id})

| # | Test Name | Description | Expected Result |
|---|-----------|-------------|-----------------|
| 1.32 | Update patient - single field | PATCH with {first_name: "Jane"} | 200, first_name updated, other fields unchanged |
| 1.33 | Update patient - multiple fields | PATCH with {phone, email, city} | 200, all three updated |
| 1.34 | Update patient - not found | PATCH /patients/{invalid_id} | 404 |
| 1.35 | Update patient - wrong org | PATCH patient from different org | 404 |
| 1.36 | Update patient - updated_at changes | PATCH any field | updated_at is newer than created_at |

### DELETE (DELETE /ben/patients/{id})

| # | Test Name | Description | Expected Result |
|---|-----------|-------------|-----------------|
| 1.37 | Delete patient | DELETE /patients/{valid_id} | 204 No Content |
| 1.38 | Delete patient - not found | DELETE /patients/{invalid_id} | 404 |
| 1.39 | Delete patient - cascades | DELETE patient with policies | Patient and policies deleted |
| 1.40 | Delete patient - wrong org | DELETE patient from different org | 404 |

---

## 2. Insurance Policy CRUD Tests

**File:** `app/routes/ben/patients.py`
**Prefix:** `POST/GET/PATCH/DELETE /ben/policies`

### CREATE (POST /ben/policies)

| # | Test Name | Description | Expected Result |
|---|-----------|-------------|-----------------|
| 2.1 | Create policy - valid data | POST with patient_id, payer_name, member_id | 201 Created |
| 2.2 | Create policy - all fields | POST with all fields (payer_id, group_number, plan_name, plan_type, subscriber fields, dates, is_primary) | 201, all fields populated |
| 2.3 | Create policy - missing patient_id | POST without patient_id | 422 |
| 2.4 | Create policy - missing payer_name | POST without payer_name | 422 |
| 2.5 | Create policy - missing member_id | POST without member_id | 422 |
| 2.6 | Create policy - patient not found | POST with invalid patient_id | 404 "Patient {id} not found" |
| 2.7 | Create policy - patient wrong org | POST with patient_id from different org | 404 |
| 2.8 | Create policy - subscriber relationship defaults | POST without subscriber_relationship | Defaults to "self" |
| 2.9 | Create policy - subscriber dependent | POST with subscriber_relationship="child", subscriber_first_name, subscriber_last_name, subscriber_dob | 201, all subscriber fields saved |
| 2.10 | Create policy - is_primary defaults true | POST without is_primary | Defaults to True |
| 2.11 | Create policy - secondary policy | POST with is_primary=false | 201, is_primary=false |
| 2.12 | Create policy - with dates | POST with policy_start_date, policy_end_date | 201, dates saved correctly |

### READ (GET /ben/policies/{id})

| # | Test Name | Description | Expected Result |
|---|-----------|-------------|-----------------|
| 2.13 | Get policy - valid | GET /policies/{valid_id} | Returns InsurancePolicyResponse |
| 2.14 | Get policy - not found | GET /policies/{invalid_id} | 404 |
| 2.15 | Get policy - org scoped via patient join | GET policy where patient is in different org | 404 |

### UPDATE (PATCH /ben/policies/{id})

| # | Test Name | Description | Expected Result |
|---|-----------|-------------|-----------------|
| 2.16 | Update policy - single field | PATCH with {member_id: "NEW123"} | 200, member_id updated |
| 2.17 | Update policy - multiple fields | PATCH with {payer_name, group_number, plan_type} | 200, all updated |
| 2.18 | Update policy - not found | PATCH /policies/{invalid_id} | 404 |
| 2.19 | Update policy - wrong org | PATCH policy from different org | 404 |
| 2.20 | Update policy - updated_at changes | PATCH any field | updated_at is newer |

### DELETE (DELETE /ben/policies/{id})

| # | Test Name | Description | Expected Result |
|---|-----------|-------------|-----------------|
| 2.21 | Delete policy | DELETE /policies/{valid_id} | 204 No Content |
| 2.22 | Delete policy - not found | DELETE /policies/{invalid_id} | 404 |
| 2.23 | Delete policy - wrong org | DELETE policy from different org | 404 |

---

## 3. Eligibility Check Tests

**File:** `app/routes/ben/eligibility.py`
**Prefix:** `POST /ben/eligibility/check`, `GET /ben/eligibility/checks`

### POST /eligibility/check - Core Flow

| # | Test Name | Description | Expected Result |
|---|-----------|-------------|-----------------|
| 3.1 | Check eligibility - happy path | POST with valid patient_id, policy_id | 200, returns EligibilityCheckResponse with status="success" |
| 3.2 | Check eligibility - patient not found | POST with invalid patient_id | 404 "Patient {id} not found" |
| 3.3 | Check eligibility - policy not found | POST with invalid policy_id | 404 "Policy {id} not found" |
| 3.4 | Check eligibility - policy mismatch | POST with policy belonging to different patient | 400 "Policy does not belong to this patient" |
| 3.5 | Check eligibility - patient wrong org | POST with patient from different org | 404 |
| 3.6 | Check eligibility - policy wrong org | POST with policy from different org | 404 |
| 3.7 | Check eligibility - default STCs | POST without service_type_codes | Defaults to ["30", "MH"] |
| 3.8 | Check eligibility - custom STCs | POST with service_type_codes=["AI","AJ","AK"] | Uses provided STCs |
| 3.9 | Check eligibility - empty STCs fallback | POST with service_type_codes=[] | Defaults to ["30"] per validator |
| 3.10 | Check eligibility - user facility NPI used | POST as user with facility_npi configured | provider_npi_used = user's facility_npi |
| 3.11 | Check eligibility - user facility name used | POST as user with facility_name configured | provider_name_used = user's facility_name |
| 3.12 | Check eligibility - user facility taxonomy used | POST as user with facility_taxonomy | provider_taxonomy_used = user's taxonomy |
| 3.13 | Check eligibility - user's facility_service_codes | POST without explicit STCs, user has facility_service_codes | Uses user's facility_service_codes |
| 3.14 | Check eligibility - explicit STCs override user codes | POST with explicit STCs + user has facility_service_codes | Explicit STCs used, not user's |
| 3.15 | Check eligibility - creates pending record first | Check DB after POST but before Stedi call | BenEligibilityCheck exists with status="pending" |
| 3.16 | Check eligibility - sets organization_id | POST as org A user | Check has organization_id = org A |
| 3.17 | Check eligibility - with date_of_service | POST with date_of_service=2026-03-01 | date_of_service stored on check |
| 3.18 | Check eligibility - subscriber dependent flow | POST with policy where subscriber_relationship="child" | Stedi call includes dependent info |

### POST /eligibility/check - Response Parsing & Storage

| # | Test Name | Description | Expected Result |
|---|-----------|-------------|-----------------|
| 3.19 | Stores request_payload | After successful check | request_payload JSONB is not null |
| 3.20 | Stores response_payload | After successful check | response_payload JSONB is not null |
| 3.21 | Sets response_received_at | After successful check | response_received_at is ~now |
| 3.22 | Sets stedi_eligibility_search_id | After successful check | ID from Stedi is stored |
| 3.23 | Sets stedi_trace_id | After successful check | Trace ID stored |
| 3.24 | Parses is_active correctly - active | Response indicates active coverage | is_active=True |
| 3.25 | Parses is_active correctly - inactive | Response indicates inactive | is_active=False |
| 3.26 | Parses coverage_status | Response planStatus | coverage_status populated |
| 3.27 | Parses plan_name | Response planName | plan_name populated |
| 3.28 | Parses plan_type | Response insuranceTypeCode -> HMO/PPO/etc | plan_type populated |
| 3.29 | Parses plan_begin_date | Response plan date | plan_begin_date is date |
| 3.30 | Parses plan_end_date | Response plan date | plan_end_date is date |
| 3.31 | Parses subscriber_name | Response subscriber | subscriber_name populated |
| 3.32 | Parses subscriber_member_id | Response subscriber | subscriber_member_id populated |
| 3.33 | Parses subscriber_group_number | Response subscriber | subscriber_group_number populated |
| 3.34 | Parses subscriber_address | Response subscriber address | subscriber_address JSONB populated |
| 3.35 | Parses dependent info | Response with dependent | dependent_name, dependent_relationship populated |
| 3.36 | Parses payer_name_from_response | Response payer info | payer_name_from_response populated |
| 3.37 | Parses payer_contact_info | Response payer contacts | payer_contact_info JSONB populated |

### POST /eligibility/check - Deductibles

| # | Test Name | Description | Expected Result |
|---|-----------|-------------|-----------------|
| 3.38 | Parses ind_deductible_total | Response has IND deductible | ind_deductible_total is float |
| 3.39 | Parses ind_deductible_met | Response has deductible used | ind_deductible_met is float |
| 3.40 | Parses ind_deductible_remaining | Response has remaining | ind_deductible_remaining is float |
| 3.41 | Parses fam_deductible_total/met/remaining | Family deductible in response | All three fields populated |
| 3.42 | Parses OON deductibles | Out-of-network deductible data | ind_deductible_oon_total/met/remaining populated |
| 3.43 | Parses family OON deductibles | Family OON deductible data | fam_deductible_oon_total/met/remaining populated |

### POST /eligibility/check - OOP

| # | Test Name | Description | Expected Result |
|---|-----------|-------------|-----------------|
| 3.44 | Parses ind_oop_max/met/remaining | Individual OOP in response | All three fields populated |
| 3.45 | Parses fam_oop_max/met/remaining | Family OOP in response | All three fields populated |
| 3.46 | Parses OON ind OOP | OON individual OOP data | ind_oop_oon_max/met/remaining populated |
| 3.47 | Parses OON fam OOP | OON family OOP data | fam_oop_oon_max/met/remaining populated |

### POST /eligibility/check - Copay & Coinsurance

| # | Test Name | Description | Expected Result |
|---|-----------|-------------|-----------------|
| 3.48 | Parses copay_amount | General copay in response | copay_amount is float |
| 3.49 | Parses coinsurance_percent | Coinsurance in response | coinsurance_percent is int |
| 3.50 | Parses OON copay/coinsurance | OON copay data | copay_oon_amount, coinsurance_oon_percent populated |

### POST /eligibility/check - Mental Health Benefits

| # | Test Name | Description | Expected Result |
|---|-----------|-------------|-----------------|
| 3.51 | Parses mh_copay | MH copay in response | mh_copay is float |
| 3.52 | Parses mh_coinsurance_percent | MH coinsurance | mh_coinsurance_percent is int |
| 3.53 | Parses mh_inpatient_days (allowed/used/remaining) | MH inpatient data | All three fields populated |
| 3.54 | Parses mh_outpatient_visits (allowed/used/remaining) | MH outpatient data | All three fields populated |
| 3.55 | Parses OON MH fields | OON MH benefits | mh_copay_oon, mh_coinsurance_oon_percent, OON day/visit limits populated |

### POST /eligibility/check - Substance Abuse Benefits

| # | Test Name | Description | Expected Result |
|---|-----------|-------------|-----------------|
| 3.56 | Parses sa_copay | SA copay in response | sa_copay is float |
| 3.57 | Parses sa_coinsurance_percent | SA coinsurance | sa_coinsurance_percent is int |
| 3.58 | Parses sa_inpatient_days (allowed/used/remaining) | SA inpatient data | All three fields populated |
| 3.59 | Parses sa_detox_days (allowed/used/remaining) | SA detox data | All three fields populated |
| 3.60 | Parses OON SA fields | OON SA benefits | sa_copay_oon, sa_coinsurance_oon_percent, OON limits populated |

### POST /eligibility/check - Hospital/Facility

| # | Test Name | Description | Expected Result |
|---|-----------|-------------|-----------------|
| 3.61 | Parses hospital_inpatient_copay/coinsurance | Hospital inpatient data | Both fields populated |
| 3.62 | Parses hospital_outpatient_copay/coinsurance | Hospital outpatient data | Both fields populated |
| 3.63 | Parses urgent_care_copay | Urgent care data | urgent_care_copay populated |
| 3.64 | Parses er_copay | ER data | er_copay populated |

### POST /eligibility/check - Pharmacy

| # | Test Name | Description | Expected Result |
|---|-----------|-------------|-----------------|
| 3.65 | Parses pharmacy_deductible/remaining | Pharmacy deductible data | Both fields populated |
| 3.66 | Parses rx_generic_copay | Generic Rx copay | rx_generic_copay is float |
| 3.67 | Parses rx_brand_copay | Brand Rx copay | rx_brand_copay is float |
| 3.68 | Parses rx_specialty_copay | Specialty Rx copay | rx_specialty_copay is float |
| 3.69 | Parses rx_mail_order_copay | Mail order copay | rx_mail_order_copay is float |
| 3.70 | Parses pbm_name/phone/member_id | PBM info | All three fields populated |
| 3.71 | Parses drug_formulary_number | Formulary number | drug_formulary_number populated |

### POST /eligibility/check - Carve-outs

| # | Test Name | Description | Expected Result |
|---|-----------|-------------|-----------------|
| 3.72 | Parses mh_carveout_name/phone/member_id | MH carve-out entity | All three fields populated |
| 3.73 | Parses sa_carveout_name/phone/member_id | SA carve-out entity | All three fields populated |

### POST /eligibility/check - Lifetime/Annual Limits

| # | Test Name | Description | Expected Result |
|---|-----------|-------------|-----------------|
| 3.74 | Parses lifetime_max/remaining | Lifetime limit data | Both fields populated |
| 3.75 | Parses annual_benefit_max/remaining | Annual limit data | Both fields populated |

### POST /eligibility/check - Residential/PHP/IOP

| # | Test Name | Description | Expected Result |
|---|-----------|-------------|-----------------|
| 3.76 | Parses residential days (allowed/used/remaining) | Residential data | All three fields populated |
| 3.77 | Parses residential_copay/coinsurance | Residential cost sharing | Both fields populated |
| 3.78 | Parses php_days_allowed/remaining/copay | PHP data | All three fields populated |
| 3.79 | Parses iop_days_allowed/remaining/copay | IOP data | All three fields populated |

### POST /eligibility/check - Medicare/Medicaid

| # | Test Name | Description | Expected Result |
|---|-----------|-------------|-----------------|
| 3.80 | Parses medicare_part | Medicare part from response | medicare_part populated (A, B, D) |
| 3.81 | Parses medicare_mbi | Medicare Beneficiary ID | medicare_mbi populated |
| 3.82 | Parses medicaid_recipient_id | Medicaid ID | medicaid_recipient_id populated |
| 3.83 | Parses is_medicare flag | Medicare plan detected | is_medicare=True |
| 3.84 | Parses is_medicaid flag | Medicaid plan detected | is_medicaid=True |
| 3.85 | Parses is_managed_care flag | Managed care plan | is_managed_care=True |

### POST /eligibility/check - COB & Authorization

| # | Test Name | Description | Expected Result |
|---|-----------|-------------|-----------------|
| 3.86 | Parses cob_indicator | COB info in response | cob_indicator populated |
| 3.87 | Parses other_insurance_info | Other insurance info | other_insurance_info JSONB populated |
| 3.88 | Parses prior_auth_required | Prior auth required flag | prior_auth_required=True |
| 3.89 | Parses prior_auth_phone | Prior auth phone number | prior_auth_phone populated |
| 3.90 | Parses referral_required | Referral required flag | referral_required=True |
| 3.91 | Parses payer_notes | Payer notes/messages | payer_notes populated |

### POST /eligibility/check - Benefits Storage

| # | Test Name | Description | Expected Result |
|---|-----------|-------------|-----------------|
| 3.92 | Stores normalized benefits | Response with multiple benefits | BenBenefit records created with check_id |
| 3.93 | Benefits have correct org_id | After check | All BenBenefit rows have org_id |
| 3.94 | Benefit fields mapped correctly | Check stored benefits | code, name, service_type_codes, coverage_level, amounts mapped |
| 3.95 | Benefit entity info stored | Benefit with related entity | entity_name, entity_phone, entity_npi stored |

### POST /eligibility/check - History & Summary

| # | Test Name | Description | Expected Result |
|---|-----------|-------------|-----------------|
| 3.96 | Creates history entry | After successful check | BenCheckHistory with action="created" |
| 3.97 | History has org_id | After check | History entry has organization_id |
| 3.98 | summary_json stored | After check | summary_json JSONB field populated |

### POST /eligibility/check - Error Handling

| # | Test Name | Description | Expected Result |
|---|-----------|-------------|-----------------|
| 3.99 | Stedi API error | Stedi returns error | Check status="error", error_message stored, HTTP 500 |
| 3.100 | Stedi timeout | Stedi connection timeout | Check status="error", error_message contains timeout info |
| 3.101 | Error message truncated | Error message > 500 chars | error_message truncated to 500 chars |
| 3.102 | response_received_at set on error | Stedi returns error | response_received_at still set |

### GET /eligibility/checks - List

| # | Test Name | Description | Expected Result |
|---|-----------|-------------|-----------------|
| 3.103 | List checks - default | GET /eligibility/checks | Returns paginated list, ordered by created_at desc |
| 3.104 | List checks - filter by patient_id | GET ?patient_id={id} | Only checks for that patient |
| 3.105 | List checks - filter by status | GET ?status=success | Only success checks |
| 3.106 | List checks - filter by coverage_status active | GET ?coverage_status=active | Only is_active=True checks |
| 3.107 | List checks - filter by coverage_status inactive | GET ?coverage_status=inactive | Only is_active=False checks |
| 3.108 | List checks - filter by payer_name | GET ?payer_name=Aetna | Partial match on policy.payer_name |
| 3.109 | List checks - filter by facility_name | GET ?facility_name=Maple | Partial match on provider_name_used |
| 3.110 | List checks - filter by plan_type | GET ?plan_type=PPO | Exact match on plan_type |
| 3.111 | List checks - filter by verified_by | GET ?verified_by={user_id} | Only checks by that user |
| 3.112 | List checks - filter by date_from | GET ?date_from=2026-01-01 | Only checks on/after date |
| 3.113 | List checks - filter by date_to | GET ?date_to=2026-01-31 | Only checks on/before date |
| 3.114 | List checks - filter by date range | GET ?date_from=2026-01-01&date_to=2026-01-31 | Only checks in range |
| 3.115 | List checks - pagination page 1 | GET ?page=1&page_size=5 | Returns first 5 results |
| 3.116 | List checks - pagination page 2 | GET ?page=2&page_size=5 | Returns next 5 results |
| 3.117 | List checks - page_size max | GET ?page_size=101 | 422 - le=100 |
| 3.118 | List checks - total count | GET with filters | total reflects filtered count |
| 3.119 | List checks - org scoped | GET as org A user | Only org A checks |
| 3.120 | List checks - includes patient_name | Check list item | patient_name="Last, First" |
| 3.121 | List checks - includes payer_name | Check list item | payer_name from policy |
| 3.122 | List checks - includes verified_by_name | Check list item | User's full_name or email |

### GET /eligibility/checks/{id} - Detail

| # | Test Name | Description | Expected Result |
|---|-----------|-------------|-----------------|
| 3.123 | Get check - valid | GET /eligibility/checks/{id} | Returns full EligibilityCheckResponse |
| 3.124 | Get check - not found | GET /eligibility/checks/{invalid_id} | 404 |
| 3.125 | Get check - wrong org | GET check from different org | 404 |
| 3.126 | Get check - creates view history | GET /eligibility/checks/{id} | BenCheckHistory with action="viewed" created |
| 3.127 | Get check - includes benefits | GET check with benefits | benefits list populated |
| 3.128 | Get check - includes summary | GET successful check | summary object populated |

### GET /eligibility/checks/{id}/history

| # | Test Name | Description | Expected Result |
|---|-----------|-------------|-----------------|
| 3.129 | Get history - valid | GET /eligibility/checks/{id}/history | Returns list of CheckHistoryItem |
| 3.130 | Get history - check not found | GET /eligibility/checks/{invalid_id}/history | 404 |
| 3.131 | Get history - ordered by date desc | GET history | Most recent action first |
| 3.132 | Get history - includes created action | GET history after check | Has action="created" entry |
| 3.133 | Get history - includes viewed action | GET history after viewing | Has action="viewed" entry |

---

## 4. Stedi API Integration Tests

**File:** `app/services/stedi_service.py`

| # | Test Name | Description | Expected Result |
|---|-----------|-------------|-----------------|
| 4.1 | check_eligibility - builds correct request payload | Call with all params | Request has provider, subscriber, encounter sections |
| 4.2 | check_eligibility - provider NPI used | Call with provider_npi | Provider section has correct NPI |
| 4.3 | check_eligibility - default NPI fallback | Call without provider_npi | Uses DEFAULT_FACILITY_NPI from env |
| 4.4 | check_eligibility - provider taxonomy | Call with taxonomy | Provider taxonomy included in request |
| 4.5 | check_eligibility - subscriber section | Call with patient info | Subscriber has memberId, firstName, lastName, dateOfBirth |
| 4.6 | check_eligibility - dateOfBirth format | Call with DOB | Date formatted as YYYYMMDD |
| 4.7 | check_eligibility - gender mapping | Call with gender M/F/U | Gender mapped correctly to Stedi format |
| 4.8 | check_eligibility - dependent section | Call with subscriber_relationship != "self" | Dependent section populated, subscriber = parent |
| 4.9 | check_eligibility - no dependent for self | Call with subscriber_relationship="self" | No dependent section |
| 4.10 | check_eligibility - encounter section | Call with service_type_codes | Encounter has serviceTypeCodes |
| 4.11 | check_eligibility - date_of_service in encounter | Call with date_of_service | Encounter has beginningDateOfService |
| 4.12 | check_eligibility - diagnosis codes | Call with diagnosis_codes | Request includes diagnosis codes |
| 4.13 | check_eligibility - procedure codes | Call with procedure_codes | Request includes procedure codes |
| 4.14 | check_eligibility - retry on 5xx | Mock Stedi returning 500 then 200 | Retries with exponential backoff, succeeds |
| 4.15 | check_eligibility - max retries | Mock Stedi returning 500 x3 | Fails after 3 retries |
| 4.16 | check_eligibility - control number unique | Multiple calls | Each has unique controlNumber |
| 4.17 | check_eligibility - returns tuple (request, response) | Call | Returns (request_payload, response_payload) |

---

## 5. Response Parsing Tests

**File:** `app/services/stedi_service.py` - `parse_response()`

| # | Test Name | Description | Expected Result |
|---|-----------|-------------|-----------------|
| 5.1 | parse_response - active plan status | planStatus with statusCode "1" | is_active=True, status="success" |
| 5.2 | parse_response - inactive plan status | planStatus with statusCode "6" | is_active=False |
| 5.3 | parse_response - plan name extraction | planStatus with planDescription | plan_name populated |
| 5.4 | parse_response - insurance type code HM | insuranceTypeCode="HM" | plan_type="HMO" |
| 5.5 | parse_response - insurance type code PP | insuranceTypeCode="PP" | plan_type="PPO" |
| 5.6 | parse_response - insurance type code EP | insuranceTypeCode="EP" | plan_type="EPO" |
| 5.7 | parse_response - insurance type code PS | insuranceTypeCode="PS" | plan_type="POS" |
| 5.8 | parse_response - insurance type code MC | insuranceTypeCode="MC" | plan_type="Medicaid", is_medicaid=True |
| 5.9 | parse_response - insurance type code MA | insuranceTypeCode="MA" | plan_type="Medicare Part A", is_medicare=True |
| 5.10 | parse_response - subscriber info extraction | Response with subscriber data | subscriber_name, subscriber_member_id, subscriber_group_number |
| 5.11 | parse_response - subscriber address parsing | Response with subscriber address | subscriber_address JSONB with line1, city, state, zip |
| 5.12 | parse_response - dependent info | Response with dependent | dependent_name, dependent_relationship, dependent_dob |
| 5.13 | parse_response - payer info | Response with payer | payer_name_from_response, payer_id_from_response |
| 5.14 | parse_response - payer contact info | Response with payer contacts | payer_contact_info has phone, url, etc. |
| 5.15 | parse_response - plan dates | Response with plan dates | plan_begin_date, plan_end_date as date objects |
| 5.16 | parse_response - deductible extraction | benefitsInformation with deductible codes | ind/fam deductible total/met/remaining |
| 5.17 | parse_response - OOP extraction | benefitsInformation with OOP codes | ind/fam oop max/met/remaining |
| 5.18 | parse_response - copay extraction | benefitsInformation with copay | copay_amount extracted |
| 5.19 | parse_response - coinsurance extraction | benefitsInformation with coinsurance | coinsurance_percent extracted |
| 5.20 | parse_response - MH benefits | MH-specific benefit info | mh_copay, mh_coinsurance_percent, day/visit limits |
| 5.21 | parse_response - SA benefits | SA-specific benefit info | sa_copay, sa_coinsurance_percent, day limits |
| 5.22 | parse_response - in-network vs out-of-network | inPlanNetworkIndicatorCode Y vs N | Correct IN vs OON field mapping |
| 5.23 | parse_response - carve-out detection | Entity with MH/SA management role | Carve-out name/phone/member_id extracted |
| 5.24 | parse_response - PBM detection | Entity with pharmacy benefit role | pbm_name, pbm_phone, pbm_member_id extracted |
| 5.25 | parse_response - prior auth indicator | authOrCertIndicationCode present | prior_auth_required=True, prior_auth_phone set |
| 5.26 | parse_response - empty response | Empty/null response payload | Returns safe defaults, status="error" |
| 5.27 | parse_response - Medicare MBI extraction | Medicare response with MBI | medicare_mbi populated |
| 5.28 | parse_response - residential/PHP/IOP benefits | Residential treatment benefits | residential/php/iop days and copays |

---

## 6. Benefit Extraction Tests

**File:** `app/services/stedi_service.py` - `extract_benefits()`

| # | Test Name | Description | Expected Result |
|---|-----------|-------------|-----------------|
| 6.1 | extract_benefits - returns list | Response with benefits | Returns list of benefit dicts |
| 6.2 | extract_benefits - benefit has UUID id | Each benefit | id is UUID string |
| 6.3 | extract_benefits - code mapping | benefitCode "1" | code="1", name="Active Coverage" |
| 6.4 | extract_benefits - service type codes | benefit with serviceTypeCodes | service_type_codes list stored |
| 6.5 | extract_benefits - coverage level IND | coverageLevelCode "IND" | coverage_level="Individual" |
| 6.6 | extract_benefits - coverage level FAM | coverageLevelCode "FAM" | coverage_level="Family" |
| 6.7 | extract_benefits - in-network indicator Y | inPlanNetworkIndicatorCode="Y" | is_in_network=True |
| 6.8 | extract_benefits - in-network indicator N | inPlanNetworkIndicatorCode="N" | is_in_network=False |
| 6.9 | extract_benefits - benefit_amount | benefitAmount present | benefit_amount is float |
| 6.10 | extract_benefits - benefit_percent | benefitPercent present | benefit_percent is float |
| 6.11 | extract_benefits - benefit_quantity | quantityQualifier present | benefit_quantity populated |
| 6.12 | extract_benefits - time qualifier mapping | timeQualifierCode "7" | time_qualifier="Day" |
| 6.13 | extract_benefits - time qualifier "29" | timeQualifierCode "29" | time_qualifier="Year" |
| 6.14 | extract_benefits - auth indicator | authOrCertIndicationCode | auth_or_cert_indicator populated |
| 6.15 | extract_benefits - additional info messages | additionalInformation array | additional_info list populated |
| 6.16 | extract_benefits - related entities | benefitsRelatedEntities | entity_name, entity_phone, entity_npi, etc. |
| 6.17 | extract_benefits - raw benefit stored | Each benefit | raw_benefit JSONB has original data |
| 6.18 | extract_benefits - place of service | placeOfService in benefit | place_of_service, place_of_service_code populated |
| 6.19 | extract_benefits - empty benefitsInformation | No benefits in response | Returns empty list |

---

## 7. CRM Sync Tests

**File:** `app/routes/ben/eligibility.py` (lines 408-446)

| # | Test Name | Description | Expected Result |
|---|-----------|-------------|-----------------|
| 7.1 | CRM sync - patient has lead_id | Check patient with lead_id | CRM lead updated with VOB data |
| 7.2 | CRM sync - vob_verified set | Successful check, active coverage | crm_lead.vob_verified=True |
| 7.3 | CRM sync - vob_verified false | Successful check, inactive coverage | crm_lead.vob_verified=False |
| 7.4 | CRM sync - vob_status set | After check | crm_lead.vob_status = coverage_status |
| 7.5 | CRM sync - vob_checked_at set | After check | crm_lead.vob_checked_at is ~now |
| 7.6 | CRM sync - ben_patient_id linked | After check | crm_lead.ben_patient_id = patient.id |
| 7.7 | CRM sync - ben_eligibility_check_id linked | After check | crm_lead.ben_eligibility_check_id = check_id |
| 7.8 | CRM sync - financial details | After check with deductibles | ben_deductible_remaining, ben_oop_remaining, ben_copay_amount synced |
| 7.9 | CRM sync - prior_auth synced | After check with auth requirement | ben_prior_auth_required synced |
| 7.10 | CRM sync - ben_last_sync_at | After check | ben_last_sync_at is ~now |
| 7.11 | CRM sync - lead not found | Patient has lead_id but CRM record missing | Warning logged, check still succeeds |
| 7.12 | CRM sync - failure doesn't break check | CRM sync throws exception | Check still returns success, error logged |
| 7.13 | CRM sync - patient without lead_id | Patient has no lead_id | CRM sync skipped entirely |

---

## 8. Batch Eligibility Tests

**File:** `app/routes/ben/eligibility.py` - batch endpoints

### POST /eligibility/batch

| # | Test Name | Description | Expected Result |
|---|-----------|-------------|-----------------|
| 8.1 | Submit batch - valid | POST with list of checks | Returns BatchEligibilityResponse with batch_id |
| 8.2 | Submit batch - empty list | POST with checks=[] | 422 - min_length=1 |
| 8.3 | Submit batch - max 10000 | POST with 10001 checks | 422 - max_length=10000 |
| 8.4 | Submit batch - with batch_name | POST with batch_name="Morning Census" | batch_name passed to Stedi |
| 8.5 | Submit batch - max_retry_hours default | POST without max_retry_hours | Defaults to 8 |
| 8.6 | Submit batch - max_retry_hours range | POST with max_retry_hours=5 | 422 - ge=8 |
| 8.7 | Submit batch - max_retry_hours max | POST with max_retry_hours=25 | 422 - le=24 |
| 8.8 | Submit batch - skips invalid entries | POST with some invalid patient_ids | Valid entries processed, invalid skipped |
| 8.9 | Submit batch - all invalid | POST with all invalid entries | 400 "No valid checks in batch" |
| 8.10 | Submit batch - uses user's facility info | POST as user with facility settings | Batch checks use user's NPI/name/taxonomy |
| 8.11 | Submit batch - individual item codes | POST with per-item service_type_codes | Each check uses its own STCs |
| 8.12 | Submit batch - trace_number | POST with item.trace_number | Trace number used; defaults to patient_id[:8] |
| 8.13 | Submit batch - diagnosis/procedure codes | POST with per-item codes | Codes included in each check |
| 8.14 | Submit batch - Stedi API error | Stedi batch submission fails | 500 with error detail |

### GET /eligibility/batch/{batch_id}

| # | Test Name | Description | Expected Result |
|---|-----------|-------------|-----------------|
| 8.15 | Get batch status - pending | GET after submission | status="pending", completed_checks increments |
| 8.16 | Get batch status - completed | GET after all processed | status="completed", results populated |
| 8.17 | Get batch status - failed | GET for failed batch | status with failed_checks count |
| 8.18 | Get batch status - invalid batch_id | GET /eligibility/batch/{bad_id} | 500 with error |
| 8.19 | Get batch status - completed_at set | GET after completion | completed_at is datetime |

---

## 9. Insurance Discovery Tests

**File:** `app/routes/ben/eligibility.py` - POST /insurance/discover

| # | Test Name | Description | Expected Result |
|---|-----------|-------------|-----------------|
| 9.1 | Discover - by patient_id | POST with patient_id | Uses patient's info from DB |
| 9.2 | Discover - by direct info | POST with first_name, last_name, date_of_birth | Uses provided info |
| 9.3 | Discover - missing both | POST without patient_id and without name+dob | 422 "Either patient_id or (first_name, last_name, date_of_birth) required" |
| 9.4 | Discover - patient not found | POST with invalid patient_id | 404 |
| 9.5 | Discover - patient wrong org | POST with patient from different org | 404 |
| 9.6 | Discover - with ssn_last_four | POST with ssn_last_four | Passed to Stedi for better matching |
| 9.7 | Discover - with address | POST with address fields | Address passed to discovery API |
| 9.8 | Discover - returns coverages | Successful discovery | List of DiscoveredCoverage objects |
| 9.9 | Discover - coverage fields | Check coverage result | payer_id, payer_name, member_id, is_active populated |
| 9.10 | Discover - API error | Stedi discovery fails | Returns status="error", error_message, empty coverages |
| 9.11 | Discover - no coverages found | Stedi returns no results | Returns empty coverages list, status="success" |
| 9.12 | Discover - uses user's facility info | POST as user with facility settings | provider_npi/name passed to discovery |

---

## 10. Code Reference Tests

**File:** `app/routes/ben/eligibility.py` - code endpoints

| # | Test Name | Description | Expected Result |
|---|-----------|-------------|-----------------|
| 10.1 | GET /codes - returns all references | GET /codes | Returns diagnosis_codes, procedure_codes, service_type_codes |
| 10.2 | GET /codes - diagnosis codes present | Check diagnosis_codes | Contains F10-F90 ICD-10 codes (~18 codes) |
| 10.3 | GET /codes - procedure codes present | Check procedure_codes | Contains CPT/HCPCS codes (~70 codes) |
| 10.4 | GET /codes - service type codes present | Check service_type_codes | Contains 40+ service type codes |
| 10.5 | GET /codes/diagnosis | GET /codes/diagnosis | Returns dict of ICD-10 codes |
| 10.6 | GET /codes/procedure | GET /codes/procedure | Returns dict of CPT/HCPCS codes |
| 10.7 | GET /codes/service-type | GET /codes/service-type | Returns dict of service type codes |
| 10.8 | Diagnosis codes include F33.1 | Check specific code | "F33.1": "Major depressive disorder, recurrent..." |
| 10.9 | Procedure codes include 90837 | Check specific code | "90837": "Psychotherapy, 60 minutes..." |
| 10.10 | Service type code 30 | Check specific code | "30": "Health Benefit Plan Coverage" |

---

## 11. Cache & Refresh Tests

**File:** `app/routes/ben/eligibility.py` - cache/refresh endpoints

### GET /eligibility/cache/{patient_id}

| # | Test Name | Description | Expected Result |
|---|-----------|-------------|-----------------|
| 11.1 | Cache hit - fresh check | Patient has check < 24h old | cached=True, needs_refresh=False, check populated |
| 11.2 | Cache miss - stale check | Patient has check > 24h old | cached=False, needs_refresh=True, check=None |
| 11.3 | Cache miss - no checks | Patient has no checks | cached=False, needs_refresh=True |
| 11.4 | Cache - custom max_age_hours | GET ?max_age_hours=48 | Uses 48h cutoff |
| 11.5 | Cache - max_age_hours min | GET ?max_age_hours=0 | 422 - ge=1 |
| 11.6 | Cache - max_age_hours max | GET ?max_age_hours=169 | 422 - le=168 |
| 11.7 | Cache - only success checks | Patient has error check < 24h | Returns needs_refresh=True (ignores errors) |
| 11.8 | Cache - org scoped | Patient from different org | 404 |
| 11.9 | Cache - patient not found | Invalid patient_id | 404 |
| 11.10 | Cache - returns cache_age_hours | Fresh cache hit | cache_age_hours is float (hours since check) |
| 11.11 | Cache miss - shows last_check_date | Stale check exists | last_check_date populated |

### POST /eligibility/refresh/{patient_id}

| # | Test Name | Description | Expected Result |
|---|-----------|-------------|-----------------|
| 11.12 | Refresh - with primary policy | Patient has is_primary=True policy | Uses primary policy, returns new check |
| 11.13 | Refresh - falls back to any policy | Patient has no primary policy | Uses first available policy |
| 11.14 | Refresh - no policy | Patient has no policies | 404 "No insurance policy found for patient" |
| 11.15 | Refresh - patient not found | Invalid patient_id | 404 |
| 11.16 | Refresh - org scoped | Patient from different org | 404 |
| 11.17 | Refresh - creates new check | After refresh | New BenEligibilityCheck record created |

---

## 12. Payer Search Tests

**File:** `app/routes/ben/payers.py`

### GET /payers/search

| # | Test Name | Description | Expected Result |
|---|-----------|-------------|-----------------|
| 12.1 | Search payers - by name | GET ?q=Blue Shield | Returns matching payers |
| 12.2 | Search payers - partial match | GET ?q=Aet | Returns Aetna and variations |
| 12.3 | Search payers - case insensitive | GET ?q=blue | Returns Blue Cross, Blue Shield, etc. |
| 12.4 | Search payers - with state filter | GET ?q=Blue&state=CA | Prioritizes CA-specific payers |
| 12.5 | Search payers - with member_id | GET ?q=&member_id=W12345 | Payer suggestions based on ID pattern |
| 12.6 | Search payers - limit param | GET ?q=Blue&limit=3 | Returns max 3 results |
| 12.7 | Search payers - limit bounds | GET ?q=Blue&limit=0 | 422 - ge=1 |
| 12.8 | Search payers - limit max | GET ?q=Blue&limit=51 | 422 - le=50 |
| 12.9 | Search payers - empty query | GET ?q= | 422 - min_length=1 |
| 12.10 | Search payers - response structure | Check response | Has payers (id, name, states, aliases), total, query, state_filter |
| 12.11 | Search payers - aliases truncated | Response aliases | Only first 3 aliases returned |

### GET /payers/for-state/{state}

| # | Test Name | Description | Expected Result |
|---|-----------|-------------|-----------------|
| 12.12 | Payers for state - valid | GET /payers/for-state/TX | Returns payers operating in TX |
| 12.13 | Payers for state - invalid code | GET /payers/for-state/TEXAS | 400 "State must be 2-letter code" |
| 12.14 | Payers for state - response structure | Check response | Has payers (id, name, is_state_specific), total, state |
| 12.15 | Payers for state - is_state_specific flag | Check result | True for TX-specific payers |

### GET /payers/suggest-by-member-id

| # | Test Name | Description | Expected Result |
|---|-----------|-------------|-----------------|
| 12.16 | Suggest by member_id - Aetna pattern | GET ?member_id=W12345678 | Suggests Aetna (starts with W) |
| 12.17 | Suggest by member_id - UHC pattern | GET ?member_id=U12345678 | Suggests UnitedHealthcare |
| 12.18 | Suggest by member_id - no match | GET ?member_id=XXXXX | Returns empty with helpful note |
| 12.19 | Suggest by member_id - min length | GET ?member_id=AB | 422 - min_length=3 |

### GET /payers/all

| # | Test Name | Description | Expected Result |
|---|-----------|-------------|-----------------|
| 12.20 | All payers | GET /payers/all | Returns complete payer list |
| 12.21 | All payers - response structure | Check response | Has payers (id, name, states), total |

### Legacy Payer Endpoints

| # | Test Name | Description | Expected Result |
|---|-----------|-------------|-----------------|
| 12.22 | GET /payers - eligibility only | GET /payers?eligibility_only=true | Only payers with eligibility_supported=True |
| 12.23 | GET /payers - all payers | GET /payers?eligibility_only=false | All payers including non-eligibility |
| 12.24 | GET /payers - ordered by name | Check order | Payers sorted alphabetically |
| 12.25 | GET /payers/{id} - valid | GET /payers/{valid_id} | Returns PayerResponse |
| 12.26 | GET /payers/{id} - not found | GET /payers/{invalid_id} | 404 |

---

## 13. Smart Payer Service Tests

**File:** `app/services/smart_payer_service.py`

| # | Test Name | Description | Expected Result |
|---|-----------|-------------|-----------------|
| 13.1 | search_payers - exact name match | Search "Aetna" | Aetna is first result |
| 13.2 | search_payers - alias match | Search "BCBS" | Returns Blue Cross Blue Shield |
| 13.3 | search_payers - state prioritization | Search "Blue" with state="CA" | CA Blues ranked higher |
| 13.4 | search_payers - member_id pattern | Search with member_id "W" prefix | Aetna prioritized |
| 13.5 | get_payers_for_state - national + state | Get payers for "FL" | Returns national payers + FL-specific |
| 13.6 | suggest_payers_for_member_id - pattern matching | Member ID with known prefix | Correct payer suggested |
| 13.7 | get_all_payers - comprehensive list | Get all | Returns 100+ major payers |
| 13.8 | Singleton pattern | Multiple calls to get_smart_payer_service() | Same instance returned |

---

## 14. Analytics Dashboard Tests

**File:** `app/routes/ben/analytics.py`

### GET /analytics/dashboard

| # | Test Name | Description | Expected Result |
|---|-----------|-------------|-----------------|
| 14.1 | Dashboard - default date range | GET without dates | Uses last 7 days |
| 14.2 | Dashboard - custom date range | GET ?start_date=2026-01-01&end_date=2026-01-31 | Uses provided range |
| 14.3 | Dashboard - summary.total_patients | Check summary | Correct all-time patient count |
| 14.4 | Dashboard - summary.total_vobs | Check summary | Correct all-time VOB count |
| 14.5 | Dashboard - summary.total_facilities | Check summary | Correct unique facility count (min 1) |
| 14.6 | Dashboard - summary.active_coverage_rate | Check summary | Percentage of active coverage |
| 14.7 | Dashboard - summary.total_vobs_period | Check summary | VOBs within date range |
| 14.8 | Dashboard - summary.vobs_previous_period | Check summary | VOBs in equivalent previous period |
| 14.9 | Dashboard - summary.vobs_change_percent | Check summary | Correct % change calculation |
| 14.10 | Dashboard - vobs_change_percent from 0 | No previous period VOBs, some current | Returns 100.0 |
| 14.11 | Dashboard - patients_change_percent | Check summary | Correct patient change % |
| 14.12 | Dashboard - success_count/error_count | Check summary | Counts by status within period |
| 14.13 | Dashboard - success_rate | Check summary | (success / total) * 100 |
| 14.14 | Dashboard - avg_processing_time_seconds | Check summary | Average (response_received_at - created_at) |
| 14.15 | Dashboard - vobs_by_day time series | Check vobs_by_day | One entry per day in range |
| 14.16 | Dashboard - vobs_by_day gap filling | No VOBs on some days | Days with 0 count still included |
| 14.17 | Dashboard - vobs_by_state | Check vobs_by_state | State code + full state name |
| 14.18 | Dashboard - vobs_by_state COALESCE | Patient has no state, but subscriber_address has state | Falls back to subscriber_address state |
| 14.19 | Dashboard - top_payers | Check top_payers | Top 10 payers by count |
| 14.20 | Dashboard - plan_types from check | Check plan_types | Plan types from eligibility checks |
| 14.21 | Dashboard - plan_types fallback to policy | No plan_type on checks | Falls back to policy.plan_type |
| 14.22 | Dashboard - insurance_types | Check insurance_types | Commercial, Medicare, Medicaid counts |
| 14.23 | Dashboard - insurance type Commercial | Non-Medicare, non-Medicaid check | Counted as Commercial |
| 14.24 | Dashboard - insurance type Medicare | Check with is_medicare=True | Counted as Medicare |
| 14.25 | Dashboard - insurance type Medicaid | Check with is_medicaid=True | Counted as Medicaid |
| 14.26 | Dashboard - workflow_status distribution | Check workflow_status | Counts by workflow_status |
| 14.27 | Dashboard - workflow_status null default | Checks with null workflow_status | Counted as "new" |
| 14.28 | Dashboard - priority_distribution | Check priority_distribution | Counts by priority level |
| 14.29 | Dashboard - priority null default | Checks with null priority | Counted as "normal" |
| 14.30 | Dashboard - payer_denial_rates | Check payer_denial_rates | Denial rate = inactive/total * 100 |
| 14.31 | Dashboard - payer_denial_rates min 2 VOBs | Payer with only 1 VOB | Not included in denial rates |
| 14.32 | Dashboard - org scoped | Dashboard as org A user | Only org A data |
| 14.33 | Dashboard - empty data | New org with no data | Returns 0/empty for all fields |

---

## 15. Filter Options Tests

**File:** `app/routes/ben/analytics.py`

### GET /eligibility/filter-options

| # | Test Name | Description | Expected Result |
|---|-----------|-------------|-----------------|
| 15.1 | Filter options - payers | GET /eligibility/filter-options | Returns unique payer_name list |
| 15.2 | Filter options - facilities | Check response | Returns unique provider_name_used list |
| 15.3 | Filter options - plan_types | Check response | Returns unique plan_type list |
| 15.4 | Filter options - users | Check response | Returns users who have run checks (id + name) |
| 15.5 | Filter options - coverage_statuses | Check response | Always returns ["active", "inactive"] |
| 15.6 | Filter options - org scoped | GET as org A user | Only org A filter values |
| 15.7 | Filter options - null values excluded | Payers with null payer_name | Not included in list |
| 15.8 | Filter options - ordered alphabetically | Check payer list | Alphabetical order |

---

## 16. Team & Assignment Tests

**File:** `app/routes/ben/team.py`

### GET /team/members

| # | Test Name | Description | Expected Result |
|---|-----------|-------------|-----------------|
| 16.1 | List team members | GET /team/members | Returns active users |
| 16.2 | Team members - only active | User with is_active=False | Not included |
| 16.3 | Team members - response structure | Check response | id, full_name, email per member |

### GET /eligibility/checks/{id}/team

| # | Test Name | Description | Expected Result |
|---|-----------|-------------|-----------------|
| 16.4 | Get team info | GET /eligibility/checks/{id}/team | Returns CheckTeamInfo |
| 16.5 | Team info - check not found | Invalid check_id | 404 |
| 16.6 | Team info - wrong org | Check from different org | 404 |
| 16.7 | Team info - assigned_to populated | Check assigned to user | assignee_name populated |
| 16.8 | Team info - no assignee | Check not assigned | assigned_to=null, assignee_name=null |
| 16.9 | Team info - priority default | Check with null priority | priority="normal" |
| 16.10 | Team info - workflow_status default | Check with null workflow_status | workflow_status="new" |
| 16.11 | Team info - tags empty default | Check with no tags | tags=[] |
| 16.12 | Team info - notes_count | Check with 3 notes | notes_count=3 |

### PATCH /eligibility/checks/{id}/team

| # | Test Name | Description | Expected Result |
|---|-----------|-------------|-----------------|
| 16.13 | Update assignment | PATCH with assigned_to=user_id | assigned_to updated |
| 16.14 | Clear assignment | PATCH with assigned_to="" | assigned_to=null |
| 16.15 | Update priority - valid | PATCH with priority="urgent" | priority updated |
| 16.16 | Update priority - invalid | PATCH with priority="critical" | 400 "Invalid priority value" |
| 16.17 | Valid priorities | Test each: urgent, high, normal, low | All accepted |
| 16.18 | Update workflow_status - valid | PATCH with workflow_status="in_review" | workflow_status updated |
| 16.19 | Update workflow_status - invalid | PATCH with workflow_status="cancelled" | 400 "Invalid workflow status" |
| 16.20 | Valid workflow statuses | Test each: new, in_review, pending_auth, approved, denied, completed | All accepted |
| 16.21 | Update tags | PATCH with tags=["urgent", "vob-issue"] | tags updated |
| 16.22 | Update due_date | PATCH with due_date=2026-03-01 | due_date updated |
| 16.23 | Update internal_notes | PATCH with internal_notes="Follow up needed" | internal_notes updated |
| 16.24 | Update - last_activity_at changes | PATCH any field | last_activity_at is ~now |
| 16.25 | Update - history entry created | PATCH any field | BenCheckHistory with action="team_updated" |
| 16.26 | Update - check not found | Invalid check_id | 404 |
| 16.27 | Update - wrong org | Check from different org | 404 |

---

## 17. Notes (CRUD) Tests

**File:** `app/routes/ben/team.py`

### GET /eligibility/checks/{id}/notes

| # | Test Name | Description | Expected Result |
|---|-----------|-------------|-----------------|
| 17.1 | List notes - empty | Check with no notes | Returns empty list |
| 17.2 | List notes - with notes | Check with 3 notes | Returns 3 CheckNoteResponse objects |
| 17.3 | List notes - ordered pinned first | Mix of pinned/unpinned | Pinned notes first, then by date desc |
| 17.4 | List notes - user_name populated | Note with valid user_id | user_name shows full_name or email |
| 17.5 | List notes - check not found | Invalid check_id | 404 |
| 17.6 | List notes - wrong org | Check from different org | 404 |

### POST /eligibility/checks/{id}/notes

| # | Test Name | Description | Expected Result |
|---|-----------|-------------|-----------------|
| 17.7 | Add note - valid | POST with content | 200, note created |
| 17.8 | Add note - empty content | POST with content="" | 422 - min_length=1 |
| 17.9 | Add note - note_type default | POST without note_type | Defaults to "comment" |
| 17.10 | Add note - note_type system | POST with note_type="system" | note_type="system" |
| 17.11 | Add note - note_type alert | POST with note_type="alert" | note_type="alert" |
| 17.12 | Add note - note_type resolution | POST with note_type="resolution" | note_type="resolution" |
| 17.13 | Add note - is_pinned | POST with is_pinned=true | Note is pinned |
| 17.14 | Add note - parent_note_id (reply) | POST with parent_note_id | Creates reply/thread |
| 17.15 | Add note - user_id auto-set | POST as authenticated user | Note user_id = current user |
| 17.16 | Add note - updates last_activity_at | POST note | Check's last_activity_at updated |
| 17.17 | Add note - creates history entry | POST note | BenCheckHistory with action="note_added" |
| 17.18 | Add note - org_id set | POST note | Note has organization_id |
| 17.19 | Add note - check not found | Invalid check_id | 404 |

### PATCH /eligibility/checks/{id}/notes/{note_id}

| # | Test Name | Description | Expected Result |
|---|-----------|-------------|-----------------|
| 17.20 | Update note content | PATCH with content="Updated text" | Content updated |
| 17.21 | Toggle pin | PATCH with is_pinned=true | Note pinned |
| 17.22 | Update note - updated_at changes | PATCH any field | updated_at is ~now |
| 17.23 | Update note - not found | Invalid note_id | 404 |
| 17.24 | Update note - check not found | Invalid check_id | 404 |

### DELETE /eligibility/checks/{id}/notes/{note_id}

| # | Test Name | Description | Expected Result |
|---|-----------|-------------|-----------------|
| 17.25 | Delete note | DELETE valid note | Returns {status: "deleted", note_id} |
| 17.26 | Delete note - not found | Invalid note_id | 404 |
| 17.27 | Delete note - check not found | Invalid check_id | 404 |
| 17.28 | Delete note - actually removed | DELETE then GET notes | Note no longer in list |

---

## 18. Export JSON Tests

**File:** `app/routes/ben/exports.py`

### GET /eligibility/checks/{id}/export/json

| # | Test Name | Description | Expected Result |
|---|-----------|-------------|-----------------|
| 18.1 | Export JSON - valid | GET /export/json for valid check | Returns structured JSON |
| 18.2 | Export JSON - check not found | Invalid check_id | 404 |
| 18.3 | Export JSON - wrong org | Check from different org | 404 |
| 18.4 | Export JSON - has export_date | Check response | export_date is ISO string |
| 18.5 | Export JSON - has export_type VOB | Check response | export_type="VOB" |
| 18.6 | Export JSON - patient section | Check response | patient.name, date_of_birth, gender |
| 18.7 | Export JSON - insurance section | Check response | payer_name, member_id, group_number, plan_name, plan_type |
| 18.8 | Export JSON - eligibility section | Check response | check_date, is_active, coverage_status, dates |
| 18.9 | Export JSON - deductibles section | Check response | individual + family total/met/remaining |
| 18.10 | Export JSON - out_of_pocket section | Check response | individual + family max/met/remaining |
| 18.11 | Export JSON - copay_coinsurance section | Check response | copay, coinsurance_percent |
| 18.12 | Export JSON - mental_health section | Check response | copay, coinsurance, inpatient days, outpatient visits |
| 18.13 | Export JSON - substance_abuse section | Check response | copay, coinsurance, inpatient days, detox days |
| 18.14 | Export JSON - residential_php_iop section | Check response | residential/php/iop days and copays |
| 18.15 | Export JSON - authorization section | Check response | prior_auth_required, prior_auth_phone, referral_required |
| 18.16 | Export JSON - carveouts section | Check response | MH and SA carveout name/phone |
| 18.17 | Export JSON - notes | Check response | payer_notes |

---

## 19. Export CSV Tests

**File:** `app/routes/ben/exports.py`

### GET /eligibility/checks/{id}/export/csv

| # | Test Name | Description | Expected Result |
|---|-----------|-------------|-----------------|
| 19.1 | Export CSV - valid | GET /export/csv for valid check | Returns StreamingResponse with CSV |
| 19.2 | Export CSV - content type | Check headers | media_type="text/csv" |
| 19.3 | Export CSV - filename | Check headers | Content-Disposition has VOB_{Last}_{First}_{YYYYMMDD}.csv |
| 19.4 | Export CSV - check not found | Invalid check_id | 404 |
| 19.5 | Export CSV - wrong org | Check from different org | 404 |
| 19.6 | Export CSV - has header row | Parse CSV | First row is ["Field", "Value"] |
| 19.7 | Export CSV - patient info section | Parse CSV | Patient Name, DOB, Gender rows |
| 19.8 | Export CSV - insurance info section | Parse CSV | Payer, Member ID, Group Number, Plan Name, Plan Type |
| 19.9 | Export CSV - coverage status section | Parse CSV | Check Date, Active (Yes/No), Status, Plan dates |
| 19.10 | Export CSV - deductibles section | Parse CSV | Individual/Family total/met/remaining with $ format |
| 19.11 | Export CSV - OOP section | Parse CSV | Individual/Family max/met/remaining with $ format |
| 19.12 | Export CSV - copay section | Parse CSV | General Copay $, Coinsurance % |
| 19.13 | Export CSV - MH section | Parse CSV | MH copay, coinsurance, inpatient days, outpatient visits |
| 19.14 | Export CSV - SA section | Parse CSV | SA copay, coinsurance, inpatient days, detox days |
| 19.15 | Export CSV - residential section | Parse CSV | Residential/PHP/IOP days |
| 19.16 | Export CSV - authorization section | Parse CSV | Prior Auth Yes/No, Phone, Referral Yes/No |
| 19.17 | Export CSV - carveouts conditionally included | Check with carveouts | Carveout section present |
| 19.18 | Export CSV - carveouts not included if none | Check without carveouts | No carveout section |
| 19.19 | Export CSV - null values formatted | Fields with None | Displayed as 0, "Unlimited", "N/A" appropriately |
| 19.20 | Export CSV - dollar formatting | Deductible amounts | Formatted as $1,234.56 |

---

## 20. Export PDF Tests

**File:** `app/routes/ben/exports.py`

### GET /eligibility/checks/{id}/export/pdf

| # | Test Name | Description | Expected Result |
|---|-----------|-------------|-----------------|
| 20.1 | Export PDF - valid | GET /export/pdf for valid check | Returns PDF bytes |
| 20.2 | Export PDF - content type | Check headers | media_type="application/pdf" |
| 20.3 | Export PDF - filename | Check headers | Content-Disposition has VOB_{Last}_{First}_{YYYYMMDD}.pdf |
| 20.4 | Export PDF - check not found | Invalid check_id | 404 |
| 20.5 | Export PDF - wrong org | Check from different org | 404 |
| 20.6 | Export PDF - creates history entry | After export | BenCheckHistory with action="exported_pdf" |
| 20.7 | Export PDF - uses facility name from env | Check PDF content | Uses DEFAULT_FACILITY_NAME |
| 20.8 | Export PDF - service error | vob_pdf_service.generate_vob_pdf throws | 500 "Error generating PDF" |
| 20.9 | Export PDF - valid PDF bytes | Check output | Starts with %PDF header |

---

## 21. Widget Verification Tests

**File:** `app/routes/ben/widget.py`

### POST /widget/verify

| # | Test Name | Description | Expected Result |
|---|-----------|-------------|-----------------|
| 21.1 | Widget verify - new patient, active | POST with new patient info | is_active=True, check_id returned |
| 21.2 | Widget verify - existing patient | POST matching existing patient | Reuses existing patient record |
| 21.3 | Widget verify - existing policy | POST with same payer + member_id | Reuses existing policy record |
| 21.4 | Widget verify - inactive coverage | Stedi returns inactive | is_active=False, reason provided |
| 21.5 | Widget verify - invalid DOB format | POST with date_of_birth="01/01/2000" | 400 "Invalid date format. Use YYYY-MM-DD" |
| 21.6 | Widget verify - name matching case insensitive | POST with different casing | Finds existing patient via ilike |
| 21.7 | Widget verify - name trimming | POST with " John " (spaces) | Whitespace trimmed before matching |
| 21.8 | Widget verify - new patient name title-cased | POST with "john smith" | Stored as "John Smith" |
| 21.9 | Widget verify - payer matching | POST with payer_name="Aetna" | Finds BenPayer via ilike partial match |
| 21.10 | Widget verify - payer not found | POST with unknown payer name | Creates policy with payer_id=null |
| 21.11 | Widget verify - check record created | After any verify | BenEligibilityCheck exists in DB |
| 21.12 | Widget verify - success response | Active coverage | Returns plan_name, plan_type, network_status, deductible_remaining |
| 21.13 | Widget verify - error response | Stedi returns error | Returns is_active=False, reason=error message |
| 21.14 | Widget verify - Stedi error stored | Stedi fails | Check status="error", error_message stored |
| 21.15 | Widget verify - exception handling | Unexpected error | 500, db.rollback() called |
| 21.16 | Widget verify - source defaults widget | POST without source | source="widget" on patient |
| 21.17 | Widget verify - custom source | POST with source="website" | source="website" |
| 21.18 | Widget verify - source_url stored | POST with source_url="https://example.com" | source_url stored on patient |
| 21.19 | Widget verify - phone stored | POST with phone | phone stored on new patient |
| 21.20 | Widget verify - check has provider info | After verify | provider_npi_used and provider_name_used from env defaults |

---

## 22. Backfill Plan Types Tests

**File:** `app/routes/ben/widget.py`

### POST /analytics/backfill-plan-types

| # | Test Name | Description | Expected Result |
|---|-----------|-------------|-----------------|
| 22.1 | Backfill - updates missing plan_types | Checks without plan_type but with response_payload | plan_type extracted and set |
| 22.2 | Backfill - HM maps to HMO | insuranceTypeCode="HM" | plan_type="HMO" |
| 22.3 | Backfill - PP maps to PPO | insuranceTypeCode="PP" | plan_type="PPO" |
| 22.4 | Backfill - MA maps to Medicare Part A | insuranceTypeCode="MA" | plan_type="Medicare Part A" |
| 22.5 | Backfill - MC maps to Medicaid | insuranceTypeCode="MC" | plan_type="Medicaid" |
| 22.6 | Backfill - checks planStatus first | insuranceTypeCode in planStatus | Extracts from planStatus |
| 22.7 | Backfill - fallback to benefitsInformation | Not in planStatus, but in benefitsInformation | Extracts from benefitsInformation |
| 22.8 | Backfill - skips if no insurance type code | No insuranceTypeCode in response | skipped_count incremented |
| 22.9 | Backfill - skips if unmapped code | Unknown insuranceTypeCode | skipped_count incremented |
| 22.10 | Backfill - skips null response_payload | Check with null response_payload | skipped_count incremented |
| 22.11 | Backfill - only updates success status | Check with status="error" | Not updated (filter: status='success') |
| 22.12 | Backfill - doesn't overwrite existing | Check already has plan_type | Not included in query (plan_type.is_(None)) |
| 22.13 | Backfill - response counts | After backfill | Returns {status, updated, skipped, message} |
| 22.14 | Backfill - handles exceptions per check | One check throws error | Continues processing, logs warning |

---

## 23. Celery Worker Tests

**File:** `app/workers/ben_eligibility_tasks.py`

### auto_reverify_census

| # | Test Name | Description | Expected Result |
|---|-----------|-------------|-----------------|
| 23.1 | Auto reverify - finds stale patients | Patients with checks > 24h old | Patients identified for re-verification |
| 23.2 | Auto reverify - default max_age_hours | Call without args | Uses 24 hours |
| 23.3 | Auto reverify - custom max_age_hours | Call with max_age_hours=48 | Uses 48 hours |
| 23.4 | Auto reverify - limit param | Call with limit=10 | Max 10 patients processed |
| 23.5 | Auto reverify - only primary policies | Patient with primary and secondary | Uses primary policy only |
| 23.6 | Auto reverify - no primary policy skip | Patient without primary policy | Skipped with warning |
| 23.7 | Auto reverify - creates new check | After re-verify | New BenEligibilityCheck created |
| 23.8 | Auto reverify - creates history | After re-verify | History with action="auto_reverified" |
| 23.9 | Auto reverify - coverage active | Re-verify returns active | coverage_active count incremented |
| 23.10 | Auto reverify - coverage lapsed | Was active, now inactive | Alert created, coverage_lapsed incremented |
| 23.11 | Auto reverify - coverage activated | Was inactive, now active | Alert created with change_type="activated" |
| 23.12 | Auto reverify - no change | Was active, still active | No alert |
| 23.13 | Auto reverify - first check no comparison | No previous check | was_active=None, no alert |
| 23.14 | Auto reverify - sends alert on lapse | Coverage lapsed detected | send_coverage_lapse_alerts.delay() called |
| 23.15 | Auto reverify - Stedi failure | Stedi returns error | failed count incremented, error logged |
| 23.16 | Auto reverify - patient exception | Exception during re-verify | Error caught, processing continues |
| 23.17 | Auto reverify - commits at end | Successful run | db.commit() called |
| 23.18 | Auto reverify - rollback on exception | Top-level exception | db.rollback() called |
| 23.19 | Auto reverify - db closed in finally | Always | db.close() called |
| 23.20 | Auto reverify - facility NPI from env | No override | Uses DEFAULT_FACILITY_NPI |
| 23.21 | Auto reverify - facility NPI override | facility_npi param | Uses provided NPI |

### send_coverage_lapse_alerts

| # | Test Name | Description | Expected Result |
|---|-----------|-------------|-----------------|
| 23.22 | Send alerts - with email service | Email service available | Sends email to admin |
| 23.23 | Send alerts - without email service | Email service ImportError | Logs alerts, returns sent=0 |
| 23.24 | Send alerts - email content | Check email body | Contains lapsed and activated sections |
| 23.25 | Send alerts - admin email from env | ADMIN_EMAIL set | Uses env value |
| 23.26 | Send alerts - admin email default | ADMIN_EMAIL not set | Uses benjamin@clearpathtx.com |
| 23.27 | Send alerts - email failure | send_email throws | Returns sent=0, error logged |
| 23.28 | Send alerts - subject format | Check email subject | "B.E.N. Coverage Alert: X lapsed, Y activated" |

### process_batch_eligibility

| # | Test Name | Description | Expected Result |
|---|-----------|-------------|-----------------|
| 23.29 | Batch process - valid checks | Process batch of 5 | All 5 processed with results |
| 23.30 | Batch process - patient not found | Check with invalid patient_id | Status "error", error message |
| 23.31 | Batch process - policy not found | Check with invalid policy_id | Status "error", error message |
| 23.32 | Batch process - Stedi success | Stedi returns success | completed count incremented |
| 23.33 | Batch process - Stedi failure | Stedi returns error | failed count incremented |
| 23.34 | Batch process - exception per check | One check throws | Error caught, continues processing |
| 23.35 | Batch process - commits at end | Successful run | db.commit() called |
| 23.36 | Batch process - rollback on exception | Top-level exception | db.rollback() called |

### check_expiring_coverage

| # | Test Name | Description | Expected Result |
|---|-----------|-------------|-----------------|
| 23.37 | Expiring coverage - default 30 days | Call without args | Looks 30 days ahead |
| 23.38 | Expiring coverage - custom days | Call with days_ahead=7 | Looks 7 days ahead |
| 23.39 | Expiring coverage - finds expiring | Check with plan_end_date in 15 days | Included in results |
| 23.40 | Expiring coverage - excludes past | Check with plan_end_date yesterday | Not included |
| 23.41 | Expiring coverage - excludes inactive | Check with is_active=False | Not included |
| 23.42 | Expiring coverage - alert fields | Check alert | patient_id, patient_name, payer, member_id, plan_end_date, days_until |
| 23.43 | Expiring coverage - days_until calculation | plan_end_date 10 days from now | days_until_expiration=10 |

---

## 24. Schema Validation Tests

**File:** `app/models/ben_schemas.py`

### PatientBase Validators

| # | Test Name | Description | Expected Result |
|---|-----------|-------------|-----------------|
| 24.1 | Gender validator - M | gender="M" | Accepted |
| 24.2 | Gender validator - F | gender="F" | Accepted |
| 24.3 | Gender validator - U | gender="U" | Accepted |
| 24.4 | Gender validator - lowercase | gender="m" | Converted to "M" |
| 24.5 | Gender validator - invalid | gender="X" | ValueError |
| 24.6 | Gender validator - None | gender=None | None accepted |
| 24.7 | State validator - valid | state="TX" | Accepted |
| 24.8 | State validator - lowercase | state="tx" | Converted to "TX" |
| 24.9 | State validator - invalid length | state="TEX" | ValueError |
| 24.10 | State validator - None | state=None | None accepted |
| 24.11 | first_name min length | first_name="" | ValidationError |
| 24.12 | first_name max length | 101 chars | ValidationError |
| 24.13 | ssn_last_four length | 3 chars or 5 chars | ValidationError |

### EligibilityCheckRequest Validators

| # | Test Name | Description | Expected Result |
|---|-----------|-------------|-----------------|
| 24.14 | STC validator - empty list | service_type_codes=[] | Defaults to ["30"] |
| 24.15 | STC validator - valid codes | ["30", "MH", "AI"] | Accepted as-is |
| 24.16 | STC validator - default value | No STCs provided | Defaults to ["30", "MH"] |

### InsuranceDiscoveryRequest Validators

| # | Test Name | Description | Expected Result |
|---|-----------|-------------|-----------------|
| 24.17 | Discovery validator - patient_id only | Just patient_id | Valid |
| 24.18 | Discovery validator - direct info | first_name + last_name + dob | Valid |
| 24.19 | Discovery validator - neither | No patient_id and no name/dob | ValueError |
| 24.20 | Discovery validator - partial info | first_name only, no last_name | ValueError |

### BatchEligibilityRequest Validators

| # | Test Name | Description | Expected Result |
|---|-----------|-------------|-----------------|
| 24.21 | Batch checks min | checks=[] | ValidationError - min_length=1 |
| 24.22 | Batch checks max | 10001 items | ValidationError - max_length=10000 |
| 24.23 | Batch max_retry_hours min | max_retry_hours=7 | ValidationError - ge=8 |
| 24.24 | Batch max_retry_hours max | max_retry_hours=25 | ValidationError - le=24 |

### UUID Conversion Validators

| # | Test Name | Description | Expected Result |
|---|-----------|-------------|-----------------|
| 24.25 | PatientResponse UUID to str | UUID object for id | Converted to string |
| 24.26 | InsurancePolicyResponse UUID to str | UUID for id, patient_id | Both converted |
| 24.27 | EligibilityCheckResponse UUID to str | UUID for id, patient_id, policy_id | All converted |
| 24.28 | BenefitDetail UUID to str | UUID for id | Converted to string |
| 24.29 | CheckHistoryItem UUID to str | UUID for id, check_id | Both converted |

### Dashboard Schema Validation

| # | Test Name | Description | Expected Result |
|---|-----------|-------------|-----------------|
| 24.30 | DashboardSummary required fields | Missing total_patients | ValidationError |
| 24.31 | VOBsByDay required fields | Missing date or count | ValidationError |
| 24.32 | PayerDenialRate required fields | Missing payer_name | ValidationError |

---

## 25. Multi-Tenancy & Authorization Tests

| # | Test Name | Description | Expected Result |
|---|-----------|-------------|-----------------|
| 25.1 | All patient queries use org_id | Query patients | organization_id filter applied |
| 25.2 | All check queries use org_id | Query checks | organization_id filter applied |
| 25.3 | Policy access via patient org | Get policy | Joins through patient to verify org |
| 25.4 | Dashboard scoped to org | Get analytics | Only org data returned |
| 25.5 | Notes scoped via check org | Get notes | Check org verified first |
| 25.6 | Team info scoped to org | Get team info | Check org verified |
| 25.7 | Export scoped to org | Export JSON/CSV/PDF | Check org verified |
| 25.8 | Filter options scoped to org | Get filter options | Only org's payers/facilities |
| 25.9 | New records get org_id | Create patient, policy, check | organization_id set |
| 25.10 | History entries get org_id | Create history | organization_id set |
| 25.11 | Benefits get org_id | Create benefit | organization_id set |
| 25.12 | Cross-org patient access denied | Org A tries to access org B patient | 404 |
| 25.13 | Cross-org check access denied | Org A tries to access org B check | 404 |
| 25.14 | Unauthenticated request | No auth token | 401 Unauthorized |
| 25.15 | Widget endpoint - no auth required | POST /widget/verify without token | Should work (designed for external use) |

---

## 26. Helper Function Tests

**File:** `app/routes/ben/helpers.py`

### build_check_response

| # | Test Name | Description | Expected Result |
|---|-----------|-------------|-----------------|
| 26.1 | Builds summary object | Check with coverage data | EligibilitySummary populated correctly |
| 26.2 | Summary defaults | Check with null is_active | summary.is_active=False (or False) |
| 26.3 | Summary coverage_status default | Null coverage_status | summary.coverage_status="Unknown" |
| 26.4 | Maps all deductible fields | Check with all deductible data | All 12 deductible fields in response |
| 26.5 | Maps all OOP fields | Check with all OOP data | All 12 OOP fields in response |
| 26.6 | Maps all MH fields | Check with MH data | All MH IN + OON fields in response |
| 26.7 | Maps all SA fields | Check with SA data | All SA IN + OON fields in response |
| 26.8 | Maps pharmacy fields | Check with pharmacy data | All pharmacy fields in response |
| 26.9 | Maps carve-out fields | Check with carve-out data | All carve-out fields in response |
| 26.10 | Maps residential/PHP/IOP | Check with LOC data | All residential/php/iop fields |
| 26.11 | Maps Medicare/Medicaid fields | Check with Medicare data | All Medicare/Medicaid fields |
| 26.12 | Maps authorization fields | Check with auth data | prior_auth_required, prior_auth_phone, referral_required |
| 26.13 | Maps benefits list | Check with 5 benefits | 5 BenefitDetail objects in response.benefits |
| 26.14 | Maps provider info | Check with provider NPI | provider_npi_used, provider_name_used, provider_taxonomy_used |
| 26.15 | Maps timestamps | Check with dates | created_at, response_received_at |
| 26.16 | Maps Stedi tracking | Check with stedi_id | stedi_eligibility_search_id |

---

## 27. End-to-End Workflow Tests

| # | Test Name | Description | Expected Result |
|---|-----------|-------------|-----------------|
| 27.1 | Full intake workflow | Create patient -> Create policy -> Run check -> View results | All steps succeed, data consistent |
| 27.2 | Patient with multiple policies | Create patient with 2 policies (primary + secondary) | Both policies linked, primary used for refresh |
| 27.3 | Re-verification workflow | Run check -> Wait -> Refresh -> Compare | New check created, old one still in history |
| 27.4 | Team collaboration workflow | Run check -> Assign -> Add note -> Update status | All team features work together |
| 27.5 | Export all formats | Run check -> Export JSON -> Export CSV -> Export PDF | All three exports contain consistent data |
| 27.6 | Batch workflow | Submit batch -> Poll status -> Get results | Batch completes with results |
| 27.7 | Discovery to verification | Discover insurance -> Create policy from discovery -> Run check | Full flow works |
| 27.8 | CRM integration workflow | Create patient with lead_id -> Run check -> Verify CRM sync | CRM fields updated correctly |
| 27.9 | Widget to full check | Widget verify -> View in dashboard | Widget-created records visible in main app |
| 27.10 | Dashboard data consistency | Run several checks -> View dashboard | KPIs match actual data |
| 27.11 | Cache behavior | Run check -> Cache hit -> Wait 25h -> Cache miss -> Refresh | Cache lifecycle works |
| 27.12 | Coverage lapse detection | Active check -> Auto reverify -> Returns inactive | Alert generated |
| 27.13 | Multi-facility workflow | User A (Facility 1) and User B (Facility 2) both run checks | Each uses their facility NPI, dashboard shows both |
| 27.14 | Dependent verification | Create patient as child -> Create policy with subscriber info -> Run check | Dependent flow works |
| 27.15 | Error recovery | Run check -> Stedi error -> Fix issue -> Re-run check | Error check stored, new check succeeds |
| 27.16 | Payer search to check | Search payer -> Create policy with payer_id -> Run check | Full payer integration |
| 27.17 | Analytics filtering | Run checks with various payers/dates -> Filter dashboard | Filters produce correct subsets |
| 27.18 | Backfill after migration | Import checks without plan_type -> Run backfill -> Verify | Plan types populated from response_payload |
| 27.19 | Concurrent checks | 10 simultaneous eligibility checks | All complete without data corruption |
| 27.20 | Full note lifecycle | Add note -> Pin it -> Edit it -> Reply to it -> Delete reply -> Delete note | All CRUD operations work |

---

## Test Execution Notes

### Prerequisites
- PostgreSQL running with both `clarion_postgres` and `clearpath_app_db` databases
- Redis running for Celery task tests
- Stedi API key configured in `.env`
- At least 2 test organizations created for multi-tenancy tests
- Test users with different facility configurations

### Mock vs Live Tests
- **Unit tests** (Schema validation, helpers): No external dependencies
- **Integration tests** (CRUD, analytics): Requires database
- **E2E tests** (Stedi calls, batch, discovery): Requires Stedi API or mock
- **Worker tests** (Celery tasks): Requires Redis + database

### Environment Variables Required
```
STEDI_API_KEY=...
DEFAULT_FACILITY_NPI=1184384786
DEFAULT_FACILITY_NAME=Maple Moon Recovery
DEFAULT_FACILITY_TAXONOMY=324500000X
DEFAULT_FACILITY_EIN=872084062
ADMIN_EMAIL=benjamin@clearpathtx.com
```

### Running Tests
```bash
# All B.E.N. tests
pytest tests/ben/ -v

# Specific module
pytest tests/ben/test_patients.py -v
pytest tests/ben/test_eligibility.py -v
pytest tests/ben/test_analytics.py -v
pytest tests/ben/test_exports.py -v
pytest tests/ben/test_team.py -v
pytest tests/ben/test_widget.py -v
pytest tests/ben/test_stedi_service.py -v
pytest tests/ben/test_schemas.py -v
pytest tests/ben/test_workers.py -v

# With coverage
pytest tests/ben/ --cov=app/routes/ben --cov=app/services/stedi_service --cov=app/workers/ben_eligibility_tasks --cov-report=html
```
