# AI Analyst - Improvements & Roadmap

> **Current State:** 50+ files, 6 route modules, 17 LLM services, 3 ML models, 128 database tables
> **Problem:** The Analyst queries only ~11 core tables but has access to 128 tables with rich cross-domain joins. The ML feedback loop is partially broken. Key attribution joins are missing.
> **Generated:** 2026-02-19

---

## Table of Contents

1. [Critical Fixes (Broken Today)](#1-critical-fixes-broken-today)
2. [Data Integration Gaps](#2-data-integration-gaps)
3. [Query Intelligence Improvements](#3-query-intelligence-improvements)
4. [ML Feedback Loop Completion](#4-ml-feedback-loop-completion)
5. [Performance & Architecture](#5-performance--architecture)
6. [New Capabilities](#6-new-capabilities)
7. [Priority Roadmap](#7-priority-roadmap)

---

## 1. Critical Fixes (Broken Today)

These are things that are implemented but not actually working correctly.

### 1.1 ML Sample Weights Never Applied to Training

**File:** `app/ml/feedback_driven_training.py:301-306`

The system calculates feedback-driven sample weights but never passes them to the model:

```python
if sample_weights is not None:
    # Note: This requires modification to CallPredictionModel.train() to accept weights
    # For now, we'll train normally and track the feedback
    metrics = model.train(df, test_size=0.2)  # weights ignored
```

Both the weighted and unweighted code paths call the same `model.train()` with no weights parameter. This means Stage 3 of the feedback loop (retraining with learned patterns) is a no-op. The system learns patterns, calculates weights, then throws them away.

**Fix:** Modify `CallPredictionModel.train()` in `app/ml/call_prediction.py` to accept an optional `sample_weight` parameter and pass it to XGBoost/LightGBM's `fit()` method (both natively support sample weights).

**Impact:** High — this is the core learning mechanism. Without it, the ML models never improve from user feedback.

---

### 1.2 Learnings Not Fed Back Into Recommendations

**File:** `app/routes/call_analysis_api.py`

The `chat_analysis()` endpoint generates recommendations by sending raw data to Claude, but never queries `ml_change_learnings` or `search_term_learnings` for patterns that have been proven to work.

**Current flow:**
```
User question -> fetch data -> send to Claude -> parse recommendations
```

**Should be:**
```
User question -> fetch data -> fetch learned patterns -> enrich Claude prompt -> parse recommendations
```

The `ml_change_learnings` table has proven patterns (e.g., "pausing zero-conversion keywords for Forward Recovery improved CPA by 15%") that Claude should know about when generating recommendations.

**Fix:** Before calling Claude in `chat_analysis()`, query `ml_change_learnings` and `search_term_learnings` for the relevant account/industry. Inject a "Proven Patterns" section into the system prompt.

**Impact:** High — recommendations would be grounded in historical outcomes rather than purely model-driven.

---

### 1.3 Search Term Scoring Adjustments Calculated But Not Applied

**File:** `app/ml/search_term_optimizer.py`

`get_scoring_adjustments()` (lines 269-356) returns accuracy_factor, confidence_boost, and weight_factor for search terms based on learned patterns. But there's no visible call to this function from the recommendation generation pipeline.

**Fix:** Wire `get_scoring_adjustments()` into the search term recommendation scoring in `SearchTermKeywordOptimizer` so learned patterns actually influence which search terms get recommended.

**Impact:** Medium — search term recommendations would improve over time instead of staying static.

---

## 2. Data Integration Gaps

The AI Analyst fetches from ~11 core tables. Here's what it's missing and the value of adding each.

### 2.1 No Cost-Per-Admit Attribution (Highest Value Gap)

**Documented in:** `docs/DatabaseConnections.md` Section 18

The database has all the join keys needed for cost-per-admit calculations, but the code queries admits and ad spend **separately** and never joins them.

**Google Ads path (works today, just not wired up):**
```sql
-- crm_enhancement.campaign_id (BigInteger) joins directly to campaign_performance.campaign_id
SELECT ce.campaign_name, COUNT(CASE WHEN ce.admitted THEN 1 END) AS admits,
       SUM(cp.cost_micros)/1e6 AS spend
FROM crm_enhancement ce
JOIN campaign_performance cp ON ce.campaign_id = cp.campaign_id
WHERE ce.organization_id = '<org_id>'
GROUP BY ce.campaign_name;
```

**Meta Ads path (works today, just not wired up):**
```sql
-- power_dialer_leads.campaign_id (String) joins to meta_ads_campaigns.campaign_id
SELECT mc.name, COUNT(CASE WHEN pdl.admitted THEN 1 END) AS admits,
       SUM(mid.spend) AS spend
FROM power_dialer_leads pdl
JOIN meta_ads_campaigns mc ON pdl.campaign_id = mc.campaign_id
LEFT JOIN meta_ads_ads ma ON pdl.ad_id = ma.ad_id
LEFT JOIN meta_ads_insights_daily mid ON ma.ad_id = mid.ad_id
WHERE pdl.organization_id = '<org_id>'
GROUP BY mc.name;
```

**Files to modify:**
- `app/llm/data_fetcher.py:1083-1119` — `fetch_crm_data()` returns aggregated counts only. Add admit-by-campaign, admit-by-keyword, admit-by-search-term breakdowns with spend joined in.
- `app/llm/meta_data_fetcher.py` — Add `fetch_admit_attribution()` that joins `power_dialer_leads` to Meta campaign/ad spend.
- `app/llm/insights_generator.py:365-379` — Add "Admission Attribution" to the available data sources list in the Claude prompt.
- `app/llm/prompts.py` — Add cost-per-admit analysis instructions.

**Impact:** Critical — this is the single most valuable metric for behavioral health marketing. "Which campaigns actually produce admissions, not just leads?"

---

### 2.2 No GA4 Website Analytics Data

**Finding:** Zero GA4 tables are queried by the AI Analyst. The database has 21 GA4 tables with website behavior data (traffic sources, landing pages, scroll depth, site search, etc.) linked to Google Ads via `ga4_property_mapping.google_ads_customer_id`.

**Highest-value GA4 tables to integrate:**

| Table | Rows | Value to Analyst |
|-------|------|------------------|
| `ga4_landing_pages_extended` | ~10K | Which landing pages convert best? Joins to `crm_enhancement.landing_page_url` |
| `ga4_traffic_daily` | ~50K | Traffic by source/medium/campaign — validates Google Ads data |
| `ga4_google_ads_daily` | ~20K | GA4's view of Google Ads campaigns — bounce rate, session duration, engagement |
| `ga4_site_search_daily` | ~5K | What people search for on-site — intent signals |
| `ga4_devices_daily` | ~10K | Device performance — mobile vs desktop conversion gaps |

**Files to modify:**
- `app/llm/data_fetcher.py` — Add `fetch_ga4_data()` methods for landing pages, traffic, and device breakdowns.
- `app/llm/data_fetcher.py:312-359` — Add GA4 tables to `_determine_tables_needed()` metric map.
- `app/llm/prompts.py` — Add GA4 data documentation to system prompts.

**Impact:** High — enables "your Google Ads clicks go to landing page X which has a 78% bounce rate" insights instead of just "clicks are down."

---

### 2.3 No GCLID/FBCLID Attribution in Call Data

**File:** `app/llm/data_fetcher.py:933-946`

The call data fetch extracts `call_id, campaign_id, call_datetime, call_duration_seconds, call_outcome, caller_gender, caller_age, city, state` but **does not include** `gclid` or `fbclid` which are stored on the `call_level_data` table.

Without these fields, the Analyst cannot:
- Match a specific call to the Google click that triggered it
- Match a call to the Meta ad that drove it
- Calculate true call-to-admission attribution

**Fix:** Add `gclid`, `fbclid`, `meta_lead_id`, `keyword`, `searchterm`, `landing_page_url`, and `tracking_number` to the call data extraction. Use `gclid` to JOIN call records to `crm_enhancement` for full-funnel attribution.

**Impact:** High — enables "keyword X generated 12 calls, 3 became leads, 1 admitted" attribution chains.

---

### 2.4 No Insurance/Eligibility Context (B.E.N. Data)

The B.E.N. system has 7 tables with insurance eligibility data linked to leads via `crm_enhancement.ben_patient_id` and `power_dialer_leads.ben_patient_id`. The Analyst has no access to this data.

**What it could answer:**
- "What percentage of leads from Campaign X have active insurance?"
- "Which campaigns produce leads with the highest coverage rates?"
- "What's the most common reason for eligibility denial?"
- "How does insurance type correlate with admission rate?"

**Tables to integrate:**
- `ben_eligibility_checks` — coverage status, active/inactive, check results
- `ben_benefits` — deductible, copay, coinsurance, out-of-pocket amounts
- Denormalized fields already on `crm_enhancement`: `ben_coverage_status`, `ben_deductible_remaining`, `ben_oop_remaining`, `ben_copay_amount`

**Files to modify:**
- `app/llm/data_fetcher.py:1083-1119` — Extend `fetch_crm_data()` to include BEN fields already denormalized on `crm_enhancement`.
- `app/llm/prompts.py` — Add insurance context to system prompts.

**Impact:** Medium-High — insurance is a top-3 barrier to admission in behavioral health.

---

### 2.5 No Microsoft Clarity UX Data

The database has 3 Clarity tables (`clarity_sessions`, `clarity_session_urls`, `clarity_session_gclids`) with UX analytics: rage clicks, dead clicks, scroll depth, and session recordings linked to Google Ads via `gclid`.

**What it could answer:**
- "Users from Campaign X rage-click 3x more than Campaign Y — the landing page has UX issues"
- "Average scroll depth for keyword Z is only 20% — content isn't engaging"

**Impact:** Medium — requires more Clarity data collection to be truly useful (only 219 sessions currently).

---

### 2.6 No Geographic Performance Data in Google Ads Context

**File:** `app/llm/data_fetcher.py:861-922`

Geographic analysis is limited to call origin (city/state from `call_level_data`). The `geographic_performance` table in Google Ads has impression/click/cost/conversion data by location.

**What it could answer:**
- "You're spending $5K/month in Texas but getting zero admissions from Texas leads"
- "Florida has 3x the conversion rate of California — shift budget"

**Fix:** Add `fetch_geographic_performance()` to `data_fetcher.py` querying the `geographic_performance` table.

**Impact:** Medium — geographic budget optimization is actionable and high-ROI.

---

### 2.7 No Rep/Dialer Performance Data

The Power Dialer has 8 tables tracking rep activity (`rep_dialer_sessions`, `rep_active_calls`, `rep_session_events`, `rep_daily_stats`, `dialer_call_attempts`, `facility_rep_assignments`).

**What it could answer:**
- "Rep A converts 35% of leads to VOBs, Rep B converts 12% — training opportunity"
- "Forward Recovery leads are being called 2.3 hours after submission vs 15 minutes for Flagler"
- "Speed-to-call for Campaign X is 45 minutes — leads from this campaign answer at 5x the rate when called within 5 minutes"

**Impact:** Medium — follow-up quality is a major conversion factor.

---

## 3. Query Intelligence Improvements

### 3.1 Deprecate Legacy Regex Parser

**Files:** `app/llm/query_parser.py` (36KB) and `app/llm/smart_query_parser.py` (36KB)

Two parsers exist: the legacy regex parser and the Claude Haiku-powered smart parser. The smart parser achieves 95%+ accuracy and the legacy parser adds maintenance burden.

**Recommendation:** Remove `query_parser.py` entirely. The smart parser already handles all cases and returns clarification questions when uncertain (better UX than regex guessing wrong silently).

**Impact:** Reduces maintenance surface by ~36KB of regex code.

---

### 3.2 Context Window Pressure Management

**File:** `app/llm/data_fetcher.py`

The Analyst fetches data from 7+ tables per query with these limits:
- Call data: 10,000 records
- Search terms: 10,000 records
- Ad groups: 1,000 records
- Ads: 1,000 records
- Change events: 200 records

For large accounts (like the 3.7M row `search_term_performance` table), 10,000 records could still blow the context window. There is no visible truncation or prioritization strategy.

**Recommendations:**
1. Add a **data budget** system: calculate approximate token count for each data source and prioritize based on query intent.
2. For search terms, pre-aggregate to top-100 by spend + top-100 by conversions instead of returning 10K raw records.
3. Add a **relevance scorer** that drops data sources that don't match the query intent (e.g., don't fetch keyword data for a campaign-level question).

**Impact:** Medium — prevents context window overflow errors and reduces token costs.

---

### 3.3 Multi-Turn Facility Context Loss

**File:** `app/llm/conversation_context.py`

The conversation context extractor inherits facility and date from previous turns, but does NOT inherit:
- Which specific keywords were discussed
- Which specific ads were discussed
- Comparison baselines ("compared to last month" — what was last month's data?)
- Filters applied (state, outcome type, etc.)

**Example of current failure:**
```
User: "Show me Forward Recovery's top 10 keywords by cost"
AI: [shows 10 keywords with metrics]
User: "What about those bottom 5?"
AI: [has no memory of which keywords were shown — starts fresh]
```

**Fix:** Store the actual data returned in previous turns (or a summary of it) in the conversation context, not just the parsed query parameters.

**Impact:** Medium — multi-turn conversations would feel much more natural.

---

### 3.4 No Proactive Anomaly Surfacing

**File:** `app/ml/meta_anomaly_detection.py`

The anomaly detector exists and runs (Isolation Forest), but it's only available via direct API call. The AI Analyst chat does not proactively mention detected anomalies.

**Recommendation:** When generating insights, check `meta_anomaly_detection` for recent anomalies on the queried account and inject them into the context: "Note: We detected a spend spike on Feb 15 that was 3.2 standard deviations above normal."

**Impact:** Medium — catches problems users don't know to ask about.

---

## 4. ML Feedback Loop Completion

The feedback loop has 4 stages. Stage 1 and 2 work. Stage 3 is broken. Stage 4 is missing.

```
Stage 1: Detect Changes        [WORKING]  (google_ads_change_events -> recommendation_feedback linkage)
Stage 2: Extract Patterns      [WORKING]  (ml_change_learnings, search_term_learnings populated daily)
Stage 3: Retrain Models        [BROKEN]   (weights calculated but NOT applied — see Section 1.1)
Stage 4: Improve Recommendations [MISSING] (learnings not fed into Claude prompts — see Section 1.2)
```

### 4.1 Close the Loop: Learnings into Prompts

When Claude generates recommendations, it should see:
```
## Proven Patterns for This Account
- Pausing zero-conversion keywords improved CPA by 15% (3 instances, confidence: high)
- Budget shifts from Search Partners to Search Network improved ROAS by 22% (2 instances)
- "Near me" keyword variants generate 3.5x more calls (industry-wide pattern, 47 samples)
```

**Files to modify:**
- `app/routes/call_analysis_api.py` — Query `ml_change_learnings` before calling Claude.
- `app/llm/prompts.py` — Add a "Proven Patterns" section template.

---

### 4.2 Track Learning Quality Over Time

No mechanism exists to measure whether the learned patterns are actually improving recommendation quality over time.

**Recommendation:** Add a weekly metric that compares:
- Recommendation acceptance rate (implemented vs rejected) this month vs last month
- Average impact score of implemented recommendations this month vs last month
- If both decline, alert that the learning system may be degrading.

---

### 4.3 Cross-Recommendation Combination Learning

The system learns from individual recommendation outcomes but not from combinations. "Pause keyword + scale budget" together may work differently than either alone.

**Recommendation:** Add a `recommendation_group_id` field to `recommendation_feedback` to group related recommendations from the same conversation. Measure group outcomes alongside individual outcomes.

---

## 5. Performance & Architecture

### 5.1 Decompose Large Files

| File | Size | Recommendation |
|------|------|----------------|
| `app/llm/insights_generator.py` | 106 KB | Split into `google_insights.py`, `meta_insights.py`, `cross_platform_insights.py`, `context_builder.py` |
| `app/llm/data_fetcher.py` | 84 KB | Split into `campaign_fetcher.py`, `keyword_fetcher.py`, `call_fetcher.py`, `crm_fetcher.py`, `search_term_fetcher.py` |
| `app/llm/meta_data_fetcher.py` | 48 KB | Split into `meta_campaign_fetcher.py`, `meta_creative_fetcher.py`, `meta_demographics_fetcher.py` |

**Impact:** Maintainability — these files are difficult to navigate and modify safely.

---

### 5.2 Add Data Fetching Cache

Repeated similar queries (e.g., "How is Forward Recovery doing?" followed by "What about their keywords?") re-fetch all data from the database and re-call Claude.

**Recommendation:** Add a short-TTL (5-minute) cache keyed on `(organization_id, campaign_ids, date_range, table_name)` for data fetcher results. The Claude call still happens fresh (different question), but the data fetch is cached.

**Impact:** Medium — reduces database load and response latency by ~40% on follow-up queries.

---

### 5.3 Replace Hardcoded Facility Registry

**File:** `app/llm/facility_registry.py` (23KB)

All 12+ facility-to-campaign mappings are hardcoded in Python. Adding a new SaaS client requires a code change and redeployment.

**Recommendation:** Move facility mappings to the `facilities` table (already exists with 19 rows) and `organization_google_ads_accounts` / `organization_meta_ads_accounts` tables. Query these at runtime instead of maintaining a hardcoded registry.

**Impact:** Medium — enables self-service SaaS onboarding without code changes.

---

### 5.4 Consolidate to Anthropic Embeddings

**File:** `app/llm/embedding_service.py`

The RAG system uses OpenAI `text-embedding-3-small` for call note embeddings, creating an external dependency outside the Anthropic stack.

**Recommendation:** Evaluate Anthropic's embedding capabilities (when available) or consolidate to a single provider. Having both Anthropic and OpenAI API keys in production doubles the attack surface and operational complexity.

**Impact:** Low — works fine today, but simplifies the stack.

---

### 5.5 Singleton Testing Improvements

`ClaudeService`, `CostMonitor`, `FacilityRegistry`, and `EmbeddingService` all use singleton patterns with no dependency injection. This makes unit testing difficult.

**Recommendation:** Add optional constructor injection so tests can pass mock instances instead of relying on global singletons.

**Impact:** Low — improves test quality but doesn't affect production.

---

## 6. New Capabilities

### 6.1 Full-Funnel Attribution View

With the joins documented in `DatabaseConnections.md` Section 18, the Analyst could answer:

```
"Show me the full funnel for Forward Recovery last month"

Google Ads:     $12,400 spend -> 2,340 clicks -> 89 calls -> 34 leads -> 12 VOBs -> 4 admits
Meta Ads:       $8,200 spend  -> 156 leads -> 42 contacted -> 18 VOBs -> 7 admits
Cost per admit: Google = $3,100 | Meta = $1,171
```

**Required joins:**
- `campaign_performance` -> `call_level_data` (via campaign_id)
- `call_level_data` -> `crm_enhancement` (via gclid)
- `crm_enhancement.admitted` for admission attribution
- `power_dialer_leads` -> `meta_ads_insights_daily` (via ad_id)

---

### 6.2 Landing Page Performance Analysis

With GA4 integration (Section 2.2), the Analyst could answer:

```
"Which landing pages convert best for Forward Recovery?"

/detox-program       -> 4.2% conversion rate, 32s avg session, 45% bounce
/insurance-verify    -> 6.8% conversion rate, 58s avg session, 22% bounce
/about-us            -> 0.3% conversion rate, 12s avg session, 78% bounce
Recommendation: Redirect /about-us traffic to /insurance-verify
```

**Required joins:**
- `ga4_landing_pages_extended` -> `ga4_property_mapping` (via property_mapping_id)
- `ga4_property_mapping.google_ads_customer_id` -> Google Ads account
- `crm_enhancement.landing_page_url` -> conversion attribution

---

### 6.3 Insurance-Aware Campaign Optimization

With B.E.N. data (Section 2.4), the Analyst could answer:

```
"Which campaigns produce leads with the best insurance coverage?"

Campaign A: 67% active coverage, avg deductible $1,200, 45% admit rate
Campaign B: 23% active coverage, avg deductible $8,400, 8% admit rate
Recommendation: Campaign B's leads rarely have usable insurance. Consider
  pausing or adding insurance-qualifier questions to the landing page.
```

**Required joins:**
- `crm_enhancement.ben_coverage_status` / `ben_deductible_remaining` (already denormalized)
- Group by `campaign_id` for campaign-level insurance quality metrics

---

### 6.4 Cross-Platform Budget Optimizer

The Analyst currently compares Google and Meta separately. With full-funnel data, it could recommend optimal budget allocation:

```
"How should I split $20K between Google and Meta for Forward Recovery?"

Based on last 30 days:
- Google: $3,100 cost per admit (4 admits from $12.4K)
- Meta: $1,171 cost per admit (7 admits from $8.2K)

Recommendation: Shift 20% of Google budget to Meta.
Expected outcome: +2 admits/month at same total spend.
Confidence: 72% (based on 11 admits sample, seasonal adjustment applied)
```

---

### 6.5 Rep Performance Integration

With dialer data, the Analyst could correlate marketing performance with sales follow-up:

```
"Why did Forward Recovery's admission rate drop last week?"

Marketing metrics are stable (similar lead volume and quality).
However, speed-to-call increased from 8 minutes to 47 minutes.
Rep A was on PTO Feb 12-16, and Rep B handled overflow with 3x normal volume.
Recommendation: Ensure backup coverage when primary reps are unavailable.
```

---

### 6.6 Automated Insight Digests

Instead of waiting for users to ask questions, generate proactive weekly/daily digests:

```
Weekly Digest for Forward Recovery (Feb 10-16):
- Cost per admit improved 12% ($3,100 -> $2,728)
- "detox near me" keyword generated 3 admits at $890 CPA — SCALE THIS
- Meta Campaign "Feb Awareness" has 0 admits from 34 leads — INVESTIGATE
- Insurance coverage rate dropped to 45% (was 62%) — possible targeting shift
```

**Implementation:** Celery task that runs daily, queries key metrics, detects significant changes, and stores digest in `notifications` table.

---

## 7. Priority Roadmap

### Phase 1: Fix What's Broken (1-2 weeks)

| # | Item | Section | Files | Effort |
|---|------|---------|-------|--------|
| 1 | Fix ML sample weight application | 1.1 | `feedback_driven_training.py`, `call_prediction.py` | 2 days |
| 2 | Feed learnings into Claude prompts | 1.2 | `call_analysis_api.py`, `prompts.py` | 2 days |
| 3 | Wire search term scoring adjustments | 1.3 | `search_term_optimizer.py` | 1 day |

### Phase 2: High-Value Data Integration (2-4 weeks)

| # | Item | Section | Files | Effort |
|---|------|---------|-------|--------|
| 4 | Cost-per-admit attribution joins | 2.1 | `data_fetcher.py`, `meta_data_fetcher.py`, `prompts.py` | 1 week |
| 5 | GCLID/FBCLID call attribution | 2.3 | `data_fetcher.py` | 3 days |
| 6 | Insurance/BEN context in CRM fetch | 2.4 | `data_fetcher.py`, `prompts.py` | 2 days |
| 7 | GA4 landing page integration | 2.2 | `data_fetcher.py`, new `ga4_fetcher.py` | 1 week |

### Phase 3: Intelligence Upgrades (2-4 weeks)

| # | Item | Section | Files | Effort |
|---|------|---------|-------|--------|
| 8 | Context window budget system | 3.2 | `data_fetcher.py`, `insights_generator.py` | 3 days |
| 9 | Multi-turn keyword/ad context memory | 3.3 | `conversation_context.py` | 3 days |
| 10 | Proactive anomaly surfacing in chat | 3.4 | `insights_generator.py`, `meta_anomaly_detection.py` | 2 days |
| 11 | Deprecate legacy regex parser | 3.1 | Remove `query_parser.py` | 1 day |

### Phase 4: New Capabilities (4-8 weeks)

| # | Item | Section | Effort |
|---|------|---------|--------|
| 12 | Full-funnel attribution view | 6.1 | 2 weeks |
| 13 | Cross-platform budget optimizer | 6.4 | 1 week |
| 14 | Rep performance integration | 6.5 | 1 week |
| 15 | Automated insight digests | 6.6 | 1 week |
| 16 | Geographic performance data | 2.6 | 3 days |

### Phase 5: Architecture Cleanup (ongoing)

| # | Item | Section | Effort |
|---|------|---------|--------|
| 17 | Decompose large files | 5.1 | 1 week |
| 18 | Add data fetching cache | 5.2 | 3 days |
| 19 | DB-driven facility registry | 5.3 | 3 days |
| 20 | Singleton DI for testing | 5.5 | 2 days |

---

## Appendix: Current Data Source Coverage

### What the Analyst CAN Access Today

| Data Source | Table | Fetch Method | Record Limit |
|-------------|-------|-------------|--------------|
| Campaign Performance | `campaign_performance` | `fetch_campaign_performance()` | Full (aggregated) |
| Google Ads Data | `ad_group_performance` | `fetch_ad_group_performance()` | Full |
| Keyword Performance | `keyword_performance` | `fetch_keyword_performance()` | 10,000 |
| Search Term Performance | `search_term_performance` | `fetch_search_term_performance()` | 10,000 |
| Ad Group Performance | `ad_group_performance` | `fetch_ad_group_performance()` | 1,000 |
| Ads Performance | `ads_performance` | `fetch_ads_performance()` | 1,000 |
| Conversion Actions | `conversion_actions` | `fetch_conversion_actions()` | Full |
| Change Events | `google_ads_change_events` | `fetch_change_events()` | 200 |
| Call Data | `call_level_data` | `fetch_call_data()` | 10,000 |
| CRM Data | `crm_enhancement` | `fetch_crm_data()` | Full (aggregated) |
| Meta Campaigns | `meta_ads_campaigns` | `_fetch_campaign_performance()` | Full |
| Meta Ad Sets | `meta_ads_ad_sets` | `_fetch_adset_performance()` | 500 |
| Meta Ads | `meta_ads_ads` | `_fetch_ad_performance()` | 1,000 |
| Meta Daily Insights | `meta_ads_insights_daily` | `_fetch_daily_trends()` | Full |
| Meta Demographics | `meta_ads_insights_demographics` | `_fetch_demographics()` | Full |
| Meta Creatives | `meta_ads_creatives` | `_fetch_creatives()` | 500 |
| Call Note Embeddings | `crm_enhancement.call_note_embedding` | RAG `semantic_search()` | 20 results |

### What the Analyst CANNOT Access (111 tables)

**High-value missing tables:**

| Category | Tables | Potential Value |
|----------|--------|-----------------|
| GA4 Analytics | 21 tables | Landing page performance, traffic sources, device insights, site search, bounce rates |
| B.E.N. Insurance | 7 tables + denormalized fields | Insurance coverage rates by campaign, eligibility barriers |
| Power Dialer | 8 tables | Rep performance, speed-to-call, follow-up quality |
| Geographic Performance | `geographic_performance` | Location-level ad performance (impressions, clicks, cost) |
| Facilities | 2 tables | Capacity, services, rep assignments |
| Microsoft Clarity | 3 tables | UX analytics, rage clicks, scroll depth by landing page |
| Prospector | 6 tables | External lead source quality |
| Power Dialer Leads | `power_dialer_leads` (9.6K) | Meta lead lifecycle (partially accessed via Meta fetcher) |

---

**Last Updated:** 2026-02-19
**Source:** Analysis of 50+ AI Analyst files, 128 database tables, and cross-domain join documentation
