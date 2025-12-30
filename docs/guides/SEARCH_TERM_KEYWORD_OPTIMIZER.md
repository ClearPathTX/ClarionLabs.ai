# Search Term Keyword Optimizer - Complete Implementation Task

**Status:** Planned
**Priority:** High
**Estimated Effort:** 8-10 hours
**Target Completion:** December 9-10, 2025

---

## 📋 Executive Summary

Implement a complete ML-powered system to answer two critical questions:

1. **"For [Campaign] in the last [30 days], what search terms should I make keywords?"**
2. **"Based on search terms, what keywords should I turn into negative keywords?"**

This will be a standalone feature that can be queried via natural language through the AI Analyst, accessed via API endpoints, and tracked for continuous improvement.

---

## 🎯 Success Criteria

- [ ] Users can ask natural language questions about search term optimization
- [ ] System generates keyword recommendations with confidence scores
- [ ] System generates negative keyword recommendations with savings estimates
- [ ] Recommendations are tracked and measured for ROI
- [ ] Weekly automated training on all search term data
- [ ] API endpoints for programmatic access
- [ ] Dashboard showing recommendations and results

---

## 📦 Component Breakdown

### **PHASE 1: Core ML Model** (3 hours)

#### Task 1.1: Create SearchTermKeywordOptimizer Class
**File:** `/app/ml/search_term_optimizer.py` (NEW)

**Responsibilities:**
- Load and process search term performance data
- Calculate opportunity scores for potential new keywords
- Calculate risk scores for negative keyword candidates
- Generate recommendations with confidence scores
- Track feature importance

**Key Methods:**
```python
class SearchTermKeywordOptimizer:
    def __init__(self, lookback_days: int = 30):
        pass

    def fetch_search_terms(self, campaign_ids: List[int], start_date: date, end_date: date):
        """Fetch search term performance data from database"""
        pass

    def score_keyword_opportunities(self, df: pd.DataFrame) -> pd.DataFrame:
        """
        Score search terms for keyword creation potential

        Returns DataFrame with columns:
        - search_term: The search term
        - opportunity_score: 0-100 confidence score
        - conversions: Number of conversions
        - cost: Total cost
        - ctr: Click-through rate
        - cpa: Cost per acquisition
        - volume: Number of times searched
        - recommended_match_type: exact/phrase/broad
        - estimated_monthly_impact: Expected additional revenue
        - confidence: 0-100 confidence in recommendation
        """
        pass

    def score_negative_keywords(self, df: pd.DataFrame) -> pd.DataFrame:
        """
        Score search terms that should be negative keywords

        Returns DataFrame with columns:
        - search_term: The search term to block
        - risk_score: 0-100 risk of wasting budget
        - clicks: Number of clicks
        - cost: Total cost wasted
        - conversions: Conversions achieved (if any)
        - cpa: Cost per conversion (if conversions exist)
        - cost_per_click: Average CPC
        - estimated_monthly_savings: Expected savings if negative
        - reason: Why it should be negative (no conversions, wrong intent, etc)
        - recommended_match_type: exact/phrase/broad match
        - confidence: 0-100 confidence in recommendation
        """
        pass

    def get_top_recommendations(self,
                                recommendations_df: pd.DataFrame,
                                top_n: int = 10) -> List[Dict]:
        """Get top N recommendations formatted for API/display"""
        pass

    def get_feature_importance(self) -> Dict:
        """Return factors that influence scoring"""
        pass
```

**Scoring Logic for Keyword Opportunities:**
```
opportunity_score = (
    conversion_rate_percentile * 0.30 +          # High conversion rate
    cpa_efficiency_percentile * 0.25 +           # Low cost per conversion
    volume_consistency_percentile * 0.20 +       # Regular volume
    estimated_impact_percentile * 0.15 +         # Potential revenue
    quality_score_percentile * 0.10              # Google quality
) * 100
```

**Scoring Logic for Negative Keywords:**
```
risk_score = (
    cost_per_click_percentile * 0.35 +           # High cost with no ROI
    (1 - conversion_rate_percentile) * 0.35 +    # No conversions
    volume_percentile * 0.20 +                   # Wasting budget at scale
    intent_mismatch_score * 0.10                 # Wrong audience intent
) * 100
```

**Confidence Calculation:**
```
confidence = min(
    (volume / 3) * 100,         # More appearances = higher confidence
    100
) * (1 - data_sparsity_factor)  # Penalize limited data
```

#### Task 1.2: Implement Opportunity Scoring Algorithm
**File:** `/app/ml/search_term_optimizer.py`

**Features to Calculate:**
1. **Conversion Rate**: conversions / clicks × 100
2. **Cost Per Acquisition**: total_cost / conversions (or high value if 0 conversions)
3. **Cost Per Click**: total_cost / clicks
4. **Volume Consistency**: How regularly appears in lookback period
5. **Quality Indicators**:
   - CTR percentile vs campaign average
   - Device performance (mobile vs desktop)
   - Time-of-day performance
6. **Intent Signals** (from keyword text):
   - Behavioral health keywords (rehab, treatment, inpatient)
   - Insurance/cost keywords (covered, insurance, no cost)
   - Urgency keywords (near me, urgent, now)
   - Negative signals (free, jobs, general information)

#### Task 1.3: Implement Negative Keyword Scoring Algorithm
**File:** `/app/ml/search_term_optimizer.py`

**Negative Keyword Criteria:**
```python
is_negative = (
    (clicks >= min_volume_threshold AND conversions == 0) OR
    (cpa > campaign_avg_cpa * 3 AND conversions < 3) OR
    (intent_mismatch_score > 0.7) OR
    (cost_per_click > campaign_avg_cpc * 2.5 AND conversions == 0)
)
```

**Intent Mismatch Detection:**
- Keywords with "jobs" or "careers" → not interested in treatment
- Keywords with "free" or "low cost" → may not be qualified leads
- Keywords with "information" or "guide" → informational not commercial
- Keywords with "competitor names" → brand confusion

---

### **PHASE 2: Data Integration** (2 hours)

#### Task 2.1: Extend DataFetcher for Search Term Optimization
**File:** `/app/llm/data_fetcher.py` (MODIFY)

**New Methods:**
```python
async def fetch_search_terms_for_optimization(
    self,
    campaign_ids: List[int],
    start_date: date,
    end_date: date,
    min_clicks: int = 2
) -> pd.DataFrame:
    """Fetch all search term performance data for optimization"""
    pass

async def fetch_campaign_benchmarks(
    self,
    campaign_ids: List[int],
    start_date: date,
    end_date: date
) -> Dict:
    """Fetch campaign-level averages (avg CPA, CPC, conversion rate)"""
    pass
```

#### Task 2.2: Create Database Models for Recommendations
**File:** `/app/models/sqlalchemy_models.py` (MODIFY)

**New Models:**
```python
class SearchTermKeywordRecommendation(Base):
    __tablename__ = "search_term_keyword_recommendations"

    id: Mapped[int] = mapped_column(primary_key=True)
    campaign_id: Mapped[int] = mapped_column(ForeignKey("campaigns.id"))
    campaign_name: Mapped[str]
    search_term: Mapped[str] = mapped_column(String(500), index=True)

    # Opportunity metrics
    opportunity_score: Mapped[float]  # 0-100
    confidence: Mapped[float]  # 0-100
    conversions: Mapped[int]
    cost: Mapped[float]
    ctr: Mapped[float]
    cpa: Mapped[float]
    volume: Mapped[int]

    # Recommendation details
    recommended_match_type: Mapped[str]  # exact/phrase/broad
    estimated_monthly_impact: Mapped[float]  # $ or leads
    impact_metric: Mapped[str]  # "revenue", "leads", "conversions"

    # Tracking
    created_at: Mapped[datetime] = mapped_column(default=datetime.utcnow, index=True)
    implemented_date: Mapped[Optional[datetime]]
    status: Mapped[str]  # pending/implemented/rejected/archived

    # Results tracking
    measured_date: Mapped[Optional[datetime]]
    actual_impact: Mapped[Optional[float]]
    user_notes: Mapped[Optional[str]]


class SearchTermNegativeKeywordRecommendation(Base):
    __tablename__ = "search_term_negative_recommendations"

    id: Mapped[int] = mapped_column(primary_key=True)
    campaign_id: Mapped[int] = mapped_column(ForeignKey("campaigns.id"))
    campaign_name: Mapped[str]
    search_term: Mapped[str] = mapped_column(String(500), index=True)

    # Risk metrics
    risk_score: Mapped[float]  # 0-100
    confidence: Mapped[float]  # 0-100
    clicks: Mapped[int]
    cost: Mapped[float]
    conversions: Mapped[int]
    cost_per_click: Mapped[float]

    # Recommendation details
    reason: Mapped[str]  # no_conversions/high_cpa/wrong_intent/low_volume
    recommended_match_type: Mapped[str]  # exact/phrase/broad
    estimated_monthly_savings: Mapped[float]

    # Tracking
    created_at: Mapped[datetime] = mapped_column(default=datetime.utcnow, index=True)
    implemented_date: Mapped[Optional[datetime]]
    status: Mapped[str]  # pending/implemented/rejected/archived

    # Results tracking
    measured_date: Mapped[Optional[datetime]]
    actual_savings: Mapped[Optional[float]]
    user_notes: Mapped[Optional[str]]
```

#### Task 2.3: Add Alembic Migration
**File:** `/alembic/versions/007_add_search_term_recommendations.py` (NEW)

Create migration to add the two new tables with proper indexes.

---

### **PHASE 3: Celery Tasks** (1.5 hours)

#### Task 3.1: Create Weekly Training Task
**File:** `/app/workers/search_term_tasks.py` (NEW)

```python
@shared_task(name='optimize_search_terms_weekly')
def optimize_search_terms_weekly():
    """
    Weekly task to generate keyword and negative keyword recommendations
    Runs every Sunday at 2:30 AM (after other ML models)
    """
    pass

@shared_task(name='measure_search_term_recommendations')
def measure_search_term_recommendations():
    """
    Daily task to measure implemented recommendations
    Runs daily at 6 AM
    """
    pass

@shared_task(name='analyze_search_term_trends')
def analyze_search_term_trends():
    """
    Analyze trending search terms and patterns
    Identifies emerging opportunities and threats
    """
    pass
```

#### Task 3.2: Update Celery Beat Schedule
**File:** `/app/workers/celery_app.py` (MODIFY)

Add to `beat_schedule`:
```python
'optimize-search-terms-weekly': {
    'task': 'optimize_search_terms_weekly',
    'schedule': crontab(day_of_week=6, hour=2, minute=30),  # Sunday 2:30 AM
    'options': {'expires': 3600}
},
'measure-search-term-recommendations': {
    'task': 'measure_search_term_recommendations',
    'schedule': crontab(hour=6, minute=0),  # Daily 6 AM
    'options': {'expires': 3600}
},
```

---

### **PHASE 4: LLM Integration** (2 hours)

#### Task 4.1: Update Query Parser
**File:** `/app/llm/query_parser.py` (MODIFY)

Add new metric keywords:
```python
'keyword_opportunities': [
    'search term keyword',
    'search terms keywords',
    'keywords from search terms',
    'search term as keyword',
    'make keyword from search',
    'new keywords',
    'keyword opportunities'
],
'negative_keywords': [
    'negative keyword',
    'negative keywords',
    'block search term',
    'block search',
    'pause search term',
    'bad search term',
    'wasted search'
]
```

#### Task 4.2: Update Data Fetcher for LLM
**File:** `/app/llm/data_fetcher.py` (MODIFY)

Add table mapping:
```python
'keyword_opportunities': ['search_term_keyword_recommendations'],
'negative_keywords': ['search_term_negative_recommendations']
```

Add fetch methods:
```python
async def fetch_keyword_opportunities(self, ...):
    """Fetch top keyword opportunity recommendations"""
    pass

async def fetch_negative_keyword_recommendations(self, ...):
    """Fetch negative keyword recommendations"""
    pass
```

#### Task 4.3: Update LLM Prompts
**File:** `/app/llm/prompts.py` (MODIFY)

Add system instructions:
```python
SEARCH_TERM_ANALYSIS_PROMPT = """
When analyzing search terms and recommendations, follow these rules:

1. KEYWORD OPPORTUNITIES:
   - Present top 5 keywords by opportunity score
   - Include: search term, confidence %, estimated impact, conversions, cost
   - Format: "Add keyword '[search term]' (Confidence: 95%, Est. +$1,200/month revenue)"
   - Explain why it's high-opportunity (high conversion rate, low CPA, etc.)
   - Include recommended match type (exact, phrase, or broad)

2. NEGATIVE KEYWORDS:
   - Present top 5 by risk score/savings potential
   - Include: search term, wasted clicks/cost, reason, estimated monthly savings
   - Format: "Block '[search term]' (Save ~$450/month, Reason: 0 conversions, High CPC)"
   - Explain the specific problem (no conversions, wrong intent, high cost, etc.)
   - Recommend match type (usually phrase or broad match)

3. CAMPAIGN CONTEXT:
   - Always show campaign name and date range
   - Compare to campaign benchmarks (avg CPA, CPC, conversion rate)
   - Highlight outliers (searches 3x worse than average = definitely negative)

4. CONFIDENCE & RISK:
   - Only recommend high-confidence items (>80% for keywords, >75% for negative)
   - Explain confidence factor (more volume = higher confidence)
   - Flag low-confidence items as "monitor before implementing"

5. SPECIFICITY:
   - Never say "some keywords" - list specific search terms
   - Always include metrics in brackets: cost [$245], conversions [3], CPA [$82]
   - Format search terms in quotes: "exact search term text"
"""
```

#### Task 4.4: Create Insights Generator Extension
**File:** `/app/llm/insights_generator.py` (MODIFY)

Add method:
```python
async def generate_search_term_insights(
    self,
    campaign_id: int,
    start_date: date,
    end_date: date
) -> str:
    """Generate insights about search term opportunities and risks"""
    pass
```

---

### **PHASE 5: API Endpoints** (1.5 hours)

#### Task 5.1: Create API Route Handler
**File:** `/app/routes/search_term_optimizer_api.py` (NEW)

**Endpoints:**
```
GET /api/search-term/keyword-opportunities
  Query params: campaign_id, start_date, end_date, limit, sort_by
  Response: List of keyword opportunity recommendations

GET /api/search-term/negative-keywords
  Query params: campaign_id, start_date, end_date, limit, sort_by
  Response: List of negative keyword recommendations

GET /api/search-term/opportunities/{campaign_id}/{start_date}/{end_date}
  Response: Full analysis with scores, trends, benchmarks

POST /api/search-term/implement-recommendation
  Body: { recommendation_id, recommendation_type, notes }
  Response: { success, tracking_id }

GET /api/search-term/recommendation-results/{recommendation_id}
  Response: Measured results and impact

POST /api/search-term/search-terms-analysis
  Body: { campaign_id, start_date, end_date }
  Response: Raw analysis data for frontend
```

#### Task 5.2: Add Response Models
**File:** `/app/models/responses.py` (MODIFY)

```python
class KeywordOpportunityResponse(BaseModel):
    search_term: str
    opportunity_score: float
    confidence: float
    conversions: int
    cost: float
    ctr: float
    cpa: float
    volume: int
    recommended_match_type: str
    estimated_monthly_impact: float
    impact_metric: str

class NegativeKeywordResponse(BaseModel):
    search_term: str
    risk_score: float
    confidence: float
    clicks: int
    cost: float
    conversions: int
    reason: str
    estimated_monthly_savings: float
    recommended_match_type: str
```

---

### **PHASE 6: Testing & Validation** (1 hour)

#### Task 6.1: Create Unit Tests
**File:** `/tests/test_search_term_optimizer.py` (NEW)

```python
def test_keyword_opportunity_scoring():
    """Test opportunity scoring algorithm"""
    pass

def test_negative_keyword_scoring():
    """Test negative keyword scoring algorithm"""
    pass

def test_confidence_calculation():
    """Test confidence score calculation"""
    pass

def test_api_endpoints():
    """Test all API endpoints"""
    pass

def test_celery_tasks():
    """Test Celery task execution"""
    pass
```

#### Task 6.2: Integration Tests
**File:** `/tests/test_search_term_end_to_end.py` (NEW)

- Test full flow: fetch data → score → store → retrieve via API
- Test LLM integration: natural language queries
- Test measurement: implement and measure recommendations

---

### **PHASE 7: Documentation & Deployment** (0.5 hours)

#### Task 7.1: Create Feature Documentation
**File:** `/docs/guides/SEARCH_TERM_KEYWORD_OPTIMIZER.md` (NEW)

Document:
- How to use natural language queries
- API endpoint documentation
- Recommendation interpretation
- Best practices
- Troubleshooting

#### Task 7.2: Update Deployment Scripts
**File:** `/scripts/deployment/deploy-to-aws-complete.sh` (MODIFY)

Add:
- Database migration for new tables
- Celery beat schedule updates
- Model directory initialization

---

## 📝 Implementation Sequence

**Day 1 (3 hours):**
1. ✅ Task 1.1 - Create SearchTermKeywordOptimizer class
2. ✅ Task 1.2 - Implement opportunity scoring
3. ✅ Task 1.3 - Implement negative keyword scoring

**Day 2 (4 hours):**
4. ✅ Task 2.1 - Extend DataFetcher
5. ✅ Task 2.2 - Create database models
6. ✅ Task 2.3 - Create migration
7. ✅ Task 3.1 - Create Celery tasks
8. ✅ Task 3.2 - Update beat schedule

**Day 2-3 (3 hours):**
9. ✅ Task 4.1 - Update query parser
10. ✅ Task 4.2 - Update data fetcher for LLM
11. ✅ Task 4.3 - Update prompts
12. ✅ Task 4.4 - Create insights generator

**Day 3 (2 hours):**
13. ✅ Task 5.1 - Create API endpoints
14. ✅ Task 5.2 - Add response models
15. ✅ Task 6.1 - Create unit tests
16. ✅ Task 6.2 - Integration tests

**Day 3-4 (1 hour):**
17. ✅ Task 7.1 - Documentation
18. ✅ Task 7.2 - Deployment scripts

---

## 🚀 Usage Examples After Implementation

### **Natural Language Query Examples:**

```
Q: "For Forward Recovery in the last 30 days, what search terms should I make keywords?"
A: "Based on search term analysis, here are your top keyword opportunities:

1. 'inpatient detox programs' (Confidence: 95%)
   - 4 conversions in 30 days, $312 cost, 5.2% CTR
   - CPA: $78 (well below campaign average of $145)
   - Estimated impact: +$1,200/month in revenue
   - Recommend: [Exact] match

2. '30 day rehab insurance' (Confidence: 89%)
   - 3 conversions, $185 cost, 4.1% CTR
   - CPA: $62
   - Estimated impact: +$800/month
   - Recommend: [Phrase] match

[... top 5 total ...]"

Q: "Based on search terms, what keywords should I turn into negative keywords?"
A: "Top search terms to block from wasting your budget:

1. 'free rehab centers' (Risk: 95%)
   - 12 clicks, $450 cost, 0 conversions
   - Issue: Looking for free services (not your target audience)
   - Estimated savings: $1,350/month
   - Recommend: [Phrase] match negative

2. 'rehab jobs near me' (Risk: 92%)
   - 8 clicks, $320 cost, 0 conversions
   - Issue: Wrong intent (job seeker, not treatment seeker)
   - Estimated savings: $960/month
   - Recommend: [Phrase] match negative

[... top 5 total ...]"
```

### **API Usage:**

```bash
# Get keyword opportunities
curl -X GET "http://localhost:8000/api/search-term/keyword-opportunities?campaign_id=1&start_date=2024-11-08&end_date=2024-12-08&limit=10"

# Get negative keywords
curl -X GET "http://localhost:8000/api/search-term/negative-keywords?campaign_id=1&start_date=2024-11-08&end_date=2024-12-08&limit=10"

# Implement recommendation
curl -X POST "http://localhost:8000/api/search-term/implement-recommendation" \
  -H "Content-Type: application/json" \
  -d '{
    "recommendation_id": 123,
    "recommendation_type": "keyword_opportunity",
    "notes": "Creating keyword with bid of $2.50"
  }'
```

---

## 📊 Expected Weekly Output

Every Sunday at 2:30 AM, the system will:
- ✅ Analyze all search terms from past 30 days
- ✅ Generate keyword opportunity recommendations (top 20 per campaign)
- ✅ Generate negative keyword recommendations (top 20 per campaign)
- ✅ Store in database with confidence/risk scores
- ✅ Alert users if high-impact opportunities found

Every day at 6 AM:
- ✅ Measure recommendations implemented 7 days prior
- ✅ Calculate actual vs. expected impact
- ✅ Update status in database
- ✅ Feed results back to LLM for learning

---

## ✅ Acceptance Criteria

- [ ] Natural language queries work: "What search terms should be keywords for Forward Recovery?"
- [ ] API endpoints return recommendations with confidence scores
- [ ] Weekly automation generates new recommendations
- [ ] Recommendations tracked and measured for ROI
- [ ] Confidence scores correlate with actual results
- [ ] Negative keyword recommendations save measurable budget
- [ ] Integration with existing recommendation system
- [ ] All tests passing (unit + integration)
- [ ] Documentation complete
- [ ] Deployed to AWS and working in production

---

## 🔄 Continuous Improvement

After implementation, the system will:
1. Track implemented recommendations
2. Measure actual results vs. predictions
3. Fine-tune scoring algorithms based on outcomes
4. Improve confidence scores as more data accumulates
5. Learn from user feedback (rejections, adjustments)
6. Generate trending insights (seasonal patterns, etc.)

---

## 📞 Questions & Clarifications Needed

Before starting implementation, confirm:

1. **Volume Thresholds**: What's minimum volume to recommend a keyword?
   - Suggested: 2+ searches in lookback period

2. **Cost Thresholds**: What CPA threshold makes a negative keyword?
   - Suggested: 3x campaign average CPA

3. **Confidence Minimums**: What confidence to recommend by default?
   - Suggested: >80% for keywords, >75% for negatives

4. **Time Windows**: Different lookback periods for different campaigns?
   - Suggested: 30 days default, configurable per request

5. **Auto-Implementation**: Should high-confidence recommendations implement automatically?
   - Suggested: No, require user approval first

6. **Notifications**: Should system alert users of new opportunities?
   - Suggested: Yes, daily digest of top 5 each type

---

**Ready to implement! Awaiting confirmation on above questions.**
