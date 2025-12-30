#!/bin/bash

# Setup ML Learning System
# This script configures automated ML model training

echo "========================================================================"
echo "CLEARPATH ML LEARNING SETUP"
echo "========================================================================"

# Colors for output
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
RED='\033[0;31m'
NC='\033[0m' # No Color

# Get the script directory
SCRIPT_DIR="$( cd "$( dirname "${BASH_SOURCE[0]}" )" && pwd )"

echo -e "\n${YELLOW}This script will:${NC}"
echo "1. Train your models on ALL historical data (nearly 2 years)"
echo "2. Set up weekly automated retraining"
echo "3. Configure incremental learning for new data"
echo ""
read -p "Do you want to proceed? (y/n) " -n 1 -r
echo ""

if [[ ! $REPLY =~ ^[Yy]$ ]]; then
    echo "Setup cancelled."
    exit 1
fi

# Step 1: Initial full training
echo -e "\n${YELLOW}Step 1: Training on ALL historical data...${NC}"
echo "This may take a few minutes..."

if python3 "$SCRIPT_DIR/train_ml_full_history.py" --force-full; then
    echo -e "${GREEN}✅ Initial training complete!${NC}"
else
    echo -e "${RED}❌ Training failed. Please check the logs.${NC}"
    exit 1
fi

# Step 2: Set up cron job
echo -e "\n${YELLOW}Step 2: Setting up weekly automated retraining...${NC}"

# Check if cron job already exists
if crontab -l 2>/dev/null | grep -q "train_ml_full_history.py"; then
    echo -e "${YELLOW}⚠️  Cron job already exists. Skipping...${NC}"
else
    # Add cron job for Sunday 2 AM
    (crontab -l 2>/dev/null; echo "0 2 * * 0 cd $SCRIPT_DIR && /usr/bin/python3 $SCRIPT_DIR/train_ml_full_history.py --incremental >> $SCRIPT_DIR/logs/ml_training.log 2>&1") | crontab -
    echo -e "${GREEN}✅ Cron job added for weekly training (Sunday 2 AM)${NC}"
fi

# Step 3: Create logs directory
echo -e "\n${YELLOW}Step 3: Creating logs directory...${NC}"
mkdir -p "$SCRIPT_DIR/logs"
echo -e "${GREEN}✅ Logs directory created${NC}"

# Step 4: Test the setup
echo -e "\n${YELLOW}Step 4: Testing the setup...${NC}"

# Check if models were created
if [ -f "$SCRIPT_DIR/models/call_prediction/classifier.pkl" ] && [ -f "$SCRIPT_DIR/models/call_prediction/regressor.pkl" ]; then
    echo -e "${GREEN}✅ Models successfully created${NC}"

    # Show model info
    echo -e "\n${YELLOW}Model Information:${NC}"
    ls -lh "$SCRIPT_DIR/models/call_prediction/"*.pkl | awk '{print "  " $9 ": " $5}'

    # Show checkpoint info
    if [ -f "$SCRIPT_DIR/models/call_prediction/training_checkpoint.json" ]; then
        echo -e "\n${YELLOW}Training Checkpoint:${NC}"
        python3 -c "
import json
with open('$SCRIPT_DIR/models/call_prediction/training_checkpoint.json', 'r') as f:
    data = json.load(f)
    print(f'  Last training date: {data.get(\"last_training_date\", \"N/A\")}')
    print(f'  Samples trained: {data.get(\"total_samples_trained\", 0):,}')
    if 'model_performance' in data:
        perf = data['model_performance']
        print(f'  Model AUC: {perf.get(\"classification_auc\", 0):.4f}')
"
    fi
else
    echo -e "${RED}❌ Models not found${NC}"
fi

# Step 5: Show cron schedule
echo -e "\n${YELLOW}Scheduled Training:${NC}"
crontab -l 2>/dev/null | grep "train_ml_full_history.py" || echo "  No cron job found"

# Step 6: Manual training commands
echo -e "\n${YELLOW}========================================================================"
echo -e "SETUP COMPLETE!${NC}"
echo "========================================================================"
echo ""
echo "Your ML models are now:"
echo "✅ Trained on ALL historical data (nearly 2 years)"
echo "✅ Set to retrain automatically every Sunday at 2 AM"
echo "✅ Using incremental learning for efficiency"
echo ""
echo "Manual commands you can use:"
echo ""
echo "  # Run incremental training (new data only):"
echo "  python3 train_ml_full_history.py --incremental"
echo ""
echo "  # Force full retraining (all data):"
echo "  python3 train_ml_full_history.py --force-full"
echo ""
echo "  # Check training logs:"
echo "  tail -f logs/ml_training.log"
echo ""
echo "  # View cron schedule:"
echo "  crontab -l"
echo ""
echo "  # Test model performance:"
echo "  python3 test_services.py"
echo ""
echo "========================================================================"