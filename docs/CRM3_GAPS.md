# CRM3 — Outstanding Gaps & Handoff Context

> Self-contained handoff doc. Paste this into another chat to continue the work.
> Companion to [CRM3.md](CRM3.md) — the original May 8 implementation plan.

**Status as of 2026-05-11:** 9 of 12 items production-ready as-is. 3 hard blockers + 12 soft gaps documented below.

---

## Project setup (for the new chat)

- **Repo:** ClarionLabs.ai — multi-tenant SaaS for behavioral health marketing analytics + CRM
- **Path:** `/Users/benjamincastro/Documents/GitHub/ClarionLabs.ai`
- **Branch:** `main` (production)
- **Deployed image in sync with main** as of commit `177d985b` (2026-05-11). Verify on entry with `git status` + `git log --oneline -5`.

**Key references:**
- Plan: [docs/CRM3.md](CRM3.md) — 12 items, meeting May 8 with Michelle Lago (admissions director)
- Project guide: [CLAUDE.md](../CLAUDE.md) — multi-tenancy, RLS, deploy script
- CRM backend: [app/routes/crm/](../app/routes/crm/) (33 modules)
- CRM frontend: [Front_End_UI/clearpath-ui/src/pages/](../Front_End_UI/clearpath-ui/src/pages/) + [Front_End_UI/clearpath-ui/src/components/crm/](../Front_End_UI/clearpath-ui/src/components/crm/)
- All models in single file: [app/models/sqlalchemy_models.py](../app/models/sqlalchemy_models.py)

**Deploy:**
```bash
AWS_PROFILE=AdministratorAccess-101248947959 ./scripts/deploy-ecs.sh --env production --service backend
# Or, if SSO broken: AWS_PROFILE=default ./scripts/deploy-ecs.sh ...
# Frontend: separate S3 + CloudFront flow (see CLAUDE.md)
```

**Conventions:**
- DB: `get_db()` activates RLS via `app.current_org_id`. Never bypass. All CRM tables are org-scoped.
- Tests: SQLite in-memory. Use `pytest`, mock external services (Claude, SES, Redis).
- Logging: `from loguru import logger` — never `print()`.

---

## Hard blockers (3) — must fix before client go-live

### 🔴 B1. Cross-biller VOB queue leak (Item 5)

**Problem:** [vob_records.py:563-679](../app/routes/crm/vob_records.py#L563-L679) — the `GET /vob-queue` endpoint has no biller-scope filter. Every biller in an org sees every other biller's VOBs. If Michelle has 2 billing partners, they'll see each other's work.

**Fix:** Around line 588-616 (where status/facility/pulled_by/priority filters are applied), add:
```python
if is_biller_role(user, org_id, app_db):
    query = query.filter(or_(
        CRMVOBRecord.pulled_by_user_id == user.id,
        CRMVOBRecord.pulled_by_user_id.is_(None),
    ))
```
Plan wording: "biller sees VOBs assigned to them OR unassigned."

**Test:** Create 2 biller users, assign different VOBs, log in as each → confirm they only see their own + unassigned.

---

### 🔴 B2. Refer Out modal can't send email (Item 9)

**Problem:** Backend endpoint [leads.py:1804-1933](../app/routes/crm/leads.py#L1804-L1933) supports `recipient_email` and sends a PDF-attached email when present. But the frontend modal [ProspectDetail.tsx:2619-2698](../Front_End_UI/clearpath-ui/src/pages/ProspectDetail.tsx#L2619-L2698) doesn't collect a recipient email — so the email path is wired in code but unreachable from the UI.

**Fix sequence** (modal at lines 2619-2698):
1. Add `recipient_email` input (`type="email"`) below the existing fields
2. Add a "Send patient summary PDF" checkbox; only POST `recipient_email` to the API when checked
3. Pass `recipient_email` through `crmApi.referOutLead(lead_id, { ..., recipient_email })`

**Three related gaps in the same item:**
- Endpoint at [leads.py:1804-1933](../app/routes/crm/leads.py#L1804-L1933) **does not set `lead.status = 'referred_out'`** — add this so the lead actually moves to the "Referred Out" kanban column. The picklist value already exists at [picklists.py:67](../app/routes/crm/picklists.py#L67).
- Endpoint **does not link to CRMContact**. Query for a contact where `account_type='referral_source'` and the account name matches `referral_org` (case-insensitive); store the link in `lead.referred_to_contact_id` (verify field exists or add it).
- Modal "Referral Org" field is plain text input ([line 2629-2634](../Front_End_UI/clearpath-ui/src/pages/ProspectDetail.tsx#L2629-L2634)). Convert to an autocomplete fed by `crmApi.getContacts({ account_type: 'referral_source' })`.

**Test:** Submit Refer Out with email checked → confirm email arrives at the recipient with PDF attached and the lead moves to "Referred Out" stage.

---

### 🔴 B3. Custom stages above the canonical 7 silently drop leads (Item 11)

**Problem:** [opportunities.py:626-670](../app/routes/crm/opportunities.py#L626-L670) hardcodes `CANONICAL_PIPELINE_STAGES` (7 stages). The `/opportunities/stats/by-stage` endpoint (powering the Seller Hub pipeline bar) always returns exactly those 7 in fixed order. The `normalize_status_to_stage()` function ([opportunities.py:131-169](../app/routes/crm/opportunities.py#L131-L169)) returns `None` for any stage label outside the canonical 7, which **excludes that lead from the pipeline display entirely.**

The Kanban view ([Opportunities.tsx:42-62](../Front_End_UI/clearpath-ui/src/pages/Opportunities.tsx#L42-L62)) is org-aware and renders all picklist stages, so **Kanban and Seller Hub disagree** if the org has more than 7 stages.

**Two paths to ship:**

- **Path A — confirm with Michelle (cheap, 0 hr):** if her stages match the canonical 7 (possibly renamed but same shape), this is fine as-is. Seed her org's picklist with her labels mapped to the 7 slots.
- **Path B — refactor (3-4 hr):** make `/opportunities/stats/by-stage` query the org picklist and return whatever stages it has. Then loosen `normalize_status_to_stage()` to accept any label from the org's `pipeline_stage` picklist, falling back to the hardcoded mapping only when the picklist has no match. Test with an org that has 9 custom stages.

**Action item:** Ask Michelle for her stage list before Tuesday. If she has the 7 → Path A. Otherwise → Path B.

---

## Soft gaps (12) — quality fixes, mostly small

### 🟡 S1. Prospects nav tab not hidden when flag set (Item 1)

**File:** [CRMLayout.tsx:32-44, 105-108](../Front_End_UI/clearpath-ui/src/components/crm/CRMLayout.tsx#L32-L44)

**Fix:** Around line 105-108, after the `isBiller` filter, add:
```tsx
const skipProspect = orgCrmConfig.skip_prospect_stage === true
const visibleNavItems = ... .filter((i) => !skipProspect || i.label !== 'Prospects')
```
**Test:** Toggle `skip_prospect_stage` to true in CRMSettings → confirm Prospects tab disappears.

---

### 🟡 S2. ProspectDetail disposition hardcoded (Item 2)

**File:** [ProspectDetail.tsx:1978-1987](../Front_End_UI/clearpath-ui/src/pages/ProspectDetail.tsx#L1978-L1987)

**Fix:** Replace hardcoded 8 values with `usePicklists()` hook (same pattern as [CreateLeadModal.tsx:112-120](../Front_End_UI/clearpath-ui/src/components/crm/CreateLeadModal.tsx#L112-L120)). Picklist name is `"disposition"`.

**Test:** Add a custom disposition value in CRMSettings → confirm it appears on the prospect detail page.

---

### 🟡 S3. "Approve w/ Funds" buried in modal (Item 3)

**File:** [VOBDetailDrawer.tsx:883-900](../Front_End_UI/clearpath-ui/src/components/crm/VOBDetailDrawer.tsx#L883-L900)

**Fix:** On `status === 'pending_approval'`, render three buttons instead of two: Approve / Approve w/ Funds / Deny. Each opens the approval-notes modal with the corresponding intent.

**Test:** Click "Approve w/ Funds" directly from the drawer footer (not through a modal).

---

### 🟡 S4. No SPA route guard for biller (Item 5)

**File:** [Front_End_UI/clearpath-ui/src/App.tsx](../Front_End_UI/clearpath-ui/src/App.tsx) and/or `ProtectedRoute.tsx`

**Fix:** When `orgCrmConfig.user_role === 'biller'`, redirect any `/crm/*` path except `/crm/vob-dashboard` to `/crm/vob-dashboard`. Today the backend 403s but the page still renders first.

**Test:** Log in as biller → manually navigate to `/crm/prospects` → should bounce to VOB dashboard.

---

### 🟡 S5. No UI to assign biller role (Item 5)

**Problem:** Backend API supports it ([saas_invitation_api.py:318](../app/routes/saas_invitation_api.py#L318)), but no frontend page lets an admin set someone's role to `biller`. Onboarding a billing company today requires `psql` or a `curl`.

**Fix:** Add a "Team Members" section to [CRMSettings.tsx](../Front_End_UI/clearpath-ui/src/pages/CRMSettings.tsx) — list `OrganizationMember` rows with a role dropdown (admin/member/viewer/rep/biller).

**Test:** Set a user to biller via the UI → confirm they see only the VOB Queue tab.

---

### 🟡 S6. Insurance "Patient is not the subscriber" toggle (Item 6)

**File:** [DetailSections.tsx:263](../Front_End_UI/clearpath-ui/src/components/crm/DetailSections.tsx#L263)

**Status:** Currently implemented as a `Subscriber Name` select with options (Self / Spouse / Parent / etc.) instead of a checkbox toggle that hides/shows subscriber fields. Functionally captures the same data.

**Action:** Confirm with Michelle whether the select is acceptable. If she wants the toggle, replace the select with a checkbox `is_patient_subscriber` that conditionally renders the subscriber name/DOB/employer block.

---

### 🟡 S7. `vob_in_progress` email defaulted off (Item 7)

**File:** [crm_notification_service.py:74](../app/services/crm_notification_service.py#L74)

**Fix:** One-line change — flip `"email": False` → `True` for the `vob_in_progress` entry in `DEFAULT_PREFS`. Plan said managers should get both in-app + email.

**Test:** Transition a VOB to `in_progress` → confirm manager receives email.

---

### 🟡 S8. No `admit_alert` in-app event (Item 7)

**Files:** [crm_notification_service.py:17](../app/services/crm_notification_service.py#L17) (CRM_EVENT_TYPES) + [leads.py:1564-1598](../app/routes/crm/leads.py#L1564-L1598) (admit trigger)

**Status:** Welcome letter + admin alert **emails** fire correctly via [leads.py:1564-1598](../app/routes/crm/leads.py#L1564-L1598). What's missing is the **in-app bell notification** for the rep — `admit_alert` isn't in CRM_EVENT_TYPES so it can't fire.

**Fix:** Add `'admit_alert'` to `CRM_EVENT_TYPES` (line 17) and `DEFAULT_PREFS` (`{in_app: True, email: False}` — emails are handled separately via templates). In [leads.py:1564-1598](../app/routes/crm/leads.py#L1564-L1598) add a `notify_crm_event(db, org_id, 'admit_alert', lead.assigned_to_user_id, ...)` call after the template sends.

**Test:** Mark a lead as admitted → confirm assigned rep gets an in-app notification AND the welcome/admin emails still fire.

---

### 🟡 S9. No system note for pitch outcome (Item 10)

**File:** [notes.py:237-251](../app/routes/crm/notes.py#L237-L251)

**Fix:** After the `pitch_note` is saved, if `metadata_json.get('pitch_outcome') in ('successful', 'unsuccessful')`, create an additional row with `note_type='system'`, content `f"Pitch outcome: {outcome}"`. Plan called this out explicitly.

---

### 🟡 S10. Pitch Note button + endpoint not gated (Item 10)

**Files:**
- Button: [ProspectDetail.tsx:1642-1645](../Front_End_UI/clearpath-ui/src/pages/ProspectDetail.tsx#L1642-L1645) — wrap in `{opp.vob_verified && (...)}` (plan: visible only after VOB approved)
- Endpoint: [notes.py:526-582](../app/routes/crm/notes.py#L526-L582) (`/pitch-notes/recent`) — currently accessible to all org users. Plan said "for managers."
- Dashboard card: [CRMHome.tsx:938-976](../Front_End_UI/clearpath-ui/src/pages/CRMHome.tsx#L938-L976) — currently visible to all users.

**Fix:** Add role check (admin/manager) on the endpoint and conditional rendering on the card.

---

### 🟡 S11. CRMSettings allows >7 pipeline stages with no warning (Item 11)

**File:** [CRMSettings.tsx](../Front_End_UI/clearpath-ui/src/pages/CRMSettings.tsx)

**Fix:** Either prevent adding more than 7 `pipeline_stage` values, OR show a warning banner "Seller Hub pipeline display supports only the 7 canonical stages. Custom stages above 7 will only appear in the Kanban." (Moot if you take Path B on B3 above.)

---

### 🟡 S12. @Mention emails have no deep link (Item 12)

**File:** [crm_notification_service.py:134-139](../app/services/crm_notification_service.py#L134-L139)

**Status:** Email body is just `<p>{message}</p>`. The `extra_data` dict (with `lead_id`, `note_id`, `room_id`) is stored on the Notification row but not used in the email.

**Fix:** Build a small helper that emits a deep link based on event type:
```python
frontend_url = os.environ.get('FRONTEND_URL', 'https://www.clarionlabs.ai')
link = f"{frontend_url}/crm/prospects/{extra_data['lead_id']}"
body_html = f"<p>{message}</p><p><a href='{link}'>View in ClarionLabs</a></p>"
```
**Test:** Get @-mentioned → check email has clickable link to the prospect.

---

## Bonus: items to ask Michelle about

These aren't bugs — they're product/design questions surfaced during the audit:

1. **Stage names (Item 11).** What are her 7 (or N) pipeline stages exactly? Determines B3 path.
2. **Insurance toggle (Item 6 / S6).** Current implementation uses a Subscriber Name dropdown instead of a "Patient is not the subscriber" checkbox. Confirm she's OK with that.
3. **`facility_contact_email` (Item 8).** Where does this come from per facility? Today it's a single value in `org.settings['crm']['facility_contact_email']`. Multi-facility orgs may need per-facility recipient.
4. **VOB form layout (Item 4).** She owed us the form layout via WhatsApp. Default template is generic — branded version uses `org.settings.branding.logo_url`.
5. **Email templates (Item 8).** She owed us welcome letter + admin alert templates. The seed default works but is generic.
6. **Staff list.** She owed us 8 staff + her = 9 user accounts. Needed before any client testing.
7. **Billing company contact info.** Needed for the biller user account (S5).

---

## Suggested execution order

1. **Tuesday morning:** Confirm Michelle's stage names → resolve B3 (Path A or B).
2. **B1 (cross-biller leak)** — 1 hr, immediate ship. Must precede first biller login.
3. **B2 (Refer Out modal)** — 2-3 hr. Three sub-fixes (recipient_email, status change, contact link).
4. **S5 (biller assignment UI)** — 2-3 hr. Needed for biller onboarding.
5. **S4 (SPA biller redirect)** — 30 min.
6. **S7, S8 (notification defaults + admit event)** — 30 min.
7. **S1, S2 (cosmetic conditional rendering)** — 30 min.
8. **S9-S12** — batch in one PR, ~2 hr.
9. **S11** — defer until B3 path is chosen.
10. **S3, S6** — defer; ask Michelle first.

**Total estimate to clear all gaps:** ~12-15 hours, mostly small surgical changes. Items 4 and 8 (the heavyweight pieces) are already done.

---

## Per-item status snapshot

| # | Item | Status | Real Blocker? |
|---|---|---|---|
| 1 | Merge Prospects into Single Workspace | ⚠ | No — S1 |
| 2 | Disable Delete, Enforce Disposition | ✅ | No — S2 cosmetic |
| 3 | VOB 6-Stage Workflow | ✅ | No — S3 UX nit |
| 4 | VOB PDF Gen + Auto-Parse | ✅ | No |
| 5 | VOB Biller External User Role | ⚠ | **Yes — B1, S4, S5** |
| 6 | Insurance Form Field Changes | ✅ | No — S6 design Q |
| 7 | Notification & Email Triggers | ✅ | No — S7, S8 |
| 8 | Welcome Letters & Admin Alerts | ✅ | No |
| 9 | Refer Out Feature | ⚠ | **Yes — B2** |
| 10 | Pitch Notes | ✅ | No — S9, S10 |
| 11 | Custom Stage Names | ⚠ | **Conditional — B3 depends on Michelle** |
| 12 | Internal Messaging @Mention Email | ✅ | No — S12 |
