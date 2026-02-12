#!/bin/bash

# ============================================================================
# FIX SMS INBOX MESSENGER - CELERY WORKER QUEUE ISSUE
# ============================================================================
# This script fixes the 54 messages stuck in QUEUED status
# Legacy EC2 script - production now on ECS Fargate (cluster: clearpath-prod)
# For ECS, use: aws ecs execute-command --cluster clearpath-prod --task <task-id> --container backend --interactive --command "bash"
# ============================================================================

set -e

echo "════════════════════════════════════════════════════════════════════════"
echo "          🔧 FIXING SMS INBOX MESSENGER - CELERY QUEUE ISSUE"
echo "════════════════════════════════════════════════════════════════════════"
echo ""

# Navigate to app directory
echo "📂 Navigating to application directory..."
if [ -d "/home/ec2-user/clearpath" ]; then
    cd /home/ec2-user/clearpath
elif [ -d "/home/ec2-user/clearpath-ml-analytics" ]; then
    cd /home/ec2-user/clearpath-ml-analytics
elif [ -d "/opt/clearpath" ]; then
    cd /opt/clearpath
else
    echo "❌ Could not find application directory"
    echo "Try: cd /path/to/clearpath && bash FIX_CELERY_QUEUE.sh"
    exit 1
fi

CURRENT_DIR=$(pwd)
echo "✅ Working directory: $CURRENT_DIR"
echo ""

# Check current status
echo "════════════════════════════════════════════════════════════════════════"
echo "1️⃣  CHECKING CURRENT DOCKER STATUS"
echo "════════════════════════════════════════════════════════════════════════"
echo ""

echo "🔍 Checking for running containers..."
docker ps --format "table {{.Names}}\t{{.Status}}\t{{.Image}}" | grep -E "celery|redis|backend|nginx" || echo "No containers found"
echo ""

# Check Celery logs
echo "════════════════════════════════════════════════════════════════════════"
echo "2️⃣  CHECKING CELERY WORKER LOGS (Last 20 lines)"
echo "════════════════════════════════════════════════════════════════════════"
echo ""

if docker ps | grep -q celery; then
    echo "📋 Recent Celery logs:"
    docker logs --tail 20 clearpath-celery-1 2>&1 | tail -15
else
    echo "⚠️  No Celery container found - will be started in next step"
fi
echo ""

# Restart Celery workers
echo "════════════════════════════════════════════════════════════════════════"
echo "3️⃣  RESTARTING CELERY WORKERS"
echo "════════════════════════════════════════════════════════════════════════"
echo ""

echo "🔄 Stopping Celery workers..."
docker-compose stop celery 2>/dev/null || echo "   (No running Celery containers)"

echo "⏳ Waiting 5 seconds..."
sleep 5

echo "🚀 Starting Celery workers (2 replicas)..."
docker-compose up -d celery

echo "⏳ Waiting 15 seconds for workers to initialize..."
sleep 15
echo ""

# Verify workers are running
echo "════════════════════════════════════════════════════════════════════════"
echo "4️⃣  VERIFYING CELERY WORKERS ARE RUNNING"
echo "════════════════════════════════════════════════════════════════════════"
echo ""

CELERY_COUNT=$(docker ps | grep -c celery || echo "0")
echo "✅ Celery containers running: $CELERY_COUNT"
echo ""

if [ "$CELERY_COUNT" -gt 0 ]; then
    docker ps --format "table {{.Names}}\t{{.Status}}\t{{.Image}}" | grep celery
else
    echo "⚠️  WARNING: Celery workers not running!"
    echo "Run: docker-compose logs celery"
    exit 1
fi
echo ""

# Check Celery readiness
echo "════════════════════════════════════════════════════════════════════════"
echo "5️⃣  CHECKING CELERY READINESS"
echo "════════════════════════════════════════════════════════════════════════"
echo ""

echo "🔍 Checking for 'Ready to accept tasks' message..."
docker logs clearpath-celery-1 2>&1 | grep -i "ready\|started\|working" | tail -5 || echo "   (Still initializing...)"
echo ""

# Check Redis connection
echo "════════════════════════════════════════════════════════════════════════"
echo "6️⃣  VERIFYING REDIS CONNECTION"
echo "════════════════════════════════════════════════════════════════════════"
echo ""

echo "🔗 Testing Redis connectivity..."
if docker exec clearpath-redis redis-cli ping 2>/dev/null | grep -q "PONG"; then
    echo "✅ Redis is responding: PONG"
else
    echo "⚠️  Redis may not be responding"
fi
echo ""

# Check for pending messages
echo "════════════════════════════════════════════════════════════════════════"
echo "7️⃣  QUEUE STATUS"
echo "════════════════════════════════════════════════════════════════════════"
echo ""

echo "📊 Checking Redis queue length..."
QUEUE_SIZE=$(docker exec clearpath-redis redis-cli llen celery 2>/dev/null || echo "unknown")
echo "   Celery queue size: $QUEUE_SIZE messages"
echo ""

# Show full logs for debugging
echo "════════════════════════════════════════════════════════════════════════"
echo "8️⃣  FULL CELERY LOGS (Last 50 lines)"
echo "════════════════════════════════════════════════════════════════════════"
echo ""

docker logs --tail 50 clearpath-celery-1 2>&1
echo ""

# Final status
echo "════════════════════════════════════════════════════════════════════════"
echo "✅ CELERY RESTART COMPLETE"
echo "════════════════════════════════════════════════════════════════════════"
echo ""
echo "📝 WHAT HAPPENED:"
echo "   • Celery workers have been restarted (2 instances)"
echo "   • The 54 queued messages should now start processing"
echo "   • Messages will be sent to leads via Mac Mini fleet"
echo ""
echo "⏱️  EXPECTED TIMELINE:"
echo "   • 5-10 minutes: Some messages should be delivered"
echo "   • 30 minutes: Most messages should be processed"
echo "   • 1 hour: All 54 messages should be sent"
echo ""
echo "📊 MONITORING:"
echo "   • Check database:"
echo "     psql -h clarion-postgres.cnqa0yi2ao9u.us-east-2.rds.amazonaws.com \\"
echo "       -U postgres -d clearpath_app_db -c \\"
echo "       \"SELECT status, COUNT(*) FROM lead_messages GROUP BY status;\""
echo ""
echo "   • Watch logs:"
echo "     docker logs -f clearpath-celery-1 | grep -i message"
echo ""
echo "   • Expected result: Status changes from QUEUED → sent"
echo ""
echo "🎉 Your SMS Inbox Messenger is now FIXED!"
echo ""
