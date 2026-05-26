"""
B.E.N. Eligibility Tasks

Celery tasks for B.E.N. — currently scoped to coverage-lapse detection only.

HISTORY: 2026-05-26 — removed `auto_reverify_census`, `send_coverage_lapse_alerts`,
and `process_batch_eligibility`. Those tasks re-ran 270/271 against Stedi
without explicit rep authorization, which produced support tickets where reps
reported "the BEN tool is changing my work." The auto-reverify beat schedule
had been disabled then re-enabled multiple times via config edits; deleting
the task functions themselves ensures it cannot be turned back on by editing
only a schedule file. If automated re-verification is genuinely needed in the
future, add it back behind an explicit per-org opt-in flag, with rate limits
and rep-attribution. Do NOT just restore from git history.
"""

from celery import shared_task
from datetime import datetime, timedelta
from typing import List, Dict, Any, Optional
from loguru import logger
import os

from app.workers.celery_app import celery_app
from app.db.session import SessionLocal, get_unscoped_session, get_org_scoped_session
from app.models.sqlalchemy_models import (
    BenPatient,
    BenInsurancePolicy,
    BenEligibilityCheck,
    BenCheckHistory,
    User,
)
from app.services.stedi_service import stedi_service
import uuid


def get_db():
    """Get database session for Celery tasks."""
    db = get_unscoped_session()
    try:
        return db
    except Exception:
        db.close()
        raise


@celery_app.task(name='app.workers.ben_eligibility_tasks.check_expiring_coverage')
def check_expiring_coverage(days_ahead: int = 30):
    """
    Find patients with coverage expiring in the next N days.

    Pure read-only — does NOT trigger any 270/271 calls. Returns a list of
    alerts so an upstream caller (UI dashboard or notification job) can decide
    what to do.

    Args:
        days_ahead: Number of days to look ahead for expiring coverage

    Returns:
        Dict with expiring coverage alerts
    """
    logger.info(f"Checking for coverage expiring in next {days_ahead} days")

    db = get_db()
    try:
        from datetime import date

        today = date.today()
        expiration_cutoff = today + timedelta(days=days_ahead)

        # Find checks with plan_end_date within the window
        expiring = db.query(BenEligibilityCheck).filter(
            BenEligibilityCheck.plan_end_date != None,
            BenEligibilityCheck.plan_end_date >= today,
            BenEligibilityCheck.plan_end_date <= expiration_cutoff,
            BenEligibilityCheck.is_active == True,
        ).all()

        alerts = []
        for check in expiring:
            patient = check.patient
            policy = check.policy
            days_until = (check.plan_end_date - today).days

            alerts.append({
                "patient_id": str(patient.id),
                "patient_name": f"{patient.last_name}, {patient.first_name}",
                "payer": policy.payer_name,
                "member_id": policy.member_id,
                "plan_end_date": check.plan_end_date.isoformat(),
                "days_until_expiration": days_until,
            })

        logger.info(f"Found {len(alerts)} patients with expiring coverage")
        return {"expiring_count": len(alerts), "alerts": alerts}

    except Exception as e:
        logger.error(f"Error checking expiring coverage: {e}")
        raise
    finally:
        db.close()
