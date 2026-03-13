# AWS ML Feedback Loop Deployment Guide

## Overview

This guide covers deploying **Stage 1 & Stage 2** of the ML feedback loop to your AWS EC2 instance using Docker Compose.

**Status:** Ready for Production ✅
**Target Environment:** AWS EC2 with RDS PostgreSQL
**Deployment Method:** Docker Compose

---

## What Gets Deployed

### Stage 1: Link Recommendations to Changes ✅
- **Runs:** Daily at 3:15 AM UTC
- **Task:** Automatically links implemented recommendations to Google Ads changes
- **Files:** `recommendation_linkage_tasks.py`, API endpoint, backfill script
- **Database Columns:** match_confidence, match_method, user_confirmed, potential_match_ids

### Stage 2: Extract Learnings from Positive Changes ✅
- **Runs:** Daily at 4:00 AM UTC (after Stage 1)
- **Task:** Analyzes successful changes and extracts learning patterns
- **Files:** `change_learning_tasks.py`
- **Database Table:** ml_change_learnings
- **Success Analysis:** Runs at 4:30 AM daily

---

## Pre-Deployment Checklist

- [ ] AWS EC2 instance running (already have)
- [ ] Docker & Docker Compose installed (already have)
- [ ] PostgreSQL RDS accessible from EC2 (already have)
- [ ] Redis configured for Celery (already have)
- [ ] Git repository access
- [ ] SSH access to EC2 instance

---

## Step 1: Pull Latest Changes on EC2

SSH into your EC2 instance:

```bash
ssh -i your-key.pem ec2-user@your-ec2-ip
```

Navigate to the project directory:

```bash
cd /opt/clearpath-ml-analytics
```

Pull the latest code with Stage 1 & 2 implementation:

```bash
git pull origin main
```

Verify new files exist:

```bash
# Should exist
ls -la app/workers/change_learning_tasks.py
ls -la app/workers/recommendation_linkage_tasks.py
ls -la scripts/backfill_recommendation_linkages.py
ls -la alembic/versions/012_add_recommendation_linkage_columns.py
ls -la alembic/versions/013_add_ml_change_learnings_table.py
```

---

## Step 2: Apply Database Migrations

Run the Alembic migrations to add the new tables and columns:

```bash
# SSH into container or use docker-compose exec
docker-compose exec backend alembic upgrade head
```

This will:
1. Add columns to `google_ads_change_events` (Stage 1)
2. Create `ml_change_learnings` table (Stage 2)

Verify the migrations ran successfully:

```bash
# Check google_ads_change_events columns
docker-compose exec postgres psql -U postgres -d clarion_postgres -c "
  SELECT column_name, data_type
  FROM information_schema.columns
  WHERE table_name = 'google_ads_change_events'
  AND column_name LIKE 'match_%' OR column_name = 'user_confirmed' OR column_name = 'potential_match_ids';"

# Check ml_change_learnings table exists
docker-compose exec postgres psql -U postgres -d clarion_postgres -c "
  SELECT table_name FROM information_schema.tables
  WHERE table_name = 'ml_change_learnings';"
```

---

## Step 3: Restart Services

Restart Docker containers to pick up new code:

```bash
# Rebuild and restart containers
docker-compose down
docker-compose up -d

# Verify services are running
docker-compose ps
```

You should see:
- backend (FastAPI)
- frontend (React)
- celery (Background tasks)
- celery-beat (Scheduler)
- redis
- postgres

Check logs to ensure no errors:

```bash
docker-compose logs -f celery-beat  # Should show scheduled tasks
docker-compose logs -f celery       # Should show worker ready
docker-compose logs -f backend      # Should show API running
```

---

## Step 4: Run Backfill (Optional but Recommended)

Process historical recommendations from the last 30 days:

```bash
# Preview what will happen (dry-run)
docker-compose exec backend python scripts/backfill_recommendation_linkages.py --dry-run

# Run actual backfill
docker-compose exec backend python scripts/backfill_recommendation_linkages.py --days 30
```

This links past recommendations to their corresponding changes, so learning extraction has data to analyze.

---

## Step 5: Verify Celery Schedule

Check that both Stage 1 & Stage 2 tasks are scheduled:

```bash
docker-compose exec celery-beat celery inspect active_queues
```

Or check logs:

```bash
docker-compose logs celery-beat | grep "extract-change-learnings\|link-recommendations"
```

Expected schedule:
```
3:00 AM - measure_recommendation_outcomes
3:15 AM - link-recommendations-to-changes (Stage 1)
4:00 AM - extract-change-learnings (Stage 2)
4:30 AM - analyze-recommendation-success (Stage 2)
5:00 AM - learn-from-feedback
```

---

## Step 6: Test with Manual Task Execution

Trigger the tasks manually to test before waiting for the schedule:

```bash
# Test Stage 1 - Link recommendations
docker-compose exec backend python -c "
from app.workers.recommendation_linkage_tasks import link_recommendations_to_changes
result = link_recommendations_to_changes()
print(result)
"

# Test Stage 2 - Extract learnings
docker-compose exec backend python -c "
from app.workers.change_learning_tasks import extract_change_learnings
result = extract_change_learnings(days=30)
print(result)
"

# Test Stage 2 - Analyze success rates
docker-compose exec backend python -c "
from app.workers.change_learning_tasks import analyze_recommendation_success_rate
result = analyze_recommendation_success_rate()
print(result)
"
```

Expected output should show:
- linked_count, ambiguous_count, no_match_count (Stage 1)
- positive_changes, learnings_extracted, learnings_stored (Stage 2)
- success_rates by recommendation type (Success analysis)

---

## Step 7: Monitor Learning Data

Check what learnings were extracted:

```bash
docker-compose exec postgres psql -U postgres -d clarion_postgres -c "
  SELECT pattern, success_count, avg_impact_score, confidence, updated_at
  FROM ml_change_learnings
  ORDER BY avg_impact_score DESC
  LIMIT 10;"
```

Check recommendation-change linkages:

```bash
docker-compose exec postgres psql -U postgres -d clarion_postgres -c "
  SELECT
    match_method,
    COUNT(*) as count,
    ROUND(AVG(match_confidence), 2) as avg_confidence
  FROM google_ads_change_events
  WHERE match_method IS NOT NULL
  GROUP BY match_method;"
```

---

## Step 8: API Endpoint for User Confirmations

The new API endpoint is available for users to confirm ambiguous matches:

```bash
# Confirm a match
curl -X POST http://your-domain/change-history/recommendations/123/confirm-change/456 \
  -H "Authorization: Bearer YOUR_TOKEN" \
  -H "Content-Type: application/json"
```

Response:
```json
{
  "success": true,
  "message": "Successfully confirmed match between recommendation 123 and change 456",
  "recommendation_id": 123,
  "change_id": 456,
  "match_method": "user_confirmed"
}
```

---

## Monitoring & Troubleshooting

### View Celery Task Logs

```bash
# Watch task execution in real-time
docker-compose logs -f celery --tail=100 | grep -E "extract_change_learnings|link_recommendations"

# View specific task result
docker-compose exec redis redis-cli KEYS "celery-task-meta-*" | head -5
```

### Check Task Results

```bash
# Get task statistics
docker-compose exec backend python -c "
from app.workers.celery_app import celery_app
inspect = celery_app.control.inspect()
print('Active tasks:', inspect.active())
print('Scheduled:', inspect.scheduled())
"
```

### Database Health Check

```bash
# Check table sizes
docker-compose exec postgres psql -U postgres -d clarion_postgres -c "
  SELECT
    'google_ads_change_events' as table_name, COUNT(*) as row_count
  FROM google_ads_change_events
  WHERE recommendation_feedback_id IS NOT NULL
  UNION ALL
  SELECT
    'ml_change_learnings' as table_name, COUNT(*) as row_count
  FROM ml_change_learnings;"
```

### Common Issues

**Issue: Celery tasks not running**
```bash
# Restart celery worker and beat scheduler
docker-compose restart celery celery-beat

# Check if Redis is accessible
docker-compose exec redis redis-cli PING
# Should return: PONG
```

**Issue: Database migration failed**
```bash
# Check migration status
docker-compose exec backend alembic current
docker-compose exec backend alembic history

# Rollback if needed
docker-compose exec backend alembic downgrade -1
```

**Issue: No learnings extracted**
```bash
# Verify there are positive changes
docker-compose exec postgres psql -U postgres -d clarion_postgres -c "
  SELECT COUNT(*) FROM google_ads_change_events
  WHERE recommendation_feedback_id IS NOT NULL
  AND impact_score > 0;"

# If count is 0, run Stage 1 backfill first
docker-compose exec backend python scripts/backfill_recommendation_linkages.py --days 60
```

---

## Performance Monitoring

### Task Execution Times

```bash
docker-compose exec backend python -c "
from celery.result import AsyncResult
from app.workers.celery_app import celery_app

# Check recent task results
inspect = celery_app.control.inspect()
stats = inspect.stats()
for worker, info in stats.items():
    print(f'{worker}: {info}')
"
```

### Database Query Performance

```bash
# Check slow queries
docker-compose exec postgres psql -U postgres -d clarion_postgres -c "
  SELECT query, calls, total_time, mean_time
  FROM pg_stat_statements
  ORDER BY mean_time DESC
  LIMIT 10;"
```

---

## Next Steps (Stage 3 & 4)

### Stage 3: Improve Model Training
- Use ml_change_learnings to weight training samples
- Retrain models with successful patterns
- Create versioned models (v2.0_learned)

### Stage 4: Monitor & Deploy
- A/B test v1.0 vs v2.0 recommendations
- Track success rates for improvements
- Iterate based on real-world results

---

## Rollback Plan

If you need to rollback:

```bash
# Rollback database migrations
docker-compose exec backend alembic downgrade -2

# Restart services
docker-compose restart backend celery celery-beat
```

This will:
1. Remove ml_change_learnings table
2. Remove recommendation linkage columns
3. Disable Stage 1 & 2 tasks

---

## Support & Questions

For issues or questions:
1. Check logs: `docker-compose logs -f`
2. See implementation files:
   - `app/workers/recommendation_linkage_tasks.py` (Stage 1)
   - `app/workers/change_learning_tasks.py` (Stage 2)
   - `ML_FEEDBACK_LOOP_STAGE1_SUMMARY.md` (Architecture)

---

## Deployment Sign-Off

- **Date Deployed:** [YOUR_DATE]
- **Deployed By:** [YOUR_NAME]
- **Status:** Production ✅
- **Next Review:** Daily logs review recommended

---

**Last Updated:** 2025-12-19
**Version:** 1.0
**ML Feedback Loop Stages:** 1 & 2 Deployed
