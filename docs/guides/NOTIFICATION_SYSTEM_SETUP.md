# Notification System Setup Guide

This guide covers the complete notification system implementation including email management, campaign alerts, and in-app notifications with the bell icon.

## Features Implemented

### Backend Features
1. **Email Management API**
   - Add/remove email addresses for notifications
   - Email verification system
   - Individual notification preferences per email
   - Support for multiple email addresses per user

2. **Campaign Alert System**
   - Create alerts for campaign metrics (cost, conversions, CTR, ROAS, etc.)
   - Configurable thresholds and comparison operators
   - Email and/or in-app notification delivery
   - Active/inactive alert toggle

3. **In-App Notifications**
   - Real-time notification display
   - Read/unread status tracking
   - Notification history
   - Rich metadata support

4. **Email Service**
   - SMTP integration for sending emails
   - Beautiful HTML email templates
   - Campaign alert emails
   - Weekly digest emails
   - Email verification emails

5. **Celery Background Tasks**
   - Automated campaign alert checking (every 15 minutes)
   - Weekly digest email sending (Mondays at 9 AM)

### Frontend Features
1. **Notification Bell Icon**
   - Real-time notification count badge
   - Dropdown notification center
   - Mark as read functionality
   - Delete notifications
   - Auto-refresh every 30 seconds

2. **Enhanced Settings Page**
   - Email Management tab
   - Campaign Alerts tab
   - Email verification status
   - Per-email notification preferences

## Installation Steps

### 1. Database Migration

Run the SQL migration to create the new tables:

```bash
psql -h clarion-postgres.cnqa0yi2ao9u.us-east-2.rds.amazonaws.com \
     -U postgres \
     -d clarion_postgres \
     -f migrations/add_notification_tables.sql
```

Or using Python:

```python
from app.db.session import engine
from sqlalchemy import text

with engine.connect() as conn:
    with open('migrations/add_notification_tables.sql', 'r') as f:
        conn.execute(text(f.read()))
    conn.commit()
```

### 2. Configure SMTP Settings

Add these environment variables to your `.env` file:

```env
# SMTP Configuration
SMTP_HOST=smtp.gmail.com
SMTP_PORT=587
SMTP_USER=your-email@gmail.com
SMTP_PASSWORD=your-app-password
FROM_EMAIL=noreply@clearpath.com
FROM_NAME=ClearPath Analytics
```

**For Gmail:**
1. Go to Google Account Settings
2. Enable 2-Factor Authentication
3. Generate an App Password
4. Use the App Password as `SMTP_PASSWORD`

**For Other Providers:**
- **SendGrid**: Use API key as password, SMTP host: `smtp.sendgrid.net`
- **AWS SES**: Use SMTP credentials, host: `email-smtp.us-east-1.amazonaws.com`
- **Mailgun**: Use SMTP credentials, host: `smtp.mailgun.org`

### 3. Start Celery Workers

The system requires Celery workers to process background tasks:

```bash
# Start Celery worker
celery -A app.core.task_manager.celery_app worker --loglevel=info

# Start Celery Beat (for scheduled tasks)
celery -A app.core.task_manager.celery_app beat --loglevel=info
```

Or run both together:

```bash
celery -A app.core.task_manager.celery_app worker --beat --loglevel=info
```

### 4. Start Redis

Celery requires Redis as a message broker:

```bash
# macOS
brew services start redis

# Linux
sudo systemctl start redis

# Docker
docker run -d -p 6379:6379 redis:alpine
```

### 5. Restart Backend Server

```bash
cd /Users/bencastro/Documents/ClearPath/clearpath-ml-analytics
python -m uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

### 6. Restart Frontend

```bash
cd Front_End_UI/clearpath-ui
npm run dev
```

## API Endpoints

### Email Management
- `POST /notifications/emails` - Add new email address
- `GET /notifications/emails` - Get all user emails
- `PATCH /notifications/emails/{id}` - Update email preferences
- `DELETE /notifications/emails/{id}` - Remove email address
- `POST /notifications/emails/verify/{token}` - Verify email

### Campaign Alerts
- `POST /notifications/alerts` - Create campaign alert
- `GET /notifications/alerts` - Get all alerts
- `PATCH /notifications/alerts/{id}` - Update alert
- `DELETE /notifications/alerts/{id}` - Delete alert

### Notifications
- `GET /notifications/` - Get notifications
- `GET /notifications/stats` - Get notification statistics
- `PATCH /notifications/{id}/read` - Mark notification as read
- `POST /notifications/mark-all-read` - Mark all as read
- `DELETE /notifications/{id}` - Delete notification

## Usage Examples

### 1. Add Email Address (Frontend)

User navigates to Settings → Email Management and adds an email:
- Email is added to database
- Verification email is sent
- User clicks link in email to verify

### 2. Create Campaign Alert (Frontend)

User navigates to Settings → Campaign Alerts:
1. Click "New Alert"
2. Select metric (Cost, Conversions, ROAS, etc.)
3. Set threshold value
4. Choose notification method
5. Alert is created and monitored every 15 minutes

### 3. Receive Notifications

When a campaign alert triggers:
- **In-App**: Red badge appears on bell icon with count
- **Email**: User receives formatted email with alert details
- User can click bell icon to view notification details

### 4. Manage Notifications

From the notification bell dropdown:
- View all notifications
- Mark individual notifications as read
- Mark all notifications as read
- Delete notifications

## Database Schema

### user_email_preferences
```sql
- id (SERIAL PRIMARY KEY)
- user_id (INTEGER FK → users.id)
- email (VARCHAR 255)
- is_primary (BOOLEAN)
- is_verified (BOOLEAN)
- verification_token (VARCHAR 100)
- email_notifications_enabled (BOOLEAN)
- campaign_alerts_enabled (BOOLEAN)
- weekly_digest_enabled (BOOLEAN)
- created_at, updated_at (TIMESTAMP)
```

### campaign_alerts
```sql
- id (SERIAL PRIMARY KEY)
- user_id (INTEGER FK → users.id)
- campaign_id (BIGINT, nullable)
- campaign_name (VARCHAR)
- alert_type (VARCHAR 50) - cost, conversions, ctr, roas, etc.
- threshold_value (DOUBLE)
- comparison_operator (VARCHAR 10) - >, <, >=, <=, =
- is_active (BOOLEAN)
- notification_method (VARCHAR 20) - email, in_app, both
- created_at, updated_at (TIMESTAMP)
```

### notifications
```sql
- id (SERIAL PRIMARY KEY)
- user_id (INTEGER FK → users.id)
- title (VARCHAR 255)
- message (TEXT)
- notification_type (VARCHAR 50)
- severity (VARCHAR 20) - info, warning, critical
- is_read (BOOLEAN)
- related_campaign_id (BIGINT)
- related_alert_id (INTEGER FK → campaign_alerts.id)
- metadata (JSONB)
- created_at (TIMESTAMP)
- read_at (TIMESTAMP)
```

## Testing the System

### 1. Test Email Sending

```python
from app.services.email_service import email_service

# Test basic email
email_service.send_email(
    to_email="test@example.com",
    subject="Test Email",
    body_html="<h1>Test</h1><p>This is a test email</p>"
)
```

### 2. Test Campaign Alert

```bash
# Trigger alert check manually
curl -X POST http://localhost:8000/api/v1/notifications/test-alerts
```

### 3. Create Test Data

```python
from app.db.session import get_db
from app.models.sqlalchemy_models import UserEmailPreference, CampaignAlert, Notification

db = next(get_db())

# Add email preference
email_pref = UserEmailPreference(
    user_id=1,
    email="test@example.com",
    is_verified=True,
    campaign_alerts_enabled=True
)
db.add(email_pref)

# Create test alert
alert = CampaignAlert(
    user_id=1,
    alert_type="cost",
    threshold_value=1000.0,
    comparison_operator=">",
    notification_method="both"
)
db.add(alert)

# Create test notification
notification = Notification(
    user_id=1,
    title="Test Notification",
    message="This is a test notification",
    notification_type="system",
    severity="info"
)
db.add(notification)

db.commit()
```

## Troubleshooting

### Emails Not Sending

1. Check SMTP configuration in `.env`
2. Verify SMTP credentials
3. Check email service logs: `tail -f logs/email.log`
4. Test SMTP connection:
```python
import smtplib
server = smtplib.SMTP('smtp.gmail.com', 587)
server.starttls()
server.login('user', 'password')
```

### Celery Tasks Not Running

1. Ensure Redis is running: `redis-cli ping`
2. Check Celery worker status
3. View Celery logs
4. Verify `CELERY_BROKER_URL` in `.env`

### Notifications Not Appearing

1. Check browser console for API errors
2. Verify JWT token is valid
3. Check notification API endpoint: `GET /notifications/`
4. Ensure user is authenticated

### Database Connection Issues

1. Verify database credentials in `.env`
2. Check database connection:
```python
from app.db.session import engine
engine.connect()
```

## Architecture Overview

```
┌─────────────────────────────────────────────────────────────┐
│                         Frontend                             │
│  ┌──────────────────┐  ┌──────────────────┐                │
│  │ NotificationBell │  │  Settings Page   │                │
│  │   Component      │  │  - Email Mgmt    │                │
│  │                  │  │  - Alert Config  │                │
│  └────────┬─────────┘  └────────┬─────────┘                │
│           │                     │                            │
└───────────┼─────────────────────┼────────────────────────────┘
            │                     │
            │  notificationApi.ts │
            │                     │
┌───────────┼─────────────────────┼────────────────────────────┐
│           ▼                     ▼         Backend            │
│  ┌────────────────────────────────────────────────┐         │
│  │         FastAPI Routes (/notifications)        │         │
│  │  - Email Management    - Campaign Alerts       │         │
│  │  - Notification CRUD   - Stats                 │         │
│  └────────────────┬───────────────────────────────┘         │
│                   │                                          │
│  ┌────────────────▼───────────────────────────────┐         │
│  │           Email Service (SMTP)                 │         │
│  │  - Send emails    - Templates                  │         │
│  └────────────────────────────────────────────────┘         │
│                                                               │
│  ┌───────────────────────────────────────────────┐          │
│  │      Celery Tasks (Background Jobs)           │          │
│  │  - Check campaign alerts (every 15 min)       │          │
│  │  - Send weekly digests (Mondays 9 AM)         │          │
│  └────────────────┬──────────────────────────────┘          │
│                   │                                          │
└───────────────────┼──────────────────────────────────────────┘
                    │
┌───────────────────▼──────────────────────────────────────────┐
│                   PostgreSQL Database                         │
│  - user_email_preferences                                    │
│  - campaign_alerts                                           │
│  - notifications                                             │
└──────────────────────────────────────────────────────────────┘
```

## Security Considerations

1. **Email Verification**: All emails must be verified before receiving notifications
2. **User Isolation**: All endpoints filter by authenticated user_id
3. **JWT Authentication**: All API endpoints require valid JWT token
4. **Rate Limiting**: Consider adding rate limits to email sending
5. **SMTP Security**: Use TLS/SSL for SMTP connections
6. **Token Expiry**: Email verification tokens should expire after 24 hours

## Performance Tips

1. **Notification Polling**: Frontend polls every 30 seconds (adjustable)
2. **Alert Frequency**: Alerts check every 15 minutes (adjustable)
3. **Database Indexes**: All foreign keys and frequently queried columns are indexed
4. **Celery Concurrency**: Increase workers for high-volume systems
5. **Email Queue**: Consider using Celery for async email sending at scale

## Future Enhancements

- [ ] Push notifications (Web Push API)
- [ ] SMS notifications integration
- [ ] Notification preferences per alert type
- [ ] Alert snooze functionality
- [ ] Notification templates customization
- [ ] Batch notification processing
- [ ] Notification read receipts
- [ ] Priority-based notification routing

## Support

For issues or questions:
1. Check the logs: `tail -f logs/app.log`
2. Review API documentation: `http://localhost:8000/docs`
3. Check database: `psql -h <host> -U postgres -d clarion_postgres`

## File Structure

```
clearpath-ml-analytics/
├── app/
│   ├── models/
│   │   └── sqlalchemy_models.py         (Added 3 new models)
│   ├── routes/
│   │   └── notification_api.py          (New API endpoints)
│   ├── services/
│   │   └── email_service.py             (New email service)
│   ├── core/
│   │   ├── config.py                    (Added SMTP settings)
│   │   └── task_manager.py              (Added Celery tasks)
│   └── main.py                          (Registered notification routes)
├── Front_End_UI/clearpath-ui/src/
│   ├── components/
│   │   └── NotificationBell.tsx         (New bell icon component)
│   ├── pages/
│   │   ├── Settings.tsx                 (Enhanced with email/alerts)
│   │   └── Home.tsx                     (Added NotificationBell)
│   └── services/
│       └── notificationApi.ts           (New API service)
└── migrations/
    └── add_notification_tables.sql      (Database migration)
```
