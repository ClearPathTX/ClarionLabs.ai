#!/usr/bin/env python3
"""
Enable ML Learning Configuration

This script shows how to enable automated ML learning in your system.
Add these configurations to make your models learn and improve over time.
"""

print("""
========================================================================
HOW TO ENABLE ML LEARNING IN YOUR CLEARPATH SYSTEM
========================================================================

Your ML models are currently STATIC and NOT LEARNING. Here's how to fix it:

1. IMMEDIATE ACTION - Manual Retraining:
   ---------------------------------------
   Run this command weekly to retrain your models:

   $ python scripts/train_call_prediction_model.py

   This will update your models with the latest 120 days of data.


2. AUTOMATED RETRAINING - Add to Celery Schedule:
   ------------------------------------------------
   Edit app/workers/celery_app.py and add these scheduled tasks:

   celery_app.conf.beat_schedule = {
       # Existing task
       'measure-recommendation-outcomes': {
           'task': 'app.workers.recommendation_tasks.measure_recommendation_outcomes',
           'schedule': crontab(hour=3, minute=0),  # Daily at 3 AM
       },

       # ADD THESE NEW TASKS:
       'retrain-ml-models-weekly': {
           'task': 'app.workers.ml_training_tasks.retrain_ml_models',
           'schedule': crontab(day_of_week=0, hour=2, minute=0),  # Weekly on Sunday at 2 AM
       },
       'learn-from-feedback-daily': {
           'task': 'app.workers.ml_training_tasks.learn_from_feedback',
           'schedule': crontab(hour=4, minute=0),  # Daily at 4 AM
       },
   }

   Then update the include list:
   include=['app.workers.recommendation_tasks', 'app.workers.ml_training_tasks']


3. START CELERY WORKERS:
   ----------------------
   Run these commands to start the background task workers:

   # Start Celery worker
   $ celery -A app.workers.celery_app worker --loglevel=info

   # Start Celery beat scheduler (in another terminal)
   $ celery -A app.workers.celery_app beat --loglevel=info


4. MONITOR ML PERFORMANCE:
   ------------------------
   Check model performance regularly:

   $ python test_services.py  # Check if models are loading

   View training logs:
   $ tail -f logs/ml_training.log  # If logging is configured


5. FEEDBACK LOOP ACTIVATION:
   --------------------------
   The system already collects feedback through:
   - recommendation_feedback table
   - User ratings and outcomes

   To make use of this data:
   - Ensure recommendations are being tracked
   - Mark recommendations as 'implemented' when applied
   - The system will measure outcomes after 7 days


6. CURRENT LEARNING CAPABILITIES:
   --------------------------------
   ✅ Available:
   - Manual retraining script
   - Feedback collection system
   - Outcome measurement (daily at 3 AM)
   - Training data pipeline (120 days)

   ❌ Not Active:
   - Automated retraining
   - Online learning
   - Feedback incorporation
   - Model drift detection


7. VERIFY ML LEARNING IS WORKING:
   --------------------------------
   After enabling automated retraining:

   # Check when models were last updated
   $ ls -la models/call_prediction/*.pkl

   # View Celery task execution
   $ celery -A app.workers.celery_app inspect active

   # Check database for feedback data
   $ psql clearpath_app_db -c "SELECT COUNT(*), feedback_status FROM recommendation_feedback GROUP BY feedback_status;"


========================================================================
QUICK START - ENABLE LEARNING RIGHT NOW:
========================================================================

1. Run manual training now:
   $ python scripts/train_call_prediction_model.py

2. Set up a cron job for weekly retraining:
   $ crontab -e
   # Add this line:
   0 2 * * 0 cd /path/to/clearpath-ml-analytics && python scripts/train_call_prediction_model.py

3. Monitor the results:
   $ python test_services.py

========================================================================
""")

# Test if training script exists and is runnable
import os
import sys
from pathlib import Path

script_path = Path("scripts/train_call_prediction_model.py")
if script_path.exists():
    print(f"✅ Training script found at: {script_path}")
    print("\nYou can run it now with:")
    print(f"   python {script_path}\n")
else:
    print(f"❌ Training script not found at: {script_path}")
    print("   Please check your installation.\n")