# Flagler CRM — Post-Deploy Verification Test Plan

**Tester pair:** Ben + Claude
**Test account:** `onboarding@flagler.com` / `test1234`
**URL (prod):** https://www.clarionlabs.ai
**Estimated time:** 30–45 minutes
**Sister doc:** [FLAGLER_TESTING_ISSUES.md](FLAGLER_TESTING_ISSUES.md) — the original 15 issues this plan verifies.

---

## How to use this plan

Walk through it top-to-bottom. Each test is numbered. When we hit one, I'll
say "**Test N — ready**" and you do the click/observation. Reply with
**PASS**, **FAIL**, or **SKIP** plus a one-liner if anything looks off. I'll
mark the box in this file. Anything that fails goes into a rollback
conversation before we continue.

Marking convention:
- `[ ]` not run yet
- `[x]` PASS
- `[!]` FAIL — see note
- `[~]` SKIP / N/A

---

## PART A — Pre-flight (run BEFORE we touch the UI)

Verifies the deploy + data steps from `FLAGLER_TESTING_ISSUES.md` actually
landed. If any of these fail, fix before continuing to Part B — UI tests
will give misleading results against a half-deployed stack.

### A1 — Backend deploy succeeded

- [ ] ECS service `clearpath-backend` shows the new task definition active
  and `desiredCount == runningCount` (no rolling-back instances).

```bash
AWS_PROFILE=default aws ecs describe-services \
  --cluster clearpath-prod --services clearpath-backend \
  --query 'services[0].{td:taskDefinition,desired:desiredCount,running:runningCount,deployments:length(deployments)}' \
  --region us-east-2
```
Expected: `deployments == 1`, `desired == running`.

### A2 — Alembic head reached `224_flagler_lead_information_fields`

- [ ] DB migration chain is at the new head.

```sql
SELECT version_num FROM alembic_version;
-- Expected: 224_flagler_lead_information_fields
```

If it's stuck on `220_f6_f10_lead_detail_columns` or a CPTS revision, this
is the recurring CPTS alembic conflict — run the reset from CLAUDE.md
runbook and re-apply.

### A3 — All 19 new columns exist on `crm_enhancement`

- [ ] Schema reflects migrations 221 → 224.

```sql
SELECT column_name, data_type
FROM information_schema.columns
WHERE table_name = 'crm_enhancement'
  AND column_name IN (
    'insurance_obtained_by_user_id','pa_completed_by_user_id','closer_assist_user_id',
    'finances_disclosed_by_user_id','pitch_1','pitch_2','inbound_referral_org','comments',
    'preferred_name','is_transgender','guest_email','time_zone','patient_ssn_encrypted',
    'subscriber_name','subscriber_relationship','member_id','funding_type',
    'sec_funding_type','sec_verify_tx_link'
  )
ORDER BY column_name;
-- Expected: 19 rows
```

### A4 — Issue 15: VOB Approval picklist has 6 values on the Flagler org

- [ ] Picklist re-seed against the Flagler org applied the new order.

```sql
SELECT value, label, display_order, is_default, is_active
FROM crm_picklist_values
WHERE organization_id = 'cf436d1f-fe96-4a84-a15e-7530d8eb6b90'
  AND picklist_name  = 'vob_approval'
ORDER BY display_order;
-- Expected order:
--   approved              | Approved              | 0
--   pending               | Pending               | 10  (is_default = true)
--   approved_with_funds   | Approved with Funds   | 20
--   soft_check_approval   | Soft Check Approval   | 30
--   denied                | Denied                | 40
--   needs_info            | Needs Info            | 50
```

If Flagler is still on the old 3-value set, the re-seed step from the
runbook didn't run.

### A5 — Issues 12 + 14: Flagler-scoped picklists seeded

- [ ] `program = Flagler` and `admit_alert_facility = Flagler` rows exist
  for the Flagler org.

```sql
SELECT picklist_name, value, label, is_default, is_active
FROM crm_picklist_values
WHERE organization_id = 'cf436d1f-fe96-4a84-a15e-7530d8eb6b90'
  AND picklist_name IN ('program', 'admit_alert_facility')
ORDER BY picklist_name, display_order;
-- Expected: at least 2 rows, both label "Flagler", both is_default=true
```

If missing, run:
```bash
docker exec clearpath-backend python scripts/seed_flagler_picklists.py
```

### A6 — Issue 6 dedup hash backfill ran

- [ ] Null-hash row count on Flagler dropped significantly from the
  pre-fix baseline.

```sql
SELECT
  COUNT(*) FILTER (WHERE contact_phone_hash IS NULL) AS null_phone_hash,
  COUNT(*) FILTER (WHERE contact_email_hash IS NULL) AS null_email_hash,
  COUNT(*) FILTER (WHERE contact_name_hash  IS NULL) AS null_name_hash,
  COUNT(*) AS total
FROM crm_enhancement
WHERE organization_id = 'cf436d1f-fe96-4a84-a15e-7530d8eb6b90';
```

The percentages should now be only "rows with no source phone/email/name
at all" (genuinely unhashable). The original audit report from
`audit_flagler_data_quality.py` is the comparison baseline.

### A7 — CloudFront invalidation completed (frontend)

- [ ] New JS bundle is being served, not the cached pre-deploy version.

```bash
AWS_PROFILE=default aws cloudfront list-invalidations \
  --distribution-id E1LWSDOK3PHD72 --region us-east-2 \
  --query 'InvalidationList.Items[0].{id:Id,status:Status,created:CreateTime}'
```
Expected: a recent (today) `Status: Completed` invalidation.

If not, fire one:
```bash
AWS_PROFILE=default aws cloudfront create-invalidation \
  --distribution-id E1LWSDOK3PHD72 --paths '/*' --region us-east-2
```

---

## PART B — UI verification as `onboarding@flagler.com`

Sign in at https://www.clarionlabs.ai with `onboarding@flagler.com` /
`test1234`. **Use an incognito/private window** to bypass any stale
browser cache that survived the CloudFront invalidation.

---

### Test 1 — Opportunities list: Lead Name fallback fixed (Issue 1)

**Steps:**
1. Navigate to **CRM → Opportunities** (`/saas/crm/opportunities`).
2. Scroll through the first 2 pages of the list.

**Expected:**
- No row displays a literal `Lead #10340505` style synthetic ID in the
  Lead Name column.
- Rows with no contact_name show a phone number, email, or
  `Unnamed Lead` (last resort) — never the synthetic ID.

**Status:** `[ ]` PASS / FAIL / SKIP — note:

---

### Test 2 — Opportunities list: ACCOUNT and Amount columns gone (Issues 2 + 3)

**Steps:**
1. On the same Opportunities list, look at the column headers.

**Expected:**
- Header order: `# · Lead Name · Source · Stage · Last Activity · Lead Owner`
- **No ACCOUNT column. No Amount column.**

**Status:** `[ ]` PASS / FAIL — note:

---

### Test 3 — Opportunities list: Source column visible early (Issue 4)

**Steps:**
1. Same view, confirm Source is the **2nd visible column**, directly
   after Lead Name.
2. Resize the browser to a narrower width (1280px → 1024px). Source
   should still be visible without horizontal scrolling.

**Expected:**
- Source pill (with the Google Ads / Meta Ads / CTM icon) is the 2nd
  data column at all common viewport widths.

**Status:** `[ ]` PASS / FAIL — note:

---

### Test 4 — Stage distribution looks plausible (Issue 5)

**Steps:**
1. Same Opportunities list. Scan the Stage column for the first 50 rows.

**Expected:**
- Stages should be a **mix** — not 100% "Pending VOB" anymore.
- Specifically expect to see at least 2–3 distinct stages in the first 50
  rows (`Needs Assessment`, `Approved to Admit`, etc.) per the Flagler
  SF import.

**Acceptable result if stages are still concentrated:** Issue 5's
status-source backfill was documented as not-automated — running the
"re-import with `source_status` capture" path is a separate workstream
that may not be done. SKIP this test if the source backfill is still
pending and document it in the note.

**Status:** `[ ]` PASS / FAIL / SKIP — note:

---

### Test 5 — Duplicates-hidden ratio dropped (Issue 6)

**Steps:**
1. Look at the "**X duplicates hidden**" pill at the top of the list.
2. Compare the ratio to baseline (was 1,064 hidden on 82,315 items =
   ~1.3%).

**Expected:**
- Ratio is materially higher than 1.3% — likely 5–20% depending on how
  many rows had recoverable phone/email values.

**Status:** `[ ]` PASS / FAIL — note pre vs post ratio:

---

### Test 6 — Open a lead, observe the page loads with floating right rail (Issue 9 right rail)

**Steps:**
1. Click any lead from the Opportunities list.
2. Land on the lead detail page.
3. On a screen ≥ 1280px wide, observe the right edge of the page.

**Expected:**
- A floating "PATIENT QUICK REFERENCE" card on the right edge.
- Shows Phone, Email, Address.
- Each row has a copy icon. Click one → it briefly shows `✓` and the
  value is copied to clipboard (paste to verify).
- Card stays visible as you scroll down through Lead Info / Patient
  Details / Insurance sections.

**Status:** `[ ]` PASS / FAIL — note:

---

### Test 7 — Lead Information section: 20 fields in spec order (Issue 7)

**Steps:**
1. On the lead detail page, scroll to the first section "Lead Information".
2. Compare the field set against the spec.

**Expected (LEFT column, top to bottom):**
1. Account Name
2. Opportunity ID (formatted `L-{number}`, read-only with mono font)
3. Opportunity Owner (user dropdown)
4. Insurance Obtained By (user dropdown)
5. PA Completed By (user dropdown)
6. Pitch 1 (textarea)
7. Pitch 2 (textarea)
8. Closer (user dropdown)
9. Finances Disclosed by (user dropdown)
10. Assigned Agent (user dropdown)

**Expected (RIGHT column):**
1. Lead Source
2. Inbound Referral Organization
3. How did you hear about us?
4. Qualifying Factors (read-only pills)
5. Stage (select)
6. Disposition (select)
7. Closer Assist (user dropdown)
8. Comments (textarea)
9. Last Note Date/Time (placeholder `—` for now)
10. Last Written Note (placeholder `—` for now)

**Probe:** click "Insurance Obtained By" dropdown → confirm it lists
Flagler team members (Michelle, A Morgan, E Fryover, etc.). Pick one,
refresh, verify it sticks.

**Status:** `[ ]` PASS / FAIL — note:

---

### Test 8 — Patient Details section: 16 fields + new columns (Issue 8)

**Steps:**
1. Scroll to "Patient Details" section.
2. Compare field set against spec.

**Expected (LEFT column):** Opportunity Name · First Name Last Init ·
Preferred Name · DOB · Age · Birth Sex · Transgender · Caller Phone

**Expected (RIGHT column):** Guest Phone · Guest Email · Address · City ·
Home State · Zip · Time Zone · SSN

**Above the grid:** "Caller is Patient" checkbox toggle.

**Probe:**
- Edit "Preferred Name" → save → refresh → confirm persists.
- Toggle "Transgender" → save → refresh → confirm persists.
- Enter a Time Zone (`America/New_York`) → save → confirm.
- Enter an SSN (`123-45-6789`) → save → reopen → confirm field still
  shows (note: PHI encryption may mask on re-read depending on UI;
  inspect the network response for `patient_ssn_encrypted` value).

**Status:** `[ ]` PASS / FAIL — note:

---

### Test 9 — Emergency Contacts: field order Name → Relationship → Phone → Email (Issue 9 reorder)

**Steps:**
1. Scroll to "Emergency Contacts" section.

**Expected:**
- EC1 and EC2 each have **4 fields in this exact order**:
  Name, Relationship, Phone, Email.
- Relationship sits in slot 2, NOT slot 4.

**Status:** `[ ]` PASS / FAIL — note:

---

### Test 10 — Primary Insurance: 6 left / 5 right column-major (Issue 10)

**Steps:**
1. Scroll to "Insurance Information".

**Expected (LEFT — Policy):** Insurance Provider · Member ID · Group
Number · Insurance Provider Phone · Plan Type · Funding Type

**Expected (RIGHT — Subscriber):** Subscriber Name · Subscriber
Relationship · Subscriber Employer · Subscriber DOB · VerifyTX Info

**Probe:**
- Click "Subscriber Relationship" dropdown → values should be
  Self / Spouse / Parent / Child / Other.
- Click "Funding Type" → Self-Funded / Fully-Insured / Government /
  Marketplace (or a Flagler-customized list if Michelle seeded one).
- Edit Member ID → save → confirm persists.
- Subscriber DOB → must accept a date picker (type="date"), not a text input.

**Status:** `[ ]` PASS / FAIL — note:

---

### Test 11 — Secondary Insurance: same layout, DOB is now Date (Issue 11)

**Steps:**
1. Scroll to "Secondary Insurance" section.

**Expected:**
- Mirrors Primary's 6-left/5-right layout exactly with `Secondary `-
  prefixed labels.
- Secondary Subscriber DOB renders a date picker (not a text input).
- Funding Type + VerifyTX Info appear on the spec'd sides.

**Probe:**
- Enter a date in Secondary Subscriber DOB via picker → save → refresh
  → confirm date renders correctly (no String→Date conversion errors in
  the network panel).

**Status:** `[ ]` PASS / FAIL — note:

---

### Test 12 — Manager section: VOB Approval has 6 values, Program has Flagler (Issues 14 + 15)

**Steps:**
1. Scroll to "Manager" section.

**Expected — VOB Approval dropdown:** click it. Values in this order:
1. Approved
2. Pending (default)
3. Approved with Funds
4. Soft Check Approval
5. Denied
6. Needs Info

**Expected — Program dropdown:** click it. Values include "Flagler".
The default (preselected for new leads) is "Flagler".

**Probe:**
- Set VOB Approval to "Soft Check Approval" → save → refresh → confirm.
- Set Program to "Flagler" → save → refresh → confirm.

**Status:** `[ ]` PASS / FAIL — note:

---

### Test 13 — Admit Alert: 10 fields with new dropdowns + Facility (Issue 12)

**Steps:**
1. Scroll to "Admit Alert" section.

**Expected — 10 fields, 5×2 column-major layout:**
- LEFT: First Name Last Initial · DOC · Projected LOC · Committed length
  of stay · How is Pt. remaining insured
- RIGHT: Facility · Medical Conditions · Psych Diagnosis · Medications ·
  Special Notes

**Expected — dropdowns:**
- Projected LOC: Detox / Dtx/Res / Res
- How is Pt. remaining insured: FMLA / LOA / Premium Payments Made /
  Spouse on plan / Dependent on plan / Other
- Facility: Flagler

**Probe:**
- Pick "Dtx/Res" for Projected LOC → save → confirm.
- Pick "FMLA" for remaining insured → save → confirm.
- Pick "Flagler" for Facility → save → confirm.

**Not expected (REMOVED):** No "Admit Alert by Facility" checkbox grid.
No Projected Admit Date/Time, Prior Treatment, Projected Discharge Plan,
Discussed Treatment Plan, Needs FMLA/COBRA, or Current Legal Issues
fields in THIS section. (They may still appear in other sections;
that's intentional.)

**Status:** `[ ]` PASS / FAIL — note:

---

### Test 14 — Refer Out section: renamed + 7 fields (Issue 13)

**Steps:**
1. Scroll to find the section.

**Expected:**
- **Section title is "Refer Out"** — NOT "Business Development".
- Icon: arrow-right-circle (not briefcase).
- 7 fields in column-major:
  - LEFT: Insurance Type · SA/MH? · Desired LOC · Refer Out Note
  - RIGHT: Willing to Travel? · Transferred To · Refer out (checkbox)
- SA/MH? renders a dropdown (SA / MH / Both) — not a text input.
- Desired LOC renders a dropdown (Detox / Dtx/Res / Res).

**Not expected (REMOVED):** No Referred To, Reason for Refer Out,
Facility Buckets, or Did Pt Admit? fields in this section.

**Status:** `[ ]` PASS / FAIL — note:

---

### Test 15 — End-to-end PATCH round-trip (sanity check on new columns)

**Steps:**
1. Pick a lead that you'll mark with a "VERIFIED-2026-05-28" tag.
2. Fill in across multiple new fields:
   - Lead Info: Pitch 1 = "Test pitch ABC", Comments = "Verification 5/28"
   - Patient Details: Preferred Name = "TestPref", Time Zone =
     "America/Los_Angeles"
   - Primary Insurance: Member ID = "TEST-001", Funding Type = "Self-Funded"
   - Manager: VOB Approval = "Approved with Funds"
3. Refresh the page.
4. Open browser DevTools → Network → look at the
   `GET /crm/leads/{id}` response body.

**Expected:**
- Every value you typed reads back from the API response.
- No fields returned as `undefined`/`null` for the ones you just set.
- No console errors on save.

**Status:** `[ ]` PASS / FAIL — note any field that didn't round-trip:

---

## PART C — Edge cases & regression probes (10 min)

Optional but recommended — catches the "we fixed Flagler but broke
internal users" class of regression.

### C1 — Internal CRM user (`benjamin@clearpathtx.com`) sees an unchanged UI

- [ ] Sign in as `benjamin@clearpathtx.com` in a separate window. The
  same sections render with appropriate content for the internal multi-
  facility view. No fields appear empty or break.

### C2 — Another SaaS tenant's Program picklist is unaffected

- [ ] If you have credentials for a non-Flagler SaaS tenant, sign in and
  confirm their Program dropdown still shows their own values
  (Detox/Residential/PHP/IOP/OP system defaults), NOT "Flagler".

### C3 — Mobile viewport doesn't lose data

- [ ] At < 1280px width, the floating Patient Quick Reference card
  HIDES (not displayed). All patient phone/email/address data is still
  reachable inline inside the Patient Details section.

### C4 — `tsc -b` + `pytest tests/test_crm*` pass post-deploy

- [ ] Inside the prod-image container (or staging):
```bash
docker exec clearpath-backend python -m pytest tests/test_crm_leads.py \
  tests/test_crm_flagler_feedback.py -q
```

---

## PART D — Open questions for Michelle (consolidate after testing)

These were flagged in `FLAGLER_TESTING_ISSUES.md` open-questions block
and weren't resolved before shipping. After we finish testing, ping her
with these:

1. **Member ID vs Policy Number** — are these the same field on her
   insurance cards, or distinct identifiers? Currently we kept both.
2. **`referred_to` vs `transferred_to`** — keep both, pick one, or merge?
   Issue 13 removed `referred_to` from the UI but kept the column.
3. **Program vs Facility** — both dropdowns show "Flagler". Same field
   at different granularity, or distinct? If same, consolidate.
4. **Address field on EC** — confirm she meant the right-rail (current
   interpretation), not an EC address column.
5. **VerifyTX Info type** — URL or free-text notes? Currently rendered
   as URL.
6. **`Did Pt Admit?`** — confirm it's surfaced in Manager/Admit Alert
   workflow somewhere; remove the column if not.
7. **VOB Approval picklist scope** — should the 3 new values
   (Approved with Funds / Soft Check Approval / Needs Info) be system-
   default for all tenants, or Flagler-only? Currently system-default.

---

## PART E — Rollback plan

If something breaks badly in production:

### Frontend-only failure (UI looks broken but backend is OK)

```bash
# Revert the deployed S3 bundle to the previous build
aws s3 sync s3://clearpath-frontend-prod-backup/ s3://clearpath-frontend-prod/ \
  --delete --region us-east-2
aws cloudfront create-invalidation --distribution-id E1LWSDOK3PHD72 \
  --paths '/*' --region us-east-2
```

### Backend / migration failure

```bash
# Roll the ECS service back to the previous task definition revision.
# This DOES NOT reverse the migration — migrations are forward-only in
# practice. The new columns will sit unused until you re-deploy.
AWS_PROFILE=default aws ecs update-service \
  --cluster clearpath-prod --service clearpath-backend \
  --task-definition clearpath-backend:<prev-revision-number> \
  --region us-east-2
```

### Picklist value mishap on Flagler org

```sql
-- Restore prior 3-value VOB Approval picklist for Flagler:
UPDATE crm_picklist_values
   SET is_active = false
 WHERE organization_id = 'cf436d1f-fe96-4a84-a15e-7530d8eb6b90'
   AND picklist_name  = 'vob_approval'
   AND value IN ('approved_with_funds','soft_check_approval','needs_info');

-- Restore original display_order:
UPDATE crm_picklist_values SET display_order = 0  WHERE organization_id = 'cf436d1f-...' AND picklist_name='vob_approval' AND value='pending';
UPDATE crm_picklist_values SET display_order = 10 WHERE organization_id = 'cf436d1f-...' AND picklist_name='vob_approval' AND value='approved';
UPDATE crm_picklist_values SET display_order = 20 WHERE organization_id = 'cf436d1f-...' AND picklist_name='vob_approval' AND value='denied';
```

### Subscriber-name column data move regret

Migration 221 copied `primary_subscriber` → `subscriber_relationship`.
The source column is untouched, so the inverse is a no-op:

```sql
-- Roll back by clearing the new column; primary_subscriber is still
-- the source of truth.
UPDATE crm_enhancement
   SET subscriber_relationship = NULL
 WHERE organization_id = 'cf436d1f-fe96-4a84-a15e-7530d8eb6b90';
```

---

## Summary scoreboard

Fill in after testing:

| Section | Tests | PASS | FAIL | SKIP |
|---|---|---|---|---|
| Pre-flight (A) | 7 | | | |
| UI verification (B) | 15 | | | |
| Edge cases (C) | 4 | | | |
| **Total** | **26** | | | |

**Sign-off date:** ____________________
**Sign-off by:** Ben Castro · Claude

> When the FAIL count is 0 and any SKIPs are documented as deferred, the
> Flagler 2026-05-28 feedback work is complete. Close the open questions
> in PART D with Michelle and archive `FLAGLER_TESTING_ISSUES.md` +
> `FLAGLER_VERIFICATION_TEST_PLAN.md` into `docs/archive/`.
