# Search Term Keyword Optimizer - Quick Reference

📁 **Full Task:** [`app/tasks/SEARCH_TERM_KEYWORD_OPTIMIZER.md`](SEARCH_TERM_KEYWORD_OPTIMIZER.md)

---

## 🎯 What You're Building

A system that answers two questions using ML:

1. **"For Forward Recovery in the last 30 days, what search terms should I make keywords?"**
2. **"Based on search terms, what keywords should I turn into negative keywords?"**

This integrates with your AI Analyst, runs weekly automatically, and tracks ROI.

---

## 📊 System Overview

```
Search Term Data (Database)
           ↓
SearchTermKeywordOptimizer (ML Model)
           ↓
   ┌───────┴───────┐
   ↓               ↓
Keyword Opportunities  Negative Keywords
(High-performing)      (Wasting budget)
   ↓               ↓
   └───────┬───────┘
           ↓
Store in Database with Scores
           ↓
API Endpoints + LLM Integration
           ↓
Natural Language Queries Work!
           ↓
Weekly Automation Measures Results
```

---

## 📋 What Gets Built (7 Components)

| Component | File | Purpose |
|-----------|------|---------|
| 1. ML Model | `app/ml/search_term_optimizer.py` | Score keywords and negative keywords |
| 2. Data Layer | `app/llm/data_fetcher.py` | Fetch search term data for analysis |
| 3. Database | `app/models/sqlalchemy_models.py` | Store recommendations |
| 4. Migration | `alembic/versions/007_add_search_term_recommendations.py` | Create tables |
| 5. Tasks | `app/workers/search_term_tasks.py` | Weekly automation + measurement |
| 6. API | `app/routes/search_term_optimizer_api.py` | Endpoints for frontend/external use |
| 7. LLM | `app/llm/query_parser.py`, `data_fetcher.py`, `prompts.py` | Natural language support |

---

## 🔑 Key Algorithms

### Keyword Opportunity Score
```
opportunity_score = (
    conversion_rate * 30% +       # High converters
    cpa_efficiency * 25% +         # Low cost
    volume_consistency * 20% +     # Regular traffic
    estimated_impact * 15% +       # Revenue potential
    quality_score * 10%            # Google quality
) * 100
```

### Negative Keyword Risk Score
```
risk_score = (
    cost_per_click * 35% +         # High cost with no ROI
    lack_of_conversions * 35% +    # Zero conversions
    volume * 20% +                 # Wasting budget at scale
    intent_mismatch * 10%          # Wrong audience
) * 100
```

### Confidence Score
```
confidence = min(
    (volume / 3) * 100,            # More appearances = higher confidence
    100
) * (1 - data_sparsity)            # Penalize limited data
```

---

## 📅 Implementation Timeline

**Phase 1: Core ML (3 hrs)**
- SearchTermKeywordOptimizer class
- Opportunity scoring algorithm
- Negative keyword scoring algorithm

**Phase 2: Data Integration (2 hrs)**
- DataFetcher extensions
- Database models
- Alembic migration

**Phase 3: Celery Tasks (1.5 hrs)**
- Weekly training task
- Weekly measurement task
- Celery Beat schedule update

**Phase 4: LLM Integration (2 hrs)**
- Query parser updates
- Data fetcher extensions
- Prompt engineering

**Phase 5: API Endpoints (1.5 hrs)**
- REST endpoints
- Response models

**Phase 6: Testing (1 hr)**
- Unit tests
- Integration tests

**Phase 7: Documentation (0.5 hrs)**
- Feature documentation
- Deployment script updates

---

## 🚀 Usage After Implementation

### Natural Language (via AI Analyst)
```
User: "For Forward Recovery in the last 30 days, what search terms should I make keywords?"

System Response:
"Based on search term analysis, here are your top 5 keyword opportunities:

1. 'inpatient detox programs' (Confidence: 95%)
   - 4 conversions, $312 cost, CPA: $78
   - Estimated impact: +$1,200/month
   - Recommend: [Exact] match

2. '30 day rehab insurance' (Confidence: 89%)
   - 3 conversions, $185 cost, CPA: $62
   - Estimated impact: +$800/month
   - Recommend: [Phrase] match

[... more ...]"
```

### API Access
```bash
# Get keyword opportunities
GET /api/search-term/keyword-opportunities?campaign_id=1&start_date=2024-11-08&end_date=2024-12-08

# Get negative keywords
GET /api/search-term/negative-keywords?campaign_id=1&start_date=2024-11-08&end_date=2024-12-08

# Implement recommendation
POST /api/search-term/implement-recommendation
Body: { recommendation_id, recommendation_type, notes }
```

---

## 📦 Database Schema

### `search_term_keyword_recommendations`
```sql
id, campaign_id, campaign_name, search_term
opportunity_score (0-100)
confidence (0-100)
conversions, cost, ctr, cpa, volume
recommended_match_type (exact/phrase/broad)
estimated_monthly_impact
status (pending/implemented/rejected/archived)
created_at, implemented_date, measured_date, actual_impact
```

### `search_term_negative_recommendations`
```sql
id, campaign_id, campaign_name, search_term
risk_score (0-100)
confidence (0-100)
clicks, cost, conversions
reason (no_conversions/high_cpa/wrong_intent/low_volume)
recommended_match_type
estimated_monthly_savings
status (pending/implemented/rejected/archived)
created_at, implemented_date, measured_date, actual_savings
```

---

## ⚙️ Weekly Automation

**Sunday 2:30 AM** (after other ML models):
- Analyze all search terms from past 30 days
- Generate keyword opportunity recommendations (top 20 per campaign)
- Generate negative keyword recommendations (top 20 per campaign)
- Store with confidence/risk scores

**Daily 6 AM**:
- Measure recommendations implemented 7 days ago
- Calculate actual vs. expected impact
- Update database with results
- Feed back to LLM for learning

---

## 🎓 Success Metrics to Track

1. **Recommendation Quality**
   - % of implemented recommendations that improve performance
   - Actual impact vs. estimated impact
   - Confidence score accuracy

2. **Business Impact**
   - New revenue from keyword recommendations
   - Budget saved from negative keywords
   - Improved campaign performance

3. **User Adoption**
   - % of recommendations implemented
   - User satisfaction ratings
   - Feedback incorporation

---

## ❓ Questions Before Starting

Confirm these settings:

1. **Volume threshold**: Minimum searches to recommend keyword? (Default: 2)
2. **CPA threshold**: What multiple of campaign average = negative? (Default: 3x)
3. **Confidence minimum**: What score to recommend? (Default: 80% for keywords, 75% for negatives)
4. **Lookback period**: Default 30 days, configurable per request? (Yes)
5. **Auto-implementation**: Should high-confidence items auto-implement? (No, require approval)
6. **Notifications**: Daily digest of top 5? (Yes)
7. **Match types**: All three (exact/phrase/broad)? (Yes)

---

## 📞 Getting Started

1. **Read Full Task**: [`SEARCH_TERM_KEYWORD_OPTIMIZER.md`](SEARCH_TERM_KEYWORD_OPTIMIZER.md)
2. **Confirm Settings**: Answer the 7 questions above
3. **Start Implementation**: Begin with Phase 1 (ML Model)
4. **Run Tests**: Execute unit tests after each phase
5. **Deploy**: Update AWS deployment scripts

---

**Status:** Ready to implement ✅
**Complexity:** Medium (3-4 experienced engineers, or 2-3 days for 1 developer)
**Dependencies:** None (uses existing infrastructure)
