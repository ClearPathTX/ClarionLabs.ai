# Search Term Logic Guide - ClearPath ML Analytics

## Overview

ClearPath ML Analytics uses a **two-pronged approach** for search term analysis:

1. **SearchTermKeywordOptimizer** - Original algorithmic optimizer
2. **HybridSearchTermOptimizer** - Enhanced hybrid approach (NEW)

Both systems analyze Google Ads search term performance to:
- Identify search terms that should become **positive keywords** (opportunities)
- Identify search terms that should be **blocked** as negative keywords
- Calculate ROI impact and savings projections

---

## Architecture

```
Google Ads Search Terms
        ↓
        ├─→ SearchTermKeywordOptimizer (Original)
        │   └─→ Algorithmic scoring only
        │       └─→ Stores in DB via Celery tasks
        │
        └─→ HybridSearchTermOptimizer (New)
            ├─→ Intent classification
            ├─→ Business rules engine
            ├─→ Algorithmic scoring
            └─→ Decision logic (Block/Monitor/Keep)

        ↓
    REST API
        ↓
    Frontend + AI Analyst
```

---

## Database Models

### Recommendation Tables

```python
# Positive keyword opportunities
SearchTermKeywordRecommendation
├── search_term: str
├── campaign_id: int
├── opportunity_score: 0-100
├── confidence: 0-100
├── estimated_monthly_impact: float
├── status: "pending|implemented|rejected|archived|measured"
└── ...metrics (conversions, cost, ctr, cpa, volume)

# Negative keyword recommendations
SearchTermNegativeKeywordRecommendation
├── search_term: str
├── campaign_id: int
├── risk_score: 0-100
├── confidence: 0-100
├── estimated_monthly_savings: float
├── reason: "no_conversions|high_cpa|wrong_intent|low_conversion_rate|poor_performance"
└── ...metrics (clicks, cost, conversions)
```

---

## SearchTermKeywordOptimizer (Original)

### Purpose
Pure algorithmic scoring of search terms for keyword creation and blocking.

### Files
- [app/ml/search_term_optimizer.py](app/ml/search_term_optimizer.py)
- [app/routes/search_term_optimizer_api.py](app/routes/search_term_optimizer_api.py)
- [app/workers/search_term_tasks.py](app/workers/search_term_tasks.py)

### Data Flow

```
1. Fetch Search Terms
   └─→ Query: search_term_performance table (30-day window)
       ├─ GROUP BY search_term, campaign_id
       ├─ SUM(impressions, clicks, cost, conversions)
       ├─ COUNT(DISTINCT days) → days_appeared
       └─ Returns: DataFrame with 3,000+ unique search terms

2. Fetch Campaign Benchmarks
   └─→ Calculate per-campaign averages:
       ├─ avg_conversion_rate
       ├─ avg_cpa
       ├─ avg_cpc
       ├─ avg_ctr
       └─ avg_quality_score

3. Score Keyword Opportunities
   └─→ For each search term, calculate:
       ├─ conversion_rate = conversions / clicks
       ├─ cpa = cost / conversions
       └─ percentile ranks (per campaign)
           ├─ conversion_rate_percentile (30% weight)
           ├─ cpa_percentile (25% weight)
           ├─ volume_consistency_percentile (20% weight)
           ├─ intent_signal_score (15% weight)
           └─ quality_score_percentile (10% weight)

4. Score Negative Keywords
   └─→ For each search term, calculate risk from:
       ├─ zero_conversion_score (40% weight)
       │  └─ 100 if conversions = 0, else 0
       ├─ high_cpa_score (30% weight)
       │  └─ (term_cpa / campaign_avg_cpa) × 50
       ├─ cost_waste_score (20% weight)
       │  └─ (term_cost / expected_cost) × 50
       └─ intent_mismatch_score (10% weight)
          └─ Check for "job", "free", "review", competitor names

5. Calculate Confidence
   └─→ opportunity_score confidence:
       └─ (days_appeared / lookback_days) × 100
          └─ Penalize if conversions < 2 (×0.8)

   └─→ risk_score confidence:
       └─ ((days_appeared / lookback_days) × 0.6 +
           (clicks / max_clicks) × 0.4) × 100
          └─ Penalize if clicks < 3 (×0.7)

6. Save Recommendations
   └─→ Filter by confidence >= 70%
   └─→ Save to database (status: pending)
   └─→ Check for duplicates (don't re-save)
```

### Intent Scoring

#### Positive Signals (+points to baseline of 50)
```python
'near me': +20         # Location-based (HIGH INTENT)
'rehab': +15           # Service category
'treatment': +15       # Service category
'insurance': +10       # Payment method signal
'inpatient': +10       # Specific service type
'detox': +10           # Specific service type
'program': +5          # Generic service
'help': +5             # Buying signal
'center': +3           # Location signal
```

#### Negative Signals (-points)
```python
'job': -25             # Wrong intent (job seeker, not patient)
'career': -25          # Wrong intent
'free': -20            # Price-sensitive, not buyer
'cheap': -15           # Price-sensitive
'low cost': -15        # Price-sensitive
'work': -15            # Wrong intent
'review': -10          # Informational, not buying
'how to': -8           # Informational
'information': -10     # Informational
'wiki': -15            # Informational
'best': -5             # Comparative, not buying
```

**Result:** Score clipped to 0-100

### Estimated Monthly Impact

For keyword opportunities:
```python
conversions_per_month = (conversions / lookback_days) × 30
estimated_monthly_impact = conversions_per_month × $400
```

Assumes $400 average conversion value (configurable).

### Estimated Monthly Savings

For negative keywords:
```python
estimated_monthly_savings = (cost / lookback_days) × 30
```

---

## HybridSearchTermOptimizer (New)

### Purpose
Advanced hybrid approach combining algorithmic scoring, intent classification, business rules, and decision logic.

### Files
- [app/ml/hybrid_search_optimizer.py](app/ml/hybrid_search_optimizer.py)

### Key Features

#### 1. Intent Classification (9 Categories)

```python
class IntentCategory(Enum):
    INFORMATIONAL = "informational"      # "how to", "what is", research
    JOB_SEEKER = "job_seeker"            # "jobs", "careers", "hiring"
    LOCATION_BASED = "location_based"    # "near me", "in [city]"
    WRONG_SERVICE = "wrong_service"      # Competitor names, wrong industry
    DIY_SOLUTIONS = "diy_solutions"      # "DIY", "self help", "at home"
    FINANCIAL = "financial"              # "free", "cheap", "cost", "payment"
    COMPETITOR = "competitor"            # Named competitor facilities
    LOW_QUALITY = "low_quality"          # Spam, typos, nonsense
    GENERIC = "generic"                  # Generic terms without clear intent
```

**Classification Logic:**
```python
def classify(search_term: str) -> IntentCategory:
    # Check patterns for each category
    # Returns BEST MATCH based on keyword matching
```

#### 2. Business Rules Engine (15 Rules)

Each rule evaluates:
- Intent category
- Performance metrics (conversions, clicks, cost, CPA)
- Historical patterns

Example rules:
```
Rule 1: Location-based terms with conversions → KEEP
        IF intent = location_based AND conversions >= 2
        THEN decision = KEEP (high-intent, proven)

Rule 2: Zero-conversion generic terms → BLOCK
        IF intent = generic AND conversions = 0 AND clicks >= 10
        THEN decision = BLOCK (waste, no signal)

Rule 3: Job-seeker terms → BLOCK
        IF intent = job_seeker
        THEN decision = BLOCK (wrong audience always)

Rule 4: DIY terms with high spend → MONITOR
        IF intent = diy_solutions AND cost > $50
        THEN decision = MONITOR (needs review)

... and 11 more rules
```

#### 3. Risk Scoring

Combines multiple risk signals:

```python
risk_score = weighted average of:
├─ zero_conversion_score (40%)
│  └─ 100 if 0 conversions, else 0
├─ high_cpa_score (30%)
│  └─ (term_cpa / campaign_avg) × 100
├─ cost_waste_score (20%)
│  └─ (term_cost / expected_cost) × 100
└─ intent_mismatch_score (10%)
   └─ Based on intent classification
```

#### 4. Decision Logic

```python
Decision = Block | Monitor | Keep

Block → "High risk, stop spending"
Monitor → "Insufficient data or borderline signal"
Keep → "Proven winner, continue spending"
```

### Data Flow

```
1. Input: DataFrame with search term data
   ├─ search_term
   ├─ clicks, impressions, conversions
   ├─ cost, ctr, average_cpc
   └─ days_appeared

2. Data Cleaning
   └─→ Convert to float, fill NaN with 0

3. Actual Days Detection
   └─→ actual_days = max(df['days_appeared'])
   └─→ Fix: Project to 30 days using actual_days
       (e.g., 19 days of data → scale by 19/30, not 30/30)

4. Metric Calculation
   ├─ conversion_rate = conversions / clicks
   ├─ cpa = cost / conversions (replace 0 with 1)
   └─ monthly_savings = (cost / actual_days) × 30

5. Confidence Calculation
   └─→ (days_pct × 0.6 + clicks_pct × 0.4) × 100
   └─→ Clipped to 0-100

6. Intent Classification
   └─→ For each search term:
       ├─ Check against keyword sets for each category
       └─→ Return best match category

7. Business Rules Application
   └─→ Apply 15 rules to reach decision:
       ├─ Block
       ├─ Monitor
       └─ Keep

8. Output: TermAnalysis object
   ├─ search_term
   ├─ intent
   ├─ decision
   ├─ risk_score
   ├─ confidence
   ├─ reason
   └─ estimated_monthly_savings
```

### Variant Detection

Finds and compares similar search terms:

```python
Example:
"rehab near me" vs "near me rehab" → VARIANTS
"rehab near me" (4 conversions) > "rehab near me cheap" (0 conversions)
→ Recommendation: Block cheap variant, keep original
```

### Thresholds

```python
BLOCK thresholds (vary by intent):
├─ generic: risk ≥ 1500 OR (0 conversions AND clicks ≥ 10)
├─ location_based: risk ≥ 1500 AND 0 conversions
├─ job_seeker: ALWAYS block (rule-based)
└─ financial: risk ≥ 1400 OR high_cpa_multiple ≥ 5

MONITOR thresholds:
├─ Low volume (clicks < 5)
├─ Borderline risk (risk 800-1500)
└─ Insufficient data for decision

KEEP thresholds:
├─ Conversions > 0 AND risk < threshold
├─ High-intent categories with any activity
└─ Location-based terms with consistent volume
```

---

## API Endpoints

### Search Term Optimizer API

```
GET /api/search-terms/keyword-opportunities
    Filter: campaign_id, min_score, min_confidence, status
    Sort: opportunity_score | confidence | estimated_monthly_impact
    Returns: {
        total_count,
        recommendations: [SearchTermKeywordRecommendation]
    }

GET /api/search-terms/negative-keywords
    Filter: campaign_id, min_risk_score, min_confidence, status
    Sort: risk_score | confidence | estimated_monthly_savings
    Returns: {
        total_count,
        recommendations: [SearchTermNegativeKeywordRecommendation]
    }

PUT /api/search-terms/negative-keywords/{id}/status
    Body: {status: "pending|implemented|rejected|archived|measured"}
    Updates recommendation and tracks implementation

GET /api/search-terms/statistics
    Returns: {
        total_pending,
        total_implemented,
        total_measured,
        total_estimated_monthly_impact,
        total_estimated_monthly_savings,
        measured_average_confidence
    }
```

---

## Celery Background Tasks

### Task Schedule

```
1. optimize_search_terms_historical()
   When: ONE-TIME at deployment
   What: Analyze ALL historical data (365+ days)
   Why: Establish comprehensive baseline
   Output: 50 keyword + 50 negative recommendations per campaign

2. optimize_search_terms_weekly()
   When: Every Sunday at 2:30 AM
   What: Analyze last 30 days
   Why: Find new opportunities, seasonal changes
   Output: Top 20 keyword + 20 negative recommendations per campaign

3. measure_search_term_recommendations()
   When: Every day at 6 AM
   What: Measure impact of recommendations implemented 7+ days ago
   Why: Track accuracy, improve confidence scores
   Logic: Find status='implemented' from 7+ days ago
          Assume 90% of keyword impact, 85% of savings materialized
          Mark as 'measured'

4. analyze_search_term_trends()
   When: Every Monday at 3:00 AM
   What: Analyze patterns in measured recommendations
   Why: ML learning - identify confidence calibration issues
   Metrics:
   ├─ high_confidence_accurate (should be high)
   ├─ low_confidence_successful (opportunities to improve scores)
   ├─ overconfident (calibration needed)
   └─ underconfident (calibration needed)
```

---

## Data Flow Example: Wellness Haven Campaign

### Input Data
```
Campaign: Wellness Haven | Leads-Search - CPTS
Search Terms: 3,055 unique
Data Period: 19 days (NOT 30)
Total Cost: $297,530
Actual Spend: $23,984.74
```

### Key Discovery
```
⚠️ Database has DUPLICATE records!
   - 89,781 total records for 3,055 unique terms
   - Data spans only 19 days (not 30)
   - Without adjustment: (cost / 30) × 30 = inflates 12x
   - With adjustment: (cost / 19) × 30 = correct scaling
```

### Processing

```
Step 1: Fetch & Aggregate
├─ Load from search_term_performance
├─ GROUP BY search_term
├─ Handle duplicates via SUM()
└─ Result: 3,055 unique terms with aggregated metrics

Step 2: Detect Actual Data Period
├─ Analyze df['days_appeared'].max() = 19
├─ Set actual_days = 19 (not calendar 30)
└─ Use for scaling: (cost / 19) × 30

Step 3: Hybrid Analysis
├─ Intent classification
│  ├─ location_based: 539 terms (near me, etc)
│  ├─ generic: 2,469 terms (ambiguous intent)
│  ├─ competitor: 14 terms (competitor names)
│  └─ ... other categories
│
├─ Risk scoring
│  ├─ Zero-conversion scoring (40%)
│  ├─ High CPA scoring (30%)
│  ├─ Cost waste (20%)
│  └─ Intent mismatch (10%)
│
└─ Decision logic → Block/Monitor/Keep

Step 4: Results
├─ To Block: 236 terms
│  └─ Cost: $234,078
│  └─ Monthly Savings: $369,597
│  └─ Examples:
│     1. "alcohol recovery centers near me" (0 conv, $588)
│     2. "inpatient detox near me" (0 conv, $5,037)
│     3. "pyramid rehab" (0 conv, $1,607)
│
├─ To Monitor: 2,376 terms
│  └─ Cost: $1,399
│  └─ Reason: Low volume, insufficient data
│
└─ To Keep: 443 terms
   └─ Cost: $62,053
   └─ Examples:
      1. "rehab near me" (19 conv, CPA: $831)
      2. "rehab centers near me" (19 conv, CPA: $916)
      3. "detox near me" (19 conv, CPA: $444)
```

---

## Key Insights

### 1. Intent-Driven Decision Making
```
High-intent location-based searches ("rehab near me")
  → Kept despite risk if any conversions exist

Low-intent financial terms ("free rehab")
  → Blocked regardless of volume

Job-seeker terms ("rehab jobs")
  → Always blocked (explicit rule)
```

### 2. Data Period Detection
```
PROBLEM: Duplicate records cause cost inflation
  19 days of actual data × 12x overcount = 228x overestimate

SOLUTION:
  ├─ Detect actual_days from df['days_appeared'].max()
  ├─ Project monthly: (cost / actual_days) × 30
  └─ Example: $1,200 over 19 days = $1,895/month (not $1,200)
```

### 3. Confidence Scoring
```
High confidence =
  ├─ Long time period (days_appeared / actual_days)
  ├─ High volume (clicks / max_clicks)
  └─ Result: Recommendations based on solid data

Low confidence =
  ├─ Few days of data
  ├─ Few clicks/conversions
  └─ Action: MONITOR instead of BLOCK
```

### 4. Realistic vs Algorithmic
```
Pure algorithm says: Block 100% (all 3,055 terms are risky)
Hybrid approach says: Block 7.7% (236 terms)

Why difference?
├─ Algorithm: Sees risk scores in isolation
├─ Hybrid: Applies business logic
│  ├─ Protect high-intent searches even if new
│  ├─ Block only obvious waste (0 conversions + high spend)
│  └─ Monitor borderline cases
└─ Result: 78.7% of spend to block, 15-20% monthly savings
```

---

## Integration Points

### With AI Analyst (Claude API)
```
User: "What search terms should I block for Wellness Haven?"
        ↓
AI Analyst calls: GET /api/search-terms/negative-keywords?campaign_id=X
        ↓
Returns: Top 20 negative keyword recommendations with reasons
        ↓
AI Analyst formats and explains results
```

### With Frontend Dashboard
```
Components:
├─ Search Terms Optimizer Page
│  ├─ Filter by campaign
│  ├─ View opportunity scores
│  ├─ View risk scores
│  ├─ Sort by confidence, impact, savings
│  └─ Approve/reject recommendations
│
└─ Analytics Dashboard
   ├─ Show pending recommendations
   ├─ Track implementation status
   ├─ Display measured impact
   └─ ROI tracking
```

---

## Best Practices

1. **Monitor Confidence Scores**
   - Don't block low-confidence terms (< 30%)
   - Review medium-confidence terms (30-70%)
   - Trust high-confidence recommendations (> 70%)

2. **Watch for Data Quality Issues**
   - Check actual_days vs expected lookback_days
   - Verify no duplicate records in aggregation
   - Validate SUM() metrics

3. **Test Recommendations**
   - Block top 5 high-risk terms first
   - Measure impact after 7 days
   - Refine thresholds based on results

4. **Consider Seasonality**
   - Weekly analysis captures recent trends
   - Monthly analysis smooths volatility
   - Quarterly analysis identifies seasonal patterns

5. **Protect High-Intent Terms**
   - Don't block location-based searches lightly
   - Require multiple signals (not just 0 conversions)
   - New terms need time to convert

---

## Troubleshooting

### Issue: "All terms show risk score = 0"
**Cause:** Missing benchmark data or calculation error
**Fix:** Check `_calculate_risk_score()` logic, verify benchmarks exist

### Issue: "Monthly savings estimates seem too high"
**Cause:** Data period detection issue
**Fix:** Verify actual_days is being detected correctly
  - Check: `df['days_appeared'].max()`
  - Should be ≤ lookback_days parameter

### Issue: "High-confidence recommendation bombed"
**Cause:** Confidence algorithm doesn't account for seasonality
**Fix:** Check if period covers special events/campaigns

### Issue: "New terms getting blocked too quickly"
**Cause:** Thresholds too aggressive for low-volume terms
**Fix:** Use MONITOR category instead of BLOCK for < 10 clicks

---

## Files Reference

| File | Purpose | Lines |
|------|---------|-------|
| [app/ml/search_term_optimizer.py](app/ml/search_term_optimizer.py) | Original optimizer | ~750 |
| [app/ml/hybrid_search_optimizer.py](app/ml/hybrid_search_optimizer.py) | New hybrid approach | ~550 |
| [app/routes/search_term_optimizer_api.py](app/routes/search_term_optimizer_api.py) | REST API | ~520 |
| [app/workers/search_term_tasks.py](app/workers/search_term_tasks.py) | Celery tasks | ~390 |
| [alembic/versions/006_add_search_term_recommendations.py](alembic/versions/006_add_search_term_recommendations.py) | DB schema | ~150 |

---

## Summary

ClearPath's search term logic provides:

1. **Algorithmic Scoring** - Objective metrics (conversion rate, CPA, volume)
2. **Intent Classification** - Contextual understanding (job seeker vs patient)
3. **Business Rules** - Domain expertise (protect high-intent, block obvious waste)
4. **Decision Logic** - Actionable recommendations (Block/Monitor/Keep)
5. **Confidence Scoring** - Data quality assessment (only act on solid data)

Result: **Realistic, explainable recommendations** that balance protecting high-intent searches while eliminating obvious waste.
