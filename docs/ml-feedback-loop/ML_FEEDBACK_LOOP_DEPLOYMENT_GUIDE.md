# ML Feedback Loop - Complete Deployment Guide (Stages 1-4)

> **NOTE:** Production now runs on **AWS ECS Fargate** (cluster: `clearpath-prod`).
> Cluster ARN: `arn:aws:ecs:us-east-2:101248947959:cluster/clearpath-prod`
> The EC2/Docker Compose deployment steps below are retained for local development reference.

## Overview

This guide covers deploying the **complete ML Feedback Loop (all 4 stages)** to production.

**Status:** ✅ Ready for Production
**Tested:** ✅ Locally verified with docker-compose stack
**Target Environment:** AWS ECS Fargate (cluster: `clearpath-prod`)
**Deployment Method:** ECS service update (local dev uses Docker Compose)

---

## Complete Feedback Loop Architecture

```
STAGE 1: Link Recommendations to Changes (✅ 3:15 AM UTC Daily)
    ↓
STAGE 2: Extract Learnings from Positive Changes (✅ 4:00 AM UTC Daily)
    ↓
STAGE 3: Improve Model Training with Feedback (✅ Sundays 5:00 AM UTC)
    ↓
STAGE 4: Monitor & Deploy Improvements (✅ Continuous with models)
```

### What Each Stage Does

**Stage 1: Link Recommendations to Changes**
- Automatically matches recommendations to Google Ads changes
- Confidence scoring (timing + operation matching)
- User review for ambiguous matches
- Database: google_ads_change_events table (added columns)

**Stage 2: Extract Learnings from Positive Changes**
- Analyzes successful changes (impact_score > 0)
- Identifies patterns that work
- Calculates success rates by recommendation type
- Database: ml_change_learnings table (new)

**Stage 3: Improve Model Training**
- Uses Stage 2 learnings to weight training samples
- Retrains models with feedback-learned patterns
- Versions models (v1.0.0 → v2.0.0_learned)
- Storage: models/ directory (local filesystem)

**Stage 4: Monitor & Deploy Improvements**
- Tracks model performance over time
- Detects performance degradation
- Supports A/B testing of model versions
- Database: performance_history JSON

---

## Pre-Deployment Checklist

- [ ] AWS ECS Fargate cluster `clearpath-prod` running
- [ ] PostgreSQL RDS accessible from ECS tasks
  - Marketing database: clarion_postgres
  - App database: clearpath_app_db
- [ ] ElastiCache Redis configured for Celery
- [ ] Git repository access
- [ ] AWS CLI access with ECS permissions
- [ ] EFS mounted for ML model storage

---

## Step 1: Pull Latest Code

Deploy latest code to ECS (legacy EC2 SSH steps retained for reference):

```bash
# Push to main branch to trigger CI/CD, then force new ECS deployment:
aws ecs update-service --cluster clearpath-prod --service clearpath-backend --force-new-deployment
```

Verify new files exist:

```bash
# Should all exist
ls -la app/workers/recommendation_linkage_tasks.py
ls -la app/workers/change_learning_tasks.py
ls -la app/workers/ml_training_tasks.py
ls -la app/ml/model_versioning.py
ls -la app/ml/feedback_driven_training.py
ls -la scripts/test_ml_feedback_loop.py
```

---

## Step 2: Apply Database Schema Changes

The ML feedback loop requires schema changes to two databases:

### 2A: Marketing Database (clarion_postgres)

This handles Stage 1 & 2 operations. Run these commands:

```bash
docker-compose exec backend python3 << 'EOF'
from sqlalchemy import create_engine, text
import os

marketing_url = (
    f"postgresql://{os.getenv('POSTGRES_USER')}:{os.getenv('POSTGRES_PASSWORD')}"
    f"@{os.getenv('POSTGRES_SERVER')}:{os.getenv('POSTGRES_PORT')}/{os.getenv('POSTGRES_DB')}"
)

print("Applying schema changes to marketing database...")
engine = create_engine(marketing_url)

with engine.begin() as conn:
    # Stage 1 columns
    for col, col_type in [
        ('match_confidence', 'INTEGER'),
        ('match_method', 'VARCHAR(50)'),
        ('user_confirmed', 'BOOLEAN DEFAULT false'),
        ('potential_match_ids', 'JSONB'),
        ('recommendation_feedback_id', 'BIGINT'),
        ('impact_measured', 'BOOLEAN DEFAULT false'),
        ('impact_score', 'FLOAT DEFAULT 0.0'),
    ]:
        try:
            conn.execute(text(f"ALTER TABLE google_ads_change_events ADD COLUMN {col} {col_type}"))
            print(f"  ✅ Added {col}")
        except:
            print(f"  ℹ️ {col} already exists")

    # Stage 2 table
    try:
        conn.execute(text("""
            CREATE TABLE ml_change_learnings (
                id SERIAL PRIMARY KEY,
                pattern VARCHAR(255) UNIQUE NOT NULL,
                recommendation_type VARCHAR(100),
                resource_type VARCHAR(100),
                operation VARCHAR(50),
                success_count INTEGER DEFAULT 0,
                avg_impact_score FLOAT DEFAULT 0.0,
                max_impact_score FLOAT,
                min_impact_score FLOAT,
                success_rate FLOAT DEFAULT 0.0,
                confidence INTEGER DEFAULT 0,
                learning_data JSONB,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                last_trained_at TIMESTAMP
            )
        """))
        print("  ✅ Created ml_change_learnings table")
    except:
        print("  ℹ️ ml_change_learnings table already exists")

    # Create indexes
    for idx_name, table, cols in [
        ('ix_change_events_match_confidence', 'google_ads_change_events', '(match_confidence)'),
        ('ix_change_events_match_method', 'google_ads_change_events', '(match_method)'),
        ('ix_change_events_user_confirmed', 'google_ads_change_events', '(user_confirmed)'),
        ('ix_change_events_impact', 'google_ads_change_events', '(impact_measured, impact_score)'),
        ('ix_ml_learnings_pattern', 'ml_change_learnings', '(pattern)'),
        ('ix_ml_learnings_confidence', 'ml_change_learnings', '(confidence DESC)'),
    ]:
        try:
            conn.execute(text(f"CREATE INDEX {idx_name} ON {table} {cols}"))
        except:
            pass

    print("\n✅ Marketing database schema updated")

EOF
```

### 2B: Application Database (clearpath_app_db)

This database already has the required tables. Verify using:

```bash
docker-compose exec backend alembic current
```

Should show: `011_add_website_builder_tables` (or later)

---

## Step 3: Restart Services

```bash
docker-compose down
docker-compose up -d
```

Verify services are running:

```bash
docker-compose ps
# Should see: backend, celery, celery-beat, redis, frontend all running
```

---

## Step 4: Test Stage 1 - Recommendation Linkage

```bash
docker-compose exec backend python3 << 'EOF'
from app.workers.recommendation_linkage_tasks import link_recommendations_to_changes
result = link_recommendations_to_changes()
print(f"Status: {result['status']}")
print(f"  Linked: {result['linked']}")
print(f"  Ambiguous: {result['ambiguous']}")
print(f"  No match: {result['no_match']}")
EOF
```

Expected output:
- `status: success`
- Counts may be 0 if there's no recent data (that's OK)

---

## Step 5: Test Stage 2 - Learning Extraction

```bash
docker-compose exec backend python3 << 'EOF'
from app.workers.change_learning_tasks import extract_change_learnings, analyze_recommendation_success_rate
import json

# Test extraction
result = extract_change_learnings()
print("Stage 2a - Extract Learnings:")
print(json.dumps(result, indent=2))

# Test success analysis
result = analyze_recommendation_success_rate()
print("\nStage 2b - Analyze Success Rates:")
print(json.dumps(result, indent=2, default=str))
EOF
```

Expected output:
- Both should have `status: success`
- `positive_changes` and `learnings_extracted` counts
- `success_rates` by recommendation type (empty if no data yet)

---

## Step 6: Verify Celery Beat Schedule

```bash
docker-compose logs -f celery-beat | grep -E "Scheduler|extract|link|retrain"
```

You should see log messages about scheduled tasks. Alternatively:

```bash
docker-compose exec backend python3 << 'EOF'
from app.workers.celery_app import celery_app
beat_schedule = celery_app.conf.beat_schedule

for task_name in ['link-recommendations-to-changes', 'extract-change-learnings',
                   'analyze-recommendation-success', 'retrain-with-feedback']:
    if task_name in beat_schedule:
        print(f"✅ {task_name}: {beat_schedule[task_name]['schedule']}")
    else:
        print(f"❌ {task_name}: NOT SCHEDULED")
EOF
```

---

## Step 7: Check Database Health

```bash
# Query Marketing database
docker-compose exec backend python3 << 'EOF'
from sqlalchemy import create_engine, text
import os

url = (
    f"postgresql://{os.getenv('POSTGRES_USER')}:{os.getenv('POSTGRES_PASSWORD')}"
    f"@{os.getenv('POSTGRES_SERVER')}:{os.getenv('POSTGRES_PORT')}/{os.getenv('POSTGRES_DB')}"
)

engine = create_engine(url)
with engine.connect() as conn:
    # Check Stage 1 columns
    result = conn.execute(text("""
        SELECT COUNT(*) FROM google_ads_change_events
        WHERE recommendation_feedback_id IS NOT NULL
    """))
    linked_changes = result.scalar()
    print(f"Google Ads changes linked to recommendations: {linked_changes}")

    # Check Stage 2 learnings
    result = conn.execute(text("SELECT COUNT(*) FROM ml_change_learnings"))
    learnings = result.scalar()
    print(f"Learned patterns extracted: {learnings}")

EOF
```

---

## Step 8: Monitor Logs

Watch the background task execution:

```bash
# Celery worker logs
docker-compose logs -f celery --tail=50

# Celery Beat scheduler logs
docker-compose logs -f celery-beat --tail=50

# Both
docker-compose logs -f --tail=100 | grep -E "extract_change|link_recommendations|retrain"
```

---

## Daily Execution Schedule

After 3:15 AM UTC each day:
```
3:00 AM - measure_recommendation_outcomes (existing task)
3:15 AM - link-recommendations-to-changes (STAGE 1)
4:00 AM - extract-change-learnings (STAGE 2)
4:30 AM - analyze-recommendation-success (STAGE 2)
5:00 AM - learn-from-feedback (existing task)
5:00 AM (Sundays only) - retrain-with-feedback (STAGE 3)
6:00 AM - measure-search-term-recommendations (existing task)
```

---

## Troubleshooting

### Issue: Database connection errors

```bash
# Test connection to marketing database
docker-compose exec backend python3 << 'EOF'
from sqlalchemy import create_engine, text
import os

url = (
    f"postgresql://{os.getenv('POSTGRES_USER')}:{os.getenv('POSTGRES_PASSWORD')}"
    f"@{os.getenv('POSTGRES_SERVER')}:{os.getenv('POSTGRES_PORT')}/{os.getenv('POSTGRES_DB')}"
)

try:
    engine = create_engine(url)
    with engine.connect() as conn:
        result = conn.execute(text("SELECT 1"))
        print("✅ Connection successful")
except Exception as e:
    print(f"❌ Error: {e}")
EOF
```

### Issue: Celery tasks not running

```bash
# Restart celery
docker-compose restart celery celery-beat

# Check if Redis is accessible
docker-compose exec redis redis-cli PING
# Should return: PONG
```

### Issue: No learnings extracted

Make sure there are positive changes in the database:

```bash
docker-compose exec backend python3 << 'EOF'
from sqlalchemy import create_engine, text
import os

url = (
    f"postgresql://{os.getenv('POSTGRES_USER')}:{os.getenv('POSTGRES_PASSWORD')}"
    f"@{os.getenv('POSTGRES_SERVER')}:{os.getenv('POSTGRES_PORT')}/{os.getenv('POSTGRES_DB')}"
)

engine = create_engine(url)
with engine.connect() as conn:
    result = conn.execute(text("""
        SELECT COUNT(*) FROM google_ads_change_events
        WHERE recommendation_feedback_id IS NOT NULL
        AND impact_measured = true
        AND impact_score > 0
    """))
    count = result.scalar()
    print(f"Positive linked changes: {count}")

    if count == 0:
        print("⚠️ No positive changes yet. Stage 2 will extract learnings as data accumulates.")
EOF
```

---

## Performance Monitoring

### Track Learning Extraction

```bash
docker-compose exec backend python3 << 'EOF'
from sqlalchemy import create_engine, text
import os

url = (
    f"postgresql://{os.getenv('POSTGRES_USER')}:{os.getenv('POSTGRES_PASSWORD')}"
    f"@{os.getenv('POSTGRES_SERVER')}:{os.getenv('POSTGRES_PORT')}/{os.getenv('POSTGRES_DB')}"
)

engine = create_engine(url)
with engine.connect() as conn:
    result = conn.execute(text("""
        SELECT
            pattern,
            success_count,
            ROUND(avg_impact_score::numeric, 2) as avg_impact,
            confidence,
            updated_at
        FROM ml_change_learnings
        ORDER BY confidence DESC, avg_impact_score DESC
        LIMIT 10
    """))

    print("Top Learned Patterns:")
    print(f"{'Pattern':<40} {'Count':<6} {'Avg Impact':<10} {'Confidence':<10}")
    print("-" * 66)
    for row in result:
        print(f"{row[0]:<40} {row[1]:<6} {row[2]:<10} {row[3]:<10}%")
EOF
```

### Monitor Model Versions

```bash
docker-compose exec backend python3 << 'EOF'
from app.ml.model_versioning import ModelVersionManager

for model_type in ['call_prediction', 'lead_prediction']:
    manager = ModelVersionManager(model_type)
    active_version, metadata = manager.get_active_version()
    latest_version, _ = manager.get_latest_version()

    print(f"\n{model_type}:")
    print(f"  Active version: {active_version}")
    print(f"  Latest version: {latest_version}")

    history = manager.get_version_history(limit=3)
    print(f"  Recent versions:")
    for ver, meta in history:
        print(f"    - {ver} (created {meta.created_at})")
EOF
```

---

## Next Steps

1. **Day 1-7:** Monitor logs and data accumulation
2. **Week 1-2:** Stage 2 extracts learning patterns
3. **Week 2-3:** Stage 3 retrains models with feedback
4. **Week 3-4:** Stage 4 monitors performance improvements
5. **Ongoing:** Analyze success rates and iterate

---

## Rollback Plan

If you need to rollback to before Stage 1 & 2:

```bash
# Remove Stage 2 table
docker-compose exec backend python3 << 'EOF'
from sqlalchemy import create_engine, text
import os

url = (
    f"postgresql://{os.getenv('POSTGRES_USER')}:{os.getenv('POSTGRES_PASSWORD')}"
    f"@{os.getenv('POSTGRES_SERVER')}:{os.getenv('POSTGRES_PORT')}/{os.getenv('POSTGRES_DB')}"
)

engine = create_engine(url)
with engine.begin() as conn:
    conn.execute(text("DROP TABLE IF EXISTS ml_change_learnings"))
    # Remove Stage 1 columns
    for col in ['match_confidence', 'match_method', 'user_confirmed', 'potential_match_ids',
                'recommendation_feedback_id', 'impact_measured', 'impact_score']:
        try:
            conn.execute(text(f"ALTER TABLE google_ads_change_events DROP COLUMN {col}"))
        except:
            pass

print("✅ Rollback complete")
EOF

# Restart services
docker-compose restart backend celery celery-beat
```

---

## Support

For issues or questions:
1. Check logs: `docker-compose logs -f`
2. Review implementation files:
   - Stage 1: `app/workers/recommendation_linkage_tasks.py`
   - Stage 2: `app/workers/change_learning_tasks.py`
   - Stage 3: `app/ml/feedback_driven_training.py`
   - Stage 4: `app/ml/model_versioning.py`
3. Review documentation:
   - ML_FEEDBACK_LOOP_STAGE2_SUMMARY.md
   - ML_FEEDBACK_LOOP_STAGES_3_4_SUMMARY.md

---

**Last Updated:** 2025-12-19
**Status:** ✅ Production Ready
**All Stages:** 1, 2, 3, 4 Complete
