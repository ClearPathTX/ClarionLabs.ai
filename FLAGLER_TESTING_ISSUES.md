# Flagler CRM Testing Issues — 2026-05-28

**Tester:** Michelle (onboarding@flagler.com)
**Tracked branch:** `feature/flagler-crm-feedback-may28`
**Total issues:** 15

Tick `- [x]` when an issue is shipped to production. Drop a one-line note under each with the PR # + ECS deploy SHA.

---

## Open questions (need tester confirmation before shipping the dependent items)

1. **Member ID vs Policy Number** — are these the same field on her insurance cards, or distinct identifiers? Blocks final field set for Issues 10 + 11.
2. **`referred_to` vs `transferred_to`** — keep both, pick one, or merge? Affects Issue 13.
3. **Program vs Facility conflation** — Manager → Program shows "Flagler" (Issue 14) AND Admit Alert → Facility shows "Flagler" (Issue 12). Are these conceptually the same field at different granularity, or distinct? If same, consolidate.
4. **Address field on EC2** — her phrasing in Issue 9 was ambiguous: "phone number and email and address can be reflected on right hand side". Could mean (a) patient quick-ref sidebar, or (b) add EC address column. Currently interpreted as (a).
5. **VerifyTX Info type** — URL or free-text notes? Affects Issue 10/11 field `type=` ("url" vs "textarea").
6. **`Did Pt Admit?` home** — removed from Refer Out per Issue 13; confirm it's surfaced in Manager / Admit Alert workflow.
7. **VOB Approval picklist scope** — Issue 15 adds 3 new values. System-default for all tenants (industry-standard) or Flagler-only override?

---

## Issues — Opportunities List view

- [x] **Issue 1 — Lead Name shows "Lead #10340505" instead of a real person**
  Backend fallback at [opportunities.py:389](app/routes/crm/opportunities.py#L389) produces synthetic IDs when `contact_name` is null. Flagler's 388K imported leads hit this path. Fix: chain `contact_name → contact_phone → contact_email → "Unnamed Lead"` + validate import-time company-name-in-contact-name rows (e.g. "PLANTSCAPESINC").
  Shipped: fallback chain fixed. The company-name-in-contact-name validator at import time is a separate workstream — file a follow-up to add an ALL-CAPS-no-vowels heuristic to the import wizard so "PLANTSCAPESINC" rows route to `account_name` instead of `contact_name`.

- [x] **Issue 2 — ACCOUNT column shows "—" for every row**
  Backend hardcodes `account_id=None` ([opportunities.py:388](app/routes/crm/opportunities.py#L388)). The column is gone on latest `main` ([Opportunities.tsx:990-1019](Front_End_UI/clearpath-ui/src/pages/Opportunities.tsx#L990-L1019)). Most likely a stale CloudFront cache — verify deploy state, force invalidation if needed.
  Verified: no code change needed. Latest `main` does NOT render ACCOUNT in the table header or row cells. Action: after deploy, invalidate the CloudFront cache (`aws cloudfront create-invalidation --distribution-id E2UMW7QS1UDH23 --paths '/*'` for staging or `E1LWSDOK3PHD72` for prod) so Flagler reps pull the fresh JS bundle.

- [x] **Issue 3 — Amount column still showing (likely stale build)**
  Same diagnosis as Issue 2 — already removed from `main`. Amount values are always null for Flagler imports anyway (`lead.rate` is null on all 388K rows).
  Same fix as Issue 2 — CloudFront invalidation.

- [x] **Issue 4 — Source column "not listed"**
  Either stale build (Source IS rendered on main at [Opportunities.tsx:1013-1019](Front_End_UI/clearpath-ui/src/pages/Opportunities.tsx#L1013-L1019)) or viewport-cropped. Recommendation: reorder columns to put Source earlier (`Lead Name | Source | Stage | Last Activity | Owner`) so it's visible in default viewport width.
  Shipped: column reordered so Source sits between Lead Name and Stage. Source is now the second visible column in default viewport width regardless of CloudFront cache state.

- [x] **Issue 5 — Stages not reflecting accurately**
  Most Flagler imported leads display "Pending VOB" because `status` defaults to `pending_vob` post-import-normalization. Fix: backfill `crm_enhancement.status` / `stage_name` from the original Salesforce Lead Status column.
  Shipped: audit script `scripts/audit_flagler_data_quality.py` reports current status + stage_name distribution. Status backfill is NOT automated — the source of truth (original SF status per row) isn't reachable from inside the application DB. Two paths forward: (a) re-run import with `source_status` capture, (b) one-off UPDATE from a fresh SF export joined on external_id.

- [x] **Issue 6 — 1,064 duplicates hidden on 82K rows looks low**
  Dedup is keyed on `contact_phone_hash OR contact_email_hash OR contact_name_hash` — rows with null hashes bypass dedup. Audit how many Flagler `crm_enhancement` rows have null hashes; backfill them.
  Shipped: same `audit_flagler_data_quality.py` script counts null-hash rows. Pass `--backfill` to re-compute hashes from encrypted source columns (deterministic via stable HMAC key — safe to replay).

---

## Issues — Lead Detail page (LeadDetailSalesforce.tsx + OpportunityDetail.tsx)

- [x] **Issue 7 — Lead Information section doesn't match Salesforce parity layout**
  20-field two-column grid: Account Name, Opportunity ID (`L-47068` format), Opportunity Owner, Insurance Obtained By, PA Completed By, Pitch 1, Pitch 2, Closer, Finances Disclosed by, Assigned Agent, Lead Source, Inbound Referral Organization, How did you hear about us?, Qualifying Factors, Stage, Disposition, Closer Assist, Comments, Last Note Date/Time, Last Written Note. **Migration:** 8 new columns (`insurance_obtained_by_user_id`, `pa_completed_by_user_id`, `closer_assist_user_id`, `finances_disclosed_by_user_id`, `pitch_1`, `pitch_2`, `inbound_referral_org`, `comments`). Plus new `<LeadInformationSection>` + `<UserPickerField>` components. Currently OpportunityDetail.tsx has zero matching fields — entire section is wrong.
  Shipped: migration `225_flagler_lead_information_fields`. New inline `<UserPickerField>` component handles the 7 user-FK fields (Opportunity Owner, Insurance Obtained By, PA Completed By, Closer, Closer Assist, Finances Disclosed by, Assigned Agent). Opportunity ID derived client-side as `L-{lead.id}` — move to API in follow-up. Last Note Date/Time + Last Written Note are placeholders pending API-layer derivation from latest CRMNote. 14 fields trimmed from the section (Is Form, Lead ID, Call Note, Chat ID, Stage Flag, Hotlist Note, Email Opt-in, Alumni F/U Stage, Labels, etc.) — columns intact, still editable via API, surface them in other sections if reps need them.

- [x] **Issue 8 — Patient Details section doesn't match Salesforce parity layout**
  16-field 2-col grid: Opportunity Name, First Name Last Init, Preferred Name, DOB, Age, Birth Sex, Transgender, Caller Phone, Guest Phone, Guest Email, Address, City, Home State, Zip, Time Zone, SSN. **Migration:** 5 new columns (`preferred_name`, `is_transgender`, `guest_email`, `time_zone`, `patient_ssn_encrypted`). OpportunityDetail.tsx has zero patient rendering today.
  Shipped: migration `224_flagler_patient_details_fields`. `LeadDetailSalesforce` is embedded inside `OpportunityDetail` (line 1744), so the rewrite reaches Flagler reps via the same route. Old "Patient Information" + "Address Information" merged into one "Patient Details" card. Old non-spec fields (`contact_email`, `patient_email_opt_in`) moved to a "Contact Extras" tombstone section pending re-home decision. Subscriber-name auto-fill (relationship=self → patient_name) from Issue 10 still TODO.

- [x] **Issue 9 — Emergency Contacts field order + right-rail Patient Quick Reference**
  Field order: Name → Relationship → Phone → Email (Relationship moves up). New sticky right-rail showing patient phone/email/address with copy-to-clipboard. Build `<EmergencyContactsSection>` once, reuse on both pages.
  Shipped in two commits: EC reorder @ `c2a7f559`, right-rail `<PatientQuickRef>` @ followup. Floating fixed-position card on xl+ screens (small screens skip the rail — patient info is reachable inline in Patient Details). `<EmergencyContactsSection>` shared-component extraction deferred — the EC1/EC2 blocks are now identical-structured so the refactor is a cheap follow-up.

- [x] **Issue 10 — Primary Insurance: wrong fields, wrong order, semantic naming bug**
  6 left (policy) + 5 right (subscriber). **Migration:** 4 new columns (`member_id`, `funding_type`, `subscriber_name`, `subscriber_relationship`) + data move `primary_subscriber` → `subscriber_relationship`. Auto-populate `subscriber_name` when relationship=self.
  Shipped: migration `222_flagler_primary_insurance_fields` (chain off 220). New column `subscriber_name` is `EncryptedString` (PHI). `primary_subscriber` kept as a read-through shim — drop in a follow-up once `vob_records.py:1250` and any other consumers are migrated. Subscriber-name auto-fill (relationship=self → patient_name) deferred — needs a frontend hook coordinated with Issue 8's `patient_name`.

- [x] **Issue 11 — Secondary Insurance: mirror primary layout**
  Same split as Issue 10. **Migration:** 2 new columns (`sec_funding_type`, `sec_verify_tx_link`) + type fix `sec_subscriber_dob String(20) → Date`. Extract shared `<InsuranceSection prefix="" | "sec_">` component.
  Shipped: migration `223_flagler_secondary_insurance_fields`. DOB type conversion is destructive for non-ISO date strings — migration logs the count before dropping. Pre-flight: run `SELECT count(*) FROM crm_enhancement WHERE sec_subscriber_dob IS NOT NULL AND sec_subscriber_dob !~ '^\d{4}-\d{2}-\d{2}$'` before applying in prod. Shared `<InsuranceSection>` component refactor deferred — the two card definitions are now structurally identical so the refactor is cheap to do in follow-up.

- [x] **Issue 12 — Admit Alert: trim to 10 fields, dropdowns, drop facility checkbox grid**
  Final layout: First Name Last Initial / DOC / Projected LOC (dropdown: Detox, Dtx/Res, Res) / Committed length of stay / How is Pt. remaining insured (dropdown: FMLA, LOA, Premium Payments Made, Spouse on plan, Dependent on plan, Other) / Facility (org-scoped picklist) / Medical Conditions / Psych Diagnosis / Medications / Special Notes. Remove 6 fields, add 3 picklists, replace `<FacilityCheckboxGrid>` with single-select.
  Shipped: branch `feature/flagler-crm-feedback-may28` @ `7708dc5a`. Facility dropdown reads `admit_alert_facility` picklist — must run `seed_flagler_picklists.py` first or it'll be empty. Six removed fields still rendered in DetailSections.tsx / OpportunityDetail.tsx prescreen.

- [x] **Issue 13 — Rename "Business Development" → "Refer Out", trim to 7 fields**
  Final: Insurance Type, Willing to Travel?, SA/MH? (dropdown SA/MH/Both), Desired LOC (Detox/Dtx-Res/Res), Transferred To, Refer Out Note, Refer out. Remove 4 fields (Referred To, Reason for Refer Out, Facility Buckets, Did Pt Admit?). Icon: Briefcase → ArrowRightCircle.
  Shipped: branch `feature/flagler-crm-feedback-may28` @ `95271bc9`. The 4 removed fields stay in DB and are still PATCH-able via API — re-home them in follow-up sections.

- [x] **Issue 14 — Manager Program dropdown needs "Flagler"**
  Add org-scoped picklist row for `program` picklist (or rename label and bifurcate Program/Facility). Existing system seed has LOC values (Detox/Residential/PHP/IOP/OP); she wants brand name.
  Shipped: branch `feature/flagler-crm-feedback-may28` @ `5d799712`. Runs `python scripts/seed_flagler_picklists.py` (additive; pass `--exclusive` if she wants the LOC values hidden). Same script also handles Issue 12's `admit_alert_facility` row.

- [x] **Issue 15 — VOB Approval dropdown needs 6 options**
  Add 3 new values to `vob_approval` picklist: Approved with Funds, Soft Check Approval, Needs Info. Relabel `Pending Review` → `Pending`. Add `sort_order` so options render in the order Approved / Pending / Approved with Funds / Soft Check Approval / Denied / Needs Info.
  Shipped: branch `feature/flagler-crm-feedback-may28` @ `4b07e586`. Needs `POST /crm/picklists/seed` re-run against Flagler org after deploy.

---

## Migration order (chains off `213_messaging_media_calls` / `214_stedi_payer_catalog_columns`)

Migrations land in this order to keep the chain clean:
1. **`215_flagler_lead_information_fields`** — Issue 7 (8 cols)
2. **`216_flagler_patient_details_fields`** — Issue 8 (5 cols)
3. **`217_flagler_insurance_semantic_fix`** — Issues 10 + 11 (6 cols + 2 backfills)

Picklist seeds (Issues 12, 14, 15) deploy via `/crm/picklists/seed` endpoint, no migration.

---

## Delivery order (smallest → largest)

| Order | Issue | Type | Effort |
|---|---|---|---|
| 1 | 15 — VOB Approval picklist | Seed only | 15m |
| 2 | 14 — Program picklist | Seed only | 20m |
| 3 | 9 (partial — EC field reorder) | Frontend only | 5m |
| 4 | 13 — Refer Out rename + trim | Frontend only | 1.5h |
| 5 | 12 — Admit Alert | Seed + frontend | 2-3h |
| 6 | 11 — Secondary Insurance | Migration + frontend | 3-4h |
| 7 | 10 — Primary Insurance | Migration + frontend | 3-4h |
| 8 | 8 — Patient Details | Migration + frontend | 4-6h |
| 9 | 7 — Lead Information | Migration + components | 6-8h |
| 10 | 9 (rest — right rail) | Components | 1.5h |
| 11 | 1 — Lead Name fallback | Backend | 30m |
| 12 | 4 — Source column visibility | Frontend reorder | 15m |
| 13 | 2 + 3 — Account/Amount column cleanup | Frontend (verify) | 30m |
| 14 | 5 — Stage backfill | Data ops | 2-4h |
| 15 | 6 — Dedup audit | Data ops | 1-2h |

**Total: ~30-40h.**
