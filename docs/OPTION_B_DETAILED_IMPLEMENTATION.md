# Option B: Detailed Implementation - Add Search Term Optimizers to Feedback Loop

## Overview
Enhance the system BEFORE deployment to AWS by adding search term optimizers to the ML feedback loop.

**Timeline:** 1-2 weeks (10-15 hours total coding + testing)
**Effort:** Medium
**Benefit:** Complete, unified feedback loop for all ML systems from day 1

---

## Phase 1: Database Schema (1 hour)

### Step 1.1: Create `search_term_learnings` Table

**File to modify:** Create new migration file

```bash
# Create migration file
touch alembic/versions/014_add_search_term_learnings_table.py
```

**File content: `alembic/versions/014_add_search_term_learnings_table.py`**

```python
"""Add search_term_learnings table for storing extracted search term patterns

Revision ID: 014_add_search_term_learnings_table
Revises: 013_add_ml_change_learnings_table
Create Date: 2025-12-22

This migration creates the search_term_learnings table to store patterns
extracted from successful search term recommendations. These learnings are used to:
1. Identify which search term scoring factors are most effective
2. Calculate accuracy of estimates vs. actual outcomes
3. Inform model retraining and scoring adjustment
4. Track confidence in learned patterns
"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = '014_add_search_term_learnings_table'
down_revision = '013_add_ml_change_learnings_table'
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Create search_term_learnings table
    op.create_table(
        'search_term_learnings',
        sa.Column('id', sa.Integer(), nullable=False, primary_key=True),
        sa.Column('pattern', sa.String(255), nullable=False, unique=True),
        sa.Column('recommendation_type', sa.String(50), nullable=True),
        sa.Column('search_term_quality', sa.String(50), nullable=True),
        sa.Column('campaign_category', sa.String(100), nullable=True),
        sa.Column('intent_type', sa.String(50), nullable=True),
        sa.Column('success_rate', sa.Float(), default=0.0),
        sa.Column('avg_accuracy', sa.Float(), default=0.0),  # actual / estimated
        sa.Column('confidence', sa.Integer(), default=0),  # 0-100%
        sa.Column('measured_count', sa.Integer(), default=0),
        sa.Column('avg_impact', sa.Float(), default=0.0),
        sa.Column('avg_savings', sa.Float(), default=0.0),
        sa.Column('created_at', sa.DateTime(), default=sa.func.current_timestamp()),
        sa.Column('updated_at', sa.DateTime(), default=sa.func.current_timestamp(), onupdate=sa.func.current_timestamp()),
        sa.Column('last_used_at', sa.DateTime(), nullable=True),
    )

    # Create indexes for fast querying
    op.create_index('ix_search_term_learnings_pattern', 'search_term_learnings', ['pattern'])
    op.create_index('ix_search_term_learnings_confidence', 'search_term_learnings', ['confidence'], postgresql_using='desc')
    op.create_index('ix_search_term_learnings_accuracy', 'search_term_learnings', ['avg_accuracy'], postgresql_using='desc')
    op.create_index('ix_search_term_learnings_recommendation_type', 'search_term_learnings', ['recommendation_type'])
    op.create_index('ix_search_term_learnings_updated', 'search_term_learnings', ['updated_at'], postgresql_using='desc')


def downgrade() -> None:
    # Drop indexes
    op.drop_index('ix_search_term_learnings_updated', table_name='search_term_learnings')
    op.drop_index('ix_search_term_learnings_recommendation_type', table_name='search_term_learnings')
    op.drop_index('ix_search_term_learnings_accuracy', table_name='search_term_learnings')
    op.drop_index('ix_search_term_learnings_confidence', table_name='search_term_learnings')
    op.drop_index('ix_search_term_learnings_pattern', table_name='search_term_learnings')

    # Drop table
    op.drop_table('search_term_learnings')
```

**Apply migration:**
```bash
docker-compose exec backend alembic upgrade head
```

---

## Phase 2: Create Learning Extraction Task (3-4 hours)

### Step 2.1: Create New File

**File:** `app/workers/search_term_learning_tasks.py`

```python
"""
Search Term Learning Extraction - Part of ML Feedback Loop

This module handles feedback learning from search term recommendations:
1. extract_search_term_learnings() - Extract patterns from measured recommendations
2. adjust_search_term_scoring() - Update scoring based on learnings
"""

import json
from datetime import datetime, timedelta
from typing import Dict, List
from loguru import logger
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.db.session import get_marketing_db, get_app_db
from app.models.sqlalchemy_models import (
    SearchTermKeywordRecommendation,
    SearchTermNegativeKeywordRecommendation,
)


def extract_search_term_learnings():
    """
    Extract learnings from measured search term recommendations.

    Runs daily after measure_search_term_recommendations (6:30 AM UTC)

    Process:
    1. Find all recommendations measured in past 30 days
    2. Extract patterns: recommendation_type + quality + intent
    3. Calculate accuracy: actual_impact / estimated_impact
    4. Store in search_term_learnings table
    5. Calculate confidence based on sample size
    """
    app_db = None
    marketing_db = None

    try:
        app_db = get_app_db()
        marketing_db = get_marketing_db()

        logger.info("Starting search term learning extraction...")

        cutoff_date = datetime.utcnow() - timedelta(days=30)

        # Get all measured keyword recommendations from past 30 days
        keyword_recs = app_db.query(SearchTermKeywordRecommendation).filter(
            SearchTermKeywordRecommendation.measured_date >= cutoff_date,
            SearchTermKeywordRecommendation.status == 'measured',
            SearchTermKeywordRecommendation.actual_impact.isnot(None),
        ).all()

        logger.info(f"Found {len(keyword_recs)} measured keyword recommendations")

        # Build patterns from keyword recommendations
        patterns = {}

        for rec in keyword_recs:
            try:
                # Create pattern: recommendation_type + quality + intent
                # For search terms, we use: "keyword_opportunity" + quality_inferred + intent_inferred
                pattern = f"keyword_opportunity"

                # Calculate accuracy
                if rec.estimated_monthly_impact and rec.estimated_monthly_impact > 0:
                    accuracy = rec.actual_impact / rec.estimated_monthly_impact
                else:
                    accuracy = 0

                # Success: actual impact > 80% of estimate
                success = 1 if accuracy >= 0.8 else 0

                if pattern not in patterns:
                    patterns[pattern] = {
                        'recommendation_type': 'keyword_opportunity',
                        'success_count': 0,
                        'measured_count': 0,
                        'accuracy_scores': [],
                        'impacts': [],
                        'created_at': datetime.utcnow(),
                    }

                patterns[pattern]['success_count'] += success
                patterns[pattern]['measured_count'] += 1
                patterns[pattern]['accuracy_scores'].append(accuracy)
                patterns[pattern]['impacts'].append(rec.actual_impact)

                logger.debug(f"Pattern {pattern}: accuracy={accuracy:.2f}, success={success}")

            except Exception as e:
                logger.warning(f"Error processing recommendation {rec.id}: {e}")
                continue

        # Also extract negative keyword patterns
        negative_recs = app_db.query(SearchTermNegativeKeywordRecommendation).filter(
            SearchTermNegativeKeywordRecommendation.measured_date >= cutoff_date,
            SearchTermNegativeKeywordRecommendation.status == 'measured',
            SearchTermNegativeKeywordRecommendation.actual_savings.isnot(None),
        ).all()

        logger.info(f"Found {len(negative_recs)} measured negative recommendations")

        for rec in negative_recs:
            try:
                pattern = f"negative_keyword"

                if rec.estimated_monthly_savings and rec.estimated_monthly_savings > 0:
                    accuracy = rec.actual_savings / rec.estimated_monthly_savings
                else:
                    accuracy = 0

                success = 1 if accuracy >= 0.8 else 0

                if pattern not in patterns:
                    patterns[pattern] = {
                        'recommendation_type': 'negative_keyword',
                        'success_count': 0,
                        'measured_count': 0,
                        'accuracy_scores': [],
                        'impacts': [],
                        'created_at': datetime.utcnow(),
                    }

                patterns[pattern]['success_count'] += success
                patterns[pattern]['measured_count'] += 1
                patterns[pattern]['accuracy_scores'].append(accuracy)
                patterns[pattern]['impacts'].append(rec.actual_savings)

            except Exception as e:
                logger.warning(f"Error processing negative recommendation {rec.id}: {e}")
                continue

        # Store learnings in database
        stored_count = 0

        for pattern_name, pattern_data in patterns.items():
            try:
                # Calculate statistics
                success_rate = (pattern_data['success_count'] / pattern_data['measured_count'] * 100) if pattern_data['measured_count'] > 0 else 0
                avg_accuracy = sum(pattern_data['accuracy_scores']) / len(pattern_data['accuracy_scores']) if pattern_data['accuracy_scores'] else 0
                avg_impact = sum(pattern_data['impacts']) / len(pattern_data['impacts']) if pattern_data['impacts'] else 0

                # Calculate confidence (logarithmic scaling, 20-100%)
                import math
                confidence = min(100, 20 + math.log1p(pattern_data['measured_count']) * 10)

                # Store in marketing_db
                query = text("""
                    INSERT INTO search_term_learnings (
                        pattern, recommendation_type, success_rate, avg_accuracy,
                        confidence, measured_count, avg_impact, created_at, updated_at
                    ) VALUES (
                        :pattern, :rec_type, :success_rate, :avg_accuracy,
                        :confidence, :measured_count, :avg_impact, :created_at, :updated_at
                    )
                    ON CONFLICT (pattern) DO UPDATE SET
                        success_rate = :success_rate,
                        avg_accuracy = :avg_accuracy,
                        confidence = :confidence,
                        measured_count = :measured_count,
                        avg_impact = :avg_impact,
                        updated_at = :updated_at
                """)

                marketing_db.execute(query, {
                    'pattern': pattern_name,
                    'rec_type': pattern_data['recommendation_type'],
                    'success_rate': success_rate,
                    'avg_accuracy': avg_accuracy,
                    'confidence': int(confidence),
                    'measured_count': pattern_data['measured_count'],
                    'avg_impact': avg_impact,
                    'created_at': pattern_data['created_at'],
                    'updated_at': datetime.utcnow(),
                })

                stored_count += 1
                logger.info(f"Stored learning: {pattern_name} (accuracy={avg_accuracy:.2f}, confidence={confidence:.0f}%)")

            except Exception as e:
                logger.error(f"Error storing learning for {pattern_name}: {e}")
                continue

        marketing_db.commit()

        logger.success(f"Search term learning extraction complete! Stored {stored_count} patterns")

        return {
            'status': 'success',
            'keyword_recommendations_measured': len(keyword_recs),
            'negative_recommendations_measured': len(negative_recs),
            'patterns_extracted': len(patterns),
            'patterns_stored': stored_count,
            'timestamp': datetime.utcnow().isoformat()
        }

    except Exception as e:
        logger.error(f"Error in search term learning extraction: {e}", exc_info=True)
        if marketing_db:
            marketing_db.rollback()
        return {
            'status': 'error',
            'error': str(e),
            'timestamp': datetime.utcnow().isoformat()
        }

    finally:
        if app_db:
            app_db.close()
        if marketing_db:
            marketing_db.close()


def get_scoring_adjustments(pattern: str) -> Dict:
    """
    Get scoring adjustments for a pattern based on learnings.

    Used by SearchTermKeywordOptimizer to adjust scores before recommendations.

    Args:
        pattern: Pattern name (e.g., "keyword_opportunity")

    Returns:
        Dict with:
        - accuracy_factor: Multiply estimated_impact by this
        - confidence_boost: Add this to confidence score
        - weight_factor: Relative weight vs. baseline
    """
    marketing_db = get_marketing_db()

    try:
        query = text("""
            SELECT avg_accuracy, confidence, success_rate
            FROM search_term_learnings
            WHERE pattern = :pattern
            AND confidence >= 50
        """)

        result = marketing_db.execute(query, {'pattern': pattern}).fetchone()

        if not result:
            # No learning yet, return neutral adjustments
            return {
                'accuracy_factor': 1.0,
                'confidence_boost': 0,
                'weight_factor': 1.0,
            }

        avg_accuracy, confidence, success_rate = result

        # Calculate adjustments
        accuracy_factor = float(avg_accuracy) if avg_accuracy else 1.0  # Use learned accuracy to adjust estimates
        confidence_boost = (confidence - 50) / 10  # Boost confidence by learned confidence
        weight_factor = float(success_rate) / 100  # Weight by success rate

        return {
            'accuracy_factor': max(0.5, min(1.5, accuracy_factor)),  # Cap between 0.5x and 1.5x
            'confidence_boost': confidence_boost,
            'weight_factor': max(0.5, min(1.5, weight_factor)),
        }

    finally:
        if marketing_db:
            marketing_db.close()
```

### Step 2.2: Add Task to Celery

**File to modify:** `app/workers/celery_app.py`

In the imports section, add:
```python
from app.workers import search_term_learning_tasks  # Add this import
```

In the `beat_schedule` dictionary, add:
```python
'extract-search-term-learnings': {
    'task': 'app.workers.search_term_learning_tasks.extract_search_term_learnings',
    'schedule': crontab(hour=6, minute=30),  # Daily 6:30 AM UTC (after measurement)
    'options': {'expires': 3600}
},
```

---

## Phase 3: Modify Scoring Function (2-3 hours)

### Step 3.1: Update SearchTermKeywordOptimizer

**File to modify:** `app/ml/search_term_optimizer.py`

Find the `score_keyword_opportunities` method and modify it:

```python
def score_keyword_opportunities(self, df: pd.DataFrame, benchmarks: Dict) -> pd.DataFrame:
    """
    Score keyword opportunities using learned patterns.

    Modified to use feedback learnings from previous recommendations.
    """
    from app.workers.search_term_learning_tasks import get_scoring_adjustments

    # Get learning adjustments
    adjustments = get_scoring_adjustments('keyword_opportunity')

    # ... existing code ...

    # MODIFY: Apply learning-based accuracy adjustment to estimated impact
    df['estimated_monthly_impact'] = df['estimated_monthly_impact'] * adjustments['accuracy_factor']

    # MODIFY: Boost confidence by learned confidence
    df['confidence'] = df['confidence'] + adjustments['confidence_boost']

    # MODIFY: Weight opportunity score by learned success rate
    df['opportunity_score'] = df['opportunity_score'] * adjustments['weight_factor']

    # ... rest of existing code ...

    return df
```

Similarly for negative keywords, find `score_negative_keywords` and apply same adjustments:

```python
def score_negative_keywords(self, df: pd.DataFrame, benchmarks: Dict) -> pd.DataFrame:
    """
    Score negative keywords using learned patterns.
    """
    from app.workers.search_term_learning_tasks import get_scoring_adjustments

    # Get learning adjustments
    adjustments = get_scoring_adjustments('negative_keyword')

    # ... existing code ...

    # Apply same learning-based adjustments
    df['estimated_monthly_savings'] = df['estimated_monthly_savings'] * adjustments['accuracy_factor']
    df['confidence'] = df['confidence'] + adjustments['confidence_boost']
    df['negative_score'] = df['negative_score'] * adjustments['weight_factor']

    # ... rest of existing code ...

    return df
```

---

## Phase 4: Testing (2-3 hours)

### Step 4.1: Create Test File

**File:** `scripts/test_search_term_loop.py`

```python
"""Test search term optimizer feedback loop"""

import sys
sys.path.insert(0, '/Users/bencastro/Documents/ClearPath/clearpath-ml-analytics')

from loguru import logger
import json

logger.remove()
logger.add(sys.stderr, format="<level>{level: <8}</level> | <cyan>{name}</cyan> - <level>{message}</level>", level="INFO")

print("=" * 80)
print("TEST: Search Term Optimizer Feedback Loop")
print("=" * 80)

# Test 1: Learning Extraction
print("\n📚 Test 1: Extract Search Term Learnings")
print("-" * 80)
try:
    from app.workers.search_term_learning_tasks import extract_search_term_learnings
    result = extract_search_term_learnings()
    print(json.dumps(result, indent=2))
    if result['status'] == 'success':
        print("✅ Learning extraction works")
    else:
        print(f"⚠️ Learning extraction returned error: {result.get('error')}")
except Exception as e:
    print(f"❌ Error: {e}")

# Test 2: Scoring Adjustments
print("\n🎯 Test 2: Get Scoring Adjustments")
print("-" * 80)
try:
    from app.workers.search_term_learning_tasks import get_scoring_adjustments

    adjustments = get_scoring_adjustments('keyword_opportunity')
    print(f"Keyword Opportunity Adjustments:")
    print(f"  - Accuracy Factor: {adjustments['accuracy_factor']:.2f}x")
    print(f"  - Confidence Boost: +{adjustments['confidence_boost']:.1f}%")
    print(f"  - Weight Factor: {adjustments['weight_factor']:.2f}x")

    adjustments = get_scoring_adjustments('negative_keyword')
    print(f"\nNegative Keyword Adjustments:")
    print(f"  - Accuracy Factor: {adjustments['accuracy_factor']:.2f}x")
    print(f"  - Confidence Boost: +{adjustments['confidence_boost']:.1f}%")
    print(f"  - Weight Factor: {adjustments['weight_factor']:.2f}x")

    print("✅ Scoring adjustments working")
except Exception as e:
    print(f"❌ Error: {e}")

# Test 3: Check database
print("\n💾 Test 3: Check search_term_learnings Table")
print("-" * 80)
try:
    from sqlalchemy import create_engine, text
    import os

    marketing_url = (
        f"postgresql://{os.getenv('POSTGRES_USER')}:{os.getenv('POSTGRES_PASSWORD')}"
        f"@{os.getenv('POSTGRES_SERVER')}:{os.getenv('POSTGRES_PORT')}/{os.getenv('POSTGRES_DB')}"
    )

    engine = create_engine(marketing_url)
    with engine.connect() as conn:
        result = conn.execute(text("SELECT COUNT(*) FROM search_term_learnings"))
        count = result.scalar()
        print(f"Total learnings stored: {count}")

        if count > 0:
            result = conn.execute(text("""
                SELECT pattern, avg_accuracy, confidence, measured_count
                FROM search_term_learnings
                ORDER BY updated_at DESC
                LIMIT 5
            """))
            print("\nRecent learnings:")
            for row in result:
                print(f"  - {row[0]}: accuracy={row[1]:.2f}, confidence={row[2]}%, samples={row[3]}")

        print("✅ Database table working")
except Exception as e:
    print(f"❌ Error: {e}")

print("\n" + "=" * 80)
print("✅ ALL SEARCH TERM LOOP TESTS COMPLETE")
print("=" * 80)
```

### Step 4.2: Run Tests

```bash
# Local testing (with docker-compose running)
docker-compose exec backend python scripts/test_search_term_loop.py

# Should output:
# ✅ Learning extraction works
# ✅ Scoring adjustments working
# ✅ Database table working
```

---

## Phase 5: Integration Testing (2-3 hours)

### Step 5.1: Test Full Feedback Loop

```bash
# 1. Verify migration applied
docker-compose exec backend alembic current
# Should show: 014_add_search_term_learnings_table

# 2. Check Celery schedule has new task
docker-compose exec backend python3 << 'EOF'
from app.workers.celery_app import celery_app
if 'extract-search-term-learnings' in celery_app.conf.beat_schedule:
    print("✅ Task scheduled")
    print(f"Schedule: {celery_app.conf.beat_schedule['extract-search-term-learnings']}")
else:
    print("❌ Task NOT scheduled")
EOF

# 3. Test learning extraction manually
docker-compose exec backend python3 << 'EOF'
from app.workers.search_term_learning_tasks import extract_search_term_learnings
result = extract_search_term_learnings()
print(f"Status: {result['status']}")
print(f"Patterns stored: {result.get('patterns_stored', 0)}")
EOF

# 4. Verify scoring adjustments work
docker-compose exec backend python3 << 'EOF'
from app.workers.search_term_learning_tasks import get_scoring_adjustments
adj = get_scoring_adjustments('keyword_opportunity')
print(f"Accuracy factor: {adj['accuracy_factor']}")
print(f"Confidence boost: {adj['confidence_boost']}")
EOF
```

---

## Phase 6: Verify Full Integration (1 hour)

### Step 6.1: Test Complete Feedback Loop

Create test scenarios:

```python
# Simulated scenario:
# 1. SearchTermKeywordOptimizer generates recommendation (estimated_impact = $1000)
# 2. Recommendation gets implemented
# 3. 7 days later, actual_impact = $850 (85% of estimate)
# 4. extract_search_term_learnings() extracts pattern
# 5. get_scoring_adjustments() returns accuracy_factor = 0.85
# 6. Next time optimizer runs, it adjusts estimates by 0.85x
```

**Test file:** `scripts/integration_test_search_term_loop.py`

```python
"""Integration test for complete search term feedback loop"""

import sys
sys.path.insert(0, '/Users/bencastro/Documents/ClearPath/clearpath-ml-analytics')

from datetime import datetime, timedelta
from sqlalchemy import create_engine, text
import os

print("=" * 80)
print("INTEGRATION TEST: Search Term Feedback Loop")
print("=" * 80)

marketing_url = (
    f"postgresql://{os.getenv('POSTGRES_USER')}:{os.getenv('POSTGRES_PASSWORD')}"
    f"@{os.getenv('POSTGRES_SERVER')}:{os.getenv('POSTGRES_PORT')}/{os.getenv('POSTGRES_DB')}"
)

engine = create_engine(marketing_url)

# Test 1: Check schema
print("\n1. Checking schema...")
with engine.connect() as conn:
    result = conn.execute(text("""
        SELECT EXISTS (
            SELECT 1 FROM information_schema.tables
            WHERE table_name = 'search_term_learnings'
        )
    """))
    if result.scalar():
        print("   ✅ search_term_learnings table exists")
    else:
        print("   ❌ search_term_learnings table missing")

# Test 2: Check task scheduling
print("\n2. Checking Celery schedule...")
from app.workers.celery_app import celery_app
if 'extract-search-term-learnings' in celery_app.conf.beat_schedule:
    print("   ✅ extract-search-term-learnings task scheduled")
else:
    print("   ❌ extract-search-term-learnings task NOT scheduled")

# Test 3: Run learning extraction
print("\n3. Running learning extraction...")
from app.workers.search_term_learning_tasks import extract_search_term_learnings
result = extract_search_term_learnings()
if result['status'] == 'success':
    print(f"   ✅ Extraction successful")
    print(f"      - Patterns stored: {result.get('patterns_stored', 0)}")
else:
    print(f"   ⚠️ Extraction returned: {result['status']}")

# Test 4: Check scoring adjustments
print("\n4. Testing scoring adjustments...")
from app.workers.search_term_learning_tasks import get_scoring_adjustments
for pattern in ['keyword_opportunity', 'negative_keyword']:
    adj = get_scoring_adjustments(pattern)
    print(f"   {pattern}:")
    print(f"      - Accuracy: {adj['accuracy_factor']:.2f}x")
    print(f"      - Confidence: +{adj['confidence_boost']:.1f}")
    print(f"      - Weight: {adj['weight_factor']:.2f}x")

print("\n" + "=" * 80)
print("✅ INTEGRATION TEST COMPLETE")
print("=" * 80)
```

---

## Phase 7: Documentation (1 hour)

### Step 7.1: Update Documentation

**File to create:** `SEARCH_TERM_OPTIMIZER_FEEDBACK_LOOP.md`

```markdown
# Search Term Optimizer Feedback Loop Implementation

## What Was Added

### New Database Table: `search_term_learnings`
- Stores patterns extracted from measured search term recommendations
- Tracks accuracy of estimates vs. actual outcomes
- Calculates confidence in learned patterns

### New Celery Task: `extract-search-term-learnings`
- Runs daily at 6:30 AM UTC (after measurement)
- Processes measured recommendations from past 30 days
- Extracts patterns and calculates statistics
- Stores learnings for use in scoring adjustments

### Modified: `SearchTermKeywordOptimizer.score_keyword_opportunities()`
- Now uses learned patterns to adjust estimates
- Applies accuracy factors to estimated_impact
- Boosts confidence scores based on learned confidence
- Weights opportunity scores by learned success rates

### New Function: `get_scoring_adjustments()`
- Returns scoring multipliers based on learned patterns
- Used by optimizer before generating recommendations
- Provides accuracy_factor, confidence_boost, weight_factor

## How It Works

### Daily Workflow
```
Day N @ 6:00 AM:
  measure_search_term_recommendations()
  → Measures outcomes of 7-day-old recommendations
  → Updates actual_impact and actual_savings

Day N @ 6:30 AM:
  extract_search_term_learnings() (NEW)
  → Analyzes all measured recommendations
  → Extracts patterns and calculates accuracy
  → Stores learnings in search_term_learnings table

Day N+7 (Sunday):
  optimize_search_terms_weekly()
  → Generates new recommendations
  → Uses get_scoring_adjustments() to adjust scores
  → More accurate estimates based on learned patterns
```

### Example: Learning in Action
```
Week 1:
- Generate recommendation: "Add keyword XYZ" (estimated_impact = $1000)
- Implement recommendation
- Measure after 7 days: actual_impact = $850 (85% of estimate)

Week 1 @ 6:30 AM:
- Extract learning: keyword_opportunity pattern, accuracy = 0.85

Week 2:
- New recommendation: "Add keyword ABC" (estimated_impact = $1000)
- Apply learned accuracy: $1000 * 0.85 = $850 adjusted estimate
- More realistic prediction!
```

## Database Schema

```sql
CREATE TABLE search_term_learnings (
    id SERIAL PRIMARY KEY,
    pattern VARCHAR(255) UNIQUE,  -- "keyword_opportunity" or "negative_keyword"
    recommendation_type VARCHAR(50),
    search_term_quality VARCHAR(50),
    campaign_category VARCHAR(100),
    intent_type VARCHAR(50),
    success_rate FLOAT,  -- % that met expectations
    avg_accuracy FLOAT,  -- actual / estimated
    confidence INT,  -- 0-100 (more samples = more confident)
    measured_count INT,  -- number of outcomes measured
    avg_impact FLOAT,
    avg_savings FLOAT,
    created_at TIMESTAMP,
    updated_at TIMESTAMP,
    last_used_at TIMESTAMP
);
```

## Celery Schedule

```
Daily @ 6:30 AM UTC: extract-search-term-learnings
  - Extracts patterns from measured recommendations
  - Stores in search_term_learnings table
```

## Testing

Run the test suite:
```bash
docker-compose exec backend python scripts/test_search_term_loop.py
docker-compose exec backend python scripts/integration_test_search_term_loop.py
```

Expected results:
- ✅ search_term_learnings table exists
- ✅ extract-search-term-learnings task scheduled
- ✅ Learning extraction works
- ✅ Scoring adjustments return proper factors
```

---

## Summary Checklist

### Before Starting
- [ ] Understand the 4 phases
- [ ] Have AWS CLI or SSH access to EC2 (if deploying to AWS)
- [ ] Review `ML_SYSTEMS_FEEDBACK_ANALYSIS.md`

### Phase 1: Database (1 hour)
- [ ] Create migration file `014_add_search_term_learnings_table.py`
- [ ] Run migration (`alembic upgrade head`)
- [ ] Verify table created

### Phase 2: Learning Task (3-4 hours)
- [ ] Create `app/workers/search_term_learning_tasks.py`
- [ ] Implement `extract_search_term_learnings()`
- [ ] Implement `get_scoring_adjustments()`
- [ ] Add task to Celery schedule in `celery_app.py`

### Phase 3: Modify Scoring (2-3 hours)
- [ ] Update `SearchTermKeywordOptimizer.score_keyword_opportunities()`
- [ ] Update `SearchTermKeywordOptimizer.score_negative_keywords()`
- [ ] Apply learning adjustments to scores

### Phase 4: Unit Testing (2-3 hours)
- [ ] Create `scripts/test_search_term_loop.py`
- [ ] Test learning extraction
- [ ] Test scoring adjustments
- [ ] Test database queries

### Phase 5: Integration Testing (2-3 hours)
- [ ] Verify migration applied
- [ ] Verify task scheduled
- [ ] Run manual task execution
- [ ] Check database contents

### Phase 6: Full Integration (1 hour)
- [ ] Create `scripts/integration_test_search_term_loop.py`
- [ ] Test complete feedback loop
- [ ] Verify all components work together

### Phase 7: Documentation (1 hour)
- [ ] Create implementation guide
- [ ] Document Celery schedule changes
- [ ] Document API changes
- [ ] Create updated quick reference

### Final Deployment
- [ ] Run all tests one more time
- [ ] Update main documentation
- [ ] Commit to git
- [ ] Deploy to AWS EC2

---

**Total Effort:** 10-15 hours
**Result:** Complete ML feedback loop for all systems
**Ready to Deploy:** Yes, after testing and git commit

