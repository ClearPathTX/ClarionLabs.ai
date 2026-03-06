# AI Analyst — Separate Task Tracker

> **Purpose:** Master task list for all AI Analyst improvements. Consolidated from `AIimprovements.md`, `AITaskupdate1.md`, and `TIERED_LEARNING_SYSTEM_PLAN.md`.
> **Started:** 2026-03-04
> **Strategy:** Fix broken first → Build 50/30/20 tiered learning → High-value data → Intelligence → New capabilities → Architecture

---

## Status Legend
- [ ] Not started
- [x] Done
- [~] In progress

---

## Phase 1 — Fix What's Broken (Week 1)

These exist in the codebase but silently do nothing. Mostly wiring existing pieces together.

---

### Task 1.1 — Apply ML Sample Weights to Model Training ✅ ALREADY DONE
**Files:** `app/ml/call_prediction.py`, `app/ml/feedback_driven_training.py`

- [x] **1.1a** — `sample_weights: Optional[np.ndarray] = None` param exists in `CallPredictionModel.train()`
- [x] **1.1b** — `sample_weight=train_weights` passed to XGBoost `.fit()` and LightGBM `.fit()`
- [x] **1.1c** — `feedback_driven_training.py:301` passes `sample_weights=sample_weights` to `model.train()`
- [x] **1.1d** — Logging present: logs min/max/mean and weighted vs unweighted sample count
- [ ] **1.1e** — Write a test that trains with synthetic weights and verifies output differs from unweighted training

---

### Task 1.2 — Feed Proven Learnings Into Claude Prompts ✅ MOSTLY DONE
**Files:** `app/llm/proven_patterns.py` (exists), `app/llm/google_insights.py`, `app/llm/meta_insights.py`, `app/routes/call_analysis_api.py`

- [x] **1.2a** — `app/llm/proven_patterns.py` exists with full tier-aware `fetch_proven_patterns()` and `format_patterns_for_prompt()`
- [x] **1.2b** — "Proven Patterns" section template implemented in `proven_patterns.py:format_patterns_for_prompt()`
- [x] **1.2c** — Injected into `call_analysis_api.py:chat_analysis()` (line 538-592)
- [x] **1.2d** — Injected into `meta_insights.py` (line 789) — **fixed: now passes `organization_id`**
- [x] **1.2e** — Injected into `google_insights.py` (lines 884, 1188) — **fixed: now passes `organization_id`**
- [x] **1.2f** — Logging present per inject call

---

### Task 1.3 — Wire Search Term Scoring Adjustments ✅ ALREADY DONE
**Files:** `app/llm/google_insights.py`, `app/ml/search_term_optimizer.py`

- [x] **1.3a** — `SearchTermKeywordOptimizer.score_keyword_opportunities()` called in `google_insights.py:1108-1124`
- [x] **1.3b** — ML-scored terms injected into Claude prompt (lines 1181-1183) with opportunity scores
- [x] **1.3c** — Logging present showing top 5 scores

---

## Phase 2 — 50/30/20 Tiered Learning ✅ FULLY DONE

All infrastructure was already built. DB columns exist, three-pass extraction is live, optimizer blending is wired.

---

### Task 2.1 — Migration `067_add_tiered_learning.py`
**Why:** Foundation for everything. Without these columns, extraction can't tag tiers and blending can't query them.
**Files:** `alembic/versions/067_add_tiered_learning.py` (NEW)

- [ ] **2.1a** — Add `learning_tier VARCHAR(20) DEFAULT 'global'`, `organization_id VARCHAR(36) DEFAULT '__global__'`, `industry VARCHAR(50) DEFAULT '__all__'` to `search_term_learnings`
- [ ] **2.1b** — Same three columns to `ml_change_learnings`
- [ ] **2.1c** — Backfill existing rows: `UPDATE search_term_learnings SET learning_tier='global', organization_id='__global__', industry='__all__'`
- [ ] **2.1d** — Same backfill for `ml_change_learnings`
- [ ] **2.1e** — Drop old `UNIQUE(pattern)` on both tables
- [ ] **2.1f** — Create new `UNIQUE(pattern, learning_tier, organization_id, industry)` on both tables
- [ ] **2.1g** — Add partial indexes: `ix_stl_global`, `ix_stl_industry`, `ix_stl_account` on `search_term_learnings`
- [ ] **2.1h** — Same three partial indexes on `ml_change_learnings`
- [ ] **2.1i** — Make migration idempotent (check for existing columns before ALTER)

---

### Task 2.2 — Three-Pass Search Term Extraction
**Why:** Currently one global pass only. Need account and industry passes so per-client and vertical patterns are captured separately.
**Files:** `app/workers/search_term_learning_tasks.py`

- [ ] **2.2a** — Extract `_build_and_upsert_patterns(db, measured_recs, tier, organization_id, industry)` helper from current loop (lines 80-165)
- [ ] **2.2b** — Add JOIN to `organizations` in the measured recs query to get `organization_id` + `industry` per rec
- [ ] **2.2c** — Global pass: all recs → tier='global', org='__global__', industry='__all__'
- [ ] **2.2d** — Industry pass: group by `o.industry`, skip if < 3 recs → tier='industry'
- [ ] **2.2e** — Account pass: group by `organization_id`, skip if < 2 recs → tier='account'
- [ ] **2.2f** — Update `ON CONFLICT` from `(pattern)` to `(pattern, learning_tier, organization_id, industry)`
- [ ] **2.2g** — Update `get_scoring_adjustments()` task to accept `organization_id` and `industry` params

---

### Task 2.3 — Tier-Aware Search Term Optimizer Blending
**Why:** Optimizer has `LEARNING_TIER_WEIGHTS` constants but `_apply_learning_adjustments()` only queries global tier. Never blends account/industry patterns.
**Files:** `app/ml/search_term_optimizer.py`

- [ ] **2.3a** — Add `organization_id: str = None` and `industry: str = None` to `SearchTermKeywordOptimizer.__init__()`
- [ ] **2.3b** — Refactor `_apply_learning_adjustments()` to query all three tiers in one query with `OR` conditions
- [ ] **2.3c** — Organize results into `learnings_by_tier = {'global': {}, 'industry': {}, 'account': {}}`
- [ ] **2.3d** — For each search term, blend across tiers using normalized weights: `normalized_weight = TIER_WEIGHTS[tier] / available_weight`
- [ ] **2.3e** — Fallback: no learnings at all → base scores unchanged (same as today)

- [x] **2.1** — DB migration done: `learning_tier`, `organization_id`, `industry` columns on both tables with composite unique + partial indexes
- [x] **2.2** — `search_term_learning_tasks.py`: three-pass extraction (global/industry/account) with `_build_and_upsert_patterns()` helper
- [x] **2.3** — `search_term_optimizer.py`: tier-aware blending with `LEARNING_TIER_WEIGHTS`, queries all tiers, normalized weight blend
- [x] **2.4** — `search_term_tasks.py`: `_resolve_org_context()` per campaign, org_id + industry passed to optimizer
- [x] **2.5** — `change_learning_tasks.py`: three-pass extraction with `_build_and_upsert_change_patterns()`
- [x] **2.6** — `feedback_driven_training.py`: `calculate_sample_weights()` accepts `organization_id` and `industry`
- [ ] **2.7** — Tests: 50/30/20 blend verification, privacy isolation, fallback behavior (`tests/test_search_term_loop.py`)

---

## Phase 3 — High-Value Data Integration ✅ FULLY DONE

All data integration was already built. Fetchers directory created with specialized modules.

- [x] **3.1/3.2** — `app/llm/fetchers/admission_fetcher.py`: `fetch_admit_attribution_google()`, `fetch_keyword_admit_attribution()`, `fetch_search_term_admit_attribution()` + `meta_attribution_fetcher.py` for Meta
- [x] **3.3** — `app/llm/fetchers/call_fetcher.py`: `gclid`, `fbclid`, `fetch_call_attribution_chain()` joining call → CRM via gclid
- [x] **3.4** — `app/llm/fetchers/crm_fetcher.py`: `ben_coverage_status`, `ben_deductible_remaining`, insurance aggregation by campaign
- [x] **3.5** — `app/llm/ga4_fetcher.py`: `GA4DataFetcher` with landing pages, traffic, devices, site search — wired into `insights_generator.py`
- [x] **3.6** — `app/llm/fetchers/geographic_fetcher.py`: geographic performance data

---

## Phase 4 — Query Intelligence ✅ FULLY DONE

- [x] **4.1** — Legacy `query_parser.py` deleted. `insights_generator.py` uses only `SmartQueryParser` and `MetaQueryParser`
- [x] **4.2** — `app/llm/data_budget.py`: `DataBudget` class with token estimation and budget allocation
- [x] **4.3** — `app/llm/conversation_context.py`: multi-turn context memory with `last_data_summary`
- [x] **4.4** — Anomaly detection integrated in `meta_insights.py` (line 797+)

---

## Phase 5 — New Capabilities ✅ FULLY DONE

- [x] **5.1** — `app/llm/fetchers/funnel_fetcher.py`: full-funnel attribution for both Google and Meta
- [x] **5.2** — `app/llm/budget_optimizer.py`: cross-platform budget optimizer with confidence intervals
- [x] **5.3** — `app/llm/rep_data_fetcher.py` + `app/workers/rep_analytics_tasks.py`: rep performance integration
- [x] **5.4** — `app/workers/insight_digest_tasks.py`: weekly digest Celery task registered in `celery_app.py` (Monday 7AM)
- [x] **5.5** — Landing page analysis wired via `ga4_fetcher.py` → `insights_generator.py`
- [x] **5.6** — Insurance-aware campaign optimization in `crm_fetcher.py` + wired into insights

---

## Phase 6 — Architecture Cleanup

---

### Task 6.1 — DB-Driven Facility Registry ✅ DONE
- [x] `facility_registry.py` has `_load_from_database()` method querying `organization_google_ads_accounts` / `organization_meta_ads_accounts` with 15-min TTL cache
- [x] Falls back to hardcoded entries when DB has no rows for a facility (graceful degradation)
- [ ] **6.1 remaining** — Migrate all 15 hardcoded `FacilityMapping` entries into the `facilities` / org account tables so code-deploy is not required for new clients

---

### Task 6.2 — ML Learning Quality Tracker ✅ DONE
- [x] `app/workers/learning_quality_tasks.py` exists

---

## What Actually Needs Doing

Based on the full audit, the codebase is far more complete than the Feb 2026 docs suggested. Genuine remaining work:

| # | Task | File | Status |
|---|------|------|--------|
| A | Write tiered learning tests | `tests/test_search_term_loop.py` | ✅ DONE — 27/27 pass |
| B | Migrate facility entries to DB (enables code-free SaaS onboarding) | `facility_registry.py` + migration `069_link_facilities_to_saas_orgs.py` | ✅ DONE — see below |
| C | Test sample weights change model output | `tests/test_sample_weights.py` | ✅ DONE — 7/7 pass |

**Task B summary:**
- Root cause: `_load_saas_org_from_database()` was anchoring the canonical name on `customer_name` from the ad platform API — unreliable, and required fuzzy matching between Google/Meta account names to group them.
- Fix: use `organizations.name` as the authoritative canonical name. All accounts linked to one org collapse to one `FacilityMapping`. No fuzzy grouping, no display-name dependency.
- `_derive_name_variations(name, slug)` auto-generates: lowercase, no-spaces, hyphenated, slug forms, and initials ("wh" for "Wellness Haven"). No manual alias registration needed for new clients.
- Migration 069 (`069_link_facilities_to_saas_orgs.py`) was deleted — the SaaS org path no longer reads `facilities.organization_id` at all.
- Process for new SaaS client onboarding: (1) create `organizations` row with correct `name` + `slug`, (2) link accounts via `organization_google_ads_accounts`/`organization_meta_ads_accounts`. No migration, no code change needed.

---

### Task 3.1 — Cost-Per-Admit Attribution (Google Ads)
**Why:** Single most important metric in behavioral health. DB has all join keys but they're never used. Analyst says "you spent $12K and got 4 admits" but cannot say "Campaign X = $3,100 per admit."
**Files:** `app/llm/data_fetcher.py`, `app/llm/insights_generator.py`, `app/llm/prompts.py`

- [ ] **3.1a** — Add `fetch_admit_attribution_google()` — joins `crm_enhancement` → `campaign_performance` on `campaign_id`, returns per-campaign: admits, spend, cost_per_admit, leads, lead_to_admit_rate
- [ ] **3.1b** — Add keyword-level attribution: join `crm_enhancement.keyword` → `keyword_performance.keyword_text`
- [ ] **3.1c** — Add search-term-level attribution: join `crm_enhancement.search_term` → `search_term_performance.search_term`
- [ ] **3.1d** — Update `_determine_tables_needed()` to include admission attribution for queries mentioning "admit", "admission", "cost per admit", "CPA", "funnel", "ROI"
- [ ] **3.1e** — Add "Admission Attribution" as available data source in `insights_generator.py`
- [ ] **3.1f** — Add cost-per-admit instructions to `prompts.py` system prompt

---

### Task 3.2 — Cost-Per-Admit Attribution (Meta Ads)
**Files:** `app/llm/meta_data_fetcher.py`, `app/llm/prompts.py`

- [ ] **3.2a** — Add `fetch_admit_attribution()` — joins `power_dialer_leads` → `meta_ads_campaigns` → `meta_ads_insights_daily`, returns per-campaign: admits, spend, cost_per_admit, leads, lead_to_admit_rate
- [ ] **3.2b** — Add ad-level attribution through `meta_ads_ads` → `meta_ads_insights_daily`
- [ ] **3.2c** — Include admit attribution in `_fetch_campaign_performance()` output when data is available
- [ ] **3.2d** — Update Meta analyst system prompt in `prompts.py`

---

### Task 3.3 — GCLID/FBCLID Call Attribution
**Why:** Without click IDs, can't trace a call back to the keyword or ad that triggered it. Breaks the full-funnel chain.
**Files:** `app/llm/data_fetcher.py`, `app/llm/llm_service.py`

- [ ] **3.3a** — Add `gclid`, `fbclid`, `meta_lead_id`, `keyword`, `searchterm`, `landing_page_url`, `tracking_number` to `fetch_call_data()` column list
- [ ] **3.3b** — Add `fetch_call_attribution_chain()` — joins `call_level_data` → `crm_enhancement` via `gclid` to build keyword → call → lead → admit chains
- [ ] **3.3c** — Add call attribution context to `llm_service.py:_format_message_with_context()`
- [ ] **3.3d** — Update `_determine_tables_needed()` for attribution/funnel queries

---

### Task 3.4 — Insurance/B.E.N. Context in CRM Data
**Why:** Data already exists — `crm_enhancement` has denormalized B.E.N. fields. Just not fetched.
**Files:** `app/llm/data_fetcher.py`, `app/llm/prompts.py`

- [ ] **3.4a** — Extend `fetch_crm_data()` to include `ben_coverage_status`, `ben_deductible_remaining`, `ben_oop_remaining`, `ben_copay_amount`
- [ ] **3.4b** — Add insurance aggregation: coverage rate by campaign (% active), avg deductible by campaign, most common denial reason
- [ ] **3.4c** — Add insurance context to `prompts.py` system prompt
- [ ] **3.4d** — Update `_determine_tables_needed()` for insurance/coverage/eligibility/VOB queries

---

### Task 3.5 — GA4 Landing Page Integration
**Why:** 21 GA4 tables in DB, zero are queried by the Analyst. Can't say "your landing page has a 78% bounce rate."
**Files:** New `app/llm/ga4_fetcher.py`, `app/llm/data_fetcher.py`, `app/llm/insights_generator.py`, `app/llm/prompts.py`, `app/llm/llm_service.py`

- [ ] **3.5a** — Create `app/llm/ga4_fetcher.py` with `GA4DataFetcher` class
- [ ] **3.5b** — `fetch_landing_page_performance()` — `ga4_landing_pages_extended` joined to `ga4_property_mapping`: page_path, sessions, bounce_rate, avg_session_duration, conversions, conversion_rate
- [ ] **3.5c** — `fetch_traffic_sources()` — `ga4_traffic_daily`: source, medium, campaign, sessions, engaged_sessions, conversions
- [ ] **3.5d** — `fetch_device_performance()` — `ga4_devices_daily`: device_category, sessions, bounce_rate, conversion_rate
- [ ] **3.5e** — `fetch_site_search()` — `ga4_site_search_daily` on-site search terms (intent signals)
- [ ] **3.5f** — Wire `GA4DataFetcher` into `insights_generator.py`
- [ ] **3.5g** — Update `_determine_tables_needed()` for landing page/bounce/website/traffic/device queries
- [ ] **3.5h** — Add GA4 context formatting to `llm_service.py:_format_message_with_context()`
- [ ] **3.5i** — Add GA4 data docs to `prompts.py` system prompt

---

### Task 3.6 — Geographic Performance Data
**Files:** `app/llm/data_fetcher.py`, `app/llm/llm_service.py`

- [ ] **3.6a** — Add `fetch_geographic_performance()` querying `geographic_performance` table: location, impressions, clicks, cost, conversions, CPA by state/city
- [ ] **3.6b** — Cross-reference with call origin data to identify geographic mismatches
- [ ] **3.6c** — Update `_determine_tables_needed()` for state/city/location/geographic/region queries

---

## Phase 4 — Query Intelligence (Week 5-7)

---

### Task 4.1 — Deprecate Legacy Regex Parser
**Files:** `app/llm/query_parser.py` (delete), `app/llm/insights_generator.py`

- [ ] **4.1a** — Audit all import sites for `QueryParser` (legacy) across codebase
- [ ] **4.1b** — Replace every usage with `SmartQueryParser`
- [ ] **4.1c** — Run accuracy tests (`test_llm_query_accuracy.py`, `test_meta_analyst_accuracy.py`) to verify no regression
- [ ] **4.1d** — Delete `app/llm/query_parser.py`
- [ ] **4.1e** — Clean up imports in `insights_generator.py` and route files

---

### Task 4.2 — Context Window Budget System
**Why:** No token estimation or data relevance scoring. Fetches everything regardless of what was asked.
**Files:** `app/llm/data_fetcher.py`, `app/llm/meta_data_fetcher.py`, `app/llm/insights_generator.py`

- [ ] **4.2a** — Create `DataBudget` class: estimates token count per source (rows × avg_cols × avg_chars ÷ 4)
- [ ] **4.2b** — Set 50K token data budget; allocate proportionally based on query intent
- [ ] **4.2c** — For search terms: pre-aggregate to top-100 by spend + top-100 by conversions + top-50 zero-conversion high-spend instead of 10K raw records
- [ ] **4.2d** — Add relevance scorer in `_determine_tables_needed()` to drop sources that don't match intent
- [ ] **4.2e** — Add truncation warnings to context: "Showing top 100 of 3,400 search terms by spend."
- [ ] **4.2f** — Log actual token usage per data source to identify biggest consumers

---

### Task 4.3 — Multi-Turn Context Memory
**Why:** Follow-up questions lose context. "Show top 10 keywords" then "What about the bottom 5?" — Analyst starts fresh.
**Files:** `app/llm/conversation_context.py`, `app/llm/insights_generator.py`, `app/llm/llm_service.py`

- [ ] **4.3a** — Add `last_data_summary: Optional[Dict]` to `ConversationContext` — compact summary of data returned in previous turn
- [ ] **4.3b** — After each response, generate compact data summary and store in conversation context
- [ ] **4.3c** — When `is_follow_up_query()` detects context-dependent query, inject previous data summary into Claude prompt
- [ ] **4.3d** — Handle pronoun resolution: "those", "them", "the bottom ones", "that campaign" → resolve to entities from previous turn
- [ ] **4.3e** — Add tests for multi-turn scenarios

---

### Task 4.4 — Proactive Anomaly Surfacing in Chat
**Why:** Anomaly detector runs and finds things but chat never mentions them.
**Files:** `app/ml/meta_anomaly_detection.py`, `app/llm/insights_generator.py`, `app/llm/meta_data_fetcher.py`

- [ ] **4.4a** — Add `fetch_recent_anomalies(account_id, days_back=7)` function
- [ ] **4.4b** — In `insights_generator.py`, check for recent anomalies before generating Meta insight
- [ ] **4.4c** — Inject anomalies into Claude context: "We detected a spend spike on Feb 15, 3.2 std devs above normal for Campaign X"
- [ ] **4.4d** — Add similar anomaly checking for Google Ads
- [ ] **4.4e** — Ensure anomalies not repeated across turns in same conversation

---

## Phase 5 — New Capabilities (Week 7-12)

---

### Task 5.1 — Full-Funnel Attribution View
**Depends on:** Tasks 3.1, 3.2, 3.3
**Files:** `app/llm/data_fetcher.py`, `app/llm/meta_data_fetcher.py`, `app/llm/insights_generator.py`, `app/llm/prompts.py`

- [ ] **5.1a** — `fetch_full_funnel()` in `data_fetcher.py`: Google spend/clicks → calls → leads → VOBs → admits, with cost-per-stage
- [ ] **5.1b** — `fetch_full_funnel()` in `meta_data_fetcher.py`: Meta spend/impressions → leads → contacted → VOBs → admits
- [ ] **5.1c** — `generate_funnel_insight()` in `insights_generator.py` — combines both funnels, asks Claude to analyze drop-off
- [ ] **5.1d** — Add funnel-specific system prompt in `prompts.py`
- [ ] **5.1e** — Return funnel visualization data (stage names, counts, conversion rates) for frontend funnel chart
- [ ] **5.1f** — Detect funnel queries in smart parser: "funnel", "full funnel", "end to end", "cost per admit"

---

### Task 5.2 — Cross-Platform Budget Optimizer
**Depends on:** Task 5.1
**Files:** New `app/llm/budget_optimizer.py`, `app/llm/insights_generator.py`, `app/llm/prompts.py`

- [ ] **5.2a** — Create `app/llm/budget_optimizer.py` with `calculate_optimal_budget_split()` using cost-per-admit from both platforms
- [ ] **5.2b** — Include confidence intervals based on sample size
- [ ] **5.2c** — Account for diminishing returns on audience saturation
- [ ] **5.2d** — Add seasonal adjustment (compare to same period last year if data exists)
- [ ] **5.2e** — Wire into `insights_generator.py` — trigger on "budget", "allocate", "split", "how much should I spend"

---

### Task 5.3 — Rep Performance Integration
**Files:** New `app/llm/rep_data_fetcher.py`, `app/llm/insights_generator.py`, `app/llm/prompts.py`

- [ ] **5.3a** — Create `app/llm/rep_data_fetcher.py` with `RepDataFetcher`
- [ ] **5.3b** — `fetch_rep_performance()` — per-rep: calls, leads contacted, VOBs, admits, avg speed-to-call, conversion rate
- [ ] **5.3c** — `fetch_speed_to_call()` — per-campaign: avg time from lead submission to first call attempt
- [ ] **5.3d** — `fetch_rep_coverage_gaps()` — periods with no rep activity, correlation with lead response times
- [ ] **5.3e** — Wire into `insights_generator.py` — trigger on "rep", "follow up", "speed to call", "why did admissions drop"

---

### Task 5.4 — Automated Weekly Insight Digests
**Files:** New `app/workers/insight_digest_tasks.py`, `app/workers/celery_app.py`

- [ ] **5.4a** — Create Celery task `generate_weekly_digest()` per active organization
- [ ] **5.4b** — Digest queries: WoW spend/CPA/admits changes, top/worst campaigns, anomalies, insurance coverage rate trends, speed-to-call changes
- [ ] **5.4c** — Use Claude to generate 5-7 bullet point natural language summary of most significant findings
- [ ] **5.4d** — Store digest in `notifications` table with `notification_type='weekly_digest'`
- [ ] **5.4e** — Register Celery Beat schedule: Monday mornings 7 AM per active org
- [ ] **5.4f** — Send via SES email using existing `FROM_EMAIL=noreply@clarionlabs.ai` infrastructure
- [ ] **5.4g** — Add daily variant for high-spend accounts (>$5K/week) that flags unusual changes

---

### Task 5.5 — Landing Page Performance Analysis
**Depends on:** Task 3.5
**Files:** `app/llm/ga4_fetcher.py`, `app/llm/data_fetcher.py`, `app/llm/insights_generator.py`, `app/llm/prompts.py`

- [ ] **5.5a** — Add `fetch_landing_page_attribution()` — joins `ga4_landing_pages_extended` → `crm_enhancement.landing_page_url` for page-to-admit rates
- [ ] **5.5b** — Create landing page analysis prompt: identify high-bounce/low-conversion pages, recommend redirects
- [ ] **5.5c** — Trigger on "landing page", "bounce rate", "which page converts", "website performance"
- [ ] **5.5d** — Include device breakdown per landing page (mobile vs desktop gaps)

---

### Task 5.6 — Insurance-Aware Campaign Optimization
**Depends on:** Task 3.4
**Files:** `app/llm/data_fetcher.py`, `app/llm/meta_data_fetcher.py`, `app/llm/insights_generator.py`, `app/llm/prompts.py`

- [ ] **5.6a** — `fetch_insurance_by_campaign()` — groups `crm_enhancement` by `campaign_id`: coverage_rate, avg_deductible, avg_oop, admit_rate_insured vs uninsured
- [ ] **5.6b** — Add insurance-campaign correlation to cross-platform comparison endpoint
- [ ] **5.6c** — Create insurance optimization prompt: pause campaigns with <30% coverage rate, add qualifiers to landing pages
- [ ] **5.6d** — Trigger on "insurance", "coverage", "eligibility by campaign"

---

## Phase 6 — Architecture Cleanup (Ongoing)

---

### Task 6.1 — DB-Driven Facility Registry
**Why:** Every new SaaS client requires a code change + deploy. Data is in the DB already.
**Files:** `app/llm/facility_registry.py`, new Alembic migration

- [ ] **6.1a** — Modify `FacilityRegistry` to query `facilities` + `organization_google_ads_accounts` + `organization_meta_ads_accounts` at runtime
- [ ] **6.1b** — Add 15-minute TTL cache so DB isn't hit per query
- [ ] **6.1c** — Keep fuzzy matching logic — just source data from DB instead of Python dicts
- [ ] **6.1d** — Migrate existing 14 hardcoded facility mappings into the DB tables
- [ ] **6.1e** — Create Alembic migration to seed any missing mappings
- [ ] **6.1f** — Delete hardcoded registry entries from `facility_registry.py` once DB-driven version verified

---

### Task 6.2 — ML Learning Quality Tracker
**Files:** New Celery task, new Alembic migration, new API endpoint

- [ ] **6.2a** — Weekly Celery task `evaluate_learning_quality()`: acceptance rate this month vs last month, avg impact score this month vs last month
- [ ] **6.2b** — Store metrics in new `ml_learning_quality_metrics` table: period, acceptance_rate, avg_impact_score, pattern_count, degradation_detected
- [ ] **6.2c** — If both metrics decline for 2 consecutive weeks → create alert in `notifications` table
- [ ] **6.2d** — Expose via API endpoint for admin dashboard

---

### Task 6.3 — Recommendation Combination Learning
**Files:** Alembic migration, `app/ml/feedback_driven_training.py`, `app/routes/call_analysis_api.py`

- [ ] **6.3a** — Add `recommendation_group_id` to `recommendation_feedback` table
- [ ] **6.3b** — When multiple recommendations generated in same conversation, assign same group ID
- [ ] **6.3c** — Add group-level outcome measurement to feedback loop learner
- [ ] **6.3d** — Store combination patterns in `ml_change_learnings` with `combination` flag

---

### Task 6.4 — Decompose Large Files
**Files:** `app/llm/insights_generator.py` (106KB), `app/llm/data_fetcher.py` (84KB), `app/llm/meta_data_fetcher.py` (48KB)

- [ ] **6.4a** — Split `insights_generator.py` → `google_insights.py`, `meta_insights.py`, `cross_platform_insights.py`, `context_builder.py` (keep thin facade)
- [ ] **6.4b** — Split `data_fetcher.py` → `fetchers/campaign_fetcher.py`, `keyword_fetcher.py`, `call_fetcher.py`, `crm_fetcher.py`, `search_term_fetcher.py`
- [ ] **6.4c** — Split `meta_data_fetcher.py` → `fetchers/meta_campaign_fetcher.py`, `meta_creative_fetcher.py`, `meta_demographics_fetcher.py`
- [ ] **6.4d** — Verify all imports resolve after split
- [ ] **6.4e** — Run all tests to confirm no regression

---

### Task 6.5 — Singleton DI for Testing
**Files:** `app/llm/llm_service.py`, `app/llm/embedding_service.py`, `app/llm/facility_registry.py`, `app/llm/cost_monitoring.py`

- [ ] **6.5a** — Add optional constructor injection to `ClaudeService`: `def __init__(self, client=None, model=None)`
- [ ] **6.5b** — Same for `EmbeddingService`
- [ ] **6.5c** — Same for `FacilityRegistry`
- [ ] **6.5d** — Same for `CostMonitor`
- [ ] **6.5e** — Add `reset()` class method to each singleton for test teardown

---

## Progress Summary

| Phase | Status | Remaining |
|-------|--------|-----------|
| Phase 1: Fix Broken | ✅ Done (minor fix applied: org_id pass-through in proven_patterns) | Write test 1.1e |
| Phase 2: Tiered Learning (50/30/20) | ✅ Done | Write tiered learning tests (2.7) |
| Phase 3: Data Integration | ✅ Done | — |
| Phase 4: Query Intelligence | ✅ Done | — |
| Phase 5: New Capabilities | ✅ Done | — |
| Phase 6: Architecture | 🔶 Partial | DB-migrate 15 hardcoded facility entries |

**Only real work remaining:** 3 items — tiered learning tests, sample weight test, and facility DB migration.

---

*Last updated: 2026-03-04*
