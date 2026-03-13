"""
Feature Engineering for Marketing Analytics ML

This module contains functions to extract and engineer features
from the AWS Google Ads Warehouse data for ML models.
"""

import pandas as pd
from datetime import datetime, timedelta
from typing import Dict, List, Optional
from sqlalchemy.orm import Session
from loguru import logger

from app.models.sqlalchemy_models import (
    CampaignPerformance,
    KeywordPerformance,
    AdGroupPerformance,
    CRMEnhancement
)


class MarketingFeatureEngineer:
    """
    Feature engineering for marketing analytics ML models
    """

    def __init__(self, db: Session):
        self.db = db

    def extract_campaign_features(
        self,
        campaign_id: int,
        days: int = 30
    ) -> pd.DataFrame:
        """
        Extract features for a specific campaign

        Args:
            campaign_id: Campaign ID to extract features for
            days: Number of days of historical data

        Returns:
            DataFrame with engineered features
        """
        logger.info(f"Extracting features for campaign {campaign_id}")

        # Calculate date range
        end_date = datetime.now()
        start_date = end_date - timedelta(days=days)

        # Query campaign performance data
        performance_data = self.db.query(CampaignPerformance).filter(
            CampaignPerformance.campaign_id == campaign_id,
            CampaignPerformance.date >= start_date,
            CampaignPerformance.date <= end_date
        ).all()

        if not performance_data:
            logger.warning(f"No data found for campaign {campaign_id}")
            return pd.DataFrame()

        # Convert to DataFrame
        df = pd.DataFrame([{
            'date': p.date,
            'clicks': p.clicks,
            'impressions': p.impressions,
            'cost': (p.cost_micros or 0) / 1_000_000,
            'conversions': p.conversions,
            'ctr': p.click_through_rate,
            'conversion_rate': p.conversion_rate,
            'roas': p.roas,
            'avg_cpc': p.avg_cpc,
        } for p in performance_data])

        # Engineer time-based features
        df['day_of_week'] = pd.to_datetime(df['date']).dt.dayofweek
        df['is_weekend'] = df['day_of_week'].isin([5, 6]).astype(int)

        # Calculate rolling averages (7-day)
        df = df.sort_values('date')
        df['clicks_7d_avg'] = df['clicks'].rolling(window=7, min_periods=1).mean()
        df['cost_7d_avg'] = df['cost'].rolling(window=7, min_periods=1).mean()
        df['conversions_7d_avg'] = df['conversions'].rolling(window=7, min_periods=1).mean()

        # Calculate trends
        df['clicks_trend'] = df['clicks'] - df['clicks_7d_avg']
        df['cost_trend'] = df['cost'] - df['cost_7d_avg']

        logger.success(f"Extracted {len(df)} records with {len(df.columns)} features")
        return df

    def extract_keyword_features(
        self,
        campaign_id: Optional[int] = None,
        days: int = 30
    ) -> pd.DataFrame:
        """
        Extract keyword-level features

        Args:
            campaign_id: Optional campaign ID filter
            days: Number of days of historical data

        Returns:
            DataFrame with keyword features
        """
        logger.info("Extracting keyword features")

        end_date = datetime.now()
        start_date = end_date - timedelta(days=days)

        query = self.db.query(KeywordPerformance).filter(
            KeywordPerformance.date >= start_date,
            KeywordPerformance.date <= end_date
        )

        if campaign_id:
            query = query.filter(KeywordPerformance.campaign_id == campaign_id)

        keywords = query.all()

        if not keywords:
            return pd.DataFrame()

        df = pd.DataFrame([{
            'keyword_text': k.keyword_text,
            'campaign_id': k.campaign_id,
            'match_type': k.match_type,
            'quality_score': k.quality_score,
            'clicks': k.clicks,
            'impressions': k.impressions,
            'cost': (k.cost_micros or 0) / 1_000_000,
            'conversions': k.conversions,
            'ctr': k.click_through_rate,
            'date': k.date
        } for k in keywords])

        # Keyword-level aggregations
        keyword_agg = df.groupby('keyword_text').agg({
            'clicks': 'sum',
            'impressions': 'sum',
            'cost': 'sum',
            'conversions': 'sum',
            'quality_score': 'mean'
        }).reset_index()

        # Calculate metrics
        keyword_agg['ctr'] = keyword_agg['clicks'] / keyword_agg['impressions'].replace(0, 1)
        keyword_agg['conversion_rate'] = keyword_agg['conversions'] / keyword_agg['clicks'].replace(0, 1)
        keyword_agg['cost_per_conversion'] = keyword_agg['cost'] / keyword_agg['conversions'].replace(0, 1)

        logger.success(f"Extracted features for {len(keyword_agg)} keywords")
        return keyword_agg

    def create_training_dataset(
        self,
        target_variable: str = 'conversions',
        days: int = 90
    ) -> pd.DataFrame:
        """
        Create a complete training dataset for ML models

        Args:
            target_variable: Variable to predict (conversions, clicks, etc.)
            days: Days of historical data to include

        Returns:
            DataFrame ready for ML training
        """
        logger.info(f"Creating training dataset for predicting {target_variable}")

        # This is a placeholder - implement based on your specific ML use case
        # You would typically:
        # 1. Extract features from multiple tables
        # 2. Join data appropriately
        # 3. Handle missing values
        # 4. Create target variable
        # 5. Return train-ready dataset

        end_date = datetime.now()
        start_date = end_date - timedelta(days=days)

        # Example: aggregate campaign-level data
        campaigns = self.db.query(CampaignPerformance).filter(
            CampaignPerformance.date >= start_date,
            CampaignPerformance.date <= end_date
        ).all()

        df = pd.DataFrame([{
            'campaign_id': c.campaign_id,
            'date': c.date,
            'clicks': c.clicks,
            'impressions': c.impressions,
            'cost': (c.cost_micros or 0) / 1_000_000,
            'conversions': c.conversions,
            'ctr': c.click_through_rate,
            'roas': c.roas,
        } for c in campaigns])

        logger.success(f"Created training dataset with {len(df)} samples")
        return df
