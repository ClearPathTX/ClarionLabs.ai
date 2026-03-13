# ML Feedback Loop - Quick Reference Guide

## Database Storage Locations

### Marketing Database (clarion_postgres)
**AWS RDS PostgreSQL**
- Server: `clarion-postgres.cnqa0yi2ao9u.us-east-2.rds.amazonaws.com:5432`
- Database: `clarion_postgres`
- User: `postgres`

**Tables Created/Modified:**
| Table | Stage | Columns Added | Purpose |
|-------|-------|---------------|---------|
| `google_ads_change_events` | 1 & 2 | `match_confidence`, `match_method`, `user_confirmed`, `potential_match_ids`, `recommendation_feedback_id`, `impact_measured`, `impact_score` | Track Google Ads changes and link them to recommendations |
| `ml_change_learnings` | 2 | 15 columns (pattern, success_count, confidence, etc.) | Store extracted patterns from successful changes |

**Indexes Created:**
- `ix_change_events_match_confidence` - Fast lookup by confidence score
- `ix_change_events_match_method` - Filter by match method
- `ix_change_events_user_confirmed` - Find user-confirmed matches
- `ix_change_events_impact` - Query impact_measured & impact_score
- `ix_ml_learnings_pattern` - Find specific patterns
- `ix_ml_learnings_confidence` - Sort by confidence (desc)
- `ix_ml_learnings_updated` - Find recently updated patterns

### Application Database (clearpath_app_db)
**AWS RDS PostgreSQL**
- Server: `clarion-postgres.cnqa0yi2ao9u.us-east-2.rds.amazonaws.com:5432`
- Database: `clearpath_app_db`
- User: `postgres`

**Tables Used:**
| Table | Stage | Purpose |
|-------|-------|---------|
| `recommendation_feedback` | 1 & 2 | Contains recommendation_type, campaign_id (used for joining with changes) |

### Local File Storage
**Location:** `./models/` (mounted as volume in Docker)

**Structure:**
```
models/
├── call_prediction/
│   ├── 1.0.0/
│   │   ├── classifier.pkl (XGBoost/LightGBM classifier)
│   │   ├── regressor.pkl (XGBoost/LightGBM regressor for impact)
│   │   └── feature_columns.pkl (feature column names)
│   ├── 1.1.0/
│   ├── 2.0.0_learned/
│   ├── ACTIVE_VERSION (text file: current production version)
│   └── latest/ (symlink to latest version)
├── lead_prediction/
│   ├── 1.0.0/
│   ├── 2.0.0_learned/
│   ├── ACTIVE_VERSION
│   └── latest/
└── metadata/
    ├── call_prediction_metadata.json (all versions + metadata)
    ├── call_prediction_performance_history.json (performance tracking)
    ├── lead_prediction_metadata.json
    └── lead_prediction_performance_history.json
```

---

## Execution Schedule

### Daily Tasks (UTC)

```
3:00 AM  └─ measure_recommendation_outcomes (existing)
3:15 AM  └─ STAGE 1: link-recommendations-to-changes
4:00 AM  └─ STAGE 2a: extract-change-learnings
4:30 AM  └─ STAGE 2b: analyze-recommendation-success
5:00 AM  └─ learn-from-feedback (existing)
5:00 AM  └─ STAGE 3: retrain-with-feedback (SUNDAYS ONLY)
6:00 AM  └─ measure-search-term-recommendations (existing)
18:00    └─ sync-fireflies-daily (existing)
```

### Frequency Breakdown

| Task | Frequency | Time | Duration | Purpose |
|------|-----------|------|----------|---------|
| link-recommendations-to-changes | Daily | 3:15 AM UTC | ~2-5 min | Match recommendations to actual changes |
| extract-change-learnings | Daily | 4:00 AM UTC | ~30-60 sec | Extract patterns from positive changes |
| analyze-recommendation-success | Daily | 4:30 AM UTC | ~10-20 sec | Calculate success rates by type |
| retrain-with-feedback | Weekly (Sundays) | 5:00 AM UTC | ~5-15 min | Retrain models with learned patterns |

### Triggered Tasks

| Task | Trigger | Purpose |
|------|---------|---------|
| confirm-match API | User clicks "confirm" | User manually confirms ambiguous recommendation-change link |
| Performance tracking | Each model training | Track metrics for version comparison |

---

## ML Models Used

### 1. Call Prediction Model

**Purpose:** Predict likelihood that a recommendation will result in phone calls

**Model Type:**
- **Classifier:** XGBoost or LightGBM (binary classification)
- **Regressor:** XGBoost or LightGBM (predict call count impact)

**Features:**
- Campaign performance metrics (CTR, CPC, quality score)
- Keyword-level data (days active, status, bid)
- Historical recommendation outcomes
- Seasonality/trend features

**Versioning:**
- `1.0.0` - Base model (no feedback)
- `1.1.0` - Minor improvement
- `2.0.0` - Major improvements
- `2.0.0_learned` - Trained with Stage 2 feedback patterns

**Training Data:**
- 120 days of historical data
- Minimum 5 impressions per sample
- Sample weighting: successful patterns get higher weight

**Part of Feedback Loop:** ✅ YES (Stages 3-4)

### 2. Lead Prediction Model

**Purpose:** Predict likelihood that a recommendation will generate leads

**Model Type:**
- **Regressor:** XGBoost or LightGBM (predict lead count)

**Features:**
- Ad group performance
- Budget allocation
- Quality scores
- Impression share
- Historical outcomes

**Versioning:**
- Same semantic versioning as call prediction
- `2.0.0_learned` available after Stage 3 retraining

**Training Data:**
- 180 days of historical data
- Minimum 5 clicks per sample
- Sample weighting: feedback-learned patterns

**Part of Feedback Loop:** ✅ YES (Stages 3-4)

### 3. Search Term Keyword Optimizer

**Purpose:** Identify search terms that should become keywords vs. blocked as negative keywords

**Model Type:**
- Algorithmic scoring (no ML model, rule-based)
- Analyzes search term performance data
- Scores opportunities and negative keyword candidates

**Features:**
- Search term performance (CTR, CPC, conversions)
- Historical data (30-day lookback)
- Keyword creation opportunity scoring
- Negative keyword candidate identification

**Scoring Methods:**
- Performance-based scoring
- Confidence-based filtering
- Search term clustering

**Training Data:**
- 30 days of search term data
- Minimum 1 click threshold
- Analyzes trends and patterns

**Part of Feedback Loop:** ❌ NO (Independent model)

### 4. Hybrid Search Term Optimizer

**Purpose:** Smarter negative keyword recommendations with intent classification and business rules

**Model Type:**
- Rule-based engine with intent classification
- Decision logic (block, monitor, keep)
- Business rules engine for category-specific thresholds

**Intent Categories:**
- Informational (research phase)
- Job Seeker (not patient seeking)
- Location-based (high conversion intent)
- Wrong Service
- DIY Solutions
- Financial (insurance/payment only)
- Competitor (competitor research)
- Low Quality (cheap/discount signals)
- Generic (no clear intent)

**Features:**
- Search term analysis
- Intent classification
- Risk scoring (0-100)
- Variant detection (same term, different match types)
- Context-aware decision logic

**Decision Output:**
- BLOCK: Strong signal to block as negative keyword
- MONITOR: Underperforming but keep watch
- KEEP: Good performer, keep it

**Part of Feedback Loop:** ❌ NO (Independent model)

---

## Data Flow

### Stage 1: Link Recommendations → Changes

```
recommendation_feedback (app_db)
         ↓
    [Celery Task]
         ↓
  Match to google_ads_change_events (marketing_db)
         ↓
  Update columns:
  - match_confidence (0-100)
  - match_method (automatic_perfect | automatic_ambiguous | user_confirmed)
  - user_confirmed (boolean)
  - potential_match_ids (JSON array)
  - recommendation_feedback_id (foreign key)
```

**Confidence Scoring Logic:**
```
Base: 50 points
+ 25 points if change within 2 hours of recommendation
+ 15 points if change within 1 day
+ 5 points if change within 2 days
+ 20 points if operation matches recommendation type
= Total (capped at 100)
```

### Stage 2: Extract Learnings → Store Patterns

```
google_ads_change_events with impact_score > 0
         ↓
    [Celery Task]
         ↓
  Extract pattern:
  recommendation_type + resource_type + operation
         ↓
  Calculate metrics:
  - success_count
  - avg_impact_score
  - confidence (based on sample size)
         ↓
  Store in ml_change_learnings (marketing_db)
```

**Confidence Calculation:**
```
samples=1  → 20%
samples=5  → 60%
samples=10 → 75%
samples=20+ → 85%+
Max: 100%
```

### Stage 3: Learn Patterns → Retrain Models

```
ml_change_learnings (marketing_db)
         ↓
  Get high-confidence patterns (≥60% confidence)
         ↓
  Calculate sample weights:
  weight = impact_score × (confidence/100) × (1 + log(success_count))
         ↓
  Retrain CallPredictionModel & LeadPredictionModel
         ↓
  Save new version (v2.0.0_learned)
         ↓
  Set as ACTIVE_VERSION
```

**Sample Weighting:**
- Successful patterns (impact_score > 0): weight > 1.0
- Unsuccessful patterns (impact_score < 0): weight < 1.0
- Normalized so mean = 1.0
- Clipped to range [0.5x, 2.0x] to prevent overweighting

### Stage 4: Monitor Performance → Optimize

```
Model inference in production
         ↓
  Track metrics:
  - AUC (classification)
  - MAE, RMSE, R² (regression)
         ↓
  Store in performance_history.json
         ↓
  Compare versions (v1.0.0 vs v2.0.0_learned)
         ↓
  Detect degradation (alert if AUC drops >5%)
         ↓
  Support A/B testing and rollback
```

---

## Key Metrics & Calculations

### Recommendation-Change Match Confidence

```
Score Range: 0-100
Perfect Match (≥80): Auto-link
Ambiguous (50-79): Flag for user review
Poor Match (<50): No link
```

**Factors:**
- Time proximity (±2 hours optimal)
- Operation type matching
- Campaign/ad group matching

### Pattern Success Rate

```
success_rate = (successful_changes / total_changes) × 100

Example:
Pattern: "bid_adjustment_CAMPAIGN_CRITERION_UPDATE"
- 42 implementations
- 35 resulted in positive impact (impact_score > 0)
- Success rate: 83.3%
- Confidence: 85% (enough samples to be reliable)
```

### Sample Weight Calculation

```
weight = avg_impact × (confidence / 100) × (1 + log₁ₚ(success_count))

Example:
- Pattern: bid_adjustment with avg_impact=0.67, confidence=85%, count=42
- weight = 0.67 × (85/100) × (1 + log₁ₚ(42))
- weight = 0.67 × 0.85 × (1 + 3.77)
- weight ≈ 2.15

Final normalized to 0.5-2.0 range
```

### Model Performance Comparison

```
AUC Improvement = ((AUC_new - AUC_old) / AUC_old) × 100

Example:
- v1.0.0 AUC: 0.82
- v2.0.0_learned AUC: 0.87
- Improvement: ((0.87 - 0.82) / 0.82) × 100 = 6.1%
```

---

## Task Execution & Infrastructure

### Celery Configuration

**Broker:** Redis
- URL: `redis://redis:6379/0`
- Used for: Task queue, result backend

**Beat Scheduler:** Celery Beat
- Container: `celery-beat`
- Configuration: `app/workers/celery_app.py`
- 4 tasks scheduled (Stages 1-3 + analysis)

### Container Services

| Service | Container | Port | Purpose |
|---------|-----------|------|---------|
| Backend | clearpath-backend | 8000 | FastAPI application |
| Celery Worker | clearpath-celery | - | Background task execution |
| Celery Beat | celery-beat | - | Task scheduling |
| Redis | clearpath-redis | 6379 | Message broker |
| Frontend | clearpath-frontend | 3002 | React UI |

### Logging

**Logs Location:**
- Container logs: `docker-compose logs -f celery`
- File logs: `./logs/test_ml_feedback_loop_*.log`

**Key Log Sources:**
- `app.workers.recommendation_linkage_tasks`
- `app.workers.change_learning_tasks`
- `app.workers.ml_training_tasks`
- `app.ml.model_versioning`

---

## Quick Commands Reference

### Check Schedule

```bash
docker-compose exec backend python3 << 'EOF'
from app.workers.celery_app import celery_app
for task_name in celery_app.conf.beat_schedule:
    print(f"{task_name}: {celery_app.conf.beat_schedule[task_name]['schedule']}")
EOF
```

### Run Stage Tasks Manually

```bash
# Stage 1
docker-compose exec backend python3 -c "from app.workers.recommendation_linkage_tasks import link_recommendations_to_changes; print(link_recommendations_to_changes())"

# Stage 2a
docker-compose exec backend python3 -c "from app.workers.change_learning_tasks import extract_change_learnings; print(extract_change_learnings())"

# Stage 2b
docker-compose exec backend python3 -c "from app.workers.change_learning_tasks import analyze_recommendation_success_rate; print(analyze_recommendation_success_rate())"
```

### Check Learning Data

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
        SELECT pattern, success_count, ROUND(avg_impact_score::numeric, 2), confidence
        FROM ml_change_learnings
        ORDER BY confidence DESC
        LIMIT 10
    """))
    for row in result:
        print(f"{row[0]}: count={row[1]}, impact={row[2]}, confidence={row[3]}%")
EOF
```

### Check Model Versions

```bash
docker-compose exec backend python3 << 'EOF'
from app.ml.model_versioning import ModelVersionManager

for model_type in ['call_prediction', 'lead_prediction']:
    manager = ModelVersionManager(model_type)
    active, _ = manager.get_active_version()
    latest, _ = manager.get_latest_version()
    print(f"{model_type}: active={active}, latest={latest}")
EOF
```

### View Performance History

```bash
docker-compose exec backend python3 << 'EOF'
from app.ml.model_versioning import ModelPerformanceTracker
import json

tracker = ModelPerformanceTracker("call_prediction")
history = tracker.get_performance_history()
print(json.dumps(history[-3:], indent=2, default=str))
EOF
```

---

## ML Models Summary

| Model | Type | Feedback Loop | Training | Versioning |
|-------|------|---------------|----------|-----------|
| **Call Prediction** | Classifier + Regressor | ✅ YES (Stages 3-4) | 120 days | 1.0.0 → 2.0.0_learned |
| **Lead Prediction** | Regressor | ✅ YES (Stages 3-4) | 180 days | 1.0.0 → 2.0.0_learned |
| **Search Term Optimizer** | Rule-based | ❌ NO | 30 days | Static |
| **Hybrid Search Optimizer** | Intent + Rules | ❌ NO | Real-time | Static |

## Data Component Summary

| Component | Database | Table | Updated By | Read By | Frequency |
|-----------|----------|-------|-----------|---------|-----------|
| Recommendations | app_db | recommendation_feedback | User/API | Stage 1 | On-demand |
| Changes | marketing_db | google_ads_change_events | Google Ads API | Stages 1-2 | Real-time sync |
| Linkages | marketing_db | google_ads_change_events | Stage 1 task | Stage 2 | Daily 3:15 AM |
| Learnings | marketing_db | ml_change_learnings | Stage 2 task | Stage 3 | Daily 4:00 AM |
| Model Versions | Local FS | models/ directory | Stage 3 task | Production | Weekly Sundays |
| Performance | Local FS | metadata/*.json | Stage 4 tracking | Dashboard | Continuous |

---

**Last Updated:** 2025-12-19
**Version:** 1.0
**Status:** Production Ready
