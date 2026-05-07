"""
CTM Lead Routing Service.

Evaluates per-org routing rules to determine which rep/queue a
CTM-sourced lead should be assigned to. Rules are evaluated in
priority order; the first match wins.

Round-robin state is tracked per-org in Redis so it survives
restarts and works across multiple workers.
"""

from datetime import datetime
from typing import Optional

from loguru import logger
from sqlalchemy.orm import Session

from app.models.sqlalchemy_models import CTMLeadRoutingRule


def _get_redis_client():
    """Get Redis client for round-robin state."""
    try:
        from app.services.cache_service import get_redis_client
        return get_redis_client()
    except Exception:
        return None


def _get_org_intake_users(db: Session, org_id: str) -> list[str]:
    """Return user IDs for active intake reps in this org."""
    from app.models.sqlalchemy_models import SaaSUser
    users = (
        db.query(SaaSUser.id)
        .filter(
            SaaSUser.organization_id == org_id,
            SaaSUser.is_active == True,
        )
        .all()
    )
    return [str(u.id) for u in users]


def _round_robin_next(org_id: str, user_ids: list[str]) -> Optional[str]:
    """Pick the next user in round-robin order, stored in Redis."""
    if not user_ids:
        return None

    redis = _get_redis_client()
    rr_key = f"ctm_rr:{org_id}"

    if redis:
        try:
            idx = redis.incr(rr_key)
            # Expire after 24h of inactivity to avoid stale state
            redis.expire(rr_key, 86400)
            return user_ids[(idx - 1) % len(user_ids)]
        except Exception as e:
            logger.warning(f"[CTM-ROUTING] Redis round-robin failed: {e}")

    # Fallback: always pick first user
    return user_ids[0]


def _matches_rule(
    rule: CTMLeadRoutingRule,
    tracking_number_id: Optional[str],
    source_label: Optional[str],
    facility_id: Optional[str],
) -> bool:
    """Check if a single routing rule matches the incoming lead context."""
    if rule.match_type == "any":
        return True

    val = (rule.match_value or "").strip().lower()

    if rule.match_type == "tracking_number":
        return (tracking_number_id or "").strip().lower() == val

    if rule.match_type == "source":
        return val in (source_label or "").strip().lower()

    if rule.match_type == "facility":
        return (facility_id or "").strip().lower() == val

    if rule.match_type == "time_of_day":
        # val format: "HH:MM-HH:MM" (e.g. "18:00-08:00" for after-hours)
        try:
            start_s, end_s = val.split("-")
            now_minutes = datetime.now().hour * 60 + datetime.now().minute
            start = int(start_s.split(":")[0]) * 60 + int(start_s.split(":")[1])
            end = int(end_s.split(":")[0]) * 60 + int(end_s.split(":")[1])
            if start <= end:
                return start <= now_minutes <= end
            else:
                # Overnight range (e.g. 18:00 - 08:00)
                return now_minutes >= start or now_minutes <= end
        except Exception:
            return False

    return False


def apply_routing_rules(
    db: Session,
    org_id: str,
    *,
    tracking_number_id: Optional[str] = None,
    source_label: Optional[str] = None,
    facility_id: Optional[str] = None,
) -> Optional[str]:
    """
    Walk routing rules for an org by priority and return the assigned user_id.

    Returns None if no rule matches or no users are available.
    """
    rules = (
        db.query(CTMLeadRoutingRule)
        .filter(
            CTMLeadRoutingRule.organization_id == org_id,
            CTMLeadRoutingRule.is_active == True,
        )
        .order_by(CTMLeadRoutingRule.priority.asc())
        .all()
    )

    if not rules:
        return None

    for rule in rules:
        if not _matches_rule(rule, tracking_number_id, source_label, facility_id):
            continue

        if rule.assignment_type == "specific_user":
            logger.info(
                f"[CTM-ROUTING] Rule '{rule.name}' matched → specific user {rule.assignment_target}"
            )
            return rule.assignment_target

        if rule.assignment_type == "round_robin":
            user_ids = _get_org_intake_users(db, org_id)
            chosen = _round_robin_next(org_id, user_ids)
            logger.info(
                f"[CTM-ROUTING] Rule '{rule.name}' matched → round-robin → {chosen}"
            )
            return chosen

        if rule.assignment_type == "unassigned":
            logger.info(f"[CTM-ROUTING] Rule '{rule.name}' matched → unassigned")
            return None

        # 'queue' type — stored as assignment_target, caller resolves
        logger.info(
            f"[CTM-ROUTING] Rule '{rule.name}' matched → queue '{rule.assignment_target}'"
        )
        return rule.assignment_target

    return None
