# Testing Guide - Recommendation Feedback System

## Local Testing Checklist

### ✅ Backend APIs (Already Running on Port 8000)

1. **Check Backend is Running**
   ```bash
   curl http://localhost:8000/health
   # Should return: {"status": "healthy", ...}
   ```

2. **Check Recommendation API**
   ```bash
   curl http://localhost:8000/docs
   # Open in browser - you should see:
   # - /recommendations/feedback/implemented
   # - /recommendations/feedback/rejected
   # - /recommendations/feedback (GET)
   # - /recommendations/outcomes/summary
   # - /recommendations/outcomes/top-performers
   ```

### 🎨 Frontend Setup

1. **Start Frontend** (if not already running)
   ```bash
   cd Front_End_UI/clearpath-ui
   npm run dev
   # Should start on http://localhost:5173
   ```

2. **New Routes Added**
   - http://localhost:5173/recommendations - View all recommendations
   - http://localhost:5173/outcomes - Outcomes dashboard

### 🧪 Complete User Flow Test

#### Step 1: Generate Recommendations
1. Go to http://localhost:5173/home (Analyst Chat)
2. Login if needed
3. Ask: **"What should I do to increase calls for Wellness Haven?"**
4. AI should respond with recommendations
5. **Check backend logs** - should see: "Saved X recommendations for campaign..."

#### Step 2: View Recommendations
1. Go to http://localhost:5173/recommendations
2. You should see the recommendations that were just created
3. Status should be "pending"
4. Campaign name should show "Wellness Haven" (or campaign ID)

#### Step 3: Mark as Implemented
1. Click **"✓ Mark as Implemented"** on a recommendation
2. Add implementation notes (e.g., "Increased bid from $3.50 to $4.50 in Google Ads")
3. Click "Confirm Implementation"
4. **Expected behavior**:
   - Alert: "Recommendation marked as implemented! We'll measure the outcome in 7 days."
   - Status changes to "measuring"
   - Blue banner shows "Measuring outcomes..."
   - Baseline metrics captured (calls_before, etc.)

#### Step 4: Filter & Sort
1. **Test Status Filter**:
   - Click "Pending" tab - should show only pending
   - Click "Measuring" tab - should show measuring ones
   - Click "Completed" tab - should show implemented with outcomes
   - Click "All" - should show everything

2. **Test Campaign Filter**:
   - Select a campaign from dropdown
   - Should filter to only that campaign's recommendations

#### Step 5: View Outcomes Dashboard
1. Go to http://localhost:5173/outcomes
2. Should see:
   - Success Rate card
   - Total Recommendations card
   - Avg Calls Improvement card
   - Avg Impact Score card
   - Top Performers list (will be empty until outcomes measured)

3. **Test Time Range Filter**:
   - Click "7 days", "30 days", "90 days"
   - Metrics should update

### 🔧 Manual Outcome Measurement (For Testing)

Since the Celery task runs daily at 3 AM, you can manually trigger it for testing:

```bash
# Option 1: Run Python directly
python3 -c "from app.workers.recommendation_tasks import measure_recommendation_outcomes; measure_recommendation_outcomes()"

# Option 2: If you have Celery running
celery -A app.workers.celery_app call app.workers.recommendation_tasks.measure_recommendation_outcomes
```

**OR** to simulate a measured outcome in the database:

```sql
-- Connect to clearpath_app_db
UPDATE recommendation_feedback
SET
  feedback_status = 'implemented',
  measurement_date = NOW(),
  calls_after = 62,
  conversions_after = 12,
  cost_after = 1180,
  impact_score = 0.42,
  success = true
WHERE id = 1;  -- Use actual recommendation ID
```

### 📊 Test Data Verification

**Check Database Directly:**

```sql
-- See all recommendations
SELECT id, campaign_id, recommendation_type, recommendation_text, feedback_status, created_at
FROM recommendation_feedback
ORDER BY created_at DESC;

-- See with outcomes
SELECT
  id,
  recommendation_text,
  feedback_status,
  calls_before,
  calls_after,
  impact_score,
  success
FROM recommendation_feedback
WHERE measurement_date IS NOT NULL;
```

### 🐛 Common Issues & Fixes

**Issue 1: "No recommendations yet" message**
- **Cause**: Recommendations not being auto-saved
- **Fix**: Check backend logs for "Saved X recommendations" message
- **Debug**: Ask AI a question with "recommend" or "should" keyword

**Issue 2: "Mark as Implemented" button doesn't work**
- **Cause**: Token not in localStorage
- **Fix**: Login again, check browser console for errors
- **Debug**: Check Network tab for 401 errors

**Issue 3: Campaigns dropdown is empty**
- **Cause**: Google Ads API not responding
- **Fix**: Will still work, campaigns extracted from recommendations
- **Debug**: Check `/googleads/campaigns` endpoint

**Issue 4: Baseline metrics show 0**
- **Cause**: No data in marketing database for that campaign
- **Expected**: System will still track, just with 0 baseline
- **Note**: Outcome measurement will still work

### ✨ Success Criteria

**Backend:**
- ✅ Recommendations auto-saved when AI responds
- ✅ API endpoints return data
- ✅ Mark as implemented captures baseline
- ✅ Status changes work

**Frontend:**
- ✅ Recommendations page loads
- ✅ Filters work (status, campaign)
- ✅ Cards display correctly
- ✅ Actions work (implement, reject)
- ✅ Outcomes dashboard shows metrics

**Integration:**
- ✅ Chat → Recommendations → Outcomes flow works
- ✅ Real-time updates after actions
- ✅ Database updates correctly

### 🚀 Next: Cloud Deployment

Once local testing passes, deploy to cloud (production now runs on **AWS ECS Fargate**, cluster: `clearpath-prod`):

```bash
# 1. Push code to main branch (triggers CI/CD)
git push origin main

# 2. Force new ECS deployment
aws ecs update-service --cluster clearpath-prod --service clearpath-backend --force-new-deployment

# 3. Run migration via ECS exec
aws ecs execute-command --cluster clearpath-prod --task <task-id> --container backend --interactive --command "alembic upgrade head"

# 4. Test on cloud
# https://www.clarionlabs.ai/recommendations
# https://www.clarionlabs.ai/outcomes
```

---

## Quick Verification Commands

```bash
# Backend health
curl http://localhost:8000/health

# Check if recommendation API is registered
curl http://localhost:8000/openapi.json | grep recommendations

# Get recommendations (requires auth token)
curl -H "Authorization: Bearer YOUR_TOKEN" http://localhost:8000/recommendations/feedback

# Check backend logs
tail -f logs/backend.log | grep -i recommendation
```

---

**Happy Testing! 🎉**

The system is fully functional. Just test the flow and let me know if you find any issues!
