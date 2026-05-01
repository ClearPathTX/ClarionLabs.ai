# Clarion Analyst — ClickUp Ticket Handoff

One ticket per phase from [clarion-analyst-roadmap.md](../clarion-analyst-roadmap.md). Place all tickets under the **AI Analyst** Epic in the **Launch** folder.

Each ticket body below is ready to paste into ClickUp. The dependency map at the end of this doc is the source of truth for the "Blocking" / "Waiting on" relationships you'll wire in the ClickUp UI after the tickets exist (CSV import doesn't carry dependencies).

---

## Dependency map (TL;DR)

```
Phase 0 — Credibility Restoration  ──────────────► (blocks everything below)
                  │
   ┌──────────────┼──────────────┐
   ▼              ▼              ▼
Phase 1        Phase 2        Phase 3        ◄── parallel after P0
(Trust)        (Response)     (Threads)
   │              │              │
   └──────┬───────┴──────────────┘
          ▼
       Phase 4 (Memory)                       ◄── biggest single unlock
          │
   ┌──────┴──────┐
   ▼             ▼
Phase 5       Phase 6                         ◄── parallel after P4
(Drill)       (Proactive)
   │             │
   └──────┬──────┘
          ▼
       Phase 7 (Workflow multipliers)
          │
          ▼
       Phase 8 (Hypothesis + annotations)


Phase 9 (Agency / multi-client)  ───────────► fully independent (only if agencies are in scope)
Phase 10 (Polish & smaller wins)  ──────────► fully independent (run anytime)
```

**Parallel groups (can all be in flight simultaneously):**
- **P1 + P2 + P3** after P0 lands
- **P5 + P6** after P4 lands
- **P9** at any time
- **P10** at any time

**Strict blockers:**
- P0 blocks every phase below
- P4 blocks P5, P6, P7
- P5 blocks P8
- The doc soft-suggests P1→P2→P3 sequencing for coherence, but the work surfaces are orthogonal (trust signals vs. response structure vs. thread sidebar) so they're parallelizable across separate developers

---

## Ticket — Phase 0: Credibility Restoration

**Reference:** [docs/ai-analyst/clarion-analyst-roadmap.md](../clarion-analyst-roadmap.md) — Phase 0 section

**Thesis:** Pick off the cheap fixes that make V3 feel half-built. None require new architecture; all of them are the difference between "this is unfinished" and "this is sound." Ship before Phase 1.

**Scope:**
- Per-message **copy + regenerate** buttons on every assistant message
- Wire the **Share** and **Pin-thread** buttons that currently render but do nothing
- **Error banner with retry** above the composer for stream failures (visually distinct from network/abort)
- **Contextual follow-up chips** — restore the post-response generator from legacy and surface 3–5 dynamic suggestions under the latest assistant message
- **Deep-link entry points** — honor `?q=...&context_brief_id=N&context_takeaway_id=N` in the V3 URL
- **Data summary renders all its fields** — complete the `DataSummaryBlock` rendering pass (matched campaigns, anomaly flags, freshness, source list)

**Dependencies:**
- **Blocks:** P1, P2, P3, P4, P5, P6, P7, P8 (everything below)
- **Waiting on:** Nothing

**Parallel with:** P9, P10 only

**Estimated effort:** ~1 dev-week

**Acceptance criteria:**
- All six items shipping behind feature-flag-on for internal testing
- Smoke test of every link from Pulse / SynthReport to V3 analyst lands with seeded question
- No header buttons that render-but-do-nothing remain

---

## Ticket — Phase 1: Trust & Feedback Foundations

**Reference:** [docs/ai-analyst/clarion-analyst-roadmap.md](../clarion-analyst-roadmap.md) — Phase 1 section

**Thesis:** Fix the things that erode user trust right now. None of this is glamorous; all of it is required before anything else matters.

**Scope:**
- **Domain KPI baselines per platform** *(LEAD ITEM — substrate everything else depends on)*:
  - Meta Ads: CPL, CTR, CPM, frequency, hook rate, completion rate, thruplay rate, audience overlap, fatigue thresholds
  - Salesforce CRM: lead → VOB conversion, VOB → admit conversion, time-to-admit, source-group admit rate, owner admit-rate variance, stale-lead thresholds
  - CTM: connect rate, average handle time, voicemail rate, after-hours volume, transfer rate, recording quality flags
  - Encode in `app/llm/kpi_baselines.yaml` (preferred) or extend the system prompt
  - Google Ads guidance is partially baked in today — extend coverage to parity with the new platforms
- **Live thinking state** — optimistic-render user message + live tool-call indicator (`fetching Google Ads → Meta → analyzing…`). Stretch: stream partial blocks (e.g. table rows) as they arrive
- **Visible time-window confirmation chip** under each user message (`Showing 2026-03-01 → 2026-03-31`) with inline change affordance
- **Confidence as a structural feature** — hover-explained reasoning on every quantitative claim ("based on 4,658 platform-reported conversions, full data freshness, no missing days")
- **Methodological callouts** — promote data-quality notes (e.g. Google conversions caveat) to styled callouts that surface automatically when the relevant condition applies

**Dependencies:**
- **Blocks:** P4 (memory), P2 / P3 (soft — can start in parallel but P1's KPI baselines should land before P4's memory layer is locked)
- **Waiting on:** P0

**Parallel with:** P2, P3 (orthogonal surfaces — separate devs OK)

**Estimated effort:** ~2 dev-weeks (KPI baselines alone is ~1 week)

**Acceptance criteria:**
- Clarion qualifies every quantitative claim ("$187 CPL is high for behavioral health" rather than just "$187")
- Time-window chip appears on every response, one click re-runs with adjusted range
- Confidence chip exposes its reasoning on hover and applies to multiple in-response numbers, not just the hero
- Methodology callouts auto-surface based on data-source rules, not Claude's discretion

---

## Ticket — Phase 2: Response Structure Overhaul

**Reference:** [docs/ai-analyst/clarion-analyst-roadmap.md](../clarion-analyst-roadmap.md) — Phase 2 section

**Thesis:** Restructure how Clarion answers questions so the answer matches the question asked.

**Scope:**
- **Inverted pyramid response order** — key takeaways at the top of every response, supporting breakdowns / charts / data sources at the bottom
- **Styled takeaways block** — wrap "Key Takeaways" in proper slab chrome with `● CLARION'S READ` eyebrow
- **Query-type detection + response templates** — classify incoming queries (comparison / trend / diagnostic / KPI check / how-to) and route each to a specialized response template:
  - Comparison → verdict → table → drill-downs
  - Trend → chart → inflection points → drivers
  - Diagnostic → hypothesis → evidence → recommendation
- **Hero card matches question intent** — comparison queries get a comparison summary in the hero, not single-channel; trend queries get the trend in the hero

**Dependencies:**
- **Blocks:** P4 (soft — memory works better with structured responses), P5 (drill-downs depend on response templates)
- **Waiting on:** P0

**Parallel with:** P1, P3

**Estimated effort:** ~2 dev-weeks (router is the highest-risk piece)

**Acceptance criteria:**
- Comparison queries no longer lead with a single-channel hero
- Eval suite of 20+ representative queries shows correct template selection
- Headline blocks consistently summarize the question's actual intent

**Risk note:** Query classifier is its own subsystem. Wrong classification produces a worse answer than no classification — invest in eval coverage before turning on for all users.

---

## Ticket — Phase 3: Thread Management & Findability

**Reference:** [docs/ai-analyst/clarion-analyst-roadmap.md](../clarion-analyst-roadmap.md) — Phase 3 section

**Thesis:** Fix the left rail before users hit 200 threads and the product becomes unusable.

**Scope:**
- **Date-grouped thread list** — Today / Yesterday / This Week / Earlier with subtle dividers
- Rename "Unsorted" to "All threads" or "Recent"
- **Manual thread renaming** — inline rename UI on threads
- **Hover tooltips for truncated titles**
- **Working search** — search field actually searches thread *content*, not just titles, with clear results UI
- **Pinning to top** — important threads pinned with distinct visual weight, separated from the chronological flow

**Dependencies:**
- **Waiting on:** P0
- **Blocks:** None directly (P4 doesn't strictly require it but a tidy sidebar improves the perceived value of memory features)

**Parallel with:** P1, P2

**Estimated effort:** ~1 dev-week

**Acceptance criteria:**
- Sidebar usable at 200+ threads without scroll-fatigue
- Server-side full-text search across messages returns ranked results in <300ms p95
- Pinned threads visually distinct from chronological list

---

## Ticket — Phase 4: Memory & Context

**Reference:** [docs/ai-analyst/clarion-analyst-roadmap.md](../clarion-analyst-roadmap.md) — Phase 4 section

**Thesis:** The single biggest unlock. Move Clarion from "answers one-shot questions" to "remembers what you care about."

**Scope:**
- **Thread-level memory** — Clarion can reference its own prior turns within a thread; follow-ups don't require re-establishing context
- **Project-level memory** — Clarion remembers what's been asked across threads in a project. *"How does that compare to what I asked Monday?"* actually works. Recurring topics auto-surface when relevant
- **Knowledge panel auto-population** — right rail surfaces pinned artifacts + Clarion-detected recurring patterns ("you've asked about CPL three weeks running") + relevant data source health
- **Pin destination clarity** — confirmation toast when an artifact is pinned, indicating where it landed

**Dependencies:**
- **Waiting on:** P1 (KPI baselines + confidence framework), P2 (response structure)
- **Blocks:** P5, P6, P7

**Parallel with:** None (this is the central hinge)

**Estimated effort:** ~3 dev-weeks (largest single phase)

**Acceptance criteria:**
- Eval set: follow-up question after 3-turn thread succeeds without re-stating context 90%+
- Cross-thread reference ("compared to what I asked Monday") returns the right prior thread
- Project memory survives indefinitely; thread memory bounded by token budget with summarization fallback

**Implementation notes:**
- Multiple sub-systems: thread summarization, project-level rolling summary, prompt-budget injection, recurring-pattern detection
- Likely a multi-PR effort. Consider sub-tickets for each sub-system once design lands.

---

## Ticket — Phase 5: Drill-Down Interactivity

**Reference:** [docs/ai-analyst/clarion-analyst-roadmap.md](../clarion-analyst-roadmap.md) — Phase 5 section

**Thesis:** Convert the analyst surface from "read this report" to "explore this dataset."

**Scope:**
- **Every number is clickable** — click `$157,045` in a campaign row, Clarion expands the thread with day-by-day breakdown + driving keywords. Same for every KPI, table cell, chart point
- **`?` follow-up affordance** on every number — pre-fills *"Why is CPL up 34%?"* style queries to close the answer→question loop
- **Inline follow-up suggestions as buttons** — "Want me to pull the Salesforce funnel next…" becomes 3–5 actionable chips at the end of every response
- **"Compare to" affordance on KPIs** — one-click compare-to-last-period (last week / month / quarter / custom)

**Dependencies:**
- **Waiting on:** P4 (memory needed for context-aware follow-ups), P2 (response templates inform what's clickable)
- **Blocks:** P8

**Parallel with:** P6

**Estimated effort:** ~2 dev-weeks

**Acceptance criteria:**
- Every numeric value in any block is interactive
- Click → seeded follow-up question executes against the same conversation context (carries over time-window, facility, etc.)
- "Compare to last period" is a single click on every KPI tile

---

## Ticket — Phase 6: Proactive Surface

**Reference:** [docs/ai-analyst/clarion-analyst-roadmap.md](../clarion-analyst-roadmap.md) — Phase 6 section

**Thesis:** Move Clarion from reactive to assistive. Stop waiting to be asked.

**Scope:**
- **Anomaly notifications in the thread sidebar** — significant changes ("Meta CPM jumped 12% overnight") appear as unread items; clicking opens a thread with the analysis half-written
- **Sensitivity tuning** — user-adjustable notification aggressiveness with conservative defaults (business hours only, confidence threshold, deduplication)
- **Cross-surface integration with Pulse** — Pulse daily briefings spawn analyst threads with one click; Pulse insights become deep-analysis entry points
- **Cross-surface integration with SynthReport and Modules** — highlight a chart anywhere in the product, "ask Clarion about this," new thread opens with context loaded

**Dependencies:**
- **Waiting on:** P4 (memory needed for "is this anomaly noteworthy for THIS user")
- **Blocks:** None directly

**Parallel with:** P5

**Estimated effort:** ~2 dev-weeks

**Acceptance criteria:**
- Anomaly inbox renders unread notifications with severity + suggested investigation
- Sensitivity controls visibly impact notification volume in user testing
- Pulse briefing → analyst thread is one click and ports the briefing context into the system prompt

---

## Ticket — Phase 7: Workflow Multipliers

**Reference:** [docs/ai-analyst/clarion-analyst-roadmap.md](../clarion-analyst-roadmap.md) — Phase 7 section

**Thesis:** Features that turn Clarion from "occasional consultation" into "part of someone's actual workweek."

**Scope:**
- **Saved analyses as templates** — any thread can be saved as a reusable parameterized template ("Weekly performance recap" runs the same analytical structure against this week's data)
- **Recurring analyses on a schedule** — templates can run on cron (Monday 8 AM auto-generates the weekly recap, lands in app + optionally email)
- **"What changed" view** — surfaces deltas between two arbitrary time points; "what's different about my account today vs three weeks ago"
- **Inline note-taking on responses** — users attach commentary to any Clarion response; notes become permanent + searchable + feed back into project memory

**Dependencies:**
- **Waiting on:** P4 (memory + project context), P5 (drill-downs inform templates)
- **Blocks:** None directly

**Parallel with:** P8 (after P5)

**Estimated effort:** ~2-3 dev-weeks

**Acceptance criteria:**
- User can save any thread as a template, parameterize date range, run on demand
- Scheduled templates fire on cron and persist results
- "What changed" diff view runs against any two time points the user picks
- Notes survive across sessions and are returned by search

---

## Ticket — Phase 8: Hypothesis & Annotation Layer

**Reference:** [docs/ai-analyst/clarion-analyst-roadmap.md](../clarion-analyst-roadmap.md) — Phase 8 section

**Thesis:** Higher-order analytical features. Ship after foundations are solid.

**Scope:**
- **Hypothesis testing as a query type** — users express vague intuitions ("Tuesday spend is wasted because lead quality drops"); Clarion structures as testable claim, runs analysis, returns verdict + evidence + caveats
- **Chart annotations** — users (and eventually Clarion) mark events on charts (campaign launches, budget pauses, site outages). Clarion references annotations when analyzing trends

**Dependencies:**
- **Waiting on:** P5 (drill-down patterns inform hypothesis evidence)
- **Blocks:** None

**Parallel with:** P7

**Estimated effort:** ~2 dev-weeks

**Acceptance criteria:**
- Hypothesis-type queries detected by P2's classifier and routed to dedicated template
- Verdict + evidence + caveats structure consistently returned
- Chart annotations persist per-org and surface in any chart referencing the annotated time range

---

## Ticket — Phase 9: Agency / Multi-Client Capability

**Reference:** [docs/ai-analyst/clarion-analyst-roadmap.md](../clarion-analyst-roadmap.md) — Phase 9 section

**Thesis:** Only matters if agencies are a target segment. Skip if you're in-house only.

**Scope:**
- **Cross-client analysis** — "Which of my five clients had the worst Meta performance this month?" Status ribbon evolves from `1 CLIENT` to multi-client awareness
- **Client-scoped memory and projects** — memory layer partitioned per-client; agency users get distinct context per account
- **Per-client templates and recurring analyses** — saved analyses applicable across the client roster

**Dependencies:**
- **Waiting on:** Nothing strictly (independent work surface)
- **Blocks:** None

**Parallel with:** Anything

**Estimated effort:** ~3 dev-weeks (only if scoped in)

**Acceptance criteria (only if pursuing):**
- Multi-client status ribbon
- Memory + projects partitioned per-client
- Templates re-runnable across roster

**Decision required:** Confirm whether agencies are a target segment before scheduling.

---

## Ticket — Phase 10: Polish & Smaller Wins

**Reference:** [docs/ai-analyst/clarion-analyst-roadmap.md](../clarion-analyst-roadmap.md) — Phase 10 section

**Thesis:** Small fixes worth doing once the structural work is done.

**Scope:**
- **Differentiate chart series colors** — Meta daily-trend chart's `Leads` and `Spend` legend entries are nearly identical cyan; one needs distinct hue or split into two charts
- **Right-rail collapse for users without projects** — don't eat 15% of horizontal real estate for an empty-state instruction
- **Thread title evolution** — let Clarion suggest title updates (or update automatically) as conversations shift topic
- **Share-this-analysis affordance** — clean branded link or PDF for a single response, replaces the screenshot-the-answer workaround

**Dependencies:**
- **Waiting on:** Nothing (independent)
- **Blocks:** None

**Parallel with:** Anything

**Estimated effort:** ~1 dev-week

**Acceptance criteria:**
- Chart legend collisions resolved
- Right rail collapses on no-projects state
- Auto-rename suggestions land non-disruptively
- Share / export affordance produces clean output suitable for sending to a client

---

## How to use this doc

1. **Bulk import:** open `tickets.csv` (sibling file) → ClickUp → AI Analyst Epic in the Launch folder → Lists → Import → CSV
2. **After import:** wire the dependencies in the ClickUp UI per the dependency map at the top of this doc
3. **Each ticket body** above is the canonical description — copy/paste into the ClickUp ticket if you'd rather create them by hand
4. **Reference link:** every ticket points back to [docs/ai-analyst/clarion-analyst-roadmap.md](../clarion-analyst-roadmap.md) — keep that doc as the source of truth for scope changes; tickets describe execution, the roadmap describes intent
