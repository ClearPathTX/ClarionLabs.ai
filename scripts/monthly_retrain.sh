#!/bin/bash
#
# Weekly ML Model Retraining Script
# Runs every Sunday at 2 AM to retrain models with latest data
# Designed to work with Docker Compose deployment
#

set -e  # Exit on error

echo "=========================================="
echo "ML Model Weekly Retraining"
echo "Started at: $(date)"
echo "=========================================="

# Change to project directory
cd /home/ubuntu/clearpath-ml-analytics || exit 1

# Backup current models before retraining
echo "Backing up current models..."
BACKUP_DIR="models/call_prediction/backups/$(date +%Y%m%d)"
mkdir -p "$BACKUP_DIR"
if [ -f "models/call_prediction/classifier.pkl" ]; then
    cp models/call_prediction/*.pkl "$BACKUP_DIR/" 2>/dev/null || true
    echo "Current models backed up to $BACKUP_DIR"
fi

# Run training script inside Docker container
echo "Training models (this may take 5-10 minutes)..."
docker exec clearpath-backend python3 scripts/train_call_prediction_model.py

# Check if models were created
if [ -f "models/call_prediction/classifier.pkl" ] && [ -f "models/call_prediction/regressor.pkl" ]; then
    echo "✅ Models trained successfully!"

    # Restart backend to reload models
    echo "Restarting backend container to load new models..."
    docker restart clearpath-backend

    # Wait for backend to be healthy
    echo "Waiting for backend to be healthy..."
    sleep 10

    # Check health
    if docker exec clearpath-backend curl -f http://localhost:8000/health > /dev/null 2>&1; then
        echo "✅ Backend is healthy and running with new models!"
    else
        echo "⚠️  Backend health check failed - rolling back to backup models"
        cp "$BACKUP_DIR"/*.pkl models/call_prediction/ 2>/dev/null || true
        docker restart clearpath-backend
        exit 1
    fi

    echo "✅ Retraining complete!"
else
    echo "❌ Model training failed - models not found"
    echo "⚠️  Rolling back to backup models"
    cp "$BACKUP_DIR"/*.pkl models/call_prediction/ 2>/dev/null || true
    docker restart clearpath-backend
    exit 1
fi

# Cleanup old backups (keep last 4 weeks)
echo "Cleaning up old backups (keeping last 4 weeks)..."
find models/call_prediction/backups/ -type d -mtime +28 -exec rm -rf {} + 2>/dev/null || true

echo "Finished at: $(date)"
echo "=========================================="
