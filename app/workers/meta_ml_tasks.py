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

    logger.success(
        f"Meta Lead Prediction training complete! "
        f"MAE: {metrics['metrics']['mae']:.4f}, R²: {metrics['metrics']['r2']:.4f}"
    )

    return {
        "model": "lead",
        "status": "success",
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

    logger.success("Meta Creative Performance training complete!")

    return {
        "model": "creative",
        "status": "success",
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

    detector.save()

    logger.success(
        f"Meta Fatigue Detection training complete! "
        f"AUC: {metrics['metrics']['auc']:.4f}, F1: {metrics['metrics']['f1']:.4f}"
    )

    return {
        "model": "fatigue",
        "status": "success",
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

    logger.success("Meta Demographic Optimizer setup complete!")

    return {
        "model": "demographic",
        "status": "success",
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

    logger.success("Meta Anomaly Detection training complete!")

    return {
        "model": "anomaly",
        "status": "success",
        "days": len(df),
        "baseline": detector.get_baseline_summary()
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
