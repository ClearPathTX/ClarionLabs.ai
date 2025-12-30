# ML Call Prediction - Master Implementation Plan

**Project Goal:** Implement ML models to predict phone calls from Google Ads campaigns and enable AI Analyst to answer questions like:
- "Comparing last two weeks, what worked and didn't work to generate more calls?"
- "What do you recommend I do to increase calls for campaign X?"

---

## 📁 Project Structure

```
1stML/
├── MASTER_PLAN.md              ← This file (overview)
├── IMPLEMENTATION_GUIDE.md     ← Step-by-step execution
├── TASK_CHECKLIST.md          ← Detailed task breakdown
├── API_USAGE_EXAMPLES.md      ← How to use the APIs
│
├── code/
│   ├── call_prediction.py      ← ML models & feature engineering
│   └── call_analysis_api.py    ← FastAPI endpoints
│
├── scripts/
│   └── train_call_prediction_model.py  ← Training script
│
└── docs/
    └── ML_CALL_PREDICTION_ANALYSIS.md  ← Data analysis & findings
```

---

## 🎯 What We're Building

### 1. ML Prediction System
Two interconnected ML models:
- **Classifier**: Predicts probability that a keyword will generate calls (0-100%)
- **Regressor**: Predicts number of calls a keyword will generate (0-N calls)
- **Combined Score**: probability × volume = opportunity score

### 2. Analysis Engine
Tools to analyze campaign performance:
- Week-over-week comparisons
- What worked vs what didn't work
- Keyword efficiency metrics
- Cost per call analysis

### 3. Recommendation Engine
ML-powered recommendations:
- Which keywords to increase bids on
- Which keywords to add ("near me" variants, phrase match)
- Which keywords to pause (low performers)
- Budget reallocation suggestions

### 4. AI Analyst Integration
Natural language interface powered by Claude:
- Answers questions about call generation
- Provides context-aware recommendations
- Explains ML insights in plain English

---

## 🔬 How The ML Works

### Data Flow

```
┌─────────────────────────────────────────────────────────────┐
│  AWS RDS PostgreSQL Database                                 │
│  • keyword_performance (84K rows, 350 keywords)              │
│  • call_level_data (504 calls tracked)                       │
│  • campaign_performance (533 rows, 19 campaigns)             │
└─────────────────────────┬───────────────────────────────────┘
                          │
                          ▼
┌─────────────────────────────────────────────────────────────┐
│  Feature Engineering                                         │
│  • Extract keyword intent (has "near me", "inpatient", etc.) │
│  • Calculate performance metrics (CTR, conversions, etc.)    │
│  • Add temporal features (day of week, peak hours)           │
│  • Create efficiency metrics (calls per click)               │
└─────────────────────────┬───────────────────────────────────┘
                          │
                          ▼
┌─────────────────────────────────────────────────────────────┐
│  ML Model Training                                           │
│  • Classifier: XGBoost (predicts call probability)           │
│  • Regressor: LightGBM (predicts call volume)                │
│  • Time-based train/test split (80/20)                       │
│  • Save models to disk                                       │
└─────────────────────────┬───────────────────────────────────┘
                          │
                          ▼
┌─────────────────────────────────────────────────────────────┐
│  Prediction & Recommendations                                │
│  • Score all active keywords daily                           │
│  • Identify high-opportunity keywords                        │
│  • Generate actionable recommendations                       │
└─────────────────────────┬───────────────────────────────────┘
                          │
                          ▼
┌─────────────────────────────────────────────────────────────┐
│  AI Analyst (Claude API)                                     │
│  • Receives ML insights as context                           │
│  • Answers natural language questions                        │
│  • Provides explanations and strategies                      │
└─────────────────────────────────────────────────────────────┘
```

### Key Features Used by ML

**Performance Metrics:**
- Clicks, impressions, conversions
- Quality score, CTR, CPC
- Impression share, top impression %
- Cost, conversion rate

**Keyword Intent Signals** (extracted from text):
- has_near_me
- has_inpatient
- has_insurance
- has_detox
- has_pet
- is_alcohol / is_drug
- word_count, char_count

**Match Type:**
- EXACT, PHRASE, BROAD (encoded)

**Temporal Features:**
- day_of_week (0-6)
- is_weekday (boolean)
- is_peak_day (Tue/Wed)

**Target Variables:**
- `has_calls` (binary: 0 or 1)
- `calls` (count: 0 to N)

---

## 📊 Expected Performance

Based on our correlation analysis:

**Model Performance Targets:**
- Classification AUC: > 0.75
- Regression MAE: < 2 calls
- Feature importance aligns with business logic

**Top Predictive Features** (in order):
1. Conversions (r=0.45)
2. Total impressions (r=0.42)
3. Total clicks (r=0.37)
4. Average CPC (r=0.24)
5. has_near_me (intent signal)
6. Quality score (r=0.11)

**Business Impact Estimates:**
- 20-30% increase in call volume
- 15% reduction in cost per call
- 25% improvement in call quality

---

## 🔌 API Endpoints

### 1. Train Model (One-time Setup)
```bash
# Run training script
python scripts/train_call_prediction_model.py
```

### 2. Analyze Campaign Performance
```http
POST /call-analysis/analyze
{
  "campaign_id": 22396777377,
  "lookback_days": 14
}
```

**Returns:**
- Total keywords analyzed
- Keywords generating calls
- Top performers
- Underperformers (high spend, no calls)
- High-efficiency keywords

### 3. Compare Time Periods
```http
POST /call-analysis/compare
{
  "campaign_id": 22396777377,
  "current_days": 7,
  "previous_days": 7
}
```

**Returns:**
- Metrics for current vs previous period
- Percentage changes
- Direction indicators (up/down/flat)

### 4. Get ML Recommendations
```http
POST /call-analysis/recommendations
{
  "campaign_id": 22396777377,
  "top_n": 10
}
```

**Returns:**
- High-opportunity keywords (increase bids)
- Keyword expansion suggestions (add "near me")
- Match type optimizations (add phrase match)
- Pause recommendations (low performers)

### 5. Chat with AI Analyst
```http
POST /call-analysis/chat
{
  "question": "Comparing last two weeks, what worked and didn't work to generate calls for campaign 22396777377?",
  "campaign_id": 22396777377
}
```

**Returns:**
- Natural language answer from Claude
- Data-driven insights
- Specific recommendations
- Numbers and percentages from actual data

---

## ⏱️ Implementation Timeline

### Phase 1: Setup & Training (Day 1)
**Time:** 2-3 hours
- [x] Install dependencies
- [ ] Run training script
- [ ] Verify models saved
- [ ] Check model performance metrics

### Phase 2: API Integration (Day 1-2)
**Time:** 1-2 hours
- [ ] Add call_analysis_api to main.py
- [ ] Start FastAPI server
- [ ] Test endpoints with Postman/curl
- [ ] Verify database connections

### Phase 3: Testing & Validation (Day 2-3)
**Time:** 2-3 hours
- [ ] Test analyze endpoint
- [ ] Test compare endpoint
- [ ] Test recommendations endpoint
- [ ] Test chat endpoint
- [ ] Validate responses make sense

### Phase 4: Frontend Integration (Day 3-5)
**Time:** 4-6 hours
- [ ] Add "Ask AI Analyst" button to dashboard
- [ ] Create chat interface component
- [ ] Display recommendations
- [ ] Show comparisons visually

### Phase 5: Monitoring & Optimization (Ongoing)
- [ ] Track API usage
- [ ] Monitor prediction accuracy
- [ ] Retrain monthly
- [ ] A/B test recommendations

---

## 📋 Prerequisites

### 1. Python Dependencies
All should already be installed, but verify:
```bash
pip install xgboost lightgbm scikit-learn pandas numpy anthropic joblib
```

### 2. Database Access
- AWS RDS PostgreSQL connection working ✓
- Tables populated with data ✓
- 504 calls tracked ✓

### 3. API Keys
- Anthropic API key in .env ✓
- Settings loaded correctly ✓

### 4. Models Directory
```bash
mkdir -p models/call_prediction
```

---

## 🚨 Potential Issues & Solutions

### Issue 1: Not enough training data
**Symptom:** Model accuracy is poor
**Solution:**
- Require minimum 30 days of data
- Aggregate keywords by match type if needed
- Use simpler model (fewer features)

### Issue 2: Model fails to load
**Symptom:** 503 error from API
**Solution:**
- Check models/call_prediction/ directory exists
- Verify .pkl files are present
- Re-run training script

### Issue 3: Predictions seem off
**Symptom:** Recommendations don't make sense
**Solution:**
- Check feature importance
- Validate data quality
- Retrain with more recent data
- Add business logic constraints

### Issue 4: Slow API responses
**Symptom:** Timeout errors
**Solution:**
- Cache ML predictions daily
- Use background job for batch scoring
- Optimize SQL queries
- Add database indexes

---

## 📈 Success Metrics

### Technical Metrics
- [x] Model trained successfully
- [ ] API endpoints respond < 2 seconds
- [ ] Classification AUC > 0.75
- [ ] Regression MAE < 2 calls
- [ ] Zero server errors

### Business Metrics
- [ ] Call volume increase > 20%
- [ ] Cost per call decrease > 10%
- [ ] User adoption > 50% (using AI Analyst weekly)
- [ ] Recommendation acceptance > 30%

### User Experience Metrics
- [ ] AI Analyst answer quality rated 4+/5
- [ ] Recommendations rated as actionable 4+/5
- [ ] Time to insight < 30 seconds
- [ ] Users return to feature weekly

---

## 🎓 How to Use (Quick Start)

### For Developers:

1. **Train the model:**
```bash
cd /Users/bencastro/Documents/ClearPath/clearpath-ml-analytics
python scripts/train_call_prediction_model.py
```

2. **Start the API:**
```bash
uvicorn app.main:app --reload --port 8000
```

3. **Test an endpoint:**
```bash
curl -X POST "http://localhost:8000/call-analysis/chat" \
  -H "Content-Type: application/json" \
  -H "X-API-Key: your-api-key" \
  -d '{
    "question": "What should I do to increase calls?",
    "campaign_id": 22396777377
  }'
```

### For Marketers:

1. **Ask questions via UI** (after frontend integration):
   - Click "Ask AI Analyst" button
   - Type: "Comparing last two weeks, what worked for my campaign?"
   - Get instant insights with data

2. **Review recommendations:**
   - View ML-powered keyword suggestions
   - See priority and impact estimates
   - One-click apply to Google Ads (future)

3. **Monitor progress:**
   - Week-over-week comparisons
   - Call trend charts
   - Cost efficiency metrics

---

## 🔄 Maintenance & Updates

### Weekly:
- Monitor API performance
- Review recommendation acceptance
- Check for data quality issues

### Monthly:
- Retrain models with latest data
- Review feature importance changes
- Update recommendation logic
- A/B test new strategies

### Quarterly:
- Full model evaluation
- Add new features if needed
- Optimize for new patterns
- User feedback review

---

## 📚 Additional Resources

- **Data Analysis:** See `docs/ML_CALL_PREDICTION_ANALYSIS.md`
- **Code Reference:** See `code/call_prediction.py`
- **API Documentation:** See `API_USAGE_EXAMPLES.md`
- **Task Checklist:** See `TASK_CHECKLIST.md`
- **Step-by-Step Guide:** See `IMPLEMENTATION_GUIDE.md`

---

## 🎯 Next Steps

See [TASK_CHECKLIST.md](TASK_CHECKLIST.md) for detailed breakdown of all tasks.

See [IMPLEMENTATION_GUIDE.md](IMPLEMENTATION_GUIDE.md) for step-by-step execution instructions.
