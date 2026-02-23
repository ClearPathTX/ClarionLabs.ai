"""
Celery tasks for recommendation outcome measurement

- measure_recommendation_outcomes: Runs daily at 3 AM to measure individual outcomes
- measure_group_outcomes: Runs daily at 3:05 AM to aggregate group-level impact
"""
import json
from datetime import datetime, timedelta
from loguru import logger
from sqlalchemy import text, func
from app.workers.celery_app import celery_app
from app.db.session import get_db
from app.db.session import get_unscoped_session, get_org_scoped_session
from app.models.recommendation_feedback import RecommendationFeedback


def calculate_impact_score(
    calls_before: int,
    calls_after: int,
    conversions_before: float,
    conversions_after: float,
    cost_before: float,
    cost_after: float
) -> tuple[float, bool]:
    """
    Calculate weighted impact score and determine success

    Returns:
        (impact_score, success)
        impact_score: -1 to 1, where 1 is best improvement
        success: True if recommendation improved metrics
    """
    scores = []
    weights = []

    # Calls improvement (weight: 0.4)
    if calls_before > 0:
        calls_change = (calls_after - calls_before) / calls_before
        scores.append(min(max(calls_change, -1), 1))  # Clamp to -1 to 1
        weights.append(0.4)

    # Conversions improvement (weight: 0.35)
    if conversions_before > 0:
        conv_change = (conversions_after - conversions_before) / conversions_before
        scores.append(min(max(conv_change, -1), 1))
        weights.append(0.35)

    # Cost efficiency improvement (weight: 0.25)
    # Lower cost is better, but we want positive score for improvement
    if cost_before > 0 and calls_before > 0:
        cost_per_call_before = cost_before / calls_before
        cost_per_call_after = cost_after / calls_after if calls_after > 0 else cost_before
        cost_efficiency_change = (cost_per_call_before - cost_per_call_after) / cost_per_call_before
        scores.append(min(max(cost_efficiency_change, -1), 1))
        weights.append(0.25)

    # Calculate weighted average
    if scores:
        impact_score = sum(s * w for s, w in zip(scores, weights)) / sum(weights)
    else:
        impact_score = 0.0

    # Success if impact score > 0.10 (10% improvement threshold)
    success = impact_score > 0.10

    return impact_score, success


@celery_app.task(name='app.workers.recommendation_tasks.measure_recommendation_outcomes')
def measure_recommendation_outcomes():
    """
    Measure outcomes for recommendations implemented 7 days ago

    This task:
    1. Finds all recommendations with status 'measuring' that were implemented 7 days ago
    2. Measures campaign metrics for 7 days after implementation
    3. Compares to baseline (7 days before implementation)
    4. Calculates impact score and marks success/failure
    """
    logger.info("Starting recommendation outcome measurement task")

    app_db = next(get_db())
    marketing_db = next(get_db())

    try:
        # Find recommendations implemented exactly 7 days ago
        seven_days_ago = datetime.now() - timedelta(days=7)
        start_of_day = seven_days_ago.replace(hour=0, minute=0, second=0, microsecond=0)
        end_of_day = start_of_day + timedelta(days=1)

        recommendations = app_db.query(RecommendationFeedback).filter(
            RecommendationFeedback.feedback_status == 'measuring',
            RecommendationFeedback.implementation_date >= start_of_day,
            RecommendationFeedback.implementation_date < end_of_day
        ).all()

        logger.info(f"Found {len(recommendations)} recommendations to measure")

        measured_count = 0
        successful_count = 0

        for rec in recommendations:
            try:
                # Get metrics for 7 days AFTER implementation
                impl_date = rec.implementation_date
                seven_days_after = impl_date + timedelta(days=7)

                query = text("""
                    SELECT
                        COUNT(DISTINCT cld.call_id) as calls,
                        COALESCE(SUM(cp.conversions), 0) as conversions,
                        COALESCE(SUM(cp.cost_micros / 1000000.0), 0) as cost,
                        COALESCE(AVG(cp.click_through_rate), 0) as ctr,
                        COALESCE(AVG(cp.average_cpc), 0) as cpc
                    FROM campaign_performance cp
                    LEFT JOIN call_level_data cld ON cld.campaign_id = cp.campaign_id
                        AND cld.call_datetime >= :start_date
                        AND cld.call_datetime < :end_date
                    WHERE cp.campaign_id = :campaign_id
                        AND cp.date >= :start_date
                        AND cp.date < :end_date
                """)

                result = marketing_db.execute(
                    query,
                    {
                        'campaign_id': rec.campaign_id,
                        'start_date': impl_date,
                        'end_date': seven_days_after
                    }
                ).fetchone()

                if result:
                    rec.calls_after = result[0] if result[0] else 0
                    rec.conversions_after = float(result[1]) if result[1] else 0.0
                    rec.cost_after = float(result[2]) if result[2] else 0.0
                    rec.ctr_after = float(result[3]) if result[3] else 0.0
                    rec.cpc_after = float(result[4]) if result[4] else 0.0

                    # Calculate impact score
                    impact_score, success = calculate_impact_score(
                        calls_before=rec.calls_before or 0,
                        calls_after=rec.calls_after or 0,
                        conversions_before=rec.conversions_before or 0.0,
                        conversions_after=rec.conversions_after or 0.0,
                        cost_before=rec.cost_before or 0.0,
                        cost_after=rec.cost_after or 0.0
                    )

                    rec.impact_score = impact_score
                    rec.success = success
                    rec.measurement_date = datetime.utcnow()
                    rec.feedback_status = 'implemented'  # Change from 'measuring' to 'implemented'
                    rec.updated_at = datetime.utcnow()

                    measured_count += 1
                    if success:
                        successful_count += 1

                    logger.info(
                        f"Measured recommendation {rec.id}: "
                        f"calls {rec.calls_before} → {rec.calls_after}, "
                        f"impact_score={impact_score:.3f}, success={success}"
                    )

            except Exception as e:
                logger.error(f"Error measuring recommendation {rec.id}: {e}")
                continue

        app_db.commit()

        success_rate = (successful_count / measured_count * 100) if measured_count > 0 else 0
        logger.info(
            f"Recommendation outcome measurement complete. "
            f"Measured: {measured_count}, Successful: {successful_count} ({success_rate:.1f}%)"
        )

        return {
            'status': 'success',
            'measured': measured_count,
            'successful': successful_count,
            'success_rate': success_rate
        }

    except Exception as e:
        logger.error(f"Error in recommendation outcome measurement task: {e}")
        app_db.rollback()
        raise

    finally:
        app_db.close()
        marketing_db.close()


@celery_app.task(name='app.workers.recommendation_tasks.measure_group_outcomes')
def measure_group_outcomes():
    """
    Aggregate group-level impact for recommendation groups where ALL members
    have been individually measured (impact_score IS NOT NULL).

    For each fully-measured group:
    1. Build a combination pattern (sorted types joined with '+')
    2. Calculate average impact and overall success
    3. Upsert into ml_change_learnings with is_combination=True
    """
    logger.info("Starting group outcome measurement task")

    db = next(get_db())

    try:
        # Find groups where every member has been measured
        # A measured recommendation has impact_score IS NOT NULL
        group_stats = db.execute(text("""
            SELECT
                recommendation_group_id,
                COUNT(*) AS total,
                COUNT(impact_score) AS measured,
                AVG(impact_score) AS avg_impact,
                BOOL_AND(success) AS all_succeeded
            FROM recommendation_feedback
            WHERE recommendation_group_id IS NOT NULL
              AND feedback_status = 'implemented'
            GROUP BY recommendation_group_id
            HAVING COUNT(*) > 1
               AND COUNT(*) = COUNT(impact_score)
        """)).fetchall()

        logger.info(f"Found {len(group_stats)} fully-measured recommendation groups")

        upserted = 0
        for group_id, total, measured, avg_impact, all_succeeded in group_stats:
            try:
                # Get the distinct recommendation types in this group
                type_rows = db.execute(text("""
                    SELECT DISTINCT recommendation_type
                    FROM recommendation_feedback
                    WHERE recommendation_group_id = :gid
                    ORDER BY recommendation_type
                """), {"gid": group_id}).fetchall()

                types = [r[0] for r in type_rows]
                group_pattern = "+".join(types)

                # Skip single-type groups (not a real combination)
                if len(types) < 2:
                    continue

                success_count = 1 if all_succeeded else 0
                confidence = min(100, min(85, 20 + (total * 8)))

                learning_data = json.dumps({
                    "recommendation_types": types,
                    "group_size": total,
                    "avg_impact": round(float(avg_impact), 4) if avg_impact else 0,
                    "all_succeeded": bool(all_succeeded),
                })

                db.execute(text("""
                    INSERT INTO ml_change_learnings
                    (pattern, recommendation_type, resource_type, operation,
                     success_count, avg_impact_score, max_impact_score, min_impact_score,
                     success_rate, confidence, learning_data,
                     is_combination, group_pattern,
                     learning_tier, organization_id, industry,
                     created_at, updated_at)
                    VALUES (:pattern, 'combination', 'multi', 'combined_action',
                            :success_count, :avg_impact, :avg_impact, :avg_impact,
                            :success_rate, :confidence, :learning_data,
                            true, :group_pattern,
                            'global', '__global__', '__all__',
                            NOW(), NOW())
                    ON CONFLICT (pattern, learning_tier, organization_id, industry) DO UPDATE SET
                        success_count = ml_change_learnings.success_count + EXCLUDED.success_count,
                        avg_impact_score = (ml_change_learnings.avg_impact_score + EXCLUDED.avg_impact_score) / 2,
                        max_impact_score = GREATEST(ml_change_learnings.max_impact_score, EXCLUDED.max_impact_score),
                        min_impact_score = LEAST(ml_change_learnings.min_impact_score, EXCLUDED.min_impact_score),
                        success_rate = CASE
                            WHEN ml_change_learnings.success_count + EXCLUDED.success_count > 0
                            THEN (ml_change_learnings.success_rate * ml_change_learnings.success_count
                                  + EXCLUDED.success_rate * EXCLUDED.success_count)
                                 / (ml_change_learnings.success_count + EXCLUDED.success_count)
                            ELSE 0
                        END,
                        confidence = LEAST(100, ml_change_learnings.confidence + 5),
                        learning_data = EXCLUDED.learning_data,
                        is_combination = true,
                        group_pattern = EXCLUDED.group_pattern,
                        updated_at = NOW()
                """), {
                    "pattern": group_pattern,
                    "success_count": success_count,
                    "avg_impact": round(float(avg_impact), 4) if avg_impact else 0,
                    "success_rate": 100.0 if all_succeeded else 0.0,
                    "confidence": confidence,
                    "learning_data": learning_data,
                    "group_pattern": group_pattern,
                })
                upserted += 1

            except Exception as e:
                logger.error(f"Error processing group {group_id}: {e}")
                continue

        db.commit()
        logger.info(f"Group outcome measurement complete. Upserted {upserted} combination patterns.")

        return {
            'status': 'success',
            'groups_found': len(group_stats),
            'combinations_upserted': upserted,
        }

    except Exception as e:
        logger.error(f"Error in group outcome measurement task: {e}")
        db.rollback()
        raise

    finally:
        db.close()
