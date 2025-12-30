#!/bin/bash
#
# Setup script for automated weekly ML model retraining
# Run this ONCE on the cloud server to set up the cron job
#

set -e

echo "=========================================="
echo "Setting up Automated ML Model Retraining"
echo "=========================================="

# Make the retraining script executable
chmod +x /home/ubuntu/clearpath-ml-analytics/scripts/monthly_retrain.sh

# Add cron job to run every Sunday at 2 AM
CRON_JOB="0 2 * * 0 /home/ubuntu/clearpath-ml-analytics/scripts/monthly_retrain.sh >> /home/ubuntu/clearpath-ml-analytics/logs/retrain.log 2>&1"

# Check if cron job already exists
if crontab -l 2>/dev/null | grep -q "monthly_retrain.sh"; then
    echo "⚠️  Cron job already exists. Updating..."
    # Remove old job
    crontab -l 2>/dev/null | grep -v "monthly_retrain.sh" | crontab -
fi

# Add new cron job
(crontab -l 2>/dev/null; echo "$CRON_JOB") | crontab -

echo "✅ Cron job added successfully!"
echo ""
echo "Schedule: Every Sunday at 2:00 AM"
echo "Log file: /home/ubuntu/clearpath-ml-analytics/logs/retrain.log"
echo ""
echo "Current crontab:"
crontab -l
echo ""
echo "=========================================="
echo "To manually trigger retraining, run:"
echo "  /home/ubuntu/clearpath-ml-analytics/scripts/monthly_retrain.sh"
echo "=========================================="
