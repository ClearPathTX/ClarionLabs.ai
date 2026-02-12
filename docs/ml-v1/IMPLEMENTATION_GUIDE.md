# Step-by-Step Implementation Guide

This guide walks you through implementing ML-powered call prediction from start to finish.

---

## Overview

**Total Time:** 8-12 hours (can be split over multiple days)
**Difficulty:** Medium
**Prerequisites:** Python, database access, basic ML knowledge

---

## Step 1: Verify Environment (15 minutes)

### 1.1 Check Your Setup

```bash
# Navigate to project directory
cd /Users/bencastro/Documents/ClearPath/clearpath-ml-analytics

# Activate virtual environment (if not already active)
source venv/bin/activate

# Verify Python version
python --version
# Expected: Python 3.9 or higher
```

### 1.2 Install ML Dependencies

```bash
# Install XGBoost and LightGBM
pip install xgboost lightgbm scikit-learn joblib

# Verify installation
python -c "import xgboost, lightgbm, sklearn; print('✓ All ML libraries installed')"
```

###1.3 Test Database Connection

```python
# Run in Python shell
from app.db.session import get_marketing_db
from sqlalchemy import text

db = next(get_marketing_db())
result = db.execute(text("SELECT COUNT(*) FROM call_level_data")).scalar()
print(f"✓ Found {result} calls in database")
# Expected: 504
```

**Checkpoint:** You should see "✓ Found 504 calls in database"

---

## Step 2: Train the ML Models (30-60 minutes)

### 2.1 Create Models Directory

```bash
mkdir -p models/call_prediction
```

### 2.2 Run Training Script

```bash
python scripts/train_call_prediction_model.py
```

**What happens:**
1. Loads last 120 days of keyword + call data
2. Engineers features (keyword intent, performance metrics)
3. Trains XGBoost classifier (predicts call probability)
4. Trains LightGBM regressor (predicts call volume)
5. Saves models to `models/call_prediction/`

**Expected Output:**
```
================================================================================
CALL PREDICTION MODEL TRAINING
================================================================================

[1/4] Creating training dataset...
Training dataset: 1500-2000 samples
Samples with calls: 300-400 (20-25%)
Total calls in dataset: 400-500
Date range: 2025-08-XX to 2025-11-XX

[2/4] Training ML models...
[XGBoost] Training classification model...
[LightGBM] Training regression model...

[3/4] Training Results:
  Training samples: 1200-1600
  Test samples: 300-400

  Classification Metrics:
    AUC: 0.7500-0.8500
    ACCURACY: 0.7000-0.8000

  Regression Metrics:
    MAE: 1.5000-2.5000
    RMSE: 2.0000-3.5000
    R2: 0.3000-0.6000

  Top 10 Most Important Features:
    conversions                   0.2500
    total_impressions            0.1800
    total_clicks                 0.1600
    has_near_me                  0.0900
    ...

[4/4] Saving models...

================================================================================
MODEL TRAINING COMPLETE!
================================================================================
Models saved to: ./models/call_prediction
Classification AUC: 0.XXXX
Regression MAE: X.XXXX calls
```

### 2.3 Verify Models Saved

```bash
ls -lh models/call_prediction/
```

**Expected files:**
- `classifier.pkl` (XGBoost model)
- `regressor.pkl` (LightGBM model)
- `feature_columns.pkl` (feature list)

**Checkpoint:** All 3 files exist and AUC >= 0.70

---

## Step 3: Integrate API Endpoints (15 minutes)

### 3.1 Add Router to Main App

Open `app/main.py` and make these changes:

**Before (line 14):**
```python
from app.routes import ml_api, data_api, llm_api, database_explorer, analytics_api, conversation_api, auth_api, notification_api, data_validation, blogpost_api, googleads_api
```

**After:**
```python
from app.routes import ml_api, data_api, llm_api, database_explorer, analytics_api, conversation_api, auth_api, notification_api, data_validation, blogpost_api, googleads_api, call_analysis_api
```

**Before (around line 48):**
```python
app.include_router(googleads_api.router)  # Google Ads generation endpoints
```

**After:**
```python
app.include_router(googleads_api.router)  # Google Ads generation endpoints
app.include_router(call_analysis_api.router)  # ML-powered call analysis
```

### 3.2 Copy API File to Routes

```bash
cp 1stML/code/call_analysis_api.py app/routes/
```

### 3.3 Start the Server

```bash
uvicorn app.main:app --reload --port 8000
```

**Expected output:**
```
INFO:     Uvicorn running on http://127.0.0.1:8000 (Press CTRL+C to quit)
INFO:     Started reloader process
INFO:     Started server process
INFO:     Waiting for application startup.
INFO:     ML model loaded successfully
INFO:     Application startup complete.
```

**Checkpoint:** Server starts and logs "ML model loaded successfully"

---

## Step 4: Test the Endpoints (30 minutes)

### 4.1 Test Model Info

Open browser: `http://localhost:8000/docs`

Scroll to "Call Analysis" section and try:

**GET /call-analysis/model-info**

Click "Try it out" → "Execute"

**Expected response:**
```json
{
  "status": "loaded",
  "model_dir": "./models/call_prediction",
  "num_features": 30,
  "features": ["clicks", "impressions", ...]
}
```

### 4.2 Test Campaign Analysis

**POST /call-analysis/analyze**

Request body:
```json
{
  "campaign_id": 22396777377,
  "lookback_days": 14
}
```

**Expected response:**
```json
{
  "status": "success",
  "campaign_id": 22396777377,
  "analysis": {
    "period": "Last 14 days",
    "total_keywords": 45,
    "keywords_with_calls": 12,
    "total_calls": 35,
    "total_cost": 2500.50,
    "avg_cost_per_call": 71.44,
    "top_performers": [
      {
        "keyword_text": "drug rehab",
        "calls": 8,
        "calls_per_click": 0.10,
        "total_cost": 450.25
      },
      ...
    ],
    "underperformers": [...],
    "high_efficiency_keywords": [...]
  }
}
```

### 4.3 Test Period Comparison

**POST /call-analysis/compare**

Request body:
```json
{
  "campaign_id": 22396777377,
  "current_days": 7,
  "previous_days": 7
}
```

**Expected response:**
```json
{
  "status": "success",
  "campaign_id": 22396777377,
  "comparison": {
    "current_period": "Last 7 days",
    "previous_period": "7 days before that",
    "metrics": {
      "calls": {
        "current": 18,
        "previous": 15,
        "change_pct": 20.0,
        "direction": "up"
      },
      "clicks": {
        "current": 245,
        "previous": 280,
        "change_pct": -12.5,
        "direction": "down"
      },
      ...
    }
  }
}
```

### 4.4 Test Recommendations

**POST /call-analysis/recommendations**

Request body:
```json
{
  "campaign_id": 22396777377,
  "top_n": 5
}
```

**Expected response:**
```json
{
  "status": "success",
  "campaign_id": 22396777377,
  "recommendations": [
    {
      "type": "increase_bids",
      "priority": "high",
      "keyword": "alcohol rehab near me",
      "reason": "High call probability (85%) but underperforming",
      "predicted_calls": 12,
      "current_calls": 3,
      "action": "Increase bids by 30-50% for 'alcohol rehab near me'"
    },
    {
      "type": "keyword_expansion",
      "priority": "medium",
      "keyword": "drug rehab",
      "reason": "\"Near me\" keywords have 3-5x higher call rates",
      "action": "Add keyword: 'drug rehab near me' (phrase match)"
    },
    ...
  ]
}
```

### 4.5 Test AI Chat

**POST /call-analysis/chat**

Request body:
```json
{
  "question": "Comparing last two weeks, what worked and didn't work to generate calls for campaign 22396777377?",
  "campaign_id": 22396777377
}
```

**Expected response:**
```json
{
  "status": "success",
  "question": "Comparing last two weeks, what worked and didn't work...",
  "answer": "Based on the data from the last two weeks:\n\n**What Worked:**\n1. The keyword \"alcohol rehab near me\" generated 12 calls with a 14.3 calls-per-click ratio - significantly outperforming other keywords\n2. Overall calls increased by 20% (18 calls vs 15 calls week-over-week)\n3. Keywords with \"near me\" intent showed 3x higher call rates\n\n**What Didn't Work:**\n1. Total clicks decreased by 12.5%, suggesting bid adjustments may be needed\n2. 5 keywords with 20+ clicks generated zero calls, wasting $350 in spend\n3. Exact match keywords underperformed phrase match by 80%\n\n**Recommendations:**\n- Increase bids on \"alcohol rehab near me\" and similar high-performers\n- Add phrase match variants of top keywords\n- Pause or reduce bids on the 5 zero-call keywords",
  "data_sources": ["comparison", "analysis"],
  "campaign_id": 22396777377
}
```

**Checkpoint:** All 5 endpoints return successful responses

---

## Step 5: Frontend Integration (4-6 hours)

### 5.1 Add AI Analyst Button to Dashboard

Navigate to your React dashboard component (example path):
```
Front_End_UI/clearpath-ui/src/pages/Dashboard.tsx
```

Add button near campaign selector:

```tsx
<Button
  onClick={() => setShowAIChat(true)}
  variant="outlined"
  startIcon={<ChatIcon />}
>
  Ask AI Analyst
</Button>
```

### 5.2 Create Chat Component

Create new file: `Front_End_UI/clearpath-ui/src/components/AIAnalystChat.tsx`

```tsx
import React, { useState } from 'react';
import { TextField, Button, Paper, Typography, CircularProgress } from '@mui/material';

interface AIAnalystChatProps {
  campaignId?: number;
}

export const AIAnalystChat: React.FC<AIAnalystChatProps> = ({ campaignId }) => {
  const [question, setQuestion] = useState('');
  const [answer, setAnswer] = useState('');
  const [loading, setLoading] = useState(false);

  const askQuestion = async () => {
    setLoading(true);
    try {
      const response = await fetch('http://localhost:8000/call-analysis/chat', {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          'X-API-Key': process.env.REACT_APP_API_KEY
        },
        body: JSON.stringify({ question, campaign_id: campaignId })
      });
      const data = await response.json();
      setAnswer(data.answer);
    } catch (error) {
      console.error('Error:', error);
      setAnswer('Sorry, there was an error processing your question.');
    } finally {
      setLoading(false);
    }
  };

  const quickQuestions = [
    "What worked last week to generate calls?",
    "What should I do to increase calls?",
    "Which keywords are wasting money?",
    "Compare this week vs last week"
  ];

  return (
    <Paper style={{ padding: '20px', marginTop: '20px' }}>
      <Typography variant="h6">Ask AI Analyst</Typography>

      {/* Quick question buttons */}
      <div style={{ marginBottom: '15px' }}>
        {quickQuestions.map((q) => (
          <Button
            key={q}
            size="small"
            onClick={() => setQuestion(q)}
            style={{ marginRight: '10px', marginTop: '10px' }}
          >
            {q}
          </Button>
        ))}
      </div>

      {/* Question input */}
      <TextField
        fullWidth
        multiline
        rows={3}
        value={question}
        onChange={(e) => setQuestion(e.target.value)}
        placeholder="Ask me anything about call generation..."
        variant="outlined"
      />

      {/* Submit button */}
      <Button
        variant="contained"
        color="primary"
        onClick={askQuestion}
        disabled={loading || !question}
        style={{ marginTop: '10px' }}
      >
        {loading ? <CircularProgress size={24} /> : 'Ask'}
      </Button>

      {/* Answer display */}
      {answer && (
        <Paper style={{ padding: '15px', marginTop: '20px', backgroundColor: '#f5f5f5' }}>
          <Typography variant="body1" style={{ whiteSpace: 'pre-wrap' }}>
            {answer}
          </Typography>
        </Paper>
      )}
    </Paper>
  );
};
```

### 5.3 Add to Dashboard

In `Dashboard.tsx`:

```tsx
import { AIAnalystChat } from '../components/AIAnalystChat';

// Inside your component
const [showAIChat, setShowAIChat] = useState(false);

// In your JSX
{showAIChat && (
  <AIAnalystChat campaignId={selectedCampaignId} />
)}
```

**Checkpoint:** AI chat interface appears and accepts questions

---

## Step 6: Testing & Validation (2 hours)

### 6.1 Test Real Questions

Ask these questions and verify answers make sense:

1. **"What worked last week to generate calls?"**
   - Should list top-performing keywords
   - Include specific numbers (X calls, Y% increase)
   - Mention trends

2. **"What should I do to increase calls for campaign 22396777377?"**
   - Should provide 3-5 specific recommendations
   - Each with action items
   - Prioritized by impact

3. **"Compare this week vs last week"**
   - Should show metrics comparison
   - Highlight what improved/declined
   - Suggest next actions

4. **"Which keywords are wasting money?"**
   - Should identify high-spend, zero-call keywords
   - Recommend pausing or reducing bids
   - Estimate potential savings

### 6.2 Validate Accuracy

Pick a top-performing keyword from recommendations and verify:
- [ ] It actually generated calls (check database)
- [ ] Call volume matches what AI reports
- [ ] Cost calculations are correct

### 6.3 Performance Check

Measure response times:
- [ ] /analyze: < 2 seconds
- [ ] /compare: < 1 second
- [ ] /recommendations: < 3 seconds
- [ ] /chat: < 5 seconds

**Checkpoint:** All tests pass, answers are accurate and useful

---

## Step 7: Go Live (1 hour)

### 7.1 Production Deployment

If deploying to production (now on **AWS ECS Fargate**, cluster: `clearpath-prod`):

```bash
# Legacy EC2 SSH approach - now use ECS deployment instead:
# aws ecs update-service --cluster clearpath-prod --service clearpath-backend --force-new-deployment

# Pull latest code
cd /opt/clearpath-ml-analytics
git pull origin main

# Activate venv
source venv/bin/activate

# Install dependencies
pip install -r requirements.txt

# Train model on production
python scripts/train_call_prediction_model.py

# Restart API server
sudo systemctl restart clearpath-api
```

### 7.2 Update Frontend Config

Update API endpoint in production:
```typescript
const API_URL = 'https://clarionlabs.ai/api';
```

### 7.3 Monitor Launch

- [ ] Check server logs for errors
- [ ] Test endpoints from production
- [ ] Monitor API response times
- [ ] Watch for user feedback

---

## Step 8: Maintenance (Ongoing)

### Weekly Tasks:
- [ ] Review API usage logs
- [ ] Check for errors
- [ ] Monitor response times

### Monthly Tasks:
- [ ] Retrain model with latest data
  ```bash
  python scripts/train_call_prediction_model.py
  ```
- [ ] Review feature importance changes
- [ ] Update recommendations logic if needed

### Quarterly Tasks:
- [ ] Full model evaluation
- [ ] A/B test recommendations
- [ ] Gather user feedback
- [ ] Plan improvements

---

## Troubleshooting

### Issue: Training fails with "No data found"

**Solution:**
```python
# Check if data exists
from sqlalchemy import text
from app.db.session import get_marketing_db

db = next(get_marketing_db())
result = db.execute(text("""
  SELECT COUNT(*) as total,
         MIN(date) as earliest,
         MAX(date) as latest
  FROM keyword_performance
""")).fetchone()
print(f"Total rows: {result[0]}")
print(f"Date range: {result[1]} to {result[2]}")
```

If no data, sync from Google Ads API first.

### Issue: Model AUC < 0.70

**Solution:**
- Reduce features (remove low-importance ones)
- Try different model parameters
- Get more training data (extend lookback period)

### Issue: API returns 503 "Model not trained"

**Solution:**
```bash
# Re-run training
python scripts/train_call_prediction_model.py

# Verify files exist
ls -l models/call_prediction/

# Restart API
uvicorn app.main:app --reload
```

### Issue: Chat returns generic answers

**Solution:**
- Check campaign_id is being passed correctly
- Verify data is loaded for that campaign
- Review system prompt in call_analysis_api.py
- Test with more specific questions

---

## Success Checklist

- [ ] Models trained with AUC >= 0.70
- [ ] All API endpoints return < 3 sec
- [ ] Frontend displays AI answers
- [ ] Recommendations are actionable
- [ ] Users find it helpful
- [ ] Call volume increasing

---

## Next Steps

After successful implementation:

1. **Optimize**: Tune model parameters for better accuracy
2. **Automate**: Set up cron job for monthly retraining
3. **Expand**: Add more recommendation types
4. **Integrate**: Connect to Google Ads API for auto-bidding
5. **Scale**: Apply to more campaigns

---

## Support

If you get stuck:
1. Check logs: `tail -f logs/app.log`
2. Review code in `1stML/code/`
3. Re-read analysis in `1stML/docs/ML_CALL_PREDICTION_ANALYSIS.md`
4. Test individual components separately

**You've got this! 🚀**
