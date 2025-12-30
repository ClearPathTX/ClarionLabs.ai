# Notification System - Deployment Checklist

## Prerequisites
- [ ] PostgreSQL database access (clarion-postgres)
- [ ] Redis installed
- [ ] SMTP credentials (Gmail or other email service)

## Step-by-Step Deployment

### 1. Run Database Migration

```bash
psql -h clarion-postgres.cnqa0yi2ao9u.us-east-2.rds.amazonaws.com \
     -U postgres \
     -d clarion_postgres \
     -f migrations/add_notification_tables.sql
```

**Expected Output**: Should see "Migration completed successfully! Notification system tables created."

---

### 2. Configure SMTP Settings

Edit your `.env` file and add:

```env
# Email/SMTP settings
SMTP_HOST=smtp.gmail.com
SMTP_PORT=587
SMTP_USER=your-email@gmail.com
SMTP_PASSWORD=your-app-password
FROM_EMAIL=noreply@clearpath.com
FROM_NAME=ClearPath Analytics
```

**For Gmail:**
1. Go to https://myaccount.google.com/security
2. Enable 2-Factor Authentication
3. Go to "App passwords"
4. Generate a new app password for "Mail"
5. Use that 16-character password as `SMTP_PASSWORD`

**Alternative SMTP Providers:**
- **SendGrid**: `smtp.sendgrid.net:587` (use API key as password)
- **AWS SES**: `email-smtp.us-east-1.amazonaws.com:587`
- **Mailgun**: `smtp.mailgun.org:587`

---

### 3. Start Redis

```bash
# macOS
brew services start redis

# Verify it's running
redis-cli ping
# Should return: PONG
```

---

### 4. Start Celery Worker

Open a new terminal window and run:

```bash
cd /Users/bencastro/Documents/ClearPath/clearpath-ml-analytics

celery -A app.core.task_manager.celery_app worker --beat --loglevel=info
```

**What this does:**
- Starts background worker for processing tasks
- Enables scheduled tasks (alerts check every 15 min, weekly digests)
- `--beat` flag enables the scheduler

**Keep this terminal open** - Celery needs to run continuously

---

### 5. Restart Backend Server

Open another terminal window:

```bash
cd /Users/bencastro/Documents/ClearPath/clearpath-ml-analytics

python -m uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

---

### 6. Restart Frontend

Open another terminal window:

```bash
cd /Users/bencastro/Documents/ClearPath/clearpath-ml-analytics/Front_End_UI/clearpath-ui

npm run dev
```

---

## Verification Steps

### Test 1: Check API is Running
```bash
curl http://localhost:8000/health
```

### Test 2: Check Notification Endpoints
```bash
# Login first to get token
curl -X POST http://localhost:8000/auth/login \
  -H "Content-Type: application/json" \
  -d '{"email":"your-email","password":"your-password"}'

# Use token to test notifications endpoint
curl http://localhost:8000/notifications/ \
  -H "Authorization: Bearer YOUR_TOKEN_HERE"
```

### Test 3: Check Bell Icon
1. Open browser to http://localhost:5173
2. Login to the app
3. Look for bell icon in top navigation
4. Bell should be clickable

### Test 4: Check Settings
1. Click profile button → Settings
2. Should see new tabs:
   - Email Management
   - Campaign Alerts
3. Try adding an email address

### Test 5: Check Celery is Working
Look at Celery terminal - should see:
```
[tasks]
  . ml_analytics.check_campaign_alerts
  . ml_analytics.example_ml_task
  . ml_analytics.send_weekly_digests
```

---

## Troubleshooting

### Issue: "Redis connection refused"
**Solution**: Make sure Redis is running
```bash
brew services start redis
redis-cli ping
```

### Issue: "No module named 'app'"
**Solution**: Make sure you're in the correct directory
```bash
cd /Users/bencastro/Documents/ClearPath/clearpath-ml-analytics
```

### Issue: "SMTP Authentication failed"
**Solution**:
- For Gmail, make sure you're using an App Password, not your regular password
- Verify SMTP credentials in `.env`
- Test SMTP connection:
```python
import smtplib
server = smtplib.SMTP('smtp.gmail.com', 587)
server.starttls()
server.login('YOUR_EMAIL', 'YOUR_APP_PASSWORD')
print("Success!")
```

### Issue: "Table already exists"
**Solution**: Migration was already run. Check if tables exist:
```bash
psql -h clarion-postgres.cnqa0yi2ao9u.us-east-2.rds.amazonaws.com \
     -U postgres \
     -d clarion_postgres \
     -c "\dt" | grep notification
```

### Issue: Bell icon not showing
**Solution**:
1. Check browser console for errors
2. Verify API is running on port 8000
3. Check if NotificationBell component is imported in Home.tsx

---

## Production Deployment Notes

### For Production, You'll Need:

1. **Process Manager** for Celery
   ```bash
   # Use systemd or supervisord to keep Celery running
   # Example supervisord config in: /etc/supervisor/conf.d/celery.conf
   ```

2. **Environment Variables**
   - Move all `.env` variables to environment/secrets manager
   - Use production SMTP service (SendGrid, AWS SES)

3. **Monitoring**
   - Set up Celery monitoring (Flower)
   ```bash
   pip install flower
   celery -A app.core.task_manager.celery_app flower
   ```

4. **Redis Production Setup**
   - Consider Redis cluster or AWS ElastiCache
   - Set password: `REDIS_URL=redis://:password@host:6379/0`

5. **Email Rate Limits**
   - Monitor email sending rates
   - Implement retry logic for failed emails

---

## Quick Reference Commands

```bash
# Check if Redis is running
redis-cli ping

# Check Celery tasks
celery -A app.core.task_manager.celery_app inspect active

# View Celery scheduled tasks
celery -A app.core.task_manager.celery_app inspect scheduled

# Restart Celery (if already running)
pkill -9 celery
celery -A app.core.task_manager.celery_app worker --beat --loglevel=info

# Check database tables
psql -h clarion-postgres.cnqa0yi2ao9u.us-east-2.rds.amazonaws.com \
     -U postgres -d clarion_postgres \
     -c "SELECT table_name FROM information_schema.tables WHERE table_schema='public' AND table_name LIKE '%notification%';"
```

---

## Files Modified/Created

### Backend
- ✅ `app/models/sqlalchemy_models.py` - Added 3 new models
- ✅ `app/services/email_service.py` - New file
- ✅ `app/routes/notification_api.py` - New file
- ✅ `app/core/config.py` - Added SMTP settings
- ✅ `app/core/task_manager.py` - Added Celery tasks
- ✅ `app/main.py` - Registered notification routes
- ✅ `migrations/add_notification_tables.sql` - New file

### Frontend
- ✅ `src/components/NotificationBell.tsx` - New file
- ✅ `src/services/notificationApi.ts` - New file
- ✅ `src/pages/Settings.tsx` - Enhanced with new tabs
- ✅ `src/pages/Home.tsx` - Added NotificationBell

---

## Timeline

Estimated deployment time: **15-30 minutes**

- Database migration: 2 min
- Configure SMTP: 5 min
- Start Redis: 1 min
- Start Celery: 2 min
- Restart servers: 5 min
- Testing: 10-15 min

---

## Support

If you encounter issues:
1. Check logs: `tail -f logs/app.log`
2. Review full documentation: `NOTIFICATION_SYSTEM_SETUP.md`
3. Test each component individually
4. Verify environment variables are loaded

---

## Status Tracking

- [ ] Database migrated
- [ ] SMTP configured
- [ ] Redis running
- [ ] Celery running
- [ ] Backend restarted
- [ ] Frontend restarted
- [ ] Bell icon visible
- [ ] Email management working
- [ ] Campaign alerts working
- [ ] Test email sent successfully

**Date Deployed**: _______________
**Deployed By**: _______________
**Notes**: _______________
