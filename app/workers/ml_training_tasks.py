"""
ML Model Training Tasks

Celery tasks for automated model retraining and learning from feedback.
"""
from celery import shared_task
from datetime import datetime, timedelta
from loguru import logger
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.core.config import settings
from app.ml.call_prediction import (
    CallPredictionFeatureEngineer,
    CallPredictionModel
)
from app.ml.lead_prediction import (
    LeadPredictionFeatureEngineer,
    LeadPredictionModel
)
from app.models.recommendation_feedback import RecommendationFeedback
from app.workers.recommendation_linkage_tasks import link_recommendations_to_changes
from app.ml.feedback_driven_training import (
    retrain_call_prediction_with_feedback,
    retrain_lead_prediction_with_feedback,
    compare_model_versions
)


@shared_task(name='retrain_ml_models')
def retrain_ml_models():
    """
    Retrain ML models with latest data.
    Run this weekly or monthly to keep models fresh.
    """
    logger.info("Starting scheduled ML model retraining...")

    # Create database connection
    DATABASE_URL = (
        f"postgresql://{settings.POSTGRES_USER}:{settings.POSTGRES_PASSWORD}"
        f"@{settings.POSTGRES_SERVER}:{settings.POSTGRES_PORT}/{settings.POSTGRES_DB}"
    )

    engine = create_engine(DATABASE_URL)
    SessionLocal = sessionmaker(bind=engine)
    db = SessionLocal()

    try:
        results = {}

        # Retrain Call Prediction Model
        logger.info("Retraining Call Prediction Model...")
        try:
            call_engineer = CallPredictionFeatureEngineer(db)
            call_start_date = datetime.now() - timedelta(days=120)
            call_end_date = datetime.now()

            call_df = call_engineer.create_training_dataset(
                start_date=call_start_date,
                end_date=call_end_date,
                min_impressions=5
            )

            if not call_df.empty:
                logger.info(f"Call Prediction training dataset: {len(call_df)} samples")
                call_model = CallPredictionModel(model_dir="./models/call_prediction")
                call_metrics = call_model.train(call_df, test_size=0.2)
                call_model.save()
                logger.success(f"Call Prediction retraining complete! AUC: {call_metrics['classification']['auc']:.4f}")
                results['call_prediction'] = {
                    "status": "success",
                    "samples": len(call_df),
                    "auc": call_metrics['classification']['auc']
                }
            else:
                logger.warning("No training data for Call Prediction")
                results['call_prediction'] = {"status": "skipped", "reason": "no_data"}
        except Exception as e:
            logger.error(f"Error retraining Call Prediction: {e}")
            results['call_prediction'] = {"status": "error", "error": str(e)}

        # Retrain Lead Prediction Model
        logger.info("Retraining Lead Prediction Model...")
        try:
            lead_engineer = LeadPredictionFeatureEngineer(db)
            lead_start_date = datetime.now() - timedelta(days=180)
            lead_end_date = datetime.now()

            lead_df = lead_engineer.create_training_dataset(
                start_date=lead_start_date,
                end_date=lead_end_date,
                min_clicks=5
            )

            if not lead_df.empty:
                logger.info(f"Lead Prediction training dataset: {len(lead_df)} samples")
                lead_model = LeadPredictionModel(model_dir="./models/lead_prediction")
                lead_metrics = lead_model.train(lead_df, test_size=0.2)
                lead_model.save()
                logger.success(f"Lead Prediction retraining complete! MAE: {lead_metrics['metrics']['mae']:.4f}, R²: {lead_metrics['metrics']['r2']:.4f}")
                results['lead_prediction'] = {
                    "status": "success",
                    "samples": len(lead_df),
                    "mae": lead_metrics['metrics']['mae'],
                    "r2": lead_metrics['metrics']['r2']
                }
            else:
                logger.warning("No training data for Lead Prediction")
                results['lead_prediction'] = {"status": "skipped", "reason": "no_data"}
        except Exception as e:
            logger.error(f"Error retraining Lead Prediction: {e}")
            results['lead_prediction'] = {"status": "error", "error": str(e)}

        return {
            "status": "success",
            "models": results,
            "timestamp": datetime.now().isoformat()
        }

    except Exception as e:
        logger.error(f"Error during model retraining: {e}")
        return {"status": "error", "error": str(e), "timestamp": datetime.now().isoformat()}
    finally:
        db.close()


@shared_task(name='learn_from_feedback')
def learn_from_feedback():
    """
    Analyze recommendation feedback and incorporate learnings.
    This creates a feedback loop for continuous improvement.
    """
    logger.info("Starting feedback learning process...")

    DATABASE_URL = (
        f"postgresql://{settings.APP_DB_SERVER}:{settings.APP_DB_USER}:{settings.APP_DB_PASSWORD}"
        f"@{settings.APP_DB_SERVER}:{settings.APP_DB_PORT}/{settings.APP_DB_NAME}"
    )

    engine = create_engine(DATABASE_URL)
    SessionLocal = sessionmaker(bind=engine)
    db = SessionLocal()

    try:
        # Get recent feedback that has been measured
        recent_feedback = db.query(RecommendationFeedback).filter(
            RecommendationFeedback.feedback_status == 'measured',
            RecommendationFeedback.success.isnot(None),
            RecommendationFeedback.measurement_date >= datetime.now() - timedelta(days=30)
        ).all()

        if not recent_feedback:
            logger.info("No recent feedback to learn from")
            return {"status": "no_feedback"}

        # Analyze feedback patterns
        successful_patterns = []
        failed_patterns = []

        for feedback in recent_feedback:
            pattern = {
                'type': feedback.recommendation_type,
                'campaign_id': feedback.campaign_id,
                'success': feedback.success,
                'impact_score': feedback.impact_score,
                'confidence': feedback.confidence_score
            }

            if feedback.success:
                successful_patterns.append(pattern)
            else:
                failed_patterns.append(pattern)

        logger.info(f"Analyzed {len(recent_feedback)} feedback items")
        logger.info(f"Successful: {len(successful_patterns)}, Failed: {len(failed_patterns)}")

        # TODO: Implement feedback incorporation into model training
        # This could involve:
        # 1. Adjusting feature weights based on success patterns
        # 2. Creating new training samples from feedback
        # 3. Fine-tuning model hyperparameters

        return {
            "status": "success",
            "feedback_analyzed": len(recent_feedback),
            "successful": len(successful_patterns),
            "failed": len(failed_patterns)
        }

    except Exception as e:
        logger.error(f"Error during feedback learning: {e}")
        return {"status": "error", "error": str(e)}
    finally:
        db.close()


@shared_task(name='evaluate_model_performance')
def evaluate_model_performance():
    """
    Evaluate current model performance against recent data.
    Helps detect model drift and degradation.
    """
    logger.info("Evaluating model performance...")

    # Implementation would:
    # 1. Load current models
    # 2. Test on recent data (last 7 days)
    # 3. Compare metrics to baseline
    # 4. Alert if performance degrades

    return {"status": "not_implemented"}


@shared_task(name='link_recs_to_changes')
def link_recs_to_changes():
    """
    Celery task wrapper for linking recommendations to Google Ads changes.

    Scheduled to run daily to process implemented recommendations and match them
    to actual Google Ads change events in the marketing database.

    This is the first step in the ML feedback loop:
    Recommendation → Google Ads Change → Outcome Measured → Learning Extracted
    """
    logger.info("Starting recommendation-to-change linkage task...")

    result = link_recommendations_to_changes()

    if result['status'] == 'success':
        logger.success(
            f"Linkage task completed: {result['linked']} linked, "
            f"{result['ambiguous']} ambiguous, {result['no_match']} no match"
        )
    else:
        logger.error(f"Linkage task failed: {result.get('error', 'Unknown error')}")

    return result


@shared_task(name='retrain_with_feedback')
def retrain_with_feedback():
    """
    STAGE 3: Retrain ML models using feedback-learned patterns.

    Uses learnings extracted from successful Google Ads changes (Stage 2)
    to improve model training via sample weighting and feature importance.

    This task:
    1. Extracts ml_change_learnings from database
    2. Calculates sample weights based on successful patterns
    3. Retrains both Call Prediction and Lead Prediction models
    4. Saves new versions with feedback metadata
    5. Compares against previous versions

    Scheduled: Weekly (Sunday at 5:00 AM UTC) or can be triggered manually
    """
    logger.info("Starting Stage 3: Feedback-Driven Model Retraining...")

    results = {}

    # Retrain Call Prediction with feedback
    logger.info("Retraining Call Prediction model with feedback...")
    try:
        call_result = retrain_call_prediction_with_feedback(days=120, apply_feedback=True)
        results['call_prediction'] = call_result

        if call_result['status'] == 'success':
            logger.success(
                f"Call Prediction retrained: Version {call_result['version']}, "
                f"AUC: {call_result['metrics']['classification']['auc']:.4f}"
            )

            # Compare with previous version
            try:
                comparison = compare_model_versions("call_prediction")
                if 'improvements' in comparison:
                    logger.info(f"Call Prediction improvements: {comparison['improvements']}")
            except Exception as e:
                logger.warning(f"Could not compare Call Prediction versions: {e}")

    except Exception as e:
        logger.error(f"Error retraining Call Prediction: {e}")
        results['call_prediction'] = {"status": "error", "error": str(e)}

    # Retrain Lead Prediction with feedback
    logger.info("Retraining Lead Prediction model with feedback...")
    try:
        lead_result = retrain_lead_prediction_with_feedback(days=180, apply_feedback=True)
        results['lead_prediction'] = lead_result

        if lead_result['status'] == 'success':
            logger.success(
                f"Lead Prediction retrained: Version {lead_result['version']}, "
                f"MAE: {lead_result['metrics']['metrics']['mae']:.4f}"
            )

            # Compare with previous version
            try:
                comparison = compare_model_versions("lead_prediction")
                if 'improvements' in comparison:
                    logger.info(f"Lead Prediction improvements: {comparison['improvements']}")
            except Exception as e:
                logger.warning(f"Could not compare Lead Prediction versions: {e}")

    except Exception as e:
        logger.error(f"Error retraining Lead Prediction: {e}")
        results['lead_prediction'] = {"status": "error", "error": str(e)}

    logger.success("Stage 3 feedback-driven retraining complete!")

    return {
        "status": "success",
        "stage": "3_feedback_retraining",
        "models": results,
        "timestamp": datetime.now().isoformat()
    }