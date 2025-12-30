# ML Systems Feedback Loop Analysis

## Question: Should Search Term Optimizers Be in the ML Feedback Loop?

**Short Answer:** ✅ **YES - They SHOULD be in the loop, but with some caveats**

---

## Current State

### Systems Currently IN the Feedback Loop
1. **Call Prediction Model** ✅
   - Has full feedback mechanism (Stages 1-4)
   - Learns from outcomes via ml_change_learnings
   - Gets retrained weekly with learned patterns

2. **Lead Prediction Model** ✅
   - Has full feedback mechanism (Stages 1-4)
   - Learns from outcomes via ml_change_learnings
   - Gets retrained weekly with learned patterns

### Systems NOT Currently IN the Loop (But Should Be)
3. **Search Term Keyword Optimizer** ⚠️
   - Has outcome measurement (`measure_search_term_recommendations()` task, daily at 6 AM)
   - Tracks implemented_date, measured_date, actual_impact
   - **BUT:** Does NOT feed learnings back to improve optimizer scoring
   - **Status:** One-way feedback only (measure outcomes, but don't re-optimize)

4. **Hybrid Search Term Optimizer** ⚠️
   - Uses rule-based intent classification
   - **BUT:** No outcome tracking mechanism at all
   - **Status:** No feedback integration

---

## What Search Term Optimizers Currently Do

### Phase 1: Generate Recommendations
```
Analyze 30 days of search term data
    ↓
Score keyword opportunities & negative keywords
    ↓
Save to SearchTermKeywordRecommendation table
    ↓
User implements some recommendations
```

### Phase 2: Measure Outcomes (Incomplete)
```
7 days after implementation (daily at 6 AM)
    ↓
Find "implemented" recommendations
    ↓
Measure actual_impact / actual_savings
    ↓
Mark as "measured"
    ↓
[STOPS HERE - No feedback to improve future scoring!]
```

---

## Why They Should Be in the Loop

### 1. **They Already Track Outcomes**
```
SearchTermKeywordRecommendation table has:
- estimated_monthly_impact (prediction)
- actual_impact (measured after 7 days)
- estimated_monthly_savings (for negative keywords)
- actual_savings (measured after 7 days)
```

This data should be used to:
- Adjust confidence scores when estimates are wrong
- Identify which recommendation types actually work
- Retrain the optimizer with real performance data

### 2. **They Generate Many Recommendations Daily**
- Weekly task: `optimize_search_terms_weekly()` (Sunday 2:30 AM)
- Processes all campaigns + 30 days of data
- Generates hundreds of recommendations per week
- Each one gets measured 7 days later

### 3. **Same Pattern as Call/Lead Prediction**
```
Call/Lead Prediction:
1. Generate recommendation
2. Track if implemented
3. Measure outcome
4. Extract learnings
5. Retrain model
6. Improve accuracy

Search Term Optimizer SHOULD:
1. Generate recommendation (✅ Done)
2. Track if implemented (✅ Done - SearchTermKeywordRecommendation)
3. Measure outcome (✅ Done - actual_impact field)
4. Extract learnings (❌ Missing)
5. Adjust scoring (❌ Missing)
6. Improve accuracy (❌ Missing)
```

---

## Implementation Plan: Adding Search Term Optimizers to Feedback Loop

### Stage A: Extract Learnings from Search Term Recommendations

**New Task:** `extract_search_term_learnings()` (Daily at 6:30 AM, after measurement)

```python
# Find all recommendations measured in past 30 days
measured_recs = db.query(SearchTermKeywordRecommendation).filter(
    measured_date >= 30_days_ago,
    actual_impact IS NOT NULL
)

# Extract patterns:
# Pattern: search_term_quality + campaign_category + intent_type
# Metrics:
#   - success_rate (actual_impact > estimated_impact * 0.8)
#   - avg_accuracy (actual_impact / estimated_impact)
#   - confidence (based on sample size)

# Store in new table: search_term_learnings
```

**Database Schema:**
```sql
CREATE TABLE search_term_learnings (
    id SERIAL PRIMARY KEY,
    pattern VARCHAR(255) UNIQUE,  -- e.g., "high_quality_HEALTHCARE_INFORMATIONAL"
    recommendation_type VARCHAR(50),  -- keyword_opportunity | negative_keyword
    search_term_quality VARCHAR(50),
    campaign_category VARCHAR(100),
    intent_type VARCHAR(50),
    success_rate FLOAT,
    avg_accuracy FLOAT,  -- (actual / estimated)
    confidence INT,
    measured_count INT,
    avg_impact FLOAT,
    created_at TIMESTAMP,
    updated_at TIMESTAMP
);
```

### Stage B: Adjust Scoring Based on Learnings

**Modify:** `SearchTermKeywordOptimizer.score_keyword_opportunities()`

```python
# Before scoring, load recent learnings
learnings = get_recent_search_term_learnings(confidence >= 70)

# For each search term being scored:
# 1. Identify its pattern
# 2. Find matching learnings
# 3. Apply accuracy adjustment to estimated_impact
# 4. Apply confidence adjustment to confidence_score

# Example:
# pattern = "high_quality_HEALTHCARE_INFORMATIONAL"
# learning.avg_accuracy = 0.92 (estimates are 92% accurate)
# estimated_impact = 1000
# adjusted_impact = 1000 * 0.92 = 920

opportunity_score = calculate_score_with_feedback(
    base_score=raw_score,
    learning_accuracy=pattern_learning.avg_accuracy,
    learning_confidence=pattern_learning.confidence
)
```

### Stage C: Weekly Retraining (Optional)

**New Task:** `retrain_search_term_optimizer()` (Weekly, Sunday 3 AM)

- Recalculate all benchmark thresholds
- Update scoring weights based on learned patterns
- Regenerate all recommendations with improved accuracy
- Compare new scores to old scores (measure improvement)

---

## Comparison: Current vs. Enhanced

### Current State (Now)
```
Day 1:     Generate search term recommendations
Days 2-6:  Wait for recommendations to be implemented
Day 7:     Measure outcomes (6 AM task)
Day 8+:    [Data sits unused]

Impact: No learning, scores never improve
```

### Enhanced State (Proposed)
```
Day 1:     Generate search term recommendations (with prior learnings)
Days 2-6:  Wait for recommendations to be implemented
Day 7:     Measure outcomes (6 AM task)
Day 7:     Extract learnings (6:30 AM task - NEW)
Day 8:     Use learnings for next week's recommendations (NEW)

Impact: Continuous improvement via feedback loop
```

---

## Effort & Complexity

### Easy to Add (2-3 hours)
- ✅ Create `search_term_learnings` table
- ✅ Create `extract_search_term_learnings()` task
- ✅ Query measured recommendations and pattern analysis

### Medium (4-6 hours)
- ✅ Modify `score_keyword_opportunities()` to use learnings
- ✅ Adjust confidence scores based on learning accuracy
- ✅ Test scoring with and without feedback

### Nice to Have (6-10 hours)
- ⚠️ Weekly retraining of optimizer logic
- ⚠️ Version tracking for search term optimizer rules
- ⚠️ Performance comparison of old vs. new recommendations

---

## Recommendation

### ✅ YES, Add Search Term Optimizers to Feedback Loop

**Why:**
1. They already have outcome measurement infrastructure
2. Same pattern as Call/Lead Prediction models
3. Relatively straightforward to implement
4. Will improve recommendation accuracy over time
5. Data already exists - just need to use it

**Priority:** Medium-High (After Stages 1-4 are stable)

**Timeline:**
- Phase 1: Extract learnings + apply to scoring (Week 1-2)
- Phase 2: Monitor and optimize thresholds (Week 3-4)
- Phase 3: Weekly retraining (Week 5+)

---

## Database Changes Needed

```sql
-- New table for search term learnings
CREATE TABLE search_term_learnings (
    id SERIAL PRIMARY KEY,
    pattern VARCHAR(255) UNIQUE NOT NULL,
    recommendation_type VARCHAR(50),
    search_term_quality VARCHAR(50),
    campaign_category VARCHAR(100),
    intent_type VARCHAR(50),
    success_rate FLOAT,
    avg_accuracy FLOAT,
    confidence INT,
    measured_count INT,
    avg_impact FLOAT,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    last_used_at TIMESTAMP
);

CREATE INDEX ix_search_term_learnings_pattern ON search_term_learnings (pattern);
CREATE INDEX ix_search_term_learnings_confidence ON search_term_learnings (confidence DESC);
CREATE INDEX ix_search_term_learnings_accuracy ON search_term_learnings (avg_accuracy DESC);
```

## Celery Task Schedule (Updated)

```
Daily:
  3:00 AM - measure_recommendation_outcomes (existing)
  3:15 AM - link-recommendations-to-changes (Stage 1)
  6:00 AM - measure_search_term_recommendations (existing)
  6:30 AM - extract-search-term-learnings (NEW)  ← Add this
  4:00 AM - extract-change-learnings (Stage 2)
  4:30 AM - analyze-recommendation-success (Stage 2)

Weekly (Sundays):
  2:30 AM - optimize_search_terms_historical (existing)
  3:00 AM - retrain_search_term_optimizer (NEW - Optional)
  5:00 AM - retrain-with-feedback (Stage 3)
```

---

## Summary

**Current Reality:**
- Search term optimizers measure outcomes but don't learn from them
- Call/Lead prediction models have full feedback loop
- Inconsistent approach across recommendation systems

**Future State (Proposed):**
- All recommendation systems feed outcomes back into learning
- Unified feedback loop architecture
- Continuous improvement across all models
- Better accuracy over time

**Next Action:**
Add `extract_search_term_learnings()` task and modify scoring to use learnings.

---

**Status:** Analysis Complete
**Recommendation:** ✅ Add to Feedback Loop
**Effort:** Medium (10-15 hours total)
**ROI:** High (Continuous improvement without additional data)
