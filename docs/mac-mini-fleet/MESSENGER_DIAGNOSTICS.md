# SMS Inbox Messenger - Operational Status Diagnostic Guide

## Quick Status Check

To verify if your SMS inbox messenger is working and people are being contacted, use these diagnostic commands.

---

## 📊 Option 1: Run Full Diagnostic Script (Recommended)

```bash
# From your project root directory:
cd /Users/benjamincastro/Documents/GitHub/ClarionLabs.ai

# Run the diagnostic script
/tmp/run_messenger_diagnostics.sh
```

This will connect to your AWS RDS database and show:
- ✅ Total messages sent
- ✅ Success vs failure rates
- ✅ Device usage and performance
- ✅ Unread messages and conversations
- ✅ Recent activity
- ✅ Any queued/pending messages

---

## 📊 Option 2: Manual Database Queries

If the script doesn't work, run these queries manually:

### Step 1: Connect to your database
```bash
# Using environment from .env
export APP_DB_SERVER=clarion-postgres.cnqa0yi2ao9u.us-east-2.rds.amazonaws.com
export APP_DB_PORT=5432
export APP_DB_USER=postgres
export APP_DB_PASSWORD='$Shrugged552!'
export APP_DB_NAME=clearpath_app_db

# Connect to database
psql -h $APP_DB_SERVER -p $APP_DB_PORT -U $APP_DB_USER -d $APP_DB_NAME
```

### Step 2: Check if table exists
```sql
SELECT EXISTS (
  SELECT 1 FROM information_schema.tables
  WHERE table_name = 'lead_messages'
) as table_exists;
```

### Step 3: Get Overall Statistics
```sql
-- Total messages by status
SELECT
  status,
  COUNT(*) as count,
  ROUND(100.0 * COUNT(*) / SUM(COUNT(*)) OVER (), 1)::text || '%' as percentage
FROM lead_messages
GROUP BY status
ORDER BY count DESC;
```

**Expected Output:**
```
  status   | count | percentage
-----------+-------+------------
 sent      |  245  | 78.6%
 pending   |   12  | 3.8%
 failed    |   45  | 14.4%
 delivered |   12  | 3.2%
```

### Step 4: Check Sent vs Received
```sql
SELECT
  direction,
  COUNT(*) as count,
  COUNT(CASE WHEN status = 'failed' THEN 1 END) as failures,
  ROUND(100.0 * COUNT(CASE WHEN status = 'failed' THEN 1 END) / COUNT(*), 1) as failure_pct
FROM lead_messages
GROUP BY direction;
```

**What this shows:**
- `outbound` = Messages you sent to leads
- `inbound` = Replies received from leads
- `failures` = How many had delivery issues

### Step 5: Check Device Usage
```sql
-- Which Mac Mini devices sent the most messages?
SELECT
  COALESCE(mac_mini_device_id::text, 'Unknown') as device_id,
  COUNT(*) as messages_sent,
  COUNT(CASE WHEN status = 'failed' THEN 1 END) as failures,
  MAX(sent_at) as last_used
FROM lead_messages
WHERE direction = 'outbound'
GROUP BY mac_mini_device_id
ORDER BY messages_sent DESC;
```

**Expected Output:**
```
device_id | messages_sent | failures | last_used
-----------+---------------+----------+---------------------
1         |     89        |    3     | 2026-02-10 14:23:45
2         |     78        |    2     | 2026-02-10 14:15:22
3         |     65        |    5     | 2026-02-10 14:08:11
4         |     13        |    2     | 2026-02-10 13:45:00
```

### Step 6: Check for Active Conversations
```sql
-- Number of people being contacted
SELECT
  COUNT(DISTINCT lead_id) as unique_leads_contacted,
  COUNT(DISTINCT CASE WHEN direction = 'inbound' THEN lead_id END) as leads_who_replied
FROM lead_messages;
```

### Step 7: Check for Recent Activity
```sql
-- Last 10 messages
SELECT
  created_at,
  lead_id,
  direction,
  status,
  SUBSTRING(content, 1, 60) as preview
FROM lead_messages
ORDER BY created_at DESC
LIMIT 10;
```

### Step 8: Check for Failures
```sql
-- Failed messages in last 24 hours
SELECT
  created_at,
  to_phone,
  status,
  error_message
FROM lead_messages
WHERE status = 'failed'
AND created_at > NOW() - INTERVAL '24 hours'
ORDER BY created_at DESC;
```

### Step 9: Check Unread Messages
```sql
-- Unread inbound messages (customer replies)
SELECT
  COUNT(*) as unread_messages,
  COUNT(DISTINCT lead_id) as conversations_with_unread
FROM lead_messages
WHERE direction = 'inbound' AND is_read = FALSE;
```

### Step 10: Check for Stuck/Pending Messages
```sql
-- Messages stuck in "pending" state
SELECT
  COUNT(*) as pending_count,
  MIN(created_at) as oldest_pending,
  NOW() - MIN(created_at) as time_pending
FROM lead_messages
WHERE status = 'pending';
```

---

## 🔍 Option 3: Check AWS Deployment Status

### Check if application is running on EC2
```bash
# SSH into your AWS server
ssh ec2-user@your-ecs-host  # Legacy EC2 - production now on ECS Fargate (cluster: clearpath-prod)

# Check Docker containers
docker ps | grep -E 'messenger|api|celery'

# Check messenger API logs
docker logs -f clearpath-api-1 2>&1 | grep -i messenger

# Check Celery worker logs (Mac Mini polling)
docker logs -f clearpath-celery-1 2>&1 | grep -i 'mac_mini\|polling'
```

### Check Mac Mini Fleet Health
```bash
# From AWS server, test SSH connectivity to each Mac Mini
ssh -i /home/ec2-user/.ssh/mac_mini_fleet johnsmith@10.1.10.206 "echo 'Device 1: OK'"
ssh -i /home/ec2-user/.ssh/mac_mini_fleet jimsmith@10.1.10.10 "echo 'Device 2: OK'"
ssh -i /home/ec2-user/.ssh/mac_mini_fleet bobsmith@10.1.10.39 "echo 'Device 3: OK'"
```

---

## 🚨 Common Issues & Solutions

### ❌ No messages in database
**Problem:** `SELECT COUNT(*) FROM lead_messages;` returns 0

**Causes:**
1. Table might not exist (migrations not run)
2. Messages haven't been sent yet
3. Wrong database name

**Solution:**
```bash
# Run migrations
cd /Users/benjamincastro/Documents/GitHub/ClarionLabs.ai
alembic upgrade head

# Or recreate the app database
python create_app_database.py
```

### ❌ All messages showing as "failed"
**Problem:** status = 'failed' for all messages

**Causes:**
1. Mac Mini devices not reachable from AWS
2. SSH key path incorrect
3. Device IP addresses wrong
4. All devices offline

**Solution:**
1. Check `.env` Mac Mini configuration:
   ```bash
   grep MAC_MINI /Users/benjamincastro/Documents/GitHub/ClarionLabs.ai/.env
   ```

2. Verify SSH key exists:
   ```bash
   ls -la ~/.ssh/mac_mini_fleet
   ```

3. Test SSH from your local machine:
   ```bash
   ssh -i ~/.ssh/mac_mini_fleet johnsmith@10.1.10.206 "uptime"
   ```

### ❌ High failure rate
**Problem:** 30%+ of messages failing

**Causes:**
1. One or more devices offline
2. Phone number rate limiting (Apple blocking SMS)
3. Network connectivity issues
4. Device storage full

**Solution:**
```sql
-- Check which device is failing most
SELECT
  mac_mini_device_id,
  COUNT(*) as total,
  COUNT(CASE WHEN status = 'failed' THEN 1 END) as failures,
  ROUND(100.0 * COUNT(CASE WHEN status = 'failed' THEN 1 END) / COUNT(*), 1) as failure_pct
FROM lead_messages
GROUP BY mac_mini_device_id
ORDER BY failure_pct DESC;
```

### ❌ No inbound messages
**Problem:** All messages are outbound, no customer replies

**Causes:**
1. Polling service not running (Celery worker issue)
2. Mac Mini Messages database not being checked
3. Responses going to wrong number
4. Polling interval too long

**Solution:**
1. Check if Celery workers are running:
   ```bash
   ssh ec2-user@your-ecs-host  # Legacy EC2 - production now on ECS Fargate (cluster: clearpath-prod)
   docker ps | grep celery
   ```

2. Check polling task logs:
   ```bash
   docker logs clearpath-celery-1 2>&1 | grep -i "polling\|mac_mini"
   ```

---

## ✅ Healthy System Indicators

Your messenger system is working properly if:

✅ **Message Statistics:**
- Total messages > 0
- Sent + Delivered percentage ≥ 85%
- Failed percentage < 15%

✅ **Device Usage:**
- All 4 devices show usage (or 3 if Device 4 not deployed)
- Similar message counts per device (round-robin balanced)
- Recent last_used timestamps (within last hour)

✅ **Activity:**
- New messages appearing in last 24 hours
- Mix of outbound and inbound messages
- Some unread inbound messages (customer replies)

✅ **Conversations:**
- Multiple unique leads contacted
- Replies received from leads (unread > 0)
- No stuck pending messages

---

## 📈 Production Monitoring Checklist

Add these to your monitoring/alerting:

```sql
-- Alert if failure rate > 15%
SELECT
  COUNT(CASE WHEN status = 'failed' THEN 1 END)::float / COUNT(*) as failure_rate
FROM lead_messages
WHERE created_at > NOW() - INTERVAL '1 hour'
HAVING COUNT(CASE WHEN status = 'failed' THEN 1 END)::float / COUNT(*) > 0.15;

-- Alert if pending messages > 10 minutes old
SELECT COUNT(*) as stuck_pending
FROM lead_messages
WHERE status = 'pending'
AND created_at < NOW() - INTERVAL '10 minutes';

-- Alert if no messages in last hour
SELECT COUNT(*) as recent_messages
FROM lead_messages
WHERE created_at > NOW() - INTERVAL '1 hour'
HAVING COUNT(*) = 0;

-- Alert if device hasn't sent in 2 hours
SELECT mac_mini_device_id
FROM lead_messages
WHERE direction = 'outbound'
GROUP BY mac_mini_device_id
HAVING MAX(sent_at) < NOW() - INTERVAL '2 hours';
```

---

## 🔧 Advanced: Test Sending a Message

To verify the entire flow is working:

```bash
# 1. Get your auth token
TOKEN=$(curl -s https://www.clarionlabs.ai/auth/login \
  -H "Content-Type: application/json" \
  -d '{"username":"admin","password":"your-password"}' \
  | jq -r '.access_token')

# 2. Send a test message
curl -X POST https://www.clarionlabs.ai/api/messenger/send-direct \
  -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -d '{
    "phone_number": "+1234567890",
    "content": "Test message from messenger",
    "facility_name": "Test Facility"
  }'

# 3. Check database for the message
PGPASSWORD='$Shrugged552!' psql \
  -h clarion-postgres.cnqa0yi2ao9u.us-east-2.rds.amazonaws.com \
  -U postgres -d clearpath_app_db -c \
  "SELECT created_at, status, mac_mini_device_id, error_message
   FROM lead_messages
   ORDER BY created_at DESC LIMIT 1;"
```

---

## 📞 Next Steps

1. **Run the diagnostic script** to get current status
2. **Check the results** against healthy indicators above
3. **Address any issues** found using solutions above
4. **Set up monitoring** alerts in CloudWatch
5. **Document the baseline** for comparison

---

**Last Updated:** 2026-02-10
**System Status:** Production (with Mac Mini fleet for SMS/iMessage)
