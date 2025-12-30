# API Usage Examples

Complete examples of how to use the ML Call Prediction API endpoints.

---

## Authentication

All endpoints require API key authentication:

```bash
# Set your API key
export API_KEY="your-api-key-here"

# Or in headers
-H "X-API-Key: your-api-key-here"
```

---

## Base URL

**Development:** `http://localhost:8000`
**Production:** `https://clarion.clearpathtx.com/api`

---

## Endpoints

### 1. Get Model Info

**Purpose:** Check if ML model is loaded and get feature list

**Endpoint:** `GET /call-analysis/model-info`

**curl Example:**
```bash
curl -X GET "http://localhost:8000/call-analysis/model-info" \
  -H "X-API-Key: $API_KEY"
```

**Python Example:**
```python
import requests

response = requests.get(
    "http://localhost:8000/call-analysis/model-info",
    headers={"X-API-Key": "your-api-key"}
)
print(response.json())
```

**Response:**
```json
{
  "status": "loaded",
  "model_dir": "./models/call_prediction",
  "num_features": 30,
  "features": [
    "clicks",
    "impressions",
    "quality_score",
    "ctr",
    "conversions",
    "has_near_me",
    "has_inpatient",
    ...
  ]
}
```

---

### 2. Analyze Campaign Performance

**Purpose:** Get detailed analysis of what's working/not working for call generation

**Endpoint:** `POST /call-analysis/analyze`

**Request Body:**
```json
{
  "campaign_id": 22396777377,
  "lookback_days": 14
}
```

**curl Example:**
```bash
curl -X POST "http://localhost:8000/call-analysis/analyze" \
  -H "Content-Type: application/json" \
  -H "X-API-Key: $API_KEY" \
  -d '{
    "campaign_id": 22396777377,
    "lookback_days": 14
  }'
```

**Python Example:**
```python
import requests

response = requests.post(
    "http://localhost:8000/call-analysis/analyze",
    headers={"X-API-Key": "your-api-key"},
    json={
        "campaign_id": 22396777377,
        "lookback_days": 14
    }
)
data = response.json()

print(f"Total Calls: {data['analysis']['total_calls']}")
print(f"Keywords with Calls: {data['analysis']['keywords_with_calls']}")
print("\nTop Performers:")
for kw in data['analysis']['top_performers'][:5]:
    print(f"  - {kw['keyword_text']}: {kw['calls']} calls")
```

**Response:**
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
      {
        "keyword_text": "alcohol rehab near me",
        "calls": 7,
        "calls_per_click": 0.25,
        "total_cost": 280.50
      }
    ],
    "underperformers": [
      {
        "keyword_text": "treatment center",
        "total_clicks": 50,
        "total_impressions": 800,
        "total_cost": 175.00
      }
    ],
    "high_efficiency_keywords": [
      {
        "keyword_text": "detox recovery near me",
        "calls_per_click": 0.42,
        "calls": 5
      }
    ]
  }
}
```

---

### 3. Compare Time Periods

**Purpose:** Week-over-week (or any period) comparison

**Endpoint:** `POST /call-analysis/compare`

**Request Body:**
```json
{
  "campaign_id": 22396777377,
  "current_days": 7,
  "previous_days": 7
}
```

**curl Example:**
```bash
curl -X POST "http://localhost:8000/call-analysis/compare" \
  -H "Content-Type: application/json" \
  -H "X-API-Key: $API_KEY" \
  -d '{
    "campaign_id": 22396777377,
    "current_days": 7,
    "previous_days": 7
  }'
```

**JavaScript (Fetch) Example:**
```javascript
const response = await fetch('http://localhost:8000/call-analysis/compare', {
  method: 'POST',
  headers: {
    'Content-Type': 'application/json',
    'X-API-Key': 'your-api-key'
  },
  body: JSON.stringify({
    campaign_id: 22396777377,
    current_days: 7,
    previous_days: 7
  })
});

const data = await response.json();
console.log('Calls change:', data.comparison.metrics.calls.change_pct + '%');
```

**Response:**
```json
{
  "status": "success",
  "campaign_id": 22396777377,
  "comparison": {
    "current_period": "Last 7 days",
    "previous_period": "7 days before that",
    "metrics": {
      "clicks": {
        "current": 245,
        "previous": 280,
        "change_pct": -12.5,
        "direction": "down"
      },
      "impressions": {
        "current": 5200,
        "previous": 5100,
        "change_pct": 1.96,
        "direction": "up"
      },
      "conversions": {
        "current": 12,
        "previous": 10,
        "change_pct": 20.0,
        "direction": "up"
      },
      "cost": {
        "current": 1250.50,
        "previous": 1380.25,
        "change_pct": -9.4,
        "direction": "down"
      },
      "calls": {
        "current": 18,
        "previous": 15,
        "change_pct": 20.0,
        "direction": "up"
      }
    }
  }
}
```

---

### 4. Get ML Recommendations

**Purpose:** Get actionable recommendations to increase calls

**Endpoint:** `POST /call-analysis/recommendations`

**Request Body:**
```json
{
  "campaign_id": 22396777377,
  "top_n": 10
}
```

**curl Example:**
```bash
curl -X POST "http://localhost:8000/call-analysis/recommendations" \
  -H "Content-Type: application/json" \
  -H "X-API-Key: $API_KEY" \
  -d '{
    "campaign_id": 22396777377,
    "top_n": 10
  }'
```

**Python Example with Action:**
```python
import requests

response = requests.post(
    "http://localhost:8000/call-analysis/recommendations",
    headers={"X-API-Key": "your-api-key"},
    json={"campaign_id": 22396777377, "top_n": 10}
)

data = response.json()

# Print high-priority recommendations
print("HIGH PRIORITY ACTIONS:")
for rec in data['recommendations']:
    if rec['priority'] == 'high':
        print(f"\n✓ {rec['action']}")
        print(f"  Reason: {rec['reason']}")
```

**Response:**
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
    {
      "type": "match_type_optimization",
      "priority": "medium",
      "keyword": "inpatient treatment",
      "reason": "Phrase match has 80% higher call efficiency than exact match",
      "action": "Add phrase match variant of 'inpatient treatment'"
    },
    {
      "type": "pause_keyword",
      "priority": "low",
      "keyword": "treatment center",
      "reason": "Low call probability (15%) with $175.00 spend",
      "action": "Pause or reduce bids on 'treatment center'"
    }
  ]
}
```

---

### 5. Chat with AI Analyst

**Purpose:** Ask natural language questions about call performance

**Endpoint:** `POST /call-analysis/chat`

**Request Body:**
```json
{
  "question": "Comparing last two weeks, what worked and didn't work to generate calls?",
  "campaign_id": 22396777377
}
```

**curl Example:**
```bash
curl -X POST "http://localhost:8000/call-analysis/chat" \
  -H "Content-Type: application/json" \
  -H "X-API-Key: $API_KEY" \
  -d '{
    "question": "What should I do to increase calls for campaign 22396777377?",
    "campaign_id": 22396777377
  }'
```

**Python Example:**
```python
import requests

def ask_ai_analyst(question, campaign_id=None):
    response = requests.post(
        "http://localhost:8000/call-analysis/chat",
        headers={"X-API-Key": "your-api-key"},
        json={
            "question": question,
            "campaign_id": campaign_id
        }
    )
    data = response.json()
    return data['answer']

# Example usage
questions = [
    "What worked last week to generate calls?",
    "What should I do to increase calls?",
    "Which keywords are wasting money?",
    "Compare this week vs last week"
]

for q in questions:
    print(f"\nQ: {q}")
    answer = ask_ai_analyst(q, campaign_id=22396777377)
    print(f"A: {answer}\n")
```

**Example Questions:**

1. **"What worked and didn't work last week?"**
2. **"What should I do to increase calls for campaign 22396777377?"**
3. **"Which keywords generate the most calls?"**
4. **"Compare this week vs last week for campaign 22396777377"**
5. **"Why did calls decrease this week?"**
6. **"Which keywords should I pause?"**
7. **"What time of day gets the most calls?"**

**Response:**
```json
{
  "status": "success",
  "question": "Comparing last two weeks, what worked and didn't work to generate calls?",
  "answer": "Based on the data from the last two weeks:\n\n**What Worked:**\n\n1. **\"Alcohol rehab near me\" keyword** - Generated 12 calls with an exceptional 14.3 calls-per-click ratio, significantly outperforming other keywords. This keyword alone accounted for 34% of all calls.\n\n2. **Overall call volume increased 20%** - You went from 15 calls to 18 calls week-over-week, showing positive momentum.\n\n3. **Keywords with \"near me\" intent** - These showed 3x higher call rates compared to generic keywords, validating local search intent.\n\n4. **Phrase match keywords** - Generated 80% more calls per click than exact match variants.\n\n**What Didn't Work:**\n\n1. **Total clicks decreased 12.5%** (245 vs 280) - Despite getting more calls, you're getting less traffic overall. This suggests you may need bid adjustments to increase visibility.\n\n2. **5 keywords wasted $350** - Keywords like \"treatment center\", \"rehab facility\", and \"addiction help\" each received 20+ clicks but generated zero calls. These are dragging down ROI.\n\n3. **Exact match underperformance** - Your exact match keywords are costing more but generating fewer calls than phrase match variants.\n\n4. **Weekend performance dropped** - Saturday/Sunday saw 85% fewer calls despite maintaining ad spend.\n\n**Recommended Actions:**\n\n1. Increase bids by 30-50% on \"alcohol rehab near me\" and similar high-performers\n2. Add phrase match variants of your top 5 keywords\n3. Pause the 5 zero-call keywords or reduce bids by 75%\n4. Implement dayparting to reduce bids 50% on weekends\n5. Add \"near me\" versions of all service keywords\n\nEstimated Impact: +25-30% more calls with similar or lower spend.",
  "data_sources": ["comparison", "analysis"],
  "campaign_id": 22396777377
}
```

---

## TypeScript/React Integration

### Setup API Client

```typescript
// api/callAnalysis.ts

const API_BASE_URL = process.env.REACT_APP_API_URL || 'http://localhost:8000';
const API_KEY = process.env.REACT_APP_API_KEY;

export interface AnalysisRequest {
  campaign_id: number;
  lookback_days?: number;
}

export interface ComparisonRequest {
  campaign_id: number;
  current_days?: number;
  previous_days?: number;
}

export interface RecommendationRequest {
  campaign_id: number;
  top_n?: number;
}

export interface ChatRequest {
  question: string;
  campaign_id?: number;
}

class CallAnalysisAPI {
  private headers = {
    'Content-Type': 'application/json',
    'X-API-Key': API_KEY || ''
  };

  async analyze(request: AnalysisRequest) {
    const response = await fetch(`${API_BASE_URL}/call-analysis/analyze`, {
      method: 'POST',
      headers: this.headers,
      body: JSON.stringify(request)
    });
    return response.json();
  }

  async compare(request: ComparisonRequest) {
    const response = await fetch(`${API_BASE_URL}/call-analysis/compare`, {
      method: 'POST',
      headers: this.headers,
      body: JSON.stringify(request)
    });
    return response.json();
  }

  async getRecommendations(request: RecommendationRequest) {
    const response = await fetch(`${API_BASE_URL}/call-analysis/recommendations`, {
      method: 'POST',
      headers: this.headers,
      body: JSON.stringify(request)
    });
    return response.json();
  }

  async chat(request: ChatRequest) {
    const response = await fetch(`${API_BASE_URL}/call-analysis/chat`, {
      method: 'POST',
      headers: this.headers,
      body: JSON.stringify(request)
    });
    return response.json();
  }

  async getModelInfo() {
    const response = await fetch(`${API_BASE_URL}/call-analysis/model-info`, {
      method: 'GET',
      headers: this.headers
    });
    return response.json();
  }
}

export const callAnalysisAPI = new CallAnalysisAPI();
```

### Usage in Component

```tsx
import React, { useState, useEffect } from 'react';
import { callAnalysisAPI } from '../api/callAnalysis';

export const CallAnalysisDashboard = ({ campaignId }: { campaignId: number }) => {
  const [loading, setLoading] = useState(false);
  const [analysis, setAnalysis] = useState<any>(null);
  const [recommendations, setRecommendations] = useState<any[]>([]);

  useEffect(() => {
    loadData();
  }, [campaignId]);

  const loadData = async () => {
    setLoading(true);
    try {
      // Load analysis
      const analysisData = await callAnalysisAPI.analyze({
        campaign_id: campaignId,
        lookback_days: 14
      });
      setAnalysis(analysisData.analysis);

      // Load recommendations
      const recsData = await callAnalysisAPI.getRecommendations({
        campaign_id: campaignId,
        top_n: 10
      });
      setRecommendations(recsData.recommendations);
    } catch (error) {
      console.error('Error loading data:', error);
    } finally {
      setLoading(false);
    }
  };

  if (loading) return <div>Loading...</div>;

  return (
    <div>
      <h2>Call Analysis</h2>

      {/* Analysis Summary */}
      <div>
        <h3>Last 14 Days</h3>
        <p>Total Calls: {analysis?.total_calls}</p>
        <p>Avg Cost per Call: ${analysis?.avg_cost_per_call?.toFixed(2)}</p>
      </div>

      {/* Top Performers */}
      <div>
        <h3>Top Performers</h3>
        {analysis?.top_performers?.map((kw: any) => (
          <div key={kw.keyword_text}>
            {kw.keyword_text}: {kw.calls} calls
          </div>
        ))}
      </div>

      {/* Recommendations */}
      <div>
        <h3>Recommendations</h3>
        {recommendations.map((rec, idx) => (
          <div key={idx} className={`priority-${rec.priority}`}>
            <strong>{rec.action}</strong>
            <p>{rec.reason}</p>
          </div>
        ))}
      </div>
    </div>
  );
};
```

---

## Error Handling

### Common Errors

**503 Service Unavailable:**
```json
{
  "detail": "ML model not trained yet. Please run train_call_prediction_model.py first."
}
```
**Solution:** Train the model first.

**404 Not Found:**
```json
{
  "detail": "No data found for campaign 12345"
}
```
**Solution:** Check campaign ID is correct and has data.

**500 Internal Server Error:**
```json
{
  "detail": "Error message here"
}
```
**Solution:** Check server logs for details.

### Proper Error Handling

```python
import requests

def safe_api_call(endpoint, data):
    try:
        response = requests.post(
            f"http://localhost:8000{endpoint}",
            headers={"X-API-Key": "your-key"},
            json=data,
            timeout=30
        )
        response.raise_for_status()
        return response.json()
    except requests.exceptions.HTTPError as e:
        print(f"HTTP Error: {e}")
        print(f"Response: {e.response.text}")
    except requests.exceptions.Timeout:
        print("Request timed out")
    except requests.exceptions.RequestException as e:
        print(f"Request failed: {e}")
    return None
```

---

## Rate Limiting

**Current limits:** None (will be added in future)

**Best practices:**
- Cache responses for repeated questions
- Batch requests when possible
- Implement client-side rate limiting

---

## Performance Tips

1. **Use lookback_days wisely:**
   - 7 days: Fast, recent trends
   - 14 days: Balanced (recommended)
   - 30 days: Slower, more comprehensive

2. **Cache recommendations:**
   - Generate once daily
   - Store in Redis/memory
   - Refresh only when needed

3. **Batch chat questions:**
   - Combine related questions
   - Use context parameter
   - Reuse analysis results

---

## Next Steps

- Implement frontend components
- Add charts/visualizations
- Set up automated reporting
- Integrate with Google Ads API

**Happy analyzing! 📊**
