# Contextual AI Analyst Widget — Implementation Plan

> **Branch**: `feature/contextual-ai-analyst`
> **Status**: Planning
> **Date**: 2026-04-16

---

## Problem

Users must navigate to the dedicated `/analyst` page to ask the AI analyst questions. This creates friction — if a user is reviewing their CRM pipeline, Meta Ads dashboard, or any other module and wants an insight, they lose their place and context.

## Solution

Embed a **floating AI analyst chat widget** on every major module page. The widget is contextually aware of which module the user is on, so the analyst automatically prioritizes relevant data tools (e.g., asking "how are my campaigns doing?" on the Meta Dashboard calls `fetch_meta_ads_data`, not Google).

## Architecture

```
┌─────────────────────────────────────────────────────────┐
│  App.tsx                                                │
│  ┌─────────────────────────────────────────────────┐    │
│  │  AnalystWidgetProvider (React Context)           │    │
│  │  - Auto-detects module from route                │    │
│  │  - Holds conversation state (messages, hints)    │    │
│  │  ┌───────────────────────────────────────────┐   │    │
│  │  │  <Routes />                               │   │    │
│  │  │  Page sets optional hints via setHints()  │   │    │
│  │  └───────────────────────────────────────────┘   │    │
│  │  ┌───────────────────────────────────────────┐   │    │
│  │  │  AnalystWidgetGlobal                      │   │    │
│  │  │  - Hidden on /analyst, login, public      │   │    │
│  │  │  ┌─────────────────────────────────────┐  │   │    │
│  │  │  │  AnalystWidget                      │  │   │    │
│  │  │  │  - Floating button (bottom-right)   │  │   │    │
│  │  │  │  - Slide-up chat panel              │  │   │    │
│  │  │  │  - SSE streaming via analystApi     │  │   │    │
│  │  │  │  - Sends module_context to backend  │  │   │    │
│  │  │  └─────────────────────────────────────┘  │   │    │
│  │  └───────────────────────────────────────────┘   │    │
│  └─────────────────────────────────────────────────┘    │
└─────────────────────────────────────────────────────────┘

Backend (analyst_api.py):
  AnalystChatRequest { message, conversation_history, module_context? }
                                                          │
                              ┌────────────────────────────┘
                              ▼
                  AGENTIC_ANALYST_SYSTEM_PROMPT
                  + MODULE_CONTEXT_ADDENDA[module]
                  + hints[]
                              │
                              ▼
                  ClaudeService.stream_insight()
                  (unchanged — context is prompt-only)
```

---

## Implementation Phases

### Phase 1 — Backend (2 files modified)

#### 1. `app/routes/analyst_api.py`
- Add `ModuleContext` Pydantic model (`module: str`, `hints: Optional[List[str]]`)
- Add optional `module_context` field to `AnalystChatRequest`
- In `event_stream()`, compose system prompt by appending module addendum + hints
- **Backward-compatible** — existing callers send no `module_context`, behavior unchanged

#### 2. `app/llm/prompts.py`
- Add `MODULE_CONTEXT_ADDENDA` dictionary mapping module keys to 1-2 sentence prompt guidance
- Tells Claude what page the user is on and which tools to prioritize
- Does **not** restrict tool access — just biases toward relevant tools

### Phase 2 — Frontend Foundation (1 modified, 2 new files)

#### 3. `Front_End_UI/clearpath-ui/src/services/analystApi.ts` (modify)
- Add `ModuleContext` TypeScript interface
- Add optional `module_context` to `AnalystChatRequest`

#### 4. `Front_End_UI/clearpath-ui/src/contexts/AnalystWidgetContext.tsx` (new)
- React context provider with:
  - Auto-detection of module from `useLocation().pathname` via `ROUTE_TO_MODULE` map
  - Conversation state (messages, conversationId) that persists across open/close
  - `setHints()` for optional per-page enrichment
  - `MODULE_SUGGESTED_QUERIES` map with 2-3 starter prompts per module

#### 5. `Front_End_UI/clearpath-ui/src/components/AnalystWidget.tsx` (new)
- Floating chat widget modeled after existing `HelpWidget` pattern:
  - **Button**: Fixed `bottom-6 right-24`, z-50, Sparkles icon with gradient
  - **Panel**: `w-96 max-h-[600px]`, dark navy theme, slides up from button
  - **Features**: SSE streaming, tool execution indicators, markdown rendering, abort support, suggested queries, new conversation reset

### Phase 3 — Integration (2 files)

#### 6. `Front_End_UI/clearpath-ui/src/components/AnalystWidgetGlobal.tsx` (new)
- Route-aware wrapper: hides on `/analyst`, `/saas/analyst`, public/login routes
- Only renders when authenticated

#### 7. `Front_End_UI/clearpath-ui/src/App.tsx` (modify)
- Wrap routes with `<AnalystWidgetProvider>` inside `<BrowserRouter>`
- Add `<AnalystWidgetGlobal />` alongside existing global widgets

### Phase 4 — Optional Per-Page Enrichment (deferred)
- Individual pages call `useAnalystWidget().setHints(...)` to share active state (date ranges, selected accounts, active tabs)
- Additive — can be done incrementally after the core widget ships

---

## Widget Positioning

Three fixed-position widgets coexist without overlap:

| Widget | Position | z-index |
|--------|----------|---------|
| CtmPhoneWidget | bottom-left | z-50 |
| **AnalystWidget** | **bottom-6 right-24** | **z-50** |
| HelpWidget | bottom-6 right-6 | z-50 |

Panels expand upward from their respective buttons.

---

## Target Modules (11)

| Module | Route(s) | Module Key | Tool Bias |
|--------|----------|------------|-----------|
| CRM Kanban | `/crm`, `/saas/crm` | `crm` | `fetch_salesforce_data` |
| CRM Dashboard | `/crm/dashboard`, `/saas/crm/dashboard` | `crm_dashboard` | `fetch_salesforce_data`, `search_call_notes` |
| Auto Dialer | `/auto-dialer` | `auto_dialer` | `fetch_salesforce_data`, `search_call_notes` |
| Meta Dashboard | `/meta-dashboard`, `/saas/meta` | `meta_dashboard` | `fetch_meta_ads_data` |
| Google Ads Dashboard | `/dashboard`, `/saas/analytics` | `google_dashboard` | `fetch_google_ads_data` |
| SynthReport | `/synth-report`, `/saas/synth-report` | `synth_report` | Cross-platform analysis |
| CTM Dashboard | `/ctm-dashboard`, `/saas/ctm-dashboard` | `ctm_dashboard` | `fetch_google_ads_data` (CTM focus) |
| SMS Inbox | `/sms-inbox` | `sms_inbox` | `fetch_meta_ads_data` |
| BEN | `/ben` | `ben` | Insurance/VOB focus |
| Call Notes Analytics | `/crm/call-notes-analytics` | `call_notes_analytics` | `search_call_notes` |
| Outcomes | `/outcomes`, `/saas/outcomes` | `outcomes` | `fetch_salesforce_data` |

---

## Files Summary

| Action | File |
|--------|------|
| Modify | `app/routes/analyst_api.py` |
| Modify | `app/llm/prompts.py` |
| Modify | `Front_End_UI/clearpath-ui/src/services/analystApi.ts` |
| **Create** | `Front_End_UI/clearpath-ui/src/contexts/AnalystWidgetContext.tsx` |
| **Create** | `Front_End_UI/clearpath-ui/src/components/AnalystWidget.tsx` |
| **Create** | `Front_End_UI/clearpath-ui/src/components/AnalystWidgetGlobal.tsx` |
| Modify | `Front_End_UI/clearpath-ui/src/App.tsx` |

---

## Design Decisions

1. **Global rendering, not per-page** — Zero changes to individual page files. The widget auto-detects context from the route.
2. **Prompt-only backend change** — Module context is appended to the system prompt. No tool filtering, no new endpoints, no changes to `ClaudeService` or `AnalystToolExecutor`.
3. **Conversation state in React context** — Persists across widget open/close within a session. Resets on page refresh (acceptable for a utility widget; the full `/analyst` page handles persistence via `conversationApi`).
4. **Lazy-loaded panel** — The chat panel (with ReactMarkdown/remarkGfm) is lazy-loaded; only the small toggle button loads initially.

---

## Verification Plan

1. **Backend**: `POST /analyst/chat/stream` with `module_context: { module: "crm" }` — verify Claude references CRM/pipeline context
2. **Widget renders**: Dev server → navigate to each target page → widget button visible
3. **Context awareness**: On Meta Dashboard, ask "how are my campaigns doing?" → verify `fetch_meta_ads_data` is called
4. **No redundancy**: Widget does NOT appear on `/analyst` or `/saas/analyst`
5. **State persistence**: Open widget → send message → close → reopen → messages preserved
6. **Abort**: Start streaming → click stop or close widget → no errors
7. **Coexistence**: HelpWidget and AnalystWidget both visible, no overlap
