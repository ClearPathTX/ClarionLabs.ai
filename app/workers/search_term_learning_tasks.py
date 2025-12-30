"""
Search Term Feedback Loop - Learning Extraction Tasks

This module implements Stage 2 of the search term optimizer feedback loop:
1. extract_search_term_learnings() - Extract patterns from measured recommendations (6:30 AM UTC daily)
2. analyze_search_term_success_rate() - Calculate success rates by recommendation type

The learnings extracted here are used to improve future search term scoring.
"""

import os
from datetime import datetime, timedelta
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker
from loguru import logger
import json

from app.workers.celery_app import celery_app


def get_marketing_db():
    """Create a session for the marketing database (clarion_postgres)"""
    postgres_url = (
        f"postgresql://{os.getenv('POSTGRES_USER')}:{os.getenv('POSTGRES_PASSWORD')}"
        f"@{os.getenv('POSTGRES_SERVER')}:{os.getenv('POSTGRES_PORT')}/{os.getenv('POSTGRES_DB')}"
    )
    engine = create_engine(postgres_url)
    SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    return SessionLocal()


def get_app_db():
    """Create a session for the app database (clearpath_app_db)"""
    # The app database uses the same host but different database name
    app_db_url = (
        f"postgresql://{os.getenv('POSTGRES_USER')}:{os.getenv('POSTGRES_PASSWORD')}"
        f"@{os.getenv('POSTGRES_SERVER')}:{os.getenv('POSTGRES_PORT')}/clearpath_app_db"
    )
    engine = create_engine(app_db_url)
    SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    return SessionLocal()


@celery_app.task(bind=True, name='app.workers.search_term_learning_tasks.extract_search_term_learnings')
def extract_search_term_learnings(self):
    """
    Stage 2 of search term feedback loop: Extract learning patterns from measured recommendations.

    This task:
    1. Finds all SearchTermKeywordRecommendation records measured in the past 30 days
    2. Groups by patterns (recommendation_type + confidence_level + search_term_quality)
    3. Calculates success metrics (success_rate, avg_accuracy, confidence)
    4. Stores patterns in search_term_learnings table
    5. Updates last_used_at timestamp for each pattern

    Runs daily at 6:30 AM UTC (after 6:00 AM measurement task)

    Returns:
        dict: Status with measured_count, patterns_extracted, success_rates
    """
    marketing_db = None
    app_db = None

    try:
        marketing_db = get_marketing_db()
        app_db = get_app_db()

        logger.info("Starting Stage 2: Extract search term learnings")

        # Query measured recommendations from past 30 days
        thirty_days_ago = datetime.utcnow() - timedelta(days=30)

        result = app_db.execute(text("""
            SELECT
                id,
                campaign_id,
                search_term,
                opportunity_score,
                confidence,
                estimated_monthly_impact,
                actual_impact,
                measured_date
            FROM search_term_keyword_recommendations
            WHERE measured_date IS NOT NULL
            AND measured_date >= :thirty_days_ago
            AND actual_impact IS NOT NULL
        """), {"thirty_days_ago": thirty_days_ago})

        measured_recs = result.fetchall()
        measured_count = len(measured_recs)

        if measured_count == 0:
            logger.info("No measured recommendations found in past 30 days")
            return {
                "status": "success",
                "measured_count": 0,
                "patterns_extracted": 0,
                "success_rates": {}
            }

        logger.info(f"Found {measured_count} measured recommendations in past 30 days")

        # Extract patterns and calculate metrics
        patterns = {}

        for rec in measured_recs:
            rec_id, campaign_id, search_term, opp_score, conf, est_impact, actual_impact, measured_date = rec

            # Create pattern identifier
            # We'll use: search_term + confidence_level + impact_range
            confidence_level = self._get_confidence_level(conf)
            impact_range = self._get_impact_range(est_impact)
            pattern_key = f"{search_term}_{confidence_level}_{impact_range}"

            # Determine if successful (actual impact > 80% of estimated)
            is_success = actual_impact > (est_impact * 0.8) if est_impact > 0 else actual_impact > 0

            if pattern_key not in patterns:
                patterns[pattern_key] = {
                    'search_term': search_term,
                    'confidence_level': confidence_level,
                    'impact_range': impact_range,
                    'total_count': 0,
                    'success_count': 0,
                    'impacts': [],
                    'accuracies': []
                }

            patterns[pattern_key]['total_count'] += 1
            if is_success:
                patterns[pattern_key]['success_count'] += 1

            if est_impact > 0:
                accuracy = actual_impact / est_impact
                patterns[pattern_key]['accuracies'].append(accuracy)

            patterns[pattern_key]['impacts'].append(actual_impact)

        # Calculate metrics and store in search_term_learnings
        patterns_extracted = 0

        for pattern_key, pattern_data in patterns.items():
            try:
                success_rate = (pattern_data['success_count'] / pattern_data['total_count']) * 100
                avg_accuracy = sum(pattern_data['accuracies']) / len(pattern_data['accuracies']) if pattern_data['accuracies'] else 0.0
                avg_impact = sum(pattern_data['impacts']) / len(pattern_data['impacts']) if pattern_data['impacts'] else 0.0

                # Calculate confidence based on sample size
                confidence = self._calculate_confidence_from_samples(pattern_data['total_count'])

                # Insert or update in search_term_learnings
                marketing_db.execute(text("""
                    INSERT INTO search_term_learnings
                    (pattern, recommendation_type, search_term_quality, confidence, success_rate,
                     avg_accuracy, measured_count, avg_impact, created_at, updated_at)
                    VALUES (:pattern, :rec_type, :quality, :confidence, :success_rate,
                            :avg_accuracy, :measured_count, :avg_impact, :now, :now)
                    ON CONFLICT (pattern) DO UPDATE SET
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
                    "quality": pattern_data['confidence_level'],
                    "confidence": confidence,
                    "success_rate": success_rate,
                    "avg_accuracy": avg_accuracy,
                    "measured_count": pattern_data['total_count'],
                    "avg_impact": avg_impact,
                    "now": datetime.utcnow()
                })

                patterns_extracted += 1
                logger.info(
                    f"Extracted pattern: {pattern_key} "
                    f"(count={pattern_data['total_count']}, success_rate={success_rate:.1f}%, "
                    f"confidence={confidence}%)"
                )

            except Exception as e:
                logger.error(f"Error extracting pattern {pattern_key}: {e}")
                continue

        marketing_db.commit()

        # Calculate success rates by recommendation type
        success_rates = {}
        for pattern_key, pattern_data in patterns.items():
            success_rate = (pattern_data['success_count'] / pattern_data['total_count']) * 100
            rec_type = "keyword_opportunity"
            if rec_type not in success_rates:
                success_rates[rec_type] = []
            success_rates[rec_type].append(success_rate)

        # Average success rates
        avg_success_rates = {}
        for rec_type, rates in success_rates.items():
            avg_success_rates[rec_type] = sum(rates) / len(rates) if rates else 0.0

        logger.info(f"Extracted {patterns_extracted} learning patterns")
        logger.info(f"Average success rates: {avg_success_rates}")

        return {
            "status": "success",
            "measured_count": measured_count,
            "patterns_extracted": patterns_extracted,
            "success_rates": avg_success_rates
        }

    except Exception as e:
        logger.error("Error extracting search term learnings", exc_info=True)
        return {
            "status": "error",
            "error": str(e),
            "measured_count": 0,
            "patterns_extracted": 0
        }
    finally:
        if marketing_db:
            marketing_db.close()
        if app_db:
            app_db.close()


@celery_app.task(bind=True, name='app.workers.search_term_learning_tasks.get_scoring_adjustments')
def get_scoring_adjustments(self, search_term: str, confidence: float):
    """
    Get scoring adjustment factors based on learned patterns.

    This is called by SearchTermKeywordOptimizer.score_keyword_opportunities() to adjust
    estimated_impact and confidence_score based on what we've learned from past implementations.

    Args:
        search_term: The search term being scored
        confidence: The base confidence score (0-100)

    Returns:
        dict: {
            'accuracy_factor': float (multiply estimated_impact by this),
            'confidence_boost': float (add this to confidence),
            'weight_factor': float (weight multiplier for importance)
        }
    """
    marketing_db = None

    try:
        marketing_db = get_marketing_db()

        # Look up learned patterns for this search term
        result = marketing_db.execute(text("""
            SELECT
                success_rate,
                avg_accuracy,
                confidence,
                measured_count
            FROM search_term_learnings
            WHERE pattern LIKE :pattern
            AND confidence >= 60
            ORDER BY confidence DESC, updated_at DESC
            LIMIT 1
        """), {"pattern": f"%{search_term}%"})

        learning = result.fetchone()

        if not learning:
            # No learning found - use neutral adjustments
            return {
                'accuracy_factor': 1.0,
                'confidence_boost': 0.0,
                'weight_factor': 1.0
            }

        success_rate, avg_accuracy, learned_confidence, measured_count = learning

        # Calculate adjustments
        accuracy_factor = float(avg_accuracy) if avg_accuracy > 0 else 1.0
        confidence_boost = float(learned_confidence) * 0.1  # Boost by 10% of learned confidence
        weight_factor = 1.0 + (float(success_rate) / 100.0) * 0.5  # Max 1.5x weight for 100% success rate

        logger.info(
            f"Scoring adjustments for '{search_term}': "
            f"accuracy={accuracy_factor:.2f}, confidence_boost={confidence_boost:.1f}, weight={weight_factor:.2f}"
        )

        return {
            'accuracy_factor': accuracy_factor,
            'confidence_boost': confidence_boost,
            'weight_factor': weight_factor
        }

    except Exception as e:
        logger.error(f"Error getting scoring adjustments for '{search_term}'", exc_info=True)
        return {
            'accuracy_factor': 1.0,
            'confidence_boost': 0.0,
            'weight_factor': 1.0
        }
    finally:
        if marketing_db:
            marketing_db.close()


@celery_app.task(bind=True, name='app.workers.search_term_learning_tasks.analyze_search_term_success_rate')
def analyze_search_term_success_rate(self):
    """
    Analyze overall success rates by recommendation type.

    This complements extract_search_term_learnings by providing aggregated metrics
    that can be used for dashboard monitoring and optimization tuning.

    Returns:
        dict: Success rates by recommendation type
    """
    marketing_db = None

    try:
        marketing_db = get_marketing_db()

        # Get success rates from search_term_learnings
        result = marketing_db.execute(text("""
            SELECT
                recommendation_type,
                AVG(success_rate) as avg_success_rate,
                AVG(avg_accuracy) as avg_accuracy,
                COUNT(*) as pattern_count,
                MAX(updated_at) as last_updated
            FROM search_term_learnings
            WHERE confidence >= 50
            GROUP BY recommendation_type
        """))

        success_rates = {}
        for row in result.fetchall():
            rec_type, avg_success, avg_acc, count, last_update = row
            success_rates[rec_type or "unknown"] = {
                'avg_success_rate': float(avg_success) if avg_success else 0.0,
                'avg_accuracy': float(avg_acc) if avg_acc else 0.0,
                'pattern_count': count,
                'last_updated': str(last_update) if last_update else None
            }

        logger.info(f"Search term success rates: {json.dumps(success_rates, indent=2)}")

        return {
            "status": "success",
            "success_rates": success_rates,
            "timestamp": datetime.utcnow().isoformat()
        }

    except Exception as e:
        logger.error("Error analyzing search term success rates", exc_info=True)
        return {
            "status": "error",
            "error": str(e),
            "success_rates": {}
        }
    finally:
        if marketing_db:
            marketing_db.close()


# Helper methods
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
    Calculate confidence based on sample size (same as ml_change_learnings).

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


# Make these helper functions available to the task
extract_search_term_learnings._get_confidence_level = staticmethod(_get_confidence_level)
extract_search_term_learnings._get_impact_range = staticmethod(_get_impact_range)
extract_search_term_learnings._calculate_confidence_from_samples = staticmethod(_calculate_confidence_from_samples)
