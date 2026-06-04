# B.E.N. (Benefits Eligibility Navigator) — Workflow Audit

*Audit date: 2026-05-27. Branch: `feat/ben-verifications-search`.*

This document explains how the B.E.N. verification tool actually works end-to-end:
intake → payer routing → Stedi 270/271 → parsing → persistence → UI. It calls out
the BCBS-family code paths in detail because BCBS is structurally different from
every other payer family we touch, and almost every "data discrepancy" report
we've gotten in 2026 traces back to one of three BCBS-specific failure modes
(routing, BlueCard hub thin responses, and ASO trust plans).

The intended reader is somebody who needs to debug a "the numbers don't match"
ticket without re-reading 4,000 lines of `stedi_service.py` first.

---

## 1. Architecture at a glance

```
┌────────────────────────────────────────────────────────────────────────────┐
│                              B.E.N. Frontend                               │
│      Front_End_UI/clearpath-ui/src/pages/BEN.tsx + components/ben/*        │
│   (payer search dropdown, patient/policy forms, run-VOB modal, list,       │
│    detail page with Your Coverage / VOB Details / Benefits / Notes tabs)   │
└──────────────────────────────────┬─────────────────────────────────────────┘
                                   │ HTTPS + JWT (RLS-scoped)
                                   ▼
┌────────────────────────────────────────────────────────────────────────────┐
│                       app/routes/ben/ (FastAPI routers)                    │
│  patients.py · payers.py · eligibility.py · imports.py · widget.py         │
│  team.py · analytics.py · exports.py · helpers.py                          │
└──────────────────────────────────┬─────────────────────────────────────────┘
                                   │
              ┌────────────────────┼─────────────────────┐
              ▼                    ▼                     ▼
   ┌───────────────────┐ ┌──────────────────┐ ┌──────────────────────┐
   │ stedi_service.py  │ │ smart_payer_     │ │ insurance_           │
   │  build/check 270  │ │   service.py     │ │   normalizer.py      │
   │  parse_response   │ │  payer search +  │ │  free-text payer →   │
   │  extract_benefits │ │  BCBS prefix     │ │  canonical + Stedi   │
   │  ASO detection    │ │  resolution      │ │  trading-partner ID  │
   └─────────┬─────────┘ └──────────────────┘ └──────────────────────┘
             │                                          
             ▼                                          
   ┌──────────────────────────────────────────────────────────┐
   │  Stedi Healthcare API  (X12 270/271 over JSON)           │
   │  https://healthcare.us.stedi.com/2024-04-01/...          │
   │  ── single vendor; no per-payer adapter                  │
   └──────────────────────────────────────────────────────────┘
             │
             ▼
   ┌──────────────────────────────────────────────────────────┐
   │  PostgreSQL — shared with CPTS + Meta Pipeline           │
   │  Core tables:                                            │
   │    ben_patients              · ben_insurance_policies    │
   │    ben_eligibility_checks    · ben_benefits              │
   │    ben_payers                · ben_check_notes           │
   │    ben_check_history         · bcbs_prefix_mappings      │
   │  All PHI columns encrypted (Fernet) + HMAC hash columns. │
   └──────────────────────────────────────────────────────────┘
```

**One vendor (Stedi), no per-payer adapter.** Everything we do per-payer is
*post-processing* on the JSON Stedi returns. There is no "Aetna client" or
"BCBS client" code path; there's only `StediService` plus a normalizer, a
payer-search helper, and a pile of conditional logic in `parse_response`.

---

## 2. Data model

### 2.1 Core tables

All defined in `app/models/sqlalchemy_models.py`.

| Table | Purpose | Key links |
|---|---|---|
| `ben_patients` | Person being verified. PHI (`first_name`, `last_name`, `date_of_birth`, `phone`, `email`, `address_*`) is Fernet-encrypted on disk; HMAC-SHA256 hash columns (`first_name_hash`, `dob_hash`, etc.) are indexed for lookup-without-decrypt. | `organization_id` (RLS tenant), optional `lead_id` (CRM cross-link) |
| `ben_insurance_policies` | Card data for a patient. `member_id`, `group_number`, `plan_name`, `plan_type`, subscriber fields — all encrypted. | `patient_id` FK, `payer_id` FK → `ben_payers.id`, plus free-text `payer_name` |
| `ben_eligibility_checks` | One row per Stedi 270/271 round-trip. ~350 columns. Stores the raw `request_payload` and `response_payload` (encrypted JSON) **plus** ~120 flattened summary columns for fast queries. | `patient_id`, `policy_id`, `requested_by` (User) |
| `ben_benefits` | Normalized per-EB-segment rows extracted from each 271. Used for the VOB Details table drill-down. | `check_id` |
| `ben_payers` | Static payer directory (Stedi trading-partner IDs + display names). | Referenced by `ben_insurance_policies.payer_id` |
| `bcbs_prefix_mappings` | **Learned** alpha-prefix → home-plan map (populated from BlueCard 271 `administered_by` fields). | Keyed by 3-char prefix |
| `ben_check_notes` | Free-form notes a rep can leave on a check. | `check_id` |
| `ben_check_history` | Audit trail of status / assignment changes. | `check_id` |

### 2.2 Summary-column anatomy on `ben_eligibility_checks`

The check row carries the parsed verdict in three layers:

```
┌─ Coverage verdict ────────────────────────────────────────┐
│ is_active           (true / false / null)                 │
│ coverage_status     "Active" | "Inactive" | "Mixed —      │
│                     please verify manually" | "Unknown" | │
│                     "Active (General)" | "Payer Rejected" │
│ matched_plan_status raw matcher outcome                   │
│ matched_plan_details plan that matched the entered policy │
│ other_active_plans  JSON list of other Active plans       │
│ is_aso              true when self-insured-trust pattern  │
│ payer_error_code    AAA code if payer rejected            │
│ payer_error_description / _resolution / _location         │
└───────────────────────────────────────────────────────────┘

┌─ Plan identity ───────────────────────────────────────────┐
│ plan_name           plan_type            plan_begin_date  │
│ plan_end_date       plan_number          plan_description │
│ plan_network_id     plan_network_description              │
│ group_number_from_response · group_name · eligibility_*   │
└───────────────────────────────────────────────────────────┘

┌─ Subscriber / dependent / payer (from 271) ───────────────┐
│ subscriber_name · _member_id · _group_number · _address   │
│ subscriber_dob_from_response · _gender · _phone · _email  │
│ dependent_name · _relationship · _dob · _address          │
│ payer_name_from_response · payer_id_from_response         │
│ payer_contact_info (jsonb)                                │
│ administered_by_name · administered_by_id                 │
└───────────────────────────────────────────────────────────┘

┌─ Financials — INN ─┬─ Financials — OON ──────────────────┐
│ ind_deductible_*   │ ind_deductible_oon_*                │
│ fam_deductible_*   │ fam_deductible_oon_*                │
│ ind_oop_*          │ ind_oop_oon_*                       │
│ fam_oop_*          │ fam_oop_oon_*                       │
│ copay_amount       │ copay_oon_amount                    │
│ coinsurance_percent│ coinsurance_oon_percent             │
└────────────────────┴─────────────────────────────────────┘

┌─ Behavioral-health specific ──────────────────────────────┐
│ mh_copay · mh_coinsurance_percent · mh_inpatient_days_*   │
│ mh_outpatient_visits_* (and _oon variants of all)         │
│ sa_copay · sa_coinsurance_percent · sa_inpatient_days_*   │
│ sa_detox_days_* (and _oon variants of all)                │
│ residential_days_* · residential_copay · _coinsurance     │
│ php_days_* · php_copay · iop_days_* · iop_copay           │
└───────────────────────────────────────────────────────────┘

┌─ Hospital / ER / urgent care / pharmacy ──────────────────┐
│ hospital_inpatient_copay · _coinsurance                   │
│ hospital_outpatient_copay · _coinsurance                  │
│ urgent_care_copay · er_copay                              │
│ pharmacy_deductible · pharmacy_deductible_remaining       │
│ rx_generic_copay · rx_brand_copay · rx_specialty_copay    │
│ rx_mail_order_copay                                       │
│ pbm_name · pbm_phone · pbm_member_id                      │
└───────────────────────────────────────────────────────────┘

┌─ Carve-outs (behavioral health vendor handled separately) ┐
│ mh_carveout_name · _phone · _member_id                    │
│ sa_carveout_name · _phone · _member_id                    │
└───────────────────────────────────────────────────────────┘

┌─ Authorization + HMO / EPO affiliation flags ─────────────┐
│ prior_auth_required · prior_auth_phone · referral_required│
│ provider_affiliation_status ("affiliated"|"non_affiliated")│
│ plan_is_hmo_like (HM/HN/EP)                               │
│ non_affiliated_remap_applied                              │
└───────────────────────────────────────────────────────────┘

┌─ Stedi + COB ─────────────────────────────────────────────┐
│ stedi_eligibility_search_id · stedi_trace_id              │
│ cob_indicator · other_insurance_info                      │
└───────────────────────────────────────────────────────────┘
```

**Why so many columns.** The 271 response is hierarchical; if you stored only the
raw JSON you couldn't write `WHERE coverage_status='Active' AND plan_type='PPO'`
without an unindexed JSONB scan. The denormalization is the price of a workable
list view + dashboard analytics.

---

## 3. End-to-end happy path

```
                     ┌─────────────────────────────────┐
                     │  User opens "New Verification"  │
                     │   in BEN.tsx                    │
                     └─────────────┬───────────────────┘
                                   │
                                   ▼
   ┌────────────────────────────────────────────────────────┐
   │ Search payer  →  /ben/payers/search?q=...&state=...    │
   │                                                        │
   │  payers.py calls SmartPayerService.search_payers()     │
   │   ├─ insurance_normalizer._EXACT_MAP first             │
   │   │  (relabels Stedi displayName → marketing brand,    │
   │   │   promotes to position 0, confidence=90)           │
   │   └─ Stedi /payers/search as fallback                  │
   └────────────────────────┬───────────────────────────────┘
                            │
                            ▼
   ┌────────────────────────────────────────────────────────┐
   │ User fills patient + policy form, hits "Run VOB"       │
   │   POST /ben/eligibility/check                          │
   └────────────────────────┬───────────────────────────────┘
                            │
                            ▼
   ┌────────────────────────────────────────────────────────┐
   │ eligibility.py · check_eligibility() — orchestrator    │
   │                                                        │
   │  1. Load BenPatient + BenInsurancePolicy from DB       │
   │  2. Load facility info from current User               │
   │     (provider_name / provider_npi / provider_taxonomy) │
   │  3. Create BenEligibilityCheck row, status='pending'   │
   │  4. ── PAYER ROUTING (see §4) ──                       │
   │  5. StediService.check_eligibility() async POST 270    │
   │  6. ── PARSING & RETRIES (see §5) ──                   │
   │     a. parse_response()                                │
   │     b. _maybe_bluecard_hub_retry()                     │
   │     c. _maybe_fep_dependent_retry()                    │
   │     d. _maybe_bh_carveout_retry()                      │
   │  7. extract_benefits() → ben_benefits rows             │
   │  8. build_summary_json()                               │
   │  9. Persist ~120 summary cols + raw payloads on check  │
   │ 10. Sync to crm_vob_records (vob_status_service)       │
   │ 11. Return EligibilityCheckResponse to UI              │
   └────────────────────────┬───────────────────────────────┘
                            │
                            ▼
   ┌────────────────────────────────────────────────────────┐
   │ UI re-renders check detail page; user sees             │
   │ Your Coverage / VOB Details / Benefits / Notes tabs    │
   └────────────────────────────────────────────────────────┘
```

Key implementation file: `app/routes/ben/eligibility.py:406` (`check_eligibility`).
The function is ~700 lines because steps 4 / 6 / 9 are each substantial — that's
where the BCBS-specific logic lives.

---

## 4. Payer routing (where BCBS gets special)

For most payers, routing is trivial: the user picks a payer from the search
dropdown, we store the Stedi trading-partner ID on `policies.payer_id`, and
that ID goes straight into the 270 `tradingPartnerServiceId`.

BCBS breaks that model because the **insurance card doesn't tell you which
trading partner answers the 270.** A patient with a card that says "Blue Cross
Blue Shield" plus a member ID `XJJ12345678` is actually on Florida Blue
(prefix `XJJ`), and the only reliable identifier is the 2–5 character alpha
prefix on the member ID.

### 4.1 BCBS routing decision tree

```
                  ┌──────────────────────────────────┐
                  │  payer_name normalizes to a      │
                  │  BCBS / Blue / Anthem name?      │
                  └────────────────┬─────────────────┘
                                   │ yes
                                   ▼
            ┌────────────────────────────────────────────┐
            │ Extract 3-char alpha prefix from member_id │
            │   smart_payer_service.extract_bcbs_alpha_  │
            │   prefix(member_id)                        │
            │   Special: "R" + 8 digits → FEP            │
            └────────────────────┬───────────────────────┘
                                 │
        ┌────────────────────────┼────────────────────────┐
        ▼                        ▼                        ▼
┌──────────────┐    ┌────────────────────────┐  ┌──────────────────┐
│ Static map?  │    │ Learned mapping in     │  │ Stedi /payers/   │
│ BCBS_ALPHA_  │    │ bcbs_prefix_mappings   │  │ search aliases?  │
│ PREFIX_MAP   │    │ table (populated from  │  │                  │
│ (~100 entries│    │ prior 271 admin_by)    │  │                  │
│ in code)     │    │                        │  │                  │
└──────┬───────┘    └───────────┬────────────┘  └────────┬─────────┘
       │ hit                    │ hit                    │ hit
       ▼                        ▼                        ▼
   ┌────────────────────────────────────────────────────────────┐
   │ Use returned stedi_id (e.g. ULXRI for Florida Blue,        │
   │ DTQAZ for BCBS-IL, LAESW for Anthem BC-CA). Tier 1 hit:    │
   │ this OVERRIDES the policy's stored payer_id.               │
   └────────────────────────────┬───────────────────────────────┘
                                │ miss on all three
                                ▼
            ┌──────────────────────────────────────┐
            │ Fall back to BCBS-TX BlueCard hub    │
            │ (stedi_id = QDTRP)                   │
            │                                      │
            │ Hub will identify the real home plan │
            │ in `administered_by_name` on the 271 │
            │ — we then learn it for next time.    │
            └──────────────────────────────────────┘
```

Files involved:
- `app/services/smart_payer_service.py:300` — `extract_bcbs_alpha_prefix()`
- `app/services/smart_payer_service.py:322` — `lookup_bcbs_by_prefix()` (the cascade)
- `app/services/smart_payer_service.py:59` — `BCBS_ALPHA_PREFIX_MAP` (static table)
- `app/services/smart_payer_service.py:397` — `record_learned_mapping()` (writes back)
- `app/routes/ben/eligibility.py:494` — the routing decision in `check_eligibility`

### 4.2 Why a BCBS card might route to the wrong place

| Symptom | Likely cause | Fix path |
|---|---|---|
| Card says "BCBS" but 271 comes back from "BLUE CROSS AND BLUE SHIELD OF TEXAS" | Alpha prefix not in `BCBS_ALPHA_PREFIX_MAP` → routed via QDTRP (BCBS-TX BlueCard hub) | Check `administered_by_name` in the 271; that's the real plan. If we route again with the prefix now in the learned table, we'll go direct. |
| Card says "Florida Blue" but stored `policy.payer_id` is `QDTRP` from a previous run | Old verification latched onto the hub before the prefix map covered FL | The current code (`eligibility.py:582`) overwrites `policy.payer_id` with the prefix-resolved ID, so the second run self-corrects. |
| Card says "BCBS of IL" with prefix `SMW`, returns thin Active with no benefits | SMW → DTQAZ direct, but the group is **ASO/self-insured** (Sheet Metal Workers Local 73 Welfare Fund). Routing is fine; the data isn't in Stedi's EDI pipeline. | See §7 — this is the BCBS-IL "no benefits" case. Not a tool bug. |
| Anthem Blue Cross of California (prefix `PWF`) returns "BCBS of Texas" as payer | Hub routing fallback before `PWF` was added to the static map with `stedi_id="LAESW"` | Fixed 2026-05-21 — see `smart_payer_service.py:142`. |
| Florida Blue card with prefix `XJB` returns the wrong home plan | Static map didn't know about `XJB` (employer-group prefix) | Fixed 2026-02-04 — `XJB → ULXRI`. Same pattern applies to any unseen prefix. |

The BlueCard hub fallback is intentional — it *always* yields some answer for
any BCBS card. The cost is that the hub's responses are thinner than the home
plan's direct response, and the 271 reports the *hub* as `payer.name`, not the
home plan. The parser corrects this in `parse_response` via the same alpha
prefix lookup (see §5.3).

### 4.3 BCBS-TX BlueCard hub explained

```
   Member's card says:  Anthem BCBS of California
   Member ID:           PWF876543210
                         │
                         │  (before PWF was in static map)
                         ▼
   We route to:         QDTRP  ← BCBS-TX BlueCard hub
                         │
                         │  Hub forwards inquiry through BCBS Association's
                         │  inter-plan network to Anthem BC-CA
                         ▼
   271 returns:          payer.name      = "BLUE CROSS AND BLUE SHIELD OF TEXAS"
                                          ▲
                                          │  This is the LIE — TX is the
                                          │  hub that answered, not the plan
                                          │  that owns the policy.
                         
                         administered_by = "Anthem Blue Cross"
                                          ▲
                                          │  This is the TRUTH — the real
                                          │  home plan.
                         
                         benefits        = THIN — typically just EB*1 + EB*U
                                           ("call this number for benefits").
                                           Sometimes copay/deductible if the
                                           home plan happens to expose them
                                           via BlueCard; usually not.
```

The "BlueCard hub returns thin" property is the single biggest source of BCBS
discrepancies. See §6 for what the parser tries to do about it.

---

## 5. Building the 270 and parsing the 271

### 5.1 Building the 270

`stedi_service.build_eligibility_request()` (`stedi_service.py:747`). Takes
patient + policy + facility provider + STC list, returns a JSON payload like:

```json
{
  "controlNumber": "1234567",
  "tradingPartnerServiceId": "ULXRI",           // ← payer routing decision
  "provider": {
    "organizationName": "ClearPath Treatment Center",
    "npi": "1234567893",
    "providerCode": "BI"                        // BI = Billing
  },
  "subscriber": {
    "firstName": "JANE",
    "lastName": "DOE",
    "dateOfBirth": "19850315",
    "memberId": "XJJ12345678",
    "groupNumber": "ABC123",                    // optional
    "gender": "F"
  },
  "dependents": [ ... ],                        // only if patient ≠ subscriber
  "encounter": {
    "serviceTypeCodes": ["30","MH","A4","A5","A7","A8","AI","AJ","AK", ... ],
    "beginningDateOfService": "20260527",
    "endDateOfService":       "20260527",
    "diagnosisCodes":  [{"code":"F33.1","qualifier":"ABK"}],
    "procedureCodes":  [{"code":"H0015","qualifier":"HC"}]
  }
}
```

**STC selection cascade** (`eligibility.py:455`):
1. If `request.service_type_codes` is set → use that.
2. Else if the calling user has `facility_service_codes` configured → use that.
3. Else fall back to `StediService.DEFAULT_BEHAVIORAL_HEALTH_STCS` (17 codes
   covering MH, SA, hospital, residential, PHP, pharmacy, plus the "umbrella"
   STC `30` for general health benefit plan coverage).

**Subscriber vs dependent.** If `policy.subscriber_relationship != "self"`, the
patient is moved to a `dependents[0]` block and the subscriber slot is filled
with the parent/spouse data. The code refuses to silently send as `self` when
relationship is non-self but subscriber names are missing — that fallback was
the cause of the "Caras" Aetna bug (2026-05-06 session) where the 271 came
back with the spouse's data because the 270 only validated the member ID.

### 5.2 Calling Stedi

`StediService.check_eligibility()` (`stedi_service.py:926`) wraps an httpx
async POST with three retries + exponential backoff. CMS-required
`X-Forwarded-For` header is set from the `CMS_FORWARDED_FOR_IP` env var (per
the Nov 2025 mandate). 4xx errors do not retry; 5xx and timeouts do. PHI is
redacted from DEBUG-level payload logs by `_redact_payload_for_log()`.

### 5.3 Parsing the 271

`StediService.parse_response()` (`stedi_service.py:1066`). This is the heart
of the system. The output is a dict with ~120 keys ready to map onto the
`ben_eligibility_checks` row.

The parser proceeds in this order:

```
                    ┌─────────────────────────────┐
                    │  AAA error check            │
                    │  (_extract_aaa_error)       │
                    └──────────────┬──────────────┘
                                   │ AAA present → set
                                   │ coverage_status='Payer Rejected',
                                   │ payer_error_*; skip planStatus matcher
                                   ▼
                    ┌─────────────────────────────┐
                    │  Subscriber block           │
                    │  (name, member ID, group #, │
                    │   DOB, gender, address,     │
                    │   phone, email)             │
                    └──────────────┬──────────────┘
                                   ▼
                    ┌─────────────────────────────┐
                    │  Dependent block            │
                    │  (when present — patient    │
                    │   is on someone's plan)     │
                    └──────────────┬──────────────┘
                                   ▼
                    ┌─────────────────────────────┐
                    │  Payer block                │
                    │  payer_name_from_response   │
                    │  ── BCBS prefix override ── │
                    │  (see §5.4)                 │
                    └──────────────┬──────────────┘
                                   ▼
                    ┌─────────────────────────────┐
                    │  planStatus[] matcher       │
                    │  match_entered_plan(...)    │
                    │  (see §5.5 — 5 tiers)       │
                    └──────────────┬──────────────┘
                                   ▼
                    ┌─────────────────────────────┐
                    │  planInformation block      │
                    │  (plan_type, group_name,    │
                    │   plan_network_*)           │
                    └──────────────┬──────────────┘
                                   ▼
                    ┌─────────────────────────────┐
                    │  HMO/EPO non-affiliated     │
                    │  pre-scan (see §5.6)        │
                    └──────────────┬──────────────┘
                                   ▼
                    ┌─────────────────────────────┐
                    │  Loop benefitsInformation[] │
                    │  _process_benefit() for each│
                    │  EB segment — fills 100+    │
                    │  financial columns          │
                    └──────────────┬──────────────┘
                                   ▼
                    ┌─────────────────────────────┐
                    │  ASO detection              │
                    │  _detect_aso_thin_pattern() │
                    │  (see §7)                   │
                    └─────────────────────────────┘
```

### 5.4 BCBS payer-name override (the prefix wins)

When the 271 payer is `"BLUE CROSS AND BLUE SHIELD OF TEXAS"` but the member ID
prefix is `XJJ` (Florida Blue), we override `payer_name_from_response` with the
home plan and demote the 271 payer to `administered_by_name`:

```
   Raw 271 payer.name:      "BLUE CROSS AND BLUE SHIELD OF TEXAS"  (routing partner)
   member_id prefix:        XJJ → static map → "Florida Blue (BCBS of Florida)"
   Hard hit in static map?  yes
        ▼
   payer_name_from_response = "Florida Blue (BCBS of Florida)"
   administered_by_name     = "Blue Cross Blue Shield of Texas"
   payer_name_resolved_from_prefix = True   ← sentinel for route layer
```

`stedi_service.py:1469`. The sentinel `payer_name_resolved_from_prefix` tells
the route layer to overwrite `policy.payer_name` even when the stored value
"looks canonical" (a canonical-but-wrong BCBS plan is still wrong).

**Important guard.** Only a *hard hit* in `BCBS_ALPHA_PREFIX_MAP` triggers the
override. If the alpha prefix wasn't in the static map (we routed via the QDTRP
hub fallback), the override doesn't fire, because the lookup's fallback also
returns "BCBS Texas" as a default — that would be circular and would silently
mislabel real BCBS-TX policies.

### 5.5 The planStatus matcher

Stedi 271 responses can carry multiple `planStatus[]` entries when the member
has employer-switching history, dental/vision plans alongside medical, or BCBS
returns "all plans this member touches." The matcher picks the right one. Five
tiers (`stedi_service.py:282` `match_entered_plan`):

```
   ┌────────────────────────────────────────────────────────────┐
   │ Tier 1: zero entries → matched_plan_status = "Unknown"     │
   ├────────────────────────────────────────────────────────────┤
   │ Tier 2: one entry → use it                                 │
   ├────────────────────────────────────────────────────────────┤
   │ Tier 3: many entries, all same statusCode → consensus      │
   ├────────────────────────────────────────────────────────────┤
   │ Tier 4: mixed statuses                                     │
   │   4-pre. STC overlap pre-filter — drop entries whose       │
   │          serviceTypeCodes are disjoint from request        │
   │   4a. group_number substring matches planDetails → win     │
   │   4b. plan_name fuzzy-matches planDetails (≥75) → win      │
   │   4d. Lone-Active fallback (Medicaid / BCBS Silver shape)  │
   │   4c. Otherwise → "Mixed — please verify manually"         │
   │       (all Active entries flow into other_active_plans)    │
   └────────────────────────────────────────────────────────────┘
```

History: this matcher was added in 2026-04-24 to fix the Kaiser case
(`22108272`, group `8175165`) where three planStatus entries — one Active
employer plan and two terminated prior plans — were collapsing to "Active" via
the legacy "Active wins" rule even though the entered plan was Inactive.

### 5.6 HMO/EPO non-affiliated remap

BCBS-TX MyBlue Health (an HMO) and similar HMO/EPO plans don't have a real
out-of-network tier — non-emergency OON care is simply uncovered. But the 271
returns financials tagged `inPlanNetworkIndicatorCode="N"` along with text like
"BENEFITS RETURNED BASED ON NON-AFFILIATED PROVIDER STATUS." That "N" is a
*provider-affiliation* flag, not a *benefit-tier* flag. The values are the
plan's only set of values — they ARE the in-network tier.

Gate (both required):
1. Plan's insurance type is `HM`, `HN`, or `EP`.
2. The 271 has additional-information text matching one of: `NON-AFFILIATED PROVIDER`,
   `NON AFFILIATED PROVIDER`, `OUT-OF-AREA PROVIDER`, `NOT CONTRACTED`,
   `NON-PARTICIPATING PROVIDER`.

When the gate fires:
- `_process_benefit` treats `N` as `Y` for routing dollars to columns.
- `non_affiliated_remap_applied = True` (persisted for audit).
- `provider_affiliation_status = "non_affiliated"` (UI shows a banner).

For PPO/POS plans, the banner still renders (the affiliation status is
informational), but the dollars stay in OON columns because PPO/POS legitimately
*have* an OON tier — we can't infer whether non-affiliated PPO values are INN
or OON.

`stedi_service.py:1682`.

---

## 6. The four post-271 retry helpers

After `parse_response`, the route runs up to four conditional retries. They
chain — each one's output feeds the next.

```
   ┌───────────────────────────────────────────────────────────────┐
   │  1. _maybe_bluecard_hub_retry                                 │
   │     Trigger: direct BCBS route returned AAA code 50, 51, or 43│
   │              (provider not enrolled / on file / NPI rejected) │
   │     Action:  Retry via QDTRP (BCBS-TX BlueCard hub)           │
   │     Why:     Facilities aren't enrolled with every regional   │
   │              Blues plan. The hub is the universal fallback.   │
   │     Accept:  Only if hub response cleared the AAA AND has     │
   │              actual coverage data.                            │
   └───────────────────────────────────────────────────────────────┘
                              │
                              ▼
   ┌───────────────────────────────────────────────────────────────┐
   │  2. _maybe_fep_dependent_retry                                │
   │     Trigger: member_id matches FEP pattern (R + 8 digits)     │
   │              AND 271 subscriber name ≠ requested patient name │
   │     Action:  Retry with 271 subscriber moved to subscriber    │
   │              slot, requested patient moved to dependent slot  │
   │     Why:     FEP enrollment codes are family-wide. A "self"   │
   │              query returns the primary policyholder regardless│
   │              of which family member you asked about.          │
   └───────────────────────────────────────────────────────────────┘
                              │
                              ▼
   ┌───────────────────────────────────────────────────────────────┐
   │  3. _maybe_bh_carveout_retry                                  │
   │     Trigger: First check returned Inactive AND we asked for   │
   │              behavioral-health STCs (MH, AI, AJ, AK, etc.)    │
   │     Action:  Retry with STC=[30] only                         │
   │     Why:     Distinguish "genuinely inactive policy" from     │
   │              "BH outsourced to Magellan/Beacon/Optum — the    │
   │              general health is active, BH lives elsewhere."   │
   │     Result:  If STC 30 returns Active → coverage_status =     │
   │              "Active (General)" + bh_benefits_note explaining │
   │              "verify BH separately with carve-out vendor."    │
   └───────────────────────────────────────────────────────────────┘
                              │
                              ▼
   ┌───────────────────────────────────────────────────────────────┐
   │  4. BlueCard administered-by learning                         │
   │     Trigger: 271 has administered_by ≠ payer.name             │
   │     Action:  Persist (prefix → home plan) to                  │
   │              bcbs_prefix_mappings table                       │
   │     Why:     Next verification for the same prefix will route │
   │              direct to the home plan instead of via the hub.  │
   │     This isn't a retry — it's learning that runs in the same  │
   │     transaction as the persistence.                           │
   └───────────────────────────────────────────────────────────────┘
```

Files: `app/routes/ben/eligibility.py:100` (`_maybe_bluecard_hub_retry`),
`:208` (`_maybe_fep_dependent_retry`), `:308` (`_maybe_bh_carveout_retry`),
`:784` (administered-by learning + record_learned_mapping).

---

## 7. ASO (Administrative Services Only) plans — the **real** BCBS discrepancy story

This is the single most important section of this document. Almost every
"B.E.N. says no benefits but VerifyTX shows them" ticket for a BCBS policy is
an ASO/self-insured trust plan, and **it's not a bug we can solve in our
parser**. It's structural.

### 7.1 What ASO means

Two structurally different shapes of health insurance look identical on a
member's card:

| Plan type | Who owns benefit design | EDI 271 returns |
|---|---|---|
| **Fully-insured** | Insurer (BCBS, Aetna, Cigna…). They take the risk. | Copays, deductibles, OON splits, MH/SA splits, prior-auth rules — all of it. |
| **ASO / self-insured** | A large employer or, very often in BCBS-IL's case, a **union welfare fund / trust**. They self-fund claims; the carrier rents them the provider network and processes paperwork. | **Eligibility only.** Member is on file, plan is active, here's the network. **No financials.** The trust's Summary Plan Description (SPD) owns the benefit terms — and the carrier's claims-adjudication system doesn't have them. |

Behavioral-health facilities see a LOT of ASO traffic. Unions, school
districts, large multi-employer plans — these are exactly the populations that
ride BCBS networks because the regional Blue plan has the broadest hospital +
provider footprint.

### 7.2 What an ASO 271 actually looks like

Real example from BCBS-IL for member `SMW730013343` (`SHEET METAL WORKERS LOCAL 73 WELFARE FUND`):

```
NM1*PR*2*BLUE CROSS AND BLUE SHIELD OF ILLINOIS *****PI*G00621
NM1*IL*1*MURILLO*JESUS****MI*SMW730013343
REF*6P*P88833*SHEET METAL WORKERS LOCAL 73 WELFARE FUN     ← THE TELL
DTP*346*D8*20221001                                        ← coverage start

EB*1**30*PR*PREFERRED PROVIDER OPTION PLUS MEDICAL          ← Active, generic
EB*U   Contact Following Entity for Eligibility or Benefit Information
LS*2120
NM1*PR*2*CUSTOMER SERVICE
PER*IC**TE*8009728088                                       ← call this number
EB*V   Cannot Process
EB*P   Benefit Disclaimer

MSG*UNLESS OTHERWISE REQUIRED BY LAW, THIS NOTICE IS NOT A GUARANTEE OF PAYMENT...
```

Four EB segments. The only one with any STC tag is `EB*1**30` — "active under
general health benefit plan coverage." No copays, no deductibles, no OOP max,
no MH/SA detail, no prior-auth rules, **nothing**. The `EB*U` segment is the
payer telling us, "we won't answer this; here's the customer service number."

We proved this isn't a per-STC retry issue. `scripts/bcbs_il_stc_probe.py`
fires the same 270 with every STC individually (30, MH, AI, AJ, AK, A4, A6,
A8, BH, BJ, 88). **Every variation returns the same 4 EB segments.** It's a
property of the trust's contract with BCBS, not anything we can unlock from
our side.

### 7.3 How we detect ASO

`StediService._detect_aso_thin_pattern()` (`stedi_service.py:1855`). All four
must hold:

1. `parsed["is_active"] is True` — carrier confirmed eligibility.
2. `subscriber_group_number` OR `group_number_from_response` populated.
3. **None** of these cost-bearing fields populated:
   `copay_amount`, `coinsurance_percent`, `copay_oon_amount`,
   `coinsurance_oon_percent`, `ind_deductible_*`, `fam_deductible_*`,
   `ind_oop_*`, `fam_oop_*`, `mh_copay`, `mh_coinsurance_percent`,
   `sa_copay`, `sa_coinsurance_percent`.
4. At least one `benefitsInformation` entry with `code == "U"` (Contact
   Following Entity for Eligibility or Benefit Info).

When all four hold, `BenEligibilityCheck.is_aso = True` is persisted.

### 7.4 What the UI does with `is_aso=true`

(`Front_End_UI/clearpath-ui/src/pages/BEN.tsx`)

- Hero banner switches from "Coverage Status Unknown" to a blue
  **"Self-Insured Trust Plan"** banner that preempts the empty-state messaging.
- A "Trust Plan Information" card renders with: Group Number, Group Name,
  Plan Name, Administered By, **Trust Customer Service phone** (as a `tel:`
  link). All five fields are already in the 271; the parser already extracts
  them; the FE just needed to surface them prominently instead of rendering
  the misleading empty benefits panel.
- An `is_aso=true|false` filter is available on the verifications list so
  agents can audit ASO checks separately.

This is `feat/ben-aso-surfacing` (merged 2026-05-20).

### 7.5 What ASO doesn't fix

Surfacing ASO honestly doesn't *get* the agent the benefit data. The data
isn't in the EDI pipeline. Three plausible paths to actual benefit depth (in
priority order):

1. **Plan-document KB keyed by group number.** Curate copay/deductible/OON/MH
   data per group (e.g. `P88833 → Sheet Metal Workers L73 Welfare Fund`).
   ASO designs are stable year-over-year; one curation lasts a long time.
   This is what VerifyTX is **probably** doing for stable groups. Suggested
   branch: `feat/ben-aso-plan-kb` (not yet built).
2. **Payer portal scraping (Availity).** Log into the provider portal, scrape
   benefits HTML, merge into the EDI response. Higher fidelity, much higher
   maintenance burden (portal HTML changes, MFA, credential rotation).
3. **Agent phone-call fallback queue.** Surface the customer-service phone
   prominently (we now do this) and have a rep call. Already the de-facto
   path; ASO surfacing makes it less confusing.

None are in scope of the current branch. They are documented in
`docs/session-notes/2026-05-14-ben-ambetter-and-bcbs-il-fixes.md` for follow-up.

---

## 8. Other parser quirks that cause apparent "discrepancies"

### 8.1 Aetna POS plans return OON at FAMILY level only

Caught 2026-05-06. Aetna POS often returns `coverageLevelCode: FAM` with
`inPlanNetworkIndicatorCode: N` for the OON deductible/OOP and **no
individual-level OON**. The schema has both `ind_*_oon_*` and `fam_*_oon_*`
columns; the UI prefers individual and falls back to family with a `(Family)`
label. Always check both before declaring "OON missing."

### 8.2 net="W" mirror (Aetna POS II)

POS-style payers (Aetna POS II et al.) use `inPlanNetworkIndicatorCode="W"`
("Not Applicable") to signal "this value applies to both INN and OON." The
parser mirrors `W` deductibles, OOP maxes, and limits into the OON columns —
but only when the response doesn't already contain explicit `N` counterparts.
The explicit `N` always wins. See `_process_benefit` code-C/G/F branches.

### 8.3 Single-service-type payers (Anthem CA, CareFirst)

Some payers require exactly one service type per transaction. If we ask for
`[30, MH, AJ]`, they accept the general STC 30 and reject BH-specific. The
response will say `RESUBMIT WITH ONE SERVICE TYPE`. The parser flags this and
sets `bh_benefits_note` — "general benefits returned only; verify BH
separately." Reps see a banner; the verification is not a failure.

### 8.4 Behavioral-health carve-outs

Magellan, Beacon Health, Optum Behavioral, Evernorth — these are BH vendors
that some employers carve out from their main medical carrier. The parser
extracts carve-out info into `mh_carveout_name` / `_phone` / `_member_id` and
`sa_carveout_*` from `benefitsRelatedEntities` when entity IDs `MH`, `BH`,
`SA`, or `SU` are present.

The retry chain handles the case where the first check returns Inactive
because the carrier doesn't own BH: `_maybe_bh_carveout_retry` re-fires with
STC 30 only; if that returns Active, we know it's a BH carve-out and set
`coverage_status="Active (General)"`.

### 8.5 Subscriber-mismatch on dependent policies

When a patient is entered as `self` but is actually a dependent on someone
else's plan, the payer validates only the member ID, ignores the surname
mismatch, and returns the *policyholder's* data. The "Caras" Aetna case
(2026-05-06) was exactly this: patient entered under maiden name, Aetna has
her under married name as a Spouse, 271 came back with the husband's
demographics.

Mitigation: when `subscriber_name` from 271 ≠ entered patient name, the
detail-page modal surfaces an amber "subscriber mismatch" banner at
verification time. The fundamental fix (auto-detecting relationship from a
mismatch + auto-retrying as dependent) is generalized for FEP only — see
`_maybe_fep_dependent_retry`. Extending it to all payers is open work.

### 8.6 AAA payer rejection (clean failure mode)

When the payer rejects the 270 outright — patient not found, NPI not on file,
etc. — the 271 carries an AAA segment with a numeric code. We extract it into
`payer_error_code` / `_description` / `_resolution` / `_location` and set
`coverage_status="Payer Rejected"`. The `_AAA_CODE_USER_MESSAGE` dict in
`stedi_service.py:66` maps ~32 of the most common codes to specific
action-oriented messages ("Re-check the member ID on the insurance card —
watch for typos and confusing characters (0/O, 1/l/I)"). The UI surfaces
these in a banner.

This is different from "the tool failed" — the payer answered, but the
answer was a rejection. Reps need to know which.

---

## 9. Where data lives + how to inspect a check

```
  Encrypted JSON columns (auto-decrypt via EncryptedJSON TypeDecorator):
   ben_eligibility_checks.request_payload   ← the literal 270 we sent
   ben_eligibility_checks.response_payload  ← the literal 271 Stedi returned

  Cannot read these via raw SQL (Fernet ciphertext starts with `gAAAAAB...`).
  Use the SQLAlchemy model to decrypt:
```

```bash
docker exec clearpath-backend python -c "
from app.db.session import SessionLocal
from app.models.sqlalchemy_models import BenEligibilityCheck
db = SessionLocal()
c = db.query(BenEligibilityCheck).filter(BenEligibilityCheck.id=='<check_id>').first()
print('plan_status entries:', len(c.response_payload.get('planStatus', [])))
print('benefits entries:', len(c.response_payload.get('benefitsInformation', [])))
print('payer in 271:', c.response_payload.get('payer', {}).get('name'))
print('administered_by:', c.administered_by_name)
print('is_aso:', c.is_aso)
print('payer_error_code:', c.payer_error_code)
print('matched_plan_details:', c.matched_plan_details)
"
```

For prod inspection, use `get_unscoped_session()` (bypasses RLS — only safe
for read-only diagnostic work). Look up by `member_id` via the
`member_id_hash` column (compute the hash with
`app.core.pii_encryption.compute_pii_hash(member_id, field_type='default')`).

---

## 10. The BCBS discrepancy decision tree

When somebody reports "BCBS verification doesn't match VerifyTX/Availity/payer
portal," walk this tree in order:

```
                ┌─────────────────────────────────────────┐
                │ Pull the check from prod DB, decrypt    │
                │ response_payload.                       │
                └───────────────┬─────────────────────────┘
                                ▼
                ┌─────────────────────────────────────────┐
                │ Does response_payload have an AAA error?│
                └───────────────┬─────────────────────────┘
                          yes   │   no
                ┌───────────────┘   └─────────────┐
                ▼                                 ▼
   ┌──────────────────────────┐    ┌──────────────────────────────┐
   │ Payer rejected — read    │    │ payer.name vs administered_by│
   │ the AAA code.            │    │ — was this a BlueCard hub    │
   │ (mapped → user message)  │    │ response?                    │
   │                          │    └─────────┬────────────────────┘
   │ If code is 50/51/43, the │              ▼
   │ hub-retry should have    │    ┌──────────────────────────────┐
   │ already fired — confirm  │    │ payer_name_from_response =   │
   │ in logs.                 │    │ administered_by, AND alpha   │
   │                          │    │ prefix is in static map?     │
   │ Otherwise: the AAA tells │    │   → Routing is correct.      │
   │ you what to fix (DOB,    │    │   Move on.                   │
   │ name spelling, member    │    └─────────┬────────────────────┘
   │ ID typo, etc.)           │              ▼
   └──────────────────────────┘    ┌──────────────────────────────┐
                                   │ is_aso = True?               │
                                   └─────────┬────────────────────┘
                                       yes   │   no
                              ┌──────────────┘   └────────────┐
                              ▼                               ▼
              ┌─────────────────────────────┐  ┌────────────────────────────┐
              │ ASO / self-insured trust    │  │ Look at matched_plan_      │
              │ plan. Benefits aren't in    │  │ status / matched_plan_     │
              │ EDI. Direct the rep to the  │  │ details / other_active_    │
              │ customer service phone in   │  │ plans.                     │
              │ payer_contact_info.         │  │                            │
              │                             │  │ If "Mixed" — the parser    │
              │ NOT A BUG. ASO surfacing    │  │ couldn't disambiguate.     │
              │ FE was shipped 2026-05-20.  │  │ Rep needs to verify which  │
              │ Confirm UI is rendering the │  │ planStatus entry is the    │
              │ trust banner.               │  │ actual policy.             │
              └─────────────────────────────┘  │                            │
                                               │ If "Active" but financials │
                                               │ are missing for the         │
                                               │ specific STCs the rep      │
                                               │ cares about — check the    │
                                               │ BH carve-out retry result. │
                                               │ Look at mh_carveout_*.     │
                                               │                            │
                                               │ If still no benefits, look │
                                               │ at the raw 271 — does it   │
                                               │ contain the data Stedi     │
                                               │ should have parsed?        │
                                               │   - yes → parser bug;      │
                                               │     write a test and fix.  │
                                               │   - no → payer didn't send │
                                               │     it; this is what       │
                                               │     VerifyTX is getting    │
                                               │     from a different       │
                                               │     source (portal / KB).  │
                                               └────────────────────────────┘
```

---

## 11. Open work that affects BCBS discrepancy reports

| Status | Item | Why it matters |
|---|---|---|
| ✅ shipped 2026-05-20 | ASO detection + UI banner (`is_aso` column, "Self-Insured Trust Plan" banner, Trust Plan Information card, list filter) | Eliminates the "looks like a tool failure" misperception for ASO checks. |
| ⏳ proposed | `feat/ben-aso-plan-kb` — curated benefit overlay per `(payer_id, group_number)` for ASO groups | The only way to actually get benefits parity with VerifyTX for ASO plans without portal scraping. Effort: ~1–2 weeks build + per-group curation. |
| ⏳ proposed | `scripts/local_schema_sync.py` — reflect tables vs models, ALTER for missing columns | Local DB drift made ASO debugging painful. Operational, not user-facing. |
| ⏳ proposed | Generalize the FEP dependent-mismatch retry beyond FEP | Same pattern affects any payer that returns the policyholder when a dependent was requested with relationship=self. Caras case is the canonical example. |
| ⏳ proposed | Discovery call with VerifyTX | Confirms whether their ASO benefit depth comes from KB curation or portal scraping. Build-vs-buy decision for `feat/ben-aso-plan-kb`. |
| ⏳ proposed | Lower bare-numeric pattern confidence further (UHC 9-digit and Medicaid 8–14 digit both at 15) | Already done as part of `fix/ben-ambetter-and-bcbs-il-fixes`. Watch for false-positive payer suggestions on ASO trusts that issue numeric-only IDs. |

---

## 12. Quick reference

**Key files:**

| File | Purpose |
|---|---|
| `app/routes/ben/eligibility.py` | Main orchestration (`check_eligibility`, the three `_maybe_*_retry` helpers, list/get/history endpoints) |
| `app/routes/ben/payers.py` | Payer search + normalizer-backed canonical labeling |
| `app/routes/ben/imports.py` | Bulk import flows that auto-run verifications |
| `app/routes/ben/widget.py` | Public embedded widget (no auth) |
| `app/routes/ben/helpers.py` | `build_check_response` — maps DB row → API response |
| `app/services/stedi_service.py` | The actual 270/271 work: build, call, parse, extract benefits, ASO detect, matcher |
| `app/services/smart_payer_service.py` | Stedi payer search + BCBS alpha-prefix routing + learned-mapping persistence |
| `app/services/insurance_normalizer.py` | Free-text payer name → canonical name + Stedi trading partner ID |
| `app/services/vob_status_service.py` | Derive CRM VOB workflow status from eligibility check |
| `app/models/sqlalchemy_models.py` (lines 3504–4100) | All BEN tables |
| `app/models/ben_schemas.py` | All BEN Pydantic schemas |
| `Front_End_UI/clearpath-ui/src/pages/BEN.tsx` | Main BEN page (~5,000 lines — list view, detail page with tabs, run-VOB modal) |
| `Front_End_UI/clearpath-ui/src/components/ben/` | Sub-components: action toolbar, charts |

**Key BCBS-specific code locations:**

| Concern | File:line |
|---|---|
| Static alpha-prefix map | `smart_payer_service.py:59` (`BCBS_ALPHA_PREFIX_MAP`) |
| Prefix-resolution cascade | `smart_payer_service.py:322` (`lookup_bcbs_by_prefix`) |
| Learning new prefix mappings | `smart_payer_service.py:397` (`record_learned_mapping`) |
| Routing decision in route layer | `eligibility.py:494` (BCBS prefix wins over stored payer_id) |
| Payer-name override during parse | `stedi_service.py:1469` (`payer_name_resolved_from_prefix`) |
| Administered-by correction + learning | `eligibility.py:784` (post-parse learning loop) |
| BlueCard hub AAA retry | `eligibility.py:100` (`_maybe_bluecard_hub_retry`) |
| FEP dependent retry | `eligibility.py:208` (`_maybe_fep_dependent_retry`) |
| ASO thin-pattern detection | `stedi_service.py:1855` (`_detect_aso_thin_pattern`) |
| HMO/EPO non-affiliated remap | `stedi_service.py:1682` (`HMO_LIKE_INSURANCE_CODES`, `NON_AFFILIATED_PHRASES`) |

**Key migrations to know:**

| Migration | What it added |
|---|---|
| `173_ben_payer_error_surfacing` | AAA-error columns (`payer_error_code/description/resolution/location`) |
| `174_vob_6_stage_status_migration` | 6-stage VOB workflow status |
| `191_ben_policy_ranking` | `policy_ranking` for rep-admin tier prioritization |
| `192_backfill_vob_status_from_eligibility` | Backfill of CRM `vob_records.status` from eligibility checks |
| `192_ben_is_aso` (and `214_ben_is_aso`) | `is_aso` column for ASO trust-plan detection |
| `193_vob_expanded_columns`, `195_vob_full_parsed_columns` | Wider parsed-VOB column set |
| `203_ben_dependent_address` | Dependent address (used when patient is the dependent) |
| `213_ben_provider_affiliation_status` | HMO non-affiliated provider status |

---

## 13. Bottom line for "BCBS discrepancies"

If a rep reports "B.E.N. shows X for a BCBS policy but VerifyTX shows Y," the
probability distribution as of 2026-05-27 is roughly:

- **~60% ASO / self-insured trust plan.** Not a B.E.N. bug — Stedi/Availity
  EDI doesn't carry that data. Confirm `is_aso=true` is set and the
  "Self-Insured Trust Plan" banner is rendering. VerifyTX gets these from a
  curated KB or portal scrape; we don't have that yet.
- **~20% BlueCard hub thin response.** The 271 routed through QDTRP and
  returned eligibility-only. The parser will set `administered_by_name` to
  the real home plan and the smart-payer service will learn the mapping. The
  *next* check for the same alpha prefix should route direct and yield a
  richer 271 — confirm both happened.
- **~10% subscriber-mismatch on a dependent policy.** Patient is on
  someone else's plan (commonly a spouse) and was entered as `self`. The
  271 returned the policyholder's data, not the patient's. The amber
  mismatch banner should fire — confirm in the UI.
- **~5% matcher picked the wrong planStatus entry.** Member has multiple
  active plans, our `matched_plan_status` says "Mixed" or chose a plan the
  rep didn't intend. Check `other_active_plans` in the response.
- **~3% AAA payer rejection.** Member ID typo, DOB mismatch, NPI not
  enrolled. The `payer_error_*` fields tell you what to fix.
- **~2% genuine parser bug.** Worth investigating — pull the raw 271,
  confirm Stedi sent the data, find the column that should have been
  populated and wasn't. Write a regression test first.

If the first thing you do is reach for the parser, you're probably wrong.
Walk the tree in §10 first.
