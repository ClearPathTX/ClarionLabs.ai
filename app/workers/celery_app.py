"""
Celery application configuration.

NOTE: This file is a secondary Celery app that is NOT used by the live
prod worker/beat. ECS tasks run `celery -A app.worker ...` which resolves
to `app.core.task_manager.celery_app`. The Phase 1 scaling config
(task_acks_late, task_routes, beat jitter, publish-*-metrics beat entries)
lives in both files — this one is kept in sync so local dev + future
consolidation have the same intended config.
"""
import random
import ssl

from celery import Celery
from celery.schedules import crontab
from app.core.config import settings
from app.core.sentry_config import init_sentry
from app.core.worker_bootstrap import verify_task_modules_importable


def _jitter(base_seconds: float, pct: float = 0.1) -> float:
    """Return base_seconds ± (pct * base) so 60s-aligned beat tasks don't all
    fire at :00 and stampede the DB + Redis. Each beat-scheduler restart
    re-randomizes. Use for fixed-interval beat tasks only."""
    delta = base_seconds * pct
    return base_seconds + random.uniform(-delta, delta)

# Initialize Sentry for worker processes
init_sentry()

INCLUDE_MODULES = [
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
    'app.workers.meta_leads_webhook_tasks',
    'app.workers.meta_forms_discovery_tasks',
    'app.workers.ctm_forward_tasks',
    'app.workers.connection_health_tasks',
    'app.workers.ctm_webhook_health_tasks',
    'app.workers.meta_leads_health_tasks',
    'app.workers.meta_sync_health_tasks',
    'app.workers.meta_change_events_health_tasks',
    'app.workers.meta_change_events_proactive_tasks',
    'app.workers.insight_digest_tasks',
    'app.workers.synth_takeaway_tasks',
    # Phase 4 Track A — analyst thread memory (per-message embed +
    # 1-sentence Haiku summary, debounced backfill every 5 min).
    'app.workers.thread_memory_tasks',
    # Phase 4 Track B — rolling per-project memory + recurring topic
    # detection. Sonnet 4.6 for the rolling summary, Haiku 4.5 for
    # topic labels. Nightly orchestrator queues per-project workers.
    'app.workers.project_memory_tasks',
    'app.workers.queue_depth_tasks',
    # Epic 11 ops hardening, Item 1: probe MAX(write_timestamp) for the
    # 6 silent-failure-prone tables every 30 min and publish staleness
    # age (seconds) to CloudWatch. Alarms fire on threshold > 2× the
    # source task's expected interval.
    'app.workers.staleness_probe_tasks',
    'app.workers.trial_tasks',
    'app.workers.org_data_backfill_tasks',
    'app.workers.onboarding_email_tasks',
    'app.workers.data_validation_tasks',
    'app.workers.http_metrics_tasks',
    'app.workers.task_failure_tasks',
    'app.workers.db_pool_metrics_tasks',
    'app.workers.gdpr_tasks',
    'app.workers.meta_lead_transfer_tasks',
    'app.workers.ctm_call_transfer_tasks',
    'app.workers.crm_notification_tasks',
    'app.workers.rep_analytics_tasks',
    'app.workers.crm_prospect_sync_tasks',
    # One-shot backfills for CRM search columns (migration 216 +). Re-runnable
    # and idempotent; included here so the worker image bakes the task list
    # at build time per the CLAUDE.md gotcha about silent "task X is dead!"
    # findings when a task module is added without rebuilding the image.
    'app.workers.crm_search_backfill_tasks',
    # Command Center hero — Clarion-driven dashboard surface (epic 12).
    # session_delta_tasks removed in v2.1 (the "since you were last here"
    # strip was dropped from the hero layout).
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
    # Dialer watchdog — hard-kills stuck calls when a rep's tab dies
    # while awaiting_decision=True.
    'app.workers.dialer_watchdog_tasks',
    # Schedule module — publish fanout, daily reminders, template auto-expand.
    'app.workers.schedule_tasks',
    # Salesforce ↔ Clarion bidirectional sync (Phase 2 — migration 226).
    # Reads from organization_salesforce_* mirror tables and UPSERTs into
    # crm_enhancement / crm_contacts on a 15-minute beat. See module
    # docstring for the fill-blanks conflict policy.
    'app.workers.salesforce_to_crm_sync_tasks',
    # Salesforce write-back — pushes Clarion edits back to SF via the
    # OAuth functions in app/services/salesforce_service.py. Triggered
    # by SQLAlchemy after_update event listeners on CRMEnhancement.
    'app.workers.salesforce_writeback_tasks',
]

# Create Celery app
celery_app = Celery(
    'clearpath_ml',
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
verify_task_modules_importable(INCLUDE_MODULES)

# Celery configuration
celery_config = {
    'task_serializer': 'json',
    'accept_content': ['json'],
    'result_serializer': 'json',
    'timezone': 'UTC',
    'enable_utc': True,
    'task_track_started': True,
    'task_time_limit': 30 * 60,  # 30 minutes max
    'task_soft_time_limit': 25 * 60,  # 25 minutes soft limit

    # --- Reliability (Phase 1 scaling plan) ---
    # If a worker crashes mid-task, re-deliver the task to another worker
    # instead of losing it (default is eager ACK → silent loss).
    'task_acks_late': True,
    'task_reject_on_worker_lost': True,
    # Fair dispatch: each worker takes exactly one task at a time. Prevents
    # long-running batch tasks from monopolizing a worker's prefetch slots
    # while short critical tasks queue up.
    'worker_prefetch_multiplier': 1,
    # Don't fail startup if Redis is briefly unreachable at boot
    'broker_connection_retry_on_startup': True,
    # Results expire after 1h (down from default 1 day) to keep Redis lean
    'result_expires': 3600,
}

# --- Queue routing (Phase 1 scaling plan) ---
# Three queues with separate worker pools so long-running batch tasks
# (digests, ML training, embeddings) can't starve real-time dialer/webhook
# work. Tasks without a matching route default to 'celery' (legacy).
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
    'app.workers.search_term_learning_tasks.*':     {'queue': 'batch'},
    'app.workers.change_learning_tasks.*':          {'queue': 'batch'},
    'app.workers.copy_learning_tasks.*':            {'queue': 'batch'},
    'app.workers.fireflies_tasks.*':                {'queue': 'batch'},
    'app.workers.ctm_call_transfer_tasks.*':        {'queue': 'batch'},
    'app.workers.synth_takeaway_tasks.*':           {'queue': 'batch'},
    'app.workers.thread_memory_tasks.*':            {'queue': 'batch'},
    'app.workers.project_memory_tasks.*':           {'queue': 'batch'},
    'app.workers.org_data_backfill_tasks.*':        {'queue': 'batch'},
    'app.workers.schedule_tasks.*':                 {'queue': 'batch'},
    'app.workers.salesforce_to_crm_sync_tasks.*':   {'queue': 'batch'},
    'app.workers.salesforce_writeback_tasks.*':     {'queue': 'batch'},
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

# Scheduled tasks
celery_app.conf.beat_schedule = {
    'measure-recommendation-outcomes': {
        'task': 'app.workers.recommendation_tasks.measure_recommendation_outcomes',
        'schedule': crontab(hour=3, minute=0),  # Run daily at 3 AM
    },
    'measure-group-outcomes': {
        'task': 'app.workers.recommendation_tasks.measure_group_outcomes',
        'schedule': crontab(hour=3, minute=5),  # Run daily at 3:05 AM (after individual measurement)
        'options': {'expires': 3600}
    },
    'measure-manual-actions': {
        'task': 'app.workers.manual_action_tasks.measure_pending_manual_actions',
        'schedule': crontab(hour=4, minute=0),  # Run daily at 4 AM
    },
    'retrain-ml-models': {
        'task': 'app.workers.ml_training_tasks.retrain_ml_models',
        'schedule': crontab(hour=2, minute=0, day_of_week=0),  # Run weekly on Sunday at 2 AM
    },
    'optimize-search-terms-weekly': {
        'task': 'app.workers.search_term_tasks.optimize_search_terms_weekly',
        'schedule': crontab(day_of_week=6, hour=2, minute=30),  # Run weekly on Sunday at 2:30 AM
    },
    'measure-search-term-recommendations': {
        'task': 'app.workers.search_term_tasks.measure_search_term_recommendations',
        'schedule': crontab(hour=6, minute=0),  # Run daily at 6 AM
    },
    'extract-search-term-learnings': {
        'task': 'app.workers.search_term_learning_tasks.extract_search_term_learnings',
        'schedule': crontab(hour=6, minute=30),  # Run daily at 6:30 AM (after measurement at 6 AM)
        'options': {'expires': 3600}
    },
    'sync-fireflies-daily': {
        'task': 'app.workers.fireflies_tasks.sync_fireflies_for_all_users',
        'schedule': crontab(hour=18, minute=0),  # Run daily at 6 PM
    },
    'link-recommendations-to-changes': {
        'task': 'app.workers.ml_training_tasks.link_recs_to_changes',
        'schedule': crontab(hour=3, minute=15),  # Run daily at 3:15 AM (after outcome measurement)
    },
    'extract-change-learnings': {
        'task': 'app.workers.change_learning_tasks.extract_change_learnings',
        'schedule': crontab(hour=4, minute=0),  # Run daily at 4:00 AM (after linkage)
    },
    # B.E.N. Eligibility Tasks
    # auto_reverify_census REMOVED 2026-05-26 — was re-running 270/271
    # against Stedi for stale patients without rep authorization. Task code
    # deleted entirely so it can't be re-enabled by accident.
    # ben-check-expiring-coverage REMOVED 2026-06-04 — weekly coverage-lapse
    # alert retired at the team's request; task function deleted too.
    # Quarterly BCBS alpha-prefix maintenance (ClickUp 86e1g2x35): self-heal the
    # canonical seed, surface learned→canonical promotion candidates, and report
    # (never auto-apply) external public-source additions for human review.
    'ben-refresh-bcbs-prefix-mappings': {
        'task': 'app.workers.ben_eligibility_tasks.refresh_bcbs_prefix_mappings',
        'schedule': crontab(month_of_year='1,4,7,10', day_of_month=1, hour=4, minute=0),
        'options': {'expires': 86400}
    },
    # Visual Analysis & Ad Grading Tasks
    'daily-visual-analysis-and-grading': {
        'task': 'app.workers.visual_grading_tasks.daily_visual_analysis_and_grading',
        'schedule': crontab(hour=1, minute=0),  # Run daily at 1 AM (before other ML tasks)
        'options': {'expires': 7200}  # 2 hour expiry
    },
    # Copy Learning ML Feedback Loop Tasks — beat entries deactivated per
    # ticket 86e1bpkqu (audit DEFER bucket). Task code + service code +
    # tables (copy_generation_log, copy_pattern_weights) are intact and
    # importable; the AI copy generation feature that feeds copy_generation_log
    # is dormant, so the daily collector and weekly retrainer were running
    # against an empty table. Restore by re-adding the two beat entries when
    # the copy-generation UI ships and rows start flowing.

    # =========================================================================
    # SALESFORCE ↔ CLARION BIDIRECTIONAL SYNC (Phase 2 — migration 226)
    # =========================================================================
    # Incremental sync every 15 minutes. Reads SF mirror tables, UPSERTs
    # into crm_enhancement / crm_contacts with fill-blanks conflict
    # policy. See app/workers/salesforce_to_crm_sync_tasks.py.
    'salesforce-sync-incremental': {
        'task': 'app.workers.salesforce_to_crm_sync_tasks.sync_all_orgs_with_salesforce',
        'schedule': crontab(minute='*/15'),
        'options': {'expires': 600},
    },
    # Daily full reconcile at 03:30 — catches rows the incremental
    # missed (mass updates without per-row last_modified bumps).
    'salesforce-sync-full-reconcile': {
        'task': 'app.workers.salesforce_to_crm_sync_tasks.full_reconcile_all_orgs',
        'schedule': crontab(hour=3, minute=30),
        'options': {'expires': 3600},
    },

    # =========================================================================
    # ACTIVITY MONITORING TASKS
    # =========================================================================
    # Batch insert queued activities every 30 seconds
    'activity-batch-insert': {
        'task': 'app.workers.activity_tasks.batch_insert_activities',
        'schedule': _jitter(30.0),  # ~30s with jitter to avoid :00 stampede
        'options': {'expires': 30}
    },
    # Generate daily activity report at 1 AM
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
    # Back-fill actual lead outcomes into ml_predictions_log for A/B test significance
    'backfill-ml-prediction-actuals': {
        'task': 'backfill_ml_prediction_actuals',
        'schedule': crontab(hour=5, minute=30),  # Daily at 5:30 AM (after data sync)
        'kwargs': {'observation_days': 7, 'batch_size': 500},
        'options': {'expires': 3600}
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
    # MAC MINI IMESSAGE FLEET TASKS
    # =========================================================================
    # Poll Mac mini devices for incoming messages every 30 seconds
    'mac-mini-poll-messages': {
        'task': 'app.workers.mac_mini_polling_tasks.poll_incoming_messages',
        'schedule': _jitter(30.0),  # ~30s with jitter
        'options': {'expires': 30}
    },
    # Health check Mac mini fleet every 60 seconds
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
    # META LEAD ADS SYNC (replaces EC2 cron job)
    # =========================================================================
    # Sync leads from Meta Lead Ads every 3 minutes (page/form discovery cached 30 min)
    'meta-leads-sync': {
        'task': 'app.workers.meta_leads_sync_tasks.sync_meta_leads',
        'schedule': 180.0,  # Every 3 minutes
        'kwargs': {'days_back': 3},
        'options': {'expires': 160}  # Expire before next run
    },
    # Discover lead-forms per connected Meta page every hour (populates meta_lead_forms)
    'meta-forms-discovery': {
        'task': 'app.workers.meta_forms_discovery_tasks.discover_meta_lead_forms',
        'schedule': crontab(minute=17),  # Hourly at :17 to avoid clustering on the hour
        'options': {'expires': 3000}  # Expire before next run
    },
    # Pipeline-freshness monitor for meta_ads_change_events. The WRITER
    # lives in the Meta Ads Pipeline repo; this task only observes
    # max(synced_at) per org and notifies admins when the writer goes
    # silent past STALE_HOURS. Hourly at :37 to stagger from other hourly
    # tasks. See app/workers/meta_change_events_health_tasks.py.
    'meta-change-events-freshness': {
        'task': 'app.workers.meta_change_events_health_tasks.check_change_events_freshness',
        'schedule': crontab(minute=37),
        'options': {'expires': 3000}
    },
    # Tier 8a — weekly digest of high-impact Meta changes per org.
    # Monday 7 AM UTC matches the existing insight-digest cadence so admins
    # get all weekly summaries in one batch.
    'meta-change-events-weekly-digest': {
        'task': 'app.workers.meta_change_events_proactive_tasks.send_weekly_change_digest',
        'schedule': crontab(day_of_week=1, hour=7, minute=15),
        'options': {'expires': 7200}
    },
    # Tier 8b — daily smart alerts when a high-confidence pre/post move
    # crosses CPL ±25% or ±5 leads. Cooldown is per (admin, event_id) so we
    # don't re-fire across daily runs.
    'meta-change-events-smart-alerts': {
        'task': 'app.workers.meta_change_events_proactive_tasks.fire_smart_alerts',
        'schedule': crontab(hour=8, minute=0),  # daily 8 AM UTC
        'options': {'expires': 3600}
    },
    # =========================================================================
    # AI ANALYST INSIGHT DIGESTS
    # =========================================================================
    # Weekly performance digest for all active organizations (Monday 7 AM UTC)
    'weekly-insight-digest': {
        'task': 'app.workers.insight_digest_tasks.generate_weekly_digests',
        'schedule': crontab(day_of_week=1, hour=7, minute=0),  # Monday 7 AM UTC
        'options': {'expires': 7200}  # 2 hour expiry
    },
    # Pulse Key Takeaways — split by horizon so cadence matches purpose.
    # See docs/SESSION_NOTES_2026-05-11_analyst_v3.md (Phase 6 fold-in)
    # for the rationale. Anomalies detected by `detect_anomalies` are
    # folded into the data blob both tasks send to Clarion via the
    # shared `format_recent_anomalies` helper.
    #
    # 7-day takeaway → weekly Monday 04:30 UTC. The 7d window is the
    # tactical horizon ("this week vs last week"); weekly matches when
    # operators naturally re-plan tactics.
    'weekly-synth-takeaways-7d': {
        'task': 'app.workers.synth_takeaway_tasks.generate_synth_takeaways_7d',
        'schedule': crontab(day_of_week=1, hour=4, minute=30),
        'options': {'expires': 7200},
    },
    # 30-day takeaway → monthly on the 1st at 05:00 UTC. The 30d window is
    # the strategic horizon; daily refresh would surface noise, not signal.
    'monthly-synth-takeaways-30d': {
        'task': 'app.workers.synth_takeaway_tasks.generate_synth_takeaways_30d',
        'schedule': crontab(day_of_month=1, hour=5, minute=0),
        'options': {'expires': 7200},
    },
    # Phase 4 Track A — analyst thread-memory backfill. Walks recent
    # assistant messages without an embedding/summary and queues per-
    # message workers. 5-minute cadence acts as a debounce so a
    # fast-moving conversation doesn't get summarized after every turn.
    'analyst-thread-memory-backfill': {
        'task': 'app.workers.thread_memory_tasks.backfill_pending_thread_memory',
        'schedule': crontab(minute='*/5'),  # every 5 minutes
        'options': {'expires': 300}  # 5min expiry — next tick supersedes
    },
    # Phase 4 Track B — rolling project memory + recurring topic detection.
    # Walks every project with new activity since its last refresh and
    # queues per-project workers. Nightly at 4:30 AM UTC. Sonnet 4.6 for
    # the rolling summary, Haiku 4.5 for the topic labels.
    'nightly-project-memory': {
        'task': 'app.workers.project_memory_tasks.refresh_all_active_projects',
        'schedule': crontab(hour=4, minute=30),
        'options': {'expires': 7200}  # 2h expiry
    },
    # =========================================================================
    # ML LEARNING QUALITY EVALUATION (Phase 6 — Task 6.1)
    # =========================================================================
    # Weekly quality check: compares acceptance rate + impact scores week-over-week.
    # Runs Sunday 6:15 AM (after Stage 3 retraining at 5 AM, after copy weights at 6 AM).
    # =========================================================================
    # CONNECTION HEALTH MONITORING (Phase 7)
    # =========================================================================
    # Check all org connections for stale/failing/warning states every 6 hours
    'check-connection-health': {
        'task': 'app.workers.connection_health_tasks.check_all_connections',
        'schedule': crontab(hour='*/6', minute=15),  # Every 6 hours at :15
        'options': {'expires': 3600}  # 1 hour expiry
    },
    # Daily summary notification to org admins about failing connections
    'notify-failing-connections': {
        'task': 'app.workers.connection_health_tasks.notify_failing_connections',
        'schedule': crontab(hour=9, minute=0),  # Daily at 9 AM UTC
        'options': {'expires': 3600}
    },
    # Probe Meta Leads Access assignment (Business Manager step) every 6h.
    # Detects orgs whose admin hasn't assigned ClarionLabs as a CRM in
    # Business Settings → Integrations → Leads Access — webhook subscription
    # alone is necessary but not sufficient for lead delivery.
    'probe-meta-leads-access': {
        'task': 'app.workers.meta_leads_health_tasks.probe_meta_leads_access',
        'schedule': crontab(hour='*/6', minute=25),  # 6h, offset from :15
        'options': {'expires': 3600}
    },
    # =========================================================================
    # META LEADS SYNC HEALTH MONITORING
    # =========================================================================
    # Check that the meta leads sync cron is running (every 15 minutes)
    'check-meta-sync-health': {
        'task': 'app.workers.meta_sync_health_tasks.check_meta_sync_health',
        'schedule': crontab(minute='*/15'),
        'options': {'expires': 600}
    },
    # =========================================================================
    # CTM WEBHOOK INGESTION HEALTH MONITORING
    # =========================================================================
    # Inbound CTM webhooks go silent when the CTM dashboard config is changed
    # or disabled — our endpoint is fine, but no new prospects land. Hourly
    # scan catches this within ~25h instead of the 15-day blind spot that
    # motivated this task.
    'check-ctm-webhook-health': {
        'task': 'app.workers.ctm_webhook_health_tasks.check_ctm_webhook_health',
        'schedule': crontab(minute=7),  # Hourly at :07 (off the :00 stampede)
        'options': {'expires': 3000}
    },
    # Reset CTMWebhookConfig.webhooks_received_today at UTC midnight so the
    # column name matches reality (it was previously a lifetime counter).
    'reset-ctm-webhook-daily-counters': {
        'task': 'app.workers.ctm_webhook_health_tasks.reset_ctm_webhook_daily_counters',
        'schedule': crontab(hour=0, minute=2),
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
    # DATA FRESHNESS STALENESS PROBE (Epic 11 ops hardening, Item 1)
    # =========================================================================
    # Every 30 min, query MAX(write_timestamp) for 6 critical tables and
    # publish age-in-seconds to CloudWatch. Alarms fire when a table goes
    # stale past 2x its source task's interval.
    'publish-staleness-metrics': {
        'task': 'app.workers.staleness_probe_tasks.publish_staleness_metrics',
        'schedule': _jitter(60.0 * 30),  # every 30 min
        'options': {'expires': 60 * 25}
    },
    # =========================================================================
    # TRIAL ENFORCEMENT
    # =========================================================================
    # Daily check for expired trials — marks them as trial_expired and sends email
    'check-trial-expirations': {
        'task': 'check_trial_expirations',
        'schedule': crontab(hour=8, minute=0),  # Daily at 8 AM UTC
        'options': {'expires': 3600}
    },
    # Daily trial heads-up email (3 days before expiry — non-urgent reminder)
    'send-trial-reminders': {
        'task': 'send_trial_reminders',
        'schedule': crontab(hour=8, minute=30),  # Daily at 8:30 AM UTC
        'options': {'expires': 3600}
    },
    # Daily urgent dunning emails (1 day before trial expiry,
    # 3 days before grace period lockout)
    'send-dunning-reminders': {
        'task': 'send_dunning_reminders',
        'schedule': crontab(hour=8, minute=45),  # Daily at 8:45 AM UTC
        'options': {'expires': 3600}
    },
    # =========================================================================
    # ONBOARDING EMAIL DRIP SEQUENCE
    # =========================================================================
    # Daily onboarding emails for new orgs (Days 1, 3, 5, 7, 10)
    'process-onboarding-drip-emails': {
        'task': 'process_onboarding_drip_emails',
        'schedule': crontab(hour=9, minute=0),  # Daily at 9 AM UTC
        'options': {'expires': 3600}
    },
    # Demo data auto-reset every 6h. Demo user is shared across visitors; a
    # periodic wipe-and-reseed keeps one visitor from clobbering another's
    # session. Manual /saas/demo-reset stays as the escape hatch.
    'reset-demo-data-periodic': {
        'task': 'app.workers.demo_tasks.reset_demo_data_task',
        'schedule': crontab(hour='*/6', minute=30),
        'options': {'expires': 3600}
    },
    # Re-tag Google Ads + GA4 rows written by CPTS under the internal sentinel
    # org_id so SaaS users can see them through RLS. Runs daily at 8 AM UTC.
    # =========================================================================
    # DATA QUALITY VALIDATION
    # =========================================================================
    # Daily check for duplicate (campaign_id, ad_group_id, date) rows in
    # ad_group_performance — alerts via email if any are found. Runs at 6 AM UTC,
    # before the AI Analyst peak usage window.
    'check-google-ads-data-duplicates': {
        'task': 'app.workers.data_validation_tasks.check_google_ads_data_duplicates',
        'schedule': crontab(hour=6, minute=0),
        'options': {'expires': 3600}
    },
    # =========================================================================
    # HTTP LATENCY + ERROR RATE METRICS (CloudWatch)
    # =========================================================================
    'publish-http-metrics': {
        'task': 'app.workers.http_metrics_tasks.publish_http_metrics',
        'schedule': _jitter(60.0),
        'options': {'expires': 55}
    },
    # =========================================================================
    # CELERY TASK FAILURE METRICS (CloudWatch)
    # =========================================================================
    'publish-task-failure-metrics': {
        'task': 'app.workers.task_failure_tasks.publish_task_failure_metrics',
        'schedule': _jitter(60.0),
        'options': {'expires': 55}
    },
    # =========================================================================
    # DB POOL METRICS (CloudWatch)
    # =========================================================================
    'publish-db-pool-metrics': {
        'task': 'app.workers.db_pool_metrics_tasks.publish_db_pool_metrics',
        'schedule': _jitter(60.0),
        'options': {'expires': 55}
    },
    # =========================================================================
    # GDPR/CCPA DELETION TASKS
    # =========================================================================
    # Daily deletion reminder emails (7-day warning)
    'send-deletion-reminders': {
        'task': 'send_deletion_reminders',
        'schedule': crontab(hour=9, minute=0),  # Daily at 9 AM UTC
        'options': {'expires': 3600}
    },
    # =========================================================================
    # SF LEAD TRANSFER (Meta-originated leads to tenant orgs)
    # =========================================================================
    'transfer-sf-leads-to-tenant-orgs': {
        'task': 'app.workers.meta_lead_transfer_tasks.sync_all_sf_lead_transfers',
        'schedule': crontab(minute='*/15'),
        'options': {'expires': 900},
    },
    # =========================================================================
    # CTM CALL TRANSFER (CTM calls to tenant orgs, by tracking_source)
    # =========================================================================
    'transfer-ctm-calls-to-tenant-orgs': {
        'task': 'app.workers.ctm_call_transfer_tasks.sync_all_ctm_call_transfers',
        'schedule': crontab(hour=6, minute=0),  # Daily at 6 AM UTC
        'options': {'expires': 3600},
    },
    # =========================================================================
    # CRM NOTIFICATION TASKS
    # =========================================================================
    'check-crm-overdue-tasks': {
        'task': 'check_crm_overdue_tasks',
        'schedule': crontab(minute=0),  # Every hour on the hour
        'options': {'expires': 3600},
    },
    'check-crm-stale-leads': {
        'task': 'check_crm_stale_leads',
        'schedule': crontab(hour=7, minute=0),  # Daily at 7 AM UTC
        'options': {'expires': 3600},
    },
    # Sync Google Ads calls → CRM prospects for all active orgs (daily at 4 AM UTC)
    'crm-prospect-sync-all-orgs': {
        'task': 'crm_prospect_sync_all_orgs',
        'schedule': crontab(hour=4, minute=0),
        'options': {'expires': 3600},
    },
    # =========================================================================
    # CRM SEARCH BACKFILL — migration 216 (contact_name_search)
    # =========================================================================
    # Idempotent: filters rows with contact_name_search IS NULL, so once the
    # 1.4M-row historical population finishes (~25 min wall time across chunks)
    # every subsequent run is a fast no-op SELECT. Mirrored in
    # app/core/task_manager.py — keep the two in sync.
    'backfill-crm-contact-name-search': {
        'task': 'app.workers.crm_search_backfill_tasks.backfill_crm_contact_name_search',
        'schedule': crontab(minute=33),  # Hourly at :33, off the :00 stampede
        'options': {'expires': 3300},
    },
    # =========================================================================
    # DIALER CALL-ATTEMPT FINALIZER
    # Recovers rows stuck at outcome=NULL (dropped webhook, cross-instance race,
    # silent analytics exception). Queries Twilio REST to get the real state.
    # =========================================================================
    'finalize-pending-call-attempts': {
        'task': 'app.workers.rep_analytics_tasks.finalize_pending_call_attempts',
        'schedule': crontab(minute='*/15'),
        'options': {'expires': 600},
    },
    # Nightly rebuild of rep_daily_stats from dialer_call_attempts — absorbs
    # whatever the finalizer recovered during the day.
    'recalculate-daily-stats': {
        'task': 'recalculate_daily_stats',
        'schedule': crontab(hour=2, minute=15),
        'options': {'expires': 3600},
    },
    # =========================================================================
    # COMMAND CENTER HERO — Clarion-driven dashboard surface (epic 12)
    # Four background tasks that pre-compute everything the Command Center
    # hero renders. Page loads only ever read — no live LLM/SQL aggregates.
    # =========================================================================
    # Refresh the State-of-Business chip ribbon cache every 15 min.
    # Pure SQL → Redis, no LLM. Lightest of the four.
    'refresh-state-of-business': {
        'task': 'app.workers.state_of_business_tasks.refresh_state_of_business_cache',
        'schedule': crontab(minute='*/15'),
        'options': {'expires': 900},
    },
    # v2.3: re-enabled brief generation, but scoped to per-module briefs
    # (one row per (org, module, day) for module IN ('meta','googleads','ctm')).
    # Each module's launcher card on the dashboard reads its row to drive
    # the colored status dot + inline headline metric.
    'generate-module-briefs': {
        'task': 'app.workers.clarion_brief_tasks.generate_module_briefs',
        'schedule': crontab(hour=3, minute=30),
        'options': {'expires': 7200},
    },
    # Refresh the Console suggested starters (up to 6 per org) once per
    # day. Runs at 04:00 so the morning briefs are available as grounding.
    'generate-clarion-starters': {
        'task': 'app.workers.clarion_starter_tasks.generate_clarion_starters',
        'schedule': crontab(hour=4, minute=0),
        'options': {'expires': 7200},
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
        'options': {'expires': 3000},
    },
    # Epic 12 Phase 5.4 — cross-facility variance alerting. Runs daily
    # at 03:20 UTC, sandwiched between the time-series anomaly task
    # (03:15) and the daily brief generator (03:30) so its findings
    # are folded into the same-day brief automatically via the shared
    # notification_type='anomaly_detected' read path.
    'detect-facility-variance-daily': {
        'task': 'app.workers.facility_variance_tasks.detect_facility_variance',
        'schedule': crontab(hour=3, minute=20),
        'options': {'expires': 3000},
    },
    # Phase 7 — workflow multipliers. tick_template_schedules fires every
    # minute, picks up template_schedules rows whose next_run_at has passed,
    # and enqueues per-row run_template. The minute cadence is the polling
    # interval — actual firings respect each schedule's cadence + user TZ
    # + quiet_hours. expires=50 so a missed tick never stacks.
    'tick-template-schedules-every-minute': {
        'task': 'app.workers.template_scheduler_tasks.tick_template_schedules',
        'schedule': crontab(),  # every minute
        'options': {'expires': 50},
    },
    # =========================================================================
    # DIALER WATCHDOG — hard-kills calls when the rep's browser stalls
    # while `awaiting_decision=True`. Loops the dialer wake up at 75s, but the
    # in-flight Twilio leg keeps ringing/voicemailing until then; this fires
    # every 15s so the call is dropped within ~30-45s of the tab dying.
    # =========================================================================
    'dialer-watchdog-kill-stuck-calls': {
        'task': 'app.workers.dialer_watchdog_tasks.kill_stuck_calls',
        'schedule': _jitter(15.0),
        'options': {'expires': 14},
    },
    # =========================================================================
    # SCHEDULE MODULE — daily reminders + template auto-expand
    # Mirror of the entries in app/core/task_manager.py — keep the two in sync.
    # =========================================================================
    # One-day-out reminder to reps with claimed/assigned slots tomorrow.
    # 13:00 UTC ≈ 8-9 AM ET — early enough to plan a swap if needed.
    'send-shift-reminders': {
        'task': 'app.workers.schedule_tasks.send_shift_reminders',
        'schedule': crontab(hour=13, minute=0),
        'options': {'expires': 3600},
    },
    # Roll the materialization horizon forward by 4 weeks for every active
    # template. Idempotent — already-materialized dates are skipped.
    'expand-active-templates': {
        'task': 'app.workers.schedule_tasks.expand_active_templates',
        'schedule': crontab(hour=2, minute=0),
        'options': {'expires': 7200},
    },
    # Weekly digest of upcoming shifts for each rep with assignments.
    # Sunday 18:00 UTC ≈ 1-2 PM ET on Sunday — lands before the work week.
    'send-weekly-schedule-digest': {
        'task': 'app.workers.schedule_tasks.send_weekly_schedule_digest',
        'schedule': crontab(day_of_week=0, hour=18, minute=0),
        'options': {'expires': 7200},
    },
    # Roll the rotation materialization horizon forward by 4 weeks for every
    # active rotation. Runs 15 minutes after template expansion to avoid
    # contention. Idempotent — existing shifts are skipped.
    'expand-active-rotations': {
        'task': 'app.workers.schedule_tasks.expand_active_rotations',
        'schedule': crontab(hour=2, minute=15),
        'options': {'expires': 7200},
    },
}

# Import task_failure signal handler so it registers at worker boot
import app.workers.task_failure_tasks  # noqa: F401, E402
