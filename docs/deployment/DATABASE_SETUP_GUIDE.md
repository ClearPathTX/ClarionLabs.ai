# ClearPath Dual Database Setup Guide

## Overview

ClearPath uses a **dual database architecture** to separate concerns:

- **clarion_postgres** - Marketing data and analytics
- **clearpath_app_db** - Application data (users, conversations, notifications)

---

## Database Architecture

### Database 1: clarion_postgres (Marketing Data)
**Purpose**: Store all marketing analytics and campaign data

**Tables**:
- `google_ads_data` - Google Ads campaign metrics
- `keyword_performance` - Keyword-level performance data
- `call_level_data` - Call tracking with transcripts
- `crm_enhancement` - Lead tracking and VOB data
- `conversion_actions` - Google Ads conversion tracking
- `campaign_performance` - Campaign-level metrics

**Location**: Already exists at `clarion-postgres.cnqa0yi2ao9u.us-east-2.rds.amazonaws.com`

---

### Database 2: clearpath_app_db (Application Data)
**Purpose**: Store all application state and user data

**Tables**:
- `users` - User accounts and authentication
- `conversations` - Chat conversation sessions
- `messages` - Individual chat messages
- `user_email_preferences` - Email settings and preferences
- `campaign_alerts` - Alert rules and thresholds
- `notifications` - In-app notifications

**Location**: To be created on same RDS instance or new RDS instance

---

## AWS RDS Setup Instructions

### Option 1: Create New Database on Existing RDS Instance (Recommended)

This is the simplest approach - create a new database on your existing RDS instance.

#### Step 1: Connect to Existing RDS Instance

```bash
psql -h clarion-postgres.cnqa0yi2ao9u.us-east-2.rds.amazonaws.com \
     -U postgres \
     -p 5432 \
     -d postgres
```

Or use a GUI tool like:
- **pgAdmin** - PostgreSQL administration GUI
- **DBeaver** - Universal database tool
- **AWS RDS Console** - Query Editor

#### Step 2: Create New Database

```sql
-- Create the new database
CREATE DATABASE clearpath_app_db
    WITH
    OWNER = postgres
    ENCODING = 'UTF8'
    LC_COLLATE = 'en_US.UTF-8'
    LC_CTYPE = 'en_US.UTF-8'
    TABLESPACE = pg_default
    CONNECTION LIMIT = -1;

-- Verify creation
\l clearpath_app_db
```

#### Step 3: Connect to New Database

```bash
psql -h clarion-postgres.cnqa0yi2ao9u.us-east-2.rds.amazonaws.com \
     -U postgres \
     -p 5432 \
     -d clearpath_app_db
```

#### Step 4: Run Migration Script

```bash
# From your project root
psql -h clarion-postgres.cnqa0yi2ao9u.us-east-2.rds.amazonaws.com \
     -U postgres \
     -p 5432 \
     -d clearpath_app_db \
     -f migrations/create_clearpath_app_db.sql
```

---

### Option 2: Create New RDS Instance (Production Isolation)

Use this if you want complete separation between marketing data and application data.

#### Step 1: Create RDS Instance via AWS Console

1. Go to **AWS RDS Console** → **Create database**
2. Configuration:
   - **Engine**: PostgreSQL 15.x or higher
   - **Template**: Production or Dev/Test
   - **DB Instance Identifier**: `clearpath-app-db`
   - **Master username**: `postgres`
   - **Master password**: (use same or different from clarion_postgres)
   - **Instance class**: db.t3.micro (start small) or db.t3.small
   - **Storage**: 20 GB SSD (GP3)
   - **Region**: US-East-2 (same as clarion_postgres)
   - **VPC**: Same VPC as clarion_postgres
   - **Public access**: Yes (if accessing from outside AWS)
   - **Security group**: Same as clarion_postgres or create new with port 5432 open

3. Click **Create database**

#### Step 2: Update Security Group

Ensure the security group allows inbound PostgreSQL connections:
- **Type**: PostgreSQL
- **Protocol**: TCP
- **Port**: 5432
- **Source**: Your IP address or 0.0.0.0/0 (for development only)

#### Step 3: Connect to New RDS Instance

Wait for instance to be available (5-10 minutes), then connect:

```bash
psql -h <new-rds-endpoint>.us-east-2.rds.amazonaws.com \
     -U postgres \
     -p 5432 \
     -d postgres
```

#### Step 4: Create Database

```sql
CREATE DATABASE clearpath_app_db;
\c clearpath_app_db
```

#### Step 5: Run Migration Script

```bash
psql -h <new-rds-endpoint>.us-east-2.rds.amazonaws.com \
     -U postgres \
     -p 5432 \
     -d clearpath_app_db \
     -f migrations/create_clearpath_app_db.sql
```

---

## Environment Configuration

### Update .env File

Add the new database connection details:

```bash
# Marketing Data Database (Existing)
POSTGRES_SERVER=clarion-postgres.cnqa0yi2ao9u.us-east-2.rds.amazonaws.com
POSTGRES_USER=postgres
POSTGRES_PASSWORD=your_password_here
POSTGRES_DB=clarion_postgres
POSTGRES_PORT=5432

# Application Data Database (New)
APP_DB_SERVER=clarion-postgres.cnqa0yi2ao9u.us-east-2.rds.amazonaws.com  # Same server if Option 1
APP_DB_USER=postgres
APP_DB_PASSWORD=your_password_here  # Can be same password
APP_DB_NAME=clearpath_app_db
APP_DB_PORT=5432
```

**Note**: If using Option 2 (separate RDS instance), update `APP_DB_SERVER` with the new RDS endpoint.

---

## Verification Steps

### Verify Database Creation

```sql
-- Connect to new database
\c clearpath_app_db

-- List all tables
\dt

-- Expected output:
--  Schema |          Name              | Type  | Owner
-- --------+----------------------------+-------+----------
--  public | users                      | table | postgres
--  public | conversations              | table | postgres
--  public | messages                   | table | postgres
--  public | user_email_preferences     | table | postgres
--  public | campaign_alerts            | table | postgres
--  public | notifications              | table | postgres

-- Check table counts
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

### Test Connection from Application

```bash
# From project root
python scripts/test_db_connection.py
```

---

## Data Migration

If you have existing data in `clarion_postgres` that needs to be moved:

### Migrate Existing Users

```sql
-- Connect to clarion_postgres
\c clarion_postgres

-- Export users to CSV
\copy (SELECT * FROM users) TO '/tmp/users_export.csv' WITH CSV HEADER;

-- Connect to clearpath_app_db
\c clearpath_app_db

-- Import users
\copy users FROM '/tmp/users_export.csv' WITH CSV HEADER;
```

### Migrate Conversations and Messages

```sql
-- Export from clarion_postgres
\c clarion_postgres
\copy (SELECT * FROM conversations) TO '/tmp/conversations_export.csv' WITH CSV HEADER;
\copy (SELECT * FROM messages) TO '/tmp/messages_export.csv' WITH CSV HEADER;

-- Import to clearpath_app_db
\c clearpath_app_db
\copy conversations FROM '/tmp/conversations_export.csv' WITH CSV HEADER;
\copy messages FROM '/tmp/messages_export.csv' WITH CSV HEADER;
```

### Automated Migration Script

Run the Python migration script (after databases are set up):

```bash
python scripts/migrate_app_data.py
```

---

## Connection Strings

### Python (SQLAlchemy)

```python
# Marketing data database
MARKETING_DB_URI = "postgresql://postgres:password@clarion-postgres.cnqa0yi2ao9u.us-east-2.rds.amazonaws.com:5432/clarion_postgres?sslmode=require"

# Application data database
APP_DB_URI = "postgresql://postgres:password@clarion-postgres.cnqa0yi2ao9u.us-east-2.rds.amazonaws.com:5432/clearpath_app_db?sslmode=require"
```

### psql Command Line

```bash
# Marketing database
psql "postgresql://postgres:password@clarion-postgres.cnqa0yi2ao9u.us-east-2.rds.amazonaws.com:5432/clarion_postgres?sslmode=require"

# Application database
psql "postgresql://postgres:password@clarion-postgres.cnqa0yi2ao9u.us-east-2.rds.amazonaws.com:5432/clearpath_app_db?sslmode=require"
```

---

## Cost Considerations

### Option 1: Single RDS Instance (Same Server)
- **Cost**: No additional cost
- **Pros**: Simple, cost-effective, same server management
- **Cons**: Both databases share resources, potential contention

### Option 2: Separate RDS Instances
- **Cost**: Additional ~$15-30/month for db.t3.micro instance
- **Pros**: Complete isolation, independent scaling, better production setup
- **Cons**: Higher cost, more configuration

**Recommendation**: Start with Option 1 (same server) for development and early production. Move to Option 2 when traffic increases.

---

## Security Best Practices

1. **Use strong passwords** for database users
2. **Enable SSL/TLS** connections (sslmode=require)
3. **Restrict security group** access to known IP addresses
4. **Use IAM authentication** for production (optional)
5. **Enable CloudWatch logs** for monitoring
6. **Enable automated backups** (enabled by default in RDS)
7. **Use secrets manager** for storing credentials (AWS Secrets Manager)

---

## Backup and Recovery

### Automated Backups (RDS)
- Enable automated backups in RDS console
- Retention period: 7-30 days
- Automated point-in-time recovery

### Manual Snapshots

```bash
# Via AWS CLI
aws rds create-db-snapshot \
    --db-instance-identifier clarion-postgres \
    --db-snapshot-identifier clearpath-app-backup-$(date +%Y%m%d)
```

### Database Dumps

```bash
# Backup clearpath_app_db
pg_dump -h clarion-postgres.cnqa0yi2ao9u.us-east-2.rds.amazonaws.com \
        -U postgres \
        -d clearpath_app_db \
        -F c \
        -f clearpath_app_db_backup_$(date +%Y%m%d).dump

# Restore
pg_restore -h clarion-postgres.cnqa0yi2ao9u.us-east-2.rds.amazonaws.com \
           -U postgres \
           -d clearpath_app_db \
           -c \
           clearpath_app_db_backup_20251103.dump
```

---

## Troubleshooting

### Connection Issues

```bash
# Test network connectivity
nc -zv clarion-postgres.cnqa0yi2ao9u.us-east-2.rds.amazonaws.com 5432

# Check security group rules
# Ensure port 5432 is open from your IP

# Verify credentials
psql -h clarion-postgres.cnqa0yi2ao9u.us-east-2.rds.amazonaws.com \
     -U postgres \
     -d postgres \
     -c "SELECT version();"
```

### Permission Issues

```sql
-- Grant all privileges on database
GRANT ALL PRIVILEGES ON DATABASE clearpath_app_db TO postgres;

-- Grant permissions on all tables
\c clearpath_app_db
GRANT ALL PRIVILEGES ON ALL TABLES IN SCHEMA public TO postgres;
GRANT ALL PRIVILEGES ON ALL SEQUENCES IN SCHEMA public TO postgres;
```

### Reset Sequences After Import

```sql
-- Reset sequence counters after data import
SELECT setval('users_id_seq', (SELECT MAX(id) FROM users));
SELECT setval('conversations_id_seq', (SELECT MAX(id) FROM conversations));
SELECT setval('messages_id_seq', (SELECT MAX(id) FROM messages));
SELECT setval('user_email_preferences_id_seq', (SELECT MAX(id) FROM user_email_preferences));
SELECT setval('campaign_alerts_id_seq', (SELECT MAX(id) FROM campaign_alerts));
SELECT setval('notifications_id_seq', (SELECT MAX(id) FROM notifications));
```

---

## Next Steps

After completing the database setup:

1. ✅ Create `clearpath_app_db` database in AWS RDS
2. ✅ Run migration script to create tables
3. ✅ Update `.env` file with connection details
4. ✅ Update application configuration files
5. ✅ Run data migration (if needed)
6. ✅ Test application connections
7. ✅ Update API routes to use correct database
8. ✅ Deploy and test

---

## Support

For issues with this setup:
- Check AWS RDS console for instance health
- Review CloudWatch logs for connection errors
- Verify security group and network configuration
- Contact AWS Support for RDS-specific issues
