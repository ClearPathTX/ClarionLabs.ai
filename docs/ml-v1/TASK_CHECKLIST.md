# Recommendation Feedback System - Task Checklist

## Quick Reference for Implementation

---

## ✅ Phase 1: Database (2 hours)

### 1.1 Create recommendation_feedback table
- [ ] Create Alembic migration file
- [ ] Define table schema with all columns
- [ ] Add indexes for performance
- [ ] Test migration locally
- [ ] Run migration on cloud

### 1.2 Update messages table
- [ ] Add `recommendations` JSONB column
- [ ] Create migration
- [ ] Test locally
- [ ] Deploy to cloud

---

## ✅ Phase 2: Backend API (4 hours)

### 2.1 Create models
- [ ] Create `app/models/recommendation_feedback.py`
- [ ] Define SQLAlchemy model
- [ ] Add relationships to User, Conversation, Message
- [ ] Test model creation and queries

### 2.2 Create API endpoints
- [ ] Create `app/routes/recommendation_feedback_api.py`
- [ ] `POST /recommendations/feedback` - Mark implemented/rejected
- [ ] `GET /recommendations/feedback` - List recommendations
- [ ] `GET /recommendations/feedback/{id}` - Get specific
- [ ] `PUT /recommendations/feedback/{id}/rating` - Add rating
- [ ] `GET /recommendations/outcomes` - Dashboard data
- [ ] Add authentication/authorization
- [ ] Add error handling
- [ ] Update Swagger docs

### 2.3 Modify call_analysis_api
- [ ] Parse recommendations from AI response
- [ ] Save to database with linking
- [ ] Return recommendation IDs in response
- [ ] Handle multi-campaign comparisons

---

## ✅ Phase 3: Frontend UI (6 hours)

### 3.1 Recommendation Card Component
- [ ] Create `RecommendationCard.tsx`
- [ ] Add "Mark as Implemented" button
- [ ] Add "Reject" button
- [ ] Show status badges
- [ ] Display outcome when available
- [ ] Make mobile responsive

### 3.2 Analyst Page Integration
- [ ] Add RecommendationsSection component
- [ ] Add tabs: Pending/Implemented/All
- [ ] Add campaign filter
- [ ] Add date sorting
- [ ] Connect to API
- [ ] Real-time updates

### 3.3 Outcomes Dashboard
- [ ] Create `OutcomesDashboard.tsx` page
- [ ] Success rate metrics
- [ ] Performance charts
- [ ] Top performing types
- [ ] Recent successes/failures list
- [ ] Campaign and date filters
- [ ] Export functionality

---

## ✅ Phase 4: Background Jobs (4 hours)

### 4.1 Outcome Measurement Task
- [ ] Create `app/workers/recommendation_tasks.py`
- [ ] Implement `measure_recommendation_outcomes()` task
- [ ] Find recommendations from 7 days ago
- [ ] Measure each recommendation
- [ ] Update database with outcomes
- [ ] Add error handling and logging

### 4.2 Outcome Measurement Logic
- [ ] Create `app/ml/outcome_measurement.py`
- [ ] Implement `get_campaign_metrics()` method
- [ ] Implement `calculate_impact_score()` method
- [ ] Query marketing database correctly
- [ ] Handle missing data
- [ ] Test with real data

### 4.3 Schedule Celery Beat
- [ ] Update `app/workers/celery_config.py`
- [ ] Schedule task for 3 AM daily
- [ ] Test manual trigger
- [ ] Verify on local
- [ ] Verify on cloud

---

## 📋 Verification Checklist

After deployment, verify:

- [ ] User can see recommendations in Analyst page
- [ ] "Mark as Implemented" button works
- [ ] Recommendation status updates in real-time
- [ ] Celery task runs daily at 3 AM
- [ ] Outcomes measured after 7 days
- [ ] Dashboard shows correct metrics
- [ ] Impact scores calculated correctly
- [ ] ML training includes feedback data
- [ ] No errors in backend logs
- [ ] No errors in Celery logs

---

## 🎯 Success Criteria

### Week 1: 5+ recommendations tracked, 2+ marked as implemented
### Week 2: First outcomes measured automatically
### Month 3: 50+ tracked, ML shows improved accuracy

**Total Time:** 3-4 days for complete implementation
