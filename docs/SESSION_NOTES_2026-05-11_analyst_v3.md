# Session Notes — 2026-05-11 → 2026-05-12 — Analyst V3 Polish & UX Overhaul

> Picking this up without access to the chat? Start here.
> Branch: `feature/analyst-polish-integration` (HEAD: `7b0bedc9 feat(analyst): merged Clarion's Read slab, pinned-artifact modal, and Phase 3/4 bug fixes`)
> Last commits on branch:
> - `7b0bedc9` (2026-05-12) — Day 2 work: merged slab + pin modal + Phase 3/4 fixes
> - `7642c549` (2026-05-12) — Epic 07 settings wrap-up (parallel work, not analyst)
> - `37c82b88` (2026-05-11) — Day 1 merge of main into the branch

## TL;DR

We started the session intending to **test the AI Analyst V3 features that landed across Phases 1–10** of the analyst-polish epic. Within ten minutes we found a redesign-shaped problem — the analyst was correct on the data but *bad as a conversation* — and the session pivoted into a real UX overhaul:

- Wrote a session-opening **intent line** ("Let me pull your Google Ads numbers for this month.") that fires before any tool calls.
- Humanized the **tool-progress pills** ("Pulling your Google Ads data" instead of "Fetching Google Ads").
- Added a **synthesis-gap pill** ("Synthesizing your read…") so the user isn't left staring at finished checkmarks during Claude's final synthesis pass.
- Added three **conversational frame blocks** — opener, bridge, outro — that wrap the structured answer so it reads like a thought, not a dashboard. Claude writes the wording per-response under tight word caps; falls back to deterministic templates if the LLM omits the tag.
- Reordered the response slots: opener → takeaways → bridge → KPI → chart → collapsed tables/recs/data-summary/methodology → outro → follow-up chips.
- Built a **deliberate-reveal animator** on the frontend. Backend ships the full payload as one batched `response_complete` event; frontend drains a queue into the bubble at a paced, top-down cadence so the user can read along with the build.
- Hid heavy supporting evidence (tables, recommendations, methodology, data summary) behind **`<CollapsibleBlock>` disclosures** so the default view stays Verdict + KPI tiles + one chart.
- Made the **`Confidence` level on the HeadlineBlock dynamic** — was hardcoded `"medium"`, now derived from sample-size / freshness / band signals.
- Added a real **Notifications tab to Settings** for the Phase 6 anomaly-sensitivity UI (Settings.tsx had been wiped during the main-merge resolution).
- **Repaired the alembic migration chain** — phase chain and main chain had collided at the merge (duplicate revision file numbers 157–164); renamed phase files to 175–181 and re-pointed the chain to graft cleanly. Ran the 7 phase migrations against the local DB.
- Fixed a **silent stream-rendering failure**: an existing `useEffect` was reloading the conversation from the DB the moment we created it mid-stream, which replaced the in-memory streaming assistant message with a DB-restored copy that had a different id. The reveal animator couldn't find the message it was supposed to animate.

### Day 2 (2026-05-12) — Phase 2/3/4 testing pass + structural cleanup

Today's session walked through phase testing and triaged a dozen real bugs surfaced by the walkthrough. Highlights:

- **Killed the floating Clarion's Read pill entirely.** Tried two iterations (sticky pill, compact-on-scroll bar) — both felt out of place. Final design: merge the hero (`headline` / `comparison_summary` / `trend_summary`) **into** the takeaways slab so each response has ONE Clarion's Read container. Hero renders as the visual lede above the verdict + bullets, all inside `.cla-takeaways`. The previous floating-pill abstraction is fully gone (no `findHeroBlock`, no `IntersectionObserver`, no compact bar).
- **Suppressed the redundant `HeadlineBlock`** for `comparison` and `trend` intents on the backend — `KeyTakeawaysBlock` already carries the verbal verdict for those queries, and a separate "$92,458 — Meta spent $92,458 on 1,003 leads" line above it was pure noise.
- **Removed `MEDIUM CONFIDENCE` chips** from both `HeadlineBlockView` and `KpiBlockView`. Chip read "medium" on nearly every response and didn't drive any user action. ConfidenceChip component file kept in case we want to bring it back gated on `low` only.
- **Pinned artifacts now open in a full-width modal** (`PinnedArtifactModal.tsx`, new file) — earlier inline-expand inside the rail was too cramped for KPI grids / tables / trend timelines. Modal renders the block via BlockDispatcher with proper breathing room, includes a refresh button in the header, and an "Open in source thread" deep-link in the footer.
- **`?conversation=N&message=N` deep-link works on every click**, not just initial mount. Added a dedicated `useEffect([searchParams])` watcher in AnalystV3 so the link re-fires from within an already-open analyst page; the original one-shot `?q=` seed effect is unchanged.
- **Pin success now refreshes the canvas without a page reload.** `PinButton` dispatches `window.dispatchEvent(new CustomEvent('clarion:artifact-pinned'))` on success; AnalystV3 listens and bumps `sidebarToken`, which re-fetches the canvas.

#### Real bugs found and fixed during the walkthrough
1. **`/projects/{id}/knowledge-panel` 500 → all-disconnected sidebar** — `apply_org_filter()` was called on a query that already had `.limit()` applied. SQLAlchemy rejects `.filter()` after pagination. Fix: filter before order_by + limit.
2. **`POST /projects/{id}/artifacts` 400 when pinning a takeaways block** — `VALID_ARTIFACT_TYPES` only allowed the original 6 types. Added `takeaways`, `comparison_summary`, `trend_summary`, `methodology_callout`.
3. **`POST /projects/{id}/artifacts/{id}/refresh` 500** — `meta_creative_fetcher` had the same filter-after-limit bug AND the live `meta_ads_videos` table uses different column names than the ORM expected (`duration_seconds` not `length_seconds`, `thumbnail_s3_path` not `s3_thumbnail_path`, `s3_path` not `s3_video_path`). Schema is owned by the Meta Pipeline codebase per CLAUDE.md, so we remapped via `Column("real_name", Type)` to keep Python attribute names stable without migrating from this repo.
4. **`GET /conversations/?limit=200` 422** — backend cap was 100, raised to 500.
5. **Refresh endpoint 409 on takeaways pins** — verdicts can't be regenerated without replaying the conversation turn. Backend returns a clear error; frontend hides the refresh button for `takeaways` and conversational-frame artifact types.
6. **Duplicate folder on project create** — race between optimistic `setProjects([...prev, created])` and the `useEffect [activeProjectId]` refetch + StrictMode dev-mode double-mount. Fix: `creatingRef` re-entrancy guard + dedupe by id in the optimistic add.
7. **BEN 403 console spam** — analyst page mounts a global BEN widget that fires `/ben/eligibility/checks` on every navigation. For users without BEN access this 403s. Fix: `BENWidgetGlobal` self-probes once per session, caches the result in `sessionStorage`, stays unmounted on `denied`.
8. **Pin doesn't show until full page reload** — `PinButton.onPinned?.()` was never wired upstream. Fix via custom DOM event (see above).

#### Phase test results

- **Phase 2 (intent-aware hero)** — ✅ Verified for both comparison and trend intents. Merged-slab UX is what shipped.
- **Phase 4 (thread memory recall, knowledge panel, pin, project context)** — ✅ All four sub-features verified working.
  - Asked "remind me what we said about CPL" — analyst surfaced prior verdicts without re-fetching.
  - Saved a 5-rule project context (Meta CPL bands, fatigue threshold, video vs image weighting, admits-first framework, 7-day pause discipline) — subsequent prompt cited 5/5 rules by name in its response.
- **Phase 5 (click-to-drill, compare-to, recurring-topic deep-link)** — ⬜ Did not get to before commit. Tomorrow-you starts here.
- **Phase 3 (full-text search)** — ⬜ Skipped this session.

Day 2 ended with a green typecheck, green strict build, and one clean commit (`7b0bedc9`) on the branch.

---

## Table of Contents

1. [Context recap](#1-context-recap)
2. [Phase testing plan and where we are](#2-phase-testing-plan-and-where-we-are)
3. [Conflict resolution (merge of main)](#3-conflict-resolution-merge-of-main)
4. [Phase 1 testing — what we found, why we pivoted](#4-phase-1-testing--what-we-found-why-we-pivoted)
5. [UX overhaul — design decisions](#5-ux-overhaul--design-decisions)
6. [Architecture: backend payload, frontend reveal](#6-architecture-backend-payload-frontend-reveal)
7. [Migration chain repair](#7-migration-chain-repair)
8. [The silent stream-failure bug](#8-the-silent-stream-failure-bug)
9. [Inventory of changes](#9-inventory-of-changes)
10. [Known issues and follow-ups](#10-known-issues-and-follow-ups)
11. [Where to resume tomorrow](#11-where-to-resume-tomorrow)

---

## 1. Context recap

**The branch.** `feature/analyst-polish-integration` is a 59-commit feature branch covering Phases 1–10 of the Analyst V3 polish epic:

- **Phase 1** — Trust & feedback (KPI baselines, methodology callouts, live "thinking" chip, time-window + confidence chips)
- **Phase 2** — Response structure overhaul (inverted-pyramid block ordering, intent-aware hero)
- **Phase 3** — Thread management & findability (full-text search on messages)
- **Phase 4** — Thread memory (Track A: per-message embeddings/summary) + project memory (Track B: pinned recall) + knowledge panel
- **Phase 5** — Click-to-drill, numeric instrumentation, compare-to popover, follow-up chips, recurring-topic deep-links
- **Phase 6** — Proactive anomaly surface, sensitivity tuning UI, Pulse/Brief CTAs, chart-level "Ask Clarion"
- **Phase 7** — Workflow multipliers (templates, schedules, recent runs, inline notes, "what changed" CTAs)
- **Phase 8/10** — Annotations UI, share, right-rail collapse, chart colors

When the session started we had just merged `main` into the branch and resolved seven conflicts. The first task was supposed to be a manual UI walkthrough of every phase.

**The user goal that drove the session pivot:** *"the analyst is very good at spitting out data without really answering the user's question with words the user can understand … it just spits out too much data and information for a question. Let the user decide if they want more info."* (ClickUp `86e16bjjh`)

The pivot was the right call. Instead of a phase-by-phase smoke test, we treated this as the real surface improvement the ClickUp ticket is asking for.

---

## 2. Phase testing plan and where we are

Phase-by-phase smoke-test checklist. **Only Phase 1 was exercised**; the rest are pending.

| Phase | Feature | Status | Notes |
|---|---|---|---|
| **1** | Live thinking strip / tool chips | ✅ Verified | Now humanized: "Pulling your Google Ads data" etc. |
| **1** | Time-window chip under user message | ✅ Verified | Shows "Showing 2026-05-01 → 2026-05-11" pill. |
| **1** | Confidence chip on Headline / KPI items | ❌ Removed (2026-05-12) | Read "medium" on nearly every response and didn't drive decisions. Ripped out of both `HeadlineBlockView` and `KpiBlockView`. |
| **1** | Methodology callouts | ✅ Verified | Now rendered inside a `<CollapsibleBlock>` ("Methodology note ▸"). |
| **2** | Inverted-pyramid block ordering | ✅ Verified (2026-05-12) | `blockOrdering.ts` reworked — hero blocks moved into slot 0 then merged into the takeaways slab. |
| **2** | Intent-aware hero (comparison_summary / trend_summary) | ✅ Verified (2026-05-12) | Both renderered as nested visual lede inside the takeaways slab; comparison + trend test prompts both produced correct hero. |
| **3** | Thread management & findability (full-text search) | ⬜ Untested | Migration applied; nothing exercised. |
| **4** | Thread memory recall | ✅ Verified (2026-05-12) | Asked "remind me what we said about CPL" — the analyst surfaced the prior turn's verdicts + numbers without re-fetching. |
| **4** | Project memory + knowledge panel | ✅ Verified (2026-05-12) | Knowledge canvas right rail loads after backend 500 fix; pinned artifacts surface, data source health pulls real connection state. |
| **4** | Pin toast → Knowledge canvas | ✅ Verified (2026-05-12) | Pin success now broadcasts `clarion:artifact-pinned` event → AnalystV3 bumps `sidebarToken` → canvas re-fetches and the new pin shows immediately (no manual reload required). |
| **4** | Project context (Knowledge canvas → Edit context) | ✅ Verified (2026-05-12) | Saved a Meta Ads-specific context (CPL bands, fatigue threshold, video vs image weighting, admits-first framework). Subsequent prompt cited 5/5 rules by name. |
| **5** | Click-to-drill (DrillableValue) | ⬜ Untested | Will pick up next session. |
| **5** | Compare-to popover on KPI items | ⬜ Untested | |
| **5** | Follow-up chips (backend-emitted) | ✅ Verified | They render after the outro line. |
| **5** | Recurring-topic deep-link UI | ⬜ Untested | |
| **6** | Anomaly inbox in ProjectSidebar | ⬜ Untested | Phase 6 worker runs as celery beat; need to verify it actually fires. |
| **6** | Sensitivity tuning UI (Settings → Notifications) | ✅ Wired | New Notifications tab added back; backend migration applied. Not exercised end-to-end. |
| **6** | Pulse / BriefModal "Ask Clarion" CTAs | ⬜ Untested | |
| **6** | Chart-level "Ask Clarion" overlay (`ChartHoverActions`) | 🟡 Partial | Preserved during conflict resolution but not exercised. |
| **7** | Templates UI (list, detail, run-detail) | ⬜ Untested | `templates`, `template_runs`, `template_schedules` tables now exist. |
| **7** | Schedules UI + Recent runs sidebar | ⬜ Untested | |
| **7** | "What changed" CTAs | ⬜ Untested | |
| **7** | Inline notes (message_notes) | ⬜ Untested | `message_notes` table now exists. |
| **8** | Chart annotations UI | ⬜ Untested | `chart_annotations` table now exists. |
| **10** | Share modal + share link | ⬜ Untested | `analysis_share_links` table now exists. |
| **10** | Right-rail collapse | ⬜ Untested | |
| **10** | Chart colors / theme palette | 🟡 Visible | Inherited from main's recharts theme work. |
| **—** | Pinned artifact modal viewer | ✅ New (2026-05-12) | Click a pin's title → opens a full-width modal showing the block via BlockDispatcher. Refresh + close in the header, "Open in source thread" in the footer. |
| **—** | "Open in source thread" deep-link | ✅ New (2026-05-12) | `?conversation=N&message=N` URL params now handled by a dedicated effect in AnalystV3 so the deep-link works on every click (not just initial mount). |

### Suggested testing approach for tomorrow

1. **Phase 2** — Ask comparison queries ("compare Google vs Meta CPL") and trend queries ("show me daily Google Ads performance for the last 30 days"). Verify `ComparisonSummaryBlock` and `TrendSummaryBlock` render as the hero pill (replacing HeadlineBlock).
2. **Phase 3** — Use the conversation search bar in the sidebar; verify hits across older messages.
3. **Phase 4** — Pin a block (click the pin icon on any KPI/Headline block). Verify a toast appears. Then ask the analyst a follow-up question and check that the recall_project_thread tool surfaces in the tool chips.
4. **Phase 5** — Click a numeric value in any KPI tile or chart. Verify a drill-grounded follow-up turn fires. Try the "Compare to last period" chip on a KPI item.
5. **Phase 6** — Settings → Notifications. Verify the master switch, sensitivity radio, and minimum-confidence slider all save (check the backend `user_preferences` row).
6. **Phase 7** — Click "Save as template" on a finished assistant message. Verify the template appears in `/analyst/templates`. Trigger a one-off run.
7. **Phase 8/10** — Open a chart, add an annotation. Use the share modal on a message.

---

## 3. Conflict resolution (merge of main)

The merge was already partially done when the session started. Seven files had conflicts:

| File | Resolution |
|---|---|
| `CLAUDE.md` | Kept both — branch's Multi-Phase Epic Workflow + main's graphify section. |
| `App.tsx` | Took main's lazy-loading; added `TemplatesPage`/`TemplateDetail`/`TemplateRunDetail` as `lazy()` imports. |
| `Settings.tsx` | Took main's "settings convergence" wholesale (Preferences / Email / Alerts tabs dropped). |
| `SFLeadsTab.tsx` | Kept main's `StageCards` redesign + branch's `ChartHoverActions` wrapper. |
| `SFOppsTab.tsx` | Same pattern as SFLeadsTab. |
| `analyst_tools.py` | Additive — kept both `org_timezone` (main) and `conversation_id` (branch) kwargs. |
| `analyst_api.py` | Same additive pattern at the call site. |

**Caveat we addressed later:** main's `Settings.tsx` rewrite deleted the entire Preferences tab where the Phase 6 anomaly-notifications UI lived. We added it back as a brand-new **Notifications** tab (covered below).

The frontend typecheck passed cleanly after the merge resolution.

---

## 4. Phase 1 testing — what we found, why we pivoted

We brought up the local stack (docker-compose was already running; backend rebuilt with the merged code; switched the frontend to Vite dev on `:5174` for hot reload). Then asked the analyst: **"How are Google Ads performing this month?"**

### What worked
- Intent classification + tool execution
- Tool chips ("✓ Google Ads", "✓ emit takeaways")
- Time-window pill, confidence pill (always said "MEDIUM" — bug)
- `CLARION'S READ` headline pill (floating, top of page)
- Key Takeaways slab with 5 bullets
- KPI tiles (Total Spend / Clicks / Conversions / CTR / CPA / ROAS)
- Top Campaigns table, Top Keywords table, Data sources card, Methodology callout
- Follow-up chips

### What was broken

**1. Confidence was hardcoded `"medium"`.** In `app/llm/block_adapters.py:1434` (pre-fix). The `confidence_reasoning` string was dynamic, but the `confidence` level itself was a literal. Every response said MEDIUM regardless of data quality.

**2. Streaming order was out-of-order.** The KPI block rendered first, then takeaways slotted in above it, then the floating CLARION'S READ pill appeared last. Visual back-fill.

**3. The chat panel auto-scrolled aggressively.** Every SSE event yanked the page down, even if you were trying to read what just appeared.

**4. Markdown tables in the prose body were unstyled.** Plain black monospace-looking text. The `.cla-msg-prose` CSS only styled `p`/`ul`/`li`/`code`/`strong`/`a` — no rules for `table`, `th`, `td`, `h1-h6`, `hr`.

**5. Severe data duplication.** Claude wrote a full Campaign Overview / Keyword Highlights / Underperformers / Key Flags markdown report in prose, AND the structured block system *also* emitted a KPI tile row + Top Campaigns table + Top Keywords table from the same tool output. **The same data appeared twice in two formats.** User couldn't tell which was authoritative.

### The pivot

The user said something that reframed the whole session:

> "the analyst is very good at spitting out data without really answering the users question with words the user can understand … this is why we created clickup ticket 86e16bjjh."

I pushed back on the framing. The takeaways block was *already* the verbal answer — 5 tight bullets with a verdict. The real problem wasn't lack of words; it was that the verdict was **buried under six tables**. And the prose section duplicated the structured blocks because Claude was instructed to "always use markdown tables when comparing campaigns" — but the structured blocks were now doing that job automatically.

We agreed on a four-pillar fix:
1. **Stop duplicating data** — tell Claude in the system prompt that structured blocks will render automatically; its prose should be interpretation, not tabulation.
2. **Keep takeaways as the lead** — verdict first.
3. **Collapse supporting evidence by default** — Top Keywords, Underperformers, Methodology, Data Summary hidden behind `▸ Show 10 keywords` disclosure pills.
4. **Don't take power tools away** — the data stays accessible, just one click further.

This direction kept evolving across the session (see §5 for the final shape).

---

## 5. UX overhaul — design decisions

The final shape, as it stands now:

```
┌────────────────────────────────────────────────────────────┐
│  Clarion  11:50 PM                                          │
│  [Italic] Let me pull your Google Ads numbers for this month. │ ← intent line
│  ✓ Google Ads data   ✓ Key takeaways   ⟳ Synthesizing your read…│ ← tool pills
│                                                             │
│  ─── after backend completes, deliberate reveal begins: ───│
│                                                             │
│  Here's what I got from your Google Ads.                    │ ← opener
│                                                             │
│  ┌─ CLARION'S READ ─────────────────────┐                  │ ← takeaways
│  │ WH-12 Step running strong on CTR…    │                  │
│  │ • bullet 1                            │                  │
│  │ • bullet 2                            │                  │
│  └──────────────────────────────────────┘                  │
│                                                             │
│  The numbers behind that read:                              │ ← bridge
│                                                             │
│  ┌─ Total ─┬─ Clicks ─┬─ Conv ─┬─ CTR ─┬─ CPA ─┐           │ ← KPI tiles
│  │ $37,669 │  8,520   │  708   │ 8.11% │ $53.19│           │
│  └─────────┴──────────┴────────┴───────┴───────┘           │
│                                                             │
│  ▸ Top Google campaigns • 1 rows                            │ ← collapsed
│  ▸ Top keywords • 208 rows                                  │ ← collapsed
│  ▸ Data sources & freshness                                 │ ← collapsed
│  ▸ Methodology note                                         │ ← collapsed
│                                                             │
│  [Prose interpretation — 2-4 short paragraphs]              │ ← narration
│                                                             │
│  Want to drill into the underperforming keywords?           │ ← outro
│  [Why are inactive campaigns dark?] [Pause aa meeting…]     │ ← chips
└────────────────────────────────────────────────────────────┘
```

### Key design decisions and tradeoffs

**Intent line, backend-classified.** Generated by a `claude-haiku-4-5-20251001` call before any tool execution. Takes ~200ms but gives a platform-accurate sentence. Heuristic fallback if the LLM call fails. We considered (a) frontend-heuristic only, (b) backend rule-based, (c) backend LLM — chose LLM because the user explicitly accepted the 200ms cost for accuracy. Implementation: [`app/llm/intent_line.py`](../app/llm/intent_line.py).

**Conversational frame as structured blocks, not prose.** Three new `BlockType` values (`conversational_opener`, `conversational_bridge`, `conversational_outro`) so:
- Tone is bounded (caps at 15/12/12 words, hard-trimmed in the adapter).
- Sort priority is deterministic.
- Claude can vary the wording per response inside the `<conversational_frame>` JSON tag.
- We never end up with Claude writing "Certainly! Here's a comprehensive analysis of…" preambles again.

**Outro framing.** Decided early it must end in `?` and reference something specific from the answer. The backend forces `?` defensively if Claude forgets it.

**Aggressive collapse, not just "more conversational."** This was the most important call. The natural temptation reading the ClickUp ticket is "make Clarion less data-heavy." Wrong knob — power users would lose tools. Right knob: **same data, ranked**. Headline-first, takeaways second, structured supporting blocks third with disclosures, prose fourth.

**Floating CLARION'S READ pill (top of page) kept as-is.** The user asked about it; we decided it serves a real role (sticky verdict while scrolling long responses). The `HeadlineBlock` lives in the floating slot only; it's filtered out of the in-bubble parts by `extractPartsExcludingHero`.

**No typewriter on conversational lines.** First implementation typed them out char-by-char. User found it unnecessary; removed. Block-level stagger (fade-in + paced reveal) carries the entrance.

**Deliberate-reveal pace.**
- Opener / bridge / outro → 700ms pause after
- Takeaways → 500ms after
- Other blocks → 280ms between
- Streamed prose text chunks → 15ms between (typewriter feel without sluggishness)

Tuned in `startDeliberateReveal` in `AnalystV3.tsx`.

### Decisions we considered and rejected

- **Stream the response one block at a time with `asyncio.sleep` on the backend.** Built it, tested it, threw it away. The sleeps held the upstream Claude iterator paused, so when text actually started streaming it dumped in big chunks. Worse, React batched multiple SSE events into single renders so the staggering vanished anyway. Replaced with "ship the full payload as one `response_complete` event, frontend animates."
- **Frontend keyword heuristic for intent line.** Cheaper but generic ~20% of the time. User chose LLM accuracy.
- **Drop the floating HeadlineBlock pill entirely.** Considered hoisting the takeaways instead. User chose to keep HeadlineBlock pill as-is for scroll context.
- **Fully free Claude voice on conversational lines.** Rejected — Claude trained on chat-helpfulness drifts toward multi-paragraph preambles. Hard caps + tightly-scoped prompt examples keep the voice on track.
- **Aggressive scroll-jump fix.** We did fix it (`stuckToBottom` state with `↓ New content` pill) early in the session, but it's superseded by the deliberate-reveal model where blocks land in a predictable order at a controlled cadence.

---

## 6. Architecture: backend payload, frontend reveal

### Backend (SSE event sequence)

Single endpoint `POST /analyst/chat/stream` still emits SSE, but the contract changed:

```
intent_line       — first event, ~200ms after request received
tool_call/...     — Claude requests tools; humanized labels on frontend
data_summary      — header event with platforms_queried / date_ranges / etc.
time_window       — once any tool resolves a date range
block_start/payload/end × N — every block in priority order
  (opener → headline → takeaways → bridge → KPI → chart → tables → data_summary → methodology → outro → follow_up_chips)
content × M       — prose interpretation text chunks
response_complete — NEW. Tells frontend "all payloads emitted; begin reveal"
done              — final marker; releases isStreaming
```

Key implementation files:

- [`app/routes/analyst_api.py`](../app/routes/analyst_api.py) — `event_stream()` is now an `async def` generator. Buffers ALL block emission until the LLM begins streaming text (so the conversational_frame tag in Claude's response is already in `accumulated_text` when we parse it). `_release_buffered_blocks()` then drains everything in priority order in a single batch (no sleeps; frontend handles pacing).
- [`app/llm/block_adapters.py`](../app/llm/block_adapters.py) — Added `build_conversational_opener/bridge/outro`, `parse_conversational_frame`, `_classify_confidence_level`, `_opener_topic_label`. The conversational builders accept an optional `custom_body` so Claude's own wording (parsed from `<conversational_frame>` tag) overrides the deterministic template.
- [`app/llm/block_schemas.py`](../app/llm/block_schemas.py) — Three new pydantic models for the conversational blocks; added to the `Block` union.
- [`app/llm/intent_line.py`](../app/llm/intent_line.py) — New file. Single async function `generate_intent_line(message)`. Haiku call with a tight system prompt. Heuristic fallback on any failure.
- [`app/llm/prompts.py`](../app/llm/prompts.py) — Major rewrite of the FORMATTING RULES section in `CLARION_PERSONA_PREAMBLE`. Tells Claude: structured blocks render automatically; do NOT re-tabulate; write only interpretation; in ~95% of responses write zero markdown tables. Added a `## CONVERSATIONAL FRAME` section that documents the `<conversational_frame>` tag with examples and counter-examples.

### Frontend (deliberate reveal)

The frontend buffers all block + text payloads in a per-message `revealQueue` during the stream, then animates them into the visible `parts` array after `response_complete` fires.

Key implementation files:

- [`Front_End_UI/.../analyst/AnalystV3.tsx`](../Front_End_UI/clearpath-ui/src/pages/analyst/AnalystV3.tsx) — Added `setAssistantIntentLine`, `startDeliberateReveal`. `appendAssistantText` and `appendAssistantBlock` now push into `revealQueue` rather than `parts` when the queue is initialized. Critical bug fix on line ~305: the `useEffect` that reloads the conversation from DB now skips while `isStreaming` is true (see §8).
- [`Front_End_UI/.../analyst/MessageBubble.tsx`](../Front_End_UI/clearpath-ui/src/pages/analyst/MessageBubble.tsx) — Added `intentLine` and `revealQueue` to `AnalystMessage`. New `<p className="cla-intent-line">` rendered under the header. Added `collapsibleSpec()` that decides which block types wrap in `<CollapsibleBlock>` (table, recommendations, data_summary, methodology_callout).
- [`Front_End_UI/.../analyst/blocks/CollapsibleBlock.tsx`](../Front_End_UI/clearpath-ui/src/pages/analyst/blocks/CollapsibleBlock.tsx) — New disclosure wrapper. Closed by default, chevron rotates, label shows row count when applicable.
- [`Front_End_UI/.../analyst/blocks/ConversationalBlockView.tsx`](../Front_End_UI/clearpath-ui/src/pages/analyst/blocks/ConversationalBlockView.tsx) — Three trivial view components for the new block types. No typewriter (removed per user request); just renders `block.body`.
- [`Front_End_UI/.../analyst/blocks/BlockDispatcher.tsx`](../Front_End_UI/clearpath-ui/src/pages/analyst/blocks/BlockDispatcher.tsx) — Added three new cases for the conversational types.
- [`Front_End_UI/.../analyst/ChatStream.tsx`](../Front_End_UI/clearpath-ui/src/pages/analyst/ChatStream.tsx) — Fixed the empty-bubble guard (was returning `null` when only intentLine/tool-pills had content). Added `stuckToBottom` smart auto-scroll + jump-to-latest pill (earlier session work).
- [`Front_End_UI/.../analyst/ToolsProgressChip.tsx`](../Front_End_UI/clearpath-ui/src/pages/analyst/ToolsProgressChip.tsx) — Two-table lookup (active vs done) for human labels. "Synthesizing your read…" replaces the legacy "Analyzing…".
- [`Front_End_UI/.../analyst/blockOrdering.ts`](../Front_End_UI/clearpath-ui/src/pages/analyst/blockOrdering.ts) — Sort priorities rewritten for the new slot order.
- [`Front_End_UI/.../services/analystApi.ts`](../Front_End_UI/clearpath-ui/src/services/analystApi.ts) — New `onIntentLine` and `onResponseComplete` callbacks; new switch cases for the SSE events.
- [`Front_End_UI/.../types/analystBlocks.ts`](../Front_End_UI/clearpath-ui/src/types/analystBlocks.ts) — Three new block-type literals + interfaces; added to the `AnalystBlock` union.
- [`Front_End_UI/.../styles/analyst-v3.css`](../Front_End_UI/clearpath-ui/src/styles/analyst-v3.css) — New rules: `.cla-intent-line`, `.cla-conversational-*`, `.cla-collapsible-*`, `.cla-headline-placeholder` skeleton, markdown table/heading styling under `.cla-msg-prose`, `.cla-jump-to-latest` pill.

### Settings page — Notifications tab

Main's "settings convergence" wiped the Preferences tab where the Phase 6 anomaly UI lived. The Phase 6 backend (the `usePreferences` hook + the three columns `anomaly_notifications_enabled`, `anomaly_sensitivity`, `anomaly_min_confidence` on `user_preferences`) still exists — only the UI was orphaned.

Added a brand-new **Notifications** tab to Settings between Account and Token Usage. Visible to everyone (per-user prefs, not admin-gated). Contains:
- Master toggle: "Get anomaly notifications"
- Sensitivity radio: Low / Medium / High (auto-disabled when master is off)
- Min-confidence slider 0.4–0.9 in a dashed "Advanced" treatment

**⚠ Heads up:** Today's session also has a parallel Settings redesign in progress (the `MM Front_End_UI/clearpath-ui/src/pages/Settings.tsx` and the new `Front_End_UI/clearpath-ui/src/pages/settings/` directory). My Notifications tab edits to `Settings.tsx` may have been superseded by the redesign. Check `git diff Settings.tsx` to see; if the new shell doesn't include a Notifications page, port the anomaly UI into the new pages folder.

---

## 7. Migration chain repair

### What was broken

When `feature/analyst-polish-integration` merged main, two parallel migration chains had grown off `156_add_crm_import_jobs` with **eight pairs of duplicate file numbers (157–164)**:

```
Phase chain (orphaned after merge):
  156 → 157_add_message_search_index → 158_phase1 → 159_phase4_a → 160_phase4_b
      → 161_phase6 → 163_phase7 → 164_phase8_10

Main chain (current head):
  156 → 157_pdl_ctm_status → 158_add_crm_opportunities → 159_add_import_mapping
      → 160_meta_form (mergepoint joining 157_pdl_ctm_status + 159_add_import_mapping)
      → 161_crm_vob → … → 174_vob_record_ben_check_link
```

The phase chain's `down_revision` pointers referenced revision IDs that lived in a chain disconnected from the current DB head. Alembic couldn't reach the phase migrations from `174_vob_record_ben_check_link`. The local DB was therefore missing every Phase 1/3/4/6/7/8/10 table and column. This is what caused the early stream-silent-failure: the analyst's first call into Phase 7's `template_runs` table 500'd, and the Phase 6 `user_preferences.anomaly_sensitivity` column lookup 500'd, etc.

### What we did

1. **Re-pointed** `157_add_message_search_index.down_revision` from `'156_add_crm_import_jobs'` to `'174_vob_record_ben_check_link'`. That linearized the two branches into one chain (main chain runs first, then phase chain on top).
2. **Renamed** the phase migration files from 157–164 to 175–181 so the filenames reflect the actual chain order:
   - `157_add_message_search_index.py` → `175_add_message_search_index.py`
   - `158_phase1_message_trust_metadata.py` → `176_phase1_message_trust_metadata.py`
   - `159_phase4_track_a_thread_memory.py` → `177_phase4_track_a_thread_memory.py`
   - `160_phase4_track_b_project_memory.py` → `178_phase4_track_b_project_memory.py`
   - `161_phase6_anomaly_detection.py` → `179_phase6_anomaly_detection.py`
   - `163_phase7_workflow_multipliers.py` → `180_phase7_workflow_multipliers.py`
   - `164_phase8_10_annotations_share.py` → `181_phase8_10_annotations_share.py`
3. **Critical:** the `revision = '...'` strings *inside* the files were NOT changed (alembic identifies migrations by the revision string, not the filename). So the DB's `alembic_version` row stays consistent and other `down_revision` links remain valid.
4. **`docker cp`**'d 11 missing migration files into the running backend container (the container image was pre-merge so it had no migrations past 169).
5. **Ran `alembic upgrade head`** in the container. All 7 phase migrations applied cleanly. DB moved from `174_vob_record_ben_check_link` → `164_phase8_10_annotations_share` (the phase chain head).
6. **Verified** the expected tables/columns exist: `templates`, `template_runs`, `template_schedules`, `message_notes`, `project_memory`, `chart_annotations`, `analysis_share_links`, `messages.search_vector`, `messages.embedding`, `messages.summary`, `messages.summary_generated_at`, `messages.time_window`, `messages.methodology_callouts`, `messages.confidence_reasoning`, `user_preferences.anomaly_*`.

### ⚠️ Follow-up needed

- **The `docker cp` is ephemeral.** If you recreate the container (`docker-compose down/up`, image rebuild), the phase migration files vanish from the container even though they live in the repo. Two options:
  - Rebuild the backend image so the merged code is baked in (`docker-compose build clearpath-backend`).
  - Add `./alembic:/app/alembic` to the bind mounts in `docker-compose.yml`. Cleaner long-term.
- **CPTS Backend shares this DB.** Alembic migrations are reset-safe (every migration was written idempotent — `ADD COLUMN IF NOT EXISTS`, `CREATE TABLE IF NOT EXISTS`). If CPTS replays its own chain on top, no conflict because our revisions are linear off `174_vob_record_ben_check_link`. Verify CPTS doesn't introduce another `175_...` somewhere before you push to staging.

---

## 8. The silent stream-failure bug

The most subtle bug of the session. Two iterations of the deliberate-reveal feature both ended with the same symptom: **the analyst's bubble vanished mid-stream and never came back**. Stream completed cleanly on the backend (logs showed full SSE events emitted), and the frontend `analystApi.ts` parser also received every event. But nothing rendered.

### Diagnosis

Console-instrumented the SSE parser and the reveal animator. The animator's first tick printed:

```
[analyst] tick {found: false, queueLen: undefined, partsLen: undefined}
```

`cur.find(x => x.id === assistantId)` returned undefined. The assistant message had been **replaced** between when it was created and when the animator ran.

### Root cause

`AnalystV3.tsx` has a `useEffect` that watches `activeConversationId`. When the ID changes, the effect fetches the conversation from the DB via `conversationApi.getConversation(id)` and replaces the entire `messages` state with restored copies. Each restored message gets a fresh frontend id via `newMessageId('msg')`.

`handleSend` creates a brand-new conversation mid-stream:
```ts
const created = await conversationApi.createConversation({...})
setActiveConversationId(created.id)  // ← THIS TRIGGERS THE EFFECT
```

So the sequence was:
1. User sends question → assistant message created with id `asst-1778475787624-rxp46j`, `revealQueue: []`.
2. Conversation created on backend → `setActiveConversationId(...)` fires.
3. Effect runs → fetches conversation → replaces messages with DB-restored copies that have new `msg-...` ids.
4. SSE callbacks fire → push blocks into queue of `asst-...` (still in state via the setMessages closure path? actually no — the messages array no longer contains `asst-...` because step 3 replaced it; the setMessages updater preserves nothing).
5. `response_complete` arrives → `startDeliberateReveal('asst-1778475787624-rxp46j')` runs.
6. Animator can't find `asst-...` in the array → no-op forever.

The bug was latent before the deliberate-reveal feature. Pre-reveal, blocks went straight into `parts`; the DB reload would then write the same blocks back (via `data_summary.parts`) into the restored message. With the reveal queue, the queue lives only in the live message and gets orphaned when that message is replaced.

### Fix

Skip the DB reload while a stream is in flight:

```ts
useEffect(() => {
  if (activeConversationId == null) { ... return }
  if (isStreaming) return    // ← THE FIX
  ...fetch and replace messages...
}, [activeConversationId])
```

Deliberate choice: do NOT add `isStreaming` to the dep array. We want the effect to fire only on `activeConversationId` transitions, not on `isStreaming` flipping back to false (which would replace the message *after* the reveal animation started). The title is set inline in `handleSend`, the messages are set inline too, so skipping the reload during the first stream is safe.

Location: [`AnalystV3.tsx:295-359`](../Front_End_UI/clearpath-ui/src/pages/analyst/AnalystV3.tsx#L295) — see the comment block explaining the rationale.

---

## 9. Inventory of changes

### Files added
- `app/llm/intent_line.py` — Haiku-driven intent classifier.
- `Front_End_UI/clearpath-ui/src/pages/analyst/blocks/CollapsibleBlock.tsx` — Disclosure wrapper.
- `Front_End_UI/clearpath-ui/src/pages/analyst/blocks/ConversationalBlockView.tsx` — Three opener/bridge/outro views.
- `docs/SESSION_NOTES_2026-05-11_analyst_v3.md` — This file.

### Files modified (session-owned)

**Backend:**
- `app/llm/block_schemas.py` — Three new block types in the `BlockType` literal and `Block` union.
- `app/llm/block_adapters.py` — New builders for the three conversational blocks, `parse_conversational_frame`, `_classify_confidence_level`, `_opener_topic_label`. `HeadlineBlock` now uses the dynamic confidence level.
- `app/llm/prompts.py` — Rewrote FORMATTING RULES in `CLARION_PERSONA_PREAMBLE`. Added `## CONVERSATIONAL FRAME` section. Replaced "ALWAYS use markdown tables" rule with "prose over tables; structured blocks render automatically below your text."
- `app/routes/analyst_api.py` — `intent_line` SSE event emitted as first event. `_release_buffered_blocks` rewritten as async generator (no sleeps now). `response_complete` SSE event emitted at end. Two new imports from `block_adapters`.

**Frontend (analyst):**
- `pages/analyst/AnalystV3.tsx` — `setAssistantIntentLine`, `startDeliberateReveal`, `revealQueue: []` initialization on every assistantMsg creation, the mid-stream reload guard.
- `pages/analyst/MessageBubble.tsx` — Render `intentLine`, `collapsibleSpec()` wrapping logic, `AnalystMessage` interface additions.
- `pages/analyst/ChatStream.tsx` — Empty-bubble guard fix, smart auto-scroll + jump-to-latest pill (earlier session work).
- `pages/analyst/ToolsProgressChip.tsx` — Two-table label lookup with humanized active/done copy.
- `pages/analyst/blockOrdering.ts` — Sort priorities rewritten.
- `pages/analyst/blocks/BlockDispatcher.tsx` — Three new switch cases.

**Frontend (shared):**
- `services/analystApi.ts` — Two new callback types (`onIntentLine`, `onResponseComplete`) and matching switch cases.
- `types/analystBlocks.ts` — Three new interfaces + literal additions.
- `styles/analyst-v3.css` — `.cla-intent-line`, `.cla-conversational-*`, `.cla-collapsible-*`, markdown-table styling inside `.cla-msg-prose`, `.cla-jump-to-latest`, `.cla-headline-placeholder` skeleton.

**Settings (Notifications tab — may be superseded by the redesign in progress):**
- `pages/Settings.tsx` — Added `notifications` to TabType + tab list + JSX block, plus `usePreferences` + Bell imports.

**Alembic chain repair:**
- Renamed `alembic/versions/{157,158,159,160,161,163,164}_phase*.py` → `{175-181}_*.py`.
- Re-pointed `175_add_message_search_index.down_revision` to `174_vob_record_ben_check_link`.

### Files modified by other work (NOT in this session's scope)
These showed up in `git status` but are from your parallel work. Leaving them out of this session's commit:

- `Front_End_UI/clearpath-ui/src/pages/Settings.tsx` (MM — index + worktree differ) — Settings redesign in progress.
- `Front_End_UI/clearpath-ui/src/pages/settings/` directory — New settings shell.
- `Front_End_UI/clearpath-ui/src/services/{authApi,saasApi}.ts` — Touched by something unrelated.
- `Front_End_UI/clearpath-ui/src/pages/saas/SaaSUnifiedSettings.tsx` (deleted).
- `Front_End_UI/clearpath-ui/src/styles/settings-redesign.css` (new).
- `app/core/saas_security.py`, `app/routes/{auth_api,saas_api,salesforce_mapping_api}.py`.
- `alembic/versions/182_backfill_internal_org_members.py` (new).
- `design_handoff_settings_redesign/` directory (new).

### Day 2 inventory of changes (committed as `7b0bedc9`)

**Files added:**
- `Front_End_UI/clearpath-ui/src/pages/analyst/KnowledgePanel/PinnedArtifactModal.tsx` — Full-width modal viewer for pinned artifacts. Renders the actual block via BlockDispatcher; refresh + close in header; "Open in source thread" link in footer.

**Files modified — frontend (analyst):**
- `pages/analyst/AnalystV3.tsx` — Added `useEffect([searchParams])` handler for `?conversation=N&message=N` deep-links from pinned artifacts (idempotent, separate from the one-shot `?q=` seed). Added `window.addEventListener('clarion:artifact-pinned')` listener that bumps `sidebarToken`.
- `pages/analyst/ChatStream.tsx` — Ripped out the floating hero pill entirely: removed `findHeroBlock`, `findHeroHeadline`, `extractPartsExcludingHero`, `deriveHeroVerdict`, the `IntersectionObserver`, hero refs/state, and all related JSX + imports. 112 lines removed, ~10 added.
- `pages/analyst/MessageBubble.tsx` — Merged hero + takeaways into a single render path. When both exist, renders `KeyTakeawaysBlockView` with the hero nested via the new `hero` prop. Filters hero block types out of the standard part iteration. ~155 lines updated.
- `pages/analyst/PinButton.tsx` — On pin success, dispatches `window.dispatchEvent(new CustomEvent('clarion:artifact-pinned'))` so any listener (currently AnalystV3) can refresh.
- `pages/analyst/KnowledgeCanvas.tsx` — Added `recentlyRefreshedId` state + 2s flash, `[refresh]` console diagnostics, passes `projectId`/`projectName` to `PinnedArtifactsSection` so the modal can dispatch the block correctly.
- `pages/analyst/KnowledgePanel/PinnedArtifactsSection.tsx` — Click title → opens `PinnedArtifactModal`. Refresh-success flash on the row (accent border + check badge for 2s). Refresh button hidden for verdict-style types (`takeaways`, conversational frame).
- `pages/analyst/ProjectSidebar/index.tsx` — `creatingRef` re-entrancy guard + id-based dedupe in `setProjects` to fix duplicate-project-on-create.
- `pages/analyst/blockOrdering.ts` — Slot priorities updated: hero blocks (headline / comparison / trend) now slot 0; previously they were intentionally pushed to slot 13 to keep them out of the bubble (since they lived in the floating pill). With the floating pill gone, they need to be FIRST inside each message.
- `pages/analyst/blocks/HeadlineBlockView.tsx` — Removed `ConfidenceChip` import and render.
- `pages/analyst/blocks/KeyTakeawaysBlockView.tsx` — Added optional `hero` prop. When provided, renders the hero via a `NestedHero` switch above the verdict, inside the same slab. Imports `HeadlineBlockView`, `ComparisonSummaryBlockView`, `TrendSummaryBlockView`.
- `pages/analyst/blocks/KpiBlockView.tsx` — Removed `ConfidenceChip` import and render.

**Files modified — frontend (shared):**
- `components/BENWidgetGlobal.tsx` — Self-probes `/ben/eligibility/checks` once per session; caches result in `sessionStorage.ben_access_v1`; stays unmounted on 403. Stops console spam for orgs without BEN access.
- `styles/analyst-v3.css` — Added: `.cla-takeaways-hero` (nested-hero reset inside the slab — strips outer card chrome, hides duplicate eyebrow + pin), `.cla-takeaways` extra top/bottom margin, `.cla-know-asset-bodybtn` (click target on pin titles), full `.cla-pin-modal-*` modal styles, `.cla-know-asset-flash` 2s success animation. Removed dead `.cla-hero-sticky`, `.cla-hero-compact*`, `.cla-verdict-line`, `.cla-takeaways-reasons` rules from the experiments that didn't ship.

**Files modified — backend:**
- `app/routes/projects_api.py` — (1) Knowledge-panel 500 fix: filter before `order_by + limit`. (2) Allow new artifact types in `VALID_ARTIFACT_TYPES`. (3) `refresh_artifact` returns 409 with a clear message for verdict-style pins (takeaways + conversational frame).
- `app/routes/analyst_api.py` — `_emit_headline_if_ready` skips synthesizing the deterministic HeadlineBlock when `classified_intent ∈ {comparison, trend}` (the takeaways block already carries the verdict for those intents).
- `app/routes/conversation_api.py` — Raised `limit` cap on `/conversations/` from 100 to 500 (was producing 422 from `NotesSearchDrawer`'s `limit=200` request).
- `app/llm/fetchers/meta_creative_fetcher.py` — Same filter-after-limit fix in `_fetch_creative_performance`. (Also revealed the `meta_ads_videos` ORM column-name drift; the model fix landed in commit `7642c549` via `Column("real_name", Type)` remapping.)

**Schema drift caveat:** `MetaAdsVideo` ORM model now uses `Column("real_name", Type)` to map Python attributes (`length_seconds`, `s3_thumbnail_path`, `s3_video_path`, `thumbnail_url`) to the actual DB column names (`duration_seconds`, `thumbnail_s3_path`, `s3_path`, `thumbnail_original_url`). The `meta_ads_videos` table is owned by the Meta Pipeline codebase per CLAUDE.md; we don't migrate it from this repo. If the Meta Pipeline ever drops these columns or adds new ones we care about, update the remap (don't drop the Python attribute names — too many readers).

---

## 10. Known issues and follow-ups

### Resolved on Day 2 (2026-05-12)
- ✅ ~~Container migration sync is ephemeral~~ — backend image rebuilt; phase migrations baked in. Local backend connects to prod RDS so no local migration apply needed anyway.
- ✅ ~~Settings.tsx conflict / Notifications port~~ — Settings redesign landed in commit `7642c549`; Notifications tab is now part of that redesign.
- ✅ ~~Knowledge-panel 500 (filter-after-limit)~~ — fixed in `projects_api.py:909-916`.
- ✅ ~~Pin doesn't show until full reload~~ — `clarion:artifact-pinned` custom event now bumps the canvas refresh token.
- ✅ ~~`extractPartsExcludingHero` only filters HeadlineBlock~~ — the entire floating-hero pattern is gone; replaced with the merged Clarion's Read slab.
- ✅ ~~Confidence chip always reads "medium"~~ — chip removed entirely.

### P1 — still open
- **`runtime warning: coroutine 'AsyncMessages.count_tokens' was never awaited`** — pre-existing warning from `conversation_budget.py:215`. Not blocking; worth a glance when someone touches that file.
- **Phase 7 templates end-to-end** — `/api/templates` and `/api/template-runs` endpoints work now (migration applied), but the sidebar templates list, schedules UI, and "Save as template" flow weren't exercised. Validate when picking up Phase 7 testing.
- **Phase 6 Notifications PATCH** — anomaly preferences read/write was not end-to-end tested; the migration adds the three columns; verify a PATCH actually persists when picking up Phase 6 testing.
- **One prod migration pending** — `165_backfill_internal_org_members` (file `182_backfill_internal_org_members.py`). Belongs to the Settings redesign; run it as part of shipping that work, not the analyst polish branch.

### P2 — backlog
- **Backend mini-classifier round-trip cost** — ~200ms per query for intent line. Heuristic fallback is in place (flip `ANALYST_INTENT_LINE_LLM=false`) if latency becomes a concern.
- **Phase 3 (conversation search) and Phase 5 (click-to-drill, compare-to, recurring-topic deep-link)** — untested. See resume plan §11 step 4.
- **Phases 6, 7, 8, 10** — most still untested. See checklist in §2.
- **Recharts `width(-1) height(-1)` warnings** — chart containers rendering with no size during initial mount. Dev-time noise; add `minHeight` on chart wrappers if it ever surfaces in prod.
- **Synthesis pill copy** — currently says "Synthesizing your read…". If users want it more specific ("Synthesizing your Google Ads read…"), the tool name is already available in `phases`.

**P2 — backlog:**
7. **Backend mini-classifier round-trip cost.** ~200ms per query for intent line. If we ever need to shave latency, the heuristic fallback is already in place — just flip `ANALYST_INTENT_LINE_LLM=false`.
8. **Phase test coverage.** Only Phase 1 was exercised; Phases 2–10 still need a walkthrough.
9. **`extractPartsExcludingHero` filter only handles `HeadlineBlock`.** `ComparisonSummaryBlock` and `TrendSummaryBlock` (the Phase 2 heros) might double-render once Phase 2 is exercised.

---

## 11. Where to resume tomorrow

In priority order:

### Step 1 — Sanity check the local env
```bash
# Confirm the stack is up
docker ps
# Confirm backend can reach the new tables
curl http://localhost:8000/health
# Confirm migrations are at head — backend connects directly to prod RDS
# in dev. Expected: 164_phase8_10_annotations_share (head). NOTE: filename
# numbering (175–181) and revision IDs (158–164) intentionally diverge —
# see §7 for the rename rationale.
docker exec clearpath-backend python -m alembic current
```

The Day 1 `docker cp` workaround is no longer needed — Day 2 confirmed the image was rebuilt and the alembic chain is consistent. **One pending migration on prod**: `165_backfill_internal_org_members` (file `182_backfill_internal_org_members.py`). Belongs to the Settings redesign and was deferred from this branch.

### Step 2 — Resolve the Settings redesign collision *(Day 1 follow-up — now resolved)*
The parallel Settings redesign landed in commit `7642c549` ("Epic 07 wrap-up"). The Notifications tab port is no longer pending; check `pages/settings/pages/` if you need to extend it.

### Step 3 — Smoke-test the merged Clarion's Read slab
Open `http://localhost:5173/analyst` (Vite dev — note: port changed back to 5173 in Day 2; sessionStorage check the BEN widget probe is in `ben_access_v1`). Ask:
- **Trend query:** "How has Meta CPL trended over the past four weeks?" → expect: opener → ONE Clarion's Read slab (with trend timeline inside + verdict + bullets) → bridge → KPI → collapsed sections → outro → chips.
- **Comparison query:** "Compare Google vs Meta CPL this month" → expect: ONE Clarion's Read slab with side-by-side cards inside + verdict + bullets.
- **KPI check:** "How are Google Ads performing this month?" → expect: ONE Clarion's Read slab with just verdict + bullets (no hero block embedded since intent is kpi_check).

If you see TWO `CLARION'S READ` pills in a single response, something regressed — check `MessageBubble.tsx` filter logic (`HERO_TYPES` set).

### Step 4 — Resume the phase test walkthrough at Phase 5
Phases 1, 2, and 4 are now ✅ verified (see §2). Phase 3 (full-text search) and Phase 5 (click-to-drill, compare-to, recurring-topic deep-link) remain. Suggested order:

1. **Phase 5 click-to-drill** — Ask "Show me Meta Ads performance for the last 30 days with top 5 campaigns broken out." Then click any numeric value (CPL, spend, conversions) in the KPI tiles or tables. Expect a grounded follow-up turn that knows what number you clicked and the date range it came from. The `DrillableValue` wrapper is what enables this.
2. **Phase 5 compare-to popover** — Look for a compare affordance on KPI items. Click → date-range picker → "last period" → expect a grounded follow-up that compares the same metric across two windows.
3. **Phase 5 recurring-topic deep-link** — Knowledge canvas → Recurring topics section. If empty, you've validated the empty-state UX. If topics exist, click body (seed composer) vs "Open new thread" (spawn fresh thread grounded in prior thread).
4. **Phase 3 conversation search** — Sidebar search bar in `messages` mode. Type a keyword from a prior thread. Click a hit → expect navigation to that conversation + scroll-flash on the matched message.

### Step 5 — Untested phases still to walk through
- Phase 6 (anomaly inbox, sensitivity tuning, Pulse/Brief CTAs, chart-level "Ask Clarion")
- Phase 7 (templates, schedules, "what changed" CTAs, inline notes)
- Phase 8 (chart annotations)
- Phase 10 (share modal, right-rail collapse, theme palette)

### Step 6 — Optional cleanups still pending from Day 1
- Strip residual `console.log` calls if any leaked through.
- Recharts `width(-1) height(-1)` warnings still firing on initial chart mounts; not blocking but worth a `minHeight` on the chart wrapper if it becomes visually disruptive.

### Step 7 — Push when ready
Branch is `2` commits ahead of origin (`7642c549` + `7b0bedc9`). Push when the phase walkthrough is far enough along that you're confident nothing else needs fixing in the same commit window.

---

## Glossary

- **Block** — a typed structured payload emitted by the backend alongside the prose text stream. Examples: `HeadlineBlock`, `KpiBlock`, `TableBlock`. New this session: `ConversationalOpenerBlock`, `ConversationalBridgeBlock`, `ConversationalOutroBlock`.
- **Reveal queue** — the per-message buffer `AnalystMessage.revealQueue` where blocks + text chunks accumulate during the SSE stream. The deliberate-reveal animator drains it into `AnalystMessage.parts` with paced timing after `response_complete` fires.
- **Conversational frame** — the three short narrative beats (opener / bridge / outro) that wrap the structured response. Backend-emitted as blocks; Claude writes the wording via the `<conversational_frame>` JSON tag.
- **Intent line** — the italic sentence under the assistant avatar shown before any tool calls start. Generated by a `claude-haiku-4-5-20251001` call.
- **Synthesis pill** — the third tool pill ("Synthesizing your read…") shown after all real tools complete and Claude is in its final-pass synthesis. Implemented as `ToolsProgressChip`'s `analyzing` state with new copy.
- **CollapsibleBlock** — disclosure wrapper. Default-closed. Wraps `TableBlock`, `RecommendationsBlock`, `DataSummaryBlock`, `MethodologyCalloutBlock`.
- **`<conversational_frame>` tag** — JSON tag Claude appends at the start of its text response, like `<follow_up_chips>`. Carries `{"opener": "...", "bridge": "...", "outro": "..."}`. Parsed + stripped by the backend before user-visible text is yielded.
- **Phase chain / Main chain** — the two parallel alembic migration chains that collided at the merge. Phase chain is now grafted onto main as files 175–181.
