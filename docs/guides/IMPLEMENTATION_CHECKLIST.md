# ClearPath Dual Database Implementation Checklist

## Overview

This checklist guides you through setting up the dual database architecture:
- **clarion_postgres** - Marketing data (existing)
- **clearpath_app_db** - Application data (new)

---

## Phase 1: Database Setup ✅ READY TO START

### Step 1: Create clearpath_app_db Database

**Option A: Same RDS Instance (Recommended for Start)**

```bash
# Connect to existing RDS instance
psql -h clarion-postgres.cnqa0yi2ao9u.us-east-2.rds.amazonaws.com \
     -U postgres \
     -p 5432 \
     -d postgres

# Create new database
CREATE DATABASE clearpath_app_db;

# Verify
\l clearpath_app_db
```

**Option B: New RDS Instance**
- See [docs/DATABASE_SETUP_GUIDE.md](DATABASE_SETUP_GUIDE.md) for detailed instructions

---

### Step 2: Run Database Migration

```bash
# Connect to new database
\c clearpath_app_db

# Or from command line:
psql -h clarion-postgres.cnqa0yi2ao9u.us-east-2.rds.amazonaws.com \
     -U postgres \
     -p 5432 \
     -d clearpath_app_db \
     -f migrations/create_clearpath_app_db.sql
```

**What this creates:**
- ✅ `users` table (with role: clearpath_employee/client)
- ✅ `conversations` table
- ✅ `messages` table
- ✅ `user_email_preferences` table (stores ben@example.com, preferences)
- ✅ `campaign_alerts` table (stores "notify when cost > $500" rules)
- ✅ `notifications` table (stores notification history for bell icon)

---

### Step 3: Verify Tables Created

```sql
-- List all tables
\dt

-- Check sample users
SELECT id, email, role, is_superuser FROM users;

-- Expected output:
--  id |        email           |       role          | is_superuser
-- ----+------------------------+---------------------+--------------
--   1 | admin@clearpath.com    | clearpath_employee  | t
--   2 | client@example.com     | client              | f
```

---

## Phase 2: Environment Configuration ⏳ PENDING

### Step 4: Update .env File

Add these new environment variables:

```bash
# Marketing Data Database (Existing) - DON'T CHANGE
POSTGRES_SERVER=clarion-postgres.cnqa0yi2ao9u.us-east-2.rds.amazonaws.com
POSTGRES_USER=postgres
POSTGRES_PASSWORD=<your_password>
POSTGRES_DB=clarion_postgres
POSTGRES_PORT=5432

# Application Data Database (NEW) - ADD THESE
APP_DB_SERVER=clarion-postgres.cnqa0yi2ao9u.us-east-2.rds.amazonaws.com
APP_DB_USER=postgres
APP_DB_PASSWORD=<your_password>  # Can be same password
APP_DB_NAME=clearpath_app_db
APP_DB_PORT=5432
```

**File location**: `/Users/bencastro/Documents/ClearPath/clearpath-ml-analytics/.env`

---

## Phase 3: Data Migration (Optional) ⏳ PENDING

### Step 5: Migrate Existing Data (If Needed)

If you have existing users/conversations in `clarion_postgres`:

```bash
# Make script executable
chmod +x scripts/migrate_app_data.py

# Run migration
python scripts/migrate_app_data.py
```

**What it migrates:**
- Users from clarion_postgres → clearpath_app_db
- Conversations from clarion_postgres → clearpath_app_db
- Messages from clarion_postgres → clearpath_app_db
- Email preferences, alerts, notifications (if they exist)

**⚠️ Skip this if you don't have existing data or want to start fresh**

---

## Phase 4: Application Code Updates ⏳ PENDING

### Step 6: Update Configuration File

**File**: `app/core/config.py`

Need to add:
```python
# Application Database (clearpath_app_db)
APP_DB_SERVER: str = os.getenv("APP_DB_SERVER")
APP_DB_USER: str = os.getenv("APP_DB_USER")
APP_DB_PASSWORD: str = os.getenv("APP_DB_PASSWORD")
APP_DB_NAME: str = os.getenv("APP_DB_NAME", "clearpath_app_db")
APP_DB_PORT: str = os.getenv("APP_DB_PORT", "5432")

@property
def APP_DATABASE_URI(self) -> str:
    return f"postgresql://{self.APP_DB_USER}:{self.APP_DB_PASSWORD}@{self.APP_DB_SERVER}:{self.APP_DB_PORT}/{self.APP_DB_NAME}?sslmode=require"
```

---

### Step 7: Update Session Management

**File**: `app/db/session.py`

Need to create two database engines:

```python
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from app.core.config import settings

# Marketing data database (clarion_postgres)
marketing_engine = create_engine(settings.DATABASE_URI, pool_pre_ping=True)
MarketingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=marketing_engine)

# Application data database (clearpath_app_db)
app_engine = create_engine(settings.APP_DATABASE_URI, pool_pre_ping=True)
AppSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=app_engine)

def get_marketing_db():
    """Get marketing database session (ad_group_performance, keyword_performance, etc.)"""
    db = MarketingSessionLocal()
    try:
        yield db
    finally:
        db.close()

def get_app_db():
    """Get application database session (users, conversations, notifications, etc.)"""
    db = AppSessionLocal()
    try:
        yield db
    finally:
        db.close()
```

---

### Step 8: Update API Routes

Routes that need **app_db** (clearpath_app_db):
- `app/routes/auth_api.py` - User authentication
- `app/routes/conversation_api.py` - Conversations and messages
- `app/routes/notification_api.py` - Notifications, alerts, email preferences

Routes that need **marketing_db** (clarion_postgres):
- `app/routes/data_api.py` - Marketing data queries
- `app/routes/database_explorer.py` - Database exploration
- `app/routes/analytics_api.py` - Analytics queries
- `app/routes/googleads_api.py` - Google Ads data

**Example change** in `app/routes/auth_api.py`:

```python
from app.db.session import get_app_db  # Changed from get_db

@router.post("/login")
async def login(
    credentials: LoginRequest,
    db: Session = Depends(get_app_db)  # Changed from get_db
):
    # ... rest of code
```

---

## Phase 5: Testing ⏳ PENDING

### Step 9: Test Database Connections

```bash
# Test connections
python -c "
from app.core.config import settings
print('Marketing DB:', settings.DATABASE_URI.split('@')[1].split('?')[0])
print('App DB:', settings.APP_DATABASE_URI.split('@')[1].split('?')[0])
"

# Test queries
python scripts/test_db_connection.py
```

---

### Step 10: Test API Endpoints

```bash
# Start the application
uvicorn app.main:app --reload

# Test user login (should use clearpath_app_db)
curl -X POST http://localhost:8000/api/v1/auth/login \
  -H "Content-Type: application/json" \
  -d '{"email": "admin@clearpath.com", "password": "changeme123"}'

# Test marketing data query (should use clarion_postgres)
curl -X GET http://localhost:8000/api/v1/database/tables \
  -H "Authorization: Bearer <your_token>"
```

---

## Phase 6: Production Deployment ⏳ PENDING

### Step 11: Change Default Passwords

```sql
-- Connect to clearpath_app_db
\c clearpath_app_db

-- Update admin password
UPDATE users
SET hashed_password = '<new_bcrypt_hash>'
WHERE email = 'admin@clearpath.com';

-- Or create new users via API
```

---

### Step 12: Update Production Environment

```bash
# Update production .env file with APP_DB_* variables
# Restart application
# Monitor logs for connection issues
```

---

## Success Criteria

### ✅ Database Setup Complete When:
- [ ] `clearpath_app_db` database exists in AWS RDS
- [ ] 6 tables created (users, conversations, messages, user_email_preferences, campaign_alerts, notifications)
- [ ] Sample users exist (admin@clearpath.com, client@example.com)
- [ ] Can connect via psql successfully

### ✅ Configuration Complete When:
- [ ] `.env` file has APP_DB_* variables
- [ ] `config.py` has APP_DATABASE_URI property
- [ ] `session.py` has two database engines (marketing and app)

### ✅ Migration Complete When:
- [ ] Auth routes use `get_app_db()`
- [ ] Conversation routes use `get_app_db()`
- [ ] Notification routes use `get_app_db()`
- [ ] Data/analytics routes use `get_marketing_db()`

### ✅ Testing Complete When:
- [ ] Can login successfully (uses clearpath_app_db)
- [ ] Can query marketing data (uses clarion_postgres)
- [ ] Can create/read conversations (uses clearpath_app_db)
- [ ] No database connection errors in logs

---

## Rollback Plan

If something goes wrong:

1. **Revert .env changes** - Remove APP_DB_* variables
2. **Revert code changes** - Git revert to previous commit
3. **Keep clarion_postgres as-is** - No changes to marketing database
4. **Delete clearpath_app_db** - If needed, but can leave it empty

The marketing database (`clarion_postgres`) is **never modified** by this migration, so your data is safe.

---

## Next Steps

1. ✅ **Start with Phase 1** - Create the database and run migrations
2. ⏳ **Update .env file** - Add APP_DB_* variables
3. ⏳ **Update application code** - Will need code changes to support dual databases
4. ⏳ **Test thoroughly** - Ensure both databases work correctly
5. ⏳ **Deploy to production** - When testing is complete

---

## Files Created

| File | Purpose |
|------|---------|
| [docs/DATABASE_SETUP_GUIDE.md](DATABASE_SETUP_GUIDE.md) | Complete AWS RDS setup guide |
| [migrations/create_clearpath_app_db.sql](../migrations/create_clearpath_app_db.sql) | SQL schema for clearpath_app_db |
| [scripts/migrate_app_data.py](../scripts/migrate_app_data.py) | Python script to migrate existing data |
| [docs/IMPLEMENTATION_CHECKLIST.md](IMPLEMENTATION_CHECKLIST.md) | This file |

---

## Support

Need help? Check:
- AWS RDS console for database health
- Application logs for connection errors
- `DATABASE_SETUP_GUIDE.md` for troubleshooting

**Current Status**: Ready for Phase 1 (Database Setup)
