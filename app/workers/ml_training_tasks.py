"""
ML Model Training Tasks

Celery tasks for automated model retraining and learning from feedback.
"""
from celery import shared_task
from datetime import datetime, timedelta
from loguru import logger

from app.db.session import SessionLocal, get_unscoped_session, get_org_scoped_session
from app.ml.call_prediction import (
    CallPredictionFeatureEngineer,
    CallPredictionModel
)
from app.ml.lead_prediction import (
    LeadPredictionFeatureEngineer,
    LeadPredictionModel
)
from app.workers.recommendation_linkage_tasks import link_recommendations_to_changes


@shared_task(name='retrain_ml_models')
def retrain_ml_models():
    """
    Retrain ML models with latest data.
    Run this weekly or monthly to keep models fresh.
    """
    logger.info("Starting scheduled ML model retraining...")

    db = get_unscoped_session()

    try:
        results = {}

        # Retrain Call Prediction Model
        logger.info("Retraining Call Prediction Model...")
        try:
            call_training_started_at = datetime.now()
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

                call_version_string = "unknown"
                try:
                    from app.ml.model_registry import UnifiedModelVersionManager
                    mgr = UnifiedModelVersionManager("call_prediction", db)
                    call_version_string = mgr.next_version_string()
                    mgr.register_version(
                        models={
                            "classifier": call_model.classifier,
                            "regressor": call_model.regressor,
                            "feature_columns": call_model.feature_columns,
                        },
                        version_string=call_version_string,
                        metrics=call_metrics,
                        feature_columns=call_model.feature_columns or [],
                        training_data_info={
                            "samples": len(call_df),
                            "lookback_days": 120,
                            "min_impressions": 5,
                        },
                        training_started_at=call_training_started_at,
                        set_as_active=True,
                    )
                    logger.info(f"Registered call_prediction model version {call_version_string}")
                except Exception as reg_err:
                    logger.warning(f"Failed to register call_prediction model version: {reg_err}")

                logger.success(f"Call Prediction retraining complete! AUC: {call_metrics['classification']['auc']:.4f}")
                results['call_prediction'] = {
                    "status": "success",
                    "version": call_version_string,
                    "samples": len(call_df),
                    "auc": call_metrics['classification']['auc']
                }
            else:
                logger.warning("No training data for Call Prediction")
                results['call_prediction'] = {"status": "skipped", "reason": "no_data"}
        except Exception as e:
            logger.exception(f"Error retraining Call Prediction: {e}")
            results['call_prediction'] = {"status": "error", "error": str(e)}

        # Retrain Lead Prediction Model
        logger.info("Retraining Lead Prediction Model...")
        try:
            lead_training_started_at = datetime.now()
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

                lead_version_string = "unknown"
                try:
                    from app.ml.model_registry import UnifiedModelVersionManager
                    mgr = UnifiedModelVersionManager("lead_prediction", db)
                    lead_version_string = mgr.next_version_string()
                    mgr.register_version(
                        models={
                            "regressor": lead_model.regressor,
                            "feature_columns": lead_model.feature_columns,
                        },
                        version_string=lead_version_string,
                        metrics=lead_metrics,
                        feature_columns=lead_model.feature_columns or [],
                        training_data_info={
                            "samples": len(lead_df),
                            "lookback_days": 180,
                            "min_clicks": 5,
                        },
                        training_started_at=lead_training_started_at,
                        set_as_active=True,
                    )
                    logger.info(f"Registered lead_prediction model version {lead_version_string}")
                except Exception as reg_err:
                    logger.warning(f"Failed to register lead_prediction model version: {reg_err}")

                logger.success(f"Lead Prediction retraining complete! MAE: {lead_metrics['metrics']['mae']:.4f}, R²: {lead_metrics['metrics']['r2']:.4f}")
                results['lead_prediction'] = {
                    "status": "success",
                    "version": lead_version_string,
                    "samples": len(lead_df),
                    "mae": lead_metrics['metrics']['mae'],
                    "r2": lead_metrics['metrics']['r2']
                }
            else:
                logger.warning("No training data for Lead Prediction")
                results['lead_prediction'] = {"status": "skipped", "reason": "no_data"}
        except Exception as e:
            logger.exception(f"Error retraining Lead Prediction: {e}")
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


@shared_task(name='evaluate_model_performance')
def evaluate_model_performance(evaluation_days: int = 7):
    """
    Evaluate current model performance against recent data.
    Helps detect model drift and degradation.

    Args:
        evaluation_days: Number of recent days to evaluate on (default: 7)

    Returns:
        Dictionary with performance metrics and drift detection results
    """
    logger.info(f"Evaluating model performance on last {evaluation_days} days...")

    db = get_unscoped_session()

    results = {
        "status": "success",
        "evaluation_period_days": evaluation_days,
        "models": {},
        "drift_detected": False,
        "alerts": [],
        "timestamp": datetime.now().isoformat()
    }

    try:
        # Evaluate Call Prediction Model
        logger.info("Evaluating Call Prediction Model...")
        try:
            call_engineer = CallPredictionFeatureEngineer(db)
            call_end_date = datetime.now()
            call_start_date = call_end_date - timedelta(days=evaluation_days)

            call_df = call_engineer.create_training_dataset(
                start_date=call_start_date,
                end_date=call_end_date,
                min_impressions=1
            )

            if not call_df.empty and len(call_df) >= 10:
                call_model = CallPredictionModel(model_dir="./models/call_prediction")
                call_model.load()

                # Evaluate on recent data
                call_metrics = call_model.evaluate(call_df)

                results["models"]["call_prediction"] = {
                    "status": "evaluated",
                    "samples": len(call_df),
                    "metrics": call_metrics,
                    "evaluation_date": datetime.now().isoformat()
                }

                # Check for drift (compare to baseline thresholds)
                if call_metrics.get("classification", {}).get("auc", 1.0) < 0.65:
                    results["drift_detected"] = True
                    results["alerts"].append({
                        "model": "call_prediction",
                        "type": "performance_degradation",
                        "message": f"Call Prediction AUC dropped to {call_metrics['classification']['auc']:.3f} (threshold: 0.65)",
                        "severity": "warning"
                    })
                    logger.warning(f"Call Prediction performance degradation detected: AUC={call_metrics['classification']['auc']:.3f}")

            else:
                results["models"]["call_prediction"] = {
                    "status": "insufficient_data",
                    "samples": len(call_df) if not call_df.empty else 0,
                    "message": "Not enough recent data for evaluation"
                }

        except FileNotFoundError:
            results["models"]["call_prediction"] = {
                "status": "not_trained",
                "message": "Model not found - needs training"
            }
        except Exception as e:
            logger.error(f"Error evaluating Call Prediction: {e}")
            results["models"]["call_prediction"] = {
                "status": "error",
                "error": str(e)
            }

        # Evaluate Lead Prediction Model
        logger.info("Evaluating Lead Prediction Model...")
        try:
            lead_engineer = LeadPredictionFeatureEngineer(db)
            lead_end_date = datetime.now()
            lead_start_date = lead_end_date - timedelta(days=evaluation_days)

            lead_df = lead_engineer.create_training_dataset(
                start_date=lead_start_date,
                end_date=lead_end_date,
                min_clicks=1
            )

            if not lead_df.empty and len(lead_df) >= 10:
                lead_model = LeadPredictionModel(model_dir="./models/lead_prediction")
                lead_model.load()

                # Evaluate on recent data
                lead_metrics = lead_model.evaluate(lead_df)

                results["models"]["lead_prediction"] = {
                    "status": "evaluated",
                    "samples": len(lead_df),
                    "metrics": lead_metrics,
                    "evaluation_date": datetime.now().isoformat()
                }

                # Check for drift (R² dropping significantly or MAE increasing)
                r2 = lead_metrics.get("metrics", {}).get("r2", 1.0)
                if r2 < 0.3:
                    results["drift_detected"] = True
                    results["alerts"].append({
                        "model": "lead_prediction",
                        "type": "performance_degradation",
                        "message": f"Lead Prediction R² dropped to {r2:.3f} (threshold: 0.3)",
                        "severity": "warning"
                    })
                    logger.warning(f"Lead Prediction performance degradation detected: R²={r2:.3f}")

            else:
                results["models"]["lead_prediction"] = {
                    "status": "insufficient_data",
                    "samples": len(lead_df) if not lead_df.empty else 0,
                    "message": "Not enough recent data for evaluation"
                }

        except FileNotFoundError:
            results["models"]["lead_prediction"] = {
                "status": "not_trained",
                "message": "Model not found - needs training"
            }
        except Exception as e:
            logger.error(f"Error evaluating Lead Prediction: {e}")
            results["models"]["lead_prediction"] = {
                "status": "error",
                "error": str(e)
            }

        # Summary
        evaluated_count = sum(1 for m in results["models"].values() if m.get("status") == "evaluated")
        logger.info(f"Model evaluation complete: {evaluated_count} models evaluated, drift_detected={results['drift_detected']}")

        if results["drift_detected"]:
            logger.warning(f"Model drift detected! Alerts: {len(results['alerts'])}")

        return results

    except Exception as e:
        logger.error(f"Error during model evaluation: {e}")
        return {
            "status": "error",
            "error": str(e),
            "timestamp": datetime.now().isoformat()
        }
    finally:
        db.close()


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


