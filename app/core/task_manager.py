from datetime import datetime, timedelta
from typing import Dict, Any
from celery.schedules import crontab
from sqlalchemy import and_

import os
import ssl

from celery import Celery
from loguru import logger

from app.core.config import settings
from app.db.session import get_db
from app.models.sqlalchemy_models import (
    CampaignAlert, Notification, GoogleAdsData, UserEmailPreference
)
from app.services.email_service import email_service

# Initialize Celery app
celery_app = Celery(
    'ml_analytics',
    broker=settings.CELERY_BROKER_URL,
    backend=settings.CELERY_RESULT_BACKEND,
    include=[
        'app.core.task_manager',
        'app.workers.recommendation_tasks',
        'app.workers.manual_action_tasks',
        'app.workers.ml_training_tasks',
        'app.workers.change_learning_tasks',
        'app.workers.search_term_tasks',
        'app.workers.search_term_learning_tasks',
        'app.workers.fireflies_tasks',
        'app.workers.ben_eligibility_tasks',
        'app.workers.visual_grading_tasks',
        'app.workers.copy_learning_tasks',
        'app.workers.outbound_calling_tasks',
        'app.workers.activity_tasks',
        'app.workers.mac_mini_polling_tasks',
    ]
)

# Celery configuration
celery_config = dict(
    timezone='UTC',
    enable_utc=True,
    task_serializer='json',
    accept_content=['json'],
    result_serializer='json',
    task_track_started=True,
    task_time_limit=30 * 60,  # 30 minutes
    task_soft_time_limit=25 * 60,  # 25 minutes soft limit
    worker_prefetch_multiplier=1,
    worker_max_tasks_per_child=1000,
)

# Enable SSL for Redis TLS (ElastiCache) — activates when broker URL uses rediss://
if settings.CELERY_BROKER_URL.startswith("rediss://"):
    celery_config["broker_use_ssl"] = {"ssl_cert_reqs": ssl.CERT_REQUIRED}
    celery_config["redis_backend_use_ssl"] = {"ssl_cert_reqs": ssl.CERT_REQUIRED}

celery_app.conf.update(**celery_config)


@celery_app.task(bind=True, name='ml_analytics.example_task')
def example_ml_task(self) -> Dict[str, Any]:
    """
    Example Celery task for ML operations
    """
    task_id = self.request.id
    start_time = datetime.now()

    logger.info(f"🚀 Starting example ML task | Task ID: {task_id}")

    try:
        # Update task state
        self.update_state(
            state='PROGRESS',
            meta={
                'status': 'Processing data',
                'started_at': start_time.isoformat(),
                'progress': 10
            }
        )

        # Get database session
        db = next(get_db())
        logger.info("✅ Database session obtained")

        try:
            # Your ML task logic here
            # Example: data extraction, model training, predictions, etc.

            self.update_state(
                state='PROGRESS',
                meta={
                    'status': 'Running analysis',
                    'progress': 50
                }
            )

            # Simulate ML work
            result = {
                "success": True,
                "task_id": task_id,
                "message": "ML task completed successfully",
                "started_at": start_time.isoformat(),
                "completed_at": datetime.now().isoformat()
            }

            logger.success(f"✅ Task {task_id} completed successfully")
            return result

        finally:
            db.close()
            logger.info("🔒 Database session closed")

    except Exception as e:
        logger.error(f"❌ Task {task_id} failed: {str(e)}")
        return {
            "success": False,
            "error": str(e),
            "task_id": task_id
        }


@celery_app.task(bind=True, name='ml_analytics.check_campaign_alerts')
def check_campaign_alerts(self) -> Dict[str, Any]:
    """
    Check all active campaign alerts and trigger notifications
    """
    task_id = self.request.id
    start_time = datetime.now()

    logger.info(f"🔔 Starting campaign alert check | Task ID: {task_id}")

    app_db = next(get_db())  # For alerts and notifications
    marketing_db = next(get_db())  # For Google Ads data
    alerts_triggered = 0
    notifications_created = 0
    emails_sent = 0

    try:
        # Get all active campaign alerts
        active_alerts = app_db.query(CampaignAlert).filter(
            CampaignAlert.is_active == True
        ).all()

        logger.info(f"Found {len(active_alerts)} active alerts to check")

        for alert in active_alerts:
            try:
                # Get latest Google Ads data for campaign
                query = marketing_db.query(GoogleAdsData)

                if alert.campaign_id:
                    # Specific campaign
                    query = query.filter(GoogleAdsData.campaign_id == alert.campaign_id)

                # Get most recent data (last 7 days for aggregation)
                cutoff_time = datetime.utcnow() - timedelta(days=7)
                query = query.filter(GoogleAdsData.date >= cutoff_time)

                campaigns = query.all()

                # Aggregate metrics across all records for this campaign
                if not campaigns:
                    continue

                # Calculate aggregated metrics
                total_clicks = sum(c.clicks or 0 for c in campaigns)
                total_impressions = sum(c.impressions or 0 for c in campaigns)
                total_conversions = sum(c.conversions or 0 for c in campaigns)
                avg_ctr = sum(c.click_through_rate or 0 for c in campaigns) / len(campaigns) if campaigns else 0
                avg_cpc = sum(c.average_cost_per_click or 0 for c in campaigns) / len(campaigns) if campaigns else 0
                avg_roas = sum(c.return_on_ad_spend or 0 for c in campaigns) / len(campaigns) if campaigns else 0

                # Calculate estimated cost from clicks * average CPC
                estimated_cost = total_clicks * avg_cpc if total_clicks and avg_cpc else 0

                # Get metric value based on alert type
                metric_value = None

                if alert.alert_type == 'cost':
                    metric_value = estimated_cost
                elif alert.alert_type == 'conversions':
                    metric_value = total_conversions
                elif alert.alert_type == 'ctr':
                    metric_value = avg_ctr * 100  # Convert to percentage
                elif alert.alert_type == 'roas':
                    metric_value = avg_roas
                elif alert.alert_type == 'clicks':
                    metric_value = total_clicks
                elif alert.alert_type == 'impressions':
                    metric_value = total_impressions
                elif alert.alert_type == 'cpc':
                    metric_value = avg_cpc

                campaign_name = campaigns[0].campaign_name if campaigns else alert.campaign_name
                campaign_id = campaigns[0].campaign_id if campaigns else alert.campaign_id

                if metric_value is None:
                    continue

                # Check if alert condition is met
                condition_met = False
                if alert.comparison_operator == '>':
                    condition_met = metric_value > alert.threshold_value
                elif alert.comparison_operator == '<':
                    condition_met = metric_value < alert.threshold_value
                elif alert.comparison_operator == '>=':
                    condition_met = metric_value >= alert.threshold_value
                elif alert.comparison_operator == '<=':
                    condition_met = metric_value <= alert.threshold_value
                elif alert.comparison_operator == '=':
                    condition_met = abs(metric_value - alert.threshold_value) < 0.01

                if condition_met:
                    alerts_triggered += 1
                    logger.info(
                        f"Alert triggered: {campaign_name} | "
                        f"{alert.alert_type} {alert.comparison_operator} {alert.threshold_value} | "
                        f"Current: {metric_value}"
                    )

                    # Create in-app notification if needed
                    if alert.notification_method in ['in_app', 'both']:
                        notification = Notification(
                            user_id=alert.user_id,
                            title=f"Campaign Alert: {campaign_name}",
                            message=f"{alert.alert_type.upper()} has reached {metric_value:.2f} "
                                    f"({alert.comparison_operator} {alert.threshold_value})",
                            notification_type='campaign_alert',
                            severity='warning' if metric_value > alert.threshold_value else 'info',
                            related_campaign_id=campaign_id,
                            related_alert_id=alert.id,
                            extra_data={
                                'alert_type': alert.alert_type,
                                'threshold': alert.threshold_value,
                                'current_value': metric_value,
                                'comparison': alert.comparison_operator
                            }
                        )
                        app_db.add(notification)
                        notifications_created += 1

                    # Send email notification if needed
                    if alert.notification_method in ['email', 'both']:
                        # Get user's verified emails with campaign alerts enabled
                        email_prefs = app_db.query(UserEmailPreference).filter(
                            and_(
                                UserEmailPreference.user_id == alert.user_id,
                                UserEmailPreference.is_verified == True,
                                UserEmailPreference.campaign_alerts_enabled == True
                            )
                        ).all()

                        for email_pref in email_prefs:
                            try:
                                email_service.send_campaign_alert_email(
                                    to_email=email_pref.email,
                                    campaign_name=campaign_name,
                                    alert_type=alert.alert_type,
                                    threshold_value=alert.threshold_value,
                                    current_value=metric_value,
                                    comparison=alert.comparison_operator
                                )
                                emails_sent += 1
                            except Exception as e:
                                logger.error(f"Failed to send email to {email_pref.email}: {str(e)}")

            except Exception as e:
                logger.error(f"Error processing alert {alert.id}: {str(e)}")
                continue

        app_db.commit()

        result = {
            "success": True,
            "task_id": task_id,
            "alerts_triggered": alerts_triggered,
            "notifications_created": notifications_created,
            "emails_sent": emails_sent,
            "started_at": start_time.isoformat(),
            "completed_at": datetime.now().isoformat()
        }

        logger.success(
            f"✅ Campaign alert check completed | "
            f"Triggered: {alerts_triggered} | "
            f"Notifications: {notifications_created} | "
            f"Emails: {emails_sent}"
        )

        return result

    except Exception as e:
        logger.error(f"❌ Campaign alert check failed: {str(e)}")
        return {
            "success": False,
            "error": str(e),
            "task_id": task_id
        }
    finally:
        app_db.close()
        marketing_db.close()


@celery_app.task(name='ml_analytics.send_weekly_digests')
def send_weekly_digests() -> Dict[str, Any]:
    """
    Send weekly digest emails to users who have it enabled
    """
    logger.info("📧 Starting weekly digest send")

    app_db = next(get_db())
    marketing_db = next(get_db())
    emails_sent = 0

    try:
        # Get all users with weekly digest enabled
        email_prefs = app_db.query(UserEmailPreference).filter(
            and_(
                UserEmailPreference.is_verified == True,
                UserEmailPreference.weekly_digest_enabled == True
            )
        ).all()

        # Get date range for last 7 days
        end_date = datetime.utcnow()
        start_date = end_date - timedelta(days=7)

        for email_pref in email_prefs:
            try:
                # Get Google Ads data for last 7 days
                campaigns = marketing_db.query(GoogleAdsData).filter(
                    and_(
                        GoogleAdsData.date >= start_date,
                        GoogleAdsData.date <= end_date
                    )
                ).all()

                # Calculate summary metrics
                total_clicks = sum(c.clicks or 0 for c in campaigns)
                avg_cpc = sum(c.average_cost_per_click or 0 for c in campaigns) / len(campaigns) if campaigns else 0
                total_spend = total_clicks * avg_cpc  # Estimated from clicks * CPC
                total_conversions = sum(c.conversions or 0 for c in campaigns)
                avg_roas = sum(c.return_on_ad_spend or 0 for c in campaigns) / len(campaigns) if campaigns else 0

                summary_data = {
                    'total_spend': total_spend,
                    'total_conversions': total_conversions,
                    'total_clicks': total_clicks,
                    'avg_roas': avg_roas
                }

                # Get user info from User table
                from app.models.sqlalchemy_models import User
                user = app_db.query(User).filter(User.id == email_pref.user_id).first()
                user_name = user.full_name if user and user.full_name else "there"

                # Send email
                email_service.send_weekly_digest_email(
                    to_email=email_pref.email,
                    user_name=user_name,
                    summary_data=summary_data
                )
                emails_sent += 1

            except Exception as e:
                logger.error(f"Failed to send weekly digest to {email_pref.email}: {str(e)}")
                continue

        logger.success(f"✅ Weekly digests sent: {emails_sent}")

        return {
            "success": True,
            "emails_sent": emails_sent
        }

    except Exception as e:
        logger.error(f"❌ Weekly digest task failed: {str(e)}")
        return {
            "success": False,
            "error": str(e)
        }
    finally:
        app_db.close()
        marketing_db.close()


# Scheduled tasks using Celery Beat
celery_app.conf.beat_schedule = {
    'check-campaign-alerts-every-15-min': {
        'task': 'ml_analytics.check_campaign_alerts',
        'schedule': 900.0,  # Every 15 minutes (in seconds)
    },
    'send-weekly-digests': {
        'task': 'ml_analytics.send_weekly_digests',
        'schedule': crontab(day_of_week=1, hour=9, minute=0),  # Monday 9 AM
    },
    # Search Term Feedback Loop Tasks (Option B)
    'measure-search-term-recommendations': {
        'task': 'app.workers.search_term_tasks.measure_search_term_recommendations',
        'schedule': crontab(hour=6, minute=0),  # Run daily at 6 AM UTC
    },
    'extract-search-term-learnings': {
        'task': 'app.workers.search_term_learning_tasks.extract_search_term_learnings',
        'schedule': crontab(hour=6, minute=30),  # Run daily at 6:30 AM UTC (after measurement)
        'options': {'expires': 3600}
    },
    'analyze-search-term-success': {
        'task': 'app.workers.search_term_learning_tasks.analyze_search_term_success_rate',
        'schedule': crontab(hour=7, minute=0),  # Run daily at 7:00 AM UTC (after learning extraction)
        'options': {'expires': 3600}
    },
    # Visual Analysis & Ad Grading Tasks
    'daily-visual-analysis-and-grading': {
        'task': 'app.workers.visual_grading_tasks.daily_visual_analysis_and_grading',
        'schedule': crontab(hour=1, minute=0),  # Run daily at 1 AM UTC (before other ML tasks)
        'options': {'expires': 7200}  # 2 hour expiry
    },
    # Copy Learning ML Feedback Loop Tasks
    'collect-copy-performance-daily': {
        'task': 'app.workers.copy_learning_tasks.collect_copy_performance',
        'schedule': crontab(hour=7, minute=30),  # Run daily at 7:30 AM UTC (after other ML tasks)
        'kwargs': {'days': 7},
        'options': {'expires': 3600}  # 1 hour expiry
    },
    'retrain-copy-weights-weekly': {
        'task': 'app.workers.copy_learning_tasks.retrain_copy_weights',
        'schedule': crontab(day_of_week=0, hour=6, minute=0),  # Run weekly on Sunday at 6 AM
        'options': {'expires': 7200}  # 2 hour expiry
    },
    # B.E.N. Eligibility Tasks
    'ben-auto-reverify-census': {
        'task': 'app.workers.ben_eligibility_tasks.auto_reverify_census',
        'schedule': crontab(hour=8, minute=0),  # Run daily at 8 AM - re-verify stale eligibility checks
        'options': {'expires': 3600}
    },
    'ben-check-expiring-coverage': {
        'task': 'app.workers.ben_eligibility_tasks.check_expiring_coverage',
        'schedule': crontab(day_of_week=1, hour=9, minute=0),  # Run weekly on Monday at 9 AM
        'kwargs': {'days_ahead': 30},
        'options': {'expires': 3600}
    },
    # AI Outbound Calling System Tasks
    'outbound-poll-google-sheets': {
        'task': 'app.workers.outbound_calling_tasks.poll_google_sheets',
        'schedule': crontab(minute='*/3'),  # Every 3 minutes
        'options': {'expires': 180}  # 3 minute expiry
    },
    'outbound-process-pending-calls': {
        'task': 'app.workers.outbound_calling_tasks.process_pending_calls',
        'schedule': crontab(minute='*'),  # Every minute
        'kwargs': {'batch_size': 10},
        'options': {'expires': 60}  # 1 minute expiry
    },
    'outbound-process-callbacks': {
        'task': 'app.workers.outbound_calling_tasks.process_callbacks',
        'schedule': crontab(minute='*/5'),  # Every 5 minutes
        'kwargs': {'batch_size': 5},
        'options': {'expires': 300}  # 5 minute expiry
    },
    'outbound-update-daily-stats': {
        'task': 'app.workers.outbound_calling_tasks.update_daily_stats',
        'schedule': crontab(minute=0),  # Every hour at :00
        'options': {'expires': 3600}  # 1 hour expiry
    },
    'outbound-reset-daily-phone-counts': {
        'task': 'app.workers.outbound_calling_tasks.reset_daily_phone_counts',
        'schedule': crontab(hour=5, minute=0),  # 5 AM UTC = Midnight Eastern (winter)
        'options': {'expires': 3600}
    },
    # =========================================================================
    # ACTIVITY MONITORING TASKS
    # =========================================================================
    # Batch insert queued activities every 30 seconds
    'activity-batch-insert': {
        'task': 'app.workers.activity_tasks.batch_insert_activities',
        'schedule': 30.0,  # Every 30 seconds
        'options': {'expires': 30}
    },
    # Generate daily activity report at 1 AM
    'activity-daily-report': {
        'task': 'app.workers.activity_tasks.generate_daily_report',
        'schedule': crontab(hour=1, minute=0),  # Daily at 1 AM
        'options': {'expires': 3600}
    },
    # Cleanup old activity logs weekly on Sunday at 3 AM
    'activity-cleanup-old': {
        'task': 'app.workers.activity_tasks.cleanup_old_activities',
        'schedule': crontab(day_of_week=0, hour=3, minute=0),  # Weekly Sunday 3 AM
        'kwargs': {'retention_days': 90},
        'options': {'expires': 7200}
    },
    # Cleanup old security events monthly (first of month at 4 AM)
    'activity-cleanup-security-events': {
        'task': 'app.workers.activity_tasks.cleanup_old_security_events',
        'schedule': crontab(day_of_month=1, hour=4, minute=0),  # Monthly 1st at 4 AM
        'kwargs': {'retention_days': 365},
        'options': {'expires': 7200}
    },
    # =========================================================================
    # MAC MINI IMESSAGE FLEET TASKS
    # =========================================================================
    # Poll Mac mini devices for incoming messages every 30 seconds
    'mac-mini-poll-messages': {
        'task': 'app.workers.mac_mini_polling_tasks.poll_incoming_messages',
        'schedule': 30.0,  # Every 30 seconds
        'options': {'expires': 30}
    },
    # Health check Mac mini fleet every 60 seconds
    'mac-mini-health-check': {
        'task': 'app.workers.mac_mini_polling_tasks.health_check_fleet',
        'schedule': 60.0,  # Every 60 seconds
        'options': {'expires': 60}
    },
    # Cleanup old health logs daily at 2 AM
    'mac-mini-cleanup-health-logs': {
        'task': 'app.workers.mac_mini_polling_tasks.cleanup_old_health_logs',
        'schedule': crontab(hour=2, minute=0),  # Daily at 2 AM
        'kwargs': {'days_to_keep': 7},
        'options': {'expires': 3600}  # 1 hour expiry
    },
}
