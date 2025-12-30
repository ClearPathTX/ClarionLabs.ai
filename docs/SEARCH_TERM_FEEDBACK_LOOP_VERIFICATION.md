# Search Term Feedback Loop - Verification Checklist (Phase 6)

This checklist validates that all components of Option B (search term optimizer feedback loop) are properly integrated and functioning.

**Status:** Ready for verification
**Total Checks:** 15 items
**Estimated Time:** 30-45 minutes

---

## Pre-Deployment Verification

### 1. Database Migration Applied
- [ ] Migration file exists: `alembic/versions/014_add_search_term_learnings_table.py`
- [ ] Run migration: `docker-compose exec backend alembic upgrade head`
- [ ] Verify table created:
  ```bash
  docker-compose exec backend python3 << 'EOF'
  from sqlalchemy import create_engine, text
  import os

  url = f"postgresql://{os.getenv('POSTGRES_USER')}:{os.getenv('POSTGRES_PASSWORD')}@{os.getenv('POSTGRES_SERVER')}:{os.getenv('POSTGRES_PORT')}/{os.getenv('POSTGRES_DB')}"
  engine = create_engine(url)
  with engine.connect() as conn:
      result = conn.execute(text("SELECT EXISTS (SELECT 1 FROM information_schema.tables WHERE table_name = 'search_term_learnings')"))
      print(f"search_term_learnings table exists: {result.scalar()}")
  EOF
  ```
  **Expected:** `search_term_learnings table exists: True`

### 2. Task File Created
- [ ] File exists: `app/workers/search_term_learning_tasks.py`
- [ ] Functions implemented:
  - [ ] `extract_search_term_learnings()` - Learning extraction task
  - [ ] `analyze_search_term_success_rate()` - Success rate analysis
  - [ ] `get_scoring_adjustments()` - Scoring adjustment helper
- [ ] File size > 300 lines (ensure complete implementation)

### 3. SearchTermKeywordOptimizer Updated
- [ ] Method added: `_apply_learning_adjustments()`
- [ ] Called in `score_keyword_opportunities()` (after base scoring, before match type recommendation)
- [ ] Adjustments applied to:
  - [ ] `estimated_monthly_impact` (accuracy factor)
  - [ ] `confidence` (confidence boost)
  - [ ] Optional: `opportunity_score` (success rate factor)

### 4. Celery Schedule Updated
- [ ] Task added: `extract-search-term-learnings` (6:30 AM UTC)
- [ ] Task added: `analyze-search-term-success` (7:00 AM UTC)
- [ ] Schedule verified:
  ```bash
  docker-compose exec backend python3 << 'EOF'
  from app.workers.celery_app import celery_app
  schedule = celery_app.conf.beat_schedule

  for task_name in ['extract-search-term-learnings', 'analyze-search-term-success']:
      if task_name in schedule:
          print(f"✅ {task_name}: {schedule[task_name]['schedule']}")
      else:
          print(f"❌ {task_name}: NOT FOUND")
  EOF
  ```
  **Expected:** Both tasks should be listed with their schedules

---

## Code Quality Verification

### 5. Import Statements Correct
- [ ] No import errors when loading `search_term_learning_tasks.py`
- [ ] No circular imports
- [ ] All dependencies available:
  ```bash
  docker-compose exec backend python3 -c "from app.workers.search_term_learning_tasks import extract_search_term_learnings; print('✅ Import successful')"
  ```
  **Expected:** `✅ Import successful`

### 6. Database Connectivity
- [ ] Marketing database accessible:
  ```bash
  docker-compose exec backend python3 << 'EOF'
  from sqlalchemy import create_engine, text
  import os

  url = f"postgresql://{os.getenv('POSTGRES_USER')}:{os.getenv('POSTGRES_PASSWORD')}@{os.getenv('POSTGRES_SERVER')}:{os.getenv('POSTGRES_PORT')}/{os.getenv('POSTGRES_DB')}"
  engine = create_engine(url)
  with engine.connect() as conn:
      result = conn.execute(text("SELECT 1"))
      print("✅ Marketing database accessible")
  EOF
  ```
  **Expected:** `✅ Marketing database accessible`

- [ ] App database accessible:
  ```bash
  docker-compose exec backend python3 << 'EOF'
  from sqlalchemy import create_engine, text
  import os

  url = f"postgresql://{os.getenv('POSTGRES_USER')}:{os.getenv('POSTGRES_PASSWORD')}@{os.getenv('POSTGRES_SERVER')}:{os.getenv('POSTGRES_PORT')}/clearpath_app_db"
  engine = create_engine(url)
  with engine.connect() as conn:
      result = conn.execute(text("SELECT 1"))
      print("✅ App database accessible")
  EOF
  ```
  **Expected:** `✅ App database accessible`

### 7. Table Indexes Created
- [ ] Run verification:
  ```bash
  docker-compose exec backend python3 << 'EOF'
  from sqlalchemy import create_engine, text
  import os

  url = f"postgresql://{os.getenv('POSTGRES_USER')}:{os.getenv('POSTGRES_PASSWORD')}@{os.getenv('POSTGRES_SERVER')}:{os.getenv('POSTGRES_PORT')}/{os.getenv('POSTGRES_DB')}"
  engine = create_engine(url)
  with engine.connect() as conn:
      result = conn.execute(text("""
          SELECT indexname FROM pg_indexes WHERE tablename = 'search_term_learnings'
      """))
      indexes = [row[0] for row in result.fetchall()]
      required = [
          'ix_search_term_learnings_pattern',
          'ix_search_term_learnings_confidence',
          'ix_search_term_learnings_accuracy'
      ]
      for idx in required:
          status = "✅" if idx in indexes else "❌"
          print(f"{status} {idx}")
  EOF
  ```
  **Expected:** All indexes should show ✅

---

## Unit Test Verification

### 8. Unit Tests Exist
- [ ] File exists: `scripts/test_search_term_loop.py`
- [ ] Contains test classes:
  - [ ] `TestSearchTermLearningsSchema`
  - [ ] `TestSearchTermLearningExtraction`
  - [ ] `TestLearningAdjustments`
  - [ ] `TestCeleryScheduling`
  - [ ] `TestIntegration`

### 9. Run Unit Tests
- [ ] Execute tests:
  ```bash
  docker-compose exec backend pytest scripts/test_search_term_loop.py -v
  ```
  **Expected:** All tests pass (or skip with note about database/celery availability)

---

## Integration Test Verification

### 10. Integration Tests Exist
- [ ] File exists: `scripts/integration_test_search_term_loop.py`
- [ ] Contains test class: `TestSearchTermFeedbackLoopIntegration`
- [ ] Test methods:
  - [ ] `test_complete_feedback_loop()`
  - [ ] `test_learning_extraction_idempotent()`
  - [ ] `test_success_rate_analysis()`
  - [ ] `test_learning_adjustment_boundaries()`

### 11. Run Integration Tests
- [ ] Execute tests:
  ```bash
  docker-compose exec backend pytest scripts/integration_test_search_term_loop.py -v -s
  ```
  **Expected:** Integration tests complete with feedback from real or mock database

---

## Production Readiness Verification

### 12. Celery Tasks Callable
- [ ] Test extraction task:
  ```bash
  docker-compose exec backend python3 << 'EOF'
  from app.workers.search_term_learning_tasks import extract_search_term_learnings
  result = extract_search_term_learnings.apply_async(kwargs={}).get(timeout=30)
  print(f"Task result: {result}")
  EOF
  ```
  **Expected:** Returns dict with `status` field

- [ ] Test success analysis task:
  ```bash
  docker-compose exec backend python3 << 'EOF'
  from app.workers.search_term_learning_tasks import analyze_search_term_success_rate
  result = analyze_search_term_success_rate.apply_async(kwargs={}).get(timeout=30)
  print(f"Task result: {result}")
  EOF
  ```
  **Expected:** Returns dict with `status` and `success_rates` fields

### 13. Learning Adjustments Work
- [ ] Verify `_apply_learning_adjustments()` is callable:
  ```bash
  docker-compose exec backend python3 << 'EOF'
  from app.ml.search_term_optimizer import SearchTermKeywordOptimizer
  import pandas as pd
  from sqlalchemy.orm import Session

  # Create mock dataframe
  df = pd.DataFrame({
      'search_term': ['test keyword 1', 'test keyword 2'],
      'conversion_rate': [0.02, 0.015],
      'cpa': [25.0, 30.0],
      'days_appeared': [10, 8],
      'estimated_monthly_impact': [500.0, 300.0],
      'campaign_id': [1, 1]
  })

  # Create optimizer instance
  optimizer = SearchTermKeywordOptimizer(db=None, lookback_days=30)

  # This should run without error (db=None means no learning applied, but method should work)
  result = optimizer._apply_learning_adjustments(df)
  print(f"✅ Learning adjustments method works, returned {len(result)} rows")
  EOF
  ```
  **Expected:** `✅ Learning adjustments method works`

### 14. No Errors in Logs
- [ ] Check for errors during startup:
  ```bash
  docker-compose logs backend | grep -i "search_term_learning\|error" | head -20
  docker-compose logs celery | grep -i "search_term_learning\|error" | head -20
  ```
  **Expected:** No errors related to search term learning tasks

### 15. Documentation Complete
- [ ] File created: `SEARCH_TERM_FEEDBACK_LOOP_IMPLEMENTATION.md`
- [ ] Contains sections:
  - [ ] Overview of implementation
  - [ ] Architecture diagram/description
  - [ ] Database schema documentation
  - [ ] Task execution sequence
  - [ ] Deployment instructions
  - [ ] Monitoring guide
  - [ ] Troubleshooting

---

## Verification Summary

### Checklist Results
- **Total Items:** 15
- **Completed:** ___/15
- **Status:** ⬜ Needs Verification | 🟨 Partially Complete | ✅ All Pass

### Issues Found
```
[List any issues discovered during verification]
```

### Resolution Steps
```
[Document how issues were resolved]
```

---

## Ready for Deployment

- [ ] All 15 checks complete and passing
- [ ] No blocking issues identified
- [ ] Code review completed (if required)
- [ ] Team notification sent
- [ ] Backup of database taken

**Verified By:** ________________
**Date:** ________________
**Time:** ________________

**Next Step:** Proceed to Phase 7 (Documentation) and then to AWS Deployment

---

## Deployment Sequence (After Verification)

1. **Apply Migration to AWS Database**
   ```bash
   ssh -i your-key.pem ec2-user@your-ec2-ip
   cd /opt/clearpath-ml-analytics
   git pull origin main
   docker-compose exec backend alembic upgrade head
   ```

2. **Restart Services**
   ```bash
   docker-compose restart backend celery celery-beat
   ```

3. **Verify in Production**
   ```bash
   docker-compose logs celery-beat | grep "extract-search-term"
   docker-compose logs celery | grep "search_term_learning"
   ```

4. **Monitor for 24 Hours**
   - Check logs for any errors
   - Verify tasks run at scheduled times
   - Monitor database growth

---

**Status:** ✅ Ready for Final Review
