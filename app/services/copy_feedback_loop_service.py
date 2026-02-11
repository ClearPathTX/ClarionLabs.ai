"""
Copy Feedback Loop Service

Automated ML feedback loop for copy performance optimization.

This service:
1. Collects performance data for deployed copy from Meta ads
2. Updates copy_generation_log with actual performance metrics
3. Recalculates pattern weights based on what's working
4. Runs on a schedule to continuously improve recommendations

The feedback loop:
- Daily: Collect performance for recently deployed copy
- Weekly: Retrain pattern weights based on accumulated data
"""

from typing import Dict, List, Optional, Tuple
from loguru import logger
from sqlalchemy import text
from sqlalchemy.orm import Session
from app.db.session import SessionLocal, get_unscoped_session, get_org_scoped_session
import json
from datetime import datetime, timedelta
from decimal import Decimal
import numpy as np


class CopyFeedbackLoopService:
    """
    Service for running the copy optimization feedback loop.
    Collects performance data and updates ML weights automatically.
    """

    def __init__(self):
        # Pattern categories for weight updates
        self.pattern_categories = [
            "urgency", "hope", "trust", "emotion", "action", "question"
        ]

        # Opening patterns for body text
        self.opening_patterns = [
            "empathy_hook", "question_hook", "action_hook",
            "benefit_hook", "credibility_hook"
        ]

    def collect_deployed_copy_performance(self, days: int = 7) -> Dict:
        """
        Collect performance data for copy that was deployed to Meta ads.

        This links copy_generation_log entries to actual ad performance
        by matching deployed_ad_id to meta_ads_insights_daily.

        Args:
            days: Number of days back to collect performance data

        Returns:
            Summary of collected performance data
        """
        db = get_unscoped_session()
        try:
            # Find deployed copy that needs performance collection
            query = """
                SELECT
                    cgl.id,
                    cgl.account_id,
                    cgl.headline,
                    cgl.body,
                    cgl.deployed_ad_id,
                    cgl.deployed_creative_id,
                    cgl.deployed_at,
                    cgl.patterns_used,
                    cgl.model_version
                FROM copy_generation_log cgl
                WHERE cgl.deployed_ad_id IS NOT NULL
                AND cgl.feedback_status IN ('pending', 'collected')
                AND cgl.deployed_at >= NOW() - INTERVAL :days DAY
                ORDER BY cgl.deployed_at DESC
            """

            deployed_copy = db.execute(
                text(query),
                {"days": days}
            ).fetchall()

            if not deployed_copy:
                logger.info("No deployed copy found for performance collection")
                return {
                    "status": "success",
                    "message": "No deployed copy to process",
                    "processed": 0
                }

            updated_count = 0
            errors = []

            for row in deployed_copy:
                copy_id = row[0]
                account_id = row[1]
                deployed_ad_id = row[4]

                try:
                    # Get performance data from Meta insights
                    perf_query = """
                        SELECT
                            SUM(impressions) as impressions,
                            SUM(clicks) as clicks,
                            SUM(spend) as spend,
                            SUM(
                                COALESCE(
                                    (SELECT SUM((elem->>'value')::int)
                                     FROM jsonb_array_elements(actions) elem
                                     WHERE elem->>'action_type' IN ('lead', 'onsite_web_lead', 'offline_conversion.lead')
                                    ), 0
                                )
                            ) as leads
                        FROM meta_ads_insights_daily
                        WHERE ad_id = :ad_id
                        AND date >= NOW() - INTERVAL :days DAY
                    """

                    perf_result = db.execute(
                        text(perf_query),
                        {"ad_id": deployed_ad_id, "days": days}
                    ).fetchone()

                    if perf_result and perf_result[0]:  # Has impressions
                        impressions = int(perf_result[0]) if perf_result[0] else 0
                        clicks = int(perf_result[1]) if perf_result[1] else 0
                        spend = float(perf_result[2]) if perf_result[2] else 0
                        leads = int(perf_result[3]) if perf_result[3] else 0

                        # Calculate metrics
                        ctr = clicks / impressions if impressions > 0 else 0
                        cpl = spend / leads if leads > 0 else None

                        # Calculate performance score (0-100)
                        # Based on CPL relative to account average
                        performance_score = self._calculate_performance_score(
                            db, account_id, cpl, ctr
                        )

                        # Update copy_generation_log
                        update_query = """
                            UPDATE copy_generation_log
                            SET
                                impressions = :impressions,
                                clicks = :clicks,
                                leads = :leads,
                                spend = :spend,
                                cpl = :cpl,
                                ctr = :ctr,
                                performance_score = :score,
                                feedback_status = 'collected',
                                updated_at = NOW()
                            WHERE id = :id
                        """

                        db.execute(text(update_query), {
                            "id": copy_id,
                            "impressions": impressions,
                            "clicks": clicks,
                            "leads": leads,
                            "spend": spend,
                            "cpl": cpl,
                            "ctr": ctr,
                            "score": performance_score
                        })
                        db.commit()
                        updated_count += 1

                except Exception as e:
                    logger.error(f"Error collecting performance for copy {copy_id}: {e}")
                    errors.append({"copy_id": copy_id, "error": str(e)})

            return {
                "status": "success",
                "processed": updated_count,
                "total_deployed": len(deployed_copy),
                "errors": errors if errors else None
            }

        except Exception as e:
            logger.error(f"Error in collect_deployed_copy_performance: {e}")
            return {"status": "error", "error": str(e)}
        finally:
            db.close()

    def _calculate_performance_score(
        self,
        db: Session,
        account_id: str,
        cpl: Optional[float],
        ctr: float
    ) -> float:
        """
        Calculate a 0-100 performance score based on CPL and CTR
        relative to account averages.
        """
        if not cpl:
            # No leads = can only score on CTR (max 50)
            return min(50, ctr * 5000)  # CTR of 1% = 50 points

        try:
            # Get account average CPL
            avg_query = """
                SELECT AVG(cpl), AVG(ctr)
                FROM copy_generation_log
                WHERE account_id = :account_id
                AND cpl IS NOT NULL
                AND cpl > 0
                AND feedback_status = 'collected'
            """
            result = db.execute(text(avg_query), {"account_id": account_id}).fetchone()

            avg_cpl = float(result[0]) if result[0] else cpl
            avg_ctr = float(result[1]) if result[1] else ctr

            # Score based on CPL (lower is better) - 70% weight
            if avg_cpl > 0:
                cpl_ratio = avg_cpl / cpl  # > 1 means better than average
                cpl_score = min(70, max(0, 35 + (cpl_ratio - 1) * 35))
            else:
                cpl_score = 35

            # Score based on CTR (higher is better) - 30% weight
            if avg_ctr > 0:
                ctr_ratio = ctr / avg_ctr  # > 1 means better than average
                ctr_score = min(30, max(0, 15 + (ctr_ratio - 1) * 15))
            else:
                ctr_score = 15

            return round(cpl_score + ctr_score, 1)

        except Exception as e:
            logger.warning(f"Error calculating performance score: {e}")
            return 50.0  # Default to average

    def update_pattern_weights(self, account_id: Optional[str] = None) -> Dict:
        """
        Update copy pattern weights based on collected performance data.

        This is the ML training step that adjusts weights based on
        what's actually working in production.

        Args:
            account_id: Specific account to update, or None for global weights

        Returns:
            Summary of weight updates
        """
        db = get_unscoped_session()
        try:
            # Get performance data for analyzed copy
            where_clause = "WHERE feedback_status = 'collected' AND performance_score IS NOT NULL"
            params = {}

            if account_id:
                where_clause += " AND account_id = :account_id"
                params["account_id"] = account_id

            query = f"""
                SELECT
                    id,
                    headline,
                    body,
                    patterns_used,
                    performance_score,
                    cpl,
                    ctr
                FROM copy_generation_log
                {where_clause}
                AND created_at >= NOW() - INTERVAL 90 DAY
                ORDER BY performance_score DESC
            """

            results = db.execute(text(query), params).fetchall()

            if len(results) < 10:
                return {
                    "status": "insufficient_data",
                    "message": f"Need at least 10 samples, have {len(results)}",
                    "account_id": account_id
                }

            # Analyze patterns in top vs bottom performers
            top_performers = results[:len(results)//3]  # Top third
            bottom_performers = results[-len(results)//3:]  # Bottom third

            # Calculate pattern frequency in top vs bottom
            headline_weights = self._calculate_pattern_weights(
                top_performers, bottom_performers, "headline"
            )
            body_weights = self._calculate_pattern_weights(
                top_performers, bottom_performers, "body"
            )

            # Calculate optimal lengths from top performers
            headline_lengths = [len(r[1]) for r in top_performers if r[1]]
            body_lengths = [len(r[2]) for r in top_performers if r[2]]

            optimal_headline_length = int(np.median(headline_lengths)) if headline_lengths else 45
            optimal_body_length = int(np.median(body_lengths)) if body_lengths else 100

            # Update or insert weights
            self._save_pattern_weights(
                db, account_id, "headline", headline_weights, optimal_headline_length
            )
            self._save_pattern_weights(
                db, account_id, "body", body_weights, optimal_body_length
            )

            # Mark processed entries as analyzed
            update_query = f"""
                UPDATE copy_generation_log
                SET feedback_status = 'analyzed', updated_at = NOW()
                {where_clause}
            """
            db.execute(text(update_query), params)
            db.commit()

            return {
                "status": "success",
                "account_id": account_id,
                "samples_analyzed": len(results),
                "headline_weights": headline_weights,
                "body_weights": body_weights,
                "optimal_lengths": {
                    "headline": optimal_headline_length,
                    "body": optimal_body_length
                }
            }

        except Exception as e:
            logger.error(f"Error updating pattern weights: {e}")
            db.rollback()
            return {"status": "error", "error": str(e)}
        finally:
            db.close()

    def _calculate_pattern_weights(
        self,
        top_performers: List,
        bottom_performers: List,
        copy_type: str
    ) -> Dict[str, float]:
        """
        Calculate pattern weights by comparing frequency in top vs bottom performers.

        If a pattern appears more in top performers, increase its weight.
        If it appears more in bottom performers, decrease its weight.
        """
        weights = {}

        # Count pattern occurrences
        top_patterns = self._count_patterns(top_performers, copy_type)
        bottom_patterns = self._count_patterns(bottom_performers, copy_type)

        top_count = len(top_performers) or 1
        bottom_count = len(bottom_performers) or 1

        # Calculate relative weights
        for pattern in self.pattern_categories:
            top_freq = top_patterns.get(pattern, 0) / top_count
            bottom_freq = bottom_patterns.get(pattern, 0) / bottom_count

            # Weight = 1.0 + (top_freq - bottom_freq)
            # Capped between 0.5 and 2.0
            weight = 1.0 + (top_freq - bottom_freq)
            weights[f"{pattern}_weight"] = round(max(0.5, min(2.0, weight)), 3)

        return weights

    def _count_patterns(self, rows: List, copy_type: str) -> Dict[str, int]:
        """Count pattern occurrences in a list of copy entries."""
        counts = {pattern: 0 for pattern in self.pattern_categories}

        pattern_keywords = {
            "urgency": ["now", "today", "don't wait", "immediate", "24/7", "limited"],
            "hope": ["hope", "recovery", "new", "fresh", "better", "change", "future"],
            "trust": ["expert", "professional", "certified", "licensed", "trusted", "proven"],
            "emotion": ["family", "loved ones", "life", "free", "peace", "strength"],
            "action": ["call", "start", "get", "find", "take", "begin", "discover"],
            "question": ["?", "are you", "do you", "ready", "struggling", "need help"]
        }

        for row in rows:
            text = row[1] if copy_type == "headline" else row[2]
            if not text:
                continue

            text_lower = text.lower()

            for pattern, keywords in pattern_keywords.items():
                if any(kw in text_lower for kw in keywords):
                    counts[pattern] += 1

        return counts

    def _save_pattern_weights(
        self,
        db: Session,
        account_id: Optional[str],
        pattern_type: str,
        weights: Dict[str, float],
        optimal_length: int
    ):
        """Save or update pattern weights in the database."""

        # Check if weights exist
        check_query = """
            SELECT id FROM copy_pattern_weights
            WHERE account_id IS NOT DISTINCT FROM :account_id
            AND pattern_type = :pattern_type
        """
        existing = db.execute(text(check_query), {
            "account_id": account_id,
            "pattern_type": pattern_type
        }).fetchone()

        if existing:
            # Update existing weights
            update_query = """
                UPDATE copy_pattern_weights
                SET
                    urgency_weight = :urgency_weight,
                    hope_weight = :hope_weight,
                    trust_weight = :trust_weight,
                    emotion_weight = :emotion_weight,
                    action_weight = :action_weight,
                    question_weight = :question_weight,
                    optimal_length_center = :optimal_length,
                    training_samples = training_samples + 1,
                    last_trained = NOW(),
                    updated_at = NOW()
                WHERE id = :id
            """
            db.execute(text(update_query), {
                "id": existing[0],
                "urgency_weight": weights.get("urgency_weight", 1.0),
                "hope_weight": weights.get("hope_weight", 1.0),
                "trust_weight": weights.get("trust_weight", 1.0),
                "emotion_weight": weights.get("emotion_weight", 1.0),
                "action_weight": weights.get("action_weight", 1.0),
                "question_weight": weights.get("question_weight", 1.0),
                "optimal_length": optimal_length
            })
        else:
            # Insert new weights
            insert_query = """
                INSERT INTO copy_pattern_weights (
                    account_id, pattern_type,
                    urgency_weight, hope_weight, trust_weight,
                    emotion_weight, action_weight, question_weight,
                    optimal_length_center, training_samples, last_trained
                ) VALUES (
                    :account_id, :pattern_type,
                    :urgency_weight, :hope_weight, :trust_weight,
                    :emotion_weight, :action_weight, :question_weight,
                    :optimal_length, 1, NOW()
                )
            """
            db.execute(text(insert_query), {
                "account_id": account_id,
                "pattern_type": pattern_type,
                "urgency_weight": weights.get("urgency_weight", 1.0),
                "hope_weight": weights.get("hope_weight", 1.0),
                "trust_weight": weights.get("trust_weight", 1.0),
                "emotion_weight": weights.get("emotion_weight", 1.0),
                "action_weight": weights.get("action_weight", 1.0),
                "question_weight": weights.get("question_weight", 1.0),
                "optimal_length": optimal_length
            })

    def run_daily_collection(self) -> Dict:
        """
        Daily task: Collect performance for recently deployed copy.
        Should be scheduled to run daily via Celery.
        """
        logger.info("Running daily copy performance collection")

        result = self.collect_deployed_copy_performance(days=7)

        logger.info(f"Daily collection complete: {result}")
        return result

    def run_weekly_training(self) -> Dict:
        """
        Weekly task: Retrain pattern weights based on accumulated data.
        Should be scheduled to run weekly via Celery.
        """
        logger.info("Running weekly copy pattern training")

        # Get all accounts with deployed copy
        db = get_unscoped_session()
        try:
            accounts_query = """
                SELECT DISTINCT account_id
                FROM copy_generation_log
                WHERE feedback_status = 'collected'
                AND account_id IS NOT NULL
            """
            accounts = db.execute(text(accounts_query)).fetchall()

            results = {
                "global": self.update_pattern_weights(account_id=None),
                "accounts": {}
            }

            for (account_id,) in accounts:
                results["accounts"][account_id] = self.update_pattern_weights(
                    account_id=account_id
                )

            logger.info(f"Weekly training complete: {len(accounts)} accounts processed")
            return results

        except Exception as e:
            logger.error(f"Error in weekly training: {e}")
            return {"status": "error", "error": str(e)}
        finally:
            db.close()

    def get_feedback_loop_status(self) -> Dict:
        """
        Get the current status of the copy feedback loop.
        Useful for monitoring and debugging.
        """
        db = get_unscoped_session()
        try:
            status_query = """
                SELECT
                    feedback_status,
                    COUNT(*) as count,
                    AVG(performance_score) as avg_score
                FROM copy_generation_log
                WHERE deployed_ad_id IS NOT NULL
                GROUP BY feedback_status
            """
            status_results = db.execute(text(status_query)).fetchall()

            weights_query = """
                SELECT
                    account_id,
                    pattern_type,
                    training_samples,
                    last_trained,
                    optimal_length_center
                FROM copy_pattern_weights
                ORDER BY last_trained DESC NULLS LAST
                LIMIT 10
            """
            weights_results = db.execute(text(weights_query)).fetchall()

            return {
                "status": "success",
                "copy_tracking": {
                    row[0]: {
                        "count": row[1],
                        "avg_score": round(float(row[2]), 1) if row[2] else None
                    }
                    for row in status_results
                },
                "recent_weights": [
                    {
                        "account_id": row[0] or "global",
                        "pattern_type": row[1],
                        "training_samples": row[2],
                        "last_trained": row[3].isoformat() if row[3] else None,
                        "optimal_length": row[4]
                    }
                    for row in weights_results
                ]
            }

        except Exception as e:
            logger.error(f"Error getting feedback loop status: {e}")
            return {"status": "error", "error": str(e)}
        finally:
            db.close()


# Singleton instance
copy_feedback_loop_service = CopyFeedbackLoopService()
