"""
Celery tasks for demo/sandbox mode.

Scheduled via beat to auto-reset demo data daily at 3 AM ET.
"""
from loguru import logger

from app.workers.celery_app import celery_app


@celery_app.task(name="app.workers.demo_tasks.reset_demo_data_task", bind=True, max_retries=2)
def reset_demo_data_task(self):
    """Reset demo data to baseline. Runs daily via Celery Beat."""
    from app.db.session import SessionLocal
    from app.services.demo_service import reset_demo_data

    db = SessionLocal()
    try:
        reset_demo_data(db)
        logger.info("Scheduled demo data reset completed successfully")
    except Exception as exc:
        logger.exception("Demo data reset task failed")
        db.rollback()
        raise self.retry(exc=exc, countdown=300)
    finally:
        db.close()
