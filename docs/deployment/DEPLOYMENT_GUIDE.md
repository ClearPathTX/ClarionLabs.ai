# Deployment Guide: Search Term Keyword Optimizer

**Last Updated**: 2025-12-08
**Status**: Ready for Production Deployment
**Data Available**: 156 days (July 1 - December 4, 2025)

---

## 🚀 Pre-Deployment Checklist

### Phase Completion Status
- ✅ **Phase 1**: Core ML Model (741 lines, fully tested)
- ✅ **Phase 2**: Database Integration (2 models, 10 indexes)
- ✅ **Phase 3**: Celery Automation (4 scheduled tasks)
- ✅ **Phase 3.5**: Historical Learning Strategy (documented)
- ✅ **Phase 4**: LLM Integration (natural language queries)
- ✅ **Phase 5**: REST API (7 endpoints, Pydantic models)

### System Components Ready
- ✅ ML scoring system for keyword opportunities (0-100)
- ✅ ML scoring system for negative keywords (0-100)
- ✅ Database tables with 1.4M+ records
- ✅ Celery tasks with scheduled automation
- ✅ LLM query parser (recognizes keyword queries)
- ✅ REST API endpoints with authentication
- ✅ Documentation updated for 156-day dataset

---

## 📋 Deployment Steps

### Step 1: Environment Setup (15 minutes)

```bash
# 1. Verify environment variables are set
echo "Checking environment configuration..."

# 2. Verify database connection
python scripts/verify_db_connection.py

# 3. Build Docker containers
docker-compose build --no-cache backend

# 4. Start services
docker-compose up -d backend redis postgres
docker-compose exec backend alembic upgrade head

# 5. Verify imports
docker-compose exec -T backend python -c "
from app.ml.search_term_optimizer import SearchTermKeywordOptimizer
from app.routes.search_term_optimizer_api import router
print('✅ All imports successful')
"
```

### Step 2: Run Historical Analysis (10-15 minutes)

```bash
# Run the ONE-TIME historical analysis
# This processes ALL 156 days of available data
# Generates top 50 opportunities + 50 negatives per campaign

python scripts/run_historical_analysis.py

# OR via Docker:
docker-compose exec backend python scripts/run_historical_analysis.py

# Expected output:
# ✅ Processing SearchTermPerformance records...
# ✅ Found 69,319 unique search terms
# ✅ Analyzed across X campaigns
# ✅ Generated 50 keyword opportunities per campaign
# ✅ Generated 50 negative keywords per campaign
# ✅ Baseline established successfully
```

**⚠️ IMPORTANT**: Run this ONLY ONCE. This is the historical baseline. Weekly updates will handle new data.

### Step 3: Verify API Endpoints (5 minutes)

```bash
# Test keyword opportunities endpoint
curl -X GET "http://localhost:8000/search-terms/keyword-opportunities?limit=10" \
  -H "X-API-Key: your_api_key"

# Expected response:
# {
#   "total_count": 500,
#   "count": 10,
#   "recommendations": [...]
# }

# Test negative keywords endpoint
curl -X GET "http://localhost:8000/search-terms/negative-keywords?limit=10" \
  -H "X-API-Key: your_api_key"

# Test statistics endpoint
curl -X GET "http://localhost:8000/search-terms/statistics" \
  -H "X-API-Key: your_api_key"
```

### Step 4: Verify LLM Integration (5 minutes)

```bash
# Test natural language query about keywords
curl -X POST "http://localhost:8000/api/insights/search-terms" \
  -H "Content-Type: application/json" \
  -H "X-API-Key: your_api_key" \
  -d '{
    "user_message": "What keywords should I add to my campaign?",
    "campaign_ids": [123]
  }'

# Expected response:
# AI-generated insights about keyword opportunities with exact metrics
```

### Step 5: Enable Celery Automation (5 minutes)

```bash
# Start Celery worker (if not already running)
docker-compose up -d celery

# Start Celery beat (scheduler)
docker-compose up -d celery-beat

# Verify scheduled tasks
docker-compose exec celery celery -A app.workers.celery_app inspect scheduled

# Expected output:
# ✅ optimize_search_terms_weekly (Sunday 2:30 AM)
# ✅ measure_search_term_recommendations (Daily 6 AM)
# ✅ analyze_search_term_trends (Weekly Monday 3 AM)
```

---

## 🎯 Post-Deployment Verification

### Verify Data Ingestion
```sql
-- Check baseline recommendations created
SELECT COUNT(*) as keyword_opportunities
FROM search_term_keyword_recommendations
WHERE created_at >= NOW() - INTERVAL '1 day';

SELECT COUNT(*) as negative_keywords
FROM search_term_negative_recommendations
WHERE created_at >= NOW() - INTERVAL '1 day';

-- Should see ~50 opportunities per campaign
SELECT campaign_id, COUNT(*)
FROM search_term_keyword_recommendations
GROUP BY campaign_id;
```

### Monitor Celery Tasks
```bash
# Watch task execution
docker-compose exec celery celery -A app.workers.celery_app events --camera app.workers.tasks.EventCamera

# Check task history
docker-compose exec backend python -c "
from app.workers.celery_app import celery_app
celery_app.control.inspect().active()
celery_app.control.inspect().stats()
"
```

### Check API Logs
```bash
# View recent API activity
docker-compose logs -f backend | grep "search-terms"

# Check for errors
docker-compose logs backend | grep "ERROR"
```

---

## 📊 Data Verification

### Current Dataset
- **Time Period**: July 1 - December 4, 2025 (156 days)
- **Records**: 1.4M+ search term records
- **Unique Terms**: 69,319 unique search terms
- **Campaigns**: All campaigns with Google Ads data
- **Conversion Rate**: 0.41% (281 converting terms)

### Key Metrics
- Total Conversions: 2,605
- Total Spend: $79.5K+
- Top Performer: "rehab near me" (63.4% conversion rate)
- Seasonal Pattern: Q4 showing lower conversion rates (0.09-0.13%)

---

## 🔄 Ongoing Maintenance

### Weekly Tasks (Automatic via Celery)

**Sunday 2:30 AM**: Weekly Optimization
- Analyzes last 30 days of data
- Compares against historical baseline
- Generates top 20 emerging opportunities
- Stores new recommendations

**Daily 6 AM**: Measurement
- Finds recommendations from 7 days ago
- Calculates actual impact vs. estimated impact
- Updates recommendation status

**Monday 3 AM**: Trend Analysis
- Analyzes prediction accuracy
- Adjusts confidence multipliers
- Improves future recommendations

### Manual Monitoring

**Daily**:
- Check logs for errors: `docker-compose logs backend | grep ERROR`
- Monitor API response times
- Review Celery task execution

**Weekly**:
- Check recommendation quality and accuracy
- Review new keyword suggestions in database
- Validate negative keyword blocks

**Monthly**:
- Generate performance report
- Analyze confidence multiplier effectiveness
- Review seasonal patterns and trends

---

## 🚨 Troubleshooting

### Issue: Historical analysis fails
```bash
# Check database connection
python scripts/verify_db_connection.py

# Check for locks on tables
SELECT * FROM pg_stat_activity WHERE query LIKE '%search_term%';

# Retry historical analysis
python scripts/run_historical_analysis.py --force
```

### Issue: API returns 401 Unauthorized
```bash
# Verify API key in headers
curl -X GET "http://localhost:8000/search-terms/statistics" \
  -H "X-API-Key: $(echo $API_KEY)"

# Check API key configuration
docker-compose exec backend python -c "
from app.core.security import VALID_API_KEYS
print(VALID_API_KEYS)
"
```

### Issue: Celery tasks not executing
```bash
# Check if beat scheduler is running
docker-compose ps | grep celery

# Restart beat scheduler
docker-compose restart celery-beat

# Check scheduled tasks
docker-compose exec celery celery -A app.workers.celery_app inspect scheduled
```

### Issue: LLM queries returning errors
```bash
# Verify Claude API key
echo $ANTHROPIC_API_KEY

# Check LLM service logs
docker-compose logs backend | grep "Claude\|LLM"

# Test LLM directly
docker-compose exec backend python -c "
from app.llm.llm_service import ClaudeService
service = ClaudeService()
print('✅ Claude connection successful')
"
```

---

## 📈 Performance Expectations

### API Response Times
- Keyword opportunities list: ~200-500ms
- Negative keywords list: ~200-500ms
- Statistics endpoint: ~100-300ms
- Single recommendation detail: ~50-100ms

### Historical Analysis
- Processing time: 5-15 minutes
- Database impact: Minimal (uses indexed queries)
- Concurrent requests: No locking issues

### Weekly Tasks
- Optimization analysis: 2-5 minutes
- Measurement updates: 1-2 minutes
- Trend analysis: 1-2 minutes
- Total weekly time: ~5-10 minutes

---

## 🔐 Security Checklist

- ✅ API key authentication required for all endpoints
- ✅ Database credentials in environment variables
- ✅ Claude API key in environment variables
- ✅ No hardcoded secrets in code
- ✅ HTTPS enforced in production
- ✅ Rate limiting configured (if needed)

---

## 📝 Post-Deployment Communication

Once deployed, communicate to team:

**For AI Analyst Integration**:
- "Natural language queries about keywords now work!"
- "Ask: 'What keywords should I add?' - Get AI-powered recommendations"
- "Query: 'What's wasting my budget?' - Get blocking recommendations"

**For Technical Team**:
- "REST API endpoints available at `/search-terms/*`"
- "All endpoints require `X-API-Key` header"
- "Celery automation runs weekly on schedule"

**For Data Team**:
- "Baseline: 156 days of Google Ads data (July 1 - Dec 4, 2025)"
- "69,319 unique search terms analyzed"
- "0.41% overall conversion rate detected"
- "Ready for historical backfill when needed"

---

## 🎉 Deployment Complete!

Your system is now live with:
- ✅ All 1.4M+ search term records analyzed
- ✅ Top 50 keyword opportunities identified per campaign
- ✅ Top 50 negative keywords identified per campaign
- ✅ Automated weekly learning enabled
- ✅ REST API ready for integration
- ✅ Natural language AI insights enabled

**Next steps**:
1. Monitor logs for first week
2. Validate recommendation quality with team
3. Integrate with AI Analyst platform
4. Consider historical backfill if more data needed

---

## 📋 Rollback Plan

If issues occur, rollback is simple:

```bash
# Stop services
docker-compose down

# Revert database migration (if needed)
docker-compose exec backend alembic downgrade -1

# Restore from backup
# [Your backup procedure here]

# Restart
docker-compose up -d
```

No data is lost during rollback - all recommendations remain in database for future use.

---

**Status**: ✅ Ready for Production
**Deployment Date**: 2025-12-08
**Contact**: Your DevOps/ML team
