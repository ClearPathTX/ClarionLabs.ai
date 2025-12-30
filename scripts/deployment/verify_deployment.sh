#!/bin/bash

# ClearPath ML Analytics - Deployment Verification Script
# Checks that all new features are working correctly post-deployment

set -e

# Color codes
GREEN='\033[0;32m'
RED='\033[0;31m'
YELLOW='\033[1;33m'
NC='\033[0m'

echo "======================================"
echo "ClearPath Deployment Verification"
echo "======================================"
echo ""

# Function to check endpoint
check_endpoint() {
    local endpoint=$1
    local name=$2
    echo -n "Checking $name... "

    response=$(curl -s -o /dev/null -w "%{http_code}" "http://localhost:8000$endpoint" || echo "000")

    if [ "$response" = "200" ] || [ "$response" = "401" ] || [ "$response" = "422" ]; then
        echo -e "${GREEN}✓ Accessible (HTTP $response)${NC}"
        return 0
    else
        echo -e "${RED}✗ Failed (HTTP $response)${NC}"
        return 1
    fi
}

# Function to check database table
check_table() {
    local table=$1
    echo -n "Checking table '$table'... "

    result=$(python3 -c "
from sqlalchemy import text
from app.db.session import get_app_db
try:
    db = next(get_app_db())
    result = db.execute(text('SELECT COUNT(*) FROM $table'))
    count = result.scalar()
    print(f'OK:{count}')
    db.close()
except Exception as e:
    print(f'ERROR:{e}')
" 2>/dev/null || echo "ERROR:Failed")

    if [[ $result == OK:* ]]; then
        count="${result#OK:}"
        echo -e "${GREEN}✓ Exists ($count records)${NC}"
    else
        echo -e "${RED}✗ Not found${NC}"
    fi
}

# Function to check Celery worker
check_celery() {
    echo -n "Checking Celery workers... "

    # Try different methods to check Celery status
    if command -v celery &> /dev/null; then
        workers=$(celery -A app.workers.celery_app inspect active 2>/dev/null | grep -c "celery@" || echo "0")
        if [ "$workers" -gt 0 ]; then
            echo -e "${GREEN}✓ Running ($workers workers)${NC}"
        else
            echo -e "${YELLOW}⚠ No active workers detected${NC}"
        fi
    else
        # Check if running in Docker
        if docker ps | grep -q celery; then
            echo -e "${GREEN}✓ Running in Docker${NC}"
        # Check systemd
        elif systemctl is-active --quiet clearpath-celery; then
            echo -e "${GREEN}✓ Running via systemd${NC}"
        # Check PM2
        elif pm2 list 2>/dev/null | grep -q celery; then
            echo -e "${GREEN}✓ Running via PM2${NC}"
        else
            echo -e "${YELLOW}⚠ Could not verify status${NC}"
        fi
    fi
}

echo "1. Checking API Endpoints"
echo "========================="
check_endpoint "/health" "Health endpoint"
check_endpoint "/manual-actions/" "Manual Actions API"
check_endpoint "/recommendations/feedback" "Recommendations API"
check_endpoint "/call-analysis/chat" "Call Analysis API"
echo ""

echo "2. Checking Database Tables"
echo "=========================="
check_table "\"user\"" || echo "⚠️  User table not found (expected in app_db)"
check_table "conversation" || echo "⚠️  Conversation table not found"
echo ""

echo "3. Checking Background Services"
echo "==============================="
check_celery
echo ""

echo "4. Checking Frontend"
echo "==================="
echo -n "Checking frontend build... "
if [ -d "Front_End_UI/clearpath-ui/dist" ]; then
    file_count=$(ls -1 Front_End_UI/clearpath-ui/dist/*.js 2>/dev/null | wc -l)
    echo -e "${GREEN}✓ Built ($file_count JS files)${NC}"
else
    echo -e "${RED}✗ Build directory not found${NC}"
fi
echo ""

echo "5. Feature Verification"
echo "======================"
echo -n "Checking for LLM services... "
if [ -f "app/llm/llm_service.py" ]; then
    echo -e "${GREEN}✓ Present${NC}"
else
    echo -e "${RED}✗ Missing${NC}"
fi

echo -n "Checking for ML models... "
if [ -f "app/ml/call_prediction.py" ]; then
    echo -e "${GREEN}✓ Present${NC}"
else
    echo -e "${RED}✗ Missing${NC}"
fi
echo ""

echo "6. Quick Data Check"
echo "=================="
python3 -c "
from app.db.session import get_app_db
from app.models.sqlalchemy_models import User, Conversation

try:
    db = next(get_app_db())

    # Check users
    user_count = db.query(User).count()
    active_users = db.query(User).filter_by(is_active=True).count()

    print(f'Users:')
    print(f'  Total: {user_count}')
    print(f'  Active: {active_users}')

    # Check conversations
    conv_count = db.query(Conversation).count()

    print(f'Conversations:')
    print(f'  Total: {conv_count}')

    db.close()
    print(f'✅ Database accessible')
except Exception as e:
    print(f'⚠️  Database check: {e}')
" || echo "Database check skipped"
echo ""

echo "======================================"
echo "Verification Complete"
echo "======================================"
echo ""
echo "Next Steps:"
echo "1. Test the UI at http://your-server:3000"
echo "2. Create a test manual action and verify measurement after 7 days"
echo "3. Check Celery logs for scheduled task execution"
echo "4. Monitor application logs for any errors"
echo ""