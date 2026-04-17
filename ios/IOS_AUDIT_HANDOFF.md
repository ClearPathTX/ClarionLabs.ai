# iOS Audit Handoff — Remaining Work

Context for picking up the iOS app audit in a new Claude Code session.

---

## Background

Working on the iOS app at `ios/ClarionLabs/` — a SwiftUI native app for the ClarionLabs.ai multi-tenant CRM/analytics SaaS. The project root is `/Users/benjamincastro/Documents/GitHub/ClarionLabs.ai`. The iOS directory is **untracked in git** (new addition).

Prior sessions audited the iOS `CRMLeadDetailView`, `CRMLeadListView`, and 4 other feature tabs against the React web app and fixed ~30 bugs: silent `catch {}` error swallowing, missing fields, missing SMS tab, pagination, soft delete/restore, bulk edit, CSV export, campaign filter. Zero `catch {}` remain in `ios/ClarionLabs/ClarionLabs/` today. All touched files parse cleanly.

## What's still open

The audit was scoped to Google-lead CRM views. These areas were **never audited** against the web app and likely have the same kind of field/feature drift:

### 1. `MetaLeadDetailView` — field + silent-error audit
- **File**: `ios/ClarionLabs/ClarionLabs/Features/CRM/MetaLeadDetailView.swift`
- **Web ground truth**: `Front_End_UI/clearpath-ui/src/pages/MetaLeadDetail.tsx`
- **Model**: `MetaLead` struct in `ios/ClarionLabs/ClarionLabs/Models/CRM/Lead.swift` (around line 202). It already has ~40 fields but may be missing any the web renders.
- **What to look for**: Same pattern as the Google lead audit — silent `catch {}` or non-empty `catch { /* ignored */ }` blocks, missing field decoding, missing tabs (notes/tasks/SMS/calls), no pagination on sub-lists, empty-state vs error-state confusion. Apply the same fix pattern used in `CRMLeadDetailView.swift`: per-section `@State loadError`, error-variant `EmptyStateView` with Retry button, `ErrorBanner` for mutation failures.

### 2. Real-time WebSocket / SSE updates — architecture feature
- **Web behavior**: The React CRM likely subscribes to a push channel for notes/tasks/calls updates. Check `Front_End_UI/clearpath-ui/src/services/crmApi.ts` and grep web code for `useWebSocket`, `EventSource`, `SSE`, or `subscribe`.
- **iOS current state**: iOS has `ios/ClarionLabs/ClarionLabs/Core/Networking/SSEClient.swift` — SSE infrastructure already exists, used by the Analyst streaming chat. Not used by CRM.
- **Backend**: look for WS/SSE endpoints in `app/routes/`. Memory mentions `self-healing Redis pub/sub listener for cross-task WS broadcast` (commit `af0522b`), so a WS broadcast system exists server-side.
- **Scope**: Multi-hour work. Needs a `CRMWebSocketClient` or similar, integration into the detail view to live-update `notes`/`tasks`/`calls` arrays on incoming events. **Confirm with user before starting** — may be lower priority than dashboard audits.

### 3. Dashboard views never audited
Each of these likely has the same kinds of silent errors and field-drift bugs. None were audited in prior sessions:
- `ios/ClarionLabs/ClarionLabs/Features/CRM/CRMDashboardView.swift` vs `Front_End_UI/clearpath-ui/src/pages/CRMDashboard.tsx`
- `ios/ClarionLabs/ClarionLabs/Features/CRM/CallNotesAnalyticsView.swift` vs `Front_End_UI/clearpath-ui/src/pages/CallNotesAnalytics.tsx`
- `ios/ClarionLabs/ClarionLabs/Features/Dashboard/GoogleAds/GoogleAdsDashboardView.swift` — web uses Recharts-heavy dashboards
- `ios/ClarionLabs/ClarionLabs/Features/Dashboard/MetaAds/MetaAdsDashboardView.swift`
- `ios/ClarionLabs/ClarionLabs/Features/Dashboard/SynthReport/SynthDashboardView.swift` vs `Front_End_UI/clearpath-ui/src/pages/saas/SaaSDashboard.tsx` (Memory: SynthReport runs at `localhost:3002/saas/synth-report`, **not in production**)
- `ios/ClarionLabs/ClarionLabs/Features/Dashboard/CTM/CTMDashboardView.swift`
- `ios/ClarionLabs/ClarionLabs/Features/Dashboard/CommandCenterView.swift`
- `ios/ClarionLabs/ClarionLabs/Features/Dashboard/InternalDashboardView.swift`
- `ios/ClarionLabs/ClarionLabs/Features/Analyst/AnalystChatView.swift` — big one, streaming chat. Memory has extensive notes on the AI Analyst pipeline fixes on the web side; iOS may be drifting.
- `ios/ClarionLabs/ClarionLabs/Features/Notifications/NotificationListView.swift`
- `ios/ClarionLabs/ClarionLabs/Features/CRM/CRMKanbanView.swift` — was touched to add `includeDeleted: nil` but not audited. Web has drag-drop.

### 4. Auth flow
- `ios/ClarionLabs/ClarionLabs/Features/Auth/` — Login, Register, ForgotPassword, EmailVerification, OrgPicker. Never audited. Check against how web handles 2FA, SAML, org switching.

## Fix pattern to apply (use this as the template)

Every iOS data-loading view in this codebase should follow this pattern. The prior sessions enforced it for CRM — match the style exactly:

```swift
struct SomeView: View {
    @State private var items: [Item] = []
    @State private var isLoading = true
    @State private var loadError: String?

    var body: some View {
        Group {
            if isLoading && items.isEmpty {
                ProgressView().tint(Color.clCyan)
            } else if let loadError, items.isEmpty {
                EmptyStateView(
                    icon: "exclamationmark.triangle",
                    title: "Couldn't Load X",
                    subtitle: loadError,
                    actionTitle: "Retry"
                ) {
                    Task { await load() }
                }
            } else if items.isEmpty {
                EmptyStateView(icon: "...", title: "No X", subtitle: "...")
            } else {
                // Normal list rendering
            }
        }
        .task { await load() }
    }

    private func load() async {
        isLoading = true
        do {
            items = try await apiClient.request(.someEndpoint)
            loadError = nil
        } catch {
            DebugLog.write("load FAILED: \(error)", tag: "SOME_TAG")
            loadError = error.localizedDescription
        }
        isLoading = false
    }
}
```

For mutations (send/save/delete): use `ErrorBanner` at the top of the view, restore any input the user lost (e.g. `inputText = text` after failed message send), call `Haptics.error()`.

## Key files/conventions

- **Networking**: `APIClient.swift` uses `.convertFromSnakeCase` for decode and `.convertToSnakeCase` for encode — Swift `camelCase` auto-maps to backend `snake_case`. Custom date decoder handles ISO + naive PostgreSQL timestamps.
- **API routes**: `APIRouter.swift` — big enum with all endpoints. 800+ lines. When adding new endpoints, update the `method`, `path`, auth switch, query params switch, and body encoder switch.
- **Error type**: `APIError` conforms to `LocalizedError` — `error.localizedDescription` gives friendly messages.
- **SharedUI**: `EmptyStateView.swift` has `EmptyStateView` (supports `actionTitle`+`action` for retry), `ErrorBanner` (dismissible), `LoadingOverlay`. `ShareSheet.swift` for file sharing (new, added last session).
- **Logging**: `DebugLog.write(msg, tag: "TAG")` — never `print()` for real errors. Tags used so far: `CRM_DETAIL`, `BEN`, `TEAM`, `MSG`, `SYNC`, `SETTINGS`.
- **State pattern**: `@Observable` view models (iOS 17+), `@State` for view-local. `@Bindable` when passing to subviews.
- **Parse check command** (run after every edit round):
  ```bash
  swiftc -parse <file1> <file2> ... 2>&1 && echo "PARSE OK"
  ```
  This catches syntax errors without needing a full Xcode build. Zero output = success.

## What NOT to do

- **Don't run a full `xcodebuild`** — it'll take minutes and likely fail on missing certs. `swiftc -parse` is enough to catch syntax errors.
- **Don't create new model files** — all CRM models live in `Lead.swift`. Extend in place.
- **Don't rename existing fields** to match snake_case — the decoder handles conversion. Add new fields as camelCase Swift properties.
- **Don't add backwards-compat shims** — iOS is untracked, there's no deployed version to be compatible with.
- **Don't wrap everything in sub-agents for exploration** — the files are small enough to read directly. Only spawn an Explore agent when scanning a full dashboard page against a React component that's 1000+ lines.

## How to start

Ask the user which area to tackle first. Good order of priority:

1. **MetaLeadDetailView audit** — closest analog to the work already done, same fix pattern applies, highest user-visible value.
2. **CRMDashboardView + CallNotesAnalyticsView** — these are tabs users see on every session.
3. **AnalystChatView** — important because of the heavy investment in AI Analyst fixes on the web side (memory has extensive notes); iOS likely drifted.
4. **Auth views** — important but lower user-facing blast radius once logged in.
5. **Remaining dashboards** (Google Ads, Meta Ads, Synth, CTM, Command Center, Internal) — batch these, they're similar in structure.
6. **Real-time WebSocket** — last, needs user confirmation it's wanted.

## Memory + project conventions

This project has a `CLAUDE.md` at root and auto-memory that loads every conversation. Key things to remember:
- Multi-tenant SaaS, every decision scales across many clients.
- Three codebases share one database: ClarionLabs.ai (this repo), CPTS Backend, Meta Ads Pipeline. **Do not create data sync workers here.**
- Deploy via `./scripts/deploy-ecs.sh` — but iOS doesn't deploy there, it's a native app.
- Logging: `loguru` only on backend, never `print()`. For iOS, `DebugLog.write`.
- Tests use SQLite in-memory, not real Postgres.

## First command to run in the new session

```
Read ios/ClarionLabs/ClarionLabs/Features/CRM/MetaLeadDetailView.swift
```

Then compare against `Front_End_UI/clearpath-ui/src/pages/MetaLeadDetail.tsx`. Apply the same bug-hunt lens as the prior audit: silent catches, missing fields, missing tabs, pagination, empty-state vs error-state.

Good luck.
