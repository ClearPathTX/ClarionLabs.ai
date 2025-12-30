"""
Train Call Prediction ML Models

This script trains the ML models for call prediction and saves them to disk.
Run this periodically (e.g., weekly) to retrain with fresh data.
"""

import sys
import os
from pathlib import Path

# Add parent directory to path
sys.path.insert(0, str(Path(__file__).parent.parent))

from datetime import datetime, timedelta
from loguru import logger
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.core.config import settings
from app.ml.call_prediction import (
    CallPredictionFeatureEngineer,
    CallPredictionModel
)


def main():
    """Train and save call prediction models"""

    logger.info("="*80)
    logger.info("CALL PREDICTION MODEL TRAINING")
    logger.info("="*80)

    # Create database connection
    DATABASE_URL = (
        f"postgresql://{settings.POSTGRES_USER}:{settings.POSTGRES_PASSWORD}"
        f"@{settings.POSTGRES_SERVER}:{settings.POSTGRES_PORT}/{settings.POSTGRES_DB}"
    )

    engine = create_engine(DATABASE_URL)
    SessionLocal = sessionmaker(bind=engine)
    db = SessionLocal()

    try:
        # Step 1: Create training dataset
        logger.info("\n[1/4] Creating training dataset...")
        feature_engineer = CallPredictionFeatureEngineer(db)

        # Get last 120 days of data
        start_date = datetime.now() - timedelta(days=120)
        end_date = datetime.now()

        df = feature_engineer.create_training_dataset(
            start_date=start_date,
            end_date=end_date,
            min_impressions=5
        )

        if df.empty:
            logger.error("No training data available!")
            return

        logger.info(f"Training dataset: {len(df)} samples")
        logger.info(f"Samples with calls: {(df['calls'] > 0).sum()} ({(df['calls'] > 0).mean():.1%})")
        logger.info(f"Total calls in dataset: {df['calls'].sum()}")
        logger.info(f"Date range: {df['date'].min()} to {df['date'].max()}")

        # Step 2: Train models
        logger.info("\n[2/4] Training ML models...")
        model = CallPredictionModel(model_dir="./models/call_prediction")

        metrics = model.train(df, test_size=0.2)

        # Step 3: Display results
        logger.info("\n[3/4] Training Results:")
        logger.info(f"  Training samples: {metrics['train_samples']}")
        logger.info(f"  Test samples: {metrics['test_samples']}")
        logger.info("\n  Classification Metrics:")
        for metric, value in metrics['classification'].items():
            logger.info(f"    {metric.upper()}: {value:.4f}")

        if metrics['regression']:
            logger.info("\n  Regression Metrics:")
            for metric, value in metrics['regression'].items():
                logger.info(f"    {metric.upper()}: {value:.4f}")

        logger.info("\n  Top 10 Most Important Features:")
        for idx, row in metrics['feature_importance'].head(10).iterrows():
            logger.info(f"    {row['feature']:30s} {row['importance']:.4f}")

        # Step 4: Save models
        logger.info("\n[4/4] Saving models...")
        model.save()

        logger.success("\n" + "="*80)
        logger.success("MODEL TRAINING COMPLETE!")
        logger.success("="*80)
        logger.success(f"Models saved to: {model.model_dir}")
        logger.success(f"Classification AUC: {metrics['classification']['auc']:.4f}")
        if metrics['regression']:
            logger.success(f"Regression MAE: {metrics['regression']['mae']:.4f} calls")

    except Exception as e:
        logger.error(f"Error during training: {e}")
        raise
    finally:
        db.close()


if __name__ == "__main__":
    main()
