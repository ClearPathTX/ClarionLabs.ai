# API Routes Database Mapping

## Overview

All API routes have been updated to use the correct database connection based on the data they access.

---

## Database Mapping Summary

### ✅ Application Database Routes (`get_app_db()`)

These routes use **clearpath_app_db** for user and application data:

| Route File | Purpose | Tables Used |
|------------|---------|-------------|
| [auth_api.py](../app/routes/auth_api.py) | User authentication, registration, login | users |
| [conversation_api.py](../app/routes/conversation_api.py) | Chat conversation management | conversations, messages |
| [notification_api.py](../app/routes/notification_api.py) | Notifications, alerts, email preferences | notifications, campaign_alerts, user_email_preferences |

**Endpoints include:**
- `POST /auth/register` - Register new user
- `POST /auth/login` - User login
- `GET /conversations` - List conversations
- `POST /conversations` - Create conversation
- `GET /notifications` - Get notifications
- `POST /notifications/alerts` - Create campaign alert

---

### ✅ Marketing Database Routes (`get_marketing_db()`)

These routes use **clarion_postgres** for marketing analytics data:

| Route File | Purpose | Tables Used |
|------------|---------|-------------|
| [analytics_api.py](../app/routes/analytics_api.py) | Analytics and metrics | ad_group_performance, keyword_performance |
| [data_api.py](../app/routes/data_api.py) | Marketing data queries | ad_group_performance, keyword_performance, call_level_data, crm_enhancement |
| [data_validation.py](../app/routes/data_validation.py) | Data quality checks | ad_group_performance, keyword_performance |
| [database_explorer.py](../app/routes/database_explorer.py) | Database exploration UI | ad_group_performance, keyword_performance, call_level_data, crm_enhancement |
| [ml_api.py](../app/routes/ml_api.py) | Machine learning predictions | ad_group_performance, keyword_performance |
| [llm_api.py](../app/routes/llm_api.py) | AI-powered insights | ad_group_performance, keyword_performance, call_level_data, crm_enhancement |

**Endpoints include:**
- `GET /analytics/*` - Analytics dashboards
- `GET /data/*` - Marketing data queries
- `GET /database/tables` - Explore database tables
- `POST /llm/insights` - Generate AI insights
- `POST /ml/predict` - ML predictions

---

## Dual Database Route

### [llm_api.py](../app/routes/llm_api.py)

This route imports **both** database connections:
```python
from app.db.session import get_marketing_db, get_app_db
```

**Currently uses**: `get_marketing_db()` for marketing data queries

**Future use**: Can add `get_app_db()` parameter to endpoints that need to save conversations

**Example of dual database usage:**
```python
@router.post("/insights/save")
async def save_insight(
    request: InsightRequest,
    marketing_db: Session = Depends(get_marketing_db),  # For data queries
    app_db: Session = Depends(get_app_db),              # For saving conversation
    user: User = Depends(get_current_active_user)
):
    # Query marketing data from clarion_postgres
    campaigns = marketing_db.query(AdGroupPerformance).all()

    # Save conversation to clearpath_app_db
    conversation = Conversation(user_id=user.id, title="...")
    app_db.add(conversation)
    app_db.commit()
```

---

## Quick Reference

### Application Data (clearpath_app_db)
```python
from app.db.session import get_app_db

@router.get("/endpoint")
async def my_endpoint(db: Session = Depends(get_app_db)):
    # Access: users, conversations, messages,
    # user_email_preferences, campaign_alerts, notifications
    pass
```

### Marketing Data (clarion_postgres)
```python
from app.db.session import get_marketing_db

@router.get("/endpoint")
async def my_endpoint(db: Session = Depends(get_marketing_db)):
    # Access: ad_group_performance, keyword_performance,
    # call_level_data, crm_enhancement
    pass
```

### Both Databases
```python
from app.db.session import get_marketing_db, get_app_db

@router.get("/endpoint")
async def my_endpoint(
    marketing_db: Session = Depends(get_marketing_db),
    app_db: Session = Depends(get_app_db)
):
    # Access both databases
    pass
```

---

## Verification

Run this to verify all routes are using the correct database:

```bash
grep -r "from app.db.session import" app/routes/*.py
```

**Expected output:**
```
app/routes/analytics_api.py:from app.db.session import get_marketing_db
app/routes/auth_api.py:from app.db.session import get_app_db
app/routes/conversation_api.py:from app.db.session import get_app_db
app/routes/data_api.py:from app.db.session import get_marketing_db
app/routes/data_validation.py:from app.db.session import get_marketing_db
app/routes/database_explorer.py:from app.db.session import get_marketing_db
app/routes/llm_api.py:from app.db.session import get_marketing_db, get_app_db
app/routes/ml_api.py:from app.db.session import get_marketing_db
app/routes/notification_api.py:from app.db.session import get_app_db
```

---

## Testing

Start the application:

```bash
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

### Test Application Database Endpoints

```bash
# Register a new user
curl -X POST http://localhost:8000/api/v1/auth/register \
  -H "Content-Type: application/json" \
  -d '{
    "email": "test@example.com",
    "password": "password123",
    "full_name": "Test User"
  }'

# Login
curl -X POST http://localhost:8000/api/v1/auth/login \
  -H "Content-Type: application/json" \
  -d '{
    "email": "admin@clearpath.com",
    "password": "changeme123"
  }'
```

### Test Marketing Database Endpoints

```bash
# Get database tables
curl -X GET http://localhost:8000/api/v1/database/tables \
  -H "Authorization: Bearer <your_token>"

# Get Google Ads data
curl -X GET "http://localhost:8000/api/v1/data/google-ads?limit=10" \
  -H "Authorization: Bearer <your_token>"
```

---

## Status

✅ **All routes updated and verified**
- 3 routes using clearpath_app_db
- 6 routes using clarion_postgres
- 1 route with both database imports (llm_api)

**Last updated**: 2025-11-03
