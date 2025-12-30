# Quick Start: Deployment in 30 Minutes

**Status**: Ready to Deploy NOW
**Data**: 156 days (July 1 - Dec 4, 2025)
**Effort**: ~30 minutes total

---

## ⚡ 30-Minute Deployment

### Minute 0-5: Environment Preparation
```bash
# Verify you're in the project directory
cd /path/to/clearpath-ml-analytics

# Verify environment variables are set
echo "API_KEY: $API_KEY"
echo "DATABASE_URL: $DATABASE_URL"
echo "ANTHROPIC_API_KEY: $ANTHROPIC_API_KEY"

# If any are missing, set them:
export API_KEY="your_api_key"
export DATABASE_URL="postgresql://user:pass@host/db"
export ANTHROPIC_API_KEY="your_claude_key"
```

### Minute 5-10: Start Services
```bash
# Start backend, database, and Redis
docker-compose up -d backend postgres redis

# Wait for services to be ready
sleep 10

# Apply database migrations
docker-compose exec backend alembic upgrade head

# Verify backend is running
curl http://localhost:8000/docs
```

### Minute 10-25: Run Historical Analysis (ONE-TIME ONLY)
```bash
# This is the critical step - analyzes all 156 days of data
# Takes 10-15 minutes
python scripts/run_historical_analysis.py

# Watch for this output:
# ✅ Analyzing SearchTermPerformance (156 days)
# ✅ Found 69,319 unique search terms
# ✅ Generating recommendations...
# ✅ Created X keyword opportunities
# ✅ Created X negative keywords
# ✅ Historical baseline established!
```

### Minute 25-30: Verify API is Working
```bash
# Test that API is responding
curl -X GET "http://localhost:8000/search-terms/statistics" \
  -H "X-API-Key: $API_KEY"

# Should return:
# {
#   "campaign_id": null,
#   "campaign_name": null,
#   "total_pending": XXX,
#   "total_implemented": 0,
#   ...
# }

# Test keyword opportunities
curl -X GET "http://localhost:8000/search-terms/keyword-opportunities?limit=5" \
  -H "X-API-Key: $API_KEY"

# Should return recommendations with scores
echo "✅ API is working!"
```

---

## 🎯 Verification Checklist

After 30 minutes, verify:

- [ ] `docker ps` shows all containers running
- [ ] Historical analysis completed successfully
- [ ] API responds to requests
- [ ] At least one keyword opportunity found in database
- [ ] At least one negative keyword found in database

---

## 🚀 You're Live!

Your system is now deployed with:

✅ All 1.4M+ search terms analyzed
✅ Top keyword opportunities identified
✅ Negative keywords identified for blocking
✅ REST API ready for integration
✅ Weekly automation ready to start

---

## 📱 Next Actions

### For Integration Teams
```python
# Use the REST API
import requests

api_key = "your_api_key"
headers = {"X-API-Key": api_key}

# Get top 10 keyword opportunities
response = requests.get(
    "http://localhost:8000/search-terms/keyword-opportunities?limit=10",
    headers=headers
)
recommendations = response.json()

# Get statistics
response = requests.get(
    "http://localhost:8000/search-terms/statistics",
    headers=headers
)
stats = response.json()
```

### For AI Analyst
```python
# Natural language queries now work!
# Users can ask:
# - "What keywords should I add?"
# - "What's wasting my budget?"
# - "Show me emerging opportunities"

# AI returns insights powered by 156-day analysis
```

### For Monitoring
```bash
# Weekly task schedule starts automatically
# Monitor logs:
docker-compose logs -f backend

# Check Celery tasks:
docker-compose exec celery celery -A app.workers.celery_app inspect active
```

---

## ⚠️ Important Notes

### DO THIS ONCE:
- ✅ Run `python scripts/run_historical_analysis.py` exactly ONE TIME
- This creates the baseline for all weekly updates
- Running it again will duplicate recommendations

### DON'T DO THIS:
- ❌ Don't manually modify search_term_keyword_recommendations before first run
- ❌ Don't run historical analysis more than once
- ❌ Don't delete the generated recommendations

### CONSIDER DOING LATER:
- 🔄 Historical backfill (extends to 730+ days)
- 📊 Configure monitoring and alerts
- 🔐 Set up production security (HTTPS, etc.)

---

## 🆘 Common Issues

### "Historical analysis already completed"
→ This is fine! It means it ran successfully. Don't run it again.

### "API returns 404"
→ Backend might still be starting. Wait 30 seconds and try again.

### "Permission denied on script"
→ `chmod +x scripts/run_historical_analysis.py`

### "Database connection refused"
→ Make sure `docker-compose up -d postgres` ran first

---

## 📊 What's Deployed

| Component | Status | Details |
|-----------|--------|---------|
| **ML Model** | ✅ | 741 lines, scoring 0-100 |
| **Database** | ✅ | 1.4M+ records, 10 indexes |
| **Automation** | ✅ | Weekly learning enabled |
| **REST API** | ✅ | 7 endpoints, authenticated |
| **LLM Integration** | ✅ | Natural language queries |
| **Documentation** | ✅ | Updated for 156-day dataset |

---

## 🎉 Success!

You're done. The system is now:

- Analyzing all 1.4M+ search term records
- Generating keyword recommendations (top 50 per campaign)
- Identifying negative keywords to block
- Learning from weekly measurements
- Ready for AI Analyst integration
- Ready for REST API consumption

**Deployment completed in ~30 minutes** ✅

---

**Questions?** See DEPLOYMENT_GUIDE.md for detailed troubleshooting.

**Next phase?** Consider historical backfill to extend data to 730+ days for stronger patterns.
