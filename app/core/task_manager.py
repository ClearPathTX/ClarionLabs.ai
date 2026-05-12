from datetime import datetime, timedelta
from typing import Dict, Any
from celery.schedules import crontab
from sqlalchemy import and_

import os
import ssl

from celery import Celery
from loguru import logger

from app.core.config import settings
from app.core.worker_bootstrap import verify_task_modules_importable
from app.db.session import get_db
from app.models.sqlalchemy_models import (
    CampaignAlert, Notification, AdGroupPerformance, UserEmailPreference
)
from app.services.email_service import email_service

INCLUDE_MODULES = [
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
    'app.workers.activity_tasks',
    'app.workers.meta_ml_tasks',
    'app.workers.call_notes_embedding_tasks',
    'app.workers.mac_mini_polling_tasks',
    'app.workers.meta_leads_sync_tasks',
    'app.workers.meta_forms_discovery_tasks',
    'app.workers.ctm_forward_tasks',
    'app.workers.ctm_form_reactors_sync_tasks',
    'app.workers.queue_depth_tasks',
    'app.workers.connection_health_tasks',
    'app.workers.meta_sync_health_tasks',
    'app.workers.learning_quality_tasks',
    'app.workers.insight_digest_tasks',
    'app.workers.trial_tasks',
    'app.workers.org_data_backfill_tasks',
    'app.workers.onboarding_email_tasks',
    'app.workers.demo_tasks',
    'app.workers.meta_leads_webhook_tasks',
    'app.workers.meta_lead_transfer_tasks',
    # Phase 1 scaling plan — CloudWatch custom metric publishers
    'app.workers.db_pool_metrics_tasks',
    'app.workers.http_metrics_tasks',
    'app.workers.task_failure_tasks',
    'app.workers.rep_analytics_tasks',
    # Command Center hero — Clarion-driven dashboard surface (epic 12).
    # session_delta_tasks removed in v2.1.
    'app.workers.state_of_business_tasks',
    'app.workers.clarion_brief_tasks',
    'app.workers.clarion_starter_tasks',
    # Phase 6 — proactive anomaly detection. Hourly business-hours
    # detector that writes Notification rows with notification_type
    # 'anomaly_detected' for the analyst sidebar inbox.
    'app.workers.anomaly_detection_tasks',
    # Phase 7 — workflow multipliers. tick_template_schedules fires
    # every minute and enqueues run_template per due row.
    'app.workers.template_scheduler_tasks',
    # Pulse — weekly per-source takeaways (sf_leads, sf_opps, google_ads,
    # meta_ads × 30d/7d). Drives the Insights & Recommended Actions grid.
    'app.workers.synth_takeaway_tasks',
    # Dialer watchdog — hard-kills stuck calls when a rep's tab dies.
    'app.workers.dialer_watchdog_tasks',
    # CRM import — long-running Salesforce/CSV import jobs (batch queue).
    'app.workers.crm_import_tasks',
    # CRM prospect sync — daily Google Ads call → prospect intake.
    'app.workers.crm_prospect_sync_tasks',
]

# Initialize Celery app
celery_app = Celery(
    'ml_analytics',
    broker=settings.CELERY_BROKER_URL,
    backend=settings.CELERY_RESULT_BACKEND,
    include=INCLUDE_MODULES,
)

# Smoke test: surface import-time failures BEFORE the worker advertises
# itself to the broker. Task modules import `celery_app` to register
# `@celery_app.task` decorators, so this must run AFTER the constructor
# above (otherwise we trip a circular import). It still fires before
# Celery's own deferred autodiscovery, so import-time crashes (e.g. a
# `mkdir` PermissionError in an ML helper) abort the process with a
# single aggregated traceback instead of being buried mid-stdout.
# See app/core/worker_bootstrap.py for the full why.
verify_task_modules_importable(INCLUDE_MODULES, skip=('app.core.task_manager',))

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
    # --- Reliability (Phase 1 scaling plan) ---
    # If a worker crashes mid-task, re-deliver the task to another worker
    # instead of losing it (default is eager ACK → silent loss).
    task_acks_late=True,
    task_reject_on_worker_lost=True,
    # Don't fail startup if Redis is briefly unreachable at boot
    broker_connection_retry_on_startup=True,
    # Results expire after 1h (down from default 1 day) to keep Redis lean
    result_expires=3600,
)

# --- Queue routing (Phase 1 scaling plan) ---
# Three logical queues so long-running batch tasks (digests, ML training,
# embeddings) can't starve real-time dialer/webhook work. Tasks without
# a matching route default to 'celery' (legacy behavior).
#
# IMPORTANT: dialer-adjacent tasks (retries, webhook follow-ups) MUST NOT
# land in 'batch'. The default_queue fallback catches anything unrouted.
celery_config['task_default_queue'] = 'celery'
celery_config['task_routes'] = {
    # --- critical: low-latency dialer + webhook paths ---
    'app.workers.meta_leads_webhook_tasks.*':       {'queue': 'critical'},
    'app.workers.meta_lead_transfer_tasks.*':       {'queue': 'critical'},
    'app.workers.mac_mini_polling_tasks.*':         {'queue': 'critical'},
    'app.workers.dialer_watchdog_tasks.*':          {'queue': 'critical'},
    # --- batch: long-running background work ---
    'app.workers.ml_training_tasks.*':              {'queue': 'batch'},
    'app.workers.meta_ml_tasks.*':                  {'queue': 'batch'},
    'app.workers.visual_grading_tasks.*':           {'queue': 'batch'},
    'app.workers.insight_digest_tasks.*':           {'queue': 'batch'},
    'app.workers.clarion_brief_tasks.*':            {'queue': 'batch'},
    'app.workers.clarion_starter_tasks.*':          {'queue': 'batch'},
    'app.workers.anomaly_detection_tasks.*':        {'queue': 'batch'},
    'app.workers.template_scheduler_tasks.*':       {'queue': 'batch'},
    'app.workers.call_notes_embedding_tasks.*':     {'queue': 'batch'},
    'app.workers.learning_quality_tasks.*':         {'queue': 'batch'},
    'app.workers.search_term_learning_tasks.*':     {'queue': 'batch'},
    'app.workers.change_learning_tasks.*':          {'queue': 'batch'},
    'app.workers.copy_learning_tasks.*':            {'queue': 'batch'},
    'app.workers.fireflies_tasks.*':                {'queue': 'batch'},
    'app.workers.synth_takeaway_tasks.*':           {'queue': 'batch'},
    'app.workers.org_data_backfill_tasks.*':        {'queue': 'batch'},
    # --- cpts: cross-codebase tasks dispatched here, consumed by CPTS-side workers ---
    'saas.salesforce_initial_setup':                {'queue': 'cpts'},
    # Everything else (activity batch, metrics, health checks, meta leads
    # sync, ben eligibility, notifications, etc.) stays on the default queue.
}

# Enable SSL for Redis TLS (ElastiCache) — activates when broker URL uses rediss://
if settings.CELERY_BROKER_URL.startswith("rediss://"):
    celery_config["broker_use_ssl"] = {"ssl_cert_reqs": ssl.CERT_REQUIRED}
    celery_config["redis_backend_use_ssl"] = {"ssl_cert_reqs": ssl.CERT_REQUIRED}

celery_app.conf.update(**celery_config)


def _jitter(base_seconds: float, pct: float = 0.1) -> float:
    """Return base_seconds ± (pct * base) so fixed-interval beat tasks don't
    all fire at :00 and stampede the DB + Redis. Each beat-scheduler restart
    re-randomizes. Use for fixed-interval beat tasks only."""
    import random as _random
    delta = base_seconds * pct
    return base_seconds + _random.uniform(-delta, delta)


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
                # Get latest ad group performance data for campaign
                query = marketing_db.query(AdGroupPerformance)

                if alert.campaign_id:
                    # Specific campaign
                    query = query.filter(AdGroupPerformance.campaign_id == alert.campaign_id)

                # Get most recent data (last 7 days for aggregation)
                cutoff_time = datetime.utcnow() - timedelta(days=7)
                query = query.filter(AdGroupPerformance.date >= cutoff_time)

                campaigns = query.all()

                # Aggregate metrics across all records for this campaign
                if not campaigns:
                    continue

                # Calculate aggregated metrics
                total_clicks = sum(c.clicks or 0 for c in campaigns)
                total_impressions = sum(c.impressions or 0 for c in campaigns)
                total_conversions = sum(c.conversions or 0 for c in campaigns)
                avg_ctr = sum(c.click_through_rate or 0 for c in campaigns) / len(campaigns) if campaigns else 0
                avg_cpc = sum(c.average_cpc or 0 for c in campaigns) / len(campaigns) if campaigns else 0
                avg_roas = sum(c.roas or 0 for c in campaigns) / len(campaigns) if campaigns else 0

                # Calculate estimated cost from cost_micros
                total_cost_micros = sum(c.cost_micros or 0 for c in campaigns)
                estimated_cost = total_cost_micros / 1_000_000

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
                # Get ad group performance data for last 7 days
                campaigns = marketing_db.query(AdGroupPerformance).filter(
                    and_(
                        AdGroupPerformance.date >= start_date,
                        AdGroupPerformance.date <= end_date
                    )
                ).all()

                # Calculate summary metrics
                total_clicks = sum(c.clicks or 0 for c in campaigns)
                total_cost_micros = sum(c.cost_micros or 0 for c in campaigns)
                total_spend = total_cost_micros / 1_000_000
                total_conversions = sum(c.conversions or 0 for c in campaigns)
                avg_roas = sum(c.roas or 0 for c in campaigns) / len(campaigns) if campaigns else 0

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
    # =========================================================================
    # RECOMMENDATION & ML TRAINING TASKS
    # =========================================================================
    'measure-recommendation-outcomes': {
        'task': 'app.workers.recommendation_tasks.measure_recommendation_outcomes',
        'schedule': crontab(hour=3, minute=0),  # Run daily at 3 AM
    },
    'measure-manual-actions': {
        'task': 'app.workers.manual_action_tasks.measure_pending_manual_actions',
        'schedule': crontab(hour=4, minute=0),  # Run daily at 4 AM
    },
    'retrain-ml-models': {
        'task': 'app.workers.ml_training_tasks.retrain_ml_models',
        'schedule': crontab(hour=2, minute=0, day_of_week=0),  # Run weekly on Sunday at 2 AM
    },
    'learn-from-feedback': {
        'task': 'app.workers.ml_training_tasks.learn_from_feedback',
        'schedule': crontab(hour=5, minute=0),  # Run daily at 5 AM
    },
    'link-recommendations-to-changes': {
        'task': 'app.workers.ml_training_tasks.link_recs_to_changes',
        'schedule': crontab(hour=3, minute=15),  # Run daily at 3:15 AM (after outcome measurement)
    },
    'retrain-with-feedback': {
        'task': 'app.workers.ml_training_tasks.retrain_with_feedback',
        'schedule': crontab(day_of_week=0, hour=5, minute=0),  # Run weekly on Sunday at 5:00 AM
    },
    # =========================================================================
    # CHANGE LEARNING TASKS
    # =========================================================================
    'extract-change-learnings': {
        'task': 'app.workers.change_learning_tasks.extract_change_learnings',
        'schedule': crontab(hour=4, minute=0),  # Run daily at 4:00 AM (after linkage)
    },
    'analyze-recommendation-success': {
        'task': 'app.workers.change_learning_tasks.analyze_recommendation_success_rate',
        'schedule': crontab(hour=4, minute=30),  # Run daily at 4:30 AM (after learning extraction)
    },
    # =========================================================================
    # SEARCH TERM TASKS
    # =========================================================================
    'optimize-search-terms-weekly': {
        'task': 'app.workers.search_term_tasks.optimize_search_terms_weekly',
        'schedule': crontab(day_of_week=6, hour=2, minute=30),  # Run weekly on Saturday at 2:30 AM
    },
    'analyze-search-term-trends': {
        'task': 'app.workers.search_term_tasks.analyze_search_term_trends',
        'schedule': crontab(day_of_week=0, hour=3, minute=0),  # Run weekly on Sunday at 3 AM
    },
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
    # =========================================================================
    # FIREFLIES SYNC
    # =========================================================================
    'sync-fireflies-daily': {
        'task': 'app.workers.fireflies_tasks.sync_fireflies_for_all_users',
        'schedule': crontab(hour=18, minute=0),  # Run daily at 6 PM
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
    # =========================================================================
    # ACTIVITY MONITORING TASKS
    # =========================================================================
    # Batch insert queued activities every ~30 seconds (with jitter so
    # high-frequency tasks don't all fire at :00 and stampede DB + Redis)
    'activity-batch-insert': {
        'task': 'app.workers.activity_tasks.batch_insert_activities',
        'schedule': _jitter(30.0),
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
    # Poll Mac mini devices for incoming messages every ~30 seconds
    'mac-mini-poll-messages': {
        'task': 'app.workers.mac_mini_polling_tasks.poll_incoming_messages',
        'schedule': _jitter(30.0),
        'options': {'expires': 30}
    },
    # Health check Mac mini fleet every ~60 seconds
    'mac-mini-health-check': {
        'task': 'app.workers.mac_mini_polling_tasks.health_check_fleet',
        'schedule': _jitter(60.0),
        'options': {'expires': 60}
    },
    # Cleanup old health logs daily at 2 AM
    'mac-mini-cleanup-health-logs': {
        'task': 'app.workers.mac_mini_polling_tasks.cleanup_old_health_logs',
        'schedule': crontab(hour=2, minute=0),  # Daily at 2 AM
        'kwargs': {'days_to_keep': 7},
        'options': {'expires': 3600}  # 1 hour expiry
    },
    # Catch up welcome messages for leads from any source every 15 minutes.
    # Idempotent — only queues leads with welcome_message_sent_at IS NULL.
    'mac-mini-catchup-welcome-messages': {
        'task': 'app.workers.mac_mini_polling_tasks.catchup_welcome_messages',
        'schedule': crontab(minute='*/15'),
        'options': {'expires': 600},
    },
    # =========================================================================
    # META ADS ML TASKS
    # =========================================================================
    # Retrain all Meta ML models weekly on Sunday at 1:30 AM
    'retrain-meta-ml-models-weekly': {
        'task': 'retrain_all_meta_models',
        'schedule': crontab(day_of_week=0, hour=1, minute=30),  # Weekly Sunday 1:30 AM
        'kwargs': {'lookback_days': 120},
        'options': {'expires': 7200}  # 2 hour expiry
    },
    # Daily anomaly check for all Meta Ads accounts at 10 AM
    'meta-daily-anomaly-check': {
        'task': 'check_meta_anomalies_daily',
        'schedule': crontab(hour=10, minute=0),  # Daily at 10 AM
        'options': {'expires': 3600}  # 1 hour expiry
    },
    # =========================================================================
    # CALL NOTES RAG/EMBEDDING TASKS
    # =========================================================================
    # Daily embedding of new call notes at 7 AM
    'embed-new-call-notes-daily': {
        'task': 'app.workers.call_notes_embedding_tasks.embed_new_call_notes_daily',
        'schedule': crontab(hour=7, minute=0),  # Daily at 7 AM
        'options': {'expires': 3600}  # 1 hour expiry
    },
    # =========================================================================
    # META LEAD ADS SYNC (replaces EC2 cron job)
    # =========================================================================
    # Sync leads from Meta Lead Ads every ~3 minutes (page/form discovery cached 30 min)
    'meta-leads-sync': {
        'task': 'app.workers.meta_leads_sync_tasks.sync_meta_leads',
        'schedule': _jitter(180.0),
        'kwargs': {'days_back': 3},
        'options': {'expires': 160}  # Expire before next run
    },
    # Discover Meta lead forms hourly (populates meta_lead_forms for settings UI)
    'meta-forms-discovery': {
        'task': 'app.workers.meta_forms_discovery_tasks.discover_meta_lead_forms',
        'schedule': crontab(minute=17),  # Hourly at :17
        'options': {'expires': 3000}
    },
    # Sync CTM FormReactor list daily (populates ctm_form_reactors picker)
    'ctm-form-reactors-sync': {
        'task': 'app.workers.ctm_form_reactors_sync_tasks.sync_ctm_form_reactors',
        'schedule': crontab(hour=3, minute=23),  # Daily ~3:23 AM UTC
        'options': {'expires': 3600}
    },
    # =========================================================================
    # QUEUE DEPTH MONITORING (CloudWatch custom metric for auto-scaling)
    # =========================================================================
    'publish-queue-depth': {
        'task': 'app.workers.queue_depth_tasks.publish_queue_depth',
        'schedule': _jitter(60.0),
        'options': {'expires': 55}
    },
    # =========================================================================
    # DB POOL METRICS (CloudWatch custom metric — Phase 1 scaling plan)
    # Feeds the clearpath-db-pool-exhaustion alarm and the backend step-
    # scaling policy that scales out on DB pressure before the pool breaks.
    # =========================================================================
    'publish-db-pool-metrics': {
        'task': 'app.workers.db_pool_metrics_tasks.publish_db_pool_metrics',
        'schedule': _jitter(60.0),
        'options': {'expires': 55}
    },
    # =========================================================================
    # HTTP METRICS (CloudWatch custom metric — Phase 1 scaling plan)
    # =========================================================================
    'publish-http-metrics': {
        'task': 'app.workers.http_metrics_tasks.publish_http_metrics',
        'schedule': _jitter(60.0),
        'options': {'expires': 55}
    },
    # =========================================================================
    # CELERY TASK FAILURE METRICS (CloudWatch — Phase 1 scaling plan)
    # =========================================================================
    'publish-task-failure-metrics': {
        'task': 'app.workers.task_failure_tasks.publish_task_failure_metrics',
        'schedule': _jitter(60.0),
        'options': {'expires': 55}
    },
    # =========================================================================
    # AI ANALYST INSIGHT DIGESTS
    # =========================================================================
    # Pulse Key Takeaways — split by horizon so cadence matches purpose.
    # See docs/SESSION_NOTES_2026-05-11_analyst_v3.md (Phase 6 fold-in) for
    # rationale. Anomalies detected by `detect_anomalies` are folded into
    # the data blob both tasks send to Clarion via the shared
    # `format_recent_anomalies` helper in app/services/anomaly_signals.py.
    #
    # 7-day takeaway → weekly Monday 04:30 UTC. The 7d window is the
    # tactical horizon ("this week vs last week"); weekly matches when
    # operators naturally re-plan tactics. Stays before the 06:00 digest
    # so digests can still reference fresh takeaways.
    'weekly-synth-takeaways-7d': {
        'task': 'app.workers.synth_takeaway_tasks.generate_synth_takeaways_7d',
        'schedule': crontab(day_of_week=1, hour=4, minute=30),
        'options': {'expires': 7200},
    },
    # 30-day takeaway → monthly on the 1st at 05:00 UTC. The 30d window is
    # the strategic horizon; daily/weekly refresh would surface noise, not
    # signal. Decision-makers don't reset strategy every week.
    'monthly-synth-takeaways-30d': {
        'task': 'app.workers.synth_takeaway_tasks.generate_synth_takeaways_30d',
        'schedule': crontab(day_of_month=1, hour=5, minute=0),
        'options': {'expires': 7200},
    },
    'weekly-insight-digest': {
        'task': 'app.workers.insight_digest_tasks.generate_weekly_digests',
        'schedule': crontab(day_of_week=1, hour=7, minute=0),  # Monday 7 AM UTC
        'options': {'expires': 7200}
    },
    # =========================================================================
    # ML LEARNING QUALITY EVALUATION
    # =========================================================================
    'evaluate-learning-quality': {
        'task': 'app.workers.learning_quality_tasks.evaluate_learning_quality',
        'schedule': crontab(day_of_week=0, hour=6, minute=15),  # Weekly Sunday 6:15 AM
        'options': {'expires': 3600}
    },
    # =========================================================================
    # CONNECTION HEALTH MONITORING
    # =========================================================================
    'check-connection-health': {
        'task': 'app.workers.connection_health_tasks.check_all_connections',
        'schedule': crontab(hour='*/6', minute=15),  # Every 6 hours at :15
        'options': {'expires': 3600}
    },
    'notify-failing-connections': {
        'task': 'app.workers.connection_health_tasks.notify_failing_connections',
        'schedule': crontab(hour=9, minute=0),  # Daily at 9 AM UTC
        'options': {'expires': 3600}
    },
    # =========================================================================
    # META LEADS SYNC HEALTH MONITORING
    # =========================================================================
    'check-meta-sync-health': {
        'task': 'app.workers.meta_sync_health_tasks.check_meta_sync_health',
        'schedule': crontab(minute='*/15'),
        'options': {'expires': 600}
    },
    # =========================================================================
    # TRIAL ENFORCEMENT
    # =========================================================================
    'check-trial-expirations': {
        'task': 'check_trial_expirations',
        'schedule': crontab(hour=8, minute=0),  # Daily at 8 AM UTC
        'options': {'expires': 3600}
    },
    'send-trial-reminders': {
        'task': 'send_trial_reminders',
        'schedule': crontab(hour=8, minute=30),  # Daily at 8:30 AM UTC
        'options': {'expires': 3600}
    },
    # =========================================================================
    # ONBOARDING EMAIL DRIP SEQUENCE
    # =========================================================================
    'process-onboarding-drip-emails': {
        'task': 'process_onboarding_drip_emails',
        'schedule': crontab(hour=9, minute=0),  # Daily at 9 AM UTC
        'options': {'expires': 3600}
    },
    # =========================================================================
    # DEMO DATA RESET
    # =========================================================================
    'reset-demo-data-daily': {
        'task': 'app.workers.demo_tasks.reset_demo_data_task',
        'schedule': crontab(hour=3, minute=30),
        'options': {'expires': 3600}
    },
    # =========================================================================
    # ORG DATA BACKFILL
    # =========================================================================
    'retag-sentinel-campaign-performance': {
        'task': 'app.workers.org_data_backfill_tasks.retag_sentinel_campaign_performance',
        'schedule': crontab(hour='*/6', minute=45),
        'options': {'expires': 3600}
    },
    # =========================================================================
    # SF LEAD TRANSFER (Meta leads → tenant orgs)
    # =========================================================================
    'transfer-sf-leads-to-tenant-orgs': {
        'task': 'app.workers.meta_lead_transfer_tasks.sync_all_sf_lead_transfers',
        'schedule': crontab(minute='*/15'),
        'options': {'expires': 600}
    },
    # =========================================================================
    # DIALER CALL-ATTEMPT FINALIZER
    # Recovers rows stuck at outcome=NULL (dropped webhook, cross-instance race,
    # silent analytics exception). Queries Twilio REST to get the real state.
    # =========================================================================
    'finalize-pending-call-attempts': {
        'task': 'app.workers.rep_analytics_tasks.finalize_pending_call_attempts',
        'schedule': crontab(minute='*/15'),
        'options': {'expires': 600}
    },
    # Nightly rebuild of rep_daily_stats from dialer_call_attempts — absorbs
    # whatever the finalizer recovered during the day.
    'recalculate-daily-stats': {
        'task': 'recalculate_daily_stats',
        'schedule': crontab(hour=2, minute=15),
        'options': {'expires': 3600}
    },
    # =========================================================================
    # COMMAND CENTER HERO — Clarion-driven dashboard surface (epic 12)
    # Four background tasks pre-compute everything the new hero renders so
    # page loads only ever read (no live LLM/SQL aggregates). Mirror of the
    # entries in app/workers/celery_app.py — keep the two in sync.
    # =========================================================================
    'refresh-state-of-business': {
        'task': 'app.workers.state_of_business_tasks.refresh_state_of_business_cache',
        'schedule': crontab(minute='*/15'),
        'options': {'expires': 900}
    },
    # v2.3: per-module daily briefs (Meta / Google / CTM). Drives the
    # status dot + inline headline metric on each module's launcher card.
    'generate-module-briefs': {
        'task': 'app.workers.clarion_brief_tasks.generate_module_briefs',
        'schedule': crontab(hour=3, minute=30),
        'options': {'expires': 7200}
    },
    'generate-clarion-starters': {
        'task': 'app.workers.clarion_starter_tasks.generate_clarion_starters',
        'schedule': crontab(hour=4, minute=0),
        'options': {'expires': 7200}
    },
    # Phase 6 — proactive anomaly detection (daily at 03:15 UTC, just
    # before the 03:30 daily brief generator). Hourly scanning made no
    # sense given upstream data only refreshes 1-2x/day; the once-daily
    # cadence covers the same surface at 1/8 the compute cost. The
    # `clarion_brief_tasks` and `synth_takeaway_tasks` workers both call
    # `format_recent_anomalies` to fold the day's anomalies into the
    # Clarion-facing data blobs for their respective surfaces.
    'detect-anomalies-daily': {
        'task': 'app.workers.anomaly_detection_tasks.detect_anomalies',
        'schedule': crontab(hour=3, minute=15),
        'options': {'expires': 3000}
    },
    # Phase 7 — workflow multipliers. tick_template_schedules fires every
    # minute, picks up template_schedules rows whose next_run_at has passed,
    # and enqueues per-row run_template. The minute cadence is the polling
    # interval — actual firings respect each schedule's cadence + user TZ
    # + quiet_hours. expires=50 so a missed tick never stacks.
    'tick-template-schedules-every-minute': {
        'task': 'app.workers.template_scheduler_tasks.tick_template_schedules',
        'schedule': crontab(),  # every minute
        'options': {'expires': 50}
    },
    # =========================================================================
    # DIALER WATCHDOG — hard-kills calls when the rep's browser stalls
    # while `awaiting_decision=True`. The dialing loop's CLIENT_STALL recovery
    # fires at 75s, but the in-flight Twilio leg keeps ringing/voicemailing
    # until then; this fires every 15s so the call is dropped within ~30-45s
    # of the tab dying.
    # =========================================================================
    'dialer-watchdog-kill-stuck-calls': {
        'task': 'app.workers.dialer_watchdog_tasks.kill_stuck_calls',
        'schedule': _jitter(15.0),
        'options': {'expires': 14}
    },
    # =========================================================================
    # CRM PROSPECT SYNC — Google Ads calls → prospects (universal intake)
    # =========================================================================
    'crm-prospect-sync-all-orgs': {
        'task': 'crm_prospect_sync_all_orgs',
        'schedule': crontab(hour=4, minute=15),
        'options': {'expires': 3600}
    },
}
