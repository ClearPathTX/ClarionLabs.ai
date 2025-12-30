# Search Term Logic - Quick Reference Card

## Two Approaches

### SearchTermKeywordOptimizer (Original)
```
Pure Algorithmic Scoring
├─ Conversion Rate Percentile (30%)
├─ CPA Percentile (25%)
├─ Volume Consistency (20%)
├─ Intent Signal Score (15%)
└─ Quality Score Percentile (10%)
    ↓
Keyword Opportunity Score (0-100)
Negative Risk Score (0-100)
```

### HybridSearchTermOptimizer (New)
```
Multi-Stage Analysis
├─ Intent Classification (9 categories)
├─ Risk Scoring (algorithmic)
├─ Business Rules (15 rules)
└─ Decision Logic (Block/Monitor/Keep)
    ↓
Decision + Confidence + Reasoning
```

---

## Intent Categories

| Category | Examples | Action |
|----------|----------|--------|
| **location_based** | "near me", "in Austin" | KEEP if conversions > 0 |
| **informational** | "what is", "how to" | MONITOR/BLOCK (research) |
| **job_seeker** | "jobs", "careers" | ALWAYS BLOCK (wrong audience) |
| **wrong_service** | Competitor names | BLOCK (wrong facility) |
| **financial** | "free", "cheap", "cost" | BLOCK (price-sensitive) |
| **diy_solutions** | "at home", "DIY" | MONITOR (wrong service) |
| **competitor** | "Betty Ford", "Hazelden" | BLOCK (competitor site) |
| **low_quality** | Typos, nonsense | BLOCK (spam) |
| **generic** | "rehab", "treatment" | RISK-BASED (depends on metrics) |

---

## Scoring Components

### Risk Score (0-100, higher = worse)

```
Risk = (zero_conversion × 40%) +
       (high_cpa × 30%) +
       (cost_waste × 20%) +
       (intent_mismatch × 10%)
```

**Breaking points:**
- Risk < 500 → **KEEP** (low risk)
- Risk 500-1500 → **MONITOR** (borderline)
- Risk > 1500 → **BLOCK** (high risk)

### Confidence Score (0-100, higher = better)

```
Confidence = (days_appeared% × 60%) +
             (clicks_percentage × 40%)
```

**Interpretation:**
- < 30% → Low confidence (watch out)
- 30-70% → Medium (review manually)
- > 70% → High (trust the recommendation)

---

## Decision Rules Summary

| Condition | Decision | Why |
|-----------|----------|-----|
| conversions > 0 + high-intent | KEEP | Proven winner |
| location_based + any volume | KEEP | High-intent deserves chance |
| 0 conversions + 10+ clicks | BLOCK | Clear waste |
| job_seeker intent | BLOCK | Wrong audience (always) |
| very_low_volume (< 5 clicks) | MONITOR | Need more data |
| borderline_risk (800-1500) | MONITOR | Needs review |
| competitor_name | BLOCK | Wrong facility |

---

## Monthly Savings Calculation

```
CORRECT APPROACH:
1. Identify actual data period
   actual_days = max(df['days_appeared'])

2. Calculate daily rate
   daily_cost = cost / actual_days

3. Project to 30 days
   monthly = daily_cost × 30

Example:
  Cost: $1,200 over 19 days (NOT 30)
  Daily: $1,200 / 19 = $63.16
  Monthly: $63.16 × 30 = $1,895 (not $1,200!)

WRONG APPROACH (causes 12x inflation):
  monthly = cost / 30 × 30 = cost (treats lookback as actual)
```

---

## Keyword Opportunity Scoring

### Positive Intent Signals
```
+20 "near me"          (HIGH INTENT - location)
+15 "rehab"            (Service category)
+15 "treatment"        (Service category)
+10 "insurance"        (Payment method)
+10 "inpatient"        (Specific type)
+10 "detox"            (Specific type)
 +5 "program"          (Generic service)
 +5 "help"             (Buying signal)
 +3 "center"           (Location)
```

### Negative Intent Signals
```
-25 "job"              (WRONG AUDIENCE)
-25 "career"           (WRONG AUDIENCE)
-20 "free"             (PRICE-SENSITIVE)
-15 "cheap"            (PRICE-SENSITIVE)
-15 "low cost"         (PRICE-SENSITIVE)
-15 "work"             (WRONG AUDIENCE)
-15 "wiki"             (INFORMATIONAL)
-10 "review"           (INFORMATIONAL)
-10 "information"      (INFORMATIONAL)
 -8 "how to"           (INFORMATIONAL)
 -5 "best"             (COMPARATIVE)
```

**Baseline:** 50 (neutral)
**Result:** Clipped to 0-100

---

## API Quick Reference

```bash
# Get negative keywords to block
curl -X GET "http://localhost:8000/api/search-terms/negative-keywords\
?campaign_id=123&min_risk_score=70&limit=20" \
-H "X-API-Key: your_api_key"

Response:
{
  "total_count": 236,
  "count": 20,
  "recommendations": [
    {
      "search_term": "rehab jobs",
      "risk_score": 95.5,
      "confidence": 85.0,
      "clicks": 38,
      "conversions": 0,
      "cost": 1234.56,
      "reason": "wrong_intent",
      "estimated_monthly_savings": 1973.45
    }
  ]
}

# Get keyword opportunities to create
curl -X GET "http://localhost:8000/api/search-terms/keyword-opportunities\
?campaign_id=123&min_score=70&limit=20" \
-H "X-API-Key: your_api_key"

Response:
{
  "recommendations": [
    {
      "search_term": "rehab near me",
      "opportunity_score": 89.5,
      "confidence": 92.0,
      "conversions": 19,
      "estimated_monthly_impact": 7600
    }
  ]
}

# Get stats
curl -X GET "http://localhost:8000/api/search-terms/statistics" \
-H "X-API-Key: your_api_key"

Response:
{
  "total_pending": 45,
  "total_implemented": 12,
  "total_measured": 8,
  "total_estimated_monthly_impact": 15000,
  "total_estimated_monthly_savings": 5000,
  "measured_average_confidence": 78.5
}
```

---

## Celery Tasks Schedule

```
SUNDAY 2:30 AM
└─ optimize_search_terms_weekly()
   ├─ Analyzes last 30 days
   ├─ Generates top 20 opportunities
   ├─ Generates top 20 negatives
   └─ Updates recommendations DB

MONDAY 3:00 AM
└─ analyze_search_term_trends()
   ├─ Finds high-confidence accurate recs
   ├─ Finds missed opportunities
   ├─ Calibrates confidence scores
   └─ Updates ML model

DAILY 6:00 AM
└─ measure_search_term_recommendations()
   ├─ Finds recs implemented 7+ days ago
   ├─ Calculates actual impact vs estimate
   ├─ Marks as 'measured'
   └─ Updates performance metrics

ONE-TIME at Deploy
└─ optimize_search_terms_historical()
   ├─ Analyzes 365+ days history
   ├─ Establishes baseline
   ├─ Generates top 50 opportunities
   └─ Generates top 50 negatives
```

---

## Common Pitfalls

| Problem | Cause | Fix |
|---------|-------|-----|
| "Savings seem 12x too high" | Data period inflation | Check `actual_days` detection |
| "Blocking too many terms" | Thresholds too aggressive | Use MONITOR for low-volume |
| "New terms getting blocked" | Insufficient data | Increase confidence threshold |
| "Recommendations keep changing" | Volatility in daily data | Use weekly analysis |
| "High-confidence rec failed" | Seasonality not handled | Review quarterly, not daily |

---

## Wellness Haven Example Results

```
Campaign: Wellness Haven | Leads-Search
Data: 3,055 unique search terms, 19 days actual

INTENT BREAKDOWN:
├─ generic: 2,469 (81%)
├─ location_based: 539 (18%)
├─ competitor: 14 (0.4%)
├─ diy_solutions: 3
├─ low_quality: 24
└─ wrong_service: 6

DECISION BREAKDOWN:
├─ BLOCK: 236 terms (7.7%)
│  └─ Cost: $234,078 (78.7%)
│  └─ Savings: $369,597/month
│
├─ MONITOR: 2,376 terms (77.8%)
│  └─ Cost: $1,399 (0.5%)
│  └─ Reason: Low volume, wait for signal
│
└─ KEEP: 443 terms (14.5%)
   └─ Cost: $62,053 (20.8%)
   └─ Examples: "rehab near me" (19 conv)

TOP BLOCKS:
1. "inpatient detox near me" - 0 conv, $5,037
2. "detox beds available near me" - 0 conv, $2,509
3. "substance abuse treatment near me" - 0 conv, $2,501

TOP KEEPS:
1. "rehab near me" - 19 conv, CPA $831
2. "rehab centers near me" - 19 conv, CPA $916
3. "detox near me" - 19 conv, CPA $444
```

---

## Key Takeaways

1. **Intent Matters** - Location-based "near me" searches protected, job seeker terms always blocked
2. **Data Quality First** - Detect actual data period, avoid inflation
3. **Confidence is Key** - Only act on solid data (> 70% confidence)
4. **Monitor First** - Use MONITOR for borderline cases, not BLOCK
5. **Test & Measure** - Implement top 5, measure after 7 days, refine thresholds
6. **Trust Business Logic** - Rules > pure algorithms for realistic results

---

## Files to Review

- **Main Logic:** [app/ml/hybrid_search_optimizer.py](app/ml/hybrid_search_optimizer.py)
- **Original Optimizer:** [app/ml/search_term_optimizer.py](app/ml/search_term_optimizer.py)
- **API Routes:** [app/routes/search_term_optimizer_api.py](app/routes/search_term_optimizer_api.py)
- **Background Tasks:** [app/workers/search_term_tasks.py](app/workers/search_term_tasks.py)
- **Full Guide:** [SEARCH_TERM_LOGIC_GUIDE.md](SEARCH_TERM_LOGIC_GUIDE.md)
