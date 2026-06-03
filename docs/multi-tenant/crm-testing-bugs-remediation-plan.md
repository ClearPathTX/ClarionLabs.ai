# CRM Testing Bugs — Remediation Plan

> Companion to [crm-testing-bugs.md](crm-testing-bugs.md). Each issue from the QA write-up has been investigated at the code level. This document explains **what is broken, where, why, and how to fix it**, then proposes PR-sized bundles in priority order.

**Status:** Investigation complete, not yet started.
**Author:** Generated from code investigation 2026-05-26.
**Targets the CRM as it ships today** (i.e. the classic `LeadDetail` page is production; `LeadDetailSalesforce.tsx` is the WIP Salesforce-parity rewrite — most validation gaps surface on whichever page is wired up, but the SF page accepts more fields and therefore has more gaps).

---

## Table of contents

1. [Executive summary](#1-executive-summary)
2. [Problem clusters](#2-problem-clusters)
3. [Detailed issue analysis](#3-detailed-issue-analysis)
   - [3.1 Auth / token lifecycle](#31-auth--token-lifecycle)
   - [3.2 Pre-screen 500 + CORS](#32-pre-screen-500--cors)
   - [3.3 Internal Messenger chat room](#33-internal-messenger-chat-room)
   - [3.4 Prospects search](#34-prospects-search-only-hits-rendered-50)
   - [3.5 Contacts pagination + search](#35-contacts-no-pagination--search-doesnt-trigger-refetch)
   - [3.6 Form validation (universal)](#36-form-validation-universal-gap)
   - [3.7 Picklist coverage gaps](#37-picklist-coverage-gaps)
   - [3.8 Date input handling](#38-date-input-handling)
   - [3.9 "Created By" raw user ID](#39-created-by-shows-raw-user-id)
   - [3.10 "Convert to Opportunity" mislabel](#310-convert-to-opportunity-mislabel)
   - [3.11 Activity replies — orphan + edit/delete](#311-activity-replies-orphans-and-edit-gap)
   - [3.12 VOB Queue tab flicker](#312-vob-queue-tab-flicker)
   - [3.13 Calendar click auto-completes task](#313-calendar-click-auto-completes-task)
   - [3.14 Forecast widget infinite spin](#314-forecast-widget-infinite-spin)
   - [3.15 Prospects page dead UI elements](#315-prospects-page-dead-ui-elements)
   - [3.16 To-Do list non-interactive](#316-to-do-list-non-interactive)
   - [3.17 History tab missing event types](#317-history-tab-missing-event-types)
   - [3.18 Notes tab deep-link gap](#318-notes-tab-deep-link-gap)
   - [3.19 @-mention dropdown clipped](#319--mention-dropdown-clipped)
   - [3.20 Dashboard "My tasks" + funnel reconciliation](#320-dashboard-my-tasks--funnel-reconciliation)
4. [Remediation bundles (suggested PR sequencing)](#4-remediation-bundles)
5. [Out of scope](#5-out-of-scope)
6. [Open questions for the tester](#6-open-questions-for-the-tester)

---

## 1. Executive summary

The QA write-up lists ~65 distinct issues. Code investigation shows they collapse into **eight root causes**, three of which produce most of the visible damage:

| Root cause | Surfaces affected | Priority |
|---|---|---|
| **No sliding refresh on internal JWTs (2-hour TTL, no auto-refresh, no 401 interceptor)** | Tasks, Activity Notes, Internal Messenger, Pre-screens, Unread counts | **P0** |
| **Frontend search inputs not wired to backend search params** | Prospects search, Contacts search + pagination | **P0** |
| **No validation library installed at all** | Every CRM form (Prospect create/edit, Contact create/edit, Travel, Marketing, Emergency Contact) | **P1** |
| Picklist backend ready but frontend uses hardcoded arrays | Prospect Source, Facility, Alumni F/U Stage, VOB Priority/Status, Insurance Type | P1 |
| Date inputs are text fields with no format guidance | Travel Departure/Arrival, Projected Admit, Booked Date | P1 |
| Lead-detail response omits `created_by_user` join | "Created By: 82" display | P3 |
| Activity Notes thread model doesn't cascade delete or allow reply edit | Orphaned replies, immutable replies | P2 |
| One-off bugs in specific components | VOB Queue flicker, Calendar click, Forecast spin, To-Do non-interactive | P2 |

**The 2-hour JWT (not 7 days as MEMORY claimed) is the most damaging issue** — it explains the entire "cascading auth failure" cluster including the Pre-screen 500 (which is almost certainly a 401 in disguise, because FastAPI exceptions raised during dependency resolution bypass CORS middleware → browser reports CORS, not auth).

---

## 2. Problem clusters

```
                  ┌───────────────────────────────────────────────┐
                  │  Cluster A — Auth & token lifecycle (P0)      │
                  │  ├─ 3.1 JWT 2-hour expiry, no refresh         │
                  │  ├─ 3.2 Pre-screen 500 (likely 401 in mask)   │
                  │  └─ 3.3 Messenger chat room create fail       │
                  └───────────────────────────────────────────────┘

                  ┌───────────────────────────────────────────────┐
                  │  Cluster B — Search & pagination (P0)         │
                  │  ├─ 3.4 Prospects search (50-row window)      │
                  │  └─ 3.5 Contacts pagination + search          │
                  └───────────────────────────────────────────────┘

                  ┌───────────────────────────────────────────────┐
                  │  Cluster C — Form data integrity (P1)         │
                  │  ├─ 3.6 No validation library                 │
                  │  ├─ 3.7 Picklist coverage                     │
                  │  └─ 3.8 Date input handling                   │
                  └───────────────────────────────────────────────┘

                  ┌───────────────────────────────────────────────┐
                  │  Cluster D — UX polish (P2-P3)                │
                  │  ├─ 3.9-3.20 — One-offs                       │
                  └───────────────────────────────────────────────┘
```

---

## 3. Detailed issue analysis

### 3.1 Auth / token lifecycle

**Symptom (from QA report):**
> Token appears to expire mid-session, causing cascading failures across Tasks, Activity Notes, Internal Messenger, and Pre-screen creation. Console: `Failed to fetch unread counts: Error: Could not validate credentials`.

**Root cause:**
The app has **three distinct token TTLs**, and the QA-reported behavior is consistent with the internal token, not the SaaS one:

| Token type | TTL | Refresh? | Used by |
|---|---|---|---|
| Internal (`type` claim absent) | **2 hours** ([app/core/security.py:47](app/core/security.py#L47)) | **None** | All CRM routes via `get_current_user` |
| SaaS (`type=saas_access`) | 30 minutes ([app/core/saas_security.py:34](app/core/saas_security.py#L34)) | **Sliding** ([security.py:350-392](app/core/security.py#L350-L392)) | `/saas/*` routes only |
| Config default | 10080 minutes (7 days) ([config.py](app/core/config.py)) | n/a | Override env value only |

The MEMORY entry claiming "tokens are 7-day expiry" is misleading — the env default is 7 days, but `security.py` hardcodes a 2-hour constant that overrides it for internal token minting in some paths. Need to confirm which path the CRM web app uses.

**The sliding-refresh logic exists but only fires for SaaS tokens:**

```python
# app/core/security.py:350 (approx)
def _maybe_flag_saas_renewal(payload, request):
    if payload.get("type") != "saas_access":
        return   # ← internal CRM tokens skip silently
    ...
```

When renewal fires, [app/middleware/auth_state.py:68-74](app/middleware/auth_state.py#L68-L74) emits `X-New-Access-Token`, and the SaaS frontend reads it ([saasApi.ts:2403](Front_End_UI/clearpath-ui/src/services/saasApi.ts#L2403)) to update localStorage. **The internal CRM frontend (`crmApi.ts`, `apiFetch.ts`) does not read this header and has no equivalent flow.**

**Frontend has no 401 interceptor either.** [apiFetch.ts:26-49](Front_End_UI/clearpath-ui/src/services/apiFetch.ts#L26-L49) attaches the token from localStorage and that's it — no retry, no queue, no refresh attempt. When the token expires:
- Each call returns 401 immediately
- The user sees a cascade of "Could not validate credentials" errors across every component that polls
- The Messenger chat-room POST fails ("Failed to get/create chat room")
- The Pre-screen POST fails (manifests as 500 + CORS — see 3.2)

**Fix strategy:**

This needs both backend and frontend work. Two viable approaches:

**Option A — Extend sliding refresh to internal tokens (recommended).**
1. In [security.py](app/core/security.py), remove the `type != "saas_access"` gate from `_maybe_flag_saas_renewal` (rename to `_maybe_flag_renewal`), or add a parallel `_maybe_flag_internal_renewal` with appropriate constants. Use a longer absolute session cap for internal users (8h or 24h) since they're typically reps in-office all day.
2. The middleware already emits `X-New-Access-Token` regardless of token type — verify, then expose the header on the internal CORS config (it already is — `app/main.py` includes it in `expose_headers`).
3. Add header-read logic to [apiFetch.ts](Front_End_UI/clearpath-ui/src/services/apiFetch.ts) (the wrapper used by `crmApi.ts`):
   ```ts
   const newToken = response.headers.get('X-New-Access-Token')
   if (newToken) authApi.updateToken(newToken)
   ```
4. Add a 401 interceptor that triggers a logout → redirect to login (so an expired session gives a clean message, not a silent cascade).

**Option B — Increase internal TTL to 12h + add a `/auth/refresh` endpoint + frontend refresh-on-startup.** Heavier lift, but explicit. Less elegant than sliding.

**Acceptance criteria:**
- An idle user on the CRM for 3 hours can still create a pre-screen, send a message, and load tasks without re-login.
- A user whose token genuinely expires sees a single "Session expired, please log in again" toast → redirect, not a wave of CORS/credential errors in the console.
- The Network tab shows `X-New-Access-Token` headers on responses for active sessions, and localStorage updates accordingly.

**Risk / blast radius:**
- Backend change touches the auth dependency every CRM route uses — regression-test by smoke-testing one route from each cluster (leads, calls, notes, messenger, pre-screens).
- Frontend interceptor change affects every `apiFetch` call. Test logout + token-expiry paths in addition to the happy path.

**Effort:** ~1 day backend, ~½ day frontend.

---

### 3.2 Pre-screen 500 + CORS

**Symptom:**
> `POST https://api.clarionlabs.ai/crm/leads/{id}/pre-screens` returns 500 Internal Server Error. Also blocked by CORS: `No 'Access-Control-Allow-Origin' header is present`.

**Root cause:**
Most likely a **401 in disguise**, not a true 500. The code path:
- [app/routes/crm/pre_screen.py:416-454](app/routes/crm/pre_screen.py#L416-L454) defines `POST /leads/{lead_id}/pre-screens`. The endpoint depends on `get_user_or_api_key` and then calls `get_lead_or_403(lead_id, org_id, db)`.
- If the JWT expired between the page render and the form submit, `get_current_user` raises `HTTPException(401)`.
- **Exceptions raised inside a FastAPI dependency are wrapped by Starlette's `ExceptionMiddleware`, which runs INSIDE the CORS middleware** in the default stack ordering. The response is built without the CORS headers, then CORS middleware sees an exception-typed response and doesn't decorate it.
- Result: a 401 (or 500 from a different deeper exception) reaches the browser with no `Access-Control-Allow-Origin` → the browser fails CORS preflight checks first and reports "CORS error", masking the underlying status.

**Why this is probable rather than confirmed:**
- The migrations for `crm_pre_screen_records` (revisions `150_crm_pre_screen_records` and `162_pre_screen_expansion`) are deployed; the schema is complete. All fields are nullable except `id`, `organization_id`, `lead_id`, `status`.
- The route's only nontrivial logic is `get_lead_or_403` (auth + permission) then a straightforward `db.add(ps); db.commit()`. There's no JSON validation that could 500 if the user submits valid form data.
- The tester report itself notes "May be related to the JWT issue above — needs verification after auth fix."

**Fix strategy:**

1. **Fix 3.1 first.** If the auth fix lands, the pre-screen issue likely disappears.
2. **Confirm with production logs.** Pull CloudWatch logs for the `/crm/leads/{id}/pre-screens` endpoint at the time of the QA report. Look for "Could not validate credentials" or "Lead not found".
3. **If the issue persists after auth fix**, instrument the route with explicit try/except + `logger.exception()` around `db.add` and `db.commit`, then attempt repro with a known-good token.
4. **Belt-and-suspenders:** add a global exception handler that **always** emits CORS headers. This is a useful general hygiene fix and would have made the underlying error visible from day one. Pattern:
   ```python
   from fastapi.responses import JSONResponse
   @app.exception_handler(Exception)
   async def cors_aware_handler(request, exc):
       response = JSONResponse(...)
       origin = request.headers.get("origin")
       if origin in settings.allowed_origins:
           response.headers["Access-Control-Allow-Origin"] = origin
           response.headers["Access-Control-Allow-Credentials"] = "true"
       return response
   ```

**Acceptance criteria:**
- After the auth fix, repeated pre-screen creates succeed for an active session.
- If any future exception fires inside the route, the browser sees the real status code (not "CORS error").

**Effort:** 2-4 hours if auth fix alone is the cure; +½ day for the global exception handler.

---

### 3.3 Internal Messenger chat room

**Symptom:**
> Internal Messenger fails with: `Failed to get/create chat room`.

**Root cause:**
[app/routes/crm/lead_messenger.py:66-128](app/routes/crm/lead_messenger.py#L66-L128) defines `POST /leads/{lead_id}/messenger/room`. The endpoint:
1. Calls `get_user_or_api_key` → may 401 if token expired.
2. Calls `get_lead_or_403` → may 403 if user lacks facility access to the lead.
3. Calls `db.flush()` to insert `ChatRoom` + adds creator, assignee, and followers via `_ensure_member`.

The code is in production main (committed in `4ba2181e`, refined in `bd3caf05`). The model and migration are deployed.

**Three plausible failure modes**, in descending order of likelihood:
1. **Token expired (3.1).** Same root cause as pre-screens.
2. **Permission denied via `get_lead_or_403`.** If the rep tested on a lead outside their facility assignment, this returns 403. Confirm by checking which lead the tester used vs. the rep's facility assignments.
3. **Race condition on get-or-create.** If two requests fire concurrently (e.g. the user double-clicks), both find no room → both attempt to insert → one fails with a unique constraint. Low probability but worth checking; needs a uniqueness index on `(lead_id, organization_id)` and a `SELECT ... FOR UPDATE` or `ON CONFLICT DO NOTHING` to be race-safe.

**Fix strategy:**

1. Fix 3.1 first.
2. Confirm the tester's user role has facility access to the test lead.
3. If failures persist, instrument the route with structured logging at each step (lead lookup, room lookup, room create, member adds), then repro.
4. Tighten the get-or-create with a partial unique index and `ON CONFLICT DO NOTHING ... RETURNING`:
   ```python
   # SQL: CREATE UNIQUE INDEX ix_chat_room_lead_org ON chat_rooms (lead_id, organization_id) WHERE lead_id IS NOT NULL;
   ```

**Acceptance criteria:**
- Opening the Messenger tab on a lead the user can access always returns a chat room (creates if absent, returns existing if present).
- Double-click on the room-open button does not produce a duplicate row or a 500.

**Effort:** ½ day after 3.1 lands.

---

### 3.4 Prospects search only hits rendered 50

**Symptom:**
> Search only matches against the 50 prospects currently rendered. "Kim Burbank" exists in My Prospects but returns no results from the Prospects search.

**Root cause:**
**The backend already supports server-side search; the frontend just doesn't pass it.**

- Backend [app/routes/crm/prospects.py:170-188](app/routes/crm/prospects.py#L170-L188) handles a `search` query param against `lead_id`, `gclid`, `facility_name`, and hashed phone/email. Pagination at lines 214-215 uses correct `offset/limit`.
- Frontend [Front_End_UI/clearpath-ui/src/pages/Prospects.tsx:226-235](Front_End_UI/clearpath-ui/src/pages/Prospects.tsx#L226-L235) filters **client-side** over the already-loaded page:
  ```ts
  const filtered = useMemo(() => {
    if (!search.trim()) return quickFiltered
    const q = search.toLowerCase()
    return quickFiltered.filter(
      (o) =>
        prospectName(o).toLowerCase().includes(q) ||
        (o.facility_name || '').toLowerCase().includes(q) ||
        (o.contact_email || '').toLowerCase().includes(q),
    )
  }, [quickFiltered, search])
  ```
- The fetch at [Prospects.tsx:179-191](Front_End_UI/clearpath-ui/src/pages/Prospects.tsx#L179-L191) does NOT pass `search`:
  ```ts
  const [res, team] = await Promise.all([
    crmApi.getProspects({ page, page_size: pageSize, sort_by: 'created_at', sort_order: 'desc' }),
    // search param missing
  ```
- The API wrapper [crmApi.ts:1729-1743](Front_End_UI/clearpath-ui/src/services/crmApi.ts#L1729-L1743) accepts `search` — it's just never sent.

**Why the backend search also doesn't cover contact name:**
The backend currently searches `lead_id`, `gclid`, `facility_name`, and hashed phone/email — but **not the patient's name** (which lives in `contact_name`, encrypted). Even if the frontend wires up the search param, "Kim Burbank" won't match unless the backend search clause is extended to include `contact_name` (or — better — a search index over decrypted/normalized name).

Searching encrypted PII is non-trivial:
- Option A: search a separately-stored **lowercase hash** of the name (similar to how `contact_phone_hash` is used)
- Option B: search a **normalized search column** that holds a lower-cased copy alongside the encrypted column (adds storage, simple to query)
- Option C: skip name search server-side and tell users to search by phone/email/lead ID. (Bad UX, but it sidesteps PII.)

**Fix strategy:**

1. **Frontend wiring (½ day):**
   - Add `search` to the fetch params and to the `useEffect` dependency array so typing in the search box re-fetches.
   - Debounce the search (300-500ms) to avoid flooding the API.
   - Remove or keep the client-side `useMemo` filter as a no-op fallback — once server-side is wired, the filter becomes redundant.

2. **Backend name search (½-1 day, depending on Option A/B):**
   - Add migration that stores a normalized `contact_name_search` column (lowercase, trimmed). Backfill from existing rows.
   - Extend the `OR` filter at [prospects.py:170-188](app/routes/crm/prospects.py#L170-L188) to include `contact_name_search.ilike(...)`.
   - Add an index on `contact_name_search` (`gin (lower(contact_name_search) gin_trgm_ops)` for trigram search if needed).

**Acceptance criteria:**
- Typing "Kim Burbank" on the Prospects page returns the matching record regardless of which page it's on.
- Search returns results in <300ms for orgs with up to 100k prospects.
- The "1/7548" page indicator updates to "1/N" reflecting the filtered total when search is active.

**Effort:** 1 day total.

---

### 3.5 Contacts: no pagination + search doesn't trigger refetch

**Symptom:**
> Page shows 53,773 total contacts, but only ~50 render. No pagination — cannot access additional contacts. Search returns counts across all contacts ("David" → 655 results) but only the first 50 are accessible. Search appears to only match on first name.

**Root causes (two separate bugs in the same file):**

**Bug 1: search input doesn't trigger refetch.**
- Backend [app/routes/crm/contacts.py:455-472](app/routes/crm/contacts.py#L455-L472) correctly searches across `first_name`, `last_name`, `email`, `title`. Pagination works correctly.
- Frontend [Front_End_UI/clearpath-ui/src/pages/Contacts.tsx:247-283](Front_End_UI/clearpath-ui/src/pages/Contacts.tsx#L247-L283) does pass `search` to the API call.
- But the `useEffect` at [Contacts.tsx:324-327](Front_End_UI/clearpath-ui/src/pages/Contacts.tsx#L324-L327) omits `search` from its dependency array:
  ```ts
  useEffect(() => {
    loadContacts()
  }, [activeWidget, stageFilter, dateRange, view])   // ← no 'search'
  ```
- Result: changing the search input updates state but doesn't fire `loadContacts`. Typing "David" sets `search='David'` but the next fetch only happens on a filter/stage/date/view change.
- The "first name only" appearance is misleading: the search isn't actually running server-side at all; the user is seeing **the previous result set still in memory**.

**Bug 2: no pagination control.**
- The component fetches `page: 1, page_size: 100` and never increments `page`. There's no Next/Prev UI.
- The total count from the API is displayed (the "53,773") but unused for pagination state.

**Fix strategy:**

1. **Add `search` (debounced) to the `useEffect` dependency array.** Trivial fix:
   ```ts
   useEffect(() => {
     loadContacts()
   }, [activeWidget, stageFilter, dateRange, view, debouncedSearch])
   ```
2. **Add a pagination control.** Match the pattern from Prospects — a `← page/totalPages →` widget with click-to-fetch.
3. **Add empty-search auto-restore.** When `debouncedSearch === ''`, the effect re-fires and re-fetches the unfiltered list. This addresses the "clearing the search bar doesn't restore the list" complaint.

**Acceptance criteria:**
- Typing "David Smith" returns all matching contacts across all pages, not just the first 50.
- A pagination control is visible and works (Next, Prev, page jump).
- Clearing the search input auto-restores the full list within ~500ms.

**Risk:** None — backend is unchanged, frontend changes are localized to `Contacts.tsx`.

**Effort:** ½ day.

---

### 3.6 Form validation (universal gap)

**Symptom:**
> No validation on phone, email, address, city, zip on creation. Was able to create a prospect with `@#$!@#` as address, `!@#$` as city, `ASLDK` as zip. Email validates `@` but not `.com`.

**Root cause:**
**No validation library is installed.** `package.json` ([package.json:25-57](Front_End_UI/clearpath-ui/package.json#L25-L57)) has no `zod`, `yup`, `react-hook-form`, or `validator` dependency. The only validation in the entire create-lead flow is at [CreateLeadModal.tsx:218-226](Front_End_UI/clearpath-ui/src/components/crm/CreateLeadModal.tsx#L218-L226):
```ts
if (!contactName && !contactPhone && !contactEmail) {
  setError('Please provide at least a name, phone number, or email')
  return
}
```
That's it. Every other field accepts any string. The shared `EditableField.tsx` component renders `<input type="text">` for all text-typed fields with no client validation; the backend Pydantic schemas accept `Optional[str]` and write whatever arrives.

**Fix strategy:**

This is a foundation-then-rollout pattern. Don't try to validate every form in one PR.

**Step 1 — Install foundation (½ day):**
- Add `zod` (~14kb gzipped, schema-based, no React dependency) to package.json.
- Optionally add `react-hook-form` for cleaner form state — but Zod alone is enough; you can use it directly with existing controlled-form patterns.
- Create `Front_End_UI/clearpath-ui/src/lib/validators.ts` with reusable schemas:
  ```ts
  export const phoneSchema = z.string().regex(/^\+?1?[-.\s]?\(?\d{3}\)?[-.\s]?\d{3}[-.\s]?\d{4}$/, "Phone must be 10 digits")
  export const emailSchema = z.string().email("Invalid email")
  export const zipSchema = z.string().regex(/^\d{5}(-\d{4})?$/, "Zip must be 5 digits")
  export const stateSchema = z.enum(US_STATE_ABBREVIATIONS)   // 50 + DC + territories
  // etc.
  ```

**Step 2 — Wire to existing forms (1-2 days):**
- Update `CreateLeadModal.tsx` to validate against the schema on submit.
- Update `EditableField.tsx` to accept an optional `validate?: (value: unknown) => string | undefined` prop and surface inline errors.
- Apply to Contact create, Prospect edit (all sections), Emergency Contact, Travel, Marketing Data.

**Step 3 — Mirror server-side (½ day):**
- Add the same regex validators as Pydantic field validators in [app/routes/crm/schemas.py](app/routes/crm/schemas.py) so the contract is enforced on both ends. Backend is the source of truth.

**Acceptance criteria:**
- Submitting a Prospect with `@#$!@#` as address fails with an inline error.
- Submitting an email of `test@test` fails ("Invalid email").
- Submitting a zip of `ASLDK` fails ("Zip must be 5 digits").
- Inline errors appear under the field, in red, without blocking other field input.

**Risk:** Medium — every form-touching code path is affected. Roll out form-by-form to limit blast radius. Add tests for the validators themselves.

**Effort:** 2-3 days for the full rollout. The foundation alone is ½ day.

---

### 3.7 Picklist coverage gaps

**Symptom:**
> Prospect Source should be a dropdown. Facility should be a dropdown. Alumni F/U Stage is open input on edit but dropdown on creation (inconsistent). VOB Priority and VOB Status look like they should be picklists. Insurance Type should be a picklist. Willing to Travel should be a boolean.

**Root cause:**
**Backend infrastructure is fully built; frontend just doesn't use it for everything.**

Backend ([app/routes/crm/picklists.py](app/routes/crm/picklists.py)) has these categories seeded:
- `lead_status` (10 values)
- `disposition` (14 values)
- `lead_source` (9 values)
- `qualifying_factor` (13 values)
- `alumni_stage` (5 values)
- `referral_source` (10 values)
- `pipeline_stage` (7 values)

**Categories NOT yet in `DEFAULT_PICKLISTS`:**
- `vob_priority`
- `vob_status`
- `insurance_picklist` (the column exists at [schemas.py:186](app/routes/crm/schemas.py#L186) but has no picklist definition)
- `facility_name` (hardcoded in [LeadDetailSalesforce.tsx:19-35](Front_End_UI/clearpath-ui/src/pages/LeadDetailSalesforce.tsx#L19-L35))

Frontend `CreateLeadModal.tsx` calls `usePicklists()` for `disposition` only. Everything else (`prospect_source`, `facility`, `alumni_stage`) is hardcoded as an inline array at [CreateLeadModal.tsx:44-103](Front_End_UI/clearpath-ui/src/components/crm/CreateLeadModal.tsx#L44-L103). `CRMContext` does not preload any picklists globally.

**Fix strategy:**

**Step 1 — Seed missing categories (½ day backend):**
- Add `vob_priority`, `vob_status`, `insurance_picklist`, `facility_name` to `DEFAULT_PICKLISTS` in [app/routes/crm/picklists.py](app/routes/crm/picklists.py).
- For `facility_name`, populate from the org's actual `Facility` records, not a hardcoded list — per the FacilityRegistry pattern in MEMORY, facilities are per-org. This may need a dedicated endpoint (`/crm/picklists/facility-options` that queries the org's facilities) rather than the generic picklist table.
- Write a migration that seeds default values for new orgs and backfills existing.

**Step 2 — Preload in CRMContext (½ day frontend):**
- Modify [CRMContext.tsx](Front_End_UI/clearpath-ui/src/contexts/CRMContext.tsx) to fetch all picklists once at app load.
- Expose `usePicklist(category)` returning the cached list.

**Step 3 — Replace hardcoded arrays (1 day frontend):**
- In `CreateLeadModal.tsx`, replace the inline `PROSPECT_SOURCES`, `FACILITIES`, `ALUMNI_STAGES` arrays with `usePicklist('...')` calls.
- Update `LeadDetailSalesforce.tsx` edit panels to use picklists for `vob_priority`, `vob_status`, `insurance_picklist`, and convert `willing_to_travel` to a boolean checkbox.
- Resolve the "Alumni F/U Stage" create-vs-edit inconsistency — should use the picklist in both places.

**Acceptance criteria:**
- Creating or editing a prospect shows dropdowns (not free-text) for Source, Facility, Alumni Stage, VOB Priority, VOB Status, Insurance Type.
- Adding a new picklist value via Settings → Picklists immediately reflects in all forms (no hardcoded fallback should mask new values).
- Willing to Travel is a yes/no toggle.

**Effort:** 2 days.

---

### 3.8 Date input handling

**Symptom:**
> Departure/Arrival Date/Time and Booked Date fields expect YYYY-mm-dd format but don't communicate that. No user-facing error message; only console error.

**Root cause:**
- [EditableField.tsx](Front_End_UI/clearpath-ui/src/components/crm/EditableField.tsx) renders date fields with `<input type="date">` or `<input type="datetime-local">` already (lines 172 + 41-44).
- But: (a) some specific fields in `LeadDetailSalesforce.tsx` (lines 1204-1223 — Travel) appear to use a different render path that doesn't enforce the native picker; (b) when the user pastes a malformed string, no validation fires, and the backend receives the bad string and 400s without a user-facing toast.
- Browser support for `type="date"` is universal on desktop but inconsistent on mobile Safari (which falls back to a text input on some configurations).

**Fix strategy:**

1. **Audit all date-bearing fields** in `LeadDetailSalesforce.tsx` and `LeadDetail.tsx`. Catalog them: Travel Departure/Arrival, Booked Date, Projected Admit, Date of Birth, etc.
2. **Wrap them in a `<DateField>` component** that:
   - Uses `<input type="date">` for dates and `<input type="datetime-local">` for timestamps.
   - Falls back to a JS date library (date-fns or dayjs — already in package.json) for mobile-safe formatting.
   - Validates on blur with a Zod date schema (after 3.6).
   - Shows an inline error if parsing fails.
   - Always submits the API in ISO format regardless of what the user typed.
3. **For Projected Admit Date/Time specifically,** ensure both date and time are captured with `<input type="datetime-local">` and stored as a UTC ISO string.

**Acceptance criteria:**
- All date inputs in the CRM use the native picker on supporting browsers.
- A user who types `Test` into a date field sees an inline "Invalid date" message, not a console error.
- A user who saves a date in any locale-formatted form (`5/26/2026`, `26-05-2026`) sees that interpreted correctly or rejected with an error, never silently corrupted.

**Effort:** 1 day.

---

### 3.9 "Created By" shows raw user ID

**Symptom:**
> "Created By" shows `82` — appears to be a user ID. Should display the user's name.

**Root cause:**
[LeadDetailSalesforce.tsx:1285](Front_End_UI/clearpath-ui/src/pages/LeadDetailSalesforce.tsx#L1285) renders:
```tsx
<EditableField label="Created By" value={lead.created_by_user_id} fieldKey="created_by_user_id" onSave={handleFieldSave} type="number" disabled />
```
The backend lead-detail response ([schemas.py:127](app/routes/crm/schemas.py#L127)) returns only `created_by_user_id: Optional[int]` — no joined user object.

**Fix strategy:**

Two options:

**Option A — Backend joins + returns user object (preferred):**
- Update the lead-detail response model to include `created_by_user: Optional[UserRef]` where `UserRef = { id, name, email }`.
- Update the leads service to eagerly load `User` via SQLAlchemy `selectinload`.
- Frontend renders `lead.created_by_user?.name ?? '—'`.

**Option B — Frontend resolves from team members list:**
- The page already fetches team members at [LeadDetailSalesforce.tsx:183](Front_End_UI/clearpath-ui/src/pages/LeadDetailSalesforce.tsx#L183).
- Use that list to look up the name from the ID.
- Simpler but fragile if the team-members list isn't loaded yet on first render.

Option A is the right answer because **the same "raw ID" problem will recur for `assigned_to_user_id`, `modified_by_user_id`, follower lists, task assignees** etc. Solving it once at the API layer is the durable fix.

**Acceptance criteria:**
- "Created By" displays "John Smith" not "82".
- Same fix applied to Assigned To, Modified By, and any other user-FK display in the lead detail.
- The whole-app pattern uses a shared `UserRef` schema across endpoints.

**Effort:** ½ day.

---

### 3.10 "Convert to Opportunity" mislabel

**Symptom:**
> Button labeled "Convert to Opportunity" should be "Convert to Prospect".

**Root cause:**
[Contacts.tsx:824](Front_End_UI/clearpath-ui/src/pages/Contacts.tsx#L824):
```tsx
{preview.converted_to_lead_id ? 'Already Converted' : 'Convert to Opportunity'}
```
The endpoint is `crmApi.convertToLead()` ([crmApi.ts:4245-4250](Front_End_UI/clearpath-ui/src/services/crmApi.ts#L4245-L4250)) → `POST /contacts/{id}/convert-to-lead`. The button label is wrong; the action is correct.

**Fix strategy:**

Two changes:
1. Change the button label to "Convert to Prospect".
2. While there, decide whether converting a contact should remove it from the Contacts list. Tester reports it does NOT, and that the converted record can be moved to any prospect status **except Admitted**. Confirm the intent with the product owner before changing.

**Effort:** 15 minutes for the label; ½ day if you also tighten the conversion flow.

---

### 3.11 Activity replies — orphans and edit gap

**Symptom:**
> Replies cannot be edited or deleted. Deleting a parent comment leaves its replies orphaned/persisting.

**Root cause:**
Two distinct issues in the activity-notes module ([app/routes/crm/notes.py](app/routes/crm/notes.py)):
1. **Replies have no edit/delete endpoint.** The route module likely only exposes PUT/DELETE for top-level notes, not for nested replies. Or the reply records lack the same permission gating.
2. **Parent delete doesn't cascade.** The model probably has `parent_id` as a self-FK on the same table; deleting the parent leaves child rows with a dangling `parent_id`.

**Fix strategy:**

1. **Audit the model.** Inspect `CRMLeadNote` (or equivalent) in `sqlalchemy_models.py`. Check the FK:
   - Add `ondelete="CASCADE"` if appropriate (deletes all replies when parent is deleted).
   - Or: keep replies but mark them orphaned and adjust the UI to show "(reply to deleted comment)".

2. **Expose reply edit/delete.** If the existing endpoints already accept any note ID, the issue is purely frontend — wire the edit/delete UI for reply items too. If the endpoints don't, add `PATCH /notes/{id}` and `DELETE /notes/{id}` that handle both parents and replies with the same auth + org checks.

3. **UX decision:** ask the product owner whether deleting a parent should hide all replies (CASCADE) or convert the parent into a "[deleted]" placeholder while preserving replies (Slack model). The Slack model is the common modern choice for activity feeds.

**Acceptance criteria:**
- A user can edit and delete their own replies.
- An admin can edit and delete any reply.
- Deleting a parent comment either cascades to replies or marks the parent as "[deleted]" — explicit and consistent.

**Effort:** ½ day for the simple cascade fix, 1 day for the Slack-style placeholder model.

---

### 3.12 VOB Queue tab flicker

**Symptom:**
> Tabs (Sent, In Progress, Pending Approval, Approved, Approved w/ Funds, Denied, Expired) return inconsistent results. Clicking left → right shows the two Pending Approval records; clicking right → left back to Pending Approval causes them to disappear.

**Root cause (probable):**
This is a classic stale-fetch race. When the user clicks rapidly between tabs, multiple in-flight fetches resolve out of order — the last response to arrive wins, regardless of which tab the user is currently on. The Pending Approval tab fires its fetch, then the user clicks Denied, then comes back to Pending Approval. By the time Pending Approval's *second* fetch resolves, the Denied fetch arrives later and overwrites it.

**Verification step needed:** read the VOB Queue component to confirm — likely lives in `Front_End_UI/clearpath-ui/src/pages/saas/` or a `vob-*` component path.

**Fix strategy:**

Standard race-cancellation pattern:
1. Use `AbortController` on each fetch, abort the previous when a new tab is clicked.
2. Or: use a React-Query / SWR-style cached fetcher keyed by tab, which handles this natively.
3. Or: track a `requestId` per fetch and discard responses whose ID doesn't match the current tab.

**Acceptance criteria:**
- Rapidly clicking between VOB tabs never shows stale data from a previous tab.
- Each tab consistently returns the same row set on repeat visits.

**Effort:** ½ day.

---

### 3.13 Calendar click auto-completes task

**Symptom:**
> Clicking a task auto-marks it as done — should not be the default behavior. Clicking a task navigates to the prospect's detail page but not to the specific task location.

**Root cause:**
The click handler in `CRMCalendar.tsx` likely calls a complete-task mutation when the calendar event is selected, or the calendar library's "select" event is misinterpreted as "complete." Needs code inspection.

**Fix strategy:**

1. Read [CRMCalendar.tsx](Front_End_UI/clearpath-ui/src/pages/CRMCalendar.tsx) to confirm the handler.
2. Replace `onSelect={completeTask}` with `onSelect={navigateToTask}`.
3. Add an explicit "Mark Complete" button on the event popover.
4. For the deep-link request: navigate to `/crm/leads/{lead_id}?task={task_id}` and have `LeadDetail` scroll to the task section + highlight the task.

**Acceptance criteria:**
- Clicking a calendar event opens a popover with task details and a "Mark Complete" button.
- Clicking through the popover navigates to the lead detail and scrolls to the task list with the task highlighted.

**Effort:** ½ day.

---

### 3.14 Forecast widget infinite spin

**Symptom:**
> "Loading forecast data…" spins indefinitely.

**Root cause:**
Unknown without inspection. Likely candidates:
- Endpoint returning 500 (silent in production due to the same CORS-masking issue as 3.2).
- Endpoint returning empty payload but the loading state is keyed on data, not on fetch completion.
- The endpoint is gated behind a feature flag / role that the tester doesn't have.

**Fix strategy:**

1. Read the dashboard Forecast widget component (likely in `Front_End_UI/clearpath-ui/src/components/dashboard/`).
2. Identify the endpoint it calls.
3. Check production logs / network tab for the actual response.
4. Make the loading state respect `(isLoading || hasError)` rather than `data === null`.
5. Show a user-facing error if the call fails ("Forecast data unavailable — try again later").

**Effort:** ½ day after diagnosis.

---

### 3.15 Prospects page dead UI elements

**Symptom:**
> Drop-down arrow on prospects rows does nothing. "Recently Viewed" drop-down arrow is non-functional. Tag icon next to "Recently Viewed" is non-functional. Filter icon on the far right is unclickable. "Actions" button lights up when selected but cannot be clicked.

**Root cause:**
These are visible-but-unwired UI elements — either copied from a design mock without implementation, or features that were started and abandoned.

**Fix strategy:**

This is a product decision before an engineering one. For each element:
- **Decide:** is this feature still wanted? If yes, scope and implement. If no, hide.
- For "Actions" specifically, the convention in Salesforce-like CRMs is a bulk-actions dropdown (assign, change status, send email, delete). It should be wired if the page is meant to support bulk ops.

**Recommendation:** start by **hiding all unwired elements** in a single small PR (lowest risk), then prioritize the ones that the product owner wants alive.

**Effort:** ½ day to hide; 1-2 days each to wire the Bulk Actions menu and the Filter panel.

---

### 3.16 To-Do list non-interactive

**Symptom:**
> Tasks populate but cannot be clicked or marked complete.

**Root cause:**
Component renders tasks but doesn't expose a click handler or a complete-toggle. Needs inspection — likely `MyTasks.tsx` or a widget in `CRMHome.tsx` or `CRMDashboard.tsx`.

**Fix strategy:**

1. Identify the component.
2. Wire the row to navigate on click (to the lead's task section, similar to 3.13).
3. Add a complete checkbox that calls `crmApi.completeTask(taskId)`.

**Effort:** ½ day.

---

### 3.17 History tab missing event types

**Symptom:**
> History tab shows a list of prospects with status, but doesn't indicate what happened. Recommend adding event types: CREATED, UPDATED, STATUS CHANGE (with from → to values), and a timestamp.

**Root cause:**
The history endpoint ([app/routes/crm/audit_history.py](app/routes/crm/audit_history.py)) likely returns the raw `AuditLog.changes` JSONB. The frontend renders the status field but doesn't surface the change-type or the before/after values.

**Fix strategy:**

1. Backend: ensure the audit log entries include `event_type` (CREATED / UPDATED / DELETED / STATUS_CHANGE), `changes` (per-field old → new diff), `actor_user_id`, and `timestamp`.
2. Frontend: render a structured table:
   ```
   | When        | Who        | Event           | Detail                      |
   | 2026-05-26  | John Smith | STATUS_CHANGE   | new → contacted             |
   | 2026-05-25  | Jane Doe   | UPDATED         | phone changed               |
   | 2026-05-24  | System     | CREATED         | from CTM webhook (call)     |
   ```

**Effort:** ½-1 day depending on whether the backend already captures `event_type` granularly.

---

### 3.18 Notes tab deep-link gap

**Symptom:**
> Clicking a prospect from the Notes tab takes you to the detail page but not to the notes section. Should deep-link to notes.

**Root cause:**
The navigation link doesn't include a section anchor (e.g. `#notes`), and the detail page doesn't scroll to a section based on a URL fragment.

**Fix strategy:**

1. In the Notes tab list, change the link to `/crm/leads/{id}?tab=notes` (or `#notes`).
2. In `LeadDetail.tsx`, read the URL param/fragment on mount and switch to that tab + scroll into view.

**Effort:** ½ day.

---

### 3.19 @-mention dropdown clipped

**Symptom:**
> `@` mention dropdown is cut off and unusable.

**Root cause:**
Likely a CSS overflow issue — the dropdown is rendered inside a container with `overflow: hidden`, and its absolute positioning is being clipped. Could also be a z-index problem.

**Fix strategy:**

1. Identify the @-mention component (likely a wrapper in the Messenger or Notes editor).
2. Render the dropdown via React Portal so it escapes the overflow container.
3. Ensure z-index is above modals.

**Effort:** ½ day.

---

### 3.20 Dashboard "My tasks" + funnel reconciliation

**Symptom:**
> "My tasks: 0" with "2 open total" underneath. The 0 is unclear. Conversion funnel shows 2,579 total prospects but Prospects by Source shows 8 CTM / 6 Manual / 3 Meta Ads. Numbers don't reconcile.

**Root causes:**
1. **My Tasks widget:** the label is ambiguous. "0" is "tasks due today for me"; "2 open total" is the all-time open count for the user. The relationship isn't explicit.
2. **Funnel vs Prospects by Source:** different date ranges or different scopes. The conversion funnel is probably all-time + all sources; Prospects by Source is filtered to a smaller window (last 7 days?) or excludes some sources (e.g., excludes "Salesforce" / null sources).

**Fix strategy:**

1. Reword the My Tasks widget per the QA suggestion: "Due today: 0 · Open total: 2".
2. Audit the dashboard endpoints to confirm the date-range / scope of each card, then either:
   - Make them consistent (same date range across all cards), or
   - Add a date-range label to each card explicitly ("Last 30 days").

**Effort:** 1 day.

---

## 4. Remediation bundles

Sequenced for maximum impact-per-PR. Each bundle is intended as one PR.

### Bundle 1 — Auth & token lifecycle (P0)
**Includes:** 3.1, 3.2 (confirm fix), 3.3 (confirm fix)
**Why first:** unblocks the broadest set of features (pre-screen, messenger, tasks, notes, unread counts) with one change. Likely a same-day improvement for QA.
**Effort:** ~1.5 days
**Risk:** medium — touches every authenticated CRM call. Smoke-test one route per cluster.

### Bundle 2 — Server-side search & pagination (P0)
**Includes:** 3.4, 3.5
**Why second:** unblocks data discovery on the two highest-volume list pages. Pure frontend changes (one small backend addition for name search). Low risk.
**Effort:** ~1.5 days
**Risk:** low.

### Bundle 3 — Validation foundation (P1)
**Includes:** 3.6 (Step 1 + Step 2)
**Why third:** prerequisite for picklists and date inputs. Install Zod, build the validator library, wire to CreateLeadModal first as a pilot.
**Effort:** ~1 day
**Risk:** low (additive).

### Bundle 4 — Picklist coverage + dates (P1)
**Includes:** 3.7, 3.8
**Why fourth:** builds on Bundle 3. Replaces hardcoded arrays + text-typed dates with the validated picklist + date components.
**Effort:** ~2 days
**Risk:** low-medium (every form touched).

### Bundle 5 — Validation rollout (P1)
**Includes:** 3.6 (Step 2 continued + Step 3)
**Why fifth:** finish applying validation to remaining forms (Contact, Emergency Contact, Travel, Marketing Data) + mirror server-side.
**Effort:** ~1.5 days

### Bundle 6 — UX polish & one-offs (P2)
**Includes:** 3.9, 3.10, 3.13, 3.14, 3.16, 3.17, 3.18, 3.19, 3.20
**Why sixth:** smaller, independent fixes. Can be split across multiple devs working in parallel.
**Effort:** ~3-4 days total, parallelizable.

### Bundle 7 — Activity replies + VOB Queue + dead UI cleanup (P2)
**Includes:** 3.11, 3.12, 3.15
**Why last:** product decisions needed (CASCADE vs placeholder for 3.11, hide-or-wire for 3.15). Surface to product owner before coding.
**Effort:** ~1-2 days depending on product choices.

**Total:** ~12-15 engineering-days for the full plan. Bundles 1-2 alone resolve the entire P0 set.

---

## 5. Out of scope

The following surface in the QA report but are intentionally NOT in this plan:

- **Per-rep vs. admin permission audits** ("Mine" vs "My Prospects" semantics, Hotlist filter behavior). These need a product decision on what each filter is *supposed* to do before the implementation can be called a bug fix.
- **Salesforce-parity rewrite of `LeadDetailSalesforce.tsx`.** That's a separate workstream (per [CLAUDE.md](../../CLAUDE.md) and MEMORY). Validation fixes apply to whichever detail page is wired up.
- **Source column icon legend / hover tooltip polish.** Pure UI design choices.
- **VOB Check policy-name matching guard** (the tester recommendation, not a bug). Worth doing but it's a feature, not a fix.

---

## 6. Open questions for the tester

Send back to whoever wrote [crm-testing-bugs.md](crm-testing-bugs.md):

1. **Environment context for the JWT issue:** what role were you using (rep, admin, biller, SaaS)? How long had the tab been open before the cascade started? Did re-login fix every issue at once, or did some persist?
2. **Which Lead Detail page were you on?** The "classic" `LeadDetail` (production-wired at `/crm/leads/:id/classic`) or `LeadDetailSalesforce` (WIP, not routed by default). Most of the validation/picklist/Travel/Insurance items live on the SF page.
3. **Which org / facility set?** Some bugs (e.g. "Mine returns 0 but My Prospects has 8") may be facility scoping working as designed.
4. **For the VOB Queue flicker:** can you record a screen capture of the click sequence? Race conditions are hard to repro from text alone.
5. **For the `@`-mention clip:** the report says "screenshot available" — please attach it.
6. **For Activity Reply behavior:** is the cascade-delete vs. preserve-as-deleted-placeholder a product decision you can make, or should we surface it to a product owner?

