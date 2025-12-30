# Option B - Quick Start Guide

**What:** Search Term Optimizer Feedback Loop Implementation
**Status:** Complete and Ready to Deploy
**Time to Deploy:** 2-3 days

---

## TL;DR - What Was Built

### Before (Search Terms were measured but not learning)
```
Recommendations → Implemented → Measured
                                    ↓
                              [Data sits unused]
```

### After (Search Terms now learn from outcomes)
```
Recommendations → Implemented → Measured
                                    ↓
                              Extract Learnings
                                    ↓
                              Adjust Future Scoring
                                    ↓
                              Better Recommendations
```

---

## Files Summary

### New Code (5 files)
| File | Size | Purpose |
|------|------|---------|
| `alembic/versions/014_*.py` | 60 lines | Database migration |
| `app/workers/search_term_learning_tasks.py` | 300 lines | Extraction tasks |
| `scripts/test_search_term_loop.py` | 400 lines | Unit tests |
| `scripts/integration_test_search_term_loop.py` | 400 lines | Integration tests |
| `SEARCH_TERM_FEEDBACK_LOOP_IMPLEMENTATION.md` | 600 lines | Documentation |

### Modified Code (2 files)
| File | Change | Lines |
|------|--------|-------|
| `app/ml/search_term_optimizer.py` | Added `_apply_learning_adjustments()` | +100 |
| `app/workers/celery_app.py` | Added 2 Celery tasks | +10 |

---

## Daily Schedule

**6:00 AM UTC** → Measure search term recommendation outcomes (existing)
**6:30 AM UTC** → Extract learnings (NEW) ⭐
**7:00 AM UTC** → Analyze success rates (NEW) ⭐

---

## Quick Commands

### Apply Migration
```bash
docker-compose exec backend alembic upgrade head
```

### Run Tests
```bash
# Unit tests
docker-compose exec backend pytest scripts/test_search_term_loop.py -v

# Integration tests
docker-compose exec backend pytest scripts/integration_test_search_term_loop.py -v -s
```

### Verify Schedule
```bash
docker-compose exec backend python3 << 'EOF'
from app.workers.celery_app import celery_app
schedule = celery_app.conf.beat_schedule
for task in ['extract-search-term-learnings', 'analyze-search-term-success']:
    print(f"{'✅' if task in schedule else '❌'} {task}")
EOF
```

### Check Learnings
```bash
docker-compose exec backend python3 << 'EOF'
from sqlalchemy import create_engine, text
import os

url = f"postgresql://{os.getenv('POSTGRES_USER')}:{os.getenv('POSTGRES_PASSWORD')}@{os.getenv('POSTGRES_SERVER')}:{os.getenv('POSTGRES_PORT')}/{os.getenv('POSTGRES_DB')}"
engine = create_engine(url)
with engine.connect() as conn:
    result = conn.execute(text("SELECT COUNT(*) FROM search_term_learnings"))
    print(f"Patterns learned: {result.scalar()}")
EOF
```

---

## Deployment Checklist

### Before Deploying
- [ ] Run local tests: `pytest scripts/test_search_term_loop.py`
- [ ] Run integration tests: `pytest scripts/integration_test_search_term_loop.py`
- [ ] Verify migration: Database has `search_term_learnings` table

### Deploying to AWS
```bash
ssh -i your-key.pem ec2-user@your-ec2-ip
cd /opt/clearpath-ml-analytics
git pull origin main
docker-compose exec backend alembic upgrade head
docker-compose restart celery celery-beat
```

### After Deployment
- [ ] Check logs: `docker-compose logs celery-beat | grep "extract-search-term"`
- [ ] Verify table: Query `search_term_learnings` has data after 24 hours
- [ ] Monitor success: Check for no errors in logs

---

## How It Works (30-second version)

1. **Daily (6:30 AM):** Extract learnings
   - Find recommendations implemented 7+ days ago
   - See which ones succeeded (actual > estimated * 0.8)
   - Store success patterns in database

2. **Weekly:** Use learnings for scoring
   - When generating new recommendations
   - If we've seen similar search terms before
   - Adjust estimates based on what worked
   - Boost confidence in proven patterns

3. **Result:** Better recommendations over time
   - More accurate impact estimates
   - Higher confidence scores
   - Continuous improvement from real data

---

## Key Numbers

| Metric | Value | Meaning |
|--------|-------|---------|
| Daily task runs | 2 | Extract learnings, analyze success |
| Task run time | 30-60 sec | Very fast, minimal impact |
| Database growth | 1KB per pattern | ~5MB table with 5,000 patterns |
| Pattern confidence | 20-100% | Higher with more data |
| Accuracy bounds | [0.5x, 1.5x] | Conservative, prevents errors |
| Learning delay | 14 days | 7 days implement + 7 days measure |

---

## Troubleshooting

### Tasks Not Running?
```bash
docker-compose logs celery-beat | grep -i error
docker-compose restart celery-beat
```

### No Learnings Extracted?
```bash
# Check if there are measured recommendations
SELECT COUNT(*) FROM search_term_keyword_recommendations
WHERE measured_date IS NOT NULL AND measured_date > NOW() - INTERVAL '30 days'
```

### Adjustments Not Being Applied?
- Verify migration was applied: `SELECT COUNT(*) FROM search_term_learnings`
- Restart services: `docker-compose restart backend celery`

---

## Documentation

**Deep Dive:** `SEARCH_TERM_FEEDBACK_LOOP_IMPLEMENTATION.md`
- Complete architecture
- All design decisions
- Monitoring & maintenance
- Performance characteristics

**Verification:** `SEARCH_TERM_FEEDBACK_LOOP_VERIFICATION.md`
- 15-point pre-deployment checklist
- Step-by-step verification
- Troubleshooting guide

**Summary:** `OPTION_B_IMPLEMENTATION_SUMMARY.md`
- What was built
- Files created/modified
- Testing coverage
- Deployment instructions

---

## Success Indicators

### Day 1
- ✅ Migration applied successfully
- ✅ Celery tasks scheduled
- ✅ No errors in logs

### Week 1
- ✅ Tasks running daily at 6:30 AM & 7:00 AM
- ✅ search_term_learnings table has data
- ✅ 10+ patterns extracted

### Week 2
- ✅ 50+ high-confidence patterns
- ✅ Success rates > 70%
- ✅ No recurring errors

### Week 4
- ✅ New recommendations use learned patterns
- ✅ Estimates becoming more accurate
- ✅ Ready for Phase 8 (retraining)

---

## Timeline

**Now:** Implementation complete ✅
**This Week:** Deploy to AWS (2-3 days)
**Weeks 2-4:** Monitor and validate
**Week 5+:** Evaluate and plan enhancements

---

## Questions?

Refer to:
1. This file (quick reference)
2. `SEARCH_TERM_FEEDBACK_LOOP_IMPLEMENTATION.md` (detailed guide)
3. `SEARCH_TERM_FEEDBACK_LOOP_VERIFICATION.md` (verification checklist)
4. `ML_FEEDBACK_LOOP_QUICK_REFERENCE.md` (existing reference)

---

**Status:** 🟢 READY FOR DEPLOYMENT
