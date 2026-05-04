# Welcome checklist, Settings cleanup, and org-timezone-aware queries

**Branch:** `fix/welcome-checklist-settings-and-tour-cleanup`
**Date:** 2026-05-01

This document covers every change made on this branch. Six distinct work items were bundled together; each is summarized below with rationale, file list, and verification notes.

---

## 1. Welcome checklist redirect fixes

**Problem.** The dashboard onboarding checklist (`OnboardingChecklist.tsx`, rendered on `/saas/dashboard`) showed checklist items with broken "Start" buttons. Every item except "Complete first data sync" routed to `/saas/admin?tab=...`. `App.tsx:354` redirects `/saas/admin` to `/saas/settings?tab=organization`, hardcoding the tab and dropping the original `?tab=` query string. So clicking Connections / Team / Billing / BAA all dumped the user onto the Organization tab.

**Fix.** Backend `action_url` values in `app/routes/saas_api.py` now point directly at the real settings tabs.

| Step | Old `action_url` | New `action_url` |
|---|---|---|
| `baa_accepted` | `/saas/admin?tab=settings` | `/saas/settings?tab=baa` |
| `platform_connected` | `/saas/admin?tab=connections` | `/saas/settings?tab=connections` |
| `team_invited` | `/saas/admin?tab=team` | `/saas/settings?tab=team` |
| `subscription_active` | `/saas/admin?tab=billing` | `/saas/settings?tab=billing` |

**Files modified:**
- `app/routes/saas_api.py` (lines ~4836-4912)

---

## 2. Removed "Complete first data sync" step

**Problem.** The dashboard checklist included a `first_sync_completed` step that confused new users — sync happens automatically after a platform is connected, so this step was redundant noise.

**Fix.** Removed the step from the backend payload and cleaned up the frontend icon mapping. The dashboard checklist is now 5 items (account_created, baa_accepted, platform_connected, team_invited, subscription_active).

**Files modified:**
- `app/routes/saas_api.py` — deleted the `first_sync_completed` `OnboardingChecklistItem` block (was lines 4889-4901)
- `Front_End_UI/clearpath-ui/src/components/saas/OnboardingChecklist.tsx` — removed `first_sync_completed: RefreshCw` icon entry and the now-unused `RefreshCw` import

---

## 3. New BAA tab in Settings

**Problem.** Backend has fully wired BAA infrastructure (DB tables in migration 067, `/baa/status` and `/baa/accept` endpoints, `BAAAcceptance` model) and the `baa_accepted` step exists on the dashboard checklist. But the frontend had **zero consumers** of `getBAAStatus` / `acceptBAA` — there was no page or panel where a user could view or accept the BAA. So the checklist's "Review BAA" CTA had nowhere correct to go.

**Fix.** Added a new admin-only `BAA` tab to `SaaSUnifiedSettings.tsx` between Billing and Organization. The panel:
- Loads BAA status via `saasApi.getBAAStatus()` on tab activation
- If accepted, shows version + acceptance timestamp in an OK card
- If not accepted, shows a HIPAA explanation, a warning card, and an "Accept BAA" button that calls `saasApi.acceptBAA()`

The `baa_accepted` checklist step's `action_url` (`/saas/settings?tab=baa`) now resolves to this new panel.

**Files modified:**
- `Front_End_UI/clearpath-ui/src/pages/saas/SaaSUnifiedSettings.tsx`
  - `TabType` extended with `'baa'`
  - `BAAStatus` interface added
  - `ALL_TABS` includes `{ id: 'baa', label: 'BAA', icon: Shield, adminOnly: true }`
  - State: `baaStatus`, `baaLoading`, `baaAccepting`, `baaError`
  - Handlers: `loadBAAStatus`, `handleAcceptBAA`
  - Effect branch loads status on tab activation
  - JSX panel rendered at the BAA tab

---

## 4. Settings cleanup — non-functional UI removed

**Problem.** The Settings page exposed several controls that didn't actually work:
- The **Preferences** tab (Dashboard Preferences, Email Management, Campaign Alerts) — surfaced features that were either incomplete or backed by stale APIs
- The **Organization** tab's Notifications, Branding, and Data Retention sections — saved to `org.settings` but no backend code read those values

**Fix.**
- Removed the **Preferences** tab entirely (~290 lines of JSX + supporting state + handlers)
- Removed Notifications, Branding, and Data Retention sections from the **Organization** tab; only Timezone remains
- Backend `PUT /saas/settings` uses `deep_merge`, so any pre-existing notification/branding/data_retention values stored in `org.settings` are preserved when the timezone is saved

**Files modified:**
- `Front_End_UI/clearpath-ui/src/pages/saas/SaaSUnifiedSettings.tsx`
  - Dropped imports: `Mail`, `Bell`, `BellRing`, `Palette`, `Database`, `Select` family, `notificationApi`, `usePreferences`, `EmailPreference` / `CampaignAlert` / `CampaignOption` types
  - Dropped state: `userPrefs`, `emailPreferences`, `newEmailAddress`, `isAddingEmail`, `campaignAlerts`, `availableCampaigns`, `showAlertForm`, `newAlert`
  - Dropped handlers: `fetchEmailPreferences`, `handleAddEmail`, `handleDeleteEmail`, `handleToggleEmailPref`, `fetchCampaignAlerts`, `fetchAvailableCampaigns`, `handleCreateAlert`, `handleDeleteAlert`, `handleToggleAlert`
  - Dropped `useEffect` branch for `'preferences'`
  - Removed Preferences JSX block
  - Simplified `OrgSettings` interface to `{ timezone: string }`
  - Removed Notifications/Branding/Data Retention JSX from Organization tab
  - `loadOrgSettings` and `handleSaveOrgSettings` now operate only on timezone

**Final tab list:** Account, Connections, Salesforce Mapping, Usage, Team, User Groups, Billing, BAA, Organization.

---

## 5. Org-timezone-aware queries for AI Analyst + dashboard

**Problem.** Every backend date filter used UTC or bare `datetime.now()` (server local). A user in MST asking the AI Analyst "show me yesterday's leads" got UTC-yesterday, not their actual yesterday. Same for any dashboard date picker. The codebase had `User.timezone` and `org.settings["timezone"]` columns but **nothing on the backend ever read them**.

**Decision.** Per-user timezone in the Account tab was redundant and confusing — the canonical TZ is **organization-level** (a single facility can't be in two timezones at once). The Account-tab `<TimezoneSelect>` was removed, the Organization-tab Timezone selector becomes the only TZ control, and the backend now consumes it for both the AI Analyst and the major dashboard endpoints.

**Scope:** AI Analyst path + main dashboard endpoints + Synth Report (~15 files). Platform-aggregated daily columns (Google Ads `CampaignPerformance.date`, Meta `MetaAdsInsightsDaily.date`, GA4 daily rows) are intentionally **not** reinterpreted — those `date` columns are calendar days in the ad-account TZ, and reinterpreting them would silently shift reported numbers vs what users see in the native ad platform UI.

### 5a. New: timezone helper layer

**`app/services/timezone_service.py`** (new)

```python
get_org_tz_name(org) -> str
get_org_tz(org) -> ZoneInfo
now_in_org_tz(org) -> datetime           # tz-aware
today_in_org_tz(org) -> date
parse_org_date_range_to_utc(start, end, org) -> (start_utc, end_utc)
```

`parse_org_date_range_to_utc` interprets YYYY-MM-DD strings (or `date` objects) as whole calendar days in the org's TZ and returns half-open naive-UTC datetime bounds suitable for `WHERE col >= start_utc AND col < end_utc` against UTC TIMESTAMP columns. Falls back to `America/New_York` for missing or invalid TZ names. Uses `zoneinfo` (Python 3.9+ stdlib) for correct DST handling — no `pytz` dependency added.

### 5b. Settings validation

**`app/routes/saas_api.py`** — `PUT /saas/settings` now validates the `timezone` key against the same `ALLOWED_TIMEZONES` set used by `PATCH /auth/me` (`auth_api.py:85-93`). Invalid values raise 422.

### 5c. AI Analyst — date context propagation

**`app/llm/llm_service.py`**
- New helper `_build_today_header(org_timezone)` builds `TODAY'S DATE: 2026-05-01 (Friday) — interpret all relative dates in the {tz} timezone.`
- `generate_insight()` and `stream_insight()` accept new optional `org_timezone: Optional[str]` kwarg
- Both methods replace the bare `datetime.now()` today-header with `_build_today_header(org_timezone)`

**`app/llm/prompts.py`** — system prompt for Agentic Analyst now includes:
> All `start_date`/`end_date` values you supply to tools are interpreted as whole calendar days in the **organization's configured timezone** (see TODAY'S DATE at the top of this prompt). When the user says "yesterday", "last week", or "this month", resolve those phrases against TODAY'S DATE rather than UTC.

**`app/llm/analyst_tools.py`**
- `start_date` / `end_date` JSON-schema descriptions extended: "Interpreted as a whole calendar day in the organization's timezone (see TODAY'S DATE in the system prompt)."
- `AnalystToolExecutor.__init__` accepts `org_timezone: Optional[str]` and stores on `self.org_timezone`
- `google_fetcher`, `meta_fetcher`, `ga4_fetcher` properties pass `org_timezone` into the data fetcher constructors

**`app/llm/data_fetcher.py`, `app/llm/meta_data_fetcher.py`, `app/llm/ga4_fetcher.py`** — constructors accept `org_timezone: Optional[str] = None`, store on `self.org_timezone`.

**`app/llm/fetchers/crm_fetcher.py`** — `fetch_crm_data` converts the `lead_created_at` filter using `_to_utc_bounds(start, end, self.org_timezone)`. Drops the `+ timedelta(days=1)` pattern in favor of half-open `< end_utc`.

**`app/llm/fetchers/ctm_fetcher.py`** — same pattern applied to all 5 methods (`fetch_tracking_source_performance`, `fetch_tracking_number_performance`, `fetch_ctm_account_summary`, `fetch_first_call_analysis`, `fetch_source_attribution`) for `CallLevelData.call_datetime`.

**`app/llm/fetchers/meta_attribution_fetcher.py`** — same pattern applied to all 3 methods (`fetch_admit_attribution`, `fetch_ad_attribution`, `fetch_full_funnel`) for `PowerDialerLead.created_time`. `MetaAdsInsightsDaily.date` filters intentionally **left alone** (platform-day column).

### 5d. AI Analyst — caller wiring

Each route handler now extracts `(ctx.organization.settings or {}).get("timezone") or "America/New_York"` and passes it through:

- **`app/routes/analyst_api.py`** — `_org_timezone` extracted, passed to `AnalystToolExecutor(...)` and `claude_service.stream_insight(...)`
- **`app/routes/projects_api.py`** — passed to `AnalystToolExecutor(...)`
- **`app/routes/meta_analyst_api.py`** — `_fetch_call_notes_insights` accepts `org_timezone`; both call sites (smart insights and dedicated call-notes endpoint) pass it; `claude_service.generate_insight` calls (2 sites) pass it through

### 5e. Dashboard endpoints

**`app/routes/ctm_dashboard_api.py`** — refactored helpers and updated all 17 route handlers:
- `_et_to_utc(d)` → renamed `_local_to_utc(d, tz_name)` (back-compat alias preserved)
- `_et(col)` → accepts `tz_name` and uses it in `func.timezone(tz_name, ...)` for GROUP BY day-bucketing
- `_base_filters(...)` accepts `tz_name`
- `_resolve_dates(days, start, end, tz_name)` — "today" now resolved in the org's TZ
- New `_resolve_org_tz(db, org_id) -> str` looks up `org.settings.timezone`
- Each route handler now does: `org_id, client = _resolve_scope(...)` → `tz_name = _resolve_org_tz(db, org_id)` → `_resolve_dates(..., tz_name)` → `_base_filters(..., tz_name)`. All `_et(...)` call sites updated to pass `tz_name`.

**`app/routes/meta_leads_api.py`** — `/stats` endpoint: replaces `start_date = datetime.utcnow() - timedelta(days=days)` with `today_in_org_tz(ctx.organization)` + `parse_org_date_range_to_utc(...)`.

**`app/routes/synth_report_api.py`** — refactored `_parse_dates` to accept `(start_date, end_date, db, org_id)` and return `(start, end, start_utc, end_utc)`. The `end` default is now `today_in_org_tz(org)` instead of `date.today()`. All 33 endpoint call sites updated to the new signature. The 82 UTC-timestamp filter sites on `OrganizationSalesforceLead.created_date`, `OrganizationSalesforceOpportunity.created_date`, and `OrganizationMetaLead.created_at` switched from `>= start_dt … <= end_dt` (closed UTC bounds derived from naive `datetime.combine`) to `>= start_utc … < end_utc` (half-open UTC bounds derived from the org's TZ). Platform-day columns (`CampaignPerformance.date`, `MetaAdsInsightsDaily.date`, `MetaAdsInsightsDemographics.date`, `ConversionAction.date`, `KeywordPerformance.date`, `SearchTermPerformance.date`) **left on naive `start_dt`/`end_dt`** for the same reason as everywhere else — they're calendar days in the ad-account TZ. `app/workers/synth_takeaway_tasks.py` left as-is — its `datetime.now(timezone.utc) - timedelta(days=N)` is time-instant arithmetic, not calendar-day semantics, so TZ doesn't affect it.

### 5f. Frontend — Account-tab TimezoneSelect removed

**`Front_End_UI/clearpath-ui/src/pages/saas/SaaSUnifiedSettings.tsx`**
- Removed `<TimezoneSelect authMode="saas" .../>` block from the Account tab
- Removed `userTimezone` state and the `setUserTimezone(profile.timezone || ...)` load
- Dropped `TimezoneSelect` and `DEFAULT_TIMEZONE` imports

The Organization-tab Timezone selector (already present after the Settings cleanup work item) is now the single source of TZ truth in the UI.

### 5g. Intentionally untouched

- **`User.timezone` column** — kept for backwards compatibility. `PATCH /auth/me` (`app/routes/auth_api.py:579-581`) still accepts `timezone` updates harmlessly. No migration needed.
- **`app/services/auto_dialer_service.py`** — uses hardcoded `EASTERN_TZ` (`pytz`) for state-based calling-hours logic. That's the lead's state, not the user's timezone, so it's correct as-is.
- **Platform-day filters** — Google Ads `CampaignPerformance.date`, Meta `MetaAdsInsightsDaily.date`, GA4 daily rows. These columns are calendar days in the ad-account's reporting TZ; reinterpreting them in the org's TZ would silently shift numbers vs what advertisers see in the native dashboards.
- **CRM, auto-dialer, notification routes outside the Analyst + main-dashboard scope** — left on UTC. Future work if needed.

### 5h. Tests

**`tests/test_timezone_service.py`** (new) — 13 tests, all passing:
- `get_org_tz_name` reads settings and falls back to default for missing/null/invalid orgs
- `get_org_tz` returns proper `ZoneInfo` and falls back gracefully for invalid IANA strings
- `parse_org_date_range_to_utc`: MST → 7h offset, PST → 8h offset, UTC → naive midnight, DST spring-forward (March 8) handled, invalid TZ falls back to default, accepts both `str` and `date` inputs, empty settings fall back to default
- Smoke tests for `now_in_org_tz` and `today_in_org_tz`

Run via the standalone runner since local Python can't import the full app via conftest:
```bash
python -c "from tests.test_timezone_service import *; ..."
```

In Docker / CI: `pytest tests/test_timezone_service.py -v`.

---

## 6. Product Tour rewrite — cross-route Welcome Tour

**Problem.** The "Take a Tour" item in the profile dropdown was broken in three independent ways:

1. **Hidden on every page except the dashboard.** The dropdown only rendered the menu item when its parent passed `onStartTour`. Only `SaaSDashboard.tsx` did. Settings, Analyst, Meta, Help, Usage all rendered `<SaaSProfileButton />` with no callback, hiding the item.
2. **Dashboard tour pointed at missing anchors.** `getDashboardTourSteps` targeted `command-center`, `ai-analyst`, `analytics-modules`, `profile-button`. Only `profile-button` existed; the other three were never added when MissionControl/McHeroV2/McModulesGrid replaced the old dashboard. `ProductTour.computePosition` silently auto-skipped missing targets, so the user saw blank "Next" clicks until the spotlight finally landed on the avatar.
3. **Admin tour referenced a deleted page.** `getAdminTourSteps` targeted anchors that lived only in `SaaSAdminConsole.tsx`, which was no longer routed (`/saas/admin` redirects to `/saas/settings?tab=organization`). Unified Settings had zero `data-tour` attributes.

**Fix.** Replaced the per-page tours with a single end-to-end **Welcome Tour** that walks across routes (Dashboard → Analyst → Settings tabs → Profile button). Tour state is hoisted into a new `TourProvider` mounted above `<Routes>` so the overlay survives navigations.

### 6a. New `TourContext`

**`Front_End_UI/clearpath-ui/src/contexts/TourContext.tsx`** (new)

- `useTour()` exposes `{ isActive, currentTourId, start(tourId), stop() }`
- The provider mounts a single `<ProductTour>` (when active), so cross-route hops don't unmount the overlay
- Persists completion to both localStorage (`clarion_tour_<id>`) and the existing `saasApi.markTourCompleted` endpoint

`App.tsx` now wraps `<Routes>` with `<TourProvider>` (inside `<BrowserRouter>` / `<AnalystWidgetProvider>`).

### 6b. Cross-route stepping in `ProductTour`

**`Front_End_UI/clearpath-ui/src/components/saas/ProductTour.tsx`**

- New `route?: string` field on `TourStep` (path + optional `?tab=` query)
- `computePosition` now: (a) navigates to `step.route` first if the user isn't already there; (b) polls `document.querySelector('[data-tour=…]')` on a ~80ms interval up to 2000ms before giving up — replaces the immediate-skip behavior that was eating cross-route steps
- A `resolveTokenRef` invalidates in-flight pollers when the step or location changes
- `targetRect` resets between steps so no stale spotlight flashes during nav
- Replaced `getDashboardTourSteps` / `getAnalystTourSteps` / `getAdminTourSteps` / `getConnectionsTourSteps` with a single `getWelcomeTourSteps`. `TOUR_CONFIGS` reduced to one `welcome` entry.

### 6c. Welcome Tour anchors

**Added `data-tour` attributes:**
- `McHeroV2.tsx` — `data-tour="command-center"` on the hero `<section>`, plus a wrapper `<div data-tour="ai-analyst">` around `<McClarionConsole>`
- `McModulesGrid.tsx` — `data-tour="analytics-modules"` on `<section id="mc-modules">`
- `SaaSUnifiedSettings.tsx` — `data-tour={`settings-tab-${tab.id}`}` on each tab button (line 552)

Reused existing anchors (no changes): `analyst-chat-area`/`analyst-suggestions`/`analyst-input` in `Analyst.tsx`; `connections-services` in `ConnectionsPanel`; `profile-button` in `ProfileDropdown.tsx`.

### 6d. Dropdown rewired to context

**`ProfileDropdown.tsx`** — drops the `onStartTour` prop, reads `useTour()`, and the "Take a Tour" item now renders unconditionally for SaaS users (calling `tour.start('welcome')`).

**`SaaSProfileButton.tsx`** — simplified to `<ProfileDropdown variant="saas" tourTarget />`. The legacy `onStartTour` / `onShowChecklist` props are gone.

**`SaaSDashboard.tsx`** — removed local `showTour` state, the inline `<ProductTour>` mount, and the `onStartTour` props on `SaaSProfileButton` / `OnboardingChecklist`. Auto-launch on first visit now calls `tour.start('welcome')` (gated on `!isTourCompleted('welcome')`).

**`OnboardingChecklist.tsx`** — drops `onStartTour` prop; the "Explore dashboard" item calls `useTour().start('welcome')` directly.

### 6e. Dead code removal

- **Deleted:** `Front_End_UI/clearpath-ui/src/pages/saas/SaaSAdminConsole.tsx` (route already redirects; was the only call site of `getAdminTourSteps`)
- **`SaaSConnections.tsx`** — removed the unused standalone `SaaSConnections` page export (was unrouted; its only consumer was the deleted admin console). `ConnectionsPanel` is unchanged and still embedded in Settings. Dropped the now-unused `ProductTour`, `getConnectionsTourSteps`, `SaaSProfileButton`, `ArrowLeft`, and `useCallback` imports.

### 6f. Welcome Tour step list

10 steps, in order: Command Center hero → modules grid → Clarion asker → analyst chat area → analyst suggestions → analyst input → settings/connections → settings/team tab → settings/baa tab → profile button (back on dashboard).

### 6g. Backend

No backend changes. The existing `markTourCompleted` / `getTourStatus` endpoints accept arbitrary tour IDs; the new `welcome` ID slots in cleanly. Existing users with `dashboard` marked complete will still see the new welcome tour once (different localStorage key + different backend tour ID).

---

## Files changed (all work items)

### New files
- `app/services/timezone_service.py`
- `tests/test_timezone_service.py`
- `docs/session-notes/2026-05-01-welcome-checklist-and-settings-cleanup.md` (this file)
- `Front_End_UI/clearpath-ui/src/contexts/TourContext.tsx`

### Modified — backend
- `app/routes/saas_api.py` — checklist `action_url` fixes + timezone validation on `PUT /settings`
- `app/routes/auth_api.py` — unchanged in code, but `User.timezone` is no longer the canonical TZ
- `app/routes/analyst_api.py` — pass `org_timezone` through executor and Claude service
- `app/routes/meta_analyst_api.py` — pass `org_timezone` through 3 call sites
- `app/routes/projects_api.py` — pass `org_timezone` through executor
- `app/routes/ctm_dashboard_api.py` — TZ-aware helpers + 17 route handlers updated
- `app/routes/meta_leads_api.py` — `/stats` uses org TZ
- `app/routes/synth_report_api.py` — `_parse_dates` returns `(start, end, start_utc, end_utc)`; 33 endpoint call sites updated; 82 UTC-timestamp filter sites switched to half-open UTC bounds; platform-day columns intentionally left on naive `start_dt`/`end_dt`
- `app/llm/llm_service.py` — `_build_today_header` + `org_timezone` kwarg on both insight methods
- `app/llm/prompts.py` — system prompt mentions org-TZ semantics
- `app/llm/analyst_tools.py` — tool descriptions + executor + fetcher properties
- `app/llm/data_fetcher.py` — constructor accepts `org_timezone`
- `app/llm/meta_data_fetcher.py` — constructor accepts `org_timezone`
- `app/llm/ga4_fetcher.py` — constructor accepts `org_timezone`
- `app/llm/fetchers/crm_fetcher.py` — UTC bounds via org TZ
- `app/llm/fetchers/ctm_fetcher.py` — UTC bounds via org TZ (5 methods)
- `app/llm/fetchers/meta_attribution_fetcher.py` — UTC bounds via org TZ (3 methods)

### Modified — frontend
- `Front_End_UI/clearpath-ui/src/pages/saas/SaaSUnifiedSettings.tsx` — BAA tab added, Preferences tab removed, Notifications/Branding/Data Retention removed from Organization tab, Account-tab TimezoneSelect removed, `data-tour={`settings-tab-${tab.id}`}` added to each tab button for the welcome tour
- `Front_End_UI/clearpath-ui/src/components/saas/OnboardingChecklist.tsx` — `first_sync_completed` icon entry removed; "Explore dashboard" item now calls `useTour().start('welcome')` directly (no more `onStartTour` prop)
- `Front_End_UI/clearpath-ui/src/components/saas/ProductTour.tsx` — `route` field on `TourStep`, cross-route navigate + retry-poll, replaced four old step exports with `getWelcomeTourSteps`, `TOUR_CONFIGS` reduced to `welcome`
- `Front_End_UI/clearpath-ui/src/components/profile/ProfileDropdown.tsx` — uses `useTour()`; "Take a Tour" renders unconditionally for SaaS users
- `Front_End_UI/clearpath-ui/src/components/saas/SaaSProfileButton.tsx` — drops `onStartTour` / `onShowChecklist` props
- `Front_End_UI/clearpath-ui/src/pages/saas/SaaSDashboard.tsx` — removed local tour state; auto-launch via `useTour().start('welcome')`
- `Front_End_UI/clearpath-ui/src/components/mission-control/McHeroV2.tsx` — `data-tour="command-center"` on the hero, `data-tour="ai-analyst"` wrapper around `<McClarionConsole>`
- `Front_End_UI/clearpath-ui/src/components/mission-control/McModulesGrid.tsx` — `data-tour="analytics-modules"` on `<section id="mc-modules">`
- `Front_End_UI/clearpath-ui/src/App.tsx` — wraps `<Routes>` with `<TourProvider>`
- `Front_End_UI/clearpath-ui/src/pages/saas/SaaSConnections.tsx` — removed dead standalone `SaaSConnections` export + its `<ProductTour>` mount; `ConnectionsPanel` unchanged
- `Front_End_UI/clearpath-ui/vite.config.ts` — proxy `API_TARGET` reverted to `http://localhost:8000`

### Deleted — frontend
- `Front_End_UI/clearpath-ui/src/pages/saas/SaaSAdminConsole.tsx` — dead code; route already redirected, only call site of broken `getAdminTourSteps`

---

## Verification

- **Type check:** `npx tsc --noEmit` (frontend) — clean
- **Backend syntax:** `python -m py_compile` against all 14 modified `.py` files — clean
- **Unit tests:** 13/13 timezone service tests pass
- **AI Analyst end-to-end** (manual, recommended): set org TZ to `America/Los_Angeles`, ask "what's today's date?" near 9pm ET — confirm response shows the PT date. Ask "show me yesterday's CRM leads" near midnight PT — confirm SQL bounds use PT-midnight, not UTC-midnight.
- **Dashboard parity** (manual): set org TZ to `America/Denver`, pick "Last 7 days" in CTM dashboard at 11pm MT — confirm range starts at "today MT minus 7" not "today UTC minus 7". Confirm CRM-backed widget numbers match what AI Analyst returns for the same range.
- **Settings UI** (manual): Account tab no longer shows Timezone; Organization tab Timezone selector still saves and persists; Preferences tab is gone; BAA tab present for admins.
- **Backwards compat:** for orgs with missing/null `settings.timezone`, `get_org_tz` falls back to `America/New_York` (matches today's behavior). No migration needed.
- **Welcome tour** (manual): from any SaaS page, open the profile dropdown, click "Take a Tour" — confirm the menu item is visible (previously only on dashboard) and the tour walks Dashboard → Analyst → Settings (Connections / Team / BAA) → Profile, navigating between routes automatically. Each spotlight should land on a real element (no blank "Next" clicks). Auto-launch on first dashboard load: `localStorage.removeItem('clarion_tour_welcome')` then reload `/saas/dashboard`.

---

## Known follow-ups

- **Wider TZ rollout** — AI Analyst path, main dashboards, and Synth Report are now org-TZ-aware. ~70 other route files still use `datetime.now()` / `datetime.utcnow()` for date math (CRM, auto-dialer, notifications, admin/audit). They're correct under UTC today; converting them is a separate pass.
- **Backend deployment required** — the checklist `action_url` fixes and the new BAA tab cannot be tested end-to-end against the dev frontend until the backend is deployed (production currently still serves the old broken `/saas/admin?tab=...` URLs).
