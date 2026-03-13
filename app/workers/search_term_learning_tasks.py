"""
Search Term Feedback Loop - Learning Extraction Tasks

This module implements Stage 2 of the search term optimizer feedback loop:
1. extract_search_term_learnings() - Extract patterns from measured recommendations (6:30 AM UTC daily)
2. get_scoring_adjustments() - Get tier-aware scoring adjustments for a search term
3. analyze_search_term_success_rate() - Calculate success rates by recommendation type and tier

The learnings extracted here are used to improve future search term scoring.
Supports three learning tiers: account (50%), industry (30%), global (20%).
"""

from datetime import datetime, timedelta
from collections import defaultdict
from sqlalchemy import text
from loguru import logger
import json

from app.workers.celery_app import celery_app
from app.db.session import SessionLocal, get_unscoped_session, get_org_scoped_session


# ---------------------------------------------------------------------------
# Minimum sample thresholds per tier
# ---------------------------------------------------------------------------
MIN_SAMPLES_GLOBAL = 0    # No minimum — all data, same as before
MIN_SAMPLES_INDUSTRY = 3  # Too few → unreliable aggregates
MIN_SAMPLES_ACCOUNT = 2   # Own data is higher signal; confidence scoring penalizes small samples


# ---------------------------------------------------------------------------
# Helper: build patterns from a set of measured recs and upsert into DB
# ---------------------------------------------------------------------------
def _build_and_upsert_patterns(db, measured_recs, tier, organization_id, industry):
    """
    Group measured recommendations by pattern key, calculate metrics,
    and upsert into search_term_learnings with the given tier context.

    Args:
        db: unscoped SQLAlchemy session
        measured_recs: list of row tuples (search_term, opp_score, confidence,
                       est_impact, actual_impact, measured_date)
        tier: 'global', 'industry', or 'account'
        organization_id: org UUID or '__global__'
        industry: industry string or '__all__'

    Returns:
        int: number of patterns upserted
    """
    patterns = {}

    for rec in measured_recs:
        search_term = rec[0]
        conf = rec[2]
        est_impact = rec[3]
        actual_impact = rec[4]

        confidence_level = _get_confidence_level(conf)
        impact_range = _get_impact_range(est_impact)
        pattern_key = f"{search_term}_{confidence_level}_{impact_range}"

        is_success = actual_impact > (est_impact * 0.8) if est_impact > 0 else actual_impact > 0

        if pattern_key not in patterns:
            patterns[pattern_key] = {
                'search_term': search_term,
                'confidence_level': confidence_level,
                'impact_range': impact_range,
                'total_count': 0,
                'success_count': 0,
                'impacts': [],
                'accuracies': [],
            }

        patterns[pattern_key]['total_count'] += 1
        if is_success:
            patterns[pattern_key]['success_count'] += 1

        if est_impact > 0:
            patterns[pattern_key]['accuracies'].append(actual_impact / est_impact)

        patterns[pattern_key]['impacts'].append(actual_impact)

    patterns_upserted = 0

    for pattern_key, data in patterns.items():
        try:
            success_rate = (data['success_count'] / data['total_count']) * 100
            avg_accuracy = (
                sum(data['accuracies']) / len(data['accuracies'])
                if data['accuracies'] else 0.0
            )
            avg_impact = (
                sum(data['impacts']) / len(data['impacts'])
                if data['impacts'] else 0.0
            )
            confidence = _calculate_confidence_from_samples(data['total_count'])

            db.execute(text("""
                INSERT INTO search_term_learnings
                (pattern, recommendation_type, search_term_quality, confidence,
                 success_rate, avg_accuracy, measured_count, avg_impact,
                 learning_tier, organization_id, industry,
                 created_at, updated_at)
                VALUES (:pattern, :rec_type, :quality, :confidence,
                        :success_rate, :avg_accuracy, :measured_count, :avg_impact,
                        :tier, :organization_id, :industry,
                        :now, :now)
                ON CONFLICT (pattern, learning_tier, organization_id, industry) DO UPDATE SET
                    success_rate = EXCLUDED.success_rate,
                    avg_accuracy = EXCLUDED.avg_accuracy,
                    measured_count = EXCLUDED.measured_count,
                    avg_impact = EXCLUDED.avg_impact,
                    confidence = EXCLUDED.confidence,
                    updated_at = EXCLUDED.updated_at,
                    last_used_at = EXCLUDED.updated_at
            """), {
                "pattern": pattern_key,
                "rec_type": "keyword_opportunity",
                "quality": data['confidence_level'],
                "confidence": confidence,
                "success_rate": success_rate,
                "avg_accuracy": avg_accuracy,
                "measured_count": data['total_count'],
                "avg_impact": avg_impact,
                "tier": tier,
                "organization_id": organization_id,
                "industry": industry,
                "now": datetime.utcnow(),
            })

            patterns_upserted += 1

        except Exception as e:
            logger.error(f"Error upserting pattern {pattern_key} (tier={tier}): {e}")
            continue

    return patterns_upserted


# ---------------------------------------------------------------------------
# Task: extract_search_term_learnings (three-pass)
# ---------------------------------------------------------------------------
@celery_app.task(bind=True, name='app.workers.search_term_learning_tasks.extract_search_term_learnings')
def extract_search_term_learnings(self):
    """
    Stage 2 of search term feedback loop: Extract learning patterns from measured recommendations.

    Runs three extraction passes:
    1. GLOBAL: all measured recs → tier='global'
    2. INDUSTRY: grouped by org.industry (min 3 recs) → tier='industry'
    3. ACCOUNT: grouped by org_id (min 2 recs) → tier='account'

    Runs daily at 6:30 AM UTC (after 6:00 AM measurement task).
    """
    db = None

    try:
        db = get_unscoped_session()

        logger.info("Starting Stage 2: Extract search term learnings (tiered)")

        thirty_days_ago = datetime.utcnow() - timedelta(days=30)

        # Fetch measured recs WITH org context
        result = db.execute(text("""
            SELECT
                r.search_term,
                r.opportunity_score,
                r.confidence,
                r.estimated_monthly_impact,
                r.actual_impact,
                r.measured_date,
                r.organization_id,
                COALESCE(o.industry, '__all__') AS industry
            FROM search_term_keyword_recommendations r
            LEFT JOIN organizations o ON r.organization_id = o.id
            WHERE r.measured_date IS NOT NULL
              AND r.measured_date >= :thirty_days_ago
              AND r.actual_impact IS NOT NULL
        """), {"thirty_days_ago": thirty_days_ago})

        all_recs = result.fetchall()
        total_count = len(all_recs)

        if total_count == 0:
            logger.info("No measured recommendations found in past 30 days")
            return {
                "status": "success",
                "measured_count": 0,
                "patterns": {"global": 0, "industry": 0, "account": 0},
            }

        logger.info(f"Found {total_count} measured recommendations in past 30 days")

        # ---- GLOBAL PASS ----
        # Use columns 0-5 (search_term through measured_date)
        global_recs = [(r[0], r[1], r[2], r[3], r[4], r[5]) for r in all_recs]
        global_count = _build_and_upsert_patterns(
            db, global_recs, 'global', '__global__', '__all__'
        )
        logger.info(f"Global pass: {global_count} patterns from {total_count} recs")

        # ---- INDUSTRY PASS ----
        by_industry = defaultdict(list)
        for r in all_recs:
            ind = r[7]  # industry (COALESCE'd)
            if ind and ind != '__all__':
                by_industry[ind].append((r[0], r[1], r[2], r[3], r[4], r[5]))

        industry_count = 0
        for ind, recs in by_industry.items():
            if len(recs) < MIN_SAMPLES_INDUSTRY:
                logger.debug(f"Industry '{ind}': {len(recs)} recs < {MIN_SAMPLES_INDUSTRY} min, skipping")
                continue
            count = _build_and_upsert_patterns(db, recs, 'industry', '__global__', ind)
            industry_count += count
            logger.info(f"Industry pass ({ind}): {count} patterns from {len(recs)} recs")

        # ---- ACCOUNT PASS ----
        by_org = defaultdict(list)
        for r in all_recs:
            org_id = r[6]  # organization_id
            if org_id:
                by_org[org_id].append((r[0], r[1], r[2], r[3], r[4], r[5]))

        account_count = 0
        for org_id, recs in by_org.items():
            if len(recs) < MIN_SAMPLES_ACCOUNT:
                logger.debug(f"Org '{org_id}': {len(recs)} recs < {MIN_SAMPLES_ACCOUNT} min, skipping")
                continue
            count = _build_and_upsert_patterns(db, recs, 'account', org_id, '__all__')
            account_count += count
            logger.info(f"Account pass ({org_id[:8]}...): {count} patterns from {len(recs)} recs")

        db.commit()

        logger.info(
            f"Stage 2 complete: {global_count} global + "
            f"{industry_count} industry + {account_count} account patterns"
        )

        return {
            "status": "success",
            "measured_count": total_count,
            "patterns": {
                "global": global_count,
                "industry": industry_count,
                "account": account_count,
            },
        }

    except Exception as e:
        logger.error("Error extracting search term learnings", exc_info=True)
        return {
            "status": "error",
            "error": str(e),
            "measured_count": 0,
            "patterns": {"global": 0, "industry": 0, "account": 0},
        }
    finally:
        if db:
            db.close()


# ---------------------------------------------------------------------------
# Task: get_scoring_adjustments (tier-aware)
# ---------------------------------------------------------------------------
@celery_app.task(bind=True, name='app.workers.search_term_learning_tasks.get_scoring_adjustments')
def get_scoring_adjustments(self, search_term: str, confidence: float,
                            organization_id: str = None, industry: str = None):
    """
    Get tier-aware scoring adjustment factors based on learned patterns.

    Queries all applicable tiers and returns the best match, preferring
    account > industry > global.

    Args:
        search_term: The search term being scored
        confidence: The base confidence score (0-100)
        organization_id: Org UUID (optional — enables account tier)
        industry: Industry string (optional — enables industry tier)

    Returns:
        dict: accuracy_factor, confidence_boost, weight_factor
    """
    db = None
    neutral = {'accuracy_factor': 1.0, 'confidence_boost': 0.0, 'weight_factor': 1.0}

    try:
        db = get_unscoped_session()

        # Build tier-aware query
        conditions = ["(learning_tier = 'global' AND organization_id = '__global__')"]
        params = {"pattern": f"%{search_term}%"}

        if industry:
            conditions.append("(learning_tier = 'industry' AND industry = :industry)")
            params["industry"] = industry

        if organization_id:
            conditions.append("(learning_tier = 'account' AND organization_id = :org_id)")
            params["org_id"] = organization_id

        where_clause = " OR ".join(conditions)

        result = db.execute(text(f"""
            SELECT
                success_rate,
                avg_accuracy,
                confidence,
                measured_count,
                learning_tier
            FROM search_term_learnings
            WHERE pattern LIKE :pattern
              AND confidence >= 60
              AND ({where_clause})
            ORDER BY
                CASE learning_tier
                    WHEN 'account'  THEN 1
                    WHEN 'industry' THEN 2
                    WHEN 'global'   THEN 3
                END,
                confidence DESC
            LIMIT 1
        """), params)

        learning = result.fetchone()

        if not learning:
            return neutral

        success_rate, avg_accuracy, learned_confidence, measured_count, tier = learning

        accuracy_factor = float(avg_accuracy) if avg_accuracy > 0 else 1.0
        confidence_boost = float(learned_confidence) * 0.1
        weight_factor = 1.0 + (float(success_rate) / 100.0) * 0.5

        logger.info(
            f"Scoring adjustments for '{search_term}' (tier={tier}): "
            f"accuracy={accuracy_factor:.2f}, confidence_boost={confidence_boost:.1f}, "
            f"weight={weight_factor:.2f}"
        )

        return {
            'accuracy_factor': accuracy_factor,
            'confidence_boost': confidence_boost,
            'weight_factor': weight_factor,
        }

    except Exception as e:
        logger.error(f"Error getting scoring adjustments for '{search_term}'", exc_info=True)
        return neutral
    finally:
        if db:
            db.close()


# ---------------------------------------------------------------------------
# Task: analyze_search_term_success_rate (grouped by tier)
# ---------------------------------------------------------------------------
@celery_app.task(bind=True, name='app.workers.search_term_learning_tasks.analyze_search_term_success_rate')
def analyze_search_term_success_rate(self):
    """
    Analyze overall success rates by recommendation type and learning tier.

    Returns:
        dict: Success rates grouped by tier and recommendation type
    """
    db = None

    try:
        db = get_unscoped_session()

        result = db.execute(text("""
            SELECT
                learning_tier,
                recommendation_type,
                AVG(success_rate) as avg_success_rate,
                AVG(avg_accuracy) as avg_accuracy,
                COUNT(*) as pattern_count,
                MAX(updated_at) as last_updated
            FROM search_term_learnings
            WHERE confidence >= 50
            GROUP BY learning_tier, recommendation_type
            ORDER BY learning_tier, recommendation_type
        """))

        success_rates = {}
        for row in result.fetchall():
            tier, rec_type, avg_success, avg_acc, count, last_update = row
            key = f"{tier}/{rec_type or 'unknown'}"
            success_rates[key] = {
                'learning_tier': tier,
                'avg_success_rate': float(avg_success) if avg_success else 0.0,
                'avg_accuracy': float(avg_acc) if avg_acc else 0.0,
                'pattern_count': count,
                'last_updated': str(last_update) if last_update else None,
            }

        logger.info(f"Search term success rates: {json.dumps(success_rates, indent=2)}")

        return {
            "status": "success",
            "success_rates": success_rates,
            "timestamp": datetime.utcnow().isoformat(),
        }

    except Exception as e:
        logger.error("Error analyzing search term success rates", exc_info=True)
        return {
            "status": "error",
            "error": str(e),
            "success_rates": {},
        }
    finally:
        if db:
            db.close()


# ---------------------------------------------------------------------------
# Module-level helper functions
# ---------------------------------------------------------------------------
def _get_confidence_level(confidence: float) -> str:
    """Convert confidence score to level"""
    if confidence >= 80:
        return "very_high"
    elif confidence >= 60:
        return "high"
    elif confidence >= 40:
        return "medium"
    else:
        return "low"


def _get_impact_range(impact: float) -> str:
    """Convert impact to range"""
    if impact >= 1000:
        return "very_high"
    elif impact >= 500:
        return "high"
    elif impact >= 100:
        return "medium"
    else:
        return "low"


def _calculate_confidence_from_samples(sample_count: int) -> int:
    """
    Calculate confidence based on sample size.

    samples=1  -> 20%
    samples=5  -> 60%
    samples=10 -> 75%
    samples=20+ -> 85%+
    """
    if sample_count < 2:
        return 20
    elif sample_count < 5:
        return 40
    elif sample_count < 10:
        return 60
    elif sample_count < 20:
        return 75
    else:
        return min(100, 85 + (sample_count - 20))
