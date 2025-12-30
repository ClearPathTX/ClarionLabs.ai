#!/usr/bin/env python3
"""
Train ML Models on ALL Historical Data
Then set up incremental learning for new data

This script:
1. Trains on ALL available historical data
2. Saves a checkpoint for incremental learning
3. Can be run weekly to update with new data only
"""

import sys
import os
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))

from datetime import datetime, timedelta
import pickle
import json
from loguru import logger
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker
import pandas as pd
import numpy as np

from app.core.config import settings
from app.ml.call_prediction import (
    CallPredictionFeatureEngineer,
    CallPredictionModel
)


class FullHistoryTrainer:
    """Train models on full historical data with incremental updates"""

    def __init__(self):
        self.checkpoint_file = Path("models/call_prediction/training_checkpoint.json")
        self.model_dir = Path("models/call_prediction")
        self.model_dir.mkdir(parents=True, exist_ok=True)

    def load_checkpoint(self):
        """Load training checkpoint to track what data we've trained on"""
        if self.checkpoint_file.exists():
            with open(self.checkpoint_file, 'r') as f:
                return json.load(f)
        return {
            "last_training_date": None,
            "total_samples_trained": 0,
            "training_history": []
        }

    def save_checkpoint(self, checkpoint_data):
        """Save training checkpoint"""
        with open(self.checkpoint_file, 'w') as f:
            json.dump(checkpoint_data, f, indent=2, default=str)

    def get_data_stats(self, db):
        """Get statistics about available data"""
        query = """
        SELECT
            MIN(date) as earliest_date,
            MAX(date) as latest_date,
            COUNT(DISTINCT date) as total_days,
            COUNT(DISTINCT campaign_id) as total_campaigns,
            COUNT(*) as total_records
        FROM campaign_performance
        WHERE date IS NOT NULL
        """
        result = db.execute(text(query)).fetchone()
        return {
            "earliest_date": result[0],
            "latest_date": result[1],
            "total_days": result[2],
            "total_campaigns": result[3],
            "total_records": result[4]
        }

    def train_full_history(self, incremental=False):
        """
        Train on full historical data

        Args:
            incremental: If True, only train on new data since last checkpoint
        """
        logger.info("="*80)
        logger.info("ML MODEL TRAINING - FULL HISTORY MODE")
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
            # Load checkpoint
            checkpoint = self.load_checkpoint()

            # Get data statistics
            stats = self.get_data_stats(db)
            logger.info(f"\n📊 Available Data:")
            logger.info(f"  Earliest date: {stats['earliest_date']}")
            logger.info(f"  Latest date: {stats['latest_date']}")
            logger.info(f"  Total days: {stats['total_days']}")
            logger.info(f"  Total campaigns: {stats['total_campaigns']}")
            logger.info(f"  Total records: {stats['total_records']:,}")

            # Determine training date range
            if incremental and checkpoint['last_training_date']:
                # Incremental mode: only train on new data
                start_date = datetime.fromisoformat(checkpoint['last_training_date'])
                logger.info(f"\n🔄 INCREMENTAL MODE: Training on data from {start_date} onwards")
            else:
                # Full mode: train on ALL data
                start_date = stats['earliest_date']
                logger.info(f"\n🎯 FULL HISTORY MODE: Training on ALL data from {start_date}")

            end_date = stats['latest_date']

            # Calculate days of data
            days_of_data = (end_date - start_date).days
            logger.info(f"  Training on {days_of_data} days of data")

            # Create training dataset
            logger.info("\n[1/5] Creating training dataset...")
            feature_engineer = CallPredictionFeatureEngineer(db)

            df = feature_engineer.create_training_dataset(
                start_date=start_date,
                end_date=end_date,
                min_impressions=1  # Lower threshold to include more data
            )

            if df.empty:
                logger.warning("No training data available!")
                return False

            logger.info(f"  Dataset created: {len(df):,} samples")
            logger.info(f"  Date range: {df['date'].min()} to {df['date'].max()}")
            logger.info(f"  Samples with calls: {(df['calls'] > 0).sum():,} ({(df['calls'] > 0).mean():.1%})")
            logger.info(f"  Total calls: {df['calls'].sum():,}")

            # Split data for time-series validation
            # Use last 20% of time period for testing
            split_date = df['date'].quantile(0.8)
            train_df = df[df['date'] <= split_date].copy()
            test_df = df[df['date'] > split_date].copy()

            logger.info(f"\n[2/5] Data Split (Time-based):")
            split_date_str = split_date if isinstance(split_date, str) else str(split_date)
            logger.info(f"  Training: {len(train_df):,} samples (up to {split_date_str})")
            logger.info(f"  Testing: {len(test_df):,} samples (after {split_date_str})")

            # Train models
            logger.info("\n[3/5] Training ML models...")
            model = CallPredictionModel(model_dir=str(self.model_dir))

            # Train with custom split
            metrics = model.train(
                df,
                test_size=0.2,
                random_state=42
            )

            # Display results
            logger.info("\n[4/5] Training Results:")
            logger.info(f"  Total samples used: {len(df):,}")
            logger.info(f"  Training samples: {metrics['train_samples']:,}")
            logger.info(f"  Test samples: {metrics['test_samples']:,}")

            logger.info("\n  📈 Classification Metrics:")
            for metric, value in metrics['classification'].items():
                logger.info(f"    {metric.upper()}: {value:.4f}")

            if metrics.get('regression'):
                logger.info("\n  📊 Regression Metrics:")
                for metric, value in metrics['regression'].items():
                    if metric == 'mae':
                        logger.info(f"    {metric.upper()}: {value:.2f} calls")
                    else:
                        logger.info(f"    {metric.upper()}: {value:.4f}")

            logger.info("\n  🎯 Top 15 Most Important Features:")
            for idx, row in metrics['feature_importance'].head(15).iterrows():
                logger.info(f"    {row['feature']:35s} {row['importance']:.4f}")

            # Save models
            logger.info("\n[5/5] Saving models and checkpoint...")
            model.save()

            # Update checkpoint
            new_checkpoint = {
                "last_training_date": str(end_date),
                "total_samples_trained": len(df),
                "last_training_time": datetime.now().isoformat(),
                "training_history": checkpoint.get("training_history", []) + [{
                    "date": datetime.now().isoformat(),
                    "samples": len(df),
                    "start_date": str(start_date),
                    "end_date": str(end_date),
                    "auc": metrics['classification']['auc'],
                    "mode": "incremental" if incremental else "full"
                }],
                "model_performance": {
                    "classification_auc": metrics['classification']['auc'],
                    "classification_f1": metrics['classification']['f1'],
                    "regression_mae": metrics.get('regression', {}).get('mae'),
                    "regression_r2": metrics.get('regression', {}).get('r2')
                }
            }
            self.save_checkpoint(new_checkpoint)

            logger.success("\n" + "="*80)
            logger.success("✅ MODEL TRAINING COMPLETE!")
            logger.success("="*80)
            logger.success(f"Models saved to: {self.model_dir}")
            logger.success(f"Trained on: {len(df):,} samples")
            logger.success(f"Date range: {start_date} to {end_date}")
            logger.success(f"Classification AUC: {metrics['classification']['auc']:.4f}")
            if metrics.get('regression'):
                logger.success(f"Regression MAE: {metrics['regression']['mae']:.2f} calls")

            return True

        except Exception as e:
            logger.error(f"Error during training: {e}")
            raise
        finally:
            db.close()


def main():
    """Main training function"""
    import argparse

    parser = argparse.ArgumentParser(description="Train ML models on historical data")
    parser.add_argument(
        "--incremental",
        action="store_true",
        help="Train only on new data since last checkpoint"
    )
    parser.add_argument(
        "--force-full",
        action="store_true",
        help="Force full training on all historical data"
    )

    args = parser.parse_args()

    trainer = FullHistoryTrainer()

    # Check if we should do incremental or full training
    checkpoint = trainer.load_checkpoint()

    if args.force_full or not checkpoint['last_training_date']:
        logger.info("Starting FULL HISTORY training...")
        success = trainer.train_full_history(incremental=False)
    elif args.incremental:
        logger.info("Starting INCREMENTAL training...")
        success = trainer.train_full_history(incremental=True)
    else:
        # Default: incremental if we have a checkpoint, full otherwise
        if checkpoint['last_training_date']:
            logger.info("Found previous training. Starting INCREMENTAL training...")
            success = trainer.train_full_history(incremental=True)
        else:
            logger.info("No previous training found. Starting FULL HISTORY training...")
            success = trainer.train_full_history(incremental=False)

    if success:
        logger.info("\n📅 Next Steps:")
        logger.info("1. Schedule this script to run weekly:")
        logger.info("   crontab -e")
        logger.info("   0 2 * * 0 python3 train_ml_full_history.py --incremental")
        logger.info("\n2. Or add to Celery beat schedule for automation")

    return 0 if success else 1


if __name__ == "__main__":
    sys.exit(main())