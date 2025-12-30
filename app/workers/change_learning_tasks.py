"""
Change Learning Tasks - Stage 2 of ML Feedback Loop

Celery tasks for analyzing successful Google Ads changes and extracting
learnings to improve future recommendations.

Stage 2: Extract learnings from POSITIVE changes
- Analyze which recommendation types work best
- Store success patterns in ml_change_learnings table
- Calculate success rates by recommendation type and context
- These learnings feed into Stage 3 (model retraining)
"""
from celery import shared_task
from datetime import datetime, timedelta
from loguru import logger
import os
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker
import json


def get_db_session(db_type: str = "marketing"):
    """Create a database session"""
    if db_type == "marketing":
        db_url = (
            f"postgresql://{os.getenv('POSTGRES_USER')}:{os.getenv('POSTGRES_PASSWORD')}"
            f"@{os.getenv('POSTGRES_SERVER')}:{os.getenv('POSTGRES_PORT')}/{os.getenv('POSTGRES_DB')}"
        )
    else:
        db_url = (
            f"postgresql://{os.getenv('APP_DB_USER')}:{os.getenv('APP_DB_PASSWORD')}"
            f"@{os.getenv('APP_DB_SERVER')}:{os.getenv('APP_DB_PORT')}/{os.getenv('APP_DB_NAME')}"
        )

    engine = create_engine(db_url)
    Session = sessionmaker(bind=engine)
    return Session()


@shared_task(name='extract_change_learnings')
def extract_change_learnings(days: int = 30):
    """
    Extract learnings from positive changes in the past N days.

    This task:
    1. Finds all changes linked to recommendations with POSITIVE impact_score
    2. Analyzes patterns (what change types work best, in which contexts)
    3. Stores learnings in ml_change_learnings table for model training
    4. Calculates success rates by recommendation type

    Args:
        days: Number of days to analyze (default: 30)

    Returns:
        dict with status and analysis results
    """
    logger.info(f"Starting change learning extraction for last {days} days...")

    marketing_db = None
    app_db = None

    try:
        marketing_db = get_db_session("marketing")
        app_db = get_db_session("app")

        cutoff_date = datetime.utcnow() - timedelta(days=days)

        # Find all changes that are:
        # 1. Linked to recommendations (recommendation_feedback_id is not null)
        # 2. Have a positive outcome (impact_score > 0)
        # 3. Are within the analysis window
        # First, get all positive changes from marketing_db
        query = """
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
                ce.impact_score
            FROM google_ads_change_events ce
            WHERE ce.change_date_time >= :cutoff_date
            AND ce.recommendation_feedback_id IS NOT NULL
            AND ce.impact_measured = true
            AND ce.impact_score > 0
            ORDER BY ce.change_date_time DESC
        """

        changes = marketing_db.execute(text(query), {"cutoff_date": cutoff_date}).fetchall()

        # Now get recommendation data from app_db for those recommendations
        if changes:
            rec_ids = [c.recommendation_feedback_id for c in changes]
            rec_query = f"""
                SELECT id, recommendation_type, campaign_id
                FROM recommendation_feedback
                WHERE id IN ({','.join(['%s'] * len(rec_ids))})
            """
            app_db = get_db_session("app")
            recs = app_db.execute(text(rec_query), rec_ids).fetchall()
            app_db.close()

            # Build a map of recommendation_feedback_id -> recommendation_type
            rec_map = {r.id: {"type": r.recommendation_type, "campaign_id": r.campaign_id} for r in recs}

            # Combine the data
            results = []
            for change in changes:
                rec_info = rec_map.get(change.recommendation_feedback_id, {})
                results.append({
                    "id": change.id,
                    "change_date_time": change.change_date_time,
                    "campaign_id": change.campaign_id,
                    "campaign_name": change.campaign_name,
                    "ad_group_id": change.ad_group_id,
                    "ad_group_name": change.ad_group_name,
                    "change_resource_type": change.change_resource_type,
                    "resource_change_operation": change.resource_change_operation,
                    "changed_fields": change.changed_fields,
                    "customer_id": change.customer_id,
                    "recommendation_id": change.recommendation_feedback_id,
                    "recommendation_type": rec_info.get("type", "unknown"),
                    "rec_campaign_id": rec_info.get("campaign_id"),
                    "impact_measured": change.impact_measured,
                    "impact_score": change.impact_score
                })
        else:
            results = []

        if not results:
            logger.info("No positive changes found in the specified period")
            return {
                "status": "success",
                "positive_changes": 0,
                "learnings_extracted": 0,
                "timestamp": datetime.utcnow().isoformat()
            }

        # Analyze the positive changes
        learnings = analyze_positive_changes(results)

        logger.info(f"Found {len(results)} positive changes")
        logger.info(f"Extracted {len(learnings)} unique learning patterns")

        # Store learnings in database
        stored = store_learnings(marketing_db, learnings)

        logger.success(f"Change learning extraction complete! Stored {stored} learning entries")

        return {
            "status": "success",
            "positive_changes": len(results),
            "learnings_extracted": len(learnings),
            "learnings_stored": stored,
            "timestamp": datetime.utcnow().isoformat()
        }

    except Exception as e:
        logger.error("Error extracting change learnings", exc_info=True)
        return {
            "status": "error",
            "error": str(e),
            "timestamp": datetime.utcnow().isoformat()
        }

    finally:
        if marketing_db:
            marketing_db.close()
        if app_db:
            app_db.close()


def analyze_positive_changes(changes: list) -> list:
    """
    Analyze positive changes and extract patterns.

    Args:
        changes: List of successful change events

    Returns:
        List of learning patterns
    """
    learnings = []
    pattern_counts = {}

    for change in changes:
        change_id = change[0]
        change_date = change[1]
        campaign_id = change[2]
        campaign_name = change[3]
        ad_group_id = change[4]
        ad_group_name = change[5]
        resource_type = change[6]
        operation = change[7]
        changed_fields_raw = change[8]
        customer_id = change[9]
        recommendation_id = change[10]
        recommendation_type = change[11]
        impact_score = change[14]

        # Parse changed fields
        changed_fields = []
        if changed_fields_raw:
            if isinstance(changed_fields_raw, str):
                try:
                    changed_fields = json.loads(changed_fields_raw)
                except:
                    changed_fields = []
            elif isinstance(changed_fields_raw, list):
                changed_fields = changed_fields_raw

        # Create pattern key: recommendation_type + resource_type + operation
        pattern_key = f"{recommendation_type}_{resource_type}_{operation}"

        if pattern_key not in pattern_counts:
            pattern_counts[pattern_key] = {
                "count": 0,
                "total_impact": 0.0,
                "max_impact": 0.0,
                "min_impact": float('inf'),
                "changes": [],
                "recommendation_type": recommendation_type,
                "resource_type": resource_type,
                "operation": operation,
                "changed_fields_set": set()
            }

        pattern_counts[pattern_key]["count"] += 1
        pattern_counts[pattern_key]["total_impact"] += impact_score or 0.0
        pattern_counts[pattern_key]["max_impact"] = max(pattern_counts[pattern_key]["max_impact"], impact_score or 0.0)
        pattern_counts[pattern_key]["min_impact"] = min(pattern_counts[pattern_key]["min_impact"], impact_score or 0.0)

        pattern_counts[pattern_key]["changes"].append({
            "id": change_id,
            "date": change_date.isoformat() if change_date else None,
            "campaign": campaign_name or f"Campaign {campaign_id}",
            "impact_score": impact_score
        })

        # Track which fields are typically changed
        for field in changed_fields:
            pattern_counts[pattern_key]["changed_fields_set"].add(field)

    # Convert to learnings list
    for pattern_key, pattern_data in pattern_counts.items():
        avg_impact = pattern_data["total_impact"] / pattern_data["count"]

        # Confidence increases with more samples (logarithmic scaling)
        # 1 sample = 20%, 5 samples = 60%, 10 samples = 75%, 20+ = 85%
        confidence = min(85, 20 + (pattern_data["count"] * 8))

        learning = {
            "pattern": pattern_key,
            "recommendation_type": pattern_data["recommendation_type"],
            "resource_type": pattern_data["resource_type"],
            "operation": pattern_data["operation"],
            "success_count": pattern_data["count"],
            "avg_impact_score": round(avg_impact, 4),
            "max_impact_score": round(pattern_data["max_impact"], 4),
            "min_impact_score": round(pattern_data["min_impact"], 4),
            "changed_fields": list(pattern_data["changed_fields_set"]),
            "success_rate": 100.0,  # These are all successful changes
            "confidence": min(100, confidence),
            "sample_changes": pattern_data["changes"][:5]  # Keep up to 5 sample changes
        }

        learnings.append(learning)

    # Sort by impact score (highest impact first)
    learnings.sort(key=lambda x: x["avg_impact_score"], reverse=True)

    return learnings


def store_learnings(marketing_db, learnings: list) -> int:
    """
    Store extracted learnings in the database.

    Args:
        marketing_db: Database session
        learnings: List of learning patterns

    Returns:
        Number of learnings stored
    """
    stored_count = 0

    for learning in learnings:
        try:
            # Upsert learning (update if exists, insert if new)
            pattern = learning["pattern"]

            # Check if learning already exists
            check_query = """
                SELECT id FROM ml_change_learnings
                WHERE pattern = :pattern
            """
            existing = marketing_db.execute(text(check_query), {"pattern": pattern}).fetchone()

            learning_json = {
                "recommendation_type": learning["recommendation_type"],
                "resource_type": learning["resource_type"],
                "operation": learning["operation"],
                "changed_fields": learning["changed_fields"],
                "sample_changes": learning["sample_changes"]
            }

            if existing:
                # Update existing learning with new statistics
                update_query = """
                    UPDATE ml_change_learnings
                    SET success_count = :success_count,
                        avg_impact_score = :avg_impact,
                        max_impact_score = :max_impact,
                        min_impact_score = :min_impact,
                        success_rate = :success_rate,
                        confidence = :confidence,
                        learning_data = :learning_data,
                        updated_at = NOW()
                    WHERE pattern = :pattern
                """
                marketing_db.execute(text(update_query), {
                    "pattern": pattern,
                    "success_count": learning["success_count"],
                    "avg_impact": learning["avg_impact_score"],
                    "max_impact": learning["max_impact_score"],
                    "min_impact": learning["min_impact_score"],
                    "success_rate": learning["success_rate"],
                    "confidence": learning["confidence"],
                    "learning_data": json.dumps(learning_json)
                })
                logger.info(f"Updated learning: {pattern} (avg_impact: {learning['avg_impact_score']:.4f})")
            else:
                # Insert new learning
                insert_query = """
                    INSERT INTO ml_change_learnings
                    (pattern, success_count, avg_impact_score, max_impact_score, min_impact_score,
                     success_rate, confidence, learning_data, created_at, updated_at)
                    VALUES (:pattern, :success_count, :avg_impact, :max_impact, :min_impact,
                            :success_rate, :confidence, :learning_data, NOW(), NOW())
                """
                marketing_db.execute(text(insert_query), {
                    "pattern": pattern,
                    "success_count": learning["success_count"],
                    "avg_impact": learning["avg_impact_score"],
                    "max_impact": learning["max_impact_score"],
                    "min_impact": learning["min_impact_score"],
                    "success_rate": learning["success_rate"],
                    "confidence": learning["confidence"],
                    "learning_data": json.dumps(learning_json)
                })
                logger.info(f"Stored new learning: {pattern} (avg_impact: {learning['avg_impact_score']:.4f})")

            stored_count += 1

        except Exception as e:
            logger.error(f"Error storing learning {learning.get('pattern', 'unknown')}: {e}")
            continue

    marketing_db.commit()
    return stored_count


@shared_task(name='analyze_recommendation_success_rate')
def analyze_recommendation_success_rate():
    """
    Analyze success rate of recommendations by type.

    This helps identify which recommendation types are most effective,
    which can inform model weights and feature importance during retraining.

    Returns:
        dict with success rates by recommendation type
    """
    logger.info("Analyzing recommendation success rates...")

    marketing_db = None

    try:
        marketing_db = get_db_session("marketing")
        app_db = get_db_session("app")

        # Get all changes with recommendation IDs from marketing_db
        query = """
            SELECT
                ce.recommendation_feedback_id,
                SUM(CASE WHEN ce.impact_score > 0 THEN 1 ELSE 0 END) as successful,
                COUNT(*) as total,
                ROUND(AVG(ce.impact_score)::numeric, 4) as avg_impact
            FROM google_ads_change_events ce
            WHERE ce.recommendation_feedback_id IS NOT NULL
            AND ce.impact_measured = true
            GROUP BY ce.recommendation_feedback_id
        """

        change_results = marketing_db.execute(text(query)).fetchall()

        # Get recommendation types from app_db
        if change_results:
            rec_ids = [r[0] for r in change_results]
            rec_query = f"""
                SELECT id, recommendation_type
                FROM recommendation_feedback
                WHERE id IN ({','.join(['%s'] * len(rec_ids))})
            """
            rec_results = app_db.execute(text(rec_query), rec_ids).fetchall()
            rec_map = {r[0]: r[1] for r in rec_results}

            # Aggregate by recommendation type
            agg_by_type = {}
            for rec_id, successful, total, avg_impact in change_results:
                rec_type = rec_map.get(rec_id, "unknown")
                if rec_type not in agg_by_type:
                    agg_by_type[rec_type] = {"successful": 0, "total": 0, "impacts": []}
                agg_by_type[rec_type]["successful"] += (successful or 0)
                agg_by_type[rec_type]["total"] += total
                if avg_impact:
                    agg_by_type[rec_type]["impacts"].append(avg_impact)

            results = [(rec_type, data["total"], data["successful"], sum(data["impacts"])/len(data["impacts"]) if data["impacts"] else 0)
                       for rec_type, data in agg_by_type.items()]
        else:
            results = []

        success_rates = {}
        for rec_type, total, successful, avg_impact in results:
            if rec_type:
                success_rate = (successful / total * 100) if total > 0 else 0
                success_rates[rec_type] = {
                    "total_recommendations": total,
                    "successful": successful or 0,
                    "failed": total - (successful or 0),
                    "success_rate": round(success_rate, 2),
                    "avg_impact_score": float(avg_impact) if avg_impact else 0.0
                }
                logger.info(f"{rec_type}: {success_rate:.1f}% success rate ({successful}/{total}), avg impact: {avg_impact}")

        logger.success("Success rate analysis complete")

        return {
            "status": "success",
            "success_rates": success_rates,
            "timestamp": datetime.utcnow().isoformat()
        }

    except Exception as e:
        logger.error(f"Error analyzing recommendation success: {e}", exc_info=True)
        return {
            "status": "error",
            "error": str(e),
            "timestamp": datetime.utcnow().isoformat()
        }

    finally:
        if marketing_db:
            marketing_db.close()
        if app_db:
            app_db.close()
