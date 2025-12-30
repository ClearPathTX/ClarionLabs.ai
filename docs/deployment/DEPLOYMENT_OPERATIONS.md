# Deployment Operations Manual

**Status**: Production Ready
**Date**: December 8, 2025
**Duration**: 60-90 minutes
**Complexity**: Advanced

---

## 📋 Table of Contents

1. [Pre-Deployment Checklist](#pre-deployment-checklist)
2. [Full Deployment Process](#full-deployment-process)
3. [Step-by-Step Instructions](#step-by-step-instructions)
4. [Monitoring and Verification](#monitoring-and-verification)
5. [Post-Deployment Validation](#post-deployment-validation)
6. [Troubleshooting](#troubleshooting)
7. [Rollback Procedures](#rollback-procedures)
8. [Ongoing Operations](#ongoing-operations)

---

## Pre-Deployment Checklist

### Infrastructure Requirements

- [ ] PostgreSQL database available (local or remote)
- [ ] Redis cache available (local or Docker)
- [ ] Docker installed (`docker --version`)
- [ ] Docker Compose installed (`docker-compose --version`)
- [ ] Python 3.8+ installed (`python3 --version`)
- [ ] At least 4GB RAM available
- [ ] At least 10GB disk space available

### Configuration Requirements

- [ ] `.env` file created with:
  - `DATABASE_URL` - PostgreSQL connection string
  - `API_KEY` - Secret API key for authentication
  - `ANTHROPIC_API_KEY` - Claude API key
- [ ] Git repository cloned
- [ ] All code committed (no uncommitted changes)
- [ ] Network connectivity to external APIs

### Team Requirements

- [ ] DevOps team notified
- [ ] Support team aware
- [ ] Rollback plan documented
- [ ] Emergency contact identified

---

## Full Deployment Process

### Overview Timeline

```
0-5 min:     Environment verification
5-10 min:    Docker setup
10-15 min:   Service startup
15-20 min:   Database migrations
20-35 min:   Historical analysis
35-40 min:   API verification
40-45 min:   Celery setup
45-60 min:   Monitoring & final checks
60-90 min:   Total deployment time
```

### High-Level Flow

```
┌─────────────────────────────────────────┐
│ 1. Verify Environment                   │
└──────────────┬──────────────────────────┘
               ↓
┌─────────────────────────────────────────┐
│ 2. Build & Start Services               │
│    - PostgreSQL                         │
│    - Redis                              │
│    - Backend                            │
└──────────────┬──────────────────────────┘
               ↓
┌─────────────────────────────────────────┐
│ 3. Apply Database Migrations            │
│    - Alembic upgrade head               │
└──────────────┬──────────────────────────┘
               ↓
┌─────────────────────────────────────────┐
│ 4. Run Historical Analysis (ONE-TIME)   │
│    - Analyzes 1.4M+ records             │
│    - Creates baseline recommendations   │
└──────────────┬──────────────────────────┘
               ↓
┌─────────────────────────────────────────┐
│ 5. Verify API Endpoints                 │
│    - Test 7 REST endpoints              │
│    - Verify authentication              │
└──────────────┬──────────────────────────┘
               ↓
┌─────────────────────────────────────────┐
│ 6. Enable Celery Automation             │
│    - Start worker                       │
│    - Start scheduler (beat)             │
└──────────────┬──────────────────────────┘
               ↓
┌─────────────────────────────────────────┐
│ 7. Configure Monitoring                 │
│    - Set up logs                        │
│    - Enable alerts                      │
└──────────────┬──────────────────────────┘
               ↓
┌─────────────────────────────────────────┐
│ 8. Final Verification                   │
│    - Health checks                      │
│    - Database validation                │
│    - Go-live approval                   │
└─────────────────────────────────────────┘
```

---

## Step-by-Step Instructions

### Option A: Automated Deployment (Recommended)

The easiest way to deploy everything at once:

```bash
# Make script executable
chmod +x FULL_DEPLOYMENT.sh

# Run the deployment
./FULL_DEPLOYMENT.sh
```

This script automates all steps. If it fails, see "Troubleshooting" below.

### Option B: Manual Step-by-Step Deployment

Follow these steps if you need more control:

#### Step 1: Environment Verification (5 minutes)

```bash
# Verify required tools
docker --version
docker-compose --version
python3 --version

# Check .env file
if [ ! -f .env ]; then
    echo "Create .env file with:"
    echo "DATABASE_URL=..."
    echo "API_KEY=..."
    echo "ANTHROPIC_API_KEY=..."
    exit 1
fi

# Load environment
source .env

# Verify variables
echo "✅ DATABASE_URL: $DATABASE_URL"
echo "✅ API_KEY: ${API_KEY:0:10}..."
echo "✅ ANTHROPIC_API_KEY: ${ANTHROPIC_API_KEY:0:10}..."
```

#### Step 2: Clean Up Previous Deployment (2 minutes)

```bash
# Stop any running containers
docker-compose down --remove-orphans

# Remove orphaned volumes (optional)
docker volume prune -f
```

#### Step 3: Build Docker Images (5 minutes)

```bash
# Build without cache for clean build
docker-compose build --no-cache backend

# Expected output: "Successfully built..." and "Successfully tagged..."
```

#### Step 4: Start Services (5 minutes)

```bash
# Start PostgreSQL
docker-compose up -d postgres
sleep 5

# Start Redis
docker-compose up -d redis
sleep 3

# Start Backend
docker-compose up -d backend
sleep 10

# Verify all running
docker-compose ps
```

Expected output:
```
NAME                COMMAND                  STATE           PORTS
clearpath-backend   "python -m uvicorn..."   Up (healthy)    0.0.0.0:8000->8000/tcp
clearpath-postgres  "docker-entrypoint.s..."  Up              0.0.0.0:5432->5432/tcp
clearpath-redis     "redis-server..."        Up              0.0.0.0:6379->6379/tcp
```

#### Step 5: Apply Database Migrations (3 minutes)

```bash
# Run Alembic migrations
docker-compose exec -T backend alembic upgrade head

# Expected output: "Upgrading to [migration_id]... DONE"
```

#### Step 6: Run Historical Analysis (15 minutes) ⚠️ ONE-TIME ONLY

```bash
# Run from project root directory
python3 scripts/run_historical_analysis.py

# Expected output:
# ✅ Analyzing SearchTermPerformance (156 days)
# ✅ Found 69,319 unique search terms
# ✅ Generating recommendations...
# ✅ Created XXX keyword opportunities
# ✅ Created XXX negative keywords
# ✅ Historical baseline established!
```

**⚠️ CRITICAL**: Run this EXACTLY ONCE. Running it multiple times creates duplicate recommendations.

#### Step 7: Verify API Endpoints (5 minutes)

```bash
# Test keyword opportunities endpoint
curl -X GET "http://localhost:8000/search-terms/keyword-opportunities?limit=1" \
  -H "X-API-Key: $API_KEY" \
  -H "Content-Type: application/json"

# Should return: 200 OK with JSON response

# Test negative keywords endpoint
curl -X GET "http://localhost:8000/search-terms/negative-keywords?limit=1" \
  -H "X-API-Key: $API_KEY"

# Test statistics endpoint
curl -X GET "http://localhost:8000/search-terms/statistics" \
  -H "X-API-Key: $API_KEY"

# All should return HTTP 200 with valid JSON
```

#### Step 8: Enable Celery Automation (5 minutes)

```bash
# Start Celery worker
docker-compose up -d celery

# Start Celery Beat (scheduler)
docker-compose up -d celery-beat

# Verify tasks are scheduled
docker-compose exec -T celery celery -A app.workers.celery_app inspect scheduled

# Expected: 4 scheduled tasks listed
```

#### Step 9: Configure Monitoring (10 minutes)

```bash
# View backend logs
docker-compose logs -f backend

# View Celery logs
docker-compose logs -f celery

# Set up log rotation (add to your logging config)
# See monitoring section below
```

---

## Monitoring and Verification

### Real-Time Monitoring

#### Backend Logs

```bash
# Stream backend logs
docker-compose logs -f backend

# View last 50 lines
docker-compose logs --tail=50 backend

# Search for errors
docker-compose logs backend | grep ERROR
```

#### Celery Task Monitoring

```bash
# View active tasks
docker-compose exec -T celery celery -A app.workers.celery_app inspect active

# View task statistics
docker-compose exec -T celery celery -A app.workers.celery_app inspect stats

# View registered tasks
docker-compose exec -T celery celery -A app.workers.celery_app inspect registered
```

#### Database Monitoring

```bash
# Connect to database
docker-compose exec postgres psql -U postgres -d clearpath_app_db

# Check table sizes
SELECT schemaname, tablename, pg_size_pretty(pg_total_relation_size(schemaname||'.'||tablename))
FROM pg_tables
ORDER BY pg_total_relation_size(schemaname||'.'||tablename) DESC;

# Count recommendations
SELECT COUNT(*) FROM search_term_keyword_recommendations;
SELECT COUNT(*) FROM search_term_negative_recommendations;
```

### Health Checks

```bash
# API Health
curl http://localhost:8000/docs
# Should return 200 and Swagger UI

# Database Connection
docker-compose exec -T backend python -c "
from app.db.session import get_marketing_db
print('✅ Database connection OK')
"

# Redis Connection
docker-compose exec -T backend python -c "
import redis
r = redis.Redis(host='redis', port=6379)
r.ping()
print('✅ Redis connection OK')
"
```

---

## Post-Deployment Validation

### Validation Checklist

- [ ] All containers running (`docker-compose ps` shows all green)
- [ ] Backend accessible at `http://localhost:8000`
- [ ] API documentation at `http://localhost:8000/docs`
- [ ] At least 1 keyword recommendation in database
- [ ] At least 1 negative keyword in database
- [ ] Celery tasks scheduled (4 total)
- [ ] No errors in logs (`docker-compose logs | grep ERROR`)
- [ ] API authentication working (test with API key)

### Functional Testing

```bash
# 1. List keyword opportunities
curl -X GET "http://localhost:8000/search-terms/keyword-opportunities?limit=5" \
  -H "X-API-Key: $API_KEY" | jq '.recommendations[0]'

# Should show: search_term, opportunity_score, confidence, etc.

# 2. Get statistics
curl -X GET "http://localhost:8000/search-terms/statistics" \
  -H "X-API-Key: $API_KEY" | jq '.'

# Should show: total_pending, total_implemented, etc.

# 3. Test natural language query
curl -X POST "http://localhost:8000/api/insights/search-terms" \
  -H "X-API-Key: $API_KEY" \
  -H "Content-Type: application/json" \
  -d '{"user_message": "What keywords should I add?"}'

# Should return AI-generated insights
```

---

## Troubleshooting

### Common Issues and Solutions

#### Issue: Historical analysis fails

**Symptoms**: "Error: Database connection refused"

**Solution**:
```bash
# 1. Check PostgreSQL is running
docker-compose ps postgres

# 2. Verify connection string
echo $DATABASE_URL

# 3. Test connection
docker-compose exec -T postgres psql -U postgres -c "SELECT 1"

# 4. Retry historical analysis
python3 scripts/run_historical_analysis.py --force
```

#### Issue: API returns 401 Unauthorized

**Symptoms**: "curl: (401) Unauthorized"

**Solution**:
```bash
# 1. Verify API key in .env
echo $API_KEY

# 2. Verify header format
curl -X GET "http://localhost:8000/search-terms/statistics" \
  -H "X-API-Key: your_actual_api_key"

# 3. Check backend logs
docker-compose logs backend | grep "401\|unauthorized"
```

#### Issue: Celery tasks not executing

**Symptoms**: "Celery worker shows no tasks"

**Solution**:
```bash
# 1. Check if services are running
docker-compose ps celery celery-beat

# 2. Restart Celery
docker-compose restart celery celery-beat
sleep 5

# 3. Verify tasks are registered
docker-compose exec -T celery celery -A app.workers.celery_app inspect registered

# 4. Check Celery logs
docker-compose logs celery
```

#### Issue: Database migration fails

**Symptoms**: "Alembic migration error"

**Solution**:
```bash
# 1. Check current version
docker-compose exec -T backend alembic current

# 2. Try upgrade with verbose output
docker-compose exec -T backend alembic upgrade head --sql

# 3. If stuck, downgrade and retry
docker-compose exec -T backend alembic downgrade -1
docker-compose exec -T backend alembic upgrade head
```

#### Issue: Backend won't start

**Symptoms**: "Container exited with code 1"

**Solution**:
```bash
# 1. Check logs
docker-compose logs backend --tail=50

# 2. Look for specific errors
docker-compose logs backend | grep -A 5 "Error\|Exception\|Traceback"

# 3. Rebuild without cache
docker-compose build --no-cache backend
docker-compose up -d backend

# 4. Verify dependencies
docker-compose exec backend pip list | grep -E "fastapi|sqlalchemy|celery"
```

---

## Rollback Procedures

### Quick Rollback (5 minutes)

```bash
# Stop all services
docker-compose down

# Revert database to previous state (if backup exists)
# [Your backup restore procedure]

# Restart services
docker-compose up -d
```

### Full Rollback (15 minutes)

```bash
# 1. Stop all services
docker-compose down --volumes

# 2. Remove Docker images
docker-compose rm -f

# 3. Restore from backup
# [Your complete backup restore]

# 4. Restart with previous version
git checkout previous-tag
docker-compose up -d
```

### Verify Rollback

```bash
# Check all services stopped
docker-compose ps

# Verify database restored
docker-compose exec postgres psql -U postgres -d clearpath_app_db -c "SELECT COUNT(*) FROM search_term_keyword_recommendations;"
```

---

## Ongoing Operations

### Daily Tasks

```bash
# Monitor logs for errors
docker-compose logs --since 24h | grep ERROR

# Check database size
docker system df

# Verify Celery is running
docker-compose ps celery celery-beat
```

### Weekly Tasks

```bash
# Check recommendation quality
SELECT AVG(confidence) as avg_confidence, COUNT(*) as total
FROM search_term_keyword_recommendations
WHERE created_at >= NOW() - INTERVAL '7 days';

# Review task execution
docker-compose logs --since 7d celery | grep "RECEIVED\|SUCCESS\|FAILURE"

# Check system performance
docker stats
```

### Monthly Tasks

```bash
# Clean up old logs
docker-compose logs --tail=0 > /dev/null

# Backup database
docker-compose exec postgres pg_dump -U postgres clearpath_app_db > backup_$(date +%Y%m%d).sql

# Review confidence multipliers
SELECT * FROM search_term_keyword_recommendations
ORDER BY created_at DESC LIMIT 50;

# Analyze trends
SELECT DATE(created_at), COUNT(*), AVG(confidence)
FROM search_term_keyword_recommendations
GROUP BY DATE(created_at)
ORDER BY DATE(created_at) DESC;
```

### Maintenance Commands

```bash
# Clean up Docker resources
docker system prune -f

# Restart all services
docker-compose restart

# Stop services
docker-compose stop

# Start services
docker-compose start

# Rebuild specific service
docker-compose build backend
docker-compose up -d backend
```

---

## Emergency Procedures

### Service Down

```bash
# 1. Identify which service is down
docker-compose ps

# 2. Check logs
docker-compose logs service-name

# 3. Restart service
docker-compose restart service-name

# 4. If still failing, rebuild
docker-compose build --no-cache service-name
docker-compose up -d service-name
```

### Database Corruption

```bash
# 1. Stop all services
docker-compose down

# 2. Restore from backup
docker-compose exec postgres pg_restore -U postgres -d clearpath_app_db backup.sql

# 3. Restart
docker-compose up -d
```

### Out of Disk Space

```bash
# 1. Check disk usage
docker system df

# 2. Clean up images
docker image prune -a

# 3. Clean up volumes
docker volume prune

# 4. Clean up containers
docker container prune
```

---

## Success Indicators

After successful deployment, you should see:

✅ All 7 containers running
✅ Backend accessible at http://localhost:8000
✅ At least 50 keyword recommendations per campaign
✅ At least 50 negative keywords per campaign
✅ API responding with 200 status codes
✅ Celery with 4 scheduled tasks
✅ No errors in logs
✅ Database healthy

---

## Support and Escalation

### First Level Support (15 min)
- Check logs: `docker-compose logs | grep ERROR`
- Verify services running: `docker-compose ps`
- Restart service: `docker-compose restart`

### Second Level Support (30 min)
- Review DEPLOYMENT_GUIDE.md troubleshooting
- Check database: `docker-compose exec postgres psql -U postgres -d clearpath_app_db`
- Rebuild service: `docker-compose build --no-cache service-name`

### Escalation Path
1. DevOps Team
2. ML Team
3. Infrastructure Team
4. Cloud Provider Support

---

**Document Version**: 1.0
**Last Updated**: December 8, 2025
**Status**: Production Ready
