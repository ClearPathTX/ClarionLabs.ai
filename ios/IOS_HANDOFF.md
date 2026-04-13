# ClarionLabs iOS App — Current State (2026-04-09)

## What It Is
Native iOS app for ClarionLabs.ai — connects to the existing FastAPI backend at `https://api.clarionlabs.ai`. SwiftUI, MVVM, iOS 18+, Swift 6 strict concurrency. Lives at `/Users/benjamincastro/Documents/GitHub/ClarionLabs.ai/ios/ClarionLabs/`.

Full context doc: `/Users/benjamincastro/Documents/GitHub/ClarionLabs.ai/ios/IOS_CONTEXT.md`
Plan file: `/Users/benjamincastro/.claude/plans/expressive-imagining-milner.md`

## Build & Run
```bash
cd /Users/benjamincastro/Documents/GitHub/ClarionLabs.ai/ios/ClarionLabs
xcodegen generate
xcodebuild -project ClarionLabs.xcodeproj -scheme ClarionLabs -sdk iphonesimulator26.4 -destination 'id=83D1A862-BD17-4823-8B00-2E4ECE2FEF93' build
```
Simulator: iPhone 17 Pro, ID `83D1A862-BD17-4823-8B00-2E4ECE2FEF93`
Test accounts: `onboarding@flagler.com` / `test1234` (SaaS), `benjamin@clearpathtx.com` (internal)

## What's Built & Working
- **Auth**: Login (dual /saas + /auth fallback), register, org picker, email verification, forgot password flow
- **4 Dashboards**: SynthReport, CTM, Google Ads, Meta Ads — all functional with date pickers, **in-memory caching** (cacheFirst policy)
- **CRM**: Lead list (Google/Meta tabs), lead detail (**6 tabs**: Details/Calls/Notes/Tasks/VOB/Campaign), create, filters, analytics, swipe status change, **Kanban board** (6 columns, context-menu to move leads), **bulk actions** (multi-select, bulk status change), **Call Notes Analytics** (barriers/patterns/trends with timeseries chart)
- **AI Analyst**: SSE streaming chat with tool call badges, markdown rendering (tables, headers, code blocks, lists), suggested queries, follow-up suggestions, clear chat — UI matches web app design
- **Messaging**: Team DMs, SMS (Mac Mini fleet), FB Messenger
- **B.E.N.**: Patient management, eligibility checks, payer search, PDF/CSV export
- **Notifications** with **30-second polling** for badge counts, **push notification registration** (APNs → backend)
- **Settings**: Profile, subscription, change password, **Team Management** (members list, invite, remove, role badges), **Connections** (OAuth status for Google Ads/Meta/GA4/CTM/Salesforce), **Environment toggle** (Production/Staging)
- **Meta Lead Detail**: Full extended fields (patient info, insurance, clinical, treatment plan, financial, emergency contacts)
- **Loading skeletons**: Shimmer effect on all views — CRM list, Kanban, all 4 dashboards, Messages (3 tabs), Notifications
- **In-memory response cache** on APIClient with TTL and cacheFirst/networkFirst/networkOnly policies
- **150+ API endpoints** wired in APIRouter

## Bugs Fixed This Session
1. `async let` crashes → replaced with `withTaskGroup` / sequential awaits (3 files)
2. Login fallback logic → only falls through on 401/404, surfaces server errors
3. Forgot password → new `ForgotPasswordView.swift` wired to `/saas/forgot-password`
4. Tab routing → added `.analyst` case to `AppTab` enum, fixed internal Analyst tab
5. CRM status swipe → in-place update instead of full list reload
6. CRMDashboardView → added error banner with retry button
7. SSE reconnection → 3 retries with exponential backoff (1s/2s/4s)
8. AuthInterceptor timeout → 15s timeout via `withThrowingTaskGroup` race
9. `AnyCodable` → replaced with `JSONValue` enum (fully Sendable-safe)
10. Silent catch blocks → added `print()` logging
11. **CRITICAL**: Added `X-Requested-With: XMLHttpRequest` header on all non-GET requests — backend CSRF middleware rejects POST/PUT/DELETE/PATCH without it. This was blocking ALL mutating requests.
12. **AI Analyst UI redesign** — gradient message bubbles, "Clarion"/"You" badges, timestamps, copy button, pill-shaped input bar with cyan glow, suggested query chips, follow-up suggestions
13. **MarkdownView component** (`SharedUI/MarkdownView.swift`) — custom markdown parser rendering tables (gradient cyan headers, cell borders, navy body), headers (cyan-300 with separators), code blocks (monospaced, navy-800 bg), bullet/numbered lists, blockquotes

## What's Left to Build

### Bugs
- **Physical device login not working** — needs real-device debugging (signing/bundle ID, network, or profile fetch). May already be fixed after session 3 rebuild.

### Removed from scope
Internal-only features (Database Explorer, Auto-Dialer controls, Rep Monitor, ML Versioning) will NOT be built.

## Features Built — Session 2 (2026-04-09)
1. **Notification polling** — 30s timer in MainTabView polls `/notifications/stats`, updates badge
2. **Push notifications** — APNs permission request on login, token sent to `/saas/device-token`
3. **CRM Kanban board** — 6 horizontally-scrolling columns, context-menu to move leads, optimistic updates
4. **CRM List/Kanban toggle** — toolbar icon switches between list and kanban views
5. **CRM bulk actions** — multi-select mode, Select All, bulk status change bar with colored pills
6. **Loading skeletons** — shimmer effect on CRM list, Kanban board (reuses existing `View+Shimmer.swift`)
7. **Staging environment toggle** — `APIEnvironment` enum with UserDefaults persistence, picker in Settings
8. **In-memory response cache** — `ResponseCache` on APIClient with TTL, integrated into CTM/Meta/CRM dashboards
9. **Call Notes Analytics** — full page with barriers (severity badges, bars), patterns grid, trends (improving/worsening/new), timeseries chart
10. **Lead Detail VOB tab** — insurance info, verification status, admission details, level of care
11. **Lead Detail Campaign tab** — attribution, lead scoring bar, hotlist, form info, activity timeline
12. **Meta Lead Detail extended fields** — patient info, insurance, clinical, treatment plan, financial, emergency contacts
13. **Settings Team Management** — member list with role badges, invite via email, swipe to remove, revoke invitations
14. **Settings Connections** — OAuth status for Google Ads, Meta Ads, GA4, CTM, Salesforce with sync timestamps
15. **APIRouter** — added 12 new endpoints (call notes analytics, team management, connections)

## Features Built — Session 3 (2026-04-09) — Polish
1. **Dynamic Type** — fixed hardcoded fonts in AnalystChatView, LoginView, MarkdownView → semantic `.body`/`.largeTitle`; added `DynamicType.swift` with `accessibleTapTarget()` and `dynamicLineLimit()` modifiers
2. **Loading skeletons** — `DashboardSkeleton`, `MessageListSkeleton`, `NotificationListSkeleton`, `PatientRowSkeleton` integrated into all 4 dashboards, Messages (3 tabs), Notifications
3. **VoiceOver accessibility** — combined labels on GoogleLeadRow, StatusBadge, KPICard, NotificationRow, KanbanCard with hints
4. **Unit tests (20)** — ResponseCacheTests (6: set/get, expiry, prefix invalidation, thread safety), CRMModelTests (14: enum counts, model decoding, environment URLs)
5. **UI tests (9)** — LoginFlowTests (4), AccessibilityTests (2), NavigationTests (3)
6. **Physical device build** — `DEVELOPMENT_TEAM: 6P2ZPV9U9D` in project.yml, built + installed on iPhone 17

## Features Built — Session 4 (2026-04-09) — Final Features
1. **Data Sync Dashboard** — connection health summary (healthy/warning/stale/failing), sync metrics (7-day success rate, avg duration, items synced), connected accounts list with platform icons + health badges, recent jobs with progress bars. Linked from both SaaS More and Internal More views.
2. **Meta Lead Detail editing** — full edit sheet with all fields (contact, patient, insurance, clinical, treatment, financial, emergency contacts). `MetaLeadUpdateRequest` expanded from 5 to 35+ fields. Pencil icon in toolbar opens sheet, saves via PATCH.
3. **Backend CSV export endpoint** — `GET /crm/leads/export/csv` with all filters (status, search, date range, assigned_to, vob, admitted, campaign, source). Returns StreamingResponse with 25 columns, up to 10K leads.
4. **Backend Related Leads endpoint** — `GET /crm/leads/{id}/related` finds leads with matching phone/email/name hash. Returns match_fields and match_score sorted by relevance.
5. **CRM Lead Detail — Related tab** — 7th tab showing related leads with match field badges (phone/email/name), tappable rows to navigate to related lead detail.
6. **B.E.N. loading skeletons** — `PatientListSkeleton`, `PatientDetailSkeleton`, `EligibilityCheckListSkeleton`, `EligibilityResultSkeleton` replacing all ProgressView() spinners.
7. **B.E.N. haptics audit** — added haptics to: create patient button (light), payer selection (selection), run check button (medium), export PDF/CSV buttons (light).
8. **APIRouter** — added 7 new endpoints: syncStatus, syncMetrics, syncHealth, syncAccounts, syncJobs, crmExportCSV, crmRelatedLeads.
9. **Test fix** — updated LeadDetailTab count assertion from 6 → 7 for new Related tab. All 20 unit tests passing.

## Key Architecture Notes
- Two completely different UIs based on `user_type`: SaaS (cyan accent, RLS-scoped) vs Internal (orange accent, all data)
- Login tries `/saas/login` first, falls back to `/auth/login`
- Backend CSRF requires `X-Requested-With: XMLHttpRequest` on all POST/PUT/DELETE/PATCH — already added in `APIRouter.asURLRequest()`
- CSRF-exempt paths: `/saas/login`, `/auth/login`, `/saas/register`, webhooks
- SSEClient has reconnection with 3 retries + exponential backoff (1s/2s/4s)
- AuthInterceptor is an actor with continuation queue + 15s timeout for token refresh
- `JSONValue` enum replaces old `AnyCodable` (fully Sendable-safe)
- `MarkdownView` parses markdown into blocks (heading, table, code, list, blockquote, paragraph) and renders each with styled SwiftUI views
- SSE debug logging writes to file via `sseDebugLog()` in SSEClient — can be removed once stable
