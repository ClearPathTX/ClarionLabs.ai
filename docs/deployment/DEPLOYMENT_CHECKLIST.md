# AWS Deployment Checklist for ClearPath ML Analytics

> **NOTE:** Production now runs on **AWS ECS Fargate** (cluster: `clearpath-prod`).
> Cluster ARN: `arn:aws:ecs:us-east-2:101248947959:cluster/clearpath-prod`
> The EC2-specific SSH/Docker Compose steps below are for legacy reference.
> For ECS deployment, see [AWS_ECS_MIGRATION_PLAN.md](../aws-infrastructure/AWS_ECS_MIGRATION_PLAN.md).

## Complete Guide for New AI Analyst & Recommendations Features

## 🚨 CRITICAL FIRST STEP 🚨

### **BEFORE ANYTHING ELSE: BACKUP YOUR DATABASE!**

```bash
# THIS MUST BE DONE FIRST - NO EXCEPTIONS!
# Connect to your AWS instance
ssh -i your-key.pem ubuntu@your-server-ip  # Legacy EC2 - now on ECS Fargate

# Create timestamped backup IMMEDIATELY
pg_dump -h your-rds-endpoint -U postgres -d clearpath_app_db > backup_$(date +%Y%m%d_%H%M%S).sql

# VERIFY the backup file exists and has content
ls -lh backup_*.sql
# File should be several MB in size

# Test the backup is valid (optional but recommended)
head -n 100 backup_*.sql  # Should show SQL commands, not errors

# Copy backup to S3 for extra safety (recommended)
aws s3 cp backup_*.sql s3://your-backup-bucket/pre-deployment/
```

**⚠️ DO NOT PROCEED WITHOUT A VERIFIED BACKUP! ⚠️**

The database migrations in this deployment add new columns and tables. Without a backup, you cannot recover if something goes wrong.

### Verify Your Backup:
```bash
# Run the verification script (created for this deployment)
./verify_backup.sh backup_*.sql

# Script will check:
# ✓ File size is reasonable
# ✓ PostgreSQL format is valid
# ✓ Critical tables are present
# ✓ Data INSERT statements exist
# ✓ Backup completed successfully
```

---

## 🔴 EMERGENCY ROLLBACK PROCEDURE

If ANYTHING goes wrong during deployment, execute these steps immediately:

### Quick Rollback (Under 2 minutes):
```bash
# 1. STOP - Don't panic, follow these steps in order

# 2. Revert code (30 seconds)
cd /path/to/clearpath-ml-analytics
git log --oneline -5  # Find the last working commit
git reset --hard [PREVIOUS_COMMIT_HASH]  # Replace with actual hash

# 3. Rollback database migrations (30 seconds)
source venv/bin/activate
alembic downgrade -2  # Rolls back the 2 new migrations

# 4. Restart services (30 seconds)
docker-compose restart  # OR: sudo systemctl restart clearpath-backend

# 5. Verify system is working (30 seconds)
curl http://localhost:8000/health  # Should return {"status": "healthy"}
```

### Full Database Restore (if migrations corrupted data):
```bash
# Only if rollback above doesn't work
psql -h your-rds-endpoint -U postgres -d clearpath_app_db < backup_YYYYMMDD_HHMMSS.sql
```

### Who to Call:
- **Database Issues:** DBA Team - [phone]
- **AWS Access Issues:** DevOps Lead - [phone]
- **Application Errors:** Backend Lead - [phone]

---

## Pre-Flight Safety Check

Before starting deployment, ensure you have:

### Required Access:
- [ ] SSH access to AWS EC2 instance
- [ ] Database credentials (username/password)
- [ ] AWS S3 access (for backup storage)
- [ ] Git repository push access
- [ ] Production environment variables file

### Required Information:
- [ ] RDS endpoint URL
- [ ] EC2 instance IP address
- [ ] Domain name for the application
- [ ] JWT secret key value
- [ ] OpenAI API key

### Timing Considerations:
- [ ] **Schedule deployment during low-traffic period**
- [ ] **Allocate 60-90 minutes for complete deployment**
- [ ] **Have team member on standby for support**
- [ ] **Notify users of potential brief downtime**

### Emergency Contacts Ready:
- [ ] Database administrator contact
- [ ] AWS support case number
- [ ] Team lead phone number

---

## 🚨 TWILIO WEBHOOK URL WARNING 🚨

**The local `.env` file uses ngrok URLs for local development. The deployment script copies this file to production, which will BREAK the Power Dialer!**

### Before Deploying:

The local `.env` has:
```
TWILIO_WEBHOOK_BASE_URL=https://millard-interpectoral-carlena.ngrok-free.dev
WEBSOCKET_HOST=wss://millard-interpectoral-carlena.ngrok-free.dev
```

**Production MUST use:**
```
TWILIO_WEBHOOK_BASE_URL=https://www.clarionlabs.ai
WEBSOCKET_HOST=wss://www.clarionlabs.ai
```

### Fix Options:

**Option A: Before deploying** - Comment out ngrok URLs in local `.env`:
```bash
# In your local .env file, comment out:
# TWILIO_WEBHOOK_BASE_URL=https://millard-interpectoral-carlena.ngrok-free.dev
# WEBSOCKET_HOST=wss://millard-interpectoral-carlena.ngrok-free.dev

# And uncomment production URLs:
TWILIO_WEBHOOK_BASE_URL=https://www.clarionlabs.ai
WEBSOCKET_HOST=wss://www.clarionlabs.ai
```

**Option B: After deploying** - Update ECS task environment and redeploy:
```bash
# Legacy EC2 SSH (now on ECS Fargate):
# ssh -i ~/Documents/clearpath-prod-key.pem ubuntu@<legacy-ec2-ip>

# For ECS: Update environment variables in AWS Secrets Manager or task definition,
# then force new deployment:
aws ecs update-service --cluster clearpath-prod --service clearpath-backend --force-new-deployment

# Ensure these values are set in the task definition:
# TWILIO_WEBHOOK_BASE_URL=https://www.clarionlabs.ai
# WEBSOCKET_HOST=wss://www.clarionlabs.ai
cd /opt/clearpath-ml-analytics
docker compose -f docker-compose.prod.yml restart backend
```

### Verify Webhook URLs:
```bash
# Check what the container is using
docker exec clearpath-backend env | grep -E 'TWILIO_WEBHOOK|WEBSOCKET'

# Should show:
# TWILIO_WEBHOOK_BASE_URL=https://www.clarionlabs.ai
# WEBSOCKET_HOST=wss://www.clarionlabs.ai
```

**⚠️ If webhooks point to ngrok, calls will connect but the user will hear "Application Error" and calls won't show in the UI!**

---

### Quick Overview
This checklist covers deployment of major new features including:
- Enhanced AI Analyst with automatic recommendation parsing
- Manual action tracking system
- ML-powered call analysis
- Outcome measurement and success tracking
- 4 new UI components
- 2 new API endpoints
- 2 database migrations

---

## Pre-Deployment Checklist

### 1. Local Preparation
- [ ] **Commit all changes to Git:**
  ```bash
  git status
  git add .
  git commit -m "Deploy AI Analyst enhancements with recommendation tracking and manual actions"
  git push origin main
  ```

### 2. Files to Verify Are Committed
#### Frontend (Modified):
- [ ] Front_End_UI/clearpath-ui/src/pages/Analyst.tsx
- [ ] Front_End_UI/clearpath-ui/src/pages/Recommendations.tsx
- [ ] Front_End_UI/clearpath-ui/src/components/RecommendationCard.tsx

#### Frontend (New):
- [ ] Front_End_UI/clearpath-ui/src/components/ChatRecommendationCard.tsx
- [ ] Front_End_UI/clearpath-ui/src/components/ManualActionCard.tsx
- [ ] Front_End_UI/clearpath-ui/src/components/AddManualActionModal.tsx
- [ ] Front_End_UI/clearpath-ui/src/components/RecommendationActions.tsx

#### Backend (Modified):
- [ ] app/routes/recommendation_feedback_api.py
- [ ] app/routes/call_analysis_api.py
- [ ] app/models/recommendation_feedback.py
- [ ] app/models/sqlalchemy_models.py
- [ ] app/llm/query_parser.py
- [ ] app/llm/insights_generator.py

#### Backend (New):
- [ ] app/routes/manual_actions_api.py
- [ ] app/models/manual_action.py
- [ ] app/llm/recommendation_enhancer.py
- [ ] app/llm/mock_data_provider.py
- [ ] app/workers/ml_training_tasks.py

#### Database Migrations:
- [ ] alembic/versions/003_add_user_decision_fields.py
- [ ] alembic/versions/004_add_manual_actions.py

#### ML Models:
- [ ] models/call_prediction/classifier.pkl
- [ ] models/call_prediction/regressor.pkl

---

## Deployment Steps

### Step 1: Connect to AWS
```bash
ssh -i your-key.pem ubuntu@your-server-ip  # Legacy EC2 - now on ECS Fargate
cd /path/to/clearpath-ml-analytics
```

### Step 2: Backup Database (CRITICAL!)
```bash
# Create timestamped backup
pg_dump -h your-rds-endpoint -U postgres -d clearpath_app_db > backup_$(date +%Y%m%d_%H%M%S).sql

# Verify backup was created
ls -lh backup_*.sql
```

### Step 3: Pull Latest Code
```bash
# Stash any local changes
git stash

# Pull latest changes
git pull origin main

# Verify critical files are present
ls -la app/routes/manual_actions_api.py
ls -la Front_End_UI/clearpath-ui/src/components/ManualActionCard.tsx
```

### Step 4: Run Database Migrations
```bash
# Activate virtual environment
source venv/bin/activate

# Check current migration
alembic current

# Run new migrations
alembic upgrade 003_add_user_decision_fields
alembic upgrade 004_add_manual_actions

# Verify migrations completed
alembic current
# Should show: 004_add_manual_actions (head)

# Test database connection
python -c "from app.models.manual_action import ManualAction; print('✓ Manual actions table accessible')"
```

### Step 5: Update Dependencies
```bash
# Update Python packages
pip install -r requirements.txt

# Verify ML packages
pip list | grep -E "scikit-learn|pandas|numpy"
```

### Step 6: Update Nginx Configuration
```bash
# Edit nginx config
sudo nano /etc/nginx/sites-available/clearpath

# Add these location blocks BEFORE the catch-all "/":
```
```nginx
    # Call Analysis API
    location /call-analysis {
        proxy_pass http://backend;
        proxy_http_version 1.1;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_buffering off;
        proxy_read_timeout 300s;
    }

    # Manual Actions API
    location /manual-actions {
        proxy_pass http://backend;
        proxy_http_version 1.1;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_buffering off;
    }

    # Recommendation Feedback API
    location /recommendations {
        proxy_pass http://backend;
        proxy_http_version 1.1;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_buffering off;
    }
```
```bash
# Test and reload nginx
sudo nginx -t
sudo systemctl reload nginx
```

### Step 7: Build Frontend
```bash
cd Front_End_UI/clearpath-ui

# Install dependencies
npm install

# Build production version
npm run build

# Verify build succeeded
ls -la dist/
```

### Step 8: Deploy ML Models
```bash
# Verify models exist
ls -la models/call_prediction/

# Set permissions
chmod 644 models/call_prediction/*.pkl

# Test model loading
python -c "import pickle; pickle.load(open('models/call_prediction/classifier.pkl', 'rb')); print('✓ Models load successfully')"
```

### Step 9: Restart Services

#### Option A: Docker Compose
```bash
docker-compose down
docker-compose up -d --build
docker-compose logs -f backend  # Check for errors
```

#### Option B: Systemd
```bash
sudo systemctl restart clearpath-backend
sudo systemctl restart clearpath-frontend
sudo systemctl status clearpath-backend
```

#### Option C: PM2
```bash
pm2 restart clearpath-backend
pm2 status
pm2 logs clearpath-backend --lines 50
```

---

## Post-Deployment Verification

### Step 10: API Health Checks
```bash
# Test base health
curl http://localhost:8000/health

# Test new endpoints (replace TOKEN with actual token)
curl -H "Authorization: Bearer TOKEN" http://localhost:8000/manual-actions/
curl -H "Authorization: Bearer TOKEN" http://localhost:8000/call-analysis/analyze
curl -H "Authorization: Bearer TOKEN" http://localhost:8000/recommendations/feedback
```

### Step 11: Frontend Functionality Tests
1. **Navigate to your domain**
2. **Test AI Analyst Page:**
   - [ ] Chat interface loads
   - [ ] Can send messages
   - [ ] Recommendations are parsed from AI responses
   - [ ] Chat history shows in sidebar
   - [ ] File attachments work

3. **Test Recommendations Page:**
   - [ ] Toggle between AI Recommendations and Manual Actions
   - [ ] Can create manual action
   - [ ] Implement/Reject buttons work
   - [ ] Filtering and sorting work
   - [ ] Status changes from Pending → Measuring → Completed

### Step 12: Database Verification
```bash
# Connect to database
psql -h your-rds-endpoint -U postgres -d clearpath_app_db

# Check new columns exist
\d recommendation_feedback
# Should see: user_decision, baseline_metrics_captured, outcome_* columns

\d manual_actions
# Should see the new manual_actions table

\q
```

---

## Monitoring & Logs

### Check Logs for Errors
```bash
# Backend logs
tail -f /var/log/clearpath-backend.log | grep ERROR

# Docker logs (if using Docker)
docker-compose logs -f backend | grep ERROR

# Nginx error logs
tail -f /var/log/nginx/error.log
```

### Set Up Basic Monitoring
```bash
# Create monitoring script
cat > /tmp/health_check.sh << 'EOF'
#!/bin/bash
response=$(curl -s -o /dev/null -w "%{http_code}" http://localhost:8000/health)
if [ $response -ne 200 ]; then
    echo "$(date): Backend health check failed with status $response"
    # Add alerting here (email, Slack, etc.)
fi
EOF

chmod +x /tmp/health_check.sh

# Add to crontab (runs every 5 minutes)
(crontab -l ; echo "*/5 * * * * /tmp/health_check.sh >> /tmp/health_check.log 2>&1") | crontab -
```

---

## Rollback Procedure (If Needed)

### Quick Rollback:
```bash
# 1. Revert code
git log --oneline -5
git reset --hard PREVIOUS_COMMIT_HASH

# 2. Rollback database
alembic downgrade -2

# 3. Rebuild frontend
cd Front_End_UI/clearpath-ui
npm run build

# 4. Restart services
docker-compose restart  # or systemctl restart

# 5. Verify rollback
curl http://localhost:8000/health
```

---

## Troubleshooting Guide

### Issue: Migrations Fail
```bash
# Check current state
alembic history
alembic current

# Try step-by-step migration
alembic upgrade +1

# If stuck, check database manually
psql -h your-rds-endpoint -U postgres -d clearpath_app_db
\d alembic_version
```

### Issue: Frontend Build Fails
```bash
# Clear cache and retry
rm -rf node_modules package-lock.json
npm cache clean --force
npm install
npm run build
```

### Issue: New API Endpoints Return 404
```bash
# Verify nginx config
grep -A 5 "manual-actions" /etc/nginx/sites-available/clearpath

# Test backend directly
curl http://localhost:8000/manual-actions/

# Check backend is running
ps aux | grep uvicorn
```

### Issue: ML Models Not Loading
```bash
# Check file permissions
ls -la models/call_prediction/

# Test Python can load models
python -c "import sys; sys.path.append('.'); from app.routes.call_analysis_api import load_models; load_models()"
```

---

## Success Criteria

### All checks should pass:
- [ ] ✅ No errors in backend logs for 15 minutes
- [ ] ✅ All API endpoints return 200/201 status codes
- [ ] ✅ Frontend loads without console errors
- [ ] ✅ Can create and view recommendations
- [ ] ✅ Can create and track manual actions
- [ ] ✅ Database queries complete in < 1 second
- [ ] ✅ Memory usage stable (not increasing)
- [ ] ✅ Users can log in and use all features

---

## Important Notes

### Security Considerations:
- Ensure JWT_SECRET is set in environment variables
- Verify CORS settings for production domain
- Check file upload limits are configured
- API rate limiting should be enabled

### Performance Tips:
- Enable query caching for frequently accessed data
- Create database indexes on foreign keys
- Monitor slow queries in PostgreSQL logs
- Consider CDN for static assets

### Backup Strategy:
- Daily automated database backups
- Keep last 7 days of backups
- Test restore procedure monthly
- Document recovery time objective (RTO)

---

## Support Contacts

- **DevOps Lead:** [Your contact]
- **Database Admin:** [Your contact]
- **On-Call Engineer:** [Your contact]
- **AWS Support:** [Case URL]

---

## Post-Deployment Tasks

### Within 24 Hours:
- [ ] Monitor error rates
- [ ] Check performance metrics
- [ ] Verify backup completed
- [ ] Review user feedback

### Within 1 Week:
- [ ] Train ML models with new data
- [ ] Optimize slow queries
- [ ] Update documentation
- [ ] Schedule team retrospective

---

*Last Updated: February 12, 2026*
*Version: 2.1 (Updated for ECS Fargate migration)*
*Platform: AWS ECS Fargate (cluster: clearpath-prod)*