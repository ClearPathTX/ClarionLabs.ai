"""
Meta Ads ML Model Training Tasks

Celery tasks for training and retraining Meta Ads ML models:
- Lead Prediction Model
- Creative Performance Model
- Fatigue Detection Model
- Demographic Optimizer
- Anomaly Detection Model
"""

from celery import shared_task
from datetime import datetime, timedelta
from loguru import logger
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from typing import Optional, List, Dict

from app.core.config import settings


def get_db_session():
    """Create a database session for Celery tasks."""
    DATABASE_URL = (
        f"postgresql://{settings.POSTGRES_USER}:{settings.POSTGRES_PASSWORD}"
        f"@{settings.POSTGRES_SERVER}:{settings.POSTGRES_PORT}/{settings.POSTGRES_DB}"
    )
    engine = create_engine(DATABASE_URL)
    SessionLocal = sessionmaker(bind=engine)
    return SessionLocal()


@shared_task(name='train_meta_model')
def train_meta_model(
    model_type: str,
    lookback_days: int = 120,
    account_ids: Optional[List[str]] = None
) -> Dict:
    """
    Train a specific Meta ML model.

    Args:
        model_type: One of 'lead', 'creative', 'fatigue', 'demographic', 'anomaly'
        lookback_days: Days of historical data to use
        account_ids: Optional list of account IDs to filter

    Returns:
        Dictionary with training results
    """
    logger.info(f"Starting Meta {model_type} model training...")

    db = get_db_session()
    start_date = datetime.now() - timedelta(days=lookback_days)
    end_date = datetime.now()

    try:
        if model_type == 'lead':
            return _train_lead_model(db, start_date, end_date, account_ids)

        elif model_type == 'creative':
            return _train_creative_model(db, start_date, end_date, account_ids)

        elif model_type == 'fatigue':
            return _train_fatigue_model(db, lookback_days, account_ids)

        elif model_type == 'demographic':
            return _train_demographic_model(db, start_date, end_date, account_ids)

        elif model_type == 'anomaly':
            return _train_anomaly_model(db, lookback_days, account_ids)

        else:
            return {
                "model": model_type,
                "status": "error",
                "error": f"Unknown model type: {model_type}"
            }

    except Exception as e:
        logger.error(f"Error training {model_type} model: {e}")
        return {
            "model": model_type,
            "status": "error",
            "error": str(e)
        }
    finally:
        db.close()


def _train_lead_model(db, start_date, end_date, account_ids) -> Dict:
    """Train the Meta lead prediction model."""
    from app.ml.meta_lead_prediction import (
        MetaLeadPredictionModel,
        MetaLeadFeatureEngineer
    )

    logger.info("Training Meta Lead Prediction Model...")
    training_started_at = datetime.now()

    engineer = MetaLeadFeatureEngineer(db)
    df = engineer.create_training_dataset(
        start_date=start_date,
        end_date=end_date,
        min_impressions=100,
        account_ids=account_ids
    )

    if df.empty:
        logger.warning("No training data for Meta Lead Prediction")
        return {
            "model": "lead",
            "status": "skipped",
            "reason": "no_data"
        }

    logger.info(f"Meta Lead Prediction training dataset: {len(df)} samples")

    model = MetaLeadPredictionModel(model_dir="./models/meta_lead_prediction")
    metrics = model.train(df, test_size=0.2)

    if 'error' in metrics:
        return {
            "model": "lead",
            "status": "error",
            "error": metrics['error']
        }

    model.save()

    # Register in DB-backed version registry
    version_string = "unknown"
    try:
        from app.ml.model_registry import UnifiedModelVersionManager
        mgr = UnifiedModelVersionManager("lead", db)
        version_string = mgr.next_version_string()
        mgr.register_version(
            models={
                "regressor": model.regressor,
                "feature_columns": model.feature_columns,
                "label_encoders": model.label_encoders,
            },
            version_string=version_string,
            metrics=metrics.get('metrics', {}),
            feature_columns=model.feature_columns or [],
            training_data_info={
                "samples": len(df),
                "start_date": str(start_date.date()),
                "end_date": str(end_date.date()),
                "train_samples": metrics.get('train_samples'),
                "test_samples": metrics.get('test_samples'),
            },
            training_started_at=training_started_at,
            set_as_active=True,
        )
        logger.info(f"Registered lead model version {version_string}")
    except Exception as reg_err:
        logger.warning(f"Failed to register lead model version: {reg_err}")

    logger.success(
        f"Meta Lead Prediction training complete! "
        f"MAE: {metrics['metrics']['mae']:.4f}, R²: {metrics['metrics']['r2']:.4f}"
    )

    return {
        "model": "lead",
        "status": "success",
        "version": version_string,
        "samples": len(df),
        "metrics": metrics['metrics'],
        "feature_importance": metrics.get('feature_importance', [])[:5]
    }


def _train_creative_model(db, start_date, end_date, account_ids) -> Dict:
    """Train the Meta creative performance model."""
    from app.ml.meta_creative_prediction import (
        MetaCreativePerformanceModel,
        MetaCreativeFeatureEngineer
    )

    logger.info("Training Meta Creative Performance Model...")
    training_started_at = datetime.now()

    engineer = MetaCreativeFeatureEngineer(db)
    df = engineer.create_training_dataset(
        start_date=start_date,
        end_date=end_date,
        min_impressions=1000,
        account_ids=account_ids
    )

    if df.empty:
        logger.warning("No training data for Meta Creative Performance")
        return {
            "model": "creative",
            "status": "skipped",
            "reason": "no_data"
        }

    logger.info(f"Meta Creative Performance training dataset: {len(df)} samples")

    model = MetaCreativePerformanceModel(model_dir="./models/meta_creative_prediction")
    metrics = model.train(df, test_size=0.2)

    if 'error' in metrics:
        return {
            "model": "creative",
            "status": "error",
            "error": metrics['error']
        }

    model.save()

    # Register in DB-backed version registry
    version_string = "unknown"
    try:
        from app.ml.model_registry import UnifiedModelVersionManager
        mgr = UnifiedModelVersionManager("creative", db)
        version_string = mgr.next_version_string()
        model_artifacts = {
            "label_encoders": model.label_encoders,
            "feature_columns": model.feature_columns,
        }
        if model.ctr_model is not None:
            model_artifacts["ctr_model"] = model.ctr_model
        if model.cpl_model is not None:
            model_artifacts["cpl_model"] = model.cpl_model
        mgr.register_version(
            models=model_artifacts,
            version_string=version_string,
            metrics={"ctr": metrics.get('ctr', {}), "cpl": metrics.get('cpl', {})},
            feature_columns=model.feature_columns or [],
            training_data_info={
                "samples": len(df),
                "start_date": str(start_date.date()),
                "end_date": str(end_date.date()),
            },
            training_started_at=training_started_at,
            set_as_active=True,
        )
        logger.info(f"Registered creative model version {version_string}")
    except Exception as reg_err:
        logger.warning(f"Failed to register creative model version: {reg_err}")

    logger.success("Meta Creative Performance training complete!")

    return {
        "model": "creative",
        "status": "success",
        "version": version_string,
        "samples": len(df),
        "ctr_metrics": metrics.get('ctr', {}),
        "cpl_metrics": metrics.get('cpl', {}),
        "features_used": metrics.get('features_used')
    }


def _train_fatigue_model(db, lookback_days, account_ids) -> Dict:
    """Train the Meta fatigue detection model."""
    from app.ml.meta_fatigue_detection import (
        MetaFatigueDetector,
        MetaFatigueFeatureEngineer
    )

    logger.info("Training Meta Fatigue Detection Model...")
    training_started_at = datetime.now()

    engineer = MetaFatigueFeatureEngineer(db)
    df = engineer.create_training_dataset(
        lookback_days=lookback_days,
        account_ids=account_ids
    )

    if df.empty:
        logger.warning("No training data for Meta Fatigue Detection")
        return {
            "model": "fatigue",
            "status": "skipped",
            "reason": "no_data"
        }

    logger.info(f"Meta Fatigue Detection training dataset: {len(df)} samples")

    detector = MetaFatigueDetector(model_dir="./models/meta_fatigue_detection")
    metrics = detector.train(df, test_size=0.2)

    if 'error' in metrics:
        return {
            "model": "fatigue",
            "status": "error",
            "error": metrics['error']
        }

    # Skip persistence when training produced a degenerate single-class model.
    # Why: register_version writes metrics to JSONB; NaN AUC from a 0-positive
    # label distribution makes the row useless and can break JSON serialization.
    fatigued_count = int(metrics.get('fatigued_count') or 0)
    healthy_count = int(metrics.get('healthy_count') or 0)
    if fatigued_count == 0 or healthy_count == 0:
        logger.warning(
            f"Skipping fatigue model persistence: degenerate label distribution "
            f"(fatigued={fatigued_count}, healthy={healthy_count}). "
            f"FATIGUE_RULES may need re-tuning for current account data."
        )
        return {
            "model": "fatigue",
            "status": "skipped",
            "reason": "degenerate_labels",
            "samples": len(df),
            "fatigued_count": fatigued_count,
            "healthy_count": healthy_count,
        }

    detector.save()

    # Register in DB-backed version registry
    version_string = "unknown"
    try:
        from app.ml.model_registry import UnifiedModelVersionManager
        mgr = UnifiedModelVersionManager("fatigue", db)
        version_string = mgr.next_version_string()
        model_artifacts = {"classifier": detector.classifier}
        if detector.feature_columns:
            model_artifacts["feature_columns"] = detector.feature_columns
        mgr.register_version(
            models=model_artifacts,
            version_string=version_string,
            metrics=metrics.get('metrics', {}),
            feature_columns=detector.feature_columns or [],
            training_data_info={
                "samples": len(df),
                "lookback_days": lookback_days,
                "fatigued_count": fatigued_count,
                "healthy_count": healthy_count,
            },
            training_started_at=training_started_at,
            set_as_active=True,
        )
        logger.info(f"Registered fatigue model version {version_string}")
    except Exception as reg_err:
        logger.warning(f"Failed to register fatigue model version: {reg_err}")

    logger.success(
        f"Meta Fatigue Detection training complete! "
        f"AUC: {metrics['metrics']['auc']:.4f}, F1: {metrics['metrics']['f1']:.4f}"
    )

    return {
        "model": "fatigue",
        "status": "success",
        "version": version_string,
        "samples": len(df),
        "metrics": metrics['metrics'],
        "fatigued_count": metrics.get('fatigued_count'),
        "healthy_count": metrics.get('healthy_count')
    }


def _train_demographic_model(db, start_date, end_date, account_ids) -> Dict:
    """Train/setup the demographic optimizer."""
    from app.ml.meta_demographic_optimizer import (
        MetaDemographicOptimizer,
        MetaDemographicFeatureEngineer
    )

    logger.info("Setting up Meta Demographic Optimizer...")
    training_started_at = datetime.now()

    engineer = MetaDemographicFeatureEngineer(db)
    df = engineer.create_dataset(
        account_ids=account_ids,
        start_date=start_date,
        end_date=end_date
    )

    if df.empty:
        logger.warning("No training data for Meta Demographic Optimizer")
        return {
            "model": "demographic",
            "status": "skipped",
            "reason": "no_data"
        }

    logger.info(f"Meta Demographic Optimizer dataset: {len(df)} segments")

    optimizer = MetaDemographicOptimizer(model_dir="./models/meta_demographic_optimizer")

    # Analyze and cluster segments
    segments = optimizer.analyze_segments(df)
    cluster_result = optimizer.cluster_segments(segments)

    optimizer.save()

    # Register in DB-backed version registry
    version_string = "unknown"
    try:
        from app.ml.model_registry import UnifiedModelVersionManager
        mgr = UnifiedModelVersionManager("demographic", db)
        version_string = mgr.next_version_string()
        model_artifacts = {"scaler": optimizer.scaler}
        if optimizer.segment_clusters is not None:
            model_artifacts["segment_clusters"] = optimizer.segment_clusters
        if optimizer.cluster_model is not None:
            model_artifacts["cluster_model"] = optimizer.cluster_model
        mgr.register_version(
            models=model_artifacts,
            version_string=version_string,
            metrics={"n_clusters": cluster_result.get('n_clusters', 0)},
            training_data_info={
                "segments": len(df),
                "start_date": str(start_date.date()),
                "end_date": str(end_date.date()),
            },
            training_started_at=training_started_at,
            set_as_active=True,
        )
        logger.info(f"Registered demographic model version {version_string}")
    except Exception as reg_err:
        logger.warning(f"Failed to register demographic model version: {reg_err}")

    logger.success("Meta Demographic Optimizer setup complete!")

    return {
        "model": "demographic",
        "status": "success",
        "version": version_string,
        "segments": len(df),
        "clusters": cluster_result.get('n_clusters', 0)
    }


def _train_anomaly_model(db, lookback_days, account_ids) -> Dict:
    """Train the anomaly detection model."""
    from app.ml.meta_anomaly_detection import (
        MetaAnomalyDetector,
        MetaAnomalyFeatureEngineer
    )

    logger.info("Training Meta Anomaly Detection Model...")
    training_started_at = datetime.now()

    engineer = MetaAnomalyFeatureEngineer(db)

    # Get data for all accounts or specific ones
    if account_ids:
        df = engineer.get_daily_metrics(
            account_id=account_ids[0],
            lookback_days=lookback_days
        )
    else:
        df = engineer.get_daily_metrics(
            lookback_days=lookback_days
        )

    if df.empty:
        logger.warning("No training data for Meta Anomaly Detection")
        return {
            "model": "anomaly",
            "status": "skipped",
            "reason": "no_data"
        }

    logger.info(f"Meta Anomaly Detection training dataset: {len(df)} days")

    detector = MetaAnomalyDetector(model_dir="./models/meta_anomaly_detection")
    detector.fit(df)
    detector.save()

    baseline = detector.get_baseline_summary()

    # Register in DB-backed version registry
    version_string = "unknown"
    try:
        from app.ml.model_registry import UnifiedModelVersionManager
        mgr = UnifiedModelVersionManager("anomaly", db)
        version_string = mgr.next_version_string()
        model_artifacts = {
            "isolation_forest": detector.isolation_forest,
            "scaler": detector.scaler,
            "baseline_stats": detector.baseline_stats,
            "dbscan_params": detector.dbscan_params,
        }
        mgr.register_version(
            models=model_artifacts,
            version_string=version_string,
            metrics=baseline if isinstance(baseline, dict) else {},
            training_data_info={
                "days": len(df),
                "lookback_days": lookback_days,
            },
            training_started_at=training_started_at,
            set_as_active=True,
        )
        logger.info(f"Registered anomaly model version {version_string}")
    except Exception as reg_err:
        logger.warning(f"Failed to register anomaly model version: {reg_err}")

    logger.success("Meta Anomaly Detection training complete!")

    return {
        "model": "anomaly",
        "status": "success",
        "version": version_string,
        "days": len(df),
        "baseline": baseline
    }


@shared_task(name='retrain_all_meta_models')
def retrain_all_meta_models(
    lookback_days: int = 120,
    account_ids: Optional[List[str]] = None
) -> Dict:
    """
    Retrain all Meta ML models.

    This is typically run weekly to keep models fresh with new data.
    """
    logger.info("Starting scheduled Meta ML model retraining (all models)...")

    results = {}
    model_types = ['lead', 'creative', 'fatigue', 'demographic', 'anomaly']

    for model_type in model_types:
        try:
            result = train_meta_model.apply(
                args=[model_type, lookback_days, account_ids]
            ).get()
            results[model_type] = result
        except Exception as e:
            logger.error(f"Error training {model_type} model: {e}")
            results[model_type] = {
                "status": "error",
                "error": str(e)
            }

    # Summary
    successful = sum(1 for r in results.values() if r.get('status') == 'success')
    failed = sum(1 for r in results.values() if r.get('status') == 'error')
    skipped = sum(1 for r in results.values() if r.get('status') == 'skipped')

    logger.info(
        f"Meta ML retraining complete: {successful} successful, "
        f"{failed} failed, {skipped} skipped"
    )

    return {
        "status": "complete",
        "successful": successful,
        "failed": failed,
        "skipped": skipped,
        "results": results,
        "timestamp": datetime.now().isoformat()
    }


@shared_task(name='check_meta_anomalies_daily')
def check_meta_anomalies_daily() -> Dict:
    """
    Daily task to check for anomalies across all accounts.

    Sends alerts if critical anomalies are detected.
    """
    logger.info("Running daily Meta anomaly check...")

    db = get_db_session()

    try:
        from app.ml.meta_anomaly_detection import (
            MetaAnomalyDetector,
            MetaAnomalyAnalyzer
        )
        from app.ml.meta_lead_prediction import MetaLeadFeatureEngineer

        # Load detector
        detector = MetaAnomalyDetector(model_dir="./models/meta_anomaly_detection")
        try:
            detector.load()
        except FileNotFoundError:
            logger.warning("Anomaly detection model not trained - skipping daily check")
            return {"status": "skipped", "reason": "model_not_trained"}

        analyzer = MetaAnomalyAnalyzer(db, detector)

        # Get all accounts
        lead_engineer = MetaLeadFeatureEngineer(db)
        accounts = lead_engineer.get_account_list()

        anomaly_alerts = []

        for account in accounts:
            account_id = account['account_id']
            result = analyzer.check_today(account_id)

            if result.get('is_anomaly'):
                anomaly_alerts.append({
                    'account_id': account_id,
                    'account_name': account.get('account_name'),
                    'severity': result.get('severity'),
                    'anomalous_metrics': result.get('anomalous_metrics'),
                    'recommendation': result.get('recommendation')
                })

        if anomaly_alerts:
            logger.warning(f"Detected anomalies in {len(anomaly_alerts)} accounts!")
            # TODO: Send alerts/notifications

        return {
            "status": "complete",
            "accounts_checked": len(accounts),
            "anomalies_found": len(anomaly_alerts),
            "alerts": anomaly_alerts,
            "timestamp": datetime.now().isoformat()
        }

    except Exception as e:
        logger.error(f"Error in daily anomaly check: {e}")
        return {"status": "error", "error": str(e)}
    finally:
        db.close()


@shared_task(name='backfill_ml_prediction_actuals')
def backfill_ml_prediction_actuals(observation_days: int = 7, batch_size: int = 500) -> Dict:
    """
    Back-fills actual_value on ml_predictions_log rows so A/B test
    significance can be computed.

    For 'lead' model: actual_value = total leads that arrived for that
    account in the <observation_days>-day window starting at prediction_timestamp.

    Only processes rows that are older than observation_days (outcomes have
    had time to arrive) and still have actual_value IS NULL.
    """
    logger.info("Running ML prediction actuals back-fill...")

    db = get_db_session()

    try:
        from app.models.sqlalchemy_models import MLPredictionLog
        from sqlalchemy import text, and_
        from datetime import timedelta

        cutoff = datetime.utcnow() - timedelta(days=observation_days)

        rows = (
            db.query(MLPredictionLog)
            .filter(
                MLPredictionLog.actual_value == None,  # noqa: E711
                MLPredictionLog.model_type == 'lead',
                MLPredictionLog.account_id != None,  # noqa: E711
                MLPredictionLog.prediction_timestamp <= cutoff,
            )
            .limit(batch_size)
            .all()
        )

        if not rows:
            logger.info("No prediction log rows to back-fill")
            return {"status": "no_rows", "updated": 0}

        updated = 0
        for log in rows:
            window_start = log.prediction_timestamp.date()
            window_end = (log.prediction_timestamp + timedelta(days=observation_days)).date()

            actual = db.execute(text("""
                SELECT COALESCE(SUM(
                    CASE
                        WHEN actions IS NOT NULL AND jsonb_typeof(actions) = 'array' THEN
                            COALESCE((
                                SELECT SUM((elem->>'value')::int)
                                FROM jsonb_array_elements(actions) AS elem
                                WHERE elem->>'action_type' IN (
                                    'lead', 'leadgen_grouped',
                                    'onsite_conversion.lead_grouped',
                                    'offsite_conversion.fb_pixel_lead'
                                )
                            ), 0)
                        ELSE 0
                    END
                ), 0)
                FROM meta_ads_insights_daily
                WHERE account_id = :account_id
                  AND date >= :start
                  AND date < :end
            """), {
                "account_id": log.account_id,
                "start": window_start,
                "end": window_end,
            }).scalar()

            actual_val = float(actual or 0)
            log.actual_value = actual_val
            log.residual = actual_val - log.prediction_value
            updated += 1

        db.commit()
        logger.success(f"Back-filled {updated} prediction log rows")
        return {"status": "success", "updated": updated}

    except Exception as e:
        logger.error(f"Error back-filling prediction actuals: {e}")
        return {"status": "error", "error": str(e)}
    finally:
        db.close()
