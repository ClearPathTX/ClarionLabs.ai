"""
B.E.N. Eligibility Tasks

Celery tasks for automated eligibility verification:
- Auto re-verification of active census
- Coverage lapse detection and alerts
- Batch eligibility processing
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


@celery_app.task(
    name='app.workers.ben_eligibility_tasks.auto_reverify_census',
    bind=True,
    max_retries=3,
    soft_time_limit=1800,
    time_limit=1920,
)
def auto_reverify_census(
    self,
    max_age_hours: int = 24,
    facility_npi: Optional[str] = None,
    limit: int = 100,
):
    """
    Automatically re-verify eligibility for patients with stale checks.

    This task:
    1. Finds patients whose last eligibility check is older than max_age_hours
    2. Re-runs eligibility check using their primary policy
    3. Logs results and detects coverage lapses
    4. Sends alerts for any coverage changes

    Args:
        max_age_hours: Re-verify checks older than this many hours (default 24)
        facility_npi: Override facility NPI (defaults to env DEFAULT_FACILITY_NPI)
        limit: Maximum number of patients to process per run

    Returns:
        Dict with verification results summary
    """
    logger.info(f"Starting auto re-verification - max_age_hours={max_age_hours}, limit={limit}")

    db = get_db()
    try:
        cutoff_time = datetime.utcnow() - timedelta(hours=max_age_hours)

        # Find patients with primary policies whose last check is stale
        # Using a subquery to get the latest check per patient
        from sqlalchemy import func, and_

        # Get patients with policies that haven't been checked recently
        stale_patients = db.query(BenPatient).join(
            BenInsurancePolicy,
            and_(
                BenInsurancePolicy.patient_id == BenPatient.id,
                BenInsurancePolicy.is_primary == True
            )
        ).outerjoin(
            BenEligibilityCheck,
            BenEligibilityCheck.patient_id == BenPatient.id
        ).group_by(BenPatient.id).having(
            (func.max(BenEligibilityCheck.created_at) < cutoff_time) |
            (func.max(BenEligibilityCheck.created_at) == None)
        ).limit(limit).all()

        logger.info(f"Found {len(stale_patients)} patients needing re-verification")

        results = {
            "processed": 0,
            "success": 0,
            "failed": 0,
            "coverage_active": 0,
            "coverage_lapsed": 0,
            "errors": [],
            "alerts": [],
        }

        # Get facility NPI
        npi = facility_npi or os.getenv("DEFAULT_FACILITY_NPI", "1234567893")
        facility_name = os.getenv("DEFAULT_FACILITY_NAME", "ClearPath Treatment Center")

        import asyncio

        for patient in stale_patients:
            try:
                # Get primary policy
                policy = db.query(BenInsurancePolicy).filter(
                    BenInsurancePolicy.patient_id == patient.id,
                    BenInsurancePolicy.is_primary == True
                ).first()

                if not policy:
                    logger.warning(f"No primary policy for patient {patient.id}")
                    continue

                # Skip policies that never resolved a Stedi payer_id — Stedi
                # won't accept a request without one, and the interactive
                # eligibility flow is where payer resolution happens. The
                # auto-reverify task can't resolve payers on its own.
                if not policy.payer_id:
                    logger.info(
                        f"Skipping patient {patient.id}: policy {policy.id} "
                        f"has no resolved Stedi payer_id (payer_name='{policy.payer_name}')"
                    )
                    continue

                # Get previous check to compare for coverage-change detection
                previous_check = db.query(BenEligibilityCheck).filter(
                    BenEligibilityCheck.patient_id == patient.id
                ).order_by(BenEligibilityCheck.created_at.desc()).first()

                was_active = previous_check.is_active if previous_check else None

                logger.info(f"Re-verifying patient {patient.id} with policy {policy.id}")

                # stedi_service.check_eligibility is async; we're in a sync
                # Celery task, so wrap with asyncio.run. The route layer
                # (eligibility.py:433) demonstrates the canonical call signature.
                service_codes = previous_check.service_type_codes if (
                    previous_check and previous_check.service_type_codes
                ) else ["30"]
                request_payload, response_payload = asyncio.run(
                    stedi_service.check_eligibility(
                        payer_id=policy.payer_id,
                        member_id=policy.member_id,
                        first_name=patient.first_name,
                        last_name=patient.last_name,
                        date_of_birth=patient.date_of_birth,
                        gender=patient.gender,
                        service_type_codes=service_codes,
                        subscriber_first_name=policy.subscriber_first_name,
                        subscriber_last_name=policy.subscriber_last_name,
                        subscriber_dob=policy.subscriber_dob,
                        subscriber_relationship=policy.subscriber_relationship or "self",
                        provider_name=facility_name,
                        provider_npi=npi,
                    )
                )

                # Empty response = effectively a Stedi failure with no body.
                # Persist as status=error so dashboards surface it correctly.
                if not response_payload:
                    new_check = BenEligibilityCheck(
                        id=str(uuid.uuid4()),
                        patient_id=patient.id,
                        policy_id=policy.id,
                        organization_id=patient.organization_id,
                        requested_by="system:auto_reverify",
                        service_type_codes=service_codes,
                        request_payload=request_payload,
                        response_payload={},
                        status="error",
                        error_message="empty response from Stedi",
                        provider_npi_used=npi,
                        provider_name_used=facility_name,
                        created_at=datetime.utcnow(),
                    )
                    db.add(new_check)
                    results["failed"] += 1
                    results["errors"].append({
                        "patient_id": str(patient.id),
                        "error": "empty response from Stedi",
                    })
                    results["processed"] += 1
                    continue

                policy_context = {
                    "group_number": policy.group_number,
                    "plan_name": policy.plan_name,
                    "payer_name": policy.payer_name,
                }
                parsed = stedi_service.parse_response(
                    response_payload,
                    policy_context=policy_context,
                    requested_service_type_codes=service_codes,
                    member_id=policy.member_id,
                )

                new_check = BenEligibilityCheck(
                    id=str(uuid.uuid4()),
                    patient_id=patient.id,
                    policy_id=policy.id,
                    organization_id=patient.organization_id,
                    # Sentinel — no human triggered this; the periodic
                    # auto_reverify_census task did. Lets analytics filter
                    # system-generated checks out of "verified by user" views.
                    requested_by="system:auto_reverify",
                    service_type_codes=service_codes,
                    request_payload=request_payload,
                    response_payload=response_payload,
                    status="success",
                    is_active=parsed.get("is_active"),
                    coverage_status=parsed.get("coverage_status"),
                    matched_plan_status=parsed.get("matched_plan_status"),
                    matched_plan_details=parsed.get("matched_plan_details"),
                    provider_npi_used=npi,
                    provider_name_used=facility_name,
                    created_at=datetime.utcnow(),
                )
                db.add(new_check)
                db.flush()  # populate new_check.id for the history FK

                # Add history row — this is what the audit specifically tracked
                # as missing (0 'auto_reverified' history rows).
                history = BenCheckHistory(
                    id=str(uuid.uuid4()),
                    check_id=new_check.id,
                    action="auto_reverified",
                    details={"max_age_hours": max_age_hours, "service_codes": service_codes},
                )
                db.add(history)

                results["success"] += 1
                results["processed"] += 1

                # Check for coverage lapse
                is_now_active = bool(parsed.get("is_active"))
                if is_now_active:
                    results["coverage_active"] += 1
                else:
                    results["coverage_lapsed"] += 1

                # Alert on coverage change
                if was_active is not None and was_active != is_now_active:
                    alert = {
                        "patient_id": str(patient.id),
                        "patient_name": f"{patient.last_name}, {patient.first_name}",
                        "payer": policy.payer_name,
                        "member_id": policy.member_id,
                        "previous_status": "active" if was_active else "inactive",
                        "current_status": "active" if is_now_active else "inactive",
                        "change_type": "lapsed" if was_active and not is_now_active else "activated",
                    }
                    results["alerts"].append(alert)
                    # Log non-PHI fields only — alert dict carries patient_name + member_id
                    # which downstream handlers need but logs should not.
                    logger.warning(
                        f"Coverage change detected: patient_id={patient.id} "
                        f"payer='{policy.payer_name}' change_type={alert['change_type']}"
                    )

            except Exception as e:
                logger.exception(f"Error re-verifying patient {patient.id}: {e}")
                results["failed"] += 1
                results["errors"].append({
                    "patient_id": str(patient.id),
                    "error": str(e),
                })

        db.commit()

        # Send alert emails if there are coverage lapses
        if results["alerts"]:
            send_coverage_lapse_alerts.delay(results["alerts"])

        # Log a PHI-free summary; the full results dict (including alerts) is
        # returned to the caller for downstream email/persistence handling.
        results_summary = {k: v for k, v in results.items() if k != "alerts"}
        results_summary["alert_count"] = len(results.get("alerts", []))
        logger.info(f"Auto re-verification complete: {results_summary}")
        return results

    except Exception as e:
        logger.error(f"Auto re-verification failed: {e}")
        db.rollback()
        raise
    finally:
        db.close()


@celery_app.task(name='app.workers.ben_eligibility_tasks.send_coverage_lapse_alerts')
def send_coverage_lapse_alerts(alerts: List[Dict[str, Any]]):
    """
    Send email alerts for coverage lapses.

    Args:
        alerts: List of coverage change alerts
    """
    logger.info(f"Sending coverage lapse alerts for {len(alerts)} changes")

    # Import email service
    try:
        from app.services.email_service import send_email
    except ImportError:
        logger.warning("Email service not available, logging alerts only")
        for alert in alerts:
            # Don't log full alert — patient_name + member_id are PHI.
            logger.warning(
                f"COVERAGE ALERT: patient_id={alert.get('patient_id')} "
                f"payer={alert.get('payer')} change_type={alert.get('change_type')}"
            )
        return {"sent": 0, "logged": len(alerts)}

    admin_email = os.getenv("ADMIN_EMAIL", "benjamin@clearpathtx.com")

    lapsed = [a for a in alerts if a["change_type"] == "lapsed"]
    activated = [a for a in alerts if a["change_type"] == "activated"]

    subject = f"B.E.N. Coverage Alert: {len(lapsed)} lapsed, {len(activated)} activated"

    body = "COVERAGE STATUS CHANGES DETECTED\n\n"

    if lapsed:
        body += "=== COVERAGE LAPSED ===\n"
        for a in lapsed:
            body += f"- {a['patient_name']} ({a['payer']}, Member ID: {a['member_id']})\n"
        body += "\n"

    if activated:
        body += "=== COVERAGE ACTIVATED ===\n"
        for a in activated:
            body += f"- {a['patient_name']} ({a['payer']}, Member ID: {a['member_id']})\n"

    try:
        send_email(
            to=admin_email,
            subject=subject,
            body=body,
        )
        logger.info(f"Coverage alert email sent to {admin_email}")
        return {"sent": 1, "recipients": [admin_email]}
    except Exception as e:
        logger.error(f"Failed to send coverage alert email: {e}")
        return {"sent": 0, "error": str(e)}


@celery_app.task(name='app.workers.ben_eligibility_tasks.process_batch_eligibility')
def process_batch_eligibility(
    batch_id: str,
    checks: List[Dict[str, Any]],
):
    """
    Process a batch of eligibility checks asynchronously.

    Args:
        batch_id: Unique batch identifier
        checks: List of check requests with patient_id, policy_id, etc.

    Returns:
        Dict with batch processing results
    """
    logger.info(f"Processing batch {batch_id} with {len(checks)} checks")

    db = get_db()
    try:
        results = {
            "batch_id": batch_id,
            "total": len(checks),
            "completed": 0,
            "failed": 0,
            "results": [],
        }

        npi = os.getenv("DEFAULT_FACILITY_NPI", "1234567893")
        facility_name = os.getenv("DEFAULT_FACILITY_NAME", "ClearPath Treatment Center")

        for check_request in checks:
            try:
                patient = db.query(BenPatient).filter(
                    BenPatient.id == check_request["patient_id"]
                ).first()

                policy = db.query(BenInsurancePolicy).filter(
                    BenInsurancePolicy.id == check_request["policy_id"]
                ).first()

                if not patient or not policy:
                    results["failed"] += 1
                    results["results"].append({
                        "patient_id": check_request["patient_id"],
                        "status": "error",
                        "error": "Patient or policy not found",
                    })
                    continue

                # Run eligibility check
                response = stedi_service.check_eligibility_sync(
                    patient=patient,
                    policy=policy,
                    provider_npi=npi,
                    provider_name=facility_name,
                    service_type_codes=check_request.get("service_type_codes"),
                )

                if response.get("success"):
                    results["completed"] += 1
                    results["results"].append({
                        "patient_id": check_request["patient_id"],
                        "status": "completed",
                        "is_active": response.get("data", {}).get("is_active"),
                    })
                else:
                    results["failed"] += 1
                    results["results"].append({
                        "patient_id": check_request["patient_id"],
                        "status": "error",
                        "error": response.get("error"),
                    })

            except Exception as e:
                logger.error(f"Error processing check: {e}")
                results["failed"] += 1
                results["results"].append({
                    "patient_id": check_request.get("patient_id"),
                    "status": "error",
                    "error": str(e),
                })

        db.commit()
        logger.info(f"Batch {batch_id} complete: {results['completed']}/{results['total']} successful")
        return results

    except Exception as e:
        logger.error(f"Batch processing failed: {e}")
        db.rollback()
        raise
    finally:
        db.close()


@celery_app.task(name='app.workers.ben_eligibility_tasks.check_expiring_coverage')
def check_expiring_coverage(days_ahead: int = 30):
    """
    Find patients with coverage expiring in the next N days.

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
