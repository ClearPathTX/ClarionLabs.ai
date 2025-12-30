# ClearPath Database Setup - Copy & Paste Commands

## ✅ Step 1: Create the Database

Copy and paste this command into Terminal:

```bash
psql -h clarion-postgres.cnqa0yi2ao9u.us-east-2.rds.amazonaws.com \
     -U postgres \
     -p 5432 \
     -d postgres
```

**Password**: `$Shrugged552!`

Once connected, run:

```sql
CREATE DATABASE clearpath_app_db;
\l
\q
```

**What to verify**: You should see `clearpath_app_db` in the list

---

## ✅ Step 2: Create the Tables

Copy and paste this command:

```bash
psql -h clarion-postgres.cnqa0yi2ao9u.us-east-2.rds.amazonaws.com \
     -U postgres \
     -p 5432 \
     -d clearpath_app_db \
     -f /Users/bencastro/Documents/ClearPath/clearpath-ml-analytics/migrations/create_clearpath_app_db.sql
```

**Password**: `$Shrugged552!`

**What to look for**: Should see `Migration completed successfully!`

---

## ✅ Step 3: Verify Tables Were Created

```bash
psql -h clarion-postgres.cnqa0yi2ao9u.us-east-2.rds.amazonaws.com \
     -U postgres \
     -p 5432 \
     -d clearpath_app_db \
     -c "\dt"
```

**Password**: `$Shrugged552!`

**Expected**: Should list 6 tables (users, conversations, messages, etc.)

---

## ✅ Step 4: Test Database Connections

```bash
cd /Users/bencastro/Documents/ClearPath/clearpath-ml-analytics
python scripts/test_db_connection.py
```

**Expected**: Should show ✅ PASS for both databases

---

## ✅ Step 5: Start the Application

```bash
cd /Users/bencastro/Documents/ClearPath/clearpath-ml-analytics
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

**Expected**: Should start without errors

---

## Quick Reference

### Connect to clarion_postgres (Marketing Data)

```bash
psql -h clarion-postgres.cnqa0yi2ao9u.us-east-2.rds.amazonaws.com \
     -U postgres \
     -p 5432 \
     -d clarion_postgres
```

### Connect to clearpath_app_db (Application Data)

```bash
psql -h clarion-postgres.cnqa0yi2ao9u.us-east-2.rds.amazonaws.com \
     -U postgres \
     -p 5432 \
     -d clearpath_app_db
```

### View All Tables in clearpath_app_db

```sql
\dt
```

### View Sample Users

```sql
SELECT id, email, role, is_superuser FROM users;
```

### Count Rows in Each Table

```sql
SELECT 'users' as table_name, COUNT(*) as rows FROM users
UNION ALL
SELECT 'conversations', COUNT(*) FROM conversations
UNION ALL
SELECT 'messages', COUNT(*) FROM messages
UNION ALL
SELECT 'user_email_preferences', COUNT(*) FROM user_email_preferences
UNION ALL
SELECT 'campaign_alerts', COUNT(*) FROM campaign_alerts
UNION ALL
SELECT 'notifications', COUNT(*) FROM notifications;
```

---

## Default Test Users

After running the migration, you'll have these users:

| Email | Password | Role | Superuser |
|-------|----------|------|-----------|
| admin@clearpath.com | changeme123 | clearpath_employee | Yes |
| client@example.com | changeme123 | client | No |

**⚠️ Change these passwords in production!**

---

## Troubleshooting

### "psql: command not found"

Install PostgreSQL client:

```bash
brew install postgresql
```

### "connection timed out"

Check AWS security group allows your IP on port 5432

### "database 'clearpath_app_db' does not exist"

Run Step 1 first to create the database

### "relation 'users' does not exist"

Run Step 2 to create the tables

---

## What's Next?

Once all steps are complete:

1. ✅ Database created
2. ✅ Tables created
3. ✅ .env file updated (already done)
4. ✅ Application configured (already done)
5. 🔄 Update API routes to use correct database connections

See [QUICK_START_GUIDE.md](QUICK_START_GUIDE.md) for more details.
