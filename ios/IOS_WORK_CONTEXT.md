# ClarionLabs iOS — Work Context

> **Purpose**: Self-contained briefing for a fresh Claude session picking up iOS work on the ClarionLabs.ai native app. Read this top-to-bottom before touching code.

---

## 1. What is this project?

**ClarionLabs.ai** is a multi-tenant SaaS marketing analytics platform for behavioral health facilities. Stack: FastAPI backend + React 19 web frontend + **new native iOS app** (Swift 6 / SwiftUI). All three share the same backend (`api.clarionlabs.ai`) and Postgres database. Multi-tenancy is enforced at the DB layer via PostgreSQL Row-Level Security.

Repo root: `/Users/benjamincastro/Documents/GitHub/ClarionLabs.ai`
iOS app root: `/Users/benjamincastro/Documents/GitHub/ClarionLabs.ai/ios/ClarionLabs`

**Two user types** the iOS app must support:
- **SaaS users** (external clients — e.g. `onboarding@flagler.com`): RLS-scoped to their org. Tabs: Dashboard / CRM / Messages / B.E.N. / More. Cyan accent.
- **Internal users** (ClarionLabs staff — e.g. `benjamin@clearpathtx.com`): cross-org access. Tabs: Home / CRM / Analyst / B.E.N. / More. Orange accent.

AuthManager tries `/saas/login` first, falls back to `/auth/login`.

---

## 2. iOS app — current state

**Build config** ([ios/ClarionLabs/project.yml](ClarionLabs/project.yml))
- Swift 6 with `SWIFT_STRICT_CONCURRENCY: complete`
- Deployment target: **iOS 18** (too aggressive — see ship-blockers)
- Bundle ID: `com.clarionlabs.ios`
- Team: `6P2ZPV9U9D`
- xcodegen-generated. Run `xcodegen generate` if `.xcodeproj` is stale.
- Unit + UI test targets exist. Only real test: `KanbanViewModelTests`.

**Architecture**: MVVM with `@Observable` (not legacy `ObservableObject`). Mixed — some views have ViewModels, many manage their own `@State`. Only ~13 `@Observable` VM classes across ~35 feature files.

**What's IMPLEMENTED and working:**
- Auth (login, register, forgot password, email verify, org picker, demo login)
- CRM lead list / detail / create (pagination, bulk edit, related leads, call history)
- Call Notes Analytics
- AI Analyst with SSE streaming (`AnalystChatView`)
- B.E.N. (patient list/detail, eligibility checks, payer search, benefits breakdown)
- SynthReport dashboard
- CTM Dashboard (KPIs, trends, outcomes, agent profiles, geo, keywords)
- Google Ads dashboard
- Meta Ads dashboard
- Messages: team DMs + SMS inbox + Facebook Messenger (all three channels)
- APNS delegate (code exists but entitlements missing — won't actually register)
- SaaS Dashboard (`CommandCenterView`) + Internal Dashboard (`InternalDashboardView`)

**What's STUBBED (API wired, UI missing):**
- **CRM Notes** — API calls in [CRMLeadDetailView.swift:713-732](ClarionLabs/ClarionLabs/Features/CRM/CRMLeadDetailView.swift#L713-L732), `catch {}` swallows errors, no dedicated notes UI
- **CRM Tasks** — same pattern, API called, silent failure, no task UI
- **CRM SMS composer** — backend route exists, no iOS view

**What's EXPLICITLY OUT OF SCOPE** (user decision, 2026-04-10):
- Auto-Dialer
- Live Call Coach
- Media Generator
- Website Builder
- Lead Prospector

Any dead code referencing these (e.g. orphaned `MetaLeadDetailView`) should be **deleted**, not wired up.

---

## 3. Critical context — in-progress CRM sprint

The backend has an active CRM enrichment sprint on `main` (uncommitted as of 2026-04-10):

**New backend files:**
- [app/routes/crm/notes.py](../app/routes/crm/notes.py) — POST/GET/PUT/DELETE for lead notes, threaded replies, pinning
- [app/routes/crm/sms.py](../app/routes/crm/sms.py) — SMS messaging from CRM
- [app/routes/crm/tasks.py](../app/routes/crm/tasks.py) — task CRUD, status updates, lead linking
- `alembic/versions/105_create_crm_lead_notes.py` — new `crm_lead_notes` table
- `alembic/versions/106_add_lead_id_to_tasks.py` — adds `lead_id` FK to `tasks`

**`crm_lead_notes` schema** (from migration 105):
- `id`, `organization_id`, `lead_id` (FK), `user_id` (FK), `content`, `note_type`, `is_pinned`, `parent_note_id` (threading), `metadata_json`, `created_at`, `updated_at`
- Indexes: `(lead_id, created_at)`, `(org_id, lead_id)`

**Modified web pages** (for reference patterns):
- `Front_End_UI/clearpath-ui/src/pages/CRM.tsx`
- `Front_End_UI/clearpath-ui/src/pages/CRMDashboard.tsx`
- `Front_End_UI/clearpath-ui/src/pages/CallNotesAnalytics.tsx`
- `Front_End_UI/clearpath-ui/src/pages/LeadDetail.tsx`
- `Front_End_UI/clearpath-ui/src/pages/LeadDetailSalesforce.tsx`
- `Front_End_UI/clearpath-ui/src/pages/MetaLeadDetail.tsx`

**iOS endpoints already in APIRouter**: `.crmLeadNotes`, `.crmLeadTasks`, `.crmCreateTask` — they just need real UI surfaces.

**Bottom line**: the iOS CRM module is the critical alignment path. Backend endpoints are landing concurrently. iOS must build real notes/tasks/SMS UI to match.

---

## 4. Ship-blockers (fix FIRST, before any build goes out)

### 4.1 Empty entitlements plist
- File: `ios/ClarionLabs/ClarionLabs/ClarionLabs.entitlements` (bare)
- **Impact**: APNS delegate is coded but device can't register for push in production
- **Fix**: Add `<key>aps-environment</key><string>production</string>` (and `development` for debug). Verify against Apple Developer portal app ID config.

### 4.2 Silent error swallowing in CRMLeadDetailView
- File: [CRMLeadDetailView.swift:713-732](ClarionLabs/ClarionLabs/Features/CRM/CRMLeadDetailView.swift#L713-L732)
- **Current code pattern**:
  ```swift
  private func loadNotes() async {
      do {
          let response: NotesListResponse = try await apiClient.request(...)
          notes = response.notes
      } catch {}  // ← errors vanish
  }
  ```
- **Impact**: Load fails → user sees a spinner forever → no error, no retry, no logging
- **Fix**: Set per-tab error state, show error banner with retry button, log to `DebugLog`. Apply the same pattern to `loadTasks` and `loadCalls` in that file.

### 4.3 iOS 18 deployment target
- File: [project.yml](ClarionLabs/project.yml)
- **Impact**: iOS 17 users locked out. iOS 18 shipped Sept 2024; enterprise adoption is slow.
- **Fix**: Lower `deploymentTarget: iOS: "18.0"` to `"17.0"`. Grep for iOS 18-only APIs (`@Entry`, some `Observation` additions) and replace. Re-run `xcodegen generate`.

### 4.4 Lenient session recovery
- File: [AuthManager.swift](ClarionLabs/ClarionLabs/Core/Auth/AuthManager.swift)
- **Impact**: On app launch, if `fetchProfile()` fails (invalid/expired token, backend down), AuthManager builds a synthetic profile from stored email instead of forcing re-login. User browses stale data until the next API call 401s.
- **Fix**: On launch, call `/auth/me` or `/saas/me` to validate the stored token. On failure: clear tokens, route to login. Distinguish network errors (retry with backoff) from 401 (force logout).

### 4.5 Auth fallback masks transient errors
- File: `AuthManager.swift` — `loginWithFallback` logic
- **Impact**: A 500 or timeout on `/saas/login` is indistinguishable from "not a SaaS user." User ends up on the internal login path even when the real problem was a network blip.
- **Fix**: Only fall back on explicit 401/404 from SaaS endpoint. On 5xx/timeout, surface the error and let the user retry.

### 4.6 Hard-coded pagination
- Files: `CRMLeadDetailView.swift` (`pageSize: 50` for notes + tasks), and elsewhere (`pageSize = 25` scattered)
- **Impact**: Any lead with >50 notes silently loses history.
- **Fix**: Add load-more pagination. Extract `pageSize` to a shared `Constants.swift`.

### 4.7 Orphaned MetaLeadDetailView
- `MetaLeadDetailView` exists, routes exist, but nothing navigates to it.
- Was scoped for Auto-Dialer integration — now out of scope.
- **Fix**: **Delete the view, its ViewModel, and unused `.metaLead*` routes from `APIRouter`.**

### 4.8 No retry on transient network failures
- File: [APIClient.swift](ClarionLabs/ClarionLabs/Core/Networking/APIClient.swift)
- **Current**: Single timeout = immediate throw. Only `SSEClient` has backoff.
- **Fix**: Add retry policy for idempotent GETs — 3 retries with exponential backoff + jitter. Do NOT retry POST/PUT/DELETE automatically.

---

## 5. CRM sprint — the actual build work

This is the critical path. The backend is landing these endpoints; iOS must have real UI.

### 5.1 Notes UI (build this first)
**Goal**: activity timeline on `CRMLeadDetailView` — chronological list of notes, compose box, pin, thread replies.

**Endpoints** (already in APIRouter):
- `GET /crm/leads/{id}/notes?note_type=&pinned_only=&page=&page_size=` → `NotesListResponse`
- `POST /crm/leads/{id}/notes` body `{ content, note_type, parent_note_id?, is_pinned? }`
- `PUT /crm/notes/{note_id}` body `{ content, is_pinned }`
- `DELETE /crm/notes/{note_id}`

**UI tasks**:
- New `CRMLeadNotesTab` subview extracted from `CRMLeadDetailView`
- `NoteComposer` component with multiline text field + post button
- `NoteRow` component: author, timestamp, content (markdown?), pin indicator, reply button, overflow menu (edit/delete/pin)
- Pinned notes stick to top
- Threaded replies: indent `parent_note_id` children under parent
- Error states: banner + retry
- Loading states: skeleton rows (reuse `ShimmerView`)
- Empty state: "No notes yet — add the first one"
- Load-more pagination (not all at once)
- Optimistic UI on create/delete? (decide with user)

**Swift models** (verify against backend Pydantic):
- `CRMLeadNote { id, organizationId, leadId, userId, userName?, userEmail?, content, noteType, isPinned, parentNoteId?, metadata?, createdAt, updatedAt }`
- `NotesListResponse { notes: [CRMLeadNote], total, page, pageSize, hasMore }`

### 5.2 Tasks UI
**Goal**: tasks tab on lead detail + tasks view in global nav.

**Endpoints**:
- `GET /crm/leads/{id}/tasks?status=&include_done=&page=&page_size=`
- `POST /crm/leads/{id}/tasks`
- `PUT /crm/tasks/{task_id}` (status updates, completion)
- `DELETE /crm/tasks/{task_id}`

**UI tasks**:
- `CRMLeadTasksTab` on detail view
- `TaskRow` with checkbox, title, due date, priority, assignee
- Create-task sheet (title, description, due date picker, assignee picker, priority)
- Status filter (open / done / all)
- Swipe-to-complete, swipe-to-delete
- Badge count on the CRM tab bar when open tasks exist
- Error + loading + empty states

### 5.3 SMS composer
**Goal**: send SMS from lead detail, view thread history.

**Endpoints**: `app/routes/crm/sms.py` — verify exact routes, probably `POST /crm/leads/{id}/sms` and `GET /crm/leads/{id}/sms/history`.

**UI tasks**:
- SMS button on lead detail header (next to call button)
- `SMSComposerSheet` with phone preview, message body, character counter, send button
- Thread history view (inbound + outbound bubbles, timestamps, delivery status)
- Rate limit handling (backend enforces — respect 429)
- Opt-out detection (if lead has DNC flag, block with warning)

### 5.4 CRM List + Dashboard integration
- Surface pinned notes preview in `CRMLeadListView` rows (if any pinned)
- Show open task count on lead rows
- `CRMDashboard` activity feed — merge notes + tasks + calls into one timeline
- `CallNotesAnalyticsView` — include new `crm_lead_notes` content in the barrier analysis

---

## 6. Out-of-scope features (do NOT build)

Explicitly excluded per user 2026-04-10. Don't waste cycles on these:

- ❌ Auto-Dialer
- ❌ Live Call Coach (real-time transcription overlay)
- ❌ Media Generator (AI content creation)
- ❌ Website Builder
- ❌ Lead Prospector

Any existing skeleton code for these should be **deleted**, including:
- Orphaned `MetaLeadDetailView` and Meta lead routes (were scoped for power dialer)
- Any `.media*`, `.website*`, `.prospector*` routes in `APIRouter` — grep and remove
- Any feature directories under `Features/` that correspond to these

---

## 7. Remaining in-scope features (after CRM sprint lands)

Prioritize by product value. Suggested order:

1. **MLVersioning** — model version UI, experiment tracking display
2. **Admin / Rep Monitor** — for internal users, dashboard of rep activity
3. **Recommendations + Outcomes dashboards** — show AI recommendations + their measured outcomes
4. **Activity dashboard** — presence, usage, security events (backend has `activity_api`)
5. **Scheduled SynthReport exports** — email delivery config from iOS
6. **Deep linking** — open lead detail from SMS/email campaigns
7. **Bulk SMS from CRM list** — multi-select + batch send
8. **VOB verification flow** — separate from B.E.N. eligibility
9. **Call recording playback** — if backend exposes recording URLs
10. **MFA / 2FA** — backend supports it, iOS doesn't implement
11. **Connection management UI** — Settings currently read-only; enable configuring integrations
12. **Biometric gate** on Keychain token access (Face ID / Touch ID)

---

## 8. Code quality debt (tackle alongside feature work)

- **Extract `Constants.swift`** — page sizes (25/50), status enums, magic numbers
- **Unified navigation router** — currently each feature owns its own `NavigationStack`. Consolidate to a root router for deep linking and tab-swap navigation.
- **Test coverage** — only `KanbanViewModel` has meaningful tests. Target 50% of ViewModels covered.
- **@unchecked Sendable** on `APIClient` and `SSEClient` — works but relies on NSLock discipline. Prefer `@MainActor` isolation where possible.
- **Mixed MVVM** — either commit to ViewModels for every non-trivial view or standardize on `@State` + services. Don't leave it mixed.
- **Hardcoded strings** — status values, tab labels, UI copy. Move to a strings catalog for future localization.
- **No feature flag framework** — useful for staged rollout of the CRM sprint features.
- **DI is `@Environment`-based** — fine for now, but a container would help testability.

---

## 9. Key file paths

### iOS
- Project config: [ios/ClarionLabs/project.yml](ClarionLabs/project.yml)
- Entitlements: `ios/ClarionLabs/ClarionLabs/ClarionLabs.entitlements` (empty, fix)
- Networking core: [ios/ClarionLabs/ClarionLabs/Core/Networking/](ClarionLabs/ClarionLabs/Core/Networking/)
  - `APIClient.swift` (267 lines) — main HTTP client
  - `APIRouter.swift` (600+ lines) — endpoint enum
  - `AuthInterceptor.swift` — 401 refresh flow
  - `SSEClient.swift` — Server-Sent Events for analyst
  - `APIError.swift` — error types
- Auth: [ios/ClarionLabs/ClarionLabs/Core/Auth/](ClarionLabs/ClarionLabs/Core/Auth/)
  - `AuthManager.swift` (192 lines)
  - `TokenStore.swift` — Keychain-backed
  - `KeychainService.swift`
- Features: [ios/ClarionLabs/ClarionLabs/Features/](ClarionLabs/ClarionLabs/Features/)
  - `CRM/CRMLeadDetailView.swift` — where notes/tasks/SMS need to land
  - `Analyst/AnalystChatView.swift`
  - `Auth/` — all login/register flows
  - `Settings/`
  - `Messages/`

### Backend (reference only — don't modify from iOS work)
- `app/routes/crm/notes.py`, `sms.py`, `tasks.py` — new, in-progress
- `app/models/sqlalchemy_models.py` — single source of truth for all DB tables
- `alembic/versions/105_create_crm_lead_notes.py`, `106_add_lead_id_to_tasks.py`

### Web (reference for UX patterns)
- `Front_End_UI/clearpath-ui/src/pages/LeadDetail.tsx`
- `Front_End_UI/clearpath-ui/src/services/crmApi.ts`

---

## 10. Gotchas / things that have bitten us

- **Date parsing**: backend returns Postgres naive timestamps (no TZ). `APIClient.swift` already handles this with a custom `DateDecodingStrategy` — don't break it when adding new models.
- **RLS enforcement**: SaaS users can only see their own org's data. Don't build UI assuming cross-org visibility unless user is internal.
- **JWT is 7-day expiry**: refresh flow exists in `AuthInterceptor`. Don't add a second refresh mechanism.
- **SaaS vs internal login endpoints are different**: `/saas/login` vs `/auth/login`. `AuthManager.loginWithFallback` handles both. Don't call them directly from views.
- **APIRouter is the only place endpoints should be defined** — don't hardcode URLs in views or services.
- **Strict Swift 6 concurrency**: everything must be `Sendable` or `@MainActor`-isolated. Don't pass mutable reference types across async boundaries without thinking.
- **Demo login exists** for testing: it returns canned data. Don't remove.
- **The web app is Deployed on AWS ECS Fargate**; iOS doesn't care about deploy, but base URL should be configurable (staging vs prod) — verify it's not hardcoded.
- **No offline cache** currently. Don't assume dashboards will load without network.

---

## 11. What to do first (suggested order)

1. **Delete dead code** for out-of-scope features (Auto-Dialer, Live Call Coach, Media Generator, Website Builder, Lead Prospector, orphaned MetaLeadDetailView). Clean slate before building.
2. **Fix ship-blockers 4.1–4.8** — entitlements, iOS 17, error handling, auth recovery, retries. These are small and unblock everything.
3. **CRM Notes UI** (section 5.1) — biggest alignment win with the backend sprint.
4. **CRM Tasks UI** (section 5.2).
5. **CRM SMS composer** (section 5.3).
6. **CRM list/dashboard integration** (section 5.4).
7. Then work the remaining features list (section 7) by product priority.
8. Code quality debt (section 8) alongside feature work, not as a dedicated sprint.

---

## 12. Environment & credentials

- Test SaaS user: `onboarding@flagler.com`
- Test internal user: `benjamin@clearpathtx.com`
- Backend prod: `https://api.clarionlabs.ai`
- Push notifications: not yet configured (blocker 4.1)
- Apple Developer team: `6P2ZPV9U9D`

Do NOT commit secrets to this repo. `.env` at repo root holds backend secrets — iOS has no equivalent; all config is in `project.yml` or runtime.

---

## 13. Before you start

- Run `xcodegen generate` if `.xcodeproj` seems stale
- Open project in Xcode, verify it builds clean on iOS 17 simulator (after lowering target)
- Sanity-check auth against a dev backend or demo login
- Read the full CLAUDE.md at repo root for broader project rules (deployment, migrations, do-not-modify areas)

---

**Last updated**: 2026-04-10
**Current branch**: `main` (with uncommitted CRM sprint changes)
**Owner of this doc**: whoever picks up iOS work next
