# Proposal: Economic Guardrails & Goals — "Tell Clarion what you're aiming for"

**Author:** design proposal for review (not yet built)
**Date:** 2026-06-02
**Persona:** Facility owner / marketing lead whose real goal is **admits**.

---

## The core insight

The facility owner doesn't think in CTR or CPM. They think:

> *"I have 60 beds. I need ~40 admits a month to stay full. I can profitably pay
> up to ~$3,000 to acquire an admit. Am I on pace, and is my spend efficient
> enough to get there?"*

Today Clarion judges every metric against a **generic behavioral-health rubric**
(`kpi_baselines.yaml`). That's fine for "is this CTR normal?" but it can't answer
*"is this good **for my business**?"* — because only the owner knows their economics.

**The most valuable benchmarks are the ones the owner tells us, not the ones we
measure.** This proposal adds a small set of owner-supplied economic facts and
then lets Clarion judge everything against *their* numbers.

---

## What already exists (so we build, not rebuild)

| Piece | Status | Where |
|---|---|---|
| `cost_per_admit`, `cost_per_lead`, `cost_per_vob` + every funnel conversion rate | ✅ **computed already** | `app/llm/fetchers/funnel_fetcher.py:113-119` |
| `FacilityGoal` model — versioned per-facility targets (`metric`/`target_value`/`period`) | ✅ exists | `sqlalchemy_models.py:3659` |
| Facility goals **API** (CRUD + `/goals/current`) | ✅ exists | `app/routes/facility_goals_api.py` |
| Goals TS types + `saasApi` methods | ✅ exists | `saasApi.ts:655` |
| `FacilityService.daily_rate` + `typical_stay_days` (→ derive value per admit) | ✅ exists | `sqlalchemy_models.py:144` |
| `Facility.bed_count`, `level_of_care` | ✅ exists | `sqlalchemy_models.py:3403` |
| `KpiThresholdOverride` — the benchmark bands (what we just redesigned) | ✅ exists | `sqlalchemy_models.py:3719` |
| **A UI that ties any of this together** | ❌ **missing** | — |

**Key finding:** the data and even the goals API are already here. What's missing
is (a) a couple of *economic* goal types, (b) the back-calculation logic, and
(c) the owner-facing surface that makes it one coherent thing.

Current `SUPPORTED_GOAL_METRICS` = `cpl, spend_cap, leads_target, admit_rate,
conversion_rate` (`facility_goals_api.py:49`). Notably **missing the admit
economics**: `target_cost_per_admit`, `value_per_admit`, `monthly_admit_goal`.

---

## The proposal: three owner-supplied "economic anchors"

Add three goal types the owner sets once (rarely change), from which Clarion
derives acceptable targets for everything downstream.

### 1. Target cost per admit (max profitable CPA) — `target_cost_per_admit`
- **Owner says:** "I'll pay up to **$3,000** to acquire an admit."
- **Clarion derives** acceptable upstream costs using *this facility's own
  measured conversion rates* (already in the funnel fetcher):
  - acceptable CPL = target_CPA × (lead→admit rate)
  - acceptable CPC = target_CPA × (click→admit rate)
  - e.g. if 8% of leads admit → acceptable CPL = $3,000 × 0.08 = **$240/lead**
- **Replaces guesswork:** instead of the generic "$80–150 CPL is good for Google,"
  Clarion can say *"your $187 CPL is fine — at your 8% lead→admit rate that's
  $2,340 per admit, under your $3,000 ceiling."* This is the killer feature.

### 2. Value per admit — `value_per_admit` (or auto-derive)
- **Owner says:** "An admit is worth ~**$18,000**" — OR Clarion derives it from
  `FacilityService.daily_rate × typical_stay_days` (data we have).
- **Powers real ROAS:** turns Google's tracked-value ROAS into dollars the owner
  recognizes, and sanity-checks #1 (a $3k CPA against $18k value = 6× return).

### 3. Monthly admit goal / census target — `monthly_admit_goal`
- **Owner says:** "I need **40 admits/month**" (or derive from `bed_count` ×
  target occupancy ÷ avg LOS).
- **Powers pacing:** admits-to-date vs. linear pace → "you're at 22 with 60% of
  the month gone — 8% behind pace." Also back-calculates a required lead volume
  and a sensible monthly budget given #1.

---

## How the owner experiences it (UI)

A new **"Goals & Economics"** section — either a sibling tab to Benchmarks in
Settings, or the top band of the Benchmarks page (recommended: top band, because
the economics *drive* the benchmark bands below them).

```
┌─ GOALS & ECONOMICS ──────────────────  Editing: ▸ Sunrise Detox (60 beds) ─┐
│                                                                             │
│   Max cost per admit        Value per admit         Admits / month         │
│   ┌───────────────┐         ┌───────────────┐       ┌───────────────┐      │
│   │   $ 3,000     │         │  $ 18,000     │       │     40        │      │
│   └───────────────┘         └───────────────┘  ↳ auto from daily   └──────┘│
│   per admitted patient      6.0× return         rate × 28-day stay         │
│                                                                             │
│   ╭─ Clarion derives, from YOUR funnel ───────────────────────────────╮    │
│   │  At your measured rates (8% lead→admit, 1.4% click→admit):         │    │
│   │    • Acceptable cost / lead   ≤ $240    (you're at $187  ✓)        │    │
│   │    • Acceptable cost / click  ≤ $42     (you're at $38   ✓)        │    │
│   │    • Suggested monthly budget  ~$120k   for 40 admits             │    │
│   ╰────────────────────────────────────────────────────────────────────╯  │
└─────────────────────────────────────────────────────────────────────────┘

   ↓ these anchors auto-tune the band defaults below ↓

┌─ BENCHMARKS  (Google Ads · Meta Ads · Call Tracking · Salesforce) ────────┐
│   CPL    ▏EXCELLENT <$120▕ GOOD $120–240 ▕ REVIEW $240–360 ▕ ACTION >$360 │
│          └ derived from your $3,000 target, not the generic rubric ───────┘
└───────────────────────────────────────────────────────────────────────────┘
```

The bands in the existing Benchmarks tab (which we just redesigned) get a new
**"Derived from your goals"** state — when an economic anchor exists, the band
thresholds can be auto-suggested from it (owner can still override).

---

## How Clarion consumes it (the payoff)

1. **AI Analyst** — system prompt already renders KPI baselines; add a "facility
   economics" section so the Analyst reasons in admits/dollars:
   *"CPL rose to $210 but that's still inside your $240 ceiling — not a concern."*
2. **Pulse** — anomaly framing shifts from "CPL up 12%" to "CPL up 12%, now $8
   over your profitable ceiling." Material vs. cosmetic.
3. **Dashboards** — the existing `band_for(...)` tile coloring can resolve against
   the *derived* bands, so a tile goes amber only when it threatens *their* CPA.
4. **Pacing widget** (small new piece) — admits-to-date vs `monthly_admit_goal`.

---

## What's real vs. needs new compute

| Capability | Data status | Effort |
|---|---|---|
| Store the 3 economic anchors | Add 3 ids to `SUPPORTED_GOAL_METRICS` + reuse existing `FacilityGoal` table | **Low** — no migration; model exists |
| Back-calc acceptable CPL/CPC from target CPA | Conversion rates already in `funnel_fetcher` | **Low–Med** — new service fn |
| Derive value-per-admit from daily_rate × stay | `FacilityService` data exists (may be sparse) | **Low** — with manual override fallback |
| Pacing (admits-to-date vs goal) | `admitted_at` exists | **Med** — new aggregate query |
| Auto-tune benchmark bands from anchors | New mapping logic | **Med** |
| Goals & Economics UI surface | Goals API exists; UI net-new | **Med** |

**Nothing here needs a schema migration** if we ride the existing `FacilityGoal`
table — we'd just whitelist the new metric ids. (We *might* later want a dedicated
`facility_economics` row if we want richer fields like payer-mix, but v1 fits the
existing model.)

---

## Deliberately NOT in v1 (parking lot)

- **Speed-to-lead SLA** — huge admit lever, but we don't compute contact latency
  yet (would need new instrumentation). Flag as a future epic.
- **Payer-mix preference** as a quality benchmark — needs reliable payer
  normalization first.
- **Geography / drive-time fit** — needs lead lat/long; future.
- **"Define a qualified lead"** (min duration / insurance / LOC) — strong idea,
  separate feature; the hardcoded ≥120s rule lives in `ctm_dashboard_api.py`.

---

## Open questions for you

1. **Surface placement** — top band of the Benchmarks tab (economics drive the
   bands, one mental model) vs. a separate "Goals" tab? I lean top-band.
2. **Value per admit** — let owner type it, auto-derive from `daily_rate ×
   stay`, or both (derive + override)? I lean both.
3. **Auto-tune the bands?** — should setting a target CPA *automatically* rewrite
   the CPL/CPC band defaults (owner can override), or just *show* the derived
   ceilings alongside the generic bands without touching them? Auto-tune is more
   magical but more surprising.
4. **Scope** — economics at facility level only, or also an org-wide default that
   facilities inherit (like the benchmark bands)?
