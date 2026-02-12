#!/bin/bash
# Meta Lead Ads Sync Cron Job
# Syncs leads from the last 3 days to catch any missed leads while Facebook app is pending approval
# Runs every 15 minutes via cron

# Configuration
API_URL="https://www.clarionlabs.ai/meta-leads/sync-all"
DAYS_BACK=3
LOG_FILE="/home/ubuntu/clearpath/logs/meta_leads_sync.log"
AUTH_TOKEN="eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJzdWIiOiIxIiwidHlwZSI6ImludGVybmFsIiwiZXhwIjoxODAyNDUzNDQ4LCJpYXQiOjE3NzA5MTc0NDgsImp0aSI6ImNhZDMwY2ZjLTA5MGItNDVjYy04M2EyLTk3NWZmNTdjMWY0OSJ9.-ecmaL_OAw3GIBe8_qXf7-EYNsRLf030XNOHlvQdw9k"

# Create log directory if it doesn't exist
mkdir -p "$(dirname "$LOG_FILE")"

# Log start
echo "[$(date '+%Y-%m-%d %H:%M:%S')] Starting Meta leads sync (last $DAYS_BACK days)" >> "$LOG_FILE"

# Run sync
RESPONSE=$(curl -s -X POST "$API_URL" \
  -H "Content-Type: application/json" \
  -H "Authorization: Bearer $AUTH_TOKEN" \
  -d "{\"days_back\": $DAYS_BACK, \"dry_run\": false}" \
  --max-time 300)

# Extract stats from response
SYNCED=$(echo "$RESPONSE" | grep -o '"total_synced":[0-9]*' | cut -d: -f2)
DUPLICATES=$(echo "$RESPONSE" | grep -o '"total_duplicates_skipped":[0-9]*' | cut -d: -f2)
ERRORS=$(echo "$RESPONSE" | grep -o '"total_errors":[0-9]*' | cut -d: -f2)

# Log result
if [ -n "$SYNCED" ]; then
  echo "[$(date '+%Y-%m-%d %H:%M:%S')] Sync complete: $SYNCED synced, $DUPLICATES duplicates, $ERRORS errors" >> "$LOG_FILE"
else
  echo "[$(date '+%Y-%m-%d %H:%M:%S')] ERROR: Sync failed - $RESPONSE" >> "$LOG_FILE"
fi

# Rotate log file if it gets too large (>10MB)
if [ -f "$LOG_FILE" ] && [ $(stat -f%z "$LOG_FILE" 2>/dev/null || stat -c%s "$LOG_FILE" 2>/dev/null) -gt 10485760 ]; then
  mv "$LOG_FILE" "${LOG_FILE}.old"
  echo "[$(date '+%Y-%m-%d %H:%M:%S')] Log rotated" > "$LOG_FILE"
fi