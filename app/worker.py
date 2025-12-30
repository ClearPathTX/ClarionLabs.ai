"""
Celery worker entry point
Imports the celery_app from task_manager for use by the Celery worker
"""
from app.core.task_manager import celery_app

__all__ = ['celery_app']
