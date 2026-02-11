# CRM System — Exhaustive Test Plan

> **Scope:** Every endpoint, service, and UI interaction in the ClearPath CRM.
> **How to use:** Work through each section top-to-bottom. Mark each test PASS / FAIL / SKIP with the date and tester initials.

---

## Table of Contents

1. [Lead CRUD Endpoints](#1-lead-crud-endpoints)
2. [Lead Lifecycle & Status Updates](#2-lead-lifecycle--status-updates)
3. [Bulk Operations](#3-bulk-operations)
4. [Soft Delete & Restore](#4-soft-delete--restore)
5. [Call History Endpoints](#5-call-history-endpoints)
6. [CRM Analytics Endpoints](#6-crm-analytics-endpoints)
7. [Filter Endpoints](#7-filter-endpoints)
8. [VOB / B.E.N. Eligibility](#8-vob--ben-eligibility)
9. [Meta Leads Webhook](#9-meta-leads-webhook)
10. [Meta Leads Sync & Management](#10-meta-leads-sync--management)
11. [Auto Dialer Service](#11-auto-dialer-service)
12. [Mac Mini Fleet (iMessage)](#12-mac-mini-fleet-imessage)
13. [Salesforce Integration](#13-salesforce-integration)
14. [Email Service](#14-email-service)
15. [Frontend — CRM Page UI](#15-frontend--crm-page-ui)
16. [Frontend — Lead Detail View](#16-frontend--lead-detail-view)
17. [Cross-Cutting / Edge Cases](#17-cross-cutting--edge-cases)

---

## 1. Lead CRUD Endpoints

### 1.1 GET /crm/leads — Paginated Lead List

| # | Test | Steps | Expected Result | Status |
|---|------|-------|-----------------|--------|
| 1.1.1 | Default request (no params) | `GET /crm/leads` | 200 — returns first 50 leads sorted by `lead_created_at` DESC, `total` count, pagination metadata | |
| 1.1.2 | Pagination — page 2 | `GET /crm/leads?page=2&page_size=10` | 200 — returns leads 11-20, correct `total`, `page=2`, `page_size=10` | |
| 1.1.3 | Pagination — page beyond total | `GET /crm/leads?page=9999` | 200 — returns empty leads array, `total` unchanged | |
| 1.1.4 | Pagination — page_size=1 (minimum) | `GET /crm/leads?page_size=1` | 200 — returns exactly 1 lead | |
| 1.1.5 | Pagination — page_size=500 (maximum) | `GET /crm/leads?page_size=500` | 200 — returns up to 500 leads | |
| 1.1.6 | Pagination — page_size=501 (over max) | `GET /crm/leads?page_size=501` | 422 — validation error | |
| 1.1.7 | Pagination — page=0 (invalid) | `GET /crm/leads?page=0` | 422 — validation error | |
| 1.1.8 | Pagination — page=-1 (negative) | `GET /crm/leads?page=-1` | 422 — validation error | |
| 1.1.9 | Filter by status | `GET /crm/leads?status=new` | 200 — only leads with status "new" returned | |
| 1.1.10 | Filter by vob_verified=true | `GET /crm/leads?vob_verified=true` | 200 — only VOB-verified leads returned | |
| 1.1.11 | Filter by vob_verified=false | `GET /crm/leads?vob_verified=false` | 200 — only non-VOB-verified leads returned | |
| 1.1.12 | Filter by admitted=true | `GET /crm/leads?admitted=true` | 200 — only admitted leads returned | |
| 1.1.13 | Filter by campaign_id | `GET /crm/leads?campaign_id=12345` | 200 — only leads from that campaign | |
| 1.1.14 | Filter by assigned_to | `GET /crm/leads?assigned_to=1` | 200 — only leads assigned to user ID 1 | |
| 1.1.15 | Filter by date_from | `GET /crm/leads?date_from=2026-01-01T00:00:00` | 200 — only leads created on/after that date | |
| 1.1.16 | Filter by date_to | `GET /crm/leads?date_to=2026-01-31T23:59:59` | 200 — only leads created on/before that date | |
| 1.1.17 | Filter by date range (from + to) | `GET /crm/leads?date_from=2026-01-01&date_to=2026-01-31` | 200 — only leads within range | |
| 1.1.18 | Search by contact_name | `GET /crm/leads?search=John` | 200 — leads where contact_name ILIKE "%John%" | |
| 1.1.19 | Search by contact_phone | `GET /crm/leads?search=5551234567` | 200 — leads where contact_phone ILIKE the number | |
| 1.1.20 | Search by contact_email | `GET /crm/leads?search=john@example.com` | 200 — leads where contact_email matches | |
| 1.1.21 | Search by GCLID | `GET /crm/leads?search=CjwKCA...` | 200 — leads where gclid matches | |
| 1.1.22 | Search by lead_id | `GET /crm/leads?search=MANUAL-abc123` | 200 — leads where lead_id matches | |
| 1.1.23 | Search — empty string | `GET /crm/leads?search=` | 200 — no filter applied, all leads returned | |
| 1.1.24 | Search — no match | `GET /crm/leads?search=zzzzzzzzzzzzz` | 200 — empty leads array | |
| 1.1.25 | Combined filters | `GET /crm/leads?status=new&vob_verified=false&search=John` | 200 — intersection of all filters | |
| 1.1.26 | Sort ascending | `GET /crm/leads?sort_by=lead_created_at&sort_order=asc` | 200 — oldest leads first | |
| 1.1.27 | Sort descending (default) | `GET /crm/leads?sort_order=desc` | 200 — newest leads first | |
| 1.1.28 | Sort by contact_name | `GET /crm/leads?sort_by=contact_name` | 200 — leads sorted alphabetically by name | |
| 1.1.29 | Soft-deleted leads excluded | Create lead → soft-delete it → `GET /crm/leads` | 200 — deleted lead NOT in results | |
| 1.1.30 | include_deleted=true | `GET /crm/leads?include_deleted=true` | 200 — deleted leads ARE included | |
| 1.1.31 | No auth token | `GET /crm/leads` without Authorization header | 401 — unauthorized | |
| 1.1.32 | Invalid auth token | `GET /crm/leads` with expired/malformed JWT | 401 — unauthorized | |

### 1.2 GET /crm/leads/deleted — Deleted Leads List

| # | Test | Steps | Expected Result | Status |
|---|------|-------|-----------------|--------|
| 1.2.1 | Default request | `GET /crm/leads/deleted` | 200 — only soft-deleted leads returned | |
| 1.2.2 | No deleted leads exist | Ensure no deleted leads → `GET /crm/leads/deleted` | 200 — empty array, total=0 | |
| 1.2.3 | Pagination | `GET /crm/leads/deleted?page=1&page_size=5` | 200 — max 5 deleted leads | |
| 1.2.4 | page_size > 100 | `GET /crm/leads/deleted?page_size=101` | 422 — validation error (max 100) | |

### 1.3 GET /crm/leads/{lead_id} — Lead Detail

| # | Test | Steps | Expected Result | Status |
|---|------|-------|-----------------|--------|
| 1.3.1 | Valid lead ID | `GET /crm/leads/1` | 200 — full lead detail with all 200+ fields | |
| 1.3.2 | Non-existent lead ID | `GET /crm/leads/999999` | 404 — "Lead not found" | |
| 1.3.3 | Deleted lead (still accessible) | Soft-delete lead 1 → `GET /crm/leads/1` | 200 — lead returned (even though deleted) | |
| 1.3.4 | Legacy column mapping — name | Lead has `name` column set but `contact_name` empty | 200 — `contact_name` populated from legacy `name` | |
| 1.3.5 | Legacy column mapping — phone | Lead has `phone` column set but `contact_phone` empty | 200 — `contact_phone` populated from legacy `phone` | |
| 1.3.6 | PowerDialer enrichment — facebook_lead_id match | Lead has `facebook_lead_id`, matching `PowerDialerLead.meta_lead_id` exists | 200 — contact info enriched from PowerDialerLead (full_name, phone_number, state, facility_name) | |
| 1.3.7 | PowerDialer enrichment — phone match | Lead has contact_phone, matching PowerDialerLead by last-10-digits exists | 200 — enriched from PowerDialerLead | |
| 1.3.8 | PowerDialer enrichment — no match | Lead has no facebook_lead_id and no phone match | 200 — returned as-is, no enrichment | |
| 1.3.9 | Enrichment doesn't overwrite | Lead has contact_name AND matching PowerDialerLead has full_name | 200 — lead's own contact_name preserved, not overwritten | |
| 1.3.10 | Invalid ID type | `GET /crm/leads/abc` | 422 — validation error (not an integer) | |

### 1.4 POST /crm/leads — Create New Lead

| # | Test | Steps | Expected Result | Status |
|---|------|-------|-----------------|--------|
| 1.4.1 | Minimal valid payload | `POST /crm/leads` with `{"lead_source": "manual"}` | 201 — lead created with auto-generated `lead_id` starting with "MANUAL-" | |
| 1.4.2 | Full payload | POST with all optional fields populated | 201 — all fields saved correctly | |
| 1.4.3 | Auto-generated fields | Create lead → check response | `lead_id` = "MANUAL-{12hex}", `is_manual_entry`=true, `lead_score`=0, `is_deleted`=false, timestamps set | |
| 1.4.4 | lead_owner defaults to current user | Create lead without `lead_owner_user_id` | 201 — `lead_owner_user_id` = authenticated user's ID | |
| 1.4.5 | lead_owner explicit override | Create lead with `lead_owner_user_id: 5` | 201 — `lead_owner_user_id` = 5 | |
| 1.4.6 | Missing required field (lead_source) | `POST /crm/leads` with `{}` | 422 — validation error for missing lead_source | |
| 1.4.7 | Default status is "new" | Create lead without `status` field | 201 — `status` = "new" | |
| 1.4.8 | Custom status | Create lead with `status: "qualified"` | 201 — `status` = "qualified" | |
| 1.4.9 | lead_status_flag default | Create lead without `lead_status_flag` | 201 — `lead_status_flag` = "none" | |
| 1.4.10 | lead_status_flag options | Create leads with flag = "red", "yellow", "green", "none" | 201 for each — flag saved correctly | |
| 1.4.11 | Duplicate contact info allowed | Create two leads with same phone/email | 201 for both — no uniqueness constraint | |
| 1.4.12 | Special characters in contact_name | Create lead with name containing `O'Brien`, `José`, emoji | 201 — characters preserved | |
| 1.4.13 | Very long notes | Create lead with 10,000+ character notes | 201 — full notes saved | |
| 1.4.14 | No auth | POST without token | 401 | |

---

## 2. Lead Lifecycle & Status Updates

### 2.1 PATCH /crm/leads/{lead_id}/status — Update Lead

| # | Test | Steps | Expected Result | Status |
|---|------|-------|-----------------|--------|
| 2.1.1 | Update status only | PATCH with `{"status": "qualified"}` | 200 — status updated, `updated_at` refreshed | |
| 2.1.2 | Update contact info | PATCH with `{"contact_name": "Jane", "contact_phone": "5551234567"}` | 200 — contact fields updated | |
| 2.1.3 | Update VOB verified | PATCH with `{"vob_verified": true}` | 200 — vob_verified = true | |
| 2.1.4 | Update admitted | PATCH with `{"admitted": true}` | 200 — admitted = true | |
| 2.1.5 | Update assignment | PATCH with `{"assigned_to_user_id": 2}` | 200 — assigned_to_user_id = 2 | |
| 2.1.6 | Update follow-up | PATCH with `{"next_follow_up_at": "2026-03-01T10:00:00", "follow_up_notes": "Call back"}` | 200 — follow-up fields set | |
| 2.1.7 | Update notes | PATCH with `{"notes": "New note content"}` | 200 — notes replaced | |
| 2.1.8 | Update rate | PATCH with `{"rate": "500.00"}` | 200 — rate saved | |
| 2.1.9 | Update disposition | PATCH with `{"disposition": "Admitted"}` | 200 — disposition saved | |
| 2.1.10 | Update facility assignment | PATCH with `{"facility_id": 3, "facility_name": "Maple Moon"}` | 200 — facility fields set | |
| 2.1.11 | Update closer | PATCH with `{"closer_user_id": 4}` | 200 — closer assigned | |
| 2.1.12 | Update lead_status_flag | PATCH with `{"lead_status_flag": "red"}` | 200 — flag set to red | |
| 2.1.13 | Update is_hotlist | PATCH with `{"is_hotlist": true, "hotlist_note": "High priority"}` | 200 — hotlist fields set | |
| 2.1.14 | Update patient info | PATCH with `{"patient_name": "John Doe", "patient_dob": "1990-01-15", "patient_age": 36, "patient_gender": "M"}` | 200 — patient fields saved | |
| 2.1.15 | Update insurance info | PATCH with `{"insurance_name": "Aetna", "policy_number": "ABC123", "group_id": "GRP456"}` | 200 — insurance fields saved | |
| 2.1.16 | Update clinical info | PATCH with substance_usage, prior_treatment, medical_issues, psych_issues | 200 — clinical fields saved | |
| 2.1.17 | Update travel info | PATCH with travel_type, airport_location, departure_datetime, airline_flight | 200 — travel fields saved | |
| 2.1.18 | Update VOB per-facility checkboxes | PATCH with `{"live_vob_maple_moon": true, "live_vob_wellness_haven": false}` | 200 — per-facility checkboxes saved | |
| 2.1.19 | Update admit alert checkboxes | PATCH with admit_alert facility checkboxes | 200 — checkboxes saved | |
| 2.1.20 | Custom fields — merge, not replace | Lead has `custom_fields: {"a": 1}` → PATCH with `{"custom_fields": {"b": 2}}` | 200 — custom_fields = `{"a": 1, "b": 2}` (merged) | |
| 2.1.21 | Custom fields — override key | Lead has `custom_fields: {"a": 1}` → PATCH with `{"custom_fields": {"a": 99}}` | 200 — custom_fields = `{"a": 99}` (overwritten key) | |
| 2.1.22 | Empty body | PATCH with `{}` | 200 — no changes, `updated_at` still refreshed | |
| 2.1.23 | Non-existent lead | PATCH `/crm/leads/999999/status` | 404 — "Lead not found" | |
| 2.1.24 | Update deleted lead — blocked | Soft-delete lead → PATCH it | 400 — "Cannot update a deleted lead" | |
| 2.1.25 | Multiple fields at once | PATCH with 10+ fields simultaneously | 200 — all fields updated in single transaction | |
| 2.1.26 | Update call_note | PATCH with `{"call_note": "Spoke to patient..."}` | 200 — call_note saved | |
| 2.1.27 | Financial fields | PATCH with deductible, deductible_met, deductible_remaining, copay, coinsurance_percent, oop_met, oop_remaining | 200 — all financial fields saved | |

---

## 3. Bulk Operations

### 3.1 POST /crm/leads/bulk-update

| # | Test | Steps | Expected Result | Status |
|---|------|-------|-----------------|--------|
| 3.1.1 | Update status for 5 leads | POST with `{"lead_ids": [1,2,3,4,5], "updates": {"status": "qualified"}}` | 200 — `updated_count: 5`, no errors | |
| 3.1.2 | Update vob_verified for multiple | POST with `{"lead_ids": [1,2], "updates": {"vob_verified": true}}` | 200 — both leads VOB-verified | |
| 3.1.3 | Update admitted for multiple | POST with `{"lead_ids": [1,2], "updates": {"admitted": true}}` | 200 — both leads marked admitted | |
| 3.1.4 | Update assigned_to for multiple | POST with `{"lead_ids": [1,2], "updates": {"assigned_to_user_id": 3}}` | 200 — all reassigned | |
| 3.1.5 | Append note (add_note) | POST with `{"lead_ids": [1], "updates": {"add_note": "Follow up needed"}}` | 200 — note appended with timestamp `[YYYY-MM-DD HH:MM] Follow up needed` | |
| 3.1.6 | Append note to lead with existing notes | Lead 1 has notes "Old note" → add_note "New note" | 200 — notes = "Old note\n[date] New note" | |
| 3.1.7 | Append note to lead with no notes | Lead has notes=NULL → add_note "First note" | 200 — notes = "[date] First note" | |
| 3.1.8 | Max 100 leads | POST with 100 lead IDs | 200 — all 100 updated | |
| 3.1.9 | Over 100 leads — rejected | POST with 101 lead IDs | 400 — "Maximum 100 leads per bulk update" | |
| 3.1.10 | Zero leads — rejected | POST with `{"lead_ids": [], "updates": {"status": "new"}}` | 400 — "At least 1 lead required" | |
| 3.1.11 | Mixed valid/invalid IDs | POST with `{"lead_ids": [1, 999999], "updates": {"status": "new"}}` | 200 — `updated_count: 1`, `failed_ids: [999999]`, error message included | |
| 3.1.12 | Deleted leads skipped | Soft-delete lead 1 → bulk update [1, 2] | 200 — only lead 2 updated, lead 1 in `failed_ids` | |
| 3.1.13 | All IDs invalid | POST with all non-existent IDs | 200 — `updated_count: 0`, all in `failed_ids` | |
| 3.1.14 | updated_at refreshed | Bulk update → check each lead's updated_at | All updated leads have refreshed `updated_at` | |

### 3.2 DELETE /crm/leads/bulk — Bulk Soft Delete

| # | Test | Steps | Expected Result | Status |
|---|------|-------|-----------------|--------|
| 3.2.1 | Delete 3 leads | DELETE with `{"lead_ids": [1,2,3]}` | 200 — `updated_count: 3` | |
| 3.2.2 | Verify soft delete fields | After bulk delete → check each lead | `is_deleted=true`, `deleted_at` set, `deleted_by_user_id` = current user | |
| 3.2.3 | Over 100 leads — rejected | DELETE with 101 IDs | 400 | |
| 3.2.4 | Already-deleted leads skipped | Lead 1 already deleted → bulk delete [1, 2] | 200 — only lead 2 processed, lead 1 skipped | |
| 3.2.5 | All IDs already deleted | Bulk delete already-deleted IDs | 200 — `updated_count: 0` | |

---

## 4. Soft Delete & Restore

### 4.1 DELETE /crm/leads/{lead_id} — Single Soft Delete

| # | Test | Steps | Expected Result | Status |
|---|------|-------|-----------------|--------|
| 4.1.1 | Delete existing lead | `DELETE /crm/leads/1` | 200 — `{"message": "Lead deleted successfully", "lead_id": 1}` | |
| 4.1.2 | Verify soft delete fields | After delete → fetch lead | `is_deleted=true`, `deleted_at` populated, `deleted_by_user_id` = current user | |
| 4.1.3 | Delete non-existent lead | `DELETE /crm/leads/999999` | 404 — "Lead not found" | |
| 4.1.4 | Delete already-deleted lead | Delete lead 1 twice | 400 — "Lead is already deleted" | |
| 4.1.5 | Deleted lead excluded from list | After delete → `GET /crm/leads` | Deleted lead not in results | |
| 4.1.6 | Deleted lead in deleted list | After delete → `GET /crm/leads/deleted` | Deleted lead appears | |

### 4.2 POST /crm/leads/{lead_id}/restore — Restore Lead

| # | Test | Steps | Expected Result | Status |
|---|------|-------|-----------------|--------|
| 4.2.1 | Restore deleted lead | Delete lead → `POST /crm/leads/1/restore` | 200 — full lead detail returned | |
| 4.2.2 | Verify restore fields | After restore → check lead | `is_deleted=false`, `deleted_at=null`, `deleted_by_user_id=null`, `updated_at` refreshed | |
| 4.2.3 | Restored lead back in list | After restore → `GET /crm/leads` | Lead appears in normal list | |
| 4.2.4 | Restore non-existent lead | `POST /crm/leads/999999/restore` | 404 — "Lead not found" | |
| 4.2.5 | Restore non-deleted lead | `POST /crm/leads/1/restore` (lead not deleted) | 400 — "Lead is not deleted" | |
| 4.2.6 | Full cycle: create → delete → restore → update | Exercise full lifecycle | Each step succeeds, data integrity maintained | |

---

## 5. Call History Endpoints

### 5.1 GET /crm/leads/{lead_id}/calls — Calls for a Lead

| # | Test | Steps | Expected Result | Status |
|---|------|-------|-----------------|--------|
| 5.1.1 | Lead with matching calls | Lead has GCLID, CallLevelData records exist with same GCLID | 200 — list of calls ordered by call_datetime DESC | |
| 5.1.2 | Lead with no GCLID | Lead has no GCLID set | 200 — empty array (not an error) | |
| 5.1.3 | Lead with GCLID but no calls | Lead has GCLID, no matching CallLevelData | 200 — empty array | |
| 5.1.4 | Multiple calls for same GCLID | 3 calls share the same GCLID | 200 — all 3 returned, newest first | |
| 5.1.5 | Non-existent lead | `GET /crm/leads/999999/calls` | 404 — "Lead not found" | |
| 5.1.6 | Call fields present | Check returned call objects | Each has: call_id, gclid, caller_phone, call_datetime, call_duration_seconds, transcript, call_outcome, campaign_id | |

### 5.2 GET /crm/calls — All Calls List

| # | Test | Steps | Expected Result | Status |
|---|------|-------|-----------------|--------|
| 5.2.1 | Default request | `GET /crm/calls` | 200 — up to 100 calls, sorted by call_datetime DESC | |
| 5.2.2 | Filter by call_outcome | `GET /crm/calls?call_outcome=Answered` | 200 — only calls with that outcome | |
| 5.2.3 | Filter by campaign_id | `GET /crm/calls?campaign_id=12345` | 200 — only calls from that campaign | |
| 5.2.4 | Filter by date range | `GET /crm/calls?date_from=2026-01-01&date_to=2026-01-31` | 200 — calls within range | |
| 5.2.5 | Custom limit | `GET /crm/calls?limit=5` | 200 — at most 5 calls | |
| 5.2.6 | Limit > 500 | `GET /crm/calls?limit=501` | 422 — validation error | |
| 5.2.7 | Limit < 1 | `GET /crm/calls?limit=0` | 422 — validation error | |
| 5.2.8 | No calls exist | Empty call table → `GET /crm/calls` | 200 — empty array | |

### 5.3 GET /crm/calls/{call_id} — Call Detail

| # | Test | Steps | Expected Result | Status |
|---|------|-------|-----------------|--------|
| 5.3.1 | Valid call ID | `GET /crm/calls/1` | 200 — full call detail with transcript | |
| 5.3.2 | Non-existent call ID | `GET /crm/calls/999999` | 404 — "Call not found" | |
| 5.3.3 | Call with long transcript | Call has 10,000+ character transcript | 200 — full transcript returned | |
| 5.3.4 | Call with no transcript | Transcript is NULL | 200 — transcript field is null | |

---

## 6. CRM Analytics Endpoints

### 6.1 GET /crm/analytics/overview

| # | Test | Steps | Expected Result | Status |
|---|------|-------|-----------------|--------|
| 6.1.1 | Default request | `GET /crm/analytics/overview` | 200 — total_leads, vob_verified_count, admitted_count, vob_rate, admission_rate, conversion_rate, leads_by_status, leads_by_source, recent_activity_count | |
| 6.1.2 | With date range | `GET /crm/analytics/overview?date_from=2026-01-01&date_to=2026-01-31` | 200 — metrics scoped to date range | |
| 6.1.3 | No leads exist | Empty CRM → request | 200 — all counts = 0, rates = 0, empty dicts | |
| 6.1.4 | Division by zero protection | 0 total leads → check vob_rate, admission_rate | Both = 0.0, no server error | |
| 6.1.5 | recent_activity_count accuracy | Create lead today → check | recent_activity_count includes it (last 7 days) | |
| 6.1.6 | leads_by_status grouping | Leads with statuses "new", "qualified", "admitted" | Dict has correct counts per status | |
| 6.1.7 | leads_by_source grouping | Leads from "google_ads", "manual", "meta" | Dict has correct counts per source | |
| 6.1.8 | NULL status/source excluded | Leads with NULL status or source | Not counted in dicts (no "null" key) | |

### 6.2 GET /crm/analytics/funnel

| # | Test | Steps | Expected Result | Status |
|---|------|-------|-----------------|--------|
| 6.2.1 | Full funnel | `GET /crm/analytics/funnel` | 200 — total_leads, contacted, vob_verified, admitted + 4 conversion rates | |
| 6.2.2 | Funnel percentages | 100 leads, 50 contacted, 20 VOB'd, 5 admitted | lead_to_contact=50%, contact_to_vob=40%, vob_to_admit=25%, lead_to_admit=5% | |
| 6.2.3 | No leads | Empty CRM | 200 — all metrics = 0 | |
| 6.2.4 | Zero contacted | All leads status = "New Lead" | contacted=0, contact_to_vob=0 (division by zero handled) | |
| 6.2.5 | Zero VOB verified | contacted > 0 but vob_verified = 0 | vob_to_admit = 0 (division by zero handled) | |
| 6.2.6 | Date range filter | `GET /crm/analytics/funnel?date_from=2026-01-01&date_to=2026-01-31` | 200 — funnel scoped to date range | |

### 6.3 GET /crm/analytics/campaigns

| # | Test | Steps | Expected Result | Status |
|---|------|-------|-----------------|--------|
| 6.3.1 | Default request | `GET /crm/analytics/campaigns` | 200 — list of campaigns with impressions, clicks, cost, conversions, CTR, conversion_rate, CPA, ROAS | |
| 6.3.2 | Filter by days | `GET /crm/analytics/campaigns?days=30` | 200 — only last 30 days of data | |
| 6.3.3 | Filter by date range | `GET /crm/analytics/campaigns?date_from=2026-01-01&date_to=2026-01-31` | 200 — scoped to range | |
| 6.3.4 | Filter by campaign_ids | `GET /crm/analytics/campaigns?campaign_ids=123,456` | 200 — only those campaigns | |
| 6.3.5 | Sorted by cost DESC | Check response order | Highest-cost campaigns first | |
| 6.3.6 | Zero impressions | Campaign with 0 impressions | CTR = 0 (not NaN or error) | |
| 6.3.7 | Zero clicks | Campaign with 0 clicks | conversion_rate = 0 | |
| 6.3.8 | Zero conversions | Campaign with 0 conversions | cost_per_conversion = null | |
| 6.3.9 | Cost micros conversion | Campaign with cost_micros = 5000000 | cost = 5.00 | |
| 6.3.10 | No campaign data | Empty CampaignPerformance table | 200 — empty list | |

### 6.4 GET /crm/analytics/call-analytics

| # | Test | Steps | Expected Result | Status |
|---|------|-------|-----------------|--------|
| 6.4.1 | Duration by campaign | `GET /crm/analytics/call-analytics` | 200 — avg_duration_seconds, total_calls per campaign | |
| 6.4.2 | Answer rate by hour | Check hourly breakdown | Each hour has total_calls, answered_calls, answer_rate | |
| 6.4.3 | Duration-admission correlation | Check duration buckets | Buckets: "0-60s", "60-180s", "180-300s", "300+" with admission_rate each | |
| 6.4.4 | No calls with duration > 0 | All calls have duration=0 or NULL | 200 — empty arrays for each section | |
| 6.4.5 | Date range filter | With date_from and date_to | 200 — analytics scoped to range | |
| 6.4.6 | Calls with no GCLID match | Calls exist but no CRMEnhancement GCLID matches | Duration-admission correlation has admission_rate=0 | |

### 6.5 GET /crm/analytics/geographic

| # | Test | Steps | Expected Result | Status |
|---|------|-------|-----------------|--------|
| 6.5.1 | State analytics | `GET /crm/analytics/geographic` | 200 — top 50 states by call volume with call metrics + lead/admission data | |
| 6.5.2 | City analytics | Check top_cities | Top 20 cities by call volume | |
| 6.5.3 | State name mapping | State "FL" in data | Returns full name "Florida" | |
| 6.5.4 | No geographic data | No calls or leads with state | 200 — empty arrays | |
| 6.5.5 | Date range filter | With date_from and date_to | 200 — scoped to range | |

---

## 7. Filter Endpoints

| # | Test | Steps | Expected Result | Status |
|---|------|-------|-----------------|--------|
| 7.1 | GET /crm/filters/statuses | `GET /crm/filters/statuses` | 200 — list of unique status strings, NULLs excluded | |
| 7.2 | GET /crm/filters/sources | `GET /crm/filters/sources` | 200 — list of unique lead_source strings, NULLs excluded | |
| 7.3 | GET /crm/filters/call-outcomes | `GET /crm/filters/call-outcomes` | 200 — list of unique call_outcome strings from CallLevelData, NULLs excluded | |
| 7.4 | No data for statuses | Empty CRM | 200 — empty list | |
| 7.5 | No data for sources | Empty CRM | 200 — empty list | |
| 7.6 | No data for outcomes | Empty CallLevelData | 200 — empty list | |

---

## 8. VOB / B.E.N. Eligibility

### 8.1 GET /crm/leads/{lead_id}/ben-eligibility

| # | Test | Steps | Expected Result | Status |
|---|------|-------|-----------------|--------|
| 8.1.1 | Lead with existing ben_patient_id | Lead linked to BenPatient with successful eligibility check | 200 — full eligibility data: coverage, deductibles, OOP, copays, MH/SA specifics, auth info | |
| 8.1.2 | Lead with no ben_patient_id — phone match | Lead has contact_phone matching BenPatient | 200 — patient auto-linked, eligibility returned | |
| 8.1.3 | Lead with no ben_patient_id — PowerDialer phone match | Lead's phone doesn't match but PowerDialerLead phone does | 200 — matched via PowerDialerLead phone | |
| 8.1.4 | Lead with no patient match | No BenPatient matches phone | 200 — `has_eligibility: false` | |
| 8.1.5 | Patient exists but no eligibility check | BenPatient exists but no BenEligibilityCheck records | 200 — `has_eligibility: false`, `total_checks: 0` | |
| 8.1.6 | Patient with failed check | BenEligibilityCheck exists with status != "success" | 200 — `has_eligibility: false` (only successful checks count) | |
| 8.1.7 | Multiple checks — latest returned | Patient has 3 checks, most recent is successful | 200 — latest check data returned | |
| 8.1.8 | Insurance policy lookup | Check has matching BenInsurancePolicy | 200 — member_id and group_number populated from policy | |
| 8.1.9 | No insurance policy for check | BenEligibilityCheck exists but no matching BenInsurancePolicy | 200 — member_id/group_number null | |
| 8.1.10 | Non-existent lead | `GET /crm/leads/999999/ben-eligibility` | 404 | |
| 8.1.11 | Lead with no phone | Lead has no contact_phone at all | 200 — `has_eligibility: false` (can't match) | |
| 8.1.12 | Phone format variations | Lead phone "555-123-4567" vs BenPatient phone "+15551234567" | 200 — matched via last-10-digit extraction | |
| 8.1.13 | Eligibility fields accuracy | Check coverage_status, deductible, OOP, copay, coinsurance values | All values match BenEligibilityCheck record | |
| 8.1.14 | MH/SA specific fields | Check mh_copay, mh_inpatient_days_remaining, sa_copay, sa_detox_days_remaining, residential_days_remaining | Fields populated from check | |
| 8.1.15 | Prior auth fields | Check prior_auth_required, prior_auth_phone | Correct boolean + phone | |
| 8.1.16 | total_checks count | Patient has 5 total checks (2 success, 3 error) | `total_checks: 5` | |

### 8.2 POST /crm/leads/{lead_id}/run-vob-check

| # | Test | Steps | Expected Result | Status |
|---|------|-------|-----------------|--------|
| 8.2.1 | Successful VOB check | POST with valid first_name, last_name, date_of_birth, payer_id, payer_name, member_id | 200 — `success: true`, eligibility results populated | |
| 8.2.2 | Patient created on first check | Lead has no ben_patient_id → run check | New BenPatient created, linked to lead | |
| 8.2.3 | Patient updated on repeat check | Lead already has ben_patient_id → run check | Existing BenPatient updated, new BenEligibilityCheck created | |
| 8.2.4 | Insurance policy created | New member_id for patient | New BenInsurancePolicy created with is_primary=true | |
| 8.2.5 | Insurance policy updated | Same member_id exists for patient | Existing policy updated | |
| 8.2.6 | CRM lead fields synced | After successful check | Lead's vob_verified, vob_status, vob_checked_at, ben_payer_name, ben_plan_name, ben_coverage_status, ben_deductible_remaining, ben_oop_remaining, ben_prior_auth_required all updated | |
| 8.2.7 | Invalid date_of_birth format | POST with `"date_of_birth": "01/15/1990"` | 400 — "Invalid date_of_birth format" (expects YYYY-MM-DD) | |
| 8.2.8 | Valid date format | POST with `"date_of_birth": "1990-01-15"` | 200 — parsed correctly | |
| 8.2.9 | Gender options | POST with gender "M", "F", "U" each | 200 for each | |
| 8.2.10 | Optional subscriber info | POST with subscriber_first_name, subscriber_last_name, subscriber_dob, subscriber_relationship | 200 — subscriber info passed to Stedi | |
| 8.2.11 | Default subscriber_relationship | POST without subscriber_relationship | Defaults to "self" | |
| 8.2.12 | Non-existent lead | POST to `/crm/leads/999999/run-vob-check` | 404 | |
| 8.2.13 | Stedi API failure | Mock/force Stedi API error | 200 — `success: false`, check status="error", error_message populated | |
| 8.2.14 | Missing required fields | POST without first_name | 422 — validation error | |
| 8.2.15 | Multiple checks for same lead | Run 3 checks sequentially for same lead | 3 BenEligibilityCheck records created, latest linked to lead | |
| 8.2.16 | Group number optional | POST without group_number | 200 — check runs without group | |

---

## 9. Meta Leads Webhook

### 9.1 GET /meta-leads/webhook — Verification

| # | Test | Steps | Expected Result | Status |
|---|------|-------|-----------------|--------|
| 9.1.1 | Valid verification | GET with `hub.mode=subscribe&hub.verify_token={correct_token}&hub.challenge=test123` | 200 — returns "test123" as plain text | |
| 9.1.2 | Wrong verify token | GET with incorrect verify_token | 403 | |
| 9.1.3 | Wrong mode | GET with `hub.mode=unsubscribe` | 403 | |
| 9.1.4 | Missing parameters | GET with no query params | 403 | |

### 9.2 POST /meta-leads/webhook — Receive Leads

| # | Test | Steps | Expected Result | Status |
|---|------|-------|-----------------|--------|
| 9.2.1 | Valid lead notification | POST with valid signature, leadgen entry with valid phone | 200 — `{"status": "ok", "leads_processed": 1}`, PowerDialerLead created | |
| 9.2.2 | Signature verification — valid | X-Hub-Signature-256 = sha256=HMAC(body, META_APP_SECRET) | 200 — processed | |
| 9.2.3 | Signature verification — invalid | Wrong signature | 403 — signature mismatch | |
| 9.2.4 | Signature verification — missing header | No X-Hub-Signature-256 header | 403 — missing signature | |
| 9.2.5 | Duplicate lead skipped | Send same meta_lead_id twice | Second time: leads_processed=0, lead not duplicated in DB | |
| 9.2.6 | Phone normalization — valid | Lead with phone "555-123-4567" | Stored as "+15551234567" (E.164) | |
| 9.2.7 | Phone normalization — invalid | Lead with phone "abc" | Skipped, counted in errors | |
| 9.2.8 | Phone normalization — no phone | Lead with no phone field | Skipped, counted in errors | |
| 9.2.9 | Facility determination — form name | Form named "Forward Recovery Leads" | facility_name = "Forward Recovery" | |
| 9.2.10 | Facility determination — page ID | Page ID in PAGE_FACILITY_MAP | Correct facility assigned | |
| 9.2.11 | Lead fields populated | Check created PowerDialerLead | meta_lead_id, form_id, ad_id, adset_id, campaign_id, ad_name, adset_name, campaign_name, form_name, full_name, phone_number, state, created_time, platform, dialer_status="new" | |
| 9.2.12 | Form responses captured | Lead has non-standard form fields | Stored in form_responses JSONB | |
| 9.2.13 | Background tasks triggered | After successful lead creation | ensure_facility_exists and _sync_lead_to_salesforce_background run | |
| 9.2.14 | Multiple leads in one payload | Webhook with 3 leadgen entries | 200 — leads_processed=3 (all created) | |
| 9.2.15 | Race condition handling | Send same lead concurrently (IntegrityError) | Graceful handling — rollback, continue, no 500 | |
| 9.2.16 | Welcome message queued | After new Meta lead created | welcome_message_id populated, message queued for Mac mini fleet | |

---

## 10. Meta Leads Sync & Management

### 10.1 GET /meta-leads/webhook-status

| # | Test | Steps | Expected Result | Status |
|---|------|-------|-----------------|--------|
| 10.1.1 | All configured | All META_ env vars set | `status: "configured"`, all boolean fields true | |
| 10.1.2 | Partially configured | META_ACCESS_TOKEN missing | `status: "not_configured"`, access_token_configured=false | |

### 10.2 GET /meta-leads/forms

| # | Test | Steps | Expected Result | Status |
|---|------|-------|-----------------|--------|
| 10.2.1 | List forms with page_id | `GET /meta-leads/forms?page_id=12345` | 200 — list of lead forms for that page | |
| 10.2.2 | List forms without page_id | `GET /meta-leads/forms` | 200 — forms from DB or empty list | |
| 10.2.3 | Meta API error | Invalid access token | 500 or error message | |

### 10.3 POST /meta-leads/sync — Manual Form Sync

| # | Test | Steps | Expected Result | Status |
|---|------|-------|-----------------|--------|
| 10.3.1 | Sync leads from form | POST with valid form_id, facility_name, days_back=7 | 200 — synced count, duplicates_skipped, errors | |
| 10.3.2 | Duplicate leads skipped | Leads already exist in DB | synced=0, duplicates_skipped=N | |
| 10.3.3 | Days back range | POST with days_back=1 | Only leads from last 24h | |
| 10.3.4 | Days back max | POST with days_back=91 | 422 — validation error (max 90) | |
| 10.3.5 | Welcome messages sent | After sync | New leads get welcome messages queued | |
| 10.3.6 | Facility created if needed | Sync with new facility_name | ensure_facility_exists creates it | |

### 10.4 POST /meta-leads/sync-all — Bulk Sync All Forms

| # | Test | Steps | Expected Result | Status |
|---|------|-------|-----------------|--------|
| 10.4.1 | Sync all accessible pages | POST with `{"days_back": 30}` | 200 — aggregated results per form | |
| 10.4.2 | Filter by page_ids | POST with `{"page_ids": ["123", "456"]}` | 200 — only those pages synced | |
| 10.4.3 | Dry run mode | POST with `{"dry_run": true}` | 200 — counts returned but no DB inserts | |
| 10.4.4 | No accessible pages | Account has no pages | 400 — error message | |
| 10.4.5 | Per-form results | Check response details | Each form has form_id, form_name, page_id, page_name, synced, duplicates, errors | |
| 10.4.6 | SF sync retry | Unmatched SF syncs from last 24h | Retried during bulk sync | |

### 10.5 GET /meta-leads/stats — Webhook Statistics

| # | Test | Steps | Expected Result | Status |
|---|------|-------|-----------------|--------|
| 10.5.1 | Default stats | `GET /meta-leads/stats` | 200 — total_leads, by_facility, by_status, daily_trend | |
| 10.5.2 | Filter by days | `GET /meta-leads/stats?days=7` | 200 — only last 7 days | |
| 10.5.3 | Filter by facility | `GET /meta-leads/stats?facility_name=Forward Recovery` | 200 — only that facility's data | |
| 10.5.4 | No leads | Empty table | 200 — total_leads=0, empty dicts/arrays | |
| 10.5.5 | Days validation | `GET /meta-leads/stats?days=366` | 422 — max 365 | |

### 10.6 POST /meta-leads/backfill-salesforce

| # | Test | Steps | Expected Result | Status |
|---|------|-------|-----------------|--------|
| 10.6.1 | Dry run (default) | POST with `{"dry_run": true}` | 200 — results preview, no SF updates | |
| 10.6.2 | Live run | POST with `{"dry_run": false}` | 200 — SF leads updated with Meta_Lead_ID__c | |
| 10.6.3 | Filter by facility | POST with `{"facility_names": ["Forward Recovery"]}` | Only those facility leads processed | |
| 10.6.4 | Batch size | POST with `{"batch_size": 10}` | Processes 10 at a time with 1s pauses | |
| 10.6.5 | Lead not in SF | PowerDialerLead phone not found in SF | counted in not_found_in_salesforce | |
| 10.6.6 | Lead already has Meta ID in SF | SF record already has Meta_Lead_ID__c | counted in already_has_meta_id, skipped | |
| 10.6.7 | Phone match fallback | Exact Meta_Lead_ID__c not found → phone match | SF lead found by phone and updated | |

---

## 11. Auto Dialer Service

### 11.1 Calling Hours Compliance (TCPA)

| # | Test | Steps | Expected Result | Status |
|---|------|-------|-----------------|--------|
| 11.1.1 | Within calling hours — Eastern | Lead in FL, current ET = 2:00 PM | `is_within_calling_hours("FL", 14)` → true | |
| 11.1.2 | Before calling hours — Eastern | Lead in FL, current ET = 9:00 AM | `is_within_calling_hours("FL", 9)` → false (before 10 AM) | |
| 11.1.3 | After calling hours — Eastern | Lead in FL, current ET = 7:00 PM | `is_within_calling_hours("FL", 19)` → false (after 6 PM) | |
| 11.1.4 | Timezone offset — Pacific | Lead in CA, current ET = 9:00 PM | Local time = 6:00 PM PT → `is_within_calling_hours("CA", 21)` → true (6 PM edge) | |
| 11.1.5 | Timezone offset — Pacific after hours | Lead in CA, current ET = 9:01 PM | Local time = 6:01 PM PT → false | |
| 11.1.6 | Timezone offset — Central | Lead in IL, current ET = 11:00 AM | Local time = 10:00 AM CT → true | |
| 11.1.7 | Timezone offset — Mountain | Lead in CO, current ET = noon | Local time = 10:00 AM MT → true | |
| 11.1.8 | No state provided | State = None | Defaults to Eastern timezone | |
| 11.1.9 | Invalid state code | State = "XX" | Defaults to Eastern timezone | |
| 11.1.10 | Boundary — exactly 10:00 AM local | Lead at start of window | true (inclusive) | |
| 11.1.11 | Boundary — exactly 6:00 PM local | Lead at end of window | Check if inclusive or exclusive (verify in code) | |
| 11.1.12 | Alaska timezone | Lead in AK | Correct -4 hour offset applied | |
| 11.1.13 | Hawaii timezone | Lead in HI | Correct -5 hour offset applied | |

### 11.2 Cadence & Retry Logic

| # | Test | Steps | Expected Result | Status |
|---|------|-------|-----------------|--------|
| 11.2.1 | New lead — first attempt | Fresh lead (attempts=0) | Call placed, attempts incremented to 1 | |
| 11.2.2 | No answer — retry scheduled | Call outcome = no-answer | next_retry_at set based on age-group cadence | |
| 11.2.3 | Max attempts reached | Lead at max_attempts for its age group | Lead NOT called again, moved to final status | |
| 11.2.4 | Age-based cadence — fresh lead | Lead created < 1 hour ago | Higher attempt frequency | |
| 11.2.5 | Age-based cadence — old lead | Lead created > 7 days ago | Lower attempt frequency | |
| 11.2.6 | Voicemail outcome | Call goes to voicemail | Logged as voicemail, retry scheduled | |
| 11.2.7 | Busy outcome | Call gets busy signal | Logged as busy, retry scheduled | |
| 11.2.8 | Failed outcome | Call fails (network error) | Logged as failed, retry scheduled | |

### 11.3 Call Transfer & Rep Interaction

| # | Test | Steps | Expected Result | Status |
|---|------|-------|-----------------|--------|
| 11.3.1 | Answered call — transfer initiated | Lead answers | Transfer message played, call queued | |
| 11.3.2 | WebSocket broadcast — call transferred | Call transferred to rep | Admin dashboard receives real-time event with lead info | |
| 11.3.3 | Rep status broadcast | Rep goes active/idle | broadcast_rep_status event sent | |
| 11.3.4 | Salesforce sync after call | Call completed | Activity logged to SF in background (non-blocking) | |
| 11.3.5 | Dialer pause/resume | Pause dialer → resume | Calls stop/restart correctly | |
| 11.3.6 | Rate limiting | Rapid-fire calls | Rate limit enforced between calls | |

### 11.4 Blocked & DNC

| # | Test | Steps | Expected Result | Status |
|---|------|-------|-----------------|--------|
| 11.4.1 | Lead opts out | Lead says "stop" or similar | dialer_status="blocked", blocked_at set, blocked_reason logged | |
| 11.4.2 | DNC lead not called | Lead with dialer_status="blocked" | Skipped in dialer queue | |
| 11.4.3 | Invalid phone | Lead with malformed phone | Marked as blocked with reason | |

---

## 12. Mac Mini Fleet (iMessage)

### 12.1 Message Sending

| # | Test | Steps | Expected Result | Status |
|---|------|-------|-----------------|--------|
| 12.1.1 | Send message — round robin | Send to any phone | Message sent via device at front of queue, device moved to back | |
| 12.1.2 | Send message — conversation pinning | Send with pinned_device_id=2, device 2 healthy | Message sent via device 2 (not round robin) | |
| 12.1.3 | Conversation pinning — unhealthy device | pinned_device_id=2 but device 2 unhealthy | Falls back to round robin | |
| 12.1.4 | Geographic routing — state match | Lead in FL, device 3 is FL | Message sent via device 3 | |
| 12.1.5 | Geographic routing — closest device | Lead in GA (no exact state match) | Closest device by lat/lon used | |
| 12.1.6 | Geographic routing disabled | use_geographic_routing=false | Pure round robin | |
| 12.1.7 | Device failure — retry next | Device 1 SSH fails | Retries with device 2, device 1 moved to back | |
| 12.1.8 | All devices fail | All 4 devices fail SSH | MacMiniAllDevicesFailedError raised | |
| 12.1.9 | Max retries respected | max_retries=2, devices 1 and 2 fail, device 3 healthy | Only tries 2 devices, fails (doesn't try device 3) | |
| 12.1.10 | Media URL support | Send with media_url | Media included in iMessage | |
| 12.1.11 | Return data accuracy | Successful send | Returns device_id, from_phone, message_id, status, routing_type, device_state, distance_miles | |
| 12.1.12 | No devices configured | MAC_MINI_ENABLED=false or no devices | MacMiniFleetError raised | |

### 12.2 Device Queue Rotation

| # | Test | Steps | Expected Result | Status |
|---|------|-------|-----------------|--------|
| 12.2.1 | Initial queue order | Start fleet | Queue = [1, 2, 3, 4] | |
| 12.2.2 | After successful send | Device 1 sends | Queue = [2, 3, 4, 1] | |
| 12.2.3 | After failed send | Device 1 fails, device 2 succeeds | Queue = [3, 4, 1, 2] | |
| 12.2.4 | Concurrent sends — lock | Two messages sent simultaneously | Queue lock prevents race condition | |

### 12.3 Message Polling (Incoming)

| # | Test | Steps | Expected Result | Status |
|---|------|-------|-----------------|--------|
| 12.3.1 | Read incoming messages | Device 1 has new iMessages | read_messages_db returns messages with rowid, text, phone_number, date | |
| 12.3.2 | Apple epoch conversion | Raw timestamp from SQLite | Correctly converted from Apple epoch (nanoseconds since 2001-01-01) | |
| 12.3.3 | Polling since timestamp | Poll with since=5min ago | Only messages after that time returned | |
| 12.3.4 | No new messages | No messages since last poll | Returns empty list | |
| 12.3.5 | SSH connection failure | Device unreachable | Returns empty list or error, device marked unhealthy | |

### 12.4 Health Checks

| # | Test | Steps | Expected Result | Status |
|---|------|-------|-----------------|--------|
| 12.4.1 | Healthy device | Device responds to SSH echo | is_healthy=true, last_health_check updated | |
| 12.4.2 | Unhealthy device | Device SSH times out | is_healthy=false | |
| 12.4.3 | Fleet status | GET fleet status | enabled, total_devices, healthy_devices, rotation_queue, per-device stats | |
| 12.4.4 | Device stats tracking | After several sends | total_messages_sent, failed_attempts, last_used_at accurate | |

---

## 13. Salesforce Integration

### 13.1 Authentication

| # | Test | Steps | Expected Result | Status |
|---|------|-------|-----------------|--------|
| 13.1.1 | JWT Bearer auth success | Valid CONSUMER_KEY + USERNAME + PRIVATE_KEY | Access token returned, cached | |
| 13.1.2 | Token caching | Call get_access_token twice within 2h | Second call returns cached token (no API call) | |
| 13.1.3 | Token refresh | Call after 2h expiry | New token fetched | |
| 13.1.4 | Config missing | CONSUMER_KEY not set | SalesforceAPIError raised | |
| 13.1.5 | Invalid private key | Malformed key | JWT signing error | |
| 13.1.6 | is_salesforce_configured | All SF env vars set | Returns true | |
| 13.1.7 | is_salesforce_configured — missing vars | One env var missing | Returns false | |

### 13.2 Phone Number Normalization

| # | Test | Steps | Expected Result | Status |
|---|------|-------|-----------------|--------|
| 13.2.1 | Standard 10-digit | "5551234567" | Variants: original, "+15551234567", "5551234567", "(555) 123-4567" | |
| 13.2.2 | E.164 format input | "+15551234567" | All variants generated | |
| 13.2.3 | Formatted input | "(555) 123-4567" | Digits extracted, variants generated | |
| 13.2.4 | Short number | "1234" | Returns what it can, doesn't crash | |

### 13.3 Lead Sync

| # | Test | Steps | Expected Result | Status |
|---|------|-------|-----------------|--------|
| 13.3.1 | Find lead by cached SF ID | Lead has salesforce_lead_id set | Returns cached ID immediately (no API call) | |
| 13.3.2 | Find lead by phone + facility | Lead phone matches SF record with facility | SF Lead ID returned and cached | |
| 13.3.3 | Find lead by phone only (fallback) | No facility match → phone-only search | Most recent SF lead returned | |
| 13.3.4 | Lead not in SF | Phone not found in SF | Returns None | |
| 13.3.5 | Activity logging | Dialer call completes | SF Task created with call details | |
| 13.3.6 | Status sync to SF | Lead status changes in CRM | SF Lead status updated | |
| 13.3.7 | Non-blocking on SF failure | SF API returns 500 | Error logged, dialer NOT interrupted | |
| 13.3.8 | clean_meta_lead_id | Input "l:12345" | Returns "12345" (strips "l:" prefix) | |
| 13.3.9 | meta_lead_id_variants | Input "12345" | Returns ["12345", "l:12345"] | |

---

## 14. Email Service

| # | Test | Steps | Expected Result | Status |
|---|------|-------|-----------------|--------|
| 14.1 | send_email — success | Valid to_email, subject, body_html | Email delivered via SMTP, returns true | |
| 14.2 | send_email — invalid address | to_email = "not-an-email" | Returns false, error logged | |
| 14.3 | send_email — SMTP down | SMTP server unreachable | Returns false, error logged (no crash) | |
| 14.4 | send_bulk_email | 5 recipients | Returns {"success": 5, "failed": 0} | |
| 14.5 | send_bulk_email — partial failure | 3 valid, 2 invalid recipients | Returns {"success": 3, "failed": 2, "failed_emails": [...]} | |
| 14.6 | send_campaign_alert_email | Valid alert data | Formatted HTML email with metrics, comparison, CTA link | |
| 14.7 | send_weekly_digest_email | Valid weekly data | HTML email with 4 metric cards (spend, conversions, ROAS, clicks) | |
| 14.8 | send_verification_email | Valid user email | Email with verification link (24h expiry) | |
| 14.9 | send_password_reset_email | Valid user email | Email with reset link (1h expiry) | |
| 14.10 | send_password_changed_email | Valid user email | Confirmation email sent | |
| 14.11 | HTML + plain text | Send email with both | Both MIME parts present | |
| 14.12 | TLS connection | Check SMTP handshake | TLS established on port 587 | |

---

## 15. Frontend — CRM Page UI

### 15.1 Tab Navigation

| # | Test | Steps | Expected Result | Status |
|---|------|-------|-----------------|--------|
| 15.1.1 | Default tab | Load CRM page | "Google Ads Leads" tab active by default | |
| 15.1.2 | Switch to Meta Ads tab | Click "Meta Ads Leads" tab | Meta leads loaded, Google Ads leads hidden | |
| 15.1.3 | Switch back to Google Ads | Click "Google Ads Leads" tab | Google Ads leads reloaded | |
| 15.1.4 | Tab state persistence | Switch tab → apply filter → switch back | Previous tab's filters preserved | |

### 15.2 Google Ads Filters

| # | Test | Steps | Expected Result | Status |
|---|------|-------|-----------------|--------|
| 15.2.1 | Search input | Type "John" in search box | Results filter after 300ms debounce | |
| 15.2.2 | Status dropdown | Select "qualified" from status dropdown | Only qualified leads shown | |
| 15.2.3 | Campaign dropdown | Select a campaign | Only that campaign's leads shown | |
| 15.2.4 | VOB verified toggle | Toggle ON | Only VOB-verified leads shown | |
| 15.2.5 | Admitted toggle | Toggle ON | Only admitted leads shown | |
| 15.2.6 | Date range picker | Select Jan 1 – Jan 31 | Only leads in that range shown | |
| 15.2.7 | Clear all filters | Click "Clear All" | All filters reset, full lead list shown | |
| 15.2.8 | Active filter count | Apply 3 filters | Badge shows "3" next to filters | |
| 15.2.9 | Combined filters | Search + Status + Campaign + Date range | Intersection of all filters applied | |

### 15.3 Meta Ads Filters

| # | Test | Steps | Expected Result | Status |
|---|------|-------|-----------------|--------|
| 15.3.1 | Search input | Type phone number in search | Meta leads filtered by phone | |
| 15.3.2 | Dialer status dropdown | Select "new" | Only new dialer status leads shown | |
| 15.3.3 | State dropdown | Select "FL" | Only Florida leads shown | |
| 15.3.4 | Campaign dropdown | Select campaign | Only that campaign's leads | |
| 15.3.5 | Date range picker | Select date range | Leads filtered by created_time | |

### 15.4 Lead Table & Pagination

| # | Test | Steps | Expected Result | Status |
|---|------|-------|-----------------|--------|
| 15.4.1 | Table columns displayed | Load CRM page | All expected columns visible (ID, name, phone, status, source, date, etc.) | |
| 15.4.2 | Click lead row | Click on a lead | Navigates to lead detail view | |
| 15.4.3 | Pagination controls | Click "Next" | Page 2 loads, "Previous" becomes active | |
| 15.4.4 | Page size selector | Change to 100 per page | 100 leads shown, pagination updates | |
| 15.4.5 | Jump to page | Enter page number and submit | Correct page loaded | |
| 15.4.6 | Total count display | Load page | "Showing X-Y of Z leads" displayed | |
| 15.4.7 | Empty state | No leads match filters | Empty state message shown | |

### 15.5 Bulk Selection & Operations

| # | Test | Steps | Expected Result | Status |
|---|------|-------|-----------------|--------|
| 15.5.1 | Select single lead | Click checkbox on one lead | Lead selected, bulk toolbar appears | |
| 15.5.2 | Select all on page | Click "Select All" | All visible leads selected | |
| 15.5.3 | Deselect all | Click "Clear Selection" | All deselected, toolbar hidden | |
| 15.5.4 | Bulk status change | Select 3 leads → change status to "qualified" | All 3 updated, confirmation shown | |
| 15.5.5 | Bulk VOB mark | Select leads → mark VOB verified | All selected leads updated | |
| 15.5.6 | Bulk delete | Select leads → click Delete → confirm | Leads soft-deleted, removed from list | |
| 15.5.7 | Bulk delete — cancel | Select leads → click Delete → cancel | Nothing deleted | |
| 15.5.8 | Bulk edit modal | Select leads → click "Bulk Edit" | Modal opens with update fields | |

### 15.6 Create Lead Modal

| # | Test | Steps | Expected Result | Status |
|---|------|-------|-----------------|--------|
| 15.6.1 | Open modal | Click "Create Lead" button | Modal opens with form fields | |
| 15.6.2 | Submit with minimum fields | Fill lead_source only → submit | Lead created, modal closes, list refreshes | |
| 15.6.3 | Submit with all fields | Fill every field → submit | Lead created with all data | |
| 15.6.4 | Validation — required field | Submit without lead_source | Validation error shown | |
| 15.6.5 | Cancel | Fill fields → click Cancel | Modal closes, no lead created | |

### 15.7 KPI Cards (Google Ads)

| # | Test | Steps | Expected Result | Status |
|---|------|-------|-----------------|--------|
| 15.7.1 | Cards displayed | Load CRM page | 4 KPI cards visible: Total Leads, VOB Rate, Admission Rate, Conversion Rate | |
| 15.7.2 | Values match API | Compare card values to /crm/analytics/overview response | Values match | |
| 15.7.3 | Percentage formatting | VOB rate = 0.25 | Displayed as "25%" | |
| 15.7.4 | Zero state | No leads | All cards show "0" or "0%" | |

---

## 16. Frontend — Lead Detail View

| # | Test | Steps | Expected Result | Status |
|---|------|-------|-----------------|--------|
| 16.1 | Load lead detail | Click lead in table | Full lead detail page loads with all sections | |
| 16.2 | Contact info section | View contact section | Name, phone, email, address displayed | |
| 16.3 | Inline edit — contact name | Click edit on name → change → save | Name updated via PATCH, UI refreshes | |
| 16.4 | Inline edit — cancel | Click edit → change → cancel | Original value restored | |
| 16.5 | Status dropdown | Change status from "new" to "qualified" | PATCH sent, status updated | |
| 16.6 | VOB toggle | Toggle VOB verified on | PATCH sent, vob_verified=true | |
| 16.7 | Admitted toggle | Toggle admitted on | PATCH sent, admitted=true | |
| 16.8 | Notes section | Add text to notes → save | Notes updated/appended | |
| 16.9 | Patient info section | Fill patient_name, patient_dob, etc. → save | Patient fields saved | |
| 16.10 | Insurance section | Fill insurance_name, policy_number, etc. → save | Insurance fields saved | |
| 16.11 | Clinical section | Fill substance_usage, prior_treatment → save | Clinical fields saved | |
| 16.12 | Travel section | Fill travel_type, airport → save | Travel fields saved | |
| 16.13 | Facility checkboxes | Check "live_vob_maple_moon" → save | Checkbox saved | |
| 16.14 | Call history tab | Click calls tab | Calls for this lead listed (matched by GCLID) | |
| 16.15 | No calls for lead | Lead has no GCLID or no matching calls | "No calls found" message | |
| 16.16 | Run VOB Check button | Click "Run VOB Check" | RunVobCheckModal opens | |
| 16.17 | VOB Check modal — fill and submit | Enter patient + insurance info → submit | Check runs, results displayed, lead fields updated | |
| 16.18 | VOB Check modal — validation | Submit without required fields | Validation errors shown | |
| 16.19 | B.E.N. eligibility display | Lead has eligibility data | Coverage, deductibles, OOP, copays displayed | |
| 16.20 | Collapsible sections | Click section header | Section expands/collapses | |
| 16.21 | Lead status flag visual | Lead has flag="red" | Red indicator visible | |
| 16.22 | Hotlist indicator | Lead is_hotlist=true | Hotlist badge or indicator shown | |
| 16.23 | Delete from detail view | Click delete → confirm | Lead soft-deleted, redirected to list | |
| 16.24 | Assignment dropdown | Assign to different user | assigned_to_user_id updated | |
| 16.25 | Follow-up scheduling | Set next_follow_up_at date/time | Follow-up saved, visible in UI | |

---

## 17. Cross-Cutting / Edge Cases

### 17.1 Authentication & Authorization

| # | Test | Steps | Expected Result | Status |
|---|------|-------|-----------------|--------|
| 17.1.1 | All CRM endpoints require auth | Hit any /crm/* endpoint without JWT | 401 on every endpoint | |
| 17.1.2 | Expired JWT | Use token past ACCESS_TOKEN_EXPIRE_MINUTES | 401 | |
| 17.1.3 | Malformed JWT | Use corrupted token string | 401 | |
| 17.1.4 | Valid JWT — access granted | Use fresh, valid token | 200 on all endpoints | |

### 17.2 Data Integrity

| # | Test | Steps | Expected Result | Status |
|---|------|-------|-----------------|--------|
| 17.2.1 | Transaction rollback on error | Force DB error during bulk update | Entire transaction rolled back, no partial updates | |
| 17.2.2 | Concurrent lead updates | Two users update same lead simultaneously | No data corruption, last write wins (or conflict detection) | |
| 17.2.3 | Concurrent bulk operations | Two bulk updates with overlapping lead IDs | Both complete, no duplicate side effects | |
| 17.2.4 | Unicode handling | Save lead with Japanese/Arabic/emoji text | Stored and retrieved correctly | |
| 17.2.5 | Very long field values | 50,000 character notes field | Saved and retrieved without truncation | |
| 17.2.6 | NULL vs empty string | Update field to "" vs null | Correct value stored (distinction preserved) | |
| 17.2.7 | Numeric precision | Financial fields with cents (e.g., $1234.56) | No floating-point precision loss | |
| 17.2.8 | JSONB custom_fields | Nested objects, arrays, special chars in JSONB | All stored and retrieved correctly | |

### 17.3 Performance

| # | Test | Steps | Expected Result | Status |
|---|------|-------|-----------------|--------|
| 17.3.1 | Large lead list | 10,000+ leads → `GET /crm/leads?page_size=50` | Response in < 2 seconds | |
| 17.3.2 | Analytics with large dataset | 10,000+ leads → `GET /crm/analytics/overview` | Response in < 5 seconds | |
| 17.3.3 | Geographic analytics | Large call dataset → `GET /crm/analytics/geographic` | Response in < 5 seconds | |
| 17.3.4 | Bulk update 100 leads | Bulk update max batch | Completes in < 10 seconds | |
| 17.3.5 | Search performance | Search across 10,000+ leads | Response in < 3 seconds | |

### 17.4 Error Handling

| # | Test | Steps | Expected Result | Status |
|---|------|-------|-----------------|--------|
| 17.4.1 | Database connection failure | Kill DB connection → hit any endpoint | 500 with error message (not stack trace) | |
| 17.4.2 | Redis connection failure | Kill Redis → trigger Celery task | Task fails gracefully, error logged | |
| 17.4.3 | External API timeout — Stedi | Stedi API hangs for 30s+ | VOB check returns error, doesn't block server | |
| 17.4.4 | External API timeout — Meta | Meta API hangs | Webhook/sync returns partial results + errors | |
| 17.4.5 | External API timeout — Salesforce | SF API hangs | Non-blocking, dialer continues | |
| 17.4.6 | Mac Mini SSH timeout | SSH connection hangs beyond MAC_MINI_SSH_TIMEOUT | Retries next device, error logged | |
| 17.4.7 | Malformed request body | Send invalid JSON to POST endpoints | 422 — validation error with field details | |
| 17.4.8 | SQL injection attempt | Search field: `'; DROP TABLE crm_enhancement; --` | Sanitized by ORM, no injection | |
| 17.4.9 | XSS in lead fields | Save `<script>alert('xss')</script>` in notes | Stored as-is but rendered safely in frontend | |

### 17.5 Integration End-to-End Flows

| # | Test | Steps | Expected Result | Status |
|---|------|-------|-----------------|--------|
| 17.5.1 | Meta lead → CRM → VOB → Admitted | 1. Meta webhook creates lead 2. Lead appears in CRM 3. Run VOB check 4. Mark admitted | Full pipeline works end-to-end | |
| 17.5.2 | Meta lead → Welcome message | 1. Meta webhook creates lead 2. Welcome iMessage sent via Mac mini | Lead has welcome_message_sent_at populated | |
| 17.5.3 | Meta lead → Auto dialer → Transfer | 1. Meta lead created 2. Dialer calls lead 3. Lead answers 4. Transferred to rep | WebSocket event, SF activity logged, status updated | |
| 17.5.4 | Google Ads lead → Call match → CRM | 1. Google Ads lead with GCLID 2. CTM call with same GCLID 3. View lead in CRM | Call history shows under lead detail | |
| 17.5.5 | Lead → SF sync → Update → SF update | 1. Create lead 2. SF sync runs 3. Update lead status 4. Check SF | SF record reflects CRM changes | |
| 17.5.6 | Bulk sync → Welcome messages | 1. POST /meta-leads/sync-all 2. Check new leads | All new leads get welcome messages queued | |
| 17.5.7 | Delete → Restore → Update | 1. Delete lead 2. Restore lead 3. Update status | Full cycle completes, all fields correct | |
| 17.5.8 | VOB check → CRM fields updated | 1. Run VOB check with valid insurance 2. Check lead detail | vob_verified, ben_* fields all populated | |
| 17.5.9 | Analytics reflect real-time changes | 1. Create 5 leads 2. Mark 3 admitted 3. Check analytics | total_leads=5, admitted_count=3, admission_rate=60% | |
| 17.5.10 | Geographic analytics after calls | 1. Insert calls for FL and CA 2. GET geographic analytics | FL and CA appear in state breakdown with correct metrics | |

---

## Appendix: Test Data Requirements

To run these tests, ensure the following test data exists:

| Data | Minimum Count | Notes |
|------|--------------|-------|
| CRMEnhancement leads | 20+ | Mix of statuses, sources, campaigns, some with GCLID |
| PowerDialerLead records | 10+ | Mix of dialer statuses, facilities, states |
| CallLevelData records | 10+ | Mix of outcomes, durations, matching GCLIDs |
| CampaignPerformance records | 5+ | Mix of campaigns with impressions, clicks, conversions |
| BenPatient records | 3+ | Some linked to leads, some not |
| BenEligibilityCheck records | 5+ | Mix of success/error statuses |
| BenInsurancePolicy records | 3+ | Linked to patients |
| User accounts | 3+ | For assignment and auth testing |
| Facility records | 3+ | With transfer numbers |
| Mac Mini devices | 4 | All configured and healthy |

---

**Total Test Cases: 250+**
**Last Updated:** 2026-02-11
