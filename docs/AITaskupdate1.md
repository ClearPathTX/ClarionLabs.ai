# AI Analyst — Task Update 1

> **Purpose:** Complete task breakdown for every improvement identified in `AIimprovements.md`.
> Each task includes what to do, which files to touch, and why it matters.
> **Created:** 2026-02-19
> **Source:** AIimprovements.md analysis + verified file state audit

---

## Phase 1: Fix What's Broken (1-2 weeks)

These are features that exist in the codebase but silently do nothing. Fixing them requires minimal new code — mostly wiring existing pieces together.

---

### Task 1.1 — Apply ML Sample Weights to Model Training

**Why:** The entire feedback loop (Stage 3) is a no-op. The system detects changes, extracts patterns, calculates sample weights with a 50/30/20 tier blend (account/industry/global) — then passes `None` to `model.train()`. The models never learn from feedback. Every training run produces the same result regardless of what the feedback system has learned.

**Current state:**
- `app/ml/feedback_driven_training.py:301-306` — calls `model.train(df, test_size=0.2)` with no weights
- `app/ml/call_prediction.py:265` — `train()` signature: `train(df, test_size=0.2, random_state=42)` — no `sample_weight` param
- XGBoost and LightGBM both natively support `sample_weight` in `.fit()`

**Tasks:**

- [ ] **1.1a** — Add `sample_weights: Optional[np.ndarray] = None` parameter to `CallPredictionModel.train()` in `app/ml/call_prediction.py`
- [ ] **1.1b** — Pass `sample_weight=sample_weights` to `xgb_model.fit()` and `lgb_model.fit()` inside `train()` when provided
- [ ] **1.1c** — Update `feedback_driven_training.py:301-306` to pass the calculated weights: `metrics = model.train(df, test_size=0.2, sample_weights=sample_weights)`
- [ ] **1.1d** — Add logging to confirm weights are applied: log min/max/mean of weights array and number of weighted vs unweighted samples
- [ ] **1.1e** — Write a test that trains with synthetic weights and verifies the model output differs from unweighted training

**Files:** `app/ml/call_prediction.py`, `app/ml/feedback_driven_training.py`
**Effort:** 2 days

---

### Task 1.2 — Feed Proven Learnings Into Claude Prompts

**Why:** The `ml_change_learnings` and `search_term_learnings` tables contain proven patterns extracted from real outcomes (e.g., "pausing zero-conversion keywords for Forward Recovery improved CPA by 15%"). But `chat_analysis()` in `call_analysis_api.py` sends raw data to Claude with no historical context. Claude generates recommendations from scratch every time, ignoring months of accumulated evidence.

**Current state:**
- `app/routes/call_analysis_api.py:313` — `chat_analysis()` fetches data and sends directly to Claude
- `ml_change_learnings` and `search_term_learnings` tables are populated daily by Celery tasks
- Neither table is queried in any LLM route

**Tasks:**

- [ ] **1.2a** — Create helper function `fetch_proven_patterns(db, organization_id, industry)` that queries `ml_change_learnings` and `search_term_learnings` for the top 10 highest-confidence patterns (account-level first, then industry, then global)
- [ ] **1.2b** — Add a "Proven Patterns" section template to `app/llm/prompts.py`:
  ```
  ## Proven Patterns for This Account
  - [pattern_description] (confidence: [high/medium], samples: [N])
  ```
- [ ] **1.2c** — In `call_analysis_api.py:chat_analysis()`, call `fetch_proven_patterns()` before the Claude call and inject results into the system prompt
- [ ] **1.2d** — Add the same injection to `app/routes/meta_analyst_api.py` smart insight endpoints so Meta analysis also benefits
- [ ] **1.2e** — Add the same injection to `app/routes/llm_api.py` Google Ads insight endpoints
- [ ] **1.2f** — Log which patterns were injected per request for debugging and pattern effectiveness tracking

**Files:** `app/routes/call_analysis_api.py`, `app/routes/meta_analyst_api.py`, `app/routes/llm_api.py`, `app/llm/prompts.py`
**Effort:** 2 days

---

### Task 1.3 — Wire Search Term Scoring Adjustments

**Why:** `get_scoring_adjustments()` in `search_term_optimizer.py` calculates accuracy_factor, confidence_boost, and weight_factor for search terms based on learned patterns. But `_apply_learning_adjustments()` (line 425) is the only consumer, and it's called within `score_keyword_opportunities()` (line 309). The recommendation generation pipeline in `call_analysis_api.py` does NOT call `score_keyword_opportunities()` — it generates search term recommendations through Claude without the optimizer's scoring.

**Current state:**
- `app/ml/search_term_optimizer.py:425-552` — `_apply_learning_adjustments()` applies tiered learnings
- `app/ml/search_term_optimizer.py:309` — called within `score_keyword_opportunities()`
- `app/routes/call_analysis_api.py` — generates recommendations via Claude, not via the optimizer

**Tasks:**

- [ ] **1.3a** — In `call_analysis_api.py`, when generating search term recommendations, call `SearchTermKeywordOptimizer.score_keyword_opportunities()` to get learning-adjusted scores
- [ ] **1.3b** — Include the optimizer's top recommendations (with learning-adjusted scores) as additional context for Claude: "The ML system has scored these search terms based on historical patterns: [term]: [score], [term]: [score]"
- [ ] **1.3c** — Verify `_apply_learning_adjustments()` is working correctly by adding a debug log that shows before/after scores for at least 3 terms

**Files:** `app/routes/call_analysis_api.py`, `app/ml/search_term_optimizer.py`
**Effort:** 1 day

---

## Phase 2: High-Value Data Integration (2-4 weeks)

The Analyst queries ~17 of 128 tables. These tasks wire in the highest-value missing data. Each one enables a category of questions the Analyst currently cannot answer.

---

### Task 2.1 — Cost-Per-Admit Attribution (Google Ads)

**Why:** Cost-per-admit is the single most important metric in behavioral health marketing. The database has all the join keys (`crm_enhancement.campaign_id` → `campaign_performance.campaign_id`), but the code fetches admits and spend separately and never joins them. The Analyst can tell you "you spent $12K" and "you got 4 admits" but cannot say "Campaign X cost $3,100 per admission."

**Current state:**
- `app/llm/data_fetcher.py:1083-1124` — `fetch_crm_data()` returns aggregated counts only (total leads, total admitted, etc.)
- `crm_enhancement.campaign_id` (BigInteger) joins to `campaign_performance.campaign_id`
- `crm_enhancement.admitted` boolean exists

**Tasks:**

- [ ] **2.1a** — Add `fetch_admit_attribution_google()` method to `app/llm/data_fetcher.py` that joins `crm_enhancement` to `campaign_performance` on `campaign_id` and returns per-campaign: admits, spend, cost_per_admit, leads, lead_to_admit_rate
- [ ] **2.1b** — Add keyword-level attribution: join `crm_enhancement.keyword` to `keyword_performance.keyword_text` to get cost-per-admit by keyword
- [ ] **2.1c** — Add search-term-level attribution: join `crm_enhancement.search_term` to `search_term_performance.search_term` for search-term-to-admit mapping
- [ ] **2.1d** — Update `_determine_tables_needed()` in `data_fetcher.py` to include admission attribution when the query mentions "admit", "admission", "cost per admit", "CPA", "funnel", or "ROI"
- [ ] **2.1e** — Add "Admission Attribution" as an available data source in `insights_generator.py` context builder
- [ ] **2.1f** — Add cost-per-admit analysis instructions to `app/llm/prompts.py` system prompt

**Files:** `app/llm/data_fetcher.py`, `app/llm/insights_generator.py`, `app/llm/prompts.py`
**Effort:** 1 week

---

### Task 2.2 — Cost-Per-Admit Attribution (Meta Ads)

**Why:** Same critical metric, different join path. Meta leads come through `power_dialer_leads` (9.6K rows) which has `campaign_id` and `ad_id` that join to Meta tables. Currently `meta_data_fetcher.py` has zero attribution methods.

**Current state:**
- `app/llm/meta_data_fetcher.py` — confirmed: no admit attribution methods exist
- `power_dialer_leads.campaign_id` (String) joins to `meta_ads_campaigns.campaign_id`
- `power_dialer_leads.ad_id` joins to `meta_ads_ads.ad_id`
- `power_dialer_leads.admitted` boolean exists

**Tasks:**

- [ ] **2.2a** — Add `fetch_admit_attribution()` method to `app/llm/meta_data_fetcher.py` that joins `power_dialer_leads` → `meta_ads_campaigns` → `meta_ads_insights_daily` and returns per-campaign: admits, spend, cost_per_admit, leads, lead_to_admit_rate
- [ ] **2.2b** — Add ad-level attribution: join through `meta_ads_ads` → `meta_ads_insights_daily` for per-ad cost-per-admit
- [ ] **2.2c** — Include admit attribution in `_fetch_campaign_performance()` output when data is available
- [ ] **2.2d** — Update Meta analyst system prompt in `prompts.py` with cost-per-admit instructions

**Files:** `app/llm/meta_data_fetcher.py`, `app/llm/prompts.py`
**Effort:** 3 days

---

### Task 2.3 — GCLID/FBCLID Call Attribution

**Why:** Without click IDs in the call data, the Analyst cannot trace a specific call back to the Google click or Meta ad that triggered it. This breaks the full-funnel attribution chain: keyword → click → call → lead → admit.

**Current state:**
- `app/llm/data_fetcher.py:933-946` — call data fetch extracts `call_id, campaign_id, call_datetime, call_duration_seconds, call_outcome, caller_gender, caller_age, city, state` — no `gclid` or `fbclid`
- `call_level_data` table has `gclid`, `fbclid`, `meta_lead_id`, `keyword`, `searchterm`, `landing_page_url`, `tracking_number` columns

**Tasks:**

- [ ] **2.3a** — Add `gclid`, `fbclid`, `meta_lead_id`, `keyword`, `searchterm`, `landing_page_url`, `tracking_number` to the column list in `fetch_call_data()` in `data_fetcher.py`
- [ ] **2.3b** — Add a `fetch_call_attribution_chain()` method that joins `call_level_data` → `crm_enhancement` via `gclid` to build: keyword → click → call → lead → admit chains
- [ ] **2.3c** — Add call attribution context to the data formatting in `llm_service.py:_format_message_with_context()` so Claude can reference specific attribution chains
- [ ] **2.3d** — Update `_determine_tables_needed()` to fetch call attribution when query mentions "attribution", "funnel", "which keyword generated calls", or "call source"

**Files:** `app/llm/data_fetcher.py`, `app/llm/llm_service.py`
**Effort:** 3 days

---

### Task 2.4 — Insurance/B.E.N. Context in CRM Data

**Why:** Insurance is a top-3 barrier to admission in behavioral health. The data already exists — `crm_enhancement` has denormalized B.E.N. fields (`ben_coverage_status`, `ben_deductible_remaining`, `ben_oop_remaining`, `ben_copay_amount`). The Analyst just doesn't fetch them.

**Current state:**
- `app/llm/data_fetcher.py:1083-1124` — `fetch_crm_data()` returns lead counts, status breakdowns, VOB rates — no insurance fields
- `crm_enhancement` has denormalized B.E.N. fields already available (no additional joins needed)

**Tasks:**

- [ ] **2.4a** — Extend `fetch_crm_data()` in `data_fetcher.py` to include `ben_coverage_status`, `ben_deductible_remaining`, `ben_oop_remaining`, `ben_copay_amount` in the query
- [ ] **2.4b** — Add insurance aggregation: coverage rate by campaign (% active), average deductible by campaign, most common denial reason
- [ ] **2.4c** — Add insurance context to system prompts in `prompts.py` — teach Claude how to interpret coverage status, deductible levels, and their impact on admission likelihood
- [ ] **2.4d** — Update `_determine_tables_needed()` to include insurance data when query mentions "insurance", "coverage", "eligibility", "deductible", "VOB", "verification"

**Files:** `app/llm/data_fetcher.py`, `app/llm/prompts.py`
**Effort:** 2 days

---

### Task 2.5 — GA4 Landing Page Integration

**Why:** The Analyst can tell you "clicks are down" but cannot say "your landing page has a 78% bounce rate and 12-second average session." There are 21 GA4 tables in the database with website behavior data that the Analyst completely ignores.

**Current state:**
- Zero GA4 tables are queried by any LLM module
- `ga4_landing_pages_extended` (~10K rows) — landing page performance
- `ga4_traffic_daily` (~50K rows) — traffic by source/medium/campaign
- `ga4_google_ads_daily` (~20K rows) — GA4's view of Google Ads
- `ga4_property_mapping.google_ads_customer_id` links GA4 to Google Ads

**Tasks:**

- [ ] **2.5a** — Create `app/llm/ga4_fetcher.py` with a `GA4DataFetcher` class
- [ ] **2.5b** — Implement `fetch_landing_page_performance()` — query `ga4_landing_pages_extended` joined to `ga4_property_mapping` for: page_path, sessions, bounce_rate, avg_session_duration, conversions, conversion_rate
- [ ] **2.5c** — Implement `fetch_traffic_sources()` — query `ga4_traffic_daily` for: source, medium, campaign, sessions, engaged_sessions, conversions
- [ ] **2.5d** — Implement `fetch_device_performance()` — query `ga4_devices_daily` for: device_category, sessions, bounce_rate, conversion_rate (mobile vs desktop gaps)
- [ ] **2.5e** — Implement `fetch_site_search()` — query `ga4_site_search_daily` for on-site search terms (intent signals)
- [ ] **2.5f** — Wire `GA4DataFetcher` into `insights_generator.py` as an available data source
- [ ] **2.5g** — Update `_determine_tables_needed()` in `data_fetcher.py` to include GA4 tables when query mentions "landing page", "bounce rate", "website", "traffic", "session", "device"
- [ ] **2.5h** — Add GA4 data documentation to system prompts in `prompts.py`
- [ ] **2.5i** — Add GA4 context formatting to `llm_service.py:_format_message_with_context()`

**Files:** New `app/llm/ga4_fetcher.py`, `app/llm/data_fetcher.py`, `app/llm/insights_generator.py`, `app/llm/prompts.py`, `app/llm/llm_service.py`
**Effort:** 1 week

---

### Task 2.6 — Geographic Performance Data

**Why:** The `geographic_performance` table has impression/click/cost/conversion data by location for Google Ads. The Analyst can only see call origin (city/state from calls) but cannot say "You're spending $5K/month in Texas but getting zero admissions from Texas."

**Current state:**
- `app/llm/data_fetcher.py:861-922` — geographic analysis limited to call origin city/state
- `geographic_performance` table exists with location-level Google Ads metrics

**Tasks:**

- [ ] **2.6a** — Add `fetch_geographic_performance()` method to `data_fetcher.py` querying `geographic_performance` table: location, impressions, clicks, cost, conversions, CPA by state/city
- [ ] **2.6b** — Cross-reference with call origin data to identify geographic mismatches (spending in states that don't produce calls/admits)
- [ ] **2.6c** — Update `_determine_tables_needed()` to include geographic data when query mentions "state", "city", "location", "geographic", "region", "where"
- [ ] **2.6d** — Add geographic context formatting to `llm_service.py`

**Files:** `app/llm/data_fetcher.py`, `app/llm/llm_service.py`
**Effort:** 3 days

---

## Phase 3: Query Intelligence Improvements (2-4 weeks)

These tasks make the Analyst smarter about how it processes queries and manages data.

---

### Task 3.1 — Deprecate Legacy Regex Parser

**Why:** Two parsers exist: `query_parser.py` (36KB of regex) and `smart_query_parser.py` (Claude-powered, 95%+ accuracy). The legacy parser adds maintenance burden, has hardcoded campaign/account dictionaries, and silently guesses wrong instead of asking for clarification.

**Current state:**
- `app/llm/query_parser.py` — confirmed legacy regex parser with hardcoded `KNOWN_CAMPAIGNS` and `KNOWN_ACCOUNTS` dicts
- `app/llm/smart_query_parser.py` — Claude-powered, handles all cases, returns clarification questions when uncertain
- `insights_generator.py` imports both parsers

**Tasks:**

- [ ] **3.1a** — Audit all import sites for `QueryParser` (from `query_parser.py`) across the codebase
- [ ] **3.1b** — Replace every `QueryParser` usage with `SmartQueryParser` — ensure the smart parser handles all edge cases the regex parser covered
- [ ] **3.1c** — Run the existing accuracy tests (`test_llm_query_accuracy.py`, `test_meta_analyst_accuracy.py`) to verify no regression
- [ ] **3.1d** — Remove `app/llm/query_parser.py` entirely
- [ ] **3.1e** — Update any imports in `insights_generator.py` and route files

**Files:** `app/llm/query_parser.py` (delete), `app/llm/insights_generator.py`, any route files importing the legacy parser
**Effort:** 1 day

---

### Task 3.2 — Context Window Budget System

**Why:** For large accounts (3.7M row `search_term_performance` table), fetching 10,000 records can blow the context window or waste tokens on irrelevant data. There's no prioritization — the Analyst fetches everything it can regardless of what the user actually asked.

**Current state:**
- `data_fetcher.py` limits: calls 10K, search terms 10K, ad groups 1K, ads 1K, changes 200
- No token estimation or data relevance scoring
- No truncation strategy beyond hard limits

**Tasks:**

- [ ] **3.2a** — Create a `DataBudget` class that estimates token count per data source (rough formula: rows × avg_columns × avg_chars_per_field ÷ 4 tokens per word)
- [ ] **3.2b** — Set a total data budget (e.g., 50K tokens out of the ~100K context window) and allocate proportionally based on query intent
- [ ] **3.2c** — For search terms: pre-aggregate to top-100 by spend + top-100 by conversions + top-50 zero-conversion high-spend (wasteful) instead of 10K raw records
- [ ] **3.2d** — Add a relevance scorer in `_determine_tables_needed()` that drops data sources that don't match query intent (e.g., skip keyword data for campaign-level questions)
- [ ] **3.2e** — Add truncation warnings to the context when data is cut: "Note: Showing top 100 of 3,400 search terms by spend. Ask for more detail on specific terms."
- [ ] **3.2f** — Log actual token usage per data source to identify the biggest consumers

**Files:** `app/llm/data_fetcher.py`, `app/llm/meta_data_fetcher.py`, `app/llm/insights_generator.py`
**Effort:** 3 days

---

### Task 3.3 — Multi-Turn Context Memory

**Why:** Follow-up questions lose context. If the user asks "Show top 10 keywords" then "What about the bottom 5?" — the Analyst doesn't remember which keywords were shown. The conversation context stores parsed query parameters (facility, dates, intent) but not the actual data returned.

**Current state:**
- `app/llm/conversation_context.py` — `ConversationContext` stores: `last_facilities`, `last_account_ids`, `last_date_range`, `last_metrics`, `last_intent`
- Does NOT store: which keywords were discussed, which ads, comparison baselines, applied filters, actual data summaries

**Tasks:**

- [ ] **3.3a** — Add `last_data_summary: Optional[Dict]` to `ConversationContext` dataclass — a compact summary of the data returned in the previous turn (e.g., "10 keywords shown: [keyword1, keyword2, ...]", "comparison baseline: last month CPA was $45")
- [ ] **3.3b** — After each Analyst response, generate a compact data summary and store it in the conversation context
- [ ] **3.3c** — When `is_follow_up_query()` detects a context-dependent query, inject the previous data summary into the Claude prompt: "In the previous response, the following data was shown: [summary]"
- [ ] **3.3d** — Handle pronoun resolution: "those", "them", "the bottom ones", "that campaign" should resolve to entities from the previous turn
- [ ] **3.3e** — Add tests for multi-turn scenarios: show data → ask follow-up → verify context carried

**Files:** `app/llm/conversation_context.py`, `app/llm/insights_generator.py`, `app/llm/llm_service.py`
**Effort:** 3 days

---

### Task 3.4 — Proactive Anomaly Surfacing in Chat

**Why:** The anomaly detector (`meta_anomaly_detection.py`) runs Isolation Forest and detects spend spikes, CPL anomalies, etc. — but the results are only available via direct API call. The chat never mentions detected anomalies, even when they're directly relevant to the user's question.

**Current state:**
- `app/ml/meta_anomaly_detection.py` — `MetaAnomalyDetector` using Isolation Forest, queries `meta_ads_insights_daily`
- Anomalies are detected but not surfaced in chat context
- No integration between anomaly detector and `insights_generator.py`

**Tasks:**

- [ ] **3.4a** — Add `fetch_recent_anomalies(account_id, days_back=7)` function that queries the anomaly detection results for the queried account
- [ ] **3.4b** — In `insights_generator.py`, before generating a Meta insight, check for recent anomalies on the queried account(s)
- [ ] **3.4c** — If anomalies found, inject them into the Claude context: "Note: We detected a spend spike on Feb 15 that was 3.2 standard deviations above normal for Campaign X."
- [ ] **3.4d** — Add similar anomaly checking for Google Ads if an anomaly detector exists or can be adapted
- [ ] **3.4e** — Ensure anomalies are not repeated across turns in the same conversation

**Files:** `app/ml/meta_anomaly_detection.py`, `app/llm/insights_generator.py`, `app/llm/meta_data_fetcher.py`
**Effort:** 2 days

---

## Phase 4: New Capabilities (4-8 weeks)

These tasks add entirely new analysis capabilities built on top of Phase 2 data integrations.

---

### Task 4.1 — Full-Funnel Attribution View

**Why:** The most valuable question a facility can ask is "Show me the full funnel" — from ad spend to clicks to calls to leads to VOBs to admissions, with cost at each stage, across both Google and Meta. This requires the joins from Tasks 2.1, 2.2, and 2.3.

**Depends on:** Tasks 2.1, 2.2, 2.3

**Tasks:**

- [ ] **4.1a** — Create `fetch_full_funnel()` method in `data_fetcher.py` that combines: Google Ads spend/clicks → calls (via CTM) → leads (via CRM) → VOBs → admits, with cost-per-stage
- [ ] **4.1b** — Create equivalent `fetch_full_funnel()` in `meta_data_fetcher.py`: Meta spend/impressions → leads (via power_dialer_leads) → contacted → VOBs → admits
- [ ] **4.1c** — Create `generate_funnel_insight()` in `insights_generator.py` that combines both funnels and asks Claude to analyze drop-off points
- [ ] **4.1d** — Add a funnel-specific system prompt in `prompts.py` that teaches Claude to identify the biggest drop-off and recommend improvements
- [ ] **4.1e** — Add funnel visualization data to the response (stage names, counts, conversion rates) so the frontend can render a funnel chart
- [ ] **4.1f** — Detect funnel queries in the smart parser: "funnel", "full funnel", "end to end", "from click to admit", "cost per admit"

**Files:** `app/llm/data_fetcher.py`, `app/llm/meta_data_fetcher.py`, `app/llm/insights_generator.py`, `app/llm/prompts.py`, `app/llm/smart_query_parser.py`
**Effort:** 2 weeks

---

### Task 4.2 — Cross-Platform Budget Optimizer

**Why:** With full-funnel data from both platforms, the Analyst can answer "How should I split $20K between Google and Meta?" based on actual cost-per-admit, not just cost-per-lead. This is the highest-ROI recommendation the system can make.

**Depends on:** Task 4.1

**Tasks:**

- [ ] **4.2a** — Create `calculate_optimal_budget_split()` in a new `app/llm/budget_optimizer.py` that takes total budget + cost-per-admit from both platforms and recommends allocation
- [ ] **4.2b** — Include confidence intervals based on sample size (e.g., "72% confidence based on 11 admits")
- [ ] **4.2c** — Account for diminishing returns — doubling Meta budget won't double admits if the audience is saturated
- [ ] **4.2d** — Add seasonal adjustment by comparing current period to same period last year (if data exists)
- [ ] **4.2e** — Wire into `insights_generator.py` as a new insight type triggered by "budget", "allocate", "split", "how much should I spend"
- [ ] **4.2f** — Add budget optimizer prompt to `prompts.py` with clear instructions on presenting confidence levels and caveats

**Files:** New `app/llm/budget_optimizer.py`, `app/llm/insights_generator.py`, `app/llm/prompts.py`, `app/llm/smart_query_parser.py`
**Effort:** 1 week

---

### Task 4.3 — Rep Performance Integration

**Why:** Marketing and sales are connected. If leads aren't being called back quickly, even the best campaigns will show poor admission rates. The Power Dialer has 8 tables tracking rep activity that the Analyst ignores. Correlating speed-to-call with admission rate would surface actionable operational insights.

**Current state:**
- `rep_dialer_sessions`, `rep_active_calls`, `rep_session_events`, `rep_daily_stats`, `dialer_call_attempts`, `facility_rep_assignments` — all untouched
- No rep data in any LLM module

**Tasks:**

- [ ] **4.3a** — Create `app/llm/rep_data_fetcher.py` with a `RepDataFetcher` class
- [ ] **4.3b** — Implement `fetch_rep_performance()` — per-rep: calls made, leads contacted, VOBs completed, admits, avg speed-to-call, conversion rate
- [ ] **4.3c** — Implement `fetch_speed_to_call()` — per-campaign: avg time from lead submission to first call attempt
- [ ] **4.3d** — Implement `fetch_rep_coverage_gaps()` — identify periods with no rep activity (PTO, after-hours) and correlate with lead response times
- [ ] **4.3e** — Wire into `insights_generator.py` — trigger on queries about "rep", "follow up", "speed to call", "response time", "why did admissions drop"
- [ ] **4.3f** — Add rep performance context to `prompts.py` system prompt

**Files:** New `app/llm/rep_data_fetcher.py`, `app/llm/insights_generator.py`, `app/llm/prompts.py`
**Effort:** 1 week

---

### Task 4.4 — Automated Insight Digests

**Why:** Instead of waiting for users to ask questions, the system should proactively generate weekly digests highlighting significant changes, wins, problems, and opportunities. This catches issues users don't know to ask about.

**Tasks:**

- [ ] **4.4a** — Create `app/workers/insight_digest_tasks.py` with a Celery task `generate_weekly_digest()`
- [ ] **4.4b** — The digest should query: week-over-week spend/CPA/admits changes, top-performing and worst-performing campaigns, anomalies detected, insurance coverage rate trends, speed-to-call changes
- [ ] **4.4c** — Use Claude to generate a natural language summary of the most significant findings (limit to 5-7 bullet points)
- [ ] **4.4d** — Store digest in the `notifications` table with `notification_type='weekly_digest'`
- [ ] **4.4e** — Register the Celery Beat schedule: run Monday mornings at 7 AM for each active organization
- [ ] **4.4f** — Optionally send the digest via email using the existing SES/SMTP infrastructure (`FROM_EMAIL=noreply@clarionlabs.ai`)
- [ ] **4.4g** — Add a daily variant for high-spend accounts (>$5K/week) that flags anything unusual

**Files:** New `app/workers/insight_digest_tasks.py`, `app/workers/celery_app.py`, existing notification models
**Effort:** 1 week

---

### Task 4.5 — Landing Page Performance Analysis

**Why:** With GA4 data (Task 2.5), the Analyst can identify which landing pages convert best and which are wasting traffic. Join GA4 landing page data to CRM admission data for true landing-page-to-admit attribution.

**Depends on:** Task 2.5

**Tasks:**

- [ ] **4.5a** — Add `fetch_landing_page_attribution()` method that joins `ga4_landing_pages_extended` → `crm_enhancement.landing_page_url` for landing-page-to-admit rates
- [ ] **4.5b** — Create a landing page analysis prompt that teaches Claude to identify high-bounce/low-conversion pages and recommend redirects or improvements
- [ ] **4.5c** — Wire into `insights_generator.py` — trigger on "landing page", "bounce rate", "which page converts", "website performance"
- [ ] **4.5d** — Include device breakdown per landing page (mobile vs desktop conversion gaps)

**Files:** `app/llm/ga4_fetcher.py`, `app/llm/data_fetcher.py`, `app/llm/insights_generator.py`, `app/llm/prompts.py`
**Effort:** 3 days

---

### Task 4.6 — Insurance-Aware Campaign Optimization

**Why:** With B.E.N. data (Task 2.4), the Analyst can identify which campaigns produce leads with usable insurance vs leads that will never convert due to coverage issues. This saves marketing budget by redirecting spend away from campaigns that attract uninsured leads.

**Depends on:** Task 2.4

**Tasks:**

- [ ] **4.6a** — Create `fetch_insurance_by_campaign()` that groups `crm_enhancement` by `campaign_id` and returns: coverage_rate, avg_deductible, avg_oop_remaining, admit_rate_insured vs admit_rate_uninsured
- [ ] **4.6b** — Add insurance-campaign correlation to the cross-platform comparison endpoint
- [ ] **4.6c** — Create an insurance optimization prompt that teaches Claude to recommend: pausing campaigns with <30% coverage rate, adding insurance qualifiers to landing pages, shifting budget to high-coverage campaigns
- [ ] **4.6d** — Wire into `insights_generator.py` — trigger on "insurance", "coverage", "eligibility by campaign", "which campaigns have insured leads"

**Files:** `app/llm/data_fetcher.py`, `app/llm/meta_data_fetcher.py`, `app/llm/insights_generator.py`, `app/llm/prompts.py`
**Effort:** 3 days

---

## Phase 5: Architecture Cleanup (Ongoing)

These tasks improve maintainability, performance, and testability without changing behavior.

---

### Task 5.1 — Decompose Large Files

**Why:** Three files are too large to navigate or modify safely. `insights_generator.py` at 106KB, `data_fetcher.py` at 84KB, and `meta_data_fetcher.py` at 48KB. Splitting them makes changes safer and reviews faster.

**Tasks:**

- [ ] **5.1a** — Split `insights_generator.py` into:
  - `app/llm/google_insights.py` — Google Ads insight generation
  - `app/llm/meta_insights.py` — Meta Ads insight generation
  - `app/llm/cross_platform_insights.py` — cross-platform comparison
  - `app/llm/context_builder.py` — shared context building logic
  - Keep `insights_generator.py` as a thin facade that imports and delegates
- [ ] **5.1b** — Split `data_fetcher.py` into:
  - `app/llm/fetchers/campaign_fetcher.py`
  - `app/llm/fetchers/keyword_fetcher.py`
  - `app/llm/fetchers/call_fetcher.py`
  - `app/llm/fetchers/crm_fetcher.py`
  - `app/llm/fetchers/search_term_fetcher.py`
  - Keep `data_fetcher.py` as `EnhancedDataFetcher` facade
- [ ] **5.1c** — Split `meta_data_fetcher.py` into:
  - `app/llm/fetchers/meta_campaign_fetcher.py`
  - `app/llm/fetchers/meta_creative_fetcher.py`
  - `app/llm/fetchers/meta_demographics_fetcher.py`
- [ ] **5.1d** — Verify all existing imports still resolve after the split
- [ ] **5.1e** — Run all tests to confirm no regression

**Files:** `app/llm/insights_generator.py`, `app/llm/data_fetcher.py`, `app/llm/meta_data_fetcher.py`, new `app/llm/fetchers/` directory
**Effort:** 1 week

---

### Task 5.2 — Data Fetching Cache

**Why:** Follow-up questions re-fetch all data from the database. "How is Forward Recovery doing?" fetches campaigns, keywords, ads, calls, CRM. Then "What about their keywords?" fetches everything again. A 5-minute cache on data fetcher results would reduce DB load by ~40% on follow-up queries.

**Tasks:**

- [ ] **5.2a** — Add a short-TTL (5-minute) in-memory cache using `cachetools.TTLCache` keyed on `(organization_id, campaign_ids_tuple, date_range, table_name)`
- [ ] **5.2b** — Apply cache to all `fetch_*` methods in `data_fetcher.py` and `meta_data_fetcher.py`
- [ ] **5.2c** — Add cache hit/miss logging to measure effectiveness
- [ ] **5.2d** — Ensure the cache is per-worker (not shared across Celery workers or requests from different users)
- [ ] **5.2e** — Add a `clear_cache()` method for manual invalidation and after data syncs

**Files:** `app/llm/data_fetcher.py`, `app/llm/meta_data_fetcher.py`
**Effort:** 3 days

---

### Task 5.3 — Database-Driven Facility Registry

**Why:** All 14 facility-to-campaign mappings are hardcoded in `facility_registry.py` (23KB). Adding a new SaaS client requires a code change and redeployment. The `facilities` table already exists with 19 rows, and `organization_google_ads_accounts` / `organization_meta_ads_accounts` tables have the mapping data.

**Current state:**
- `app/llm/facility_registry.py:67-206` — 14 hardcoded `FacilityMapping` entries with `google_customer_ids`, `google_campaign_ids`, `meta_account_ids`
- `facilities` table exists with 19 rows
- `organization_google_ads_accounts` and `organization_meta_ads_accounts` tables exist

**Tasks:**

- [ ] **5.3a** — Modify `FacilityRegistry` to query `facilities` + `organization_google_ads_accounts` + `organization_meta_ads_accounts` tables at runtime instead of using hardcoded dicts
- [ ] **5.3b** — Add a short TTL cache (15 minutes) so the DB isn't hit on every query
- [ ] **5.3c** — Keep fuzzy matching and abbreviation priority logic — just source the data from DB instead of Python dicts
- [ ] **5.3d** — Migrate existing hardcoded mappings to the database tables (ensure all 14 facilities are represented)
- [ ] **5.3e** — Create an Alembic migration to seed any missing facility mappings
- [ ] **5.3f** — Delete the hardcoded registry entries from `facility_registry.py` once DB-driven version is verified

**Files:** `app/llm/facility_registry.py`, new Alembic migration
**Effort:** 3 days

---

### Task 5.4 — Singleton Dependency Injection for Testing

**Why:** `ClaudeService`, `CostMonitor`, `FacilityRegistry`, and `EmbeddingService` all use singleton patterns with no way to inject mocks. Unit tests either hit real APIs or require monkeypatching.

**Tasks:**

- [ ] **5.4a** — Add optional constructor injection to `ClaudeService`: `def __init__(self, client=None, model=None)` — if provided, skip auto-configuration
- [ ] **5.4b** — Same for `EmbeddingService`: `def __init__(self, client=None)`
- [ ] **5.4c** — Same for `FacilityRegistry`: `def __init__(self, db_session=None)`
- [ ] **5.4d** — Same for `CostMonitor`
- [ ] **5.4e** — Add a `reset()` class method to each singleton for test teardown
- [ ] **5.4f** — Write example tests using injected mocks to prove the pattern works

**Files:** `app/llm/llm_service.py`, `app/llm/embedding_service.py`, `app/llm/facility_registry.py`, `app/llm/cost_monitoring.py`
**Effort:** 2 days

---

### Task 5.5 — Evaluate Embedding Provider Consolidation

**Why:** The RAG system uses OpenAI `text-embedding-3-small` while everything else uses Anthropic. Two API key dependencies doubles the attack surface and operational complexity. This is a research task to evaluate options.

**Current state:**
- `app/llm/embedding_service.py:46-47` — uses `openai.OpenAI(api_key=...)` with model `text-embedding-3-small`, dimension 1536

**Tasks:**

- [ ] **5.5a** — Research current Anthropic embedding capabilities (as of 2026) and whether they support the dimensions/quality needed for call note RAG
- [ ] **5.5b** — If Anthropic embeddings are available and comparable, create a migration plan: re-embed all call notes, update `embedding_service.py`, verify RAG quality doesn't degrade
- [ ] **5.5c** — If no Anthropic alternative, document the decision to keep OpenAI embeddings and move on
- [ ] **5.5d** — Regardless of provider, add embedding model version tracking so future migrations are possible without re-embedding everything

**Files:** `app/llm/embedding_service.py`, `app/llm/rag_service.py`
**Effort:** 2 days (research) + 3 days (migration if applicable)

---

## ML Feedback Loop Completion (Cross-Cutting)

These tasks complete the broken feedback loop documented in AIimprovements.md Section 4.

---

### Task 6.1 — Track Learning Quality Over Time

**Why:** No mechanism exists to measure whether learned patterns are actually improving recommendation quality. The system could be learning bad patterns and nobody would know.

**Tasks:**

- [ ] **6.1a** — Create a weekly Celery task `evaluate_learning_quality()` that compares:
  - Recommendation acceptance rate (implemented vs rejected) this month vs last month
  - Average impact score of implemented recommendations this month vs last month
- [ ] **6.1b** — Store quality metrics in a new `ml_learning_quality_metrics` table with columns: `period`, `acceptance_rate`, `avg_impact_score`, `pattern_count`, `degradation_detected`
- [ ] **6.1c** — If both acceptance rate and impact score decline for 2 consecutive weeks, create an alert in the `notifications` table
- [ ] **6.1d** — Expose quality metrics via an API endpoint for the admin dashboard

**Files:** New Celery task in `app/workers/`, new Alembic migration, `app/routes/` endpoint
**Effort:** 3 days

---

### Task 6.2 — Recommendation Combination Learning

**Why:** The system learns from individual recommendation outcomes but not combinations. "Pause keyword + scale budget" together may have a different impact than either alone. Without group tracking, the system can't learn which combinations work.

**Tasks:**

- [ ] **6.2a** — Add `recommendation_group_id` column to `recommendation_feedback` table (Alembic migration)
- [ ] **6.2b** — When multiple recommendations are generated in the same conversation, assign them the same `recommendation_group_id`
- [ ] **6.2c** — In the feedback loop learner, add group-level outcome measurement alongside individual outcomes
- [ ] **6.2d** — Store combination patterns in `ml_change_learnings` with a `combination` flag so Claude can reference "these two changes work well together"

**Files:** Alembic migration, `app/ml/feedback_driven_training.py`, `app/routes/call_analysis_api.py`
**Effort:** 3 days

---

## Summary

| Phase | Tasks | Total Effort |
|-------|-------|-------------|
| **1: Fix Broken** | 1.1 – 1.3 (14 subtasks) | 5 days |
| **2: Data Integration** | 2.1 – 2.6 (25 subtasks) | 3.5 weeks |
| **3: Intelligence** | 3.1 – 3.4 (21 subtasks) | 2 weeks |
| **4: New Capabilities** | 4.1 – 4.6 (27 subtasks) | 5.5 weeks |
| **5: Architecture** | 5.1 – 5.5 (25 subtasks) | 2.5 weeks |
| **6: ML Feedback** | 6.1 – 6.2 (8 subtasks) | 1 week |
| **TOTAL** | **22 tasks, 120 subtasks** | **~15 weeks** |

---

**Last Updated:** 2026-02-19
**Source:** AIimprovements.md + verified file state audit of all referenced source files
