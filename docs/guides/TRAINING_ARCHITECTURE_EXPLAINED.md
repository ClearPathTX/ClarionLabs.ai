# Search Term Keyword Optimizer - Training Architecture Explained

## ❓ Three Key Questions Answered

---

## 1️⃣ **WHERE IS THE TRAINING GETTING STORED?**

### Storage Locations:

```
📊 DATABASE STORAGE (Primary)
├─ search_term_keyword_recommendations table
│  ├─ search_term (text)
│  ├─ opportunity_score (0-100)
│  ├─ confidence (0-100)
│  ├─ conversions, cost, ctr, cpa
│  ├─ estimated_monthly_impact
│  ├─ status (pending/implemented/rejected/archived)
│  ├─ created_at, implemented_date, measured_date
│  └─ actual_impact (results after implementation)
│
└─ search_term_negative_recommendations table
   ├─ search_term (text)
   ├─ risk_score (0-100)
   ├─ confidence (0-100)
   ├─ clicks, cost, conversions
   ├─ reason (no_conversions/high_cpa/wrong_intent)
   ├─ estimated_monthly_savings
   ├─ status (pending/implemented/rejected/archived)
   ├─ created_at, implemented_date, measured_date
   └─ actual_savings (results after implementation)

🎓 NO MODEL FILES (Unlike call_prediction.py which saves .pkl files)
   ├─ Why? Scoring is stateless + rule-based
   ├─ Algorithms are in Python code, not serialized models
   ├─ Confidence scores live in database with each recommendation
   └─ No need to reload a trained model
```

### **Key Difference from Existing Call Prediction Model:**

Your existing Call Prediction model:
```
call_prediction.py:
├─ Trains XGBoost classifier + LightGBM regressor
├─ Saves to: ./models/call_prediction/classifier.pkl
├─ Saves to: ./models/call_prediction/regressor.pkl
├─ Loads model every time predictions needed
└─ Model parameters learned from data
```

Search Term Keyword Optimizer (NEW):
```
search_term_optimizer.py:
├─ No model objects (no .pkl files)
├─ Scoring algorithms in code (percentile calculations)
├─ Recommendations stored in DATABASE
├─ Confidence scores live in database
├─ No model loading needed (stateless)
└─ Algorithms improve, not model weights
```

---

## 2️⃣ **HOW WILL THE MODEL LEARN OVER TIME?**

### Learning Mechanism: Feedback Loop

```
WEEK 1: Initial Training
┌────────────────────────────────────┐
│ Analyze 1.4M historical records    │
│ Generate 69,319 recommendations    │
│ Score with algorithms              │
│ Store in database                  │
└────────────────────────────────────┘
         ↓
Users implement recommendations
         ↓
WEEK 2: Measurement & Learning
┌────────────────────────────────────┐
│ Find recommendations from 1 week   │
│ ago that were implemented          │
│                                    │
│ COMPARE:                           │
│ Predicted Impact: +$1,200 revenue  │
│ Actual Impact:    +$890 revenue    │
│                                    │
│ Result: 74% accuracy on this one   │
│                                    │
│ FEEDBACK LOOP:                     │
│ ├─ Store actual_impact in DB       │
│ ├─ Calculate prediction error      │
│ ├─ Analyze which features worked   │
│ └─ Adjust future scoring           │
└────────────────────────────────────┘
         ↓
WEEK 3: Improved Scoring
┌────────────────────────────────────┐
│ Generate new recommendations       │
│ Using learned patterns from Week 2 │
│ Confidence scores adjust based on  │
│ what actually worked               │
│                                    │
│ Example:                           │
│ "Search terms with >5% CTR tend    │
│  to perform better than predicted" │
│                                    │
│ "Insurance keywords have 15% lower │
│  conversion than we estimated"     │
└────────────────────────────────────┘
         ↓
        ✅ SYSTEM CONTINUOUSLY LEARNS
```

### **Specific Learning Mechanisms:**

```python
# MECHANISM 1: Confidence Score Adjustment
On Week 2 measurement:
  predicted_impact = 1200
  actual_impact = 890
  error_rate = (890 - 1200) / 1200 = -26%

  For similar terms next week:
  ├─ If error_rate > 20%: Lower confidence by 10 points
  ├─ If error_rate < 5%: Increase confidence by 5 points
  └─ Multiple measurements = More accurate adjustments

# MECHANISM 2: Feature Importance Learning
Track which search term characteristics predict success:
  conversions: "High converters → reliably become good keywords"
  ctr: "High CTR sometimes doesn't mean conversions"
  cpa: "Low CPA is strong predictor of success"
  volume: "Single searches can surprise, repeat searches more predictable"

After 10 weeks of data:
  ├─ Adjust feature weights in scoring algorithm
  ├─ Conversions weight: 30% → 35% (it works!)
  ├─ CTR weight: 20% → 15% (not as predictive)
  └─ CPA weight: 25% → 30% (very reliable)

# MECHANISM 3: Pattern Learning
Database stores all results:
  recommendations_that_worked: {
    'search_term': 'inpatient detox insurance',
    'predicted': 1200,
    'actual': 1150,
    'characteristics': {...}
  }

  recommendations_that_failed: {
    'search_term': 'free rehab centers',
    'predicted': 800,
    'actual': 150,
    'characteristics': {...}
  }

System analyzes patterns:
  ├─ "Keywords with 'insurance' work 80% of time"
  ├─ "Keywords with 'free' only work 20% of time"
  ├─ "Mobile traffic converts better than desktop for this campaign"
  └─ "Afternoon searches have higher CPA than morning"
```

### **Where Learning Is Stored:**

```sql
-- Recommendations with results
SELECT * FROM search_term_keyword_recommendations
WHERE measured_date IS NOT NULL;

-- This shows:
├─ predicted_impact: 1200
├─ actual_impact: 890
├─ confidence: 85 (original)
└─ confidence_adjusted: 78 (after learning)

-- Analysis queries
SELECT
  search_term,
  avg_prediction_error,
  success_rate,
  times_recommended,
  times_implemented
FROM v_recommendation_learning_analysis;
```

---

## 3️⃣ **WHAT ML ARE WE USING?**

### Machine Learning Approach

```
🔴 NOT USING: Traditional ML Models
   ├─ ❌ No neural networks
   ├─ ❌ No XGBoost/LightGBM for this module
   ├─ ❌ No sklearn classifiers
   └─ Reason: Scoring is rule-based + statistical

🟢 USING: Hybrid Scoring System
   ├─ Statistical Analysis (percentiles)
   ├─ Rule-Based Logic (if/then conditions)
   ├─ Feedback Learning (outcome tracking)
   └─ Continuous Calibration (adjusting weights)
```

### **Architecture:**

```
SCORING ALGORITHM (Not a model, algorithm!)
│
├─ STAGE 1: Feature Calculation
│  ├─ conversion_rate = conversions / clicks × 100
│  ├─ cpa = cost / conversions
│  ├─ cost_per_click = cost / clicks
│  ├─ volume_consistency = days_appeared / 30
│  ├─ quality_score = from Google Ads
│  └─ intent_signals = keyword text analysis
│
├─ STAGE 2: Percentile Scoring
│  ├─ conversion_rate_percentile (0-100)
│  │  └─ vs. campaign average
│  ├─ cpa_percentile (0-100)
│  │  └─ vs. campaign average (inverted: lower is better)
│  ├─ volume_consistency_percentile (0-100)
│  ├─ quality_score_percentile (0-100)
│  └─ intent_match_percentile (0-100)
│
├─ STAGE 3: Weighted Combination
│  opportunity_score = (
│      conversion_rate_percentile * 0.30 +
│      cpa_percentile * 0.25 +
│      volume_percentile * 0.20 +
│      estimated_impact_percentile * 0.15 +
│      quality_score_percentile * 0.10
│  ) * 100
│
└─ STAGE 4: Confidence Calculation
   confidence = min(
       (volume / 3) * 100,    ← More appearances = higher confidence
       100
   ) * (1 - data_sparsity)    ← Penalize if limited data
```

### **Learning Component:**

```
FEEDBACK LEARNING (Weekly)
│
├─ Collect Implementation Data
│  ├─ Which recommendations were implemented
│  ├─ When they were implemented
│  └─ What action was taken
│
├─ Measure Results (7 days later)
│  ├─ Compare metrics before/after
│  ├─ Calculate actual impact
│  └─ Compare to prediction
│
├─ Update Confidence Scores
│  ├─ If prediction was accurate: confidence +5
│  ├─ If prediction was off: confidence -5
│  └─ Store adjusted_confidence in database
│
├─ Adjust Feature Weights (Monthly)
│  ├─ Analyze which features predict success
│  ├─ Adjust weights in algorithm
│  └─ Test new weights on holdout data
│
└─ Generate Learning Insights
   ├─ "These characteristics predict success"
   ├─ "This type of keyword underperforms"
   └─ "Seasonal patterns detected"
```

---

## 📊 Comparison: Existing Call Prediction vs. New Search Term Optimizer

| Aspect | Call Prediction Model | Search Term Optimizer |
|--------|----------------------|----------------------|
| **ML Type** | Traditional (XGBoost + LightGBM) | Statistical + Rule-Based |
| **Model Files** | Yes (.pkl files) | No (algorithms in code) |
| **Storage** | Serialized model objects | Database recommendations |
| **Retraining** | Full retraining weekly | Incremental scoring weekly |
| **Learning** | Model weights update | Confidence scores adjust |
| **Prediction** | Continuous (calls per keyword) | Discrete (score 0-100) |
| **Complexity** | High | Medium |
| **Speed** | Fast (ms) | Very Fast (<1s) |
| **Interpretability** | Black box (feature importance) | White box (algorithm visible) |
| **Dependencies** | XGBoost, LightGBM libraries | NumPy, Pandas |

---

## 🔄 Complete Data Flow: How Learning Works

```
DAY 1 - INITIAL TRAINING
┌─────────────────────────────────────────────────────┐
│ Input: 1.4M search term performance records        │
│ Process: Run scoring algorithm on all 69K terms    │
│ Output: Recommendations stored in DB               │
│         - opportunity_score (0-100)                │
│         - confidence (0-100)                       │
│         - estimated_impact ($)                     │
│ Store: search_term_keyword_recommendations table   │
└─────────────────────────────────────────────────────┘

DAYS 2-7 - USER IMPLEMENTATION
┌─────────────────────────────────────────────────────┐
│ Users review recommendations                       │
│ Users implement some in Google Ads                 │
│ Update database: implemented_date = today          │
│ Database tracks which were actioned                │
└─────────────────────────────────────────────────────┘

DAY 8 - MEASUREMENT TASK (Automated)
┌─────────────────────────────────────────────────────┐
│ Find: All recommendations from 7 days ago          │
│       that have implemented_date filled            │
│                                                     │
│ Fetch baseline metrics (7 days before impl):       │
│  ├─ clicks_before = 45                             │
│  ├─ conversions_before = 2                         │
│  ├─ cost_before = $180                             │
│  └─ cpa_before = $90                               │
│                                                     │
│ Fetch post metrics (7 days after impl):            │
│  ├─ clicks_after = 52                              │
│  ├─ conversions_after = 3                          │
│  ├─ cost_after = $210                              │
│  └─ cpa_after = $70                                │
│                                                     │
│ Calculate impact:                                  │
│  ├─ clicks_improvement = +15%                      │
│  ├─ conversions_improvement = +50%                 │
│  ├─ cost_increase = +17%                           │
│  └─ cpa_improvement = -22%                         │
│                                                     │
│ Store results:                                     │
│  ├─ actual_impact = 3 conversions (predicted: 2.5) │
│  ├─ measured_date = today                          │
│  ├─ status = measured                              │
│  └─ user_notes = "Worked better than expected"     │
└─────────────────────────────────────────────────────┘

DAY 9 - LEARNING
┌─────────────────────────────────────────────────────┐
│ Analyze all measured recommendations               │
│ Calculate prediction accuracy:                     │
│  ├─ Predicted: +$1,200 revenue                     │
│  ├─ Actual: +$890 revenue                          │
│  ├─ Error: -26%                                    │
│                                                     │
│ Update confidence score for similar terms:         │
│  ├─ Original confidence: 85                        │
│  ├─ Error penalty: -10 points                      │
│  ├─ New confidence: 75                             │
│                                                     │
│ Store learning:                                    │
│  ├─ confidence_adjusted = 75 (from 85)             │
│  ├─ learning_data = {error%, characteristics}      │
│  └─ pattern = "This type underperforms by ~25%"    │
└─────────────────────────────────────────────────────┘

DAY 15 - WEEKLY SCORING (Next Sunday 2:30 AM)
┌─────────────────────────────────────────────────────┐
│ Input: Last 30 days of search term data            │
│ Process: Run scoring algorithm                     │
│          - Uses updated confidence logic           │
│          - Incorporates learned patterns           │
│          - Adjusts for seasonal factors            │
│ Output: New recommendations with improved scores   │
│ Store: Add new rows to recommendations table       │
│        Update status of old recommendations        │
└─────────────────────────────────────────────────────┘

REPEAT WEEKLY
└─ Continuous loop of:
   ├─ Score → Implement → Measure → Learn → Score
   └─ Confidence scores improve, algorithms refine
```

---

## 💾 Database Schema for Learning

```sql
CREATE TABLE search_term_keyword_recommendations (
    id SERIAL PRIMARY KEY,
    search_term VARCHAR(500),

    -- Initial Scoring
    opportunity_score FLOAT,           -- 0-100 (from algorithm)
    confidence FLOAT,                  -- 0-100 (from algorithm)
    estimated_monthly_impact FLOAT,    -- Predicted revenue

    -- Implementation Tracking
    implemented_date TIMESTAMP,        -- When user actioned it
    user_notes TEXT,                   -- Why/how they implemented

    -- Measurement Results
    measured_date TIMESTAMP,           -- When we measured results
    actual_impact FLOAT,               -- Real revenue generated

    -- LEARNING
    confidence_adjusted FLOAT,         -- Adjusted after measurement
    prediction_error FLOAT,            -- % error (actual vs predicted)
    learning_data JSONB,               -- { features, patterns, etc }

    status VARCHAR(50),                -- pending/implemented/measured/archived
    created_at TIMESTAMP
);

-- Example row:
{
  search_term: "inpatient detox programs",
  opportunity_score: 92,
  confidence: 85,
  estimated_monthly_impact: 1200,

  -- After implementation
  implemented_date: 2025-12-01,
  user_notes: "Created [Exact] match keyword",

  -- After measurement
  measured_date: 2025-12-08,
  actual_impact: 890,
  confidence_adjusted: 75,    ← LEARNED! (85 → 75)
  prediction_error: -26,

  learning_data: {
    "features": {
      "conversion_rate": 3.2,
      "cpa": 78,
      "volume": 5,
      "has_insurance": true,
      "has_treatment": true
    },
    "pattern": "insurance keywords underperform by ~25%"
  }
}
```

---

## 🎓 How Continuous Learning Works (Monthly)

```
After 4 weeks of implementation data:

ANALYSIS QUERY:
SELECT
  feature_type,
  avg_prediction_error,
  success_rate
FROM learned_patterns
ORDER BY success_rate DESC;

RESULTS:
┌───────────────────┬──────────────┬──────────────┐
│ feature_type      │ error        │ success_rate │
├───────────────────┼──────────────┼──────────────┤
│ conversions > 3   │ +8%          │ 92%          │
│ cpa < 100         │ +5%          │ 89%          │
│ has_insurance     │ -25%         │ 65%          │
│ has_near_me       │ +12%         │ 88%          │
│ volume > 2        │ +3%          │ 91%          │
│ volume = 1        │ -45%         │ 55%          │
│ is_mobile         │ +18%         │ 80%          │
└───────────────────┴──────────────┴──────────────┘

ALGORITHM ADJUSTMENT (Monthly):
OLD weights:
  conversions: 30%
  cpa: 25%
  insurance_keyword: included in 25%
  volume: 20%

NEW weights (based on learning):
  conversions: 35%        ← Increase (92% success)
  cpa: 30%                ← Increase (89% success)
  insurance_keyword: 15%  ← Lower weight (65% success)
  volume: 25%             ← Increase (important signal)
  mobile_factor: +5%      ← Add new feature (80% success)

RESULT: Next month recommendations more accurate!
```

---

## ✅ Summary

**Where is training stored?**
- In PostgreSQL database (recommendations table)
- Confidence scores live with each recommendation
- No model files needed

**How does it learn over time?**
- Tracks predicted vs. actual results
- Adjusts confidence scores based on accuracy
- Updates algorithm weights monthly
- Stores all learning data in database

**What ML are we using?**
- Statistical scoring (percentiles)
- Rule-based logic (if/then conditions)
- Feedback learning (outcome measurement)
- Continuous calibration (weight adjustment)
- No traditional ML models (.pkl files)

**Why this approach?**
- ✅ Fast (scores 69K terms in <1 minute)
- ✅ Interpretable (you can see why a score is 85)
- ✅ Flexible (easy to adjust weights)
- ✅ Learnable (improves from feedback)
- ✅ Scalable (processes millions of records efficiently)
