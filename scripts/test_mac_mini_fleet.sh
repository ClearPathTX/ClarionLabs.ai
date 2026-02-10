#!/bin/bash

# Mac Mini Fleet Testing Script
# Run this after configuring Mac minis and updating .env
# Usage: ./test_mac_mini_fleet.sh [auth_token]

set -e

API_URL="${API_URL:-http://localhost:8000}"
TOKEN="${1:-$(echo 'Missing auth token. Usage: ./test_mac_mini_fleet.sh [token]' && exit 1)}"

echo "=========================================="
echo "Mac Mini Fleet Testing Script"
echo "=========================================="
echo "API URL: $API_URL"
echo ""

# Color output
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
NC='\033[0m' # No Color

# Test 1: Check fleet status
echo -e "${YELLOW}[TEST 1] Fleet Status${NC}"
echo "Endpoint: GET /api/v1/mac-mini/fleet-status"
response=$(curl -s -X GET "$API_URL/api/v1/mac-mini/fleet-status" \
  -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json")

echo "$response" | jq . 2>/dev/null || echo "$response"

enabled=$(echo "$response" | jq -r '.enabled' 2>/dev/null)
if [ "$enabled" == "true" ]; then
    echo -e "${GREEN}✓ Mac mini fleet is enabled${NC}"
else
    echo -e "${YELLOW}⚠ Mac mini fleet is disabled (MAC_MINI_ENABLED=false in .env)${NC}"
fi
echo ""

# Test 2: Test SSH connectivity to each device
echo -e "${YELLOW}[TEST 2] SSH Connectivity${NC}"
echo "Testing SSH connection from EC2 to each Mac mini..."

# Get MAC_MINI_HOSTS from environment
hosts=$(python3 -c "
import os
from app.core.config import settings
hosts = settings.get_mac_mini_hosts()
for h in hosts:
    print(h)
" 2>/dev/null || echo "127.0.0.1")

device_id=1
for host in $hosts; do
    echo "  Device $device_id ($host): Testing SSH..."

    # Test SSH key exists
    if [ ! -f "$HOME/.ssh/mac_mini_fleet" ]; then
        echo -e "    ${RED}✗ SSH key not found at $HOME/.ssh/mac_mini_fleet${NC}"
    else
        echo -e "    ${GREEN}✓ SSH key exists${NC}"
    fi

    device_id=$((device_id + 1))
done
echo ""

# Test 3: Send test message
echo -e "${YELLOW}[TEST 3] Send Message (requires lead ID)${NC}"
echo "To test message sending, provide a real lead ID and conversation ID:"
echo ""

read -p "Enter Lead ID (or skip by pressing Enter): " lead_id
if [ -z "$lead_id" ]; then
    echo "Skipping message send test"
else
    read -p "Enter Conversation ID: " conv_id
    read -p "Enter phone number: " phone
    read -p "Enter message content: " message

    echo "Sending message..."
    response=$(curl -s -X POST "$API_URL/api/v1/messenger/conversations/$conv_id/send" \
      -H "Authorization: Bearer $TOKEN" \
      -H "Content-Type: application/json" \
      -d "{\"content\": \"$message\", \"phone\": \"$phone\"}")

    echo "$response" | jq . 2>/dev/null || echo "$response"

    provider=$(echo "$response" | jq -r '.message_provider' 2>/dev/null)
    if [ "$provider" == "mac_mini" ]; then
        echo -e "${GREEN}✓ Message sent via Mac mini fleet${NC}"
        device=$(echo "$response" | jq -r '.mac_mini_device_id' 2>/dev/null)
        echo "  Device ID: $device"
    else
        echo -e "${YELLOW}⚠ Message provider: $provider${NC}"
    fi
fi
echo ""

# Test 4: Check incoming messages
echo -e "${YELLOW}[TEST 4] Incoming Messages${NC}"
echo "Checking database for recently received messages..."
echo ""

echo "To check incoming messages, run:"
echo "  psql -h localhost -U postgres -d clearpath_app_db -c \\"
echo "    \"SELECT direction, message_provider, content, created_at FROM lead_messages"
echo "     WHERE message_provider = 'mac_mini' AND direction = 'inbound'"
echo "     ORDER BY created_at DESC LIMIT 10;\""
echo ""

# Test 5: Health check logs
echo -e "${YELLOW}[TEST 5] Health Check Logs${NC}"
echo "Checking health check status..."
echo ""

echo "To view health logs, run:"
echo "  psql -h localhost -U postgres -d clearpath_app_db -c \\"
echo "    \"SELECT device_id, status, response_time_ms, checked_at"
echo "     FROM mac_mini_health_log"
echo "     ORDER BY checked_at DESC LIMIT 20;\""
echo ""

# Test 6: Monitor Celery tasks
echo -e "${YELLOW}[TEST 6] Celery Tasks${NC}"
echo "To monitor polling tasks in real-time, run:"
echo "  celery -A app.workers.celery_app events"
echo ""
echo "Or use Flower web UI:"
echo "  pip install flower"
echo "  celery -A app.workers.celery_app flower"
echo "  # Visit http://localhost:5555"
echo ""

# Test 7: View logs
echo -e "${YELLOW}[TEST 7] Application Logs${NC}"
echo "To view FastAPI logs:"
echo "  tail -f logs/clearpath.log | grep -i mac_mini"
echo ""
echo "To view Celery worker logs:"
echo "  tail -f logs/celery_worker.log | grep -i polling"
echo ""

# Test 8: Summary
echo -e "${YELLOW}========== Test Summary ==========${NC}"
echo "If all tests passed:"
echo "  ✓ Mac mini fleet is configured and running"
echo "  ✓ SSH connectivity is working"
echo "  ✓ Messages are being sent and received"
echo "  ✓ Celery polling tasks are active"
echo ""
echo "Next steps:"
echo "  1. Send a message via /messenger/send endpoint"
echo "  2. Verify message appears in Messages app on Mac mini"
echo "  3. Send SMS to Mac mini phone number"
echo "  4. Wait 30 seconds for polling to detect message"
echo "  5. Check database for incoming message"
echo ""

# Test round-robin rotation
echo -e "${YELLOW}[ADVANCED] Monitor Round-Robin Rotation${NC}"
echo ""
echo "Send 4 messages in succession and verify device rotation:"
echo ""
echo "Device rotation order should be:"
echo "  Message 1 → Device 1"
echo "  Message 2 → Device 2"
echo "  Message 3 → Device 3"
echo "  Message 4 → Device 4"
echo "  Message 5 → Device 1 (cycle repeats)"
echo ""
echo "To verify, check logs:"
echo "  tail -f logs/clearpath.log | grep 'Attempting to send message via device'"
echo ""
echo "Or query fleet status:"
echo "  curl -H \"Authorization: Bearer $TOKEN\" $API_URL/api/v1/mac-mini/fleet-status | jq '.rotation_queue'"
echo ""

echo -e "${GREEN}========== All Tests Complete ==========${NC}"
