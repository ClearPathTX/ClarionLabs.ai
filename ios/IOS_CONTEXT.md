# ClarionLabs iOS App — Full Context

## What We're Building
Native iOS app for ClarionLabs.ai — connects to the existing FastAPI backend at https://api.clarionlabs.ai. Same database, same API, same users.

## Project Location

```
/Users/benjamincastro/Documents/GitHub/ClarionLabs.ai/ios/ClarionLabs/
Xcode project: ClarionLabs.xcodeproj (generated via xcodegen from project.yml)
iOS 18+, Swift 6 strict concurrency, SwiftUI, MVVM
```

## Build & Run Commands

```bash
cd /Users/benjamincastro/Documents/GitHub/ClarionLabs.ai/ios/ClarionLabs

# Regenerate project after adding/removing files
xcodegen generate

# Build
xcodebuild -project ClarionLabs.xcodeproj -scheme ClarionLabs -sdk iphonesimulator26.4 -destination 'id=83D1A862-BD17-4823-8B00-2E4ECE2FEF93' build

# Install & launch on simulator
APP_PATH=$(find ~/Library/Developer/Xcode/DerivedData/ClarionLabs-*/Build/Products/Debug-iphonesimulator -name "ClarionLabs.app" -type d 2>/dev/null | head -1) && xcrun simctl install 83D1A862-BD17-4823-8B00-2E4ECE2FEF93 "$APP_PATH" && xcrun simctl terminate 83D1A862-BD17-4823-8B00-2E4ECE2FEF93 com.clarionlabs.ios 2>/dev/null; xcrun simctl launch 83D1A862-BD17-4823-8B00-2E4ECE2FEF93 com.clarionlabs.ios

# Clean reinstall (clears keychain/cache)
xcrun simctl uninstall 83D1A862-BD17-4823-8B00-2E4ECE2FEF93 com.clarionlabs.ios && xcrun simctl keychain 83D1A862-BD17-4823-8B00-2E4ECE2FEF93 reset
```

## Simulator
iPhone 17 Pro, ID: 83D1A862-BD17-4823-8B00-2E4ECE2FEF93, iOS 26.4

## Test Accounts
- `onboarding@flagler.com` / `test1234` — SaaS user (user_type='saas'), Flagler organization
- `benjamin@clearpathtx.com` — Internal user (user_type='internal'), sees all orgs

---

## CRITICAL: Internal vs SaaS User Architecture

The app has TWO completely different UIs based on `user_type` field on the User model in the database.

### How User Type is Determined

**Database**: `users.user_type` column — either `'saas'` (default for /saas/register) or `'internal'` (default for /auth/register)

**Login flow** (AuthManager.swift):
1. Tries `POST /saas/login` first — if it succeeds, `userType = "saas"`
2. If that fails (not a SaaS user), falls back to `POST /auth/login` — `userType = "internal"`
3. `userType` is stored on `AppState.userType` and drives the entire UI

**Backend enforcement**:
- SaaS endpoints use `get_current_saas_user()` which rejects `user_type != 'saas'`
- Internal endpoints use standard `get_current_user()`
- RLS filters SaaS users to their org's data only; internal users see everything

### SaaS User Experience (onboarding@flagler.com)

**Tab bar** (cyan accent): Dashboard | CRM | Messages | B.E.N. | More

**Dashboard tab** → CommandCenterView:
- Trial/subscription banner (if applicable)
- Welcome header with user name
- Hero card: Clarion AI Analyst (tap → AnalystChatView)
- "Analytics & Data" section: Google Ads, Meta Ads, CTM, SynthReport (each → DashboardPickerView)
- "Modules" section: CRM, B.E.N.
- Profile avatar → Settings

**CRM tab** → CRMLeadListView (Google/Meta tabs, filters, search, pagination)
**Messages tab** → MessagesTabView (Team DMs / SMS / FB Messenger)
**B.E.N. tab** → BENTabView (Patients / Checks / Payers)
**More tab** → AI Analyst, Notifications, Settings, Sign Out

**Data scope**: ONLY their organization's data (Flagler). RLS enforced at DB layer.

**Web equivalent routes**: All `/saas/*` routes — `/saas/dashboard`, `/saas/analytics`, `/saas/meta`, `/saas/crm`, `/saas/analyst`, `/saas/ctm-dashboard`, `/saas/synth-report`, `/saas/settings`

### Internal User Experience (benjamin@clearpathtx.com)

**Tab bar** (orange/amber accent): Home | CRM | Analyst | B.E.N. | More

**Home tab** → InternalDashboardView:
- "INTERNAL" badge with user name
- Dashboards section: SynthReport, Google Ads, Meta Ads, CTM
- Tools section: AI Analyst, CRM, B.E.N., Messages
- Admin section: Notifications, Settings

**CRM tab** → CRMLeadListView (same component, but sees ALL orgs' data)
**Analyst tab** → AnalystChatView directly (dedicated tab — internal users use it constantly)
**B.E.N. tab** → BENTabView
**More tab** → InternalMoreView (Messages, all 4 dashboards, Notifications, Settings, Sign Out)

**Data scope**: ALL organizations, ALL data. No RLS filtering.

**Web equivalent routes**: All non-`/saas/` routes — `/dashboard`, `/analyst`, `/crm`, `/database`, `/auto-dialer`, `/rep-monitor`, etc.

### Key Differences Summary

| Aspect | SaaS | Internal |
|---|---|---|
| user_type | "saas" | "internal" |
| Login endpoint | /saas/login (SHA256+bcrypt) | /auth/login (raw bcrypt) |
| Profile endpoint | /saas/profile | /auth/me (fallback) |
| Accent color | Cyan | Orange/amber |
| Landing page | Command Center (hex-card hub) | Internal Dashboard (sectioned list) |
| AI Analyst | In More tab | Dedicated 3rd tab |
| Messages | Dedicated 3rd tab | In More tab |
| Data access | Own org only (RLS) | All orgs |
| Trial banner | Yes (if in trial) | No |
| Subscription info | Shown in Settings | Hidden |

### Where This Logic Lives in Code

- `AppState.swift` → `userType: String`, `isSaaSUser: Bool`, `isInternalUser: Bool`
- `AuthManager.swift` → Sets `userType` during login, determines profile endpoint
- `LoginViewModel.swift` → Sets `appState.userType = authManager.userType` after login
- `RootView.swift` → `restoreSession()` sets `appState.userType` on re-launch
- `MainTabView.swift` → `if appState.isInternalUser { internalTabView } else { saasTabView }` — completely different tab bars
- `CommandCenterView.swift` — SaaS landing page
- `InternalDashboardView.swift` — Internal landing page
- `MoreView` — SaaS more menu
- `InternalMoreView` — Internal more menu (has extra dashboard links)

---

## What's Built (All Phases)

### Core/Networking
- APIClient, APIRouter (140+ endpoints), AuthInterceptor (actor, auto token refresh), SSEClient (for AI Analyst streaming), APIError

### Core/Auth
- KeychainService, TokenStore, AuthManager (tries /saas/login first, falls back to /auth/login)

### Models
- Auth (TokenResponse, UserProfile, Organization)
- CRM (Lead, LeadDetail with 50+ fields, MetaLead, Notes, Tasks, TeamMember, CRMAnalytics, CallAnalytics, GeographicAnalytics)
- BEN (Patient, Policy, EligibilityCheck, Payer, SmartVerify)
- Messaging (DMConversation, DirectMessageResponse, ChatRoom, SMS, FB)
- MetaAds (MetaAdsKPIs, MetaCampaign, MetaAd, MetaTimeSeriesPoint, MetaAdsFunnel, MetaDemographicEntry)
- CTM, Analytics, Notifications

### Features/Auth
- LoginView, RegisterView, OrgPickerView, EmailVerificationView — dark navy theme with cyan glow

### Features/Dashboard
- CommandCenterView (SaaS landing) — hero AI card, feature cards with gradient borders, trial banner
- InternalDashboardView (Internal landing) — sectioned feature list with INTERNAL badge
- DashboardPickerView — 4 tabs: SynthReport / CTM / Google Ads / Meta Ads (accepts initialDashboard param)
- SynthDashboardView — /synth-report/overview, KPIs, daily ad spend chart, lead funnel
- CTMDashboardView — /ctm-dashboard/all, 4 tabs (Overview/Agents/Keywords/Geo)
- GoogleAdsDashboardView — /analytics/kpis + campaigns + timeseries + landing-pages
- MetaAdsDashboardView — /meta/kpis + campaigns + top ads + funnel + timeseries

### Features/CRM
- CRMLeadListView — Google/Meta tabs, search (debounced 300ms), filters, infinite scroll, swipe status change, analytics cards at top
- CRMLeadListViewModel — pagination, search, filters, bulk actions
- CRMLeadDetailView — 4 tabs (Details/Calls/Notes/Tasks), edit sheet, call cards with expandable transcripts, note/task CRUD
- CRMLeadCreateView — form with validation
- CRMFilterSheet — status, VOB, admitted, date range filters
- CRMDashboardView — tasks widget, overdue tasks, pipeline breakdown, CTM first-call metrics (accessible from CRM toolbar)
- MetaLeadDetailView — Meta-specific lead detail with campaign/contact/notes

### Features/Analyst
- AnalystChatView — SSE streaming chat via SSEClient, tool call badges (executing→completed), markdown rendering, cancel stream, welcome message with suggested queries

### Features/Messages
- MessagesTabView — 3 tabs: Team / SMS / FB Messenger
- TeamDMListView + DMConversationView (list conversations, send messages)
- SMSInboxView + SMSConversationView (iMessage via Mac Mini fleet)
- FBMessengerInboxView + FBConversationView

### Features/BEN
- BENTabView — 3 tabs: Patients / Checks / Payers
- PatientListView + PatientDetailView + PatientCreateView
- EligibilityCheckListView + EligibilityResultView (coverage status, plan info, benefits breakdown)
- RunEligibilityCheckView (uses SmartVerify endpoint)
- PayerSearchView
- Export PDF/CSV from result view

### Features/Notifications
- NotificationListView — list with mark read (individual + all), type icons, unread dots, relative timestamps

### Features/Settings
- SettingsView — profile info, subscription/trial status, change password, app version, sign out with confirmation
- ChangePasswordView

### Navigation
- RootView (auth gate — validates stored tokens on launch)
- MainTabView (switches SaaS vs Internal tab bars based on appState.userType)
- DeepLinkRouter

### SharedUI
- KPICard, KPICardGrid, DashboardCard, DateRangePicker (presets: 7d/14d/30d/90d/custom), SearchBar, EmptyStateView, ErrorBanner, LoadingOverlay, StatusBadge

### Branding
- Dark navy theme (#0A0E14 background, #151B23 surface, #0080FF primary, #00E6E6 cyan accent)
- Color+Brand.swift has full navy scale (100-900), semantic colors, gradients
- SaaS users: cyan accent throughout
- Internal users: orange/amber accent to visually distinguish

---

## Key Architecture Decisions
- Login: tries /saas/login first (SHA256+bcrypt), falls back to /auth/login (raw bcrypt) for internal users
- SynthReport uses /synth-report/overview (NOT /synth-report/kpis) — this matches what the web app shows
- Date ranges: "30d" = daysAgo(29), matching web's calculation exactly (30-day window inclusive of today)
- Swift 6 strict concurrency: ViewModels use @Observable, AuthInterceptor is an actor, avoid async let (causes crashes — use sequential awaits instead)
- AppState is @MainActor @Observable
- All API responses use Codable with .convertFromSnakeCase decoder
- xcodegen regeneration needed when adding/removing Swift files
- DashboardPickerView removed its own NavigationStack — it's pushed inside CommandCenterView's stack

---

## What's Left to Build
- **Physical device login bug** — may already be fixed after session 3/4 rebuilds; needs testing on device
- Everything else is done (Data Sync Dashboard, Meta editing, CRM CSV export, Related Leads, Kanban, bulk actions, Call Notes Analytics, VOB/Campaign tabs, notifications, push, team management, connections, skeletons, Dynamic Type, haptics, VoiceOver, tests)

## Removed from Scope
Internal-only features (Database Explorer, Auto-Dialer controls, Rep Monitor, ML Versioning) will NOT be built in the iOS app.

## Critical Rule
The iOS app must show identical data to the web app. Always verify which API endpoint the web frontend uses before building an iOS feature — check the React components in `Front_End_UI/clearpath-ui/src/`.

## Plan File
Full implementation plan at: `/Users/benjamincastro/.claude/plans/expressive-imagining-milner.md`
