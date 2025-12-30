"""
Copy Learning Celery Tasks

Scheduled tasks for the copy optimization ML feedback loop:
- Daily: Collect performance data for deployed copy
- Weekly: Retrain pattern weights based on what's working
"""

from app.workers.celery_app import celery_app
from loguru import logger


@celery_app.task(name='app.workers.copy_learning_tasks.collect_copy_performance')
def collect_copy_performance(days: int = 7):
    """
    Daily task: Collect performance data for deployed copy.

    This task links copy_generation_log entries to actual Meta ad performance
    by querying meta_ads_insights_daily for matching ad_ids.

    Runs daily to keep performance metrics up to date.
    """
    logger.info(f"Starting daily copy performance collection (last {days} days)")

    try:
        from app.services.copy_feedback_loop_service import copy_feedback_loop_service

        result = copy_feedback_loop_service.run_daily_collection()

        logger.info(f"Copy performance collection complete: {result}")
        return result

    except Exception as e:
        logger.error(f"Error in copy performance collection: {e}")
        return {"status": "error", "error": str(e)}


@celery_app.task(name='app.workers.copy_learning_tasks.retrain_copy_weights')
def retrain_copy_weights():
    """
    Weekly task: Retrain copy pattern weights based on accumulated performance data.

    This is the ML training step that adjusts weights for:
    - Pattern categories (urgency, hope, trust, emotion, action, question)
    - Optimal copy lengths
    - Account-specific optimizations

    Runs weekly to incorporate new learnings while maintaining stability.
    """
    logger.info("Starting weekly copy pattern weight training")

    try:
        from app.services.copy_feedback_loop_service import copy_feedback_loop_service

        result = copy_feedback_loop_service.run_weekly_training()

        logger.info(f"Copy weight training complete: {result}")
        return result

    except Exception as e:
        logger.error(f"Error in copy weight training: {e}")
        return {"status": "error", "error": str(e)}


@celery_app.task(name='app.workers.copy_learning_tasks.get_copy_feedback_status')
def get_copy_feedback_status():
    """
    Utility task: Get the current status of the copy feedback loop.

    Useful for monitoring and debugging the ML pipeline.
    Can be called manually via Celery CLI or API.
    """
    logger.info("Getting copy feedback loop status")

    try:
        from app.services.copy_feedback_loop_service import copy_feedback_loop_service

        result = copy_feedback_loop_service.get_feedback_loop_status()

        logger.info(f"Copy feedback status: {result}")
        return result

    except Exception as e:
        logger.error(f"Error getting copy feedback status: {e}")
        return {"status": "error", "error": str(e)}


@celery_app.task(name='app.workers.copy_learning_tasks.update_account_weights')
def update_account_weights(account_id: str):
    """
    On-demand task: Update pattern weights for a specific account.

    Can be triggered when an account has significant new performance data
    or when manually requested.
    """
    logger.info(f"Updating copy weights for account {account_id}")

    try:
        from app.services.copy_feedback_loop_service import copy_feedback_loop_service

        result = copy_feedback_loop_service.update_pattern_weights(account_id=account_id)

        logger.info(f"Account weight update complete: {result}")
        return result

    except Exception as e:
        logger.error(f"Error updating account weights: {e}")
        return {"status": "error", "error": str(e)}
