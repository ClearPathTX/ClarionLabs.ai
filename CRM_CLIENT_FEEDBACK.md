# CRM — Client Testing Feedback

> Working doc. Raw notes from the client land here, I triage each one.
> Cross-reference: `CRM_AUDIT_CHECKLIST.md` for pre-known issues.

---

## Session context

- **Tester:** (her name — pls fill in)
- **Tester role / facility:** (rep / admin / biller / manager?)
- **Date(s) of testing:** 2026-05-27
- **Environment URL:** (prod `app.clarionlabs.ai` or staging?)
- **Browser + OS:**
- **Logged in as (email / role):**
- **Org being tested:** Flagler (assumed — confirm)

---

## Feedback log — Round 1 (2026-05-27)

### F1 — "Pending VOB (Needs Follow Up)" stage option missing from dropdown

- **Where:** Lead detail page → Stage / Status dropdown (and possibly Create Lead modal)
- **What she said:**
  > "Stage at the top stage, 'Pending VOB (Needs Follow Up),' is not an available option. That's the first stage it would start in."
- **Expected:** A new lead's default starting stage should be "Pending VOB (Needs Follow Up)" and the option should be in the picklist.
- **Actual:** That option is missing from the dropdown.
- **My triage:**
  - [ ] Reproduced (need to log in as her org and check picklist values)
  - **Root cause hypothesis:** The dropdown reads from `/crm/picklists?name=lead_status` (per commit `bb8597b7` + the 8-value backfill in migration `218_lead_status_additions`). Either:
    - (a) The value wasn't seeded for her org by migration 218, OR
    - (b) It's in the hardcoded list of `CreateLeadModal.tsx` (which the audit's H6 flagged as still hardcoded), but missing OR named differently from what she expects
  - **Already in CRM_AUDIT_CHECKLIST.md as:** H6 (partial — `CreateLeadModal` still hardcoded; `LeadDetailSalesforce` is wired to picklist)
  - **Fix plan:**
    1. Read `alembic/versions/218_lead_status_additions.py` — does it include "Pending VOB (Needs Follow Up)"?
    2. Query her org's `crm_picklist_values WHERE name='lead_status'` in prod to see the actual list
    3. If missing → seed via `/crm/picklists/seed` or migration 219
    4. Wire `CreateLeadModal` to picklist API (closes H6)
  - [ ] Shipped:

---

### F2 — Rename "Prospect Status" → "Stage" (terminology)

- **Where:** Lead detail page, the field labelled "Prospect Status"
- **What she said:**
  > "Prospect Status (Change name to Stage)"
- **My triage:**
  - **Root cause:** UI label. Pure frontend find-replace in `LeadDetailSalesforce.tsx` and any other component using that label.
  - **Already in CRM_AUDIT_CHECKLIST.md:** No — terminology, not in audit
  - **Fix plan:** Grep frontend for `"Prospect Status"` and rename to `"Stage"`. Backend field name stays as-is (don't break DB / API contract).
  - [ ] Shipped:

---

### F3 — Strip " Lead Conversion" suffix from names in list view

- **Where:** `/crm/prospects` list view (routes to `Opportunities.tsx` per commit `9de4b906`)
- **What she said:**
  > "Remove Names + Lead Conversion from our list view under prospects."
- **My ORIGINAL (wrong) reading (2026-05-27):** thought "Names" and "Lead Conversion" were two column headers to delete.
- **Correct reading (2026-05-28, after she sent a screenshot):** Salesforce sync imports records with " Lead Conversion" literally appended to the name field (e.g. `"Jasminka Karalic Lead Conversion"`). She wants the suffix gone from the displayed name. The "+" in her message was a connector, not a "plus" between two columns.
- **My triage (corrected):**
  - **Root cause:** Source data — Salesforce stores Lead records with " Lead Conversion" appended after conversion; the sync writes that verbatim to `crm_enhancement.contact_name`.
  - **Fix shipped:** Display-side strip via `stripLeadConversionSuffix()` helper added to `Opportunities.tsx`, `Prospects.tsx`, and `ProspectDetail.tsx`. Strips both " Lead Conversion" (space-separated) and " - Lead Conversion" (hyphen-separated) suffixes. Case-insensitive.
  - **Why display-only, not DB rewrite:** Salesforce is upstream — if we rewrite our DB column, the next sync overwrites it. Display-strip is the only correct layer.
  - **DB column untouched:** future Salesforce data flows through as-is.
- [x] Shipped: F3 + missed `Opportunities.tsx` rename strings — main HEAD + deployed 2026-05-28 ~14:50 UTC

---

### F4 — Rename "Prospects" page → "Leads" + "Prospect Source" → "Lead Source"

- **Where:** Page header / nav + field label
- **What she said:**
  > "Change name from prospects to lead Source could show The Lead Source aka (Prospect Source) Would like this also changed from Prospect Source to Lead Source"
- **❓ Ambiguous — needs clarification.** Two possible reads:
  - (a) Rename the **page** "Prospects" → "Leads" (or → "Lead Source"?) AND rename the **field** "Prospect Source" → "Lead Source"
  - (b) Just normalize all "Prospect" → "Lead" terminology everywhere (page, column, field, nav)
- **My triage:**
  - **Client clarification (2026-05-27):** "leads and prospects are the same thing" — confirms unified terminology, use "Lead" everywhere in UI.
  - **Decision matrix:**
    - **UI labels:** "Prospect" → "Lead" everywhere (page titles, section headers, nav, breadcrumbs, button text, table column headers). ✅ DOING.
    - **Field labels:** "Prospect Source" → "Lead Source", "Prospect Information" → "Lead Information", etc. ✅ DOING.
    - **URL paths (`/crm/prospects`):** **Keeping for now** to not break bookmarks. Can add redirect from `/crm/prospects` → `/crm/leads` in a follow-up if she asks.
    - **Variable / function / type names in code:** Leave as-is — purely visual rename. Touching internal identifiers would force a much bigger refactor with no user-visible benefit.
    - **DB column names (`crm_enhancement.prospect_source` etc.):** Leave as-is — API contract preservation.
  - **Fix plan:** Frontend rename pass. Folded into Bundle 1.
  - [ ] Shipped:

---

### F5 — Move "How Did You Hear" field under "Lead Source"

- **Where:** Lead detail page, the form layout
- **What she said:**
  > "Move How Did you Hear to under the Lead Source"
- **My triage:**
  - **Root cause:** Field ordering in `LeadDetailSalesforce.tsx`.
  - **Fix plan:** Reorder the JSX. Trivial.
  - [ ] Shipped:

---

### F6 — Insurance Information: add Plan Type + Insurance Provider Phone

- **Where:** Lead detail → Insurance Information section
- **What she said:**
  > "Insurance Information (Needs to include Plan Type and Insurance Provider Phone number)"
- **My triage:**
  - **Root cause:** Missing fields in the UI section AND possibly missing DB columns.
  - **Backend check needed:**
    - `crm_lead_insurance` table — does it have `plan_type`? `insurance_phone`? (`vob_records` has `plan_type` + `insurance_phone` via migration 193 — may already exist)
    - If missing → migration 219 to add columns to `crm_lead_insurance` and/or `crm_enhancement`
  - **Frontend:** Add 2 inputs to the Insurance Info section. Plan Type probably a dropdown (HMO / PPO / EPO / POS / Medicare / Medicaid / Self-pay). Phone is a tel input with validation.
  - **Already in CRM_AUDIT_CHECKLIST.md:** No — new feature request
  - **Fix plan:**
    1. Verify column existence in prod schema
    2. Add column(s) if missing (migration 219)
    3. Add to Pydantic schema + serializer
    4. Add inputs to `LeadDetailSalesforce.tsx` Insurance section
    5. For Plan Type, seed a picklist `insurance_plan_type` so org admins can customize
  - [ ] Shipped:

---

### F7 — Insurance Information section: move "VERIFY TX LINK" + restyle to match Admit Alert layout

- **Where:** Lead detail → Insurance Information section (Primary Insurance card)
- **What she said (message 1, with screenshot of Insurance Information):**
  > "move this here and mimic primary insurance to look the same as secondary insurance"
  >
  > (Annotated screenshot — blue arrow from `VERIFY TX LINK` [top-left of Insurance Info card] pointing to the right column near the `RATE` field area)
- **What she said (message 2 — clarification, with screenshot of Admit Alert):**
  > "this should have the same lay out of this"
  >
  > (Sent a screenshot of the `Admit Alert` section, indicating that Admit Alert IS the layout target — likely both for Primary Insurance and (per message 1) for matching Secondary Insurance to it as well)
- **What I see in the two screenshots:**
  - **Current Insurance Information section (broken pattern):**
    - Two-column layout BUT inline edit chips per field (green ✓ / gray ✕ buttons beside `GROUP #` and `RATE` inputs)
    - `VERIFY TX LINK` field sits in the top-left position despite being a secondary action
    - Mix of read-mode (em-dash placeholders) and edit-mode (input field with chips) within the same card — inconsistent
  - **Admit Alert (the target pattern):**
    - Header with icon + section title (orange alert-circle, "Admit Alert" label)
    - Pure two-column grid, perfectly aligned vertical rhythm
    - All fields display in read-mode: uppercase gray label, em-dash placeholder when empty
    - No inline edit chips per field — clean display layer
    - Single action button at the bottom outside the grid (`ADMIT ALERT BY FACILITY`)
    - Field order on Admit Alert (left column → right column, top to bottom):
      - Left: FIRST NAME LAST INITIAL, PROJECTED ADMIT DATE/TIME, PROJECTED DISCHARGE PLAN, DISCUSSED TREATMENT PLAN, HOW PT REMAINING INSURED, NEEDS FMLA/COBRA, SPECIAL NOTES
      - Right: SUBSTANCE USAGE, PRIOR TREATMENT, MEDICAL ISSUES, PSYCH ISSUES, CURRENT MEDICATIONS, CURRENT LEGAL ISSUES
- **My triage:**
  - Three concrete asks rolled up:
    - **F7a — Move `VERIFY TX LINK`** off the top-left position of Insurance Information (toward the right column, near `RATE`, per arrow direction)
    - **F7b — Restyle Insurance Information to match Admit Alert layout** — drop the inline edit chips per field, use read-mode by default with click-to-edit (presumably), keep clean two-column grid alignment
    - **F7c — Mirror Primary Insurance and Secondary Insurance** so both cards share that same Admit-Alert-style pattern
  - **Root cause:** UI component pattern inconsistency. The Insurance Info card has a different edit affordance (per-field chips) than the rest of the lead detail view. Likely two different components in `LeadDetailSalesforce.tsx` or a shared component being conditionally rendered.
  - **Already in CRM_AUDIT_CHECKLIST.md:** No — UX consistency, not in audit
  - **Need to confirm with client:**
    1. **F7a — where exactly does VERIFY TX LINK go?** Right column under `RATE`? Inside the section header as a button? Or just "anywhere but top-left"?
    2. **F7b — confirm the edit pattern:** does she want fields to be click-to-edit (like Admit Alert appears to be) — single Edit affordance, no per-field chips? Or some other pattern?
    3. **Screenshot of the Secondary Insurance section** so we can compare what currently differs between Primary and Secondary, and confirm both should converge on the Admit Alert pattern
  - **Fix plan (pending answers):** Pure frontend refactor — likely replace the Insurance Info card markup with the same display-mode component used by Admit Alert, then reorder fields. No backend changes.
  - [ ] Shipped:

---

### F8 — Reference screenshot: Admit Alert Details from another system (likely her existing CRM / Salesforce)

- **Where:** Reference image only — not a specific screen in our app
- **What she said:**
  > "they sent this image"
- **What I see in the screenshot:**
  - Section header: `Admit Alert Details` (with chevron / collapsible)
  - Light theme card (white/blue background — NOT our dark theme)
  - Two-column grid, populated with real patient data for "Thomas L"
  - Inline pencil/edit icon next to **every field** (click-to-edit affordance per field)
  - Field labels above values (sentence case, not uppercase)
  - **Fields shown (left col → right col):**
    - Left: `First Name Last Initial` (Thomas L), `DOC` (Oxycodone / Kratom), `Projected LOC` (Detox/Res), `Committed length of stay` (45 days), `How is Pt. remaining insured` (FMLA)
    - Right: `Facility` (Flagler), `Medical Conditions` (long text — bulging discs L4/L5), `Psych Diagnosis` (Guest denies), `Medications` (Pregabalin / Oxycodone), `Special Notes` (FMLA/STD help, $150 travel cash)
- **Comparison vs. our current Admit Alert (F7's second screenshot):**

  | Their system (this screenshot) | Our system |
  |---|---|
  | First Name Last Initial | FIRST NAME LAST INITIAL ✓ same |
  | DOC (Drug of Choice) | SUBSTANCE USAGE (renamed) |
  | Projected LOC (Level of Care) | (missing in ours) |
  | Committed length of stay | (missing) |
  | How is Pt. remaining insured | HOW PT REMAINING INSURED ✓ |
  | Facility | (missing in Admit Alert — exists elsewhere) |
  | Medical Conditions | MEDICAL ISSUES (renamed) |
  | Psych Diagnosis | PSYCH ISSUES (renamed) |
  | Medications | CURRENT MEDICATIONS (renamed) |
  | Special Notes | SPECIAL NOTES ✓ |
  | — | PROJECTED ADMIT DATE/TIME (we have, theirs doesn't) |
  | — | PROJECTED DISCHARGE PLAN (we have) |
  | — | DISCUSSED TREATMENT PLAN (we have) |
  | — | NEEDS FMLA/COBRA (we have) |
  | — | PRIOR TREATMENT (we have) |
  | — | CURRENT LEGAL ISSUES (we have) |

- **My triage:**
  - **Ambiguous — needs clarification.** Three possible reads:
    - **(a) Field-set alignment** — she wants our Admit Alert to add the missing fields (`DOC`, `Projected LOC`, `Committed length of stay`, `Facility`) and rename ours to match (`Substance Usage` → `DOC`, `Medical Issues` → `Medical Conditions`, etc.)
    - **(b) Visual pattern reference** — she likes the inline pencil-edit-per-field affordance and wants us to copy that interaction model (this would actually CONTRADICT F7 which suggested moving AWAY from per-field edit chips in Insurance Info — needs reconciling)
    - **(c) Both** — adopt their field naming/set AND their click-to-edit interaction
  - **Related to:** F7 (Admit Alert was the layout reference she pointed to). This screenshot may be either reinforcing F7's pattern or adding new field-level requirements on top of it.
  - **Already in CRM_AUDIT_CHECKLIST.md:** No
  - **Need to confirm with client (ask in batch — see Open Questions):**
    1. **Is this a "match the field set" ask** (add DOC / Projected LOC / Committed length of stay / Facility and rename to match) — OR is it just "here's what we used to have, for reference"?
    2. **Is this a "match the interaction" ask** (use per-field pencil-edit icons) — OR purely a visual layout reference?
    3. If renaming fields (Substance Usage → DOC, Medical Issues → Medical Conditions): is that just the **label**, or should the DB column also rename? (Strongly recommend label-only — preserves API contract.)
    4. Should the **field set** of our Admit Alert match theirs exactly (drop Projected Admit Date/Time, Projected Discharge Plan, Discussed Treatment Plan, Prior Treatment, Needs FMLA/COBRA, Current Legal Issues that don't appear in theirs)? Or are those ours-only and she's keeping them?
  - **Fix plan (pending answers):** Depends entirely on which interpretation. Could be anywhere from 0-line (pure reference) to migration + Pydantic + UI work.
  - [ ] Shipped:

---

### F9 — Canonical disposition list — restrict to her 17 values

- **Where:** Lead detail → Disposition dropdown (and any place a disposition picklist appears)
- **What she said:**
  > "Only want dispositions listed for the ones provided."
  >
  > Needs F/U
  > Needs Assessment
  > Pending VOB
  > Approved for Admission
  > Pending Admit
  > Rebook
  > Admitted
  > Referred Out
  > Long Term Follow Up
  > Do not call
  > Waiting On Direction
  > Clinically/Medically Denied
  > Financially Declined
  > No Coverage/State Insurance
  > Unqualified
  > DWA
  > MHS Facility Call
- **My triage:**
  - **17 values total.** Composition:
    - **Pipeline-stage-shaped** (7): Needs F/U, Needs Assessment, Pending VOB, Approved for Admission, Pending Admit, Rebook, Admitted
    - **Post-pipeline / nurturing** (2): Referred Out, Long Term Follow Up
    - **Closed-lost reasons** (5): Clinically/Medically Denied, Financially Declined, No Coverage/State Insurance, Unqualified, DWA
    - **Special states** (3): Do not call, Waiting On Direction, MHS Facility Call
  - **⚠ Terminology ambiguity — needs clarification:**
    In our codebase **Status / Stage** (pipeline progression) and **Disposition** (call outcome) are two separate picklists. Her list mixes both concepts:
    - Pipeline-stage values like "Pending VOB", "Pending Admit", "Admitted" usually live on **Status / Stage**
    - Outcome values like "Do not call", "Clinically Denied", "DWA" usually live on **Disposition**
    - **She may mean:**
      - **(a)** Replace the **Disposition** picklist contents with exactly these 17 values (and leave Stage as-is)
      - **(b)** She uses "disposition" loosely to mean the lead's current state, and wants this list to drive **Stage / Status** as the unified field
      - **(c)** Some hybrid — split the 17 across both picklists by category
  - **Cross-reference with F1:** F1 wanted "Pending VOB (Needs Follow Up)" as a stage. Her F9 list has both "Pending VOB" AND "Needs F/U" as separate entries — so F1's "Pending VOB (Needs Follow Up)" was likely the *combined* state of "Pending VOB" stage + "Needs F/U" disposition, not a single picklist value. **This argues for interpretation (a): keep Stage and Disposition separate, lock Disposition to these 17.**
  - **Cross-reference with the code:** [opportunities.py:47-55](app/routes/crm/opportunities.py#L47-L55) — current `CANONICAL_PIPELINE_STAGES` = `["Pending VOB", "Needs Assessment", "Approved to Admit", "Rebook", "Pending Admit", "Admitted", "Long Term Follow Up"]`. Note "Approved **to** Admit" vs her "Approved **for** Admission" wording.
  - **Decode needed:**
    - **DWA** = ? ("Discharged Without Approval" / "Did not Want Admit" / "Decided Walk-Away"?) — confirm spell-out
    - **MHS Facility Call** = ? (Mental Health Services? Multi-Hour Stay?) — confirm
    - **"No Coverage/State Insurance"** — single picklist value with the slash, or two separate values?
  - **Already in CRM_AUDIT_CHECKLIST.md:** Tangentially relates to M7 (picklist seed has no role gate) but the request itself is data, not bug
  - **Need to confirm with client:**
    1. Is this list for **Disposition** specifically, or for **Stage**, or both unified into one field?
    2. If for Disposition only — what does she want the **Stage** picklist values to be? Same list? Subset? Different list?
    3. Spell out: **DWA**, **MHS Facility Call**
    4. Should this list **replace** the current Disposition values, or be **added** to them? (Confirm her phrase "Only want dispositions listed for the ones provided" means "exclusive — remove others")
    5. Per-org or system-wide? (Picklists are per-org.)
  - **Fix plan (pending answers):**
    1. Seed her org's `crm_picklist_values` rows for `name='disposition'` (and/or `name='lead_status'`)
    2. Deactivate (or delete?) existing values not in her 17
    3. Verify dropdown reads from picklist API in BOTH `LeadDetailSalesforce` AND `CreateLeadModal` (closes F1's H6 remnant)
  - [ ] Shipped:

---

### F10 — Add "Manager" and "HFA/Finance Details" sections to Lead Detail (after Secondary Insurance)

- **Where:** Lead detail page, placement = **after Secondary Insurance section**
- **What she said:**
  > "it's a section in their prospect after secondary insurance"
  >
  > (Reference screenshot from her existing CRM — same light-theme style as F8)
- **What I see in the screenshot:**

  **Top sliver visible:** `Plan Type 2` field — appears to be the LAST field of Secondary Insurance (useful for F6/F7 — confirms Plan Type is a Secondary Insurance field too).

  **Section 1: `Manager`** (collapsible header, two-column grid, pencil-edit per field)
  - Left column:
    - `VOB Approval`
    - `VOB Approved/Denied By`
    - `VOB Denial Reason`
    - `VOB Approved` (checkbox — dotted square indicator)
    - `Minimum Amount Needed`
    - `Good Payer/Submit To Google` (checkbox)
    - `VOB Approval Notes`
  - Right column:
    - `PA Approval Status`
    - `PA Reviewed By`
    - `Program`
    - `PA Approval Notes`
    - `File Priority`
    - `Loss QA`
    - `Loss Review by:`

  **Section 2: `HFA/Finance Details`** (collapsible header — only the top visible, rest cut off in screenshot)
  - Left column (visible): `Total Amount Collected`, (more cut off)
  - Right column (visible): `Billing Account #`, (more cut off)

- **My triage — verified against current code:**
  - **Manager section: DOES NOT EXIST.** Grepped `LeadDetailSalesforce.tsx` — no `<CollapsibleSection title="Manager">`. Needs to be built from scratch.
  - **HFA / Finance Details section: ALREADY EXISTS** at [LeadDetailSalesforce.tsx:1244-1262](Front_End_UI/clearpath-ui/src/pages/LeadDetailSalesforce.tsx#L1244-L1262), AND with **more fields** than her reference screenshot shows:
    - Already has: Total Amount Collected, Billing Account #, Amount Collected, Date Processed, Type of Payment (dropdown: Cash/Credit Card/Insurance/Check/Wire/Other), Processed By, Financial Notes, Add. Funds Collected, Add. Funds Date, Was HFA Discussed For Flight/PR, Add. Funds By, Ct HFA'd Travel
    - All bound to columns on `lead` (i.e. `crm_enhancement`): `total_amount_collected`, `billing_account_number`, `amount_collected`, `date_processed`, `type_of_payment`, `processed_by_user_id`, `additional_funds_collected`, `additional_funds_date`, `hfa_discussed_for_travel`, `additional_funds_by_user_id`, `cost_hfa_travel`
  - **Current section ordering in LeadDetailSalesforce.tsx:**
    1. Prospect Information (line 725)
    2. Patient Information (802)
    3. Address Information (816)
    4. Emergency Contacts (828)
    5. Insurance Information (848)
    5b. Secondary Insurance (862)
    6. VOB (876)
    7. B.E.N. Eligibility Verification (951)
    8. Financials (1229)
    9. **HFA / Finance Details (1245)** ✓ already exists
    10. Travel (1265)
    11. Admit Alert (1287)
  - **Her ask** ("after secondary insurance") would insert **Manager** between line 873 (end of Secondary Insurance) and line 876 (start of VOB).
  - **Manager section fields — verified against prod DB (2026-05-27):**
    **ALL 14 fields are MISSING from `crm_enhancement`.** Migration 161 added these fields to the **VOB record table** (`crm_vob_records`), not to the lead table. Existing VOB-related columns on `crm_enhancement` are limited to: `vob_status`, `vob_verified`, `vob_working`, `vob_priority`, `vob_checked_at`, `vob_pulled_by_user_id`, `vob_pulled_date` — none of the "approval / PA / loss / good payer" fields exist on the lead.

#### F10 — Annotated screenshot: fields to ADD

Marking the screenshot from F10 — `❌ = needs new DB column + UI` · `✓ = exists in our system already`:

```
┌─ Manager (DOES NOT EXIST — entire section must be built) ─┐
│                                                             │
│  LEFT COLUMN                       RIGHT COLUMN             │
│  ❌ VOB Approval                   ❌ PA Approval Status    │
│  ❌ VOB Approved/Denied By         ❌ PA Reviewed By        │
│  ❌ VOB Denial Reason              ❌ Program               │
│  ❌ VOB Approved (checkbox)        ❌ PA Approval Notes     │
│  ❌ Minimum Amount Needed          ❌ File Priority         │
│  ❌ Good Payer/Submit To Google    ❌ Loss QA               │
│  ❌ VOB Approval Notes             ❌ Loss Review by:       │
│                                                             │
└─────────────────────────────────────────────────────────────┘

┌─ HFA / Finance Details (ALREADY EXISTS — line 1244) ──────┐
│                                                             │
│  ✓ Total Amount Collected          ✓ Billing Account #      │
│  ✓ Amount Collected                ✓ Date Processed         │
│  ✓ Type of Payment (dropdown)      ✓ Processed By           │
│  ✓ Financial Notes (full-width)                             │
│  ✓ Add. Funds Collected            ✓ Add. Funds Date        │
│  ✓ Was HFA Discussed For Flight/PR ✓ Add. Funds By          │
│  ✓ Ct HFA'd Travel                                          │
│                                                             │
│  ⚠ Her screenshot cut off below "Total Amount Collected" /  │
│    "Billing Account #" — need full screenshot to see if any │
│    fields in her version are missing from ours.             │
└─────────────────────────────────────────────────────────────┘
```

**Net work for F10:**

| What | Count | Effort |
|---|---|---|
| New DB columns (migration 219) | **14 columns** on `crm_enhancement` | medium |
| Pydantic schema + serializer updates | 1 file (`schemas.py`) + lead serializer | small |
| New picklists to seed | `vob_approval` (Approved/Denied/Pending), `pa_approval_status` (Approved/Denied/Pending Review), `program`, `file_priority` (High/Med/Low?), `loss_qa` (likely Yes/No) | medium |
| New User-FK lookups | `vob_approved_by_user_id`, `pa_reviewed_by_user_id`, `loss_review_by_user_id` | small |
| New collapsible section in `LeadDetailSalesforce.tsx` | 14 `<EditableField>` between line 873 and 876 | small |
| HFA section changes | **none** — already built. Pending full screenshot to confirm parity. | 0 |

**Open question to confirm before I migrate:**
- Should the `vob_approval` field be a **new column** on the lead, or should it **point to the existing VOB record** (`crm_vob_records.status`)? Same question for `pa_approval_status`. **Recommended:** put the manager-level fields on `crm_enhancement` directly (denormalized, fast read at lead-detail render) but also write-back to the VOB record on save. Confirm with client whether the Manager section should drive the VOB record or be independent.
  - **HFA section still partially cut off in screenshot** — but since the section already exists with 12 fields, the right comparison now is: **what's in our current HFA section that her reference doesn't show, and vice versa?** Less urgent — she may already be satisfied with what we have.
  - **HFA acronym:** Still need her to spell it out. Going by our field names ("Was HFA Discussed For Flight/PR", "Ct HFA'd Travel"), HFA appears to be the org's internal jargon for some kind of travel funding/financial assistance — not standard healthcare terminology. Confirm with client.
  - **Already in CRM_AUDIT_CHECKLIST.md:** No
  - **Need to confirm with client:**
    1. **Full screenshot of HFA/Finance Details** — current one cuts off after `Total Amount Collected` / `Billing Account #`
    2. **HFA acronym** — what does it stand for?
    3. Is the **Manager section** access-gated? (i.e. only managers see it, reps don't? — would influence RBAC)
    4. **VOB Approval** field — is this a checkbox (approved yes/no), a status enum (pending/approved/denied), or a free-text field? Her screenshot shows it as an editable field but unclear type. Note: she also has a separate `VOB Approved` checkbox AND a `VOB Approved/Denied By` field — multiple VOB-related fields.
    5. **`Loss QA`** — what does this field track? (Quality Assurance review of lost-lead reasons? Yes/no flag? Free text?)
    6. **`File Priority`** values? (High/Medium/Low? Numbers?)
  - **Fix plan (pending full screenshot + answers):**
    1. Audit which columns already exist in prod (via ECS exec into prod DB)
    2. Migration 219 for any missing columns (likely a handful)
    3. Pydantic + serializer updates
    4. Add two new sections to `LeadDetailSalesforce.tsx`
    5. Apply RBAC if Manager section is role-gated
  - **Effort estimate:** Larger than other items — likely 4-8 hours depending on how many columns are missing
  - [ ] Shipped:

---

## Open questions for the client

> Park ambiguous stuff here. Ask in batch to not nickel-and-dime her.

- [ ] **F1:** What's her org? (so we can check her picklist values directly) — assumed Flagler
- [ ] **F4:** Page rename target — "Leads" or "Lead Source"?
- [ ] **F4:** Should the URL `/crm/prospects` also change, or just the label?
- [ ] **F4:** Any other "Prospect" labels we should change while we're in there?
- [ ] **F6:** Is "Plan Type" a free-text field or a dropdown? If dropdown, what options does she want?
- [ ] **F3:** Confirm column names exactly — "Names" (plural?) and "Lead Conversion" — screenshot would help

---

## Triage roll-up

| # | Summary | Severity | Already-known? | Backend? | Frontend? | DB migration? | Status |
|---|---------|----------|----------------|----------|-----------|---------------|--------|
| F1 | Missing "Pending VOB (Needs Follow Up)" stage | **Blocker** (default stage missing) | H6 (partial) | seed picklist | wire dropdown | maybe | needs repro |
| F2 | Rename "Prospect Status" → "Stage" | Polish | No | No | Yes | No | ready to ship |
| F3 | Remove 2 columns from Prospects list | Polish | No | No | Yes | No | needs col names |
| F4 | "Prospect" → "Lead" terminology pass | Polish | No | maybe (route?) | Yes | No | needs clarification |
| F5 | Move "How Did You Hear" under "Lead Source" | Polish | No | No | Yes | No | ready to ship |
| F6 | Add Plan Type + Insurance Phone fields | Feature gap | No | maybe | Yes | maybe | needs schema check |

**Suggested bundle for first PR (everything that's "ready to ship" + cheap):**
F2 + F5 (pure UI rename + reorder) — ship in 30 min, give her a quick win.

**Suggested bundle for second PR (the bigger feature work):**
F1 + F6 — both involve picklist seeding + possibly migrations. Ship together.

**Holding pen until she answers:**
F3 (need exact column names), F4 (need scope of rename).
