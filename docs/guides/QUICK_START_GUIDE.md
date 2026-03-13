# ClearPath Dual Database - Quick Start Guide

## What We've Set Up

You now have a **dual database architecture** ready to use:

### Database 1: clarion_postgres (Marketing Data)
**Purpose**: Store all marketing analytics
**Tables**: ad_group_performance, keyword_performance, call_level_data, crm_enhancement

### Database 2: clearpath_app_db (Application Data)
**Purpose**: Store all application info
**Tables**: users, conversations, messages, user_email_preferences, campaign_alerts, notifications

---

## Step 1: Create the Database (DO THIS FIRST)

### Connect to Your RDS Instance

```bash
psql -h clarion-postgres.cnqa0yi2ao9u.us-east-2.rds.amazonaws.com \
     -U postgres \
     -p 5432 \
     -d postgres
```

### Create clearpath_app_db

```sql
CREATE DATABASE clearpath_app_db;
\q
```

### Run the Migration Script

```bash
cd /Users/bencastro/Documents/ClearPath/clearpath-ml-analytics

psql -h clarion-postgres.cnqa0yi2ao9u.us-east-2.rds.amazonaws.com \
     -U postgres \
     -p 5432 \
     -d clearpath_app_db \
     -f migrations/create_clearpath_app_db.sql
```

**What this creates:**
- ✅ users table (with role: clearpath_employee / client)
- ✅ conversations table
- ✅ messages table
- ✅ user_email_preferences table (stores ben@example.com, alert preferences)
- ✅ campaign_alerts table (stores "notify when cost > $500" rules)
- ✅ notifications table (stores notification history for bell icon)
- ✅ 2 sample users (admin@clearpath.com, client@example.com)

---

## Step 2: Update Your .env File

Add these lines to your [.env](./.env) file:

```bash
# Application Data Database (NEW - ADD THESE)
APP_DB_SERVER=clarion-postgres.cnqa0yi2ao9u.us-east-2.rds.amazonaws.com
APP_DB_USER=postgres
APP_DB_PASSWORD=<your_same_password>
APP_DB_NAME=clearpath_app_db
APP_DB_PORT=5432
```

**Note**: Keep all your existing POSTGRES_* variables - they're still needed for marketing data!

---

## Step 3: Test the Setup

### Test Database Connection

```bash
psql -h clarion-postgres.cnqa0yi2ao9u.us-east-2.rds.amazonaws.com \
     -U postgres \
     -p 5432 \
     -d clearpath_app_db \
     -c "SELECT COUNT(*) as table_count FROM information_schema.tables WHERE table_schema='public';"
```

**Expected output**: Should show 6 tables

### Verify Sample Users

```sql
psql -h clarion-postgres.cnqa0yi2ao9u.us-east-2.rds.amazonaws.com \
     -U postgres \
     -p 5432 \
     -d clearpath_app_db \
     -c "SELECT id, email, role, is_superuser FROM users;"
```

**Expected output**:
```
 id |         email          |       role          | is_superuser
----+------------------------+---------------------+--------------
  1 | admin@clearpath.com    | clearpath_employee  | t
  2 | client@example.com     | client              | f
```

**Default password for both**: `changeme123`

---

## Step 4: Start Your Application

```bash
cd /Users/bencastro/Documents/ClearPath/clearpath-ml-analytics

# Start the backend
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

The application will now:
- ✅ Use `clearpath_app_db` for users, conversations, notifications
- ✅ Use `clarion_postgres` for marketing data (Google Ads, keywords, calls)
- ✅ Automatically validate both database connections on startup

---

## How to Use the Dual Databases in Your Code

### For Marketing Data Routes

Use `get_marketing_db()`:

```python
from app.db.session import get_marketing_db
from sqlalchemy.orm import Session
from fastapi import Depends

@router.get("/google-ads")
async def get_google_ads(db: Session = Depends(get_marketing_db)):
    # This queries clarion_postgres
    results = db.query(AdGroupPerformance).all()
    return results
```

### For Application Data Routes

Use `get_app_db()`:

```python
from app.db.session import get_app_db
from sqlalchemy.orm import Session
from fastapi import Depends

@router.post("/login")
async def login(db: Session = Depends(get_app_db)):
    # This queries clearpath_app_db
    user = db.query(User).filter_by(email=email).first()
    return user
```

---

## Database Mapping - Which Table Goes Where?

### clearpath_app_db (Application Data)
✅ users
✅ conversations
✅ messages
✅ user_email_preferences
✅ campaign_alerts
✅ notifications

**Routes that use this**:
- [app/routes/auth_api.py](../app/routes/auth_api.py) - Login, register, user management
- [app/routes/conversation_api.py](../app/routes/conversation_api.py) - Chat conversations
- [app/routes/notification_api.py](../app/routes/notification_api.py) - Alerts and notifications

### clarion_postgres (Marketing Data)
✅ ad_group_performance
✅ keyword_performance
✅ call_level_data
✅ crm_enhancement
✅ campaign_performance
✅ conversion_actions

**Routes that use this**:
- [app/routes/data_api.py](../app/routes/data_api.py) - Marketing data queries
- [app/routes/database_explorer.py](../app/routes/database_explorer.py) - Database exploration
- [app/routes/analytics_api.py](../app/routes/analytics_api.py) - Analytics
- [app/routes/googleads_api.py](../app/routes/googleads_api.py) - Google Ads integration

---

## What Changed in Your Code

### 1. [app/core/config.py](../app/core/config.py)
**Added**:
- `APP_DB_SERVER`, `APP_DB_USER`, `APP_DB_PASSWORD`, `APP_DB_NAME`, `APP_DB_PORT`
- `APP_DATABASE_URI` property for application database connection
- Validation to ensure both databases are configured

### 2. [app/db/session.py](../app/db/session.py)
**Added**:
- `get_marketing_db()` - For marketing data (clarion_postgres)
- `get_app_db()` - For application data (clearpath_app_db)
- Separate database engines and sessions for each database

**Note**: Old `get_db()` still works and defaults to marketing database for backward compatibility.

---

## User Roles Explained

The `users` table now has a `role` column:

### clearpath_employee
- **Who**: Internal ClearPath staff
- **Access**: All campaigns, all customers
- **Superuser**: Can be set to True
- **Example**: admin@clearpath.com

### client
- **Who**: External customers
- **Access**: Limited to specific campaigns/customers (via allowed_campaign_ids, allowed_customer_ids)
- **Superuser**: Always False
- **Example**: client@example.com

---

## Notification System Tables Explained

### user_email_preferences
**Purpose**: Store email addresses and notification settings
**Example data**:
- ben@clearpath.com
- Wants campaign alerts: YES
- Wants weekly digest: YES

### campaign_alerts
**Purpose**: Store alert rules
**Example data**:
- Alert type: "cost"
- Rule: "cost > $500"
- Action: Send email + in-app notification

### notifications
**Purpose**: Store notification history (powers the bell icon)
**Example data**:
- Title: "Campaign cost exceeded threshold"
- Message: "Campaign X spent $520 (threshold: $500)"
- Is read: False (shows in bell icon)

---

## Troubleshooting

### Error: "APPLICATION DATABASE NOT CONFIGURED"
**Solution**: Add `APP_DB_*` variables to your `.env` file (see Step 2)

### Error: "database 'clearpath_app_db' does not exist"
**Solution**: Run Step 1 to create the database

### Error: "relation 'users' does not exist"
**Solution**: Run the migration script (Step 1)

### Error: Connection timeout
**Solution**: Check AWS security group allows your IP on port 5432

---

## Next Steps

1. ✅ **Create database** - Run Step 1
2. ✅ **Update .env** - Run Step 2
3. ✅ **Test connection** - Run Step 3
4. ✅ **Start app** - Run Step 4
5. 🔄 **Update routes** - Modify your API routes to use correct database:
   - Auth routes → `get_app_db()`
   - Conversation routes → `get_app_db()`
   - Notification routes → `get_app_db()`
   - Marketing data routes → `get_marketing_db()`

---

## Files Created

| File | Purpose |
|------|---------|
| [docs/DATABASE_SETUP_GUIDE.md](DATABASE_SETUP_GUIDE.md) | Detailed AWS RDS setup guide |
| [migrations/create_clearpath_app_db.sql](../migrations/create_clearpath_app_db.sql) | Database schema creation script |
| [scripts/migrate_app_data.py](../scripts/migrate_app_data.py) | Data migration script (not needed - starting fresh) |
| [docs/IMPLEMENTATION_CHECKLIST.md](IMPLEMENTATION_CHECKLIST.md) | Detailed implementation checklist |
| [docs/QUICK_START_GUIDE.md](QUICK_START_GUIDE.md) | This file |
| [app/core/config.py](../app/core/config.py) | ✅ Updated with dual database support |
| [app/db/session.py](../app/db/session.py) | ✅ Updated with two database connections |

---

## Need Help?

- See [DATABASE_SETUP_GUIDE.md](DATABASE_SETUP_GUIDE.md) for detailed instructions
- See [IMPLEMENTATION_CHECKLIST.md](IMPLEMENTATION_CHECKLIST.md) for step-by-step checklist
- Check AWS RDS console for database health
- Review application logs for connection errors
