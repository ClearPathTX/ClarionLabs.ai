"""
Celery tasks for Fireflies meeting sync

This task runs daily at 6 PM to sync meeting action items from Fireflies
and create tasks for all users.
"""
import asyncio
from datetime import datetime
from loguru import logger
from app.workers.celery_app import celery_app
from app.db.session import get_db
from app.db.session import get_unscoped_session, get_org_scoped_session
from app.models.sqlalchemy_models import User


@celery_app.task(bind=True, max_retries=3)
def sync_fireflies_for_all_users(self):
    """
    Sync Fireflies transcripts and create tasks for all active users.

    Runs daily at 6 PM to capture action items from the day's meetings.
    """
    logger.info("Starting scheduled Fireflies sync for all users")

    try:
        # Import here to avoid circular imports
        from app.services.fireflies_sync import FirefliesSyncService
        from app.services.fireflies_exceptions import FirefliesError

        db = next(get_db())
        sync_service = FirefliesSyncService()

        # Get all active users
        users = db.query(User).filter(User.is_active == True).all()
        logger.info(f"Found {len(users)} active users to sync")

        results = {
            "total_users": len(users),
            "successful": 0,
            "failed": 0,
            "tasks_created": 0,
            "errors": []
        }

        for user in users:
            try:
                logger.info(f"Syncing Fireflies for user_id={user.id}")

                # Run async sync in event loop
                loop = asyncio.new_event_loop()
                asyncio.set_event_loop(loop)
                try:
                    sync_result = loop.run_until_complete(
                        sync_service.sync_for_user(db=db, user_email=user.email)
                    )
                    results["successful"] += 1
                    results["tasks_created"] += sync_result.get("tasks_created", 0)
                    logger.info(f"Synced {sync_result.get('tasks_created', 0)} tasks for user_id={user.id}")
                finally:
                    loop.close()

            except FirefliesError as e:
                results["failed"] += 1
                results["errors"].append({
                    "user": user.email,
                    "error": e.user_msg
                })
                logger.warning(f"Fireflies sync failed for user_id={user.id}: {e.technical_msg}")

            except Exception as e:
                results["failed"] += 1
                results["errors"].append({
                    "user": user.email,
                    "error": str(e)
                })
                logger.error(f"Unexpected error syncing for user_id={user.id}: {e}")

        logger.info(
            f"Fireflies sync complete: {results['successful']} users synced, "
            f"{results['tasks_created']} tasks created, {results['failed']} failures"
        )

        return results

    except Exception as e:
        logger.error(f"Critical error in Fireflies sync task: {e}")
        raise self.retry(exc=e, countdown=60 * 5)  # Retry in 5 minutes


@celery_app.task(bind=True, max_retries=3)
def sync_fireflies_for_user(self, user_email: str):
    """
    Sync Fireflies transcripts for a specific user.

    Can be called on-demand or as part of the daily sync.
    """
    logger.info(f"Starting Fireflies sync for user: {user_email}")

    try:
        from app.services.fireflies_sync import FirefliesSyncService
        from app.services.fireflies_exceptions import FirefliesError

        db = next(get_db())
        sync_service = FirefliesSyncService()

        # Run async sync in event loop
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        try:
            result = loop.run_until_complete(
                sync_service.sync_for_user(db=db, user_email=user_email)
            )
            logger.info(f"Synced {result.get('tasks_created', 0)} tasks for {user_email}")
            return result
        finally:
            loop.close()

    except FirefliesError as e:
        logger.warning(f"Fireflies sync failed for {user_email}: {e.technical_msg}")
        raise

    except Exception as e:
        logger.error(f"Unexpected error syncing for {user_email}: {e}")
        raise self.retry(exc=e, countdown=60 * 2)  # Retry in 2 minutes
