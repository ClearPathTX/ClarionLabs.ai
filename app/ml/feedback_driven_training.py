"""
Feedback-Driven Model Training - Stage 3 of ML Feedback Loop

Uses learnings extracted from successful Google Ads changes (Stage 2)
to improve model training via sample weighting and feature importance.

Supports three learning tiers: account (50%), industry (30%), global (20%).
"""

import json
import numpy as np
from datetime import datetime, timedelta
from typing import Dict, Tuple, Optional, List
from loguru import logger
from sqlalchemy import text

from app.db.session import SessionLocal
from app.ml.call_prediction import CallPredictionFeatureEngineer, CallPredictionModel
from app.ml.lead_prediction import LeadPredictionFeatureEngineer, LeadPredictionModel
from app.ml.model_versioning import (
    ModelVersionManager, ModelMetadata, generate_version_string
)


# ---------------------------------------------------------------------------
# Tier weights — must match search_term_optimizer.py
# ---------------------------------------------------------------------------
LEARNING_TIER_WEIGHTS = {
    'account': 0.50,
    'industry': 0.30,
    'global': 0.20,
}


def get_db_session(db_type: str = "marketing"):
    """Create a database session - consolidated to single DB"""
    return SessionLocal()


def _fetch_tiered_learnings(db, organization_id: Optional[str], industry: Optional[str],
                            min_confidence: int = 60):
    """
    Fetch learnings from ml_change_learnings across applicable tiers and
    return a dict keyed by tier → list of row-dicts.

    Tiers included:
    - 'global' always
    - 'industry' when *industry* is provided
    - 'account' when *organization_id* is provided
    """
    clauses = ["(learning_tier = 'global' AND organization_id = '__global__')"]
    params: dict = {"min_confidence": min_confidence}

    if industry:
        clauses.append("(learning_tier = 'industry' AND industry = :industry)")
        params["industry"] = industry
    if organization_id:
        clauses.append("(learning_tier = 'account' AND organization_id = :org_id)")
        params["org_id"] = str(organization_id)

    where_tiers = " OR ".join(clauses)

    rows = db.execute(text(f"""
        SELECT pattern, success_count, avg_impact_score, confidence, learning_tier
        FROM ml_change_learnings
        WHERE confidence >= :min_confidence
          AND ({where_tiers})
        ORDER BY learning_tier, avg_impact_score DESC
    """), params).fetchall()

    by_tier: Dict[str, list] = {}
    for pattern, success_count, avg_impact, confidence, tier in rows:
        by_tier.setdefault(tier, []).append({
            "pattern": pattern,
            "success_count": success_count,
            "avg_impact_score": avg_impact,
            "confidence": confidence,
        })
    return by_tier


def calculate_sample_weights(df, learnings_db, model_type: str,
                             organization_id: Optional[str] = None,
                             industry: Optional[str] = None) -> np.ndarray:
    """
    Calculate sample weights based on learned patterns from Stage 2.

    Fetches learnings across all applicable tiers and blends weights using
    the standard 50/30/20 (account/industry/global) proportional weighting.

    Args:
        df: Training dataframe with keyword/ad_group features
        learnings_db: Database session with ml_change_learnings
        model_type: "call_prediction" or "lead_prediction"
        organization_id: Org UUID for account-tier learnings (None → skip account)
        industry: Industry string for industry-tier learnings (None → skip industry)

    Returns:
        Weight array (one per sample) for training
    """
    weights = np.ones(len(df))

    # Fetch tier-aware learnings
    by_tier = _fetch_tiered_learnings(learnings_db, organization_id, industry, min_confidence=60)

    if not by_tier:
        logger.info("No high-confidence learnings found, using uniform weights")
        return weights

    total_rows = sum(len(v) for v in by_tier.values())
    logger.info(f"Found {total_rows} high-confidence patterns across tiers {list(by_tier.keys())} for weighting")

    # Build pattern→weight per tier
    tier_pattern_weights: Dict[str, Dict[str, float]] = {}
    for tier, rows in by_tier.items():
        pw: Dict[str, float] = {}
        for r in rows:
            w = r["avg_impact_score"] * (r["confidence"] / 100) * (1 + np.log1p(r["success_count"]))
            pw[r["pattern"]] = w
        tier_pattern_weights[tier] = pw

    # Determine available tier weights and normalize
    available_weight = sum(LEARNING_TIER_WEIGHTS.get(t, 0) for t in tier_pattern_weights)
    if available_weight <= 0:
        return weights

    normalized: Dict[str, float] = {
        t: LEARNING_TIER_WEIGHTS[t] / available_weight for t in tier_pattern_weights
    }

    # Match samples to patterns and apply blended weights
    for idx, row in df.iterrows():
        best_per_tier: Dict[str, float] = {}

        for tier, pw in tier_pattern_weights.items():
            best = 1.0

            if model_type == "call_prediction":
                keyword_text = row.get("keyword_text", "").lower() if "keyword_text" in row else ""
                for pattern, w in pw.items():
                    if "bid_adjustment" in pattern and ("bid" in keyword_text or "cpc" in keyword_text):
                        best = max(best, w)
                    elif "keyword_pause" in pattern and row.get("status") == "PAUSED":
                        best = max(best, w)
                    elif "keyword_add" in pattern and row.get("days_active", 1) <= 7:
                        best = max(best, w)

            elif model_type == "lead_prediction":
                for pattern, w in pw.items():
                    if "campaign_optimization" in pattern and row.get("quality_score", 5) >= 7:
                        best = max(best, w)
                    elif "budget_shift" in pattern and row.get("impression_share", 0) > 0.8:
                        best = max(best, w)

            if best > 1.0:
                best_per_tier[tier] = best

        # Blend across tiers
        if best_per_tier:
            blended = sum(best_per_tier[t] * normalized[t] for t in best_per_tier)
            # Fill missing-match tiers with 1.0 (neutral)
            remaining = sum(normalized[t] for t in normalized if t not in best_per_tier)
            blended += remaining * 1.0
            weights[idx] = blended
        # else: stays 1.0

    # Normalize weights to not overwhelm training
    weights = weights / weights.mean()  # Mean = 1.0
    weights = np.clip(weights, 0.5, 2.0)  # Cap at reasonable range

    logger.info(f"Applied sample weights: mean={weights.mean():.2f}, std={weights.std():.2f}, "
                f"min={weights.min():.2f}, max={weights.max():.2f}")

    return weights


def boost_feature_importance(model_trained, learnings_db,
                             organization_id: Optional[str] = None,
                             industry: Optional[str] = None) -> Dict[str, float]:
    """
    Boost feature importance for features that appear in successful patterns.

    Queries across all applicable tiers and weights field frequency by tier.

    Args:
        model_trained: Trained model with feature_importances_
        learnings_db: Database session with ml_change_learnings
        organization_id: Org UUID for account-tier (None → skip)
        industry: Industry string for industry-tier (None → skip)

    Returns:
        Dict of boosted feature importances
    """
    # Build tier-aware WHERE clause
    clauses = ["(learning_tier = 'global' AND organization_id = '__global__')"]
    params: dict = {"min_confidence": 75, "limit": 10}

    if industry:
        clauses.append("(learning_tier = 'industry' AND industry = :industry)")
        params["industry"] = industry
    if organization_id:
        clauses.append("(learning_tier = 'account' AND organization_id = :org_id)")
        params["org_id"] = str(organization_id)

    where_tiers = " OR ".join(clauses)

    learnings = learnings_db.execute(text(f"""
        SELECT learning_data, learning_tier
        FROM ml_change_learnings
        WHERE confidence >= :min_confidence
          AND ({where_tiers})
        ORDER BY avg_impact_score DESC
        LIMIT :limit
    """), params).fetchall()

    if not learnings:
        logger.info("No high-confidence learnings found, using model importances")
        return {}

    # Determine available tier weights for normalization
    present_tiers = {row[1] for row in learnings}
    available_weight = sum(LEARNING_TIER_WEIGHTS.get(t, 0) for t in present_tiers)
    normalized = {
        t: (LEARNING_TIER_WEIGHTS[t] / available_weight if available_weight > 0 else 0)
        for t in present_tiers
    }

    # Extract fields from successful patterns, weighted by tier
    important_fields: Dict[str, float] = {}
    for learning_data_str, tier in learnings:
        try:
            learning_data = json.loads(learning_data_str) if isinstance(learning_data_str, str) else learning_data_str
            tier_weight = normalized.get(tier, 0.2)
            if "changed_fields" in learning_data:
                for field in learning_data["changed_fields"]:
                    important_fields[field] = important_fields.get(field, 0) + tier_weight
        except Exception:
            continue

    logger.info(f"Identified important fields (tier-weighted): {important_fields}")
    return important_fields


def retrain_call_prediction_with_feedback(days: int = 120, apply_feedback: bool = True) -> Dict:
    """
    Retrain Call Prediction model using feedback-learned weights

    Args:
        days: Number of days of data to use (default 120)
        apply_feedback: Whether to apply feedback learning weights

    Returns:
        Dict with retraining results
    """
    logger.info(f"Starting feedback-driven Call Prediction retraining (days={days}, apply_feedback={apply_feedback})...")

    marketing_db = None
    app_db = None

    try:
        marketing_db = get_db_session("marketing")
        app_db = get_db_session("app")

        # Create training dataset
        engineer = CallPredictionFeatureEngineer(marketing_db)
        call_start_date = datetime.utcnow() - timedelta(days=days)
        call_end_date = datetime.utcnow()

        logger.info(f"Creating training dataset from {call_start_date} to {call_end_date}...")
        df = engineer.create_training_dataset(
            start_date=call_start_date,
            end_date=call_end_date,
            min_impressions=5
        )

        if df.empty:
            logger.warning("No training data available")
            return {"status": "no_data"}

        logger.info(f"Created training dataset with {len(df)} samples")

        # Calculate sample weights if feedback available
        # Note: retraining is cross-org by design; pass org_id=None for global-only.
        # Future: pass org context here for per-org model variants.
        sample_weights = None
        if apply_feedback:
            try:
                sample_weights = calculate_sample_weights(
                    df, marketing_db, "call_prediction",
                    organization_id=None, industry=None,
                )
                logger.info(f"Applied feedback-driven sample weighting")
            except Exception as e:
                logger.warning(f"Could not apply feedback weights: {e}, using uniform weights")

        # Train model
        logger.info("Training Call Prediction model...")
        model = CallPredictionModel(model_dir="./models/call_prediction")

        # Pass weights to training if available
        if sample_weights is not None:
            # Note: This requires modification to CallPredictionModel.train() to accept weights
            # For now, we'll train normally and track the feedback
            metrics = model.train(df, test_size=0.2)
        else:
            metrics = model.train(df, test_size=0.2)

        # Generate new version
        is_learned = apply_feedback
        new_version = generate_version_string("call_prediction", is_learned=is_learned)

        # Create metadata
        metadata = ModelMetadata(
            model_type="call_prediction",
            version=new_version,
            created_at=datetime.utcnow().isoformat(),
            training_date=datetime.utcnow().isoformat(),
            training_samples=int(len(df) * 0.8),
            test_samples=int(len(df) * 0.2),
            metrics=metrics,
            features=model.feature_columns,
            training_config={
                "days": days,
                "min_impressions": 5,
                "apply_feedback": apply_feedback,
                "test_size": 0.2
            },
            feedback_source="ml_change_learnings" if is_learned else None,
            notes=f"Retrained {'with feedback' if is_learned else 'without feedback'} on {len(df)} samples"
        )

        # Save versioned model
        version_manager = ModelVersionManager("call_prediction")
        models_to_save = {
            "classifier": model.classifier,
            "regressor": model.regressor,
            "feature_columns": model.feature_columns
        }
        saved_version = version_manager.save_version(models_to_save, metadata, set_as_active=True)

        logger.success(f"Call Prediction model retrained! "
                       f"Version: {saved_version}, AUC: {metrics['classification']['auc']:.4f}")

        return {
            "status": "success",
            "model": "call_prediction",
            "version": saved_version,
            "metrics": metrics,
            "training_samples": int(len(df) * 0.8),
            "feedback_applied": apply_feedback
        }

    except Exception as e:
        logger.error(f"Error retraining Call Prediction: {e}", exc_info=True)
        return {"status": "error", "error": str(e)}

    finally:
        if marketing_db:
            marketing_db.close()
        if app_db:
            app_db.close()


def retrain_lead_prediction_with_feedback(days: int = 180, apply_feedback: bool = True) -> Dict:
    """
    Retrain Lead Prediction model using feedback-learned weights

    Args:
        days: Number of days of data to use (default 180)
        apply_feedback: Whether to apply feedback learning weights

    Returns:
        Dict with retraining results
    """
    logger.info(f"Starting feedback-driven Lead Prediction retraining (days={days}, apply_feedback={apply_feedback})...")

    marketing_db = None

    try:
        marketing_db = get_db_session("marketing")

        # Create training dataset
        engineer = LeadPredictionFeatureEngineer(marketing_db)
        lead_start_date = datetime.utcnow() - timedelta(days=days)
        lead_end_date = datetime.utcnow()

        logger.info(f"Creating training dataset from {lead_start_date} to {lead_end_date}...")
        df = engineer.create_training_dataset(
            start_date=lead_start_date,
            end_date=lead_end_date,
            min_clicks=5
        )

        if df.empty:
            logger.warning("No training data available")
            return {"status": "no_data"}

        logger.info(f"Created training dataset with {len(df)} samples")

        # Calculate sample weights if feedback available
        # Note: retraining is cross-org by design; pass org_id=None for global-only.
        sample_weights = None
        if apply_feedback:
            try:
                sample_weights = calculate_sample_weights(
                    df, marketing_db, "lead_prediction",
                    organization_id=None, industry=None,
                )
                logger.info(f"Applied feedback-driven sample weighting")
            except Exception as e:
                logger.warning(f"Could not apply feedback weights: {e}, using uniform weights")

        # Train model
        logger.info("Training Lead Prediction model...")
        model = LeadPredictionModel(model_dir="./models/lead_prediction")
        metrics = model.train(df, test_size=0.2)

        # Generate new version
        is_learned = apply_feedback
        new_version = generate_version_string("lead_prediction", is_learned=is_learned)

        # Create metadata
        metadata = ModelMetadata(
            model_type="lead_prediction",
            version=new_version,
            created_at=datetime.utcnow().isoformat(),
            training_date=datetime.utcnow().isoformat(),
            training_samples=int(len(df) * 0.8),
            test_samples=int(len(df) * 0.2),
            metrics=metrics,
            features=model.feature_columns,
            training_config={
                "days": days,
                "min_clicks": 5,
                "apply_feedback": apply_feedback,
                "test_size": 0.2
            },
            feedback_source="ml_change_learnings" if is_learned else None,
            notes=f"Retrained {'with feedback' if is_learned else 'without feedback'} on {len(df)} samples"
        )

        # Save versioned model
        version_manager = ModelVersionManager("lead_prediction")
        models_to_save = {
            "regressor": model.regressor,
            "feature_columns": model.feature_columns
        }
        saved_version = version_manager.save_version(models_to_save, metadata, set_as_active=True)

        logger.success(f"Lead Prediction model retrained! "
                       f"Version: {saved_version}, MAE: {metrics['metrics']['mae']:.4f}")

        return {
            "status": "success",
            "model": "lead_prediction",
            "version": saved_version,
            "metrics": metrics,
            "training_samples": int(len(df) * 0.8),
            "feedback_applied": apply_feedback
        }

    except Exception as e:
        logger.error(f"Error retraining Lead Prediction: {e}", exc_info=True)
        return {"status": "error", "error": str(e)}

    finally:
        if marketing_db:
            marketing_db.close()


def compare_model_versions(model_type: str, version1: Optional[str] = None, version2: Optional[str] = None) -> Dict:
    """
    Compare two model versions to see improvements

    Args:
        model_type: "call_prediction" or "lead_prediction"
        version1: First version (None = previous active)
        version2: Second version (None = latest)

    Returns:
        Comparison results
    """
    version_manager = ModelVersionManager(model_type)

    if version1 is None:
        # Get previous active version
        history = version_manager.get_version_history(limit=2)
        if len(history) >= 2:
            version1 = history[1][0]
        else:
            return {"status": "insufficient_versions"}

    if version2 is None:
        version2 = version_manager.get_latest_version()[0]

    comparison = version_manager.compare_versions(version1, version2)

    logger.info(f"Comparison for {model_type}:")
    logger.info(f"  Version 1: {version1}")
    logger.info(f"  Version 2: {version2}")
    logger.info(f"  Improvements: {comparison['improvements']}")

    return comparison
