"""
Change Learning Tasks - Stage 2 of ML Feedback Loop

Celery tasks for analyzing successful Google Ads changes and extracting
learnings to improve future recommendations.

Supports three learning tiers: account (50%), industry (30%), global (20%).

Stage 2: Extract learnings from POSITIVE changes
- Analyze which recommendation types work best
- Store success patterns in ml_change_learnings table (per tier)
- Calculate success rates by recommendation type and tier
- These learnings feed into Stage 3 (model retraining)
"""
from celery import shared_task
from collections import defaultdict
from datetime import datetime, timedelta
from loguru import logger
from sqlalchemy import text
import json

from app.db.session import SessionLocal, get_unscoped_session


# ---------------------------------------------------------------------------
# Minimum sample thresholds per tier
# ---------------------------------------------------------------------------
MIN_SAMPLES_GLOBAL = 0
MIN_SAMPLES_INDUSTRY = 3
MIN_SAMPLES_ACCOUNT = 2


def get_db_session(db_type: str = "marketing"):
    """Create a database session - consolidated to single DB"""
    return SessionLocal()


# ---------------------------------------------------------------------------
# Helper: group changes into patterns and upsert into ml_change_learnings
# ---------------------------------------------------------------------------
def _build_and_upsert_change_patterns(db, changes, tier, organization_id, industry):
    """
    Group positive changes by pattern key, calculate metrics,
    and upsert into ml_change_learnings with the given tier context.

    Args:
        db: unscoped SQLAlchemy session
        changes: list of dicts with change event data
        tier: 'global', 'industry', or 'account'
        organization_id: org UUID or '__global__'
        industry: industry string or '__all__'

    Returns:
        int: number of patterns upserted
    """
    pattern_counts = {}

    for change in changes:
        recommendation_type = change["recommendation_type"]
        resource_type = change["change_resource_type"]
        operation = change["resource_change_operation"]
        impact_score = change["impact_score"] or 0.0
        changed_fields_raw = change.get("changed_fields")

        # Parse changed fields
        changed_fields = []
        if changed_fields_raw:
            if isinstance(changed_fields_raw, str):
                try:
                    changed_fields = json.loads(changed_fields_raw)
                except Exception:
                    changed_fields = []
            elif isinstance(changed_fields_raw, list):
                changed_fields = changed_fields_raw

        pattern_key = f"{recommendation_type}_{resource_type}_{operation}"

        if pattern_key not in pattern_counts:
            pattern_counts[pattern_key] = {
                "count": 0,
                "total_impact": 0.0,
                "max_impact": 0.0,
                "min_impact": float('inf'),
                "recommendation_type": recommendation_type,
                "resource_type": resource_type,
                "operation": operation,
                "changed_fields_set": set(),
                "sample_changes": [],
            }

        pc = pattern_counts[pattern_key]
        pc["count"] += 1
        pc["total_impact"] += impact_score
        pc["max_impact"] = max(pc["max_impact"], impact_score)
        pc["min_impact"] = min(pc["min_impact"], impact_score)

        if len(pc["sample_changes"]) < 5:
            pc["sample_changes"].append({
                "id": change.get("id"),
                "date": change["change_date_time"].isoformat() if change.get("change_date_time") else None,
                "campaign": change.get("campaign_name") or f"Campaign {change.get('campaign_id')}",
                "impact_score": impact_score,
            })

        for field in changed_fields:
            pc["changed_fields_set"].add(field)

    # Upsert patterns
    upserted = 0
    for pattern_key, data in pattern_counts.items():
        try:
            avg_impact = data["total_impact"] / data["count"]
            confidence = min(100, min(85, 20 + (data["count"] * 8)))

            learning_json = json.dumps({
                "recommendation_type": data["recommendation_type"],
                "resource_type": data["resource_type"],
                "operation": data["operation"],
                "changed_fields": list(data["changed_fields_set"]),
                "sample_changes": data["sample_changes"],
            })

            db.execute(text("""
                INSERT INTO ml_change_learnings
                (pattern, recommendation_type, resource_type, operation,
                 success_count, avg_impact_score, max_impact_score, min_impact_score,
                 success_rate, confidence, learning_data,
                 learning_tier, organization_id, industry,
                 created_at, updated_at)
                VALUES (:pattern, :rec_type, :resource_type, :operation,
                        :count, :avg_impact, :max_impact, :min_impact,
                        100.0, :confidence, :learning_data,
                        :tier, :organization_id, :industry,
                        NOW(), NOW())
                ON CONFLICT (pattern, learning_tier, organization_id, industry) DO UPDATE SET
                    success_count = EXCLUDED.success_count,
                    avg_impact_score = EXCLUDED.avg_impact_score,
                    max_impact_score = EXCLUDED.max_impact_score,
                    min_impact_score = EXCLUDED.min_impact_score,
                    success_rate = EXCLUDED.success_rate,
                    confidence = EXCLUDED.confidence,
                    learning_data = EXCLUDED.learning_data,
                    updated_at = NOW()
            """), {
                "pattern": pattern_key,
                "rec_type": data["recommendation_type"],
                "resource_type": data["resource_type"],
                "operation": data["operation"],
                "count": data["count"],
                "avg_impact": round(avg_impact, 4),
                "max_impact": round(data["max_impact"], 4),
                "min_impact": round(data["min_impact"], 4),
                "confidence": confidence,
                "learning_data": learning_json,
                "tier": tier,
                "organization_id": organization_id,
                "industry": industry,
            })
            upserted += 1

        except Exception as e:
            logger.error(f"Error upserting change pattern {pattern_key} (tier={tier}): {e}")
            continue

    return upserted


# ---------------------------------------------------------------------------
# Task: extract_change_learnings (three-pass)
# ---------------------------------------------------------------------------
@shared_task(name='extract_change_learnings')
def extract_change_learnings(days: int = 30):
    """
    Extract learnings from positive changes in the past N days.

    Runs three extraction passes:
    1. GLOBAL: all positive changes → tier='global'
    2. INDUSTRY: grouped by org.industry (min 3 changes) → tier='industry'
    3. ACCOUNT: grouped by org_id (min 2 changes) → tier='account'

    Args:
        days: Number of days to analyze (default: 30)
    """
    logger.info(f"Starting change learning extraction for last {days} days (tiered)...")

    db = None

    try:
        db = get_unscoped_session()

        cutoff_date = datetime.utcnow() - timedelta(days=days)

        # Fetch positive changes WITH org context
        rows = db.execute(text("""
            SELECT
                ce.id,
                ce.change_date_time,
                ce.campaign_id,
                ce.campaign_name,
                ce.ad_group_id,
                ce.ad_group_name,
                ce.change_resource_type,
                ce.resource_change_operation,
                ce.changed_fields,
                ce.customer_id::text,
                ce.recommendation_feedback_id,
                ce.impact_measured,
                ce.impact_score,
                ce.organization_id,
                COALESCE(o.industry, '__all__') AS industry,
                rf.recommendation_type
            FROM google_ads_change_events ce
            LEFT JOIN organizations o ON ce.organization_id = o.id
            LEFT JOIN recommendation_feedback rf ON ce.recommendation_feedback_id = rf.id
            WHERE ce.change_date_time >= :cutoff_date
              AND ce.recommendation_feedback_id IS NOT NULL
              AND ce.impact_measured = true
              AND ce.impact_score > 0
            ORDER BY ce.change_date_time DESC
        """), {"cutoff_date": cutoff_date}).fetchall()

        if not rows:
            logger.info("No positive changes found in the specified period")
            return {
                "status": "success",
                "positive_changes": 0,
                "patterns": {"global": 0, "industry": 0, "account": 0},
                "timestamp": datetime.utcnow().isoformat(),
            }

        # Convert to list of dicts for the helper
        all_changes = []
        for r in rows:
            all_changes.append({
                "id": r[0],
                "change_date_time": r[1],
                "campaign_id": r[2],
                "campaign_name": r[3],
                "ad_group_id": r[4],
                "ad_group_name": r[5],
                "change_resource_type": r[6],
                "resource_change_operation": r[7],
                "changed_fields": r[8],
                "customer_id": r[9],
                "recommendation_feedback_id": r[10],
                "impact_measured": r[11],
                "impact_score": r[12],
                "organization_id": r[13],
                "industry": r[14],
                "recommendation_type": r[15] or "unknown",
            })

        total = len(all_changes)
        logger.info(f"Found {total} positive changes")

        # ---- GLOBAL PASS ----
        global_count = _build_and_upsert_change_patterns(
            db, all_changes, 'global', '__global__', '__all__'
        )
        logger.info(f"Global pass: {global_count} patterns from {total} changes")

        # ---- INDUSTRY PASS ----
        by_industry = defaultdict(list)
        for c in all_changes:
            ind = c["industry"]
            if ind and ind != '__all__':
                by_industry[ind].append(c)

        industry_count = 0
        for ind, changes in by_industry.items():
            if len(changes) < MIN_SAMPLES_INDUSTRY:
                logger.debug(f"Industry '{ind}': {len(changes)} changes < {MIN_SAMPLES_INDUSTRY} min, skipping")
                continue
            count = _build_and_upsert_change_patterns(db, changes, 'industry', '__global__', ind)
            industry_count += count
            logger.info(f"Industry pass ({ind}): {count} patterns from {len(changes)} changes")

        # ---- ACCOUNT PASS ----
        by_org = defaultdict(list)
        for c in all_changes:
            org_id = c["organization_id"]
            if org_id:
                by_org[org_id].append(c)

        account_count = 0
        for org_id, changes in by_org.items():
            if len(changes) < MIN_SAMPLES_ACCOUNT:
                logger.debug(f"Org '{org_id}': {len(changes)} changes < {MIN_SAMPLES_ACCOUNT} min, skipping")
                continue
            count = _build_and_upsert_change_patterns(db, changes, 'account', org_id, '__all__')
            account_count += count
            logger.info(f"Account pass ({org_id[:8]}...): {count} patterns from {len(changes)} changes")

        db.commit()

        logger.info(
            f"Change learning extraction complete: {global_count} global + "
            f"{industry_count} industry + {account_count} account patterns"
        )

        return {
            "status": "success",
            "positive_changes": total,
            "patterns": {
                "global": global_count,
                "industry": industry_count,
                "account": account_count,
            },
            "timestamp": datetime.utcnow().isoformat(),
        }

    except Exception as e:
        logger.error("Error extracting change learnings", exc_info=True)
        return {
            "status": "error",
            "error": str(e),
            "timestamp": datetime.utcnow().isoformat(),
        }

    finally:
        if db:
            db.close()


# ---------------------------------------------------------------------------
# Task: analyze_recommendation_success_rate (grouped by tier)
# ---------------------------------------------------------------------------
@shared_task(name='analyze_recommendation_success_rate')
def analyze_recommendation_success_rate():
    """
    Analyze success rate of recommendations by type and learning tier.

    Returns:
        dict with success rates by recommendation type and tier
    """
    logger.info("Analyzing recommendation success rates (tiered)...")

    db = None

    try:
        db = get_unscoped_session()

        result = db.execute(text("""
            SELECT
                learning_tier,
                recommendation_type,
                SUM(success_count) as total_successes,
                COUNT(*) as pattern_count,
                AVG(avg_impact_score) as avg_impact,
                AVG(confidence) as avg_confidence
            FROM ml_change_learnings
            WHERE confidence >= 50
            GROUP BY learning_tier, recommendation_type
            ORDER BY learning_tier, recommendation_type
        """))

        success_rates = {}
        for row in result.fetchall():
            tier, rec_type, total_successes, count, avg_impact, avg_conf = row
            key = f"{tier}/{rec_type or 'unknown'}"
            success_rates[key] = {
                "learning_tier": tier,
                "recommendation_type": rec_type or "unknown",
                "total_successes": int(total_successes) if total_successes else 0,
                "pattern_count": count,
                "avg_impact_score": float(avg_impact) if avg_impact else 0.0,
                "avg_confidence": float(avg_conf) if avg_conf else 0.0,
            }
            logger.info(
                f"{key}: {count} patterns, avg_impact={avg_impact:.4f}, "
                f"avg_confidence={avg_conf:.0f}"
            )

        logger.info("Success rate analysis complete")

        return {
            "status": "success",
            "success_rates": success_rates,
            "timestamp": datetime.utcnow().isoformat(),
        }

    except Exception as e:
        logger.error(f"Error analyzing recommendation success: {e}", exc_info=True)
        return {
            "status": "error",
            "error": str(e),
            "timestamp": datetime.utcnow().isoformat(),
        }

    finally:
        if db:
            db.close()
