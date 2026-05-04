# Clarion Analyst — Implementation Roadmap

Breaking the full body of feedback into shippable chunks, ordered roughly by foundation-first, value-first, polish-last. Each phase is sized to be a discrete unit of work that delivers something visible to users.

**Note on recommendations.** Clarion is allowed — and encouraged — to surface recommended actions inside its prose responses (*"Pause these 14 zero-call keywords,"* *"Shift $200/day from Interest Stack v3 to Lookalike LTV"*). What's out of scope in this roadmap is the implement/reject/track-outcome workflow: V3 will not show buttons that mark a recommendation as implemented or run 7-day before/after measurement. The existing `RecommendationFeedback` model and 7-day measurement workers remain in place and continue to power the legacy `/recommendations` page; they just don't earn dedicated V3 UX in this plan.

---

## Phase 0 — Credibility Restoration

*Pick off the cheap fixes that make V3 feel half-built. None require new architecture; all of them are the difference between "this is unfinished" and "this is sound." Ship before Phase 1.*

**Per-message actions.** Copy and regenerate buttons on every assistant message. Both are table-stakes for any chat product and both are missing from V3 today. Hover-revealed icon group, one-click clipboard, regenerate replays the last user turn against the same `conversation_id`.

**Wire the buttons that already render.** The header's Share and Pin-thread buttons appear in V3 but do nothing on click. Either make them work (Share → existing `ShareConversationModal`, Pin → existing conversation pin endpoint) or remove them. Decorative-only buttons are worse than missing ones.

**Error banner with retry.** When the stream errors mid-response, V3 shows the failure inside the assistant bubble with no path forward. Add an inline error banner above the composer with a one-click retry of the last turn. Network errors and aborts should be visually distinct from server-side failures.

**Contextual follow-up chips.** Legacy generated three to five dynamic suggestions based on what Clarion just said ("Want me to pull the Salesforce funnel next?"). V3 only shows starter chips on empty state. Restore the post-response generator and surface chips under the latest assistant message — these become the entry point for Phase 5's drill-down work later.

**Deep-link entry points.** Honor `?q=...&context_brief_id=N&context_takeaway_id=N` in the V3 URL. The legacy page used these to seed a question and ground the answer in a brief or synth takeaway; V3 ignores them, silently breaking every link from Pulse and SynthReport into the analyst. Cheap to restore, blocking for any cross-surface link to feel correct.

**Data summary renders all its fields.** The `DataSummaryBlock` schema already carries matched campaigns, anomaly flags, data freshness, and source list. Today the V3 renderer only surfaces a subset. Complete the rendering pass — these signals are how users currently audit Clarion's answers and shipping them incomplete erodes the trust we're about to invest in fixing structurally.

---

## Phase 1 — Trust & Feedback Foundations

*Fix the things that erode user trust right now. None of this is glamorous; all of it is required before anything else matters.*

**Domain KPI baselines — per platform.** Clarion needs an explicit notion of what good and bad performance looks like for each data source so it can credibly say *"$187 CPL is high for behavioral health"* rather than reporting numbers neutrally. Google Ads guidance is partially encoded in the system prompt today; extend full coverage to:

- **Meta Ads** — CPL, CTR, CPM, frequency, hook rate, completion rate, thruplay rate, audience overlap, creative fatigue thresholds
- **Salesforce CRM** — lead → VOB conversion, VOB → admit conversion, time-to-admit, source-group admit rate, owner admit-rate variance, stale-lead thresholds
- **CTM (call tracking)** — connect rate, average handle time, voicemail rate, after-hours volume, transfer rate, recording quality flags

Encode as structured rules — either appended to the system prompt or pulled from a small `app/llm/kpi_baselines.yaml` so we can update without redeploys. Every quantitative claim in the rest of Phase 1 depends on this: without baselines, *"high confidence"* means "this number is correctly fetched," not "this number is good or bad." This is the substrate the entire trust thesis sits on.

**Live thinking state.** When a user submits a query, immediately optimistic-render their message and show a "Clarion is thinking…" state with the tool calls happening live (`fetching Google Ads data → fetching Meta Ads data → analyzing…`). Solves the duplicate-message bug at its root — users won't double-submit if they can see it's working. Stretch: stream partial blocks (e.g. table rows) as they arrive rather than waiting for the full block payload.

**Visible time-window confirmation.** Every response gets a chip directly under the user's message showing the resolved date range (`Showing 2026-03-01 → 2026-03-31`) with an inline change affordance. One click to widen, narrow, or shift the window and re-run the analysis.

**Confidence as a structural feature.** Replace the static `medium confidence` chip with hover-explained confidence reasoning ("based on 4,658 platform-reported conversions, full data freshness, no missing days"). Apply the same treatment to every quantitative claim Clarion makes, not just the hero card.

**Methodological callouts as first-class UI.** The "Note on Google conversions" paragraph at the bottom of responses gets promoted to a styled callout (teal left-edge, info icon, containing box) and surfaces automatically whenever the relevant data quality issue applies — not just when Clarion happens to mention it.

---

## Phase 2 — Response Structure Overhaul

*Restructure how Clarion answers questions so the answer matches the question asked.*

**Inverted pyramid response order.** Key takeaways move to the top of every response. Comparison queries lead with the comparison verdict, not a single-channel hero. Supporting breakdowns, charts, and data sources move to the bottom as drill-down context.

**Styled takeaways block.** Wrap "Key Takeaways" in proper slab chrome with an eyebrow (`● CLARION'S READ`), matching the rest of the harmonized design language. The most valuable content in every response should look it.

**Query-type detection + response templates.** Build a router that classifies incoming queries (comparison, trend, diagnostic, KPI check, how-to) and routes each to a specialized response template. Comparison gets verdict → table → drill-downs. Trend gets chart → inflection points → drivers. Diagnostic gets hypothesis → evidence → recommendation. This is the structural fix that makes every other response improvement compound.

**Hero card matches question intent.** For comparison queries, the hero summarizes the comparison ("Google spent 6.6× more than Meta at higher CPL but better click efficiency"), not a single channel. For trend queries, the hero summarizes the trend. The hero is always the answer to the question asked.

---

## Phase 3 — Thread Management & Findability

*Fix the left rail before users hit 200 threads and the product becomes unusable.*

**Date-grouped thread list.** Thread sidebar grouped under "Today / Yesterday / This Week / Earlier" with subtle dividers. Rename "Unsorted" to "All threads" or "Recent."

**Manual thread renaming.** Auto-generated titles will always be imperfect. Let users rename threads inline.

**Hover-tooltips for truncated titles.** Show full thread titles on hover so users can find what they're looking for without clicking.

**Working search affordance.** The search field exists; make sure it actually searches thread content (not just titles) and surfaces results clearly. Critical once thread count grows.

**Pinning to top.** Important threads can be pinned with distinct visual weight, separating them from the chronological flow.

---

## Phase 4 — Memory & Context

*The single biggest unlock. Move Clarion from "answers one-shot questions" to "remembers what you care about."*

**Thread-level memory.** Within a single thread, Clarion can reference its own prior turns and build on them. Follow-up questions don't require re-establishing context.

**Project-level memory.** Clarion remembers what you've asked across threads in a project. "How does that compare to what I asked Monday?" actually works. Recurring topics get auto-surfaced when relevant.

**Knowledge panel auto-population.** The right rail stops being a guilt-trip about empty state and instead surfaces pinned artifacts, Clarion-detected recurring patterns ("you've asked about CPL three weeks running"), and relevant data source health.

**Pin destination clarity.** When users pin an artifact, show a confirmation toast indicating where it went. Make the pin's downstream consequence visible.

---

## Phase 5 — Drill-Down Interactivity

*Convert the analyst surface from "read this report" to "explore this dataset."*

**Every number is clickable.** Click `$157,045` in a campaign row, Clarion expands the thread with the day-by-day breakdown of that campaign's spend plus the keywords driving it. Same for every KPI, table cell, and chart point. Each number gets a small `?` affordance on hover that pre-fills a follow-up like *"Why is CPL up 34%?"* — closes the loop between answer and next question without the user having to re-articulate context.

**Inline follow-up suggestions as buttons.** The "Want me to pull the Salesforce funnel next..." line becomes actionable chips/buttons at the end of every response. Three to five concrete next moves, one click each.

**"Compare to" affordance on KPIs.** Any KPI gets a one-click compare-to-last-period button (last week, last month, last quarter, custom). Time-comparison is the most common analyst question; it should be a one-click action.

---

## Phase 6 — Proactive Surface

*Move Clarion from reactive to assistive. Stop waiting to be asked.*

**Anomaly notifications in the thread sidebar.** When significant changes happen ("Meta CPM jumped 12% overnight"), they appear as unread items in the thread list. Clicking opens a thread that already has the analysis half-written.

**Sensitivity tuning.** Users can adjust how aggressive the notification surface is. Conservative defaults: business hours only, confidence threshold required, deduplication so the same anomaly doesn't fire repeatedly.

**Cross-surface integration with Pulse.** Daily briefings from Pulse can spawn analyst threads with one click. Insights & recommended actions from Pulse become entry points into deeper analysis. Stop having Pulse and Analyst feel like separate products.

**Cross-surface integration with SynthReport and Modules.** Highlight a chart anywhere in the product, "ask Clarion about this," and a new thread opens with that context already loaded.

---

## Phase 7 — Workflow Multipliers

*Features that turn Clarion from "occasional consultation" into "part of someone's actual workweek."*

**Saved analyses as templates.** Any thread can be saved as a reusable template. "Weekly performance recap" runs the same analytical structure against this week's data on demand.

**Recurring analyses on a schedule.** Templates can be scheduled. Monday 8 AM, Clarion auto-runs the weekly recap and the result is waiting in the user's app (and optionally their inbox). This is the moment Clarion becomes a calendar-anchored part of the workweek.

**"What changed" view.** Surfaces deltas between two arbitrary time points. "What's different about my account today vs three weeks ago when I last logged in." Daily briefings extended to absence-aware catch-up.

**Inline note-taking on responses.** Users can attach their own commentary to any Clarion response. Notes become permanent thread record, searchable, and feed back into project-level memory. Lets users layer their own context onto Clarion's analyses.

---

## Phase 8 — Hypothesis & Annotation Layer

*Higher-order analytical features. Ship after the foundations are solid.*

**Hypothesis testing as a query type.** Users can express vague intuitions ("I think Tuesday spend is wasted because lead quality drops") and Clarion structures them as testable claims, runs the analysis, returns verdict + evidence + caveats.

**Chart annotations.** Users (and eventually Clarion) can mark events on charts — campaign launches, budget pauses, site outages, client changes. Clarion references these annotations when analyzing trends. Operational context becomes part of the data layer.

---

## Phase 9 — Agency / Multi-Client Capability

*Only matters if agencies are a target segment. Skip if you're in-house only.*

**Cross-client analysis.** "Which of my five clients had the worst Meta performance this month?" "Show me CPL trends across all clients." Status ribbon evolves from `1 CLIENT` to multi-client awareness.

**Client-scoped memory and projects.** Memory layer is partitioned per-client so the agency user gets distinct context per account.

**Per-client templates and recurring analyses.** Saved analyses can be applied across the client roster.

---

## Phase 10 — Polish & Smaller Wins

*Small fixes worth doing once the structural work is done.*

**Differentiate chart series colors.** The Meta daily trend chart's `Leads` and `Spend` legend entries are nearly identical cyan; one needs distinct hue or split the chart in two.

**Right-rail collapse for users without projects.** Don't eat 15% of horizontal real estate to display an instruction.

**Thread title evolution.** As conversations shift topic, let Clarion suggest title updates or update them automatically.

**Share-this-analysis affordance.** Generate a clean, branded link or PDF for a single response. Solves the screenshot-the-answer workaround. *(Note: this is share/export, not action-generation — keeping it in scope.)*

---

## How to think about sequencing

Phase 0 is the credibility floor. None of it is roadmap-worthy individually, all of it is the difference between V3 reading as "shipped" or "half-built." Land it before any of the structural work below — every subsequent phase compounds harder on a product that doesn't currently feel broken.

Phases 1–3 are non-negotiable foundation. They fix bugs, restructure how answers are presented, and prevent the product from collapsing under its own thread weight. Ship these first, in order. Phase 1's KPI baselines are the substrate the rest of the trust work sits on; without them, "confidence" and "methodological callouts" have nothing to anchor against.

Phase 4 is the biggest single unlock. Memory is what separates a chatbot from an analyst. Once you have it, every later feature compounds.

Phases 5–6 are where the product starts to feel *alive* — interactivity and proactivity together convert it from "report viewer" to "thinking partner."

Phase 7 is the workweek-integration moment. Recurring saved analyses are what create habitual usage.

Phases 8–10 are tier-two improvements that round out the product after the core experience is solid.

Each phase is independently shippable and delivers visible value to users. Nothing here requires the next phase to exist before it can ship — but the sequencing reflects which order produces the most coherent product evolution.
