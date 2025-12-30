# ML Recommendation Feedback & Learning System
## Implementation Plan

**Goal:** Create a complete feedback loop where the ML system learns from the success/failure of its own recommendations over time.

**Database:** `clearpath_app_db` (NOT marketing database)

---

## 📋 Task Breakdown

### Phase 1: Database Schema (clearpath_app_db)
**Priority:** HIGH | **Estimated Time:** 2 hours

#### Task 1.1: Create recommendation_feedback table
**File:** `migrations/versions/xxx_add_recommendation_feedback.py`

```sql
CREATE TABLE recommendation_feedback (
    id SERIAL PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    conversation_id INTEGER REFERENCES conversations(id) ON DELETE SET NULL,
    message_id INTEGER REFERENCES messages(id) ON DELETE SET NULL,

    -- Recommendation details
    campaign_id INTEGER NOT NULL,
    campaign_name VARCHAR(500),
    recommendation_type VARCHAR(50) NOT NULL,  -- 'increase_bids', 'pause_keyword', 'add_keyword', etc.
    recommendation_text TEXT NOT NULL,
    recommendation_data JSONB,  -- {'keyword': '[alcohol rehab]', 'bid_change': '30%', etc.}

    -- User feedback
    feedback_status VARCHAR(20) DEFAULT 'pending',  -- 'pending', 'implemented', 'rejected', 'ignored'
    feedback_rating INTEGER CHECK (feedback_rating BETWEEN 1 AND 5),
    feedback_comment TEXT,
    user_marked_implemented BOOLEAN DEFAULT FALSE,

    -- Implementation tracking
    implemented_at TIMESTAMP,

    -- Performance metrics (before implementation - 7 days prior)
    calls_before INTEGER,
    cost_before DECIMAL(10, 2),
    conversions_before INTEGER,
    clicks_before INTEGER,
    impressions_before INTEGER,

    -- Performance metrics (after implementation - 7 days after)
    calls_after INTEGER,
    cost_after DECIMAL(10, 2),
    conversions_after INTEGER,
    clicks_after INTEGER,
    impressions_after INTEGER,
    outcome_measured_at TIMESTAMP,

    -- Calculated impact
    impact_score FLOAT,  -- -1.0 to +1.0 (negative = bad, positive = good)
    success BOOLEAN,  -- TRUE if recommendation improved metrics
    prediction_accuracy FLOAT,  -- How close prediction was to actual

    created_at TIMESTAMP DEFAULT NOW(),
    updated_at TIMESTAMP DEFAULT NOW(),

    INDEX idx_rec_campaign (campaign_id, recommendation_type),
    INDEX idx_rec_status (feedback_status, implemented_at),
    INDEX idx_rec_user (user_id, created_at),
    INDEX idx_rec_success (success, impact_score)
);
```

#### Task 1.2: Add recommendation tracking to messages
**File:** `migrations/versions/xxx_add_recommendations_to_messages.py`

```sql
ALTER TABLE messages
ADD COLUMN recommendations JSONB DEFAULT '[]';  -- Array of recommendation objects

COMMENT ON COLUMN messages.recommendations IS
'Structured recommendations from AI response for tracking';
```

**Acceptance Criteria:**
- [ ] Migration runs successfully on local
- [ ] Migration runs successfully on cloud
- [ ] Tables created in clearpath_app_db
- [ ] Indexes created properly
- [ ] Foreign key constraints work

---

### Phase 2: Backend API Endpoints
**Priority:** HIGH | **Estimated Time:** 4 hours

#### Task 2.1: Create recommendation tracking models
**File:** `app/models/recommendation_feedback.py`

```python
from sqlalchemy import Column, Integer, String, Text, Boolean, DateTime, Float, DECIMAL, ForeignKey
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import relationship
from datetime import datetime
from app.db.base_class import Base

class RecommendationFeedback(Base):
    __tablename__ = "recommendation_feedback"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey('users.id', ondelete='CASCADE'), nullable=False)
    conversation_id = Column(Integer, ForeignKey('conversations.id', ondelete='SET NULL'))
    message_id = Column(Integer, ForeignKey('messages.id', ondelete='SET NULL'))

    # ... (rest of columns from schema above)

    # Relationships
    user = relationship("User")
    conversation = relationship("Conversation")
    message = relationship("Message")
```

**Acceptance Criteria:**
- [ ] Model matches database schema
- [ ] Relationships work correctly
- [ ] Can query and create records

#### Task 2.2: Create recommendation feedback API
**File:** `app/routes/recommendation_feedback_api.py`

**Endpoints to implement:**

```python
POST /recommendations/feedback
# Mark recommendation as implemented/rejected
Body: {
    "recommendation_id": 123,
    "status": "implemented",
    "comment": "Increased bids on this keyword"
}

GET /recommendations/feedback
# List all recommendations for user with their status
Query params: ?status=pending&campaign_id=123

GET /recommendations/feedback/{id}
# Get details of a specific recommendation and its outcome

PUT /recommendations/feedback/{id}/rating
# Add user rating after seeing results
Body: {
    "rating": 5,
    "comment": "Calls increased by 40%!"
}

GET /recommendations/outcomes
# Get dashboard data showing what worked
Response: {
    "total_recommendations": 45,
    "implemented": 28,
    "success_rate": 0.78,
    "top_performing_types": [...],
    "recent_successes": [...]
}
```

**Acceptance Criteria:**
- [ ] All endpoints work
- [ ] Proper authentication/authorization
- [ ] Error handling
- [ ] API documented in Swagger

#### Task 2.3: Modify call_analysis_api to save recommendations
**File:** `app/routes/call_analysis_api.py`

Update the `/call-analysis/chat` endpoint to:
1. Parse recommendations from AI response
2. Save them to `recommendation_feedback` table
3. Link to conversation and message
4. Return recommendation IDs in response

```python
# In chat_analysis function, after getting AI response:

# Extract structured recommendations
recommendations = extract_recommendations_from_response(
    response_text=response_text,
    campaign_ids=campaign_ids,
    context_data=context_data
)

# Save to database
saved_recommendations = []
for rec in recommendations:
    feedback = RecommendationFeedback(
        user_id=current_user.id,
        conversation_id=conversation_id,
        message_id=message_id,
        campaign_id=rec['campaign_id'],
        recommendation_type=rec['type'],
        recommendation_text=rec['text'],
        recommendation_data=rec['data'],
        feedback_status='pending'
    )
    db.add(feedback)
    db.flush()
    saved_recommendations.append(feedback.id)

db.commit()

# Return with recommendation tracking IDs
return {
    "status": "success",
    "answer": response_text,
    "recommendation_ids": saved_recommendations
}
```

**Acceptance Criteria:**
- [ ] Recommendations extracted from AI response
- [ ] Saved to database with proper linking
- [ ] Returned in API response
- [ ] Works for multi-campaign comparisons

---

### Phase 3: Frontend UI Components
**Priority:** HIGH | **Estimated Time:** 6 hours

#### Task 3.1: Add "Mark as Implemented" button to recommendations
**File:** `Front_End_UI/clearpath-ui/src/components/RecommendationCard.tsx`

Create new component:

```tsx
interface RecommendationCardProps {
  recommendation: {
    id: number;
    text: string;
    type: string;
    campaign_name: string;
    status: 'pending' | 'implemented' | 'rejected';
    impact_score?: number;
    success?: boolean;
  };
  onMarkImplemented: (id: number) => void;
  onReject: (id: number) => void;
}

export function RecommendationCard({ recommendation, onMarkImplemented, onReject }: RecommendationCardProps) {
  return (
    <div className="recommendation-card">
      <div className="rec-header">
        <Badge type={recommendation.type} />
        <StatusBadge status={recommendation.status} />
      </div>

      <p className="rec-text">{recommendation.text}</p>

      <div className="rec-actions">
        {recommendation.status === 'pending' && (
          <>
            <Button
              variant="primary"
              onClick={() => onMarkImplemented(recommendation.id)}
            >
              ✓ Mark as Implemented
            </Button>
            <Button
              variant="secondary"
              onClick={() => onReject(recommendation.id)}
            >
              ✗ Not Doing This
            </Button>
          </>
        )}

        {recommendation.status === 'implemented' && recommendation.success !== undefined && (
          <OutcomeDisplay
            success={recommendation.success}
            impact_score={recommendation.impact_score}
          />
        )}
      </div>
    </div>
  );
}
```

**Acceptance Criteria:**
- [ ] Shows recommendation text clearly
- [ ] Shows current status (pending/implemented/rejected)
- [ ] Mark as Implemented button works
- [ ] Reject button works
- [ ] Shows outcome when available
- [ ] Mobile responsive

#### Task 3.2: Add recommendations section to Analyst page
**File:** `Front_End_UI/clearpath-ui/src/pages/Analyst.tsx`

Add new section:

```tsx
// In Analyst page, add:
<RecommendationsSection
  recommendations={recommendations}
  onUpdate={handleRecommendationUpdate}
/>
```

Display recommendations below the chat interface with:
- Tabs: "Pending" | "Implemented" | "All"
- Filter by campaign
- Sort by date/impact

**Acceptance Criteria:**
- [ ] Shows all recommendations from conversations
- [ ] Filterable by status and campaign
- [ ] Updates in real-time when marked
- [ ] Links back to original conversation

#### Task 3.3: Create Outcomes Dashboard page
**File:** `Front_End_UI/clearpath-ui/src/pages/OutcomesDashboard.tsx`

New page showing:

```
┌─────────────────────────────────────────────────┐
│ ML Recommendations Performance                  │
├─────────────────────────────────────────────────┤
│                                                  │
│  📊 Success Rate: 78%  (28/36 implemented)      │
│  📈 Avg Impact: +0.65  (positive)               │
│  💰 Total Value: +145 calls, -$2,340 cost      │
│                                                  │
├─────────────────────────────────────────────────┤
│ Top Performing Recommendation Types             │
├─────────────────────────────────────────────────┤
│  1. Add "near me" variants        92% success   │
│  2. Increase bids 30%             85% success   │
│  3. Convert to phrase match       76% success   │
│  4. Pause underperformers         65% success   │
├─────────────────────────────────────────────────┤
│ Recent Successes                                 │
├─────────────────────────────────────────────────┤
│  [alcohol rehab near me] - ForwardRecovery      │
│  ✓ +6 calls (+40%), Cost per call: $45 → $37   │
│  Implemented: Nov 12 → Measured: Nov 19         │
└─────────────────────────────────────────────────┘
```

**Acceptance Criteria:**
- [ ] Shows overall success metrics
- [ ] Charts of performance over time
- [ ] Top performing recommendation types
- [ ] Recent successes and failures
- [ ] Filterable by campaign and date range
- [ ] Export data capability

---

### Phase 4: Background Jobs (Celery)
**Priority:** HIGH | **Estimated Time:** 4 hours

#### Task 4.1: Create outcome measurement Celery task
**File:** `app/workers/recommendation_tasks.py`

```python
from celery import shared_task
from datetime import datetime, timedelta
from app.models.recommendation_feedback import RecommendationFeedback
from app.db.session import get_db

@shared_task(name="measure_recommendation_outcomes")
def measure_recommendation_outcomes():
    """
    Daily task to measure outcomes of recommendations implemented 7 days ago

    Runs every day at 3 AM
    """
    db = next(get_db())

    # Find recommendations implemented exactly 7 days ago that haven't been measured
    seven_days_ago = datetime.now() - timedelta(days=7)

    recommendations = db.query(RecommendationFeedback).filter(
        RecommendationFeedback.feedback_status == 'implemented',
        RecommendationFeedback.implemented_at.between(
            seven_days_ago,
            seven_days_ago + timedelta(hours=24)
        ),
        RecommendationFeedback.outcome_measured_at.is_(None)
    ).all()

    for rec in recommendations:
        try:
            # Measure outcome
            outcome = measure_single_recommendation_outcome(rec)

            # Update record
            rec.calls_after = outcome['calls']
            rec.cost_after = outcome['cost']
            rec.conversions_after = outcome['conversions']
            rec.impact_score = outcome['impact_score']
            rec.success = outcome['success']
            rec.outcome_measured_at = datetime.now()

            db.commit()

            logger.info(f"Measured outcome for recommendation {rec.id}: impact={outcome['impact_score']}")

        except Exception as e:
            logger.error(f"Error measuring recommendation {rec.id}: {e}")
            db.rollback()

    db.close()
    return len(recommendations)


def measure_single_recommendation_outcome(rec: RecommendationFeedback) -> dict:
    """
    Measure the outcome of a single recommendation

    Compares 7 days BEFORE vs 7 days AFTER implementation
    """
    from app.ml.outcome_measurement import OutcomeMeasurement

    measurer = OutcomeMeasurement()

    # Get before metrics (7 days before implementation)
    before = measurer.get_campaign_metrics(
        campaign_id=rec.campaign_id,
        keyword=rec.recommendation_data.get('keyword'),
        start_date=rec.implemented_at - timedelta(days=7),
        end_date=rec.implemented_at
    )

    # Get after metrics (7 days after implementation)
    after = measurer.get_campaign_metrics(
        campaign_id=rec.campaign_id,
        keyword=rec.recommendation_data.get('keyword'),
        start_date=rec.implemented_at,
        end_date=rec.implemented_at + timedelta(days=7)
    )

    # Calculate impact
    impact_score = measurer.calculate_impact_score(before, after)
    success = impact_score > 0.1  # Threshold for "success"

    return {
        'calls': after['calls'],
        'cost': after['cost'],
        'conversions': after['conversions'],
        'clicks': after['clicks'],
        'impressions': after['impressions'],
        'impact_score': impact_score,
        'success': success
    }
```

**Acceptance Criteria:**
- [ ] Task runs daily at 3 AM
- [ ] Measures all recommendations from 7 days ago
- [ ] Queries correct metrics from database
- [ ] Calculates impact score correctly
- [ ] Updates database records
- [ ] Handles errors gracefully
- [ ] Logs progress

#### Task 4.2: Create outcome measurement logic
**File:** `app/ml/outcome_measurement.py`

```python
class OutcomeMeasurement:
    """
    Measures the real-world outcomes of ML recommendations
    """

    def get_campaign_metrics(self, campaign_id, keyword, start_date, end_date):
        """Get metrics for a campaign/keyword during a time period"""
        # Query keyword_performance table
        # Join with call_level_data for calls
        # Return aggregated metrics
        pass

    def calculate_impact_score(self, before: dict, after: dict) -> float:
        """
        Calculate impact score from before/after metrics

        Returns: -1.0 to +1.0
        - Positive = good (calls up, cost per call down)
        - Negative = bad (calls down, cost up)
        """
        # Weight different metrics
        weights = {
            'calls': 0.4,
            'cost_per_call': 0.3,
            'conversions': 0.2,
            'ctr': 0.1
        }

        # Calculate normalized changes
        # Return weighted score
        pass
```

**Acceptance Criteria:**
- [ ] Queries correct data from marketing DB
- [ ] Handles missing data gracefully
- [ ] Impact score calculation makes sense
- [ ] Tested with real data

#### Task 4.3: Schedule Celery beat task
**File:** `app/workers/celery_config.py`

```python
from celery.schedules import crontab

beat_schedule = {
    'measure-recommendation-outcomes': {
        'task': 'measure_recommendation_outcomes',
        'schedule': crontab(hour=3, minute=0),  # Daily at 3 AM
    },
}
```

**Acceptance Criteria:**
- [ ] Task scheduled correctly
- [ ] Runs on both local and cloud
- [ ] Can be manually triggered for testing
- [ ] Logs visible in Celery logs

---

### Phase 5: Enhanced ML Training
**Priority:** MEDIUM | **Estimated Time:** 4 hours

#### Task 5.1: Integrate recommendation outcomes into training data
**File:** `scripts/train_call_prediction_model.py`

Modify training to include recommendation feedback:

```python
def create_training_dataset_with_feedback(self):
    """
    Enhanced training dataset that includes:
    1. Historical keyword performance (existing)
    2. Recommendation outcomes (NEW)
    """

    # Get base training data (existing code)
    df = self.create_training_dataset(...)

    # Add recommendation outcome features
    feedback_df = self.get_recommendation_feedback_features()

    # Merge with main dataset
    df = df.merge(feedback_df, on=['keyword_text', 'campaign_id'], how='left')

    return df


def get_recommendation_feedback_features(self):
    """
    Query recommendation_feedback table for features

    Returns DataFrame with:
    - keyword_text
    - campaign_id
    - times_recommended: how many times this keyword was recommended
    - times_successful: how many times recommendation worked
    - avg_impact_score: average impact when this keyword was recommended
    - last_recommendation_outcome: most recent outcome
    """
    query = """
        SELECT
            recommendation_data->>'keyword' as keyword_text,
            campaign_id,
            COUNT(*) as times_recommended,
            SUM(CASE WHEN success THEN 1 ELSE 0 END) as times_successful,
            AVG(impact_score) as avg_impact_score,
            MAX(impact_score) FILTER (WHERE outcome_measured_at IS NOT NULL) as last_outcome
        FROM recommendation_feedback
        WHERE feedback_status = 'implemented'
          AND outcome_measured_at IS NOT NULL
        GROUP BY recommendation_data->>'keyword', campaign_id
    """

    return pd.read_sql(query, self.db)
```

**Acceptance Criteria:**
- [ ] Training script queries feedback table
- [ ] Feedback features added to training data
- [ ] Model learns from past recommendation outcomes
- [ ] Training still works without feedback data (backwards compatible)
- [ ] New model shows improved prediction accuracy

#### Task 5.2: Add recommendation success prediction
**File:** `app/ml/call_prediction.py`

Add new method to predict if a recommendation will work:

```python
def predict_recommendation_success(
    self,
    recommendation_type: str,
    keyword: str,
    campaign_id: int,
    current_metrics: dict
) -> dict:
    """
    Predict if a recommendation is likely to succeed

    Returns:
    {
        'success_probability': 0.85,
        'predicted_impact': +0.65,
        'confidence': 0.78,
        'similar_past_recommendations': 8
    }
    """
    # Query similar past recommendations
    # Use model to predict outcome
    # Return probability and confidence
    pass
```

**Acceptance Criteria:**
- [ ] Can predict recommendation success
- [ ] Uses historical feedback data
- [ ] Returns confidence level
- [ ] Integrated into recommendation generation

---

### Phase 6: Testing & Deployment
**Priority:** HIGH | **Estimated Time:** 3 hours

#### Task 6.1: Write tests
**Files:**
- `tests/test_recommendation_feedback_api.py`
- `tests/test_outcome_measurement.py`
- `tests/test_celery_tasks.py`

Test coverage:
- [ ] API endpoints work correctly
- [ ] Database operations
- [ ] Outcome measurement logic
- [ ] Celery tasks
- [ ] Impact score calculation

#### Task 6.2: Create database migration for cloud
**File:** Run migrations on cloud database

```bash
# On cloud server
docker exec clearpath-backend alembic upgrade head
```

**Acceptance Criteria:**
- [ ] Migration runs on cloud
- [ ] No data loss
- [ ] Tables created correctly

#### Task 6.3: Deploy to cloud
**Steps:**
1. Deploy code changes
2. Run database migrations
3. Restart Celery workers
4. Verify Celery beat schedule
5. Test end-to-end flow

**Acceptance Criteria:**
- [ ] All features work on cloud
- [ ] Celery tasks running
- [ ] UI shows recommendations correctly
- [ ] Can mark as implemented
- [ ] Outcomes measured after 7 days

---

## 📊 Success Metrics

### Week 1 (Implementation)
- [ ] Database tables created
- [ ] API endpoints functional
- [ ] UI shows recommendations
- [ ] "Mark as Implemented" works

### Week 2 (First Outcomes)
- [ ] First outcomes measured automatically
- [ ] Dashboard shows results
- [ ] Users can see what worked

### Month 1 (Learning)
- [ ] 10+ recommendations implemented
- [ ] 5+ outcomes measured
- [ ] ML training includes feedback data

### Month 3 (Improvement)
- [ ] 50+ recommendations tracked
- [ ] Success rate visible in dashboard
- [ ] ML predictions more accurate
- [ ] Users actively marking implementations

---

## 🔧 Technical Dependencies

**Backend:**
- SQLAlchemy models
- Alembic migrations
- Celery + Redis
- FastAPI endpoints

**Frontend:**
- React components
- API integration
- State management

**Database:**
- PostgreSQL (clearpath_app_db)
- New tables with proper indexes

**Infrastructure:**
- Celery beat for scheduling
- Cron job or systemd timer as backup

---

## 📝 Notes

1. **Database Choice:** Using `clearpath_app_db` (NOT marketing DB) because:
   - Application-specific feature
   - User-specific data
   - Doesn't pollute marketing data
   - Can iterate faster

2. **7-Day Window:** Chosen because:
   - Long enough to see impact
   - Short enough for quick feedback
   - Standard in marketing analytics

3. **Impact Score Calculation:**
   - Weighted metric: calls (40%), cost efficiency (30%), conversions (20%), CTR (10%)
   - Normalized to -1 to +1 range
   - >0.1 = success, <-0.1 = failure

4. **Future Enhancements:**
   - A/B testing framework
   - Automatic rollback of bad recommendations
   - Personalized recommendations per user
   - Predictive alerts when metrics decline

---

## 🚀 Getting Started

1. Review this plan
2. Create Git branch: `feature/recommendation-feedback-system`
3. Start with Phase 1 (Database)
4. Deploy incrementally
5. Test thoroughly before production

**Estimated Total Time:** 23 hours (~3-4 days)

**Priority Order:**
1. Phase 1 & 2 (Backend foundation) - Day 1-2
2. Phase 3 (UI) - Day 2-3
3. Phase 4 (Background jobs) - Day 3-4
4. Phase 5 (Enhanced ML) - Day 4
5. Phase 6 (Testing & Deploy) - Day 4
