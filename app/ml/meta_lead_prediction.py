"""
Meta Ads Lead Prediction Model

Predicts lead generation at ad/adset level using LightGBM regression.
Enables AI-powered recommendations for Meta Ads budget allocation.

Features:
- Aggregates performance from meta_ads_insights_daily
- Joins with ad configuration and creative features
- Extracts leads from JSONB actions column
- Provides predictions and scoring for optimization
"""

import pandas as pd
import numpy as np
from datetime import datetime, timedelta
from typing import Dict, List, Optional, Tuple
from sqlalchemy.orm import Session
from sqlalchemy import text
from loguru import logger

import lightgbm as lgb
from sklearn.model_selection import train_test_split
from sklearn.preprocessing import LabelEncoder
from sklearn.metrics import (
    mean_absolute_error,
    mean_squared_error,
    r2_score
)
import joblib
import os


class MetaLeadFeatureEngineer:
    """
    Feature engineering for Meta Ads lead prediction.
    Aggregates data at ad level from insights, ads, ad sets, and creatives.
    """

    def __init__(self, db: Session):
        self.db = db

    def get_account_list(self) -> List[Dict]:
        """
        Get list of Meta Ads accounts with data.

        Returns:
            List of accounts with their campaign counts
        """
        query = text("""
            SELECT DISTINCT
                i.account_id,
                a.account_name as account_name,
                COUNT(DISTINCT i.campaign_id) as campaign_count,
                COUNT(DISTINCT i.ad_id) as ad_count
            FROM meta_ads_insights_daily i
            LEFT JOIN organization_meta_ads_accounts a ON i.account_id = a.account_id AND a.is_active = true
            WHERE i.account_id IS NOT NULL
            GROUP BY i.account_id, a.account_name
            ORDER BY ad_count DESC
        """)

        result = self.db.execute(query)
        rows = result.fetchall()

        return [
            {
                'account_id': row[0],
                'account_name': row[1],
                'campaign_count': row[2],
                'ad_count': row[3]
            }
            for row in rows
        ]

    def create_training_dataset(
        self,
        start_date: Optional[datetime] = None,
        end_date: Optional[datetime] = None,
        min_impressions: int = 100,
        account_ids: Optional[List[str]] = None
    ) -> pd.DataFrame:
        """
        Create training dataset at ad level for lead prediction.

        Aggregates:
        - meta_ads_insights_daily for performance metrics
        - meta_ads_ads for ad configuration
        - meta_ads_ad_sets for optimization settings
        - meta_ads_creatives for content features

        Args:
            start_date: Start date for data (default: 120 days ago)
            end_date: End date for data (default: today)
            min_impressions: Minimum impressions to include ad
            account_ids: Optional list of account IDs to filter

        Returns:
            DataFrame ready for ML training
        """
        logger.info("Creating Meta lead prediction training dataset")

        if not start_date:
            start_date = datetime.now() - timedelta(days=120)
        if not end_date:
            end_date = datetime.now()

        # Build account filter
        account_filter = ""
        if account_ids:
            account_filter = "AND i.account_id = ANY(:account_ids)"

        query = text(f"""
            WITH ad_metrics AS (
                SELECT
                    i.ad_id,
                    i.campaign_id,
                    i.adset_id,
                    i.account_id,
                    SUM(i.spend)::float as spend,
                    SUM(i.impressions)::float as impressions,
                    SUM(i.clicks)::float as clicks,
                    SUM(i.reach)::float as reach,
                    AVG(i.frequency)::float as frequency,
                    AVG(i.ctr)::float as ctr,
                    AVG(i.cpc)::float as cpc,
                    AVG(i.cpm)::float as cpm,
                    MAX(i.quality_ranking) as quality_ranking,
                    MAX(i.engagement_rate_ranking) as engagement_ranking,
                    MAX(i.conversion_rate_ranking) as conversion_ranking,
                    COUNT(DISTINCT DATE(i.date))::float as days_active,
                    -- Extract leads from actions JSONB (handle NULL and non-array values)
                    SUM(
                        CASE
                            WHEN i.actions IS NOT NULL AND jsonb_typeof(i.actions) = 'array' THEN
                                COALESCE(
                                    (
                                        SELECT SUM((elem->>'value')::int)
                                        FROM jsonb_array_elements(i.actions) AS elem
                                        WHERE elem->>'action_type' IN ('lead', 'leadgen_grouped', 'onsite_conversion.lead_grouped', 'offsite_conversion.fb_pixel_lead')
                                    ), 0
                                )
                            ELSE 0
                        END
                    )::float as total_leads
                FROM meta_ads_insights_daily i
                WHERE i.date >= :start_date
                    AND i.date <= :end_date
                    AND i.ad_id IS NOT NULL
                    {account_filter}
                GROUP BY i.ad_id, i.campaign_id, i.adset_id, i.account_id
                HAVING SUM(i.impressions) >= :min_impressions
            ),
            ad_config AS (
                SELECT
                    a.ad_id,
                    a.creative_id,
                    a.media_type,
                    a.name as ad_name,
                    s.optimization_goal,
                    s.billing_event,
                    c.name as campaign_name,
                    c.objective as campaign_objective
                FROM meta_ads_ads a
                LEFT JOIN meta_ads_ad_sets s ON a.adset_id = s.adset_id
                LEFT JOIN meta_ads_campaigns c ON a.campaign_id = c.campaign_id
            ),
            creative_features AS (
                SELECT
                    cr.creative_id,
                    LENGTH(COALESCE(cr.headline, ''))::float as headline_length,
                    LENGTH(COALESCE(cr.body, ''))::float as body_length,
                    cr.cta_type,
                    CASE WHEN cr.video_id IS NOT NULL THEN 1 ELSE 0 END as has_video,
                    CASE WHEN cr.image_hash IS NOT NULL THEN 1 ELSE 0 END as has_image
                FROM meta_ads_creatives cr
            )
            SELECT
                am.ad_id,
                am.campaign_id,
                am.adset_id,
                am.account_id,
                am.spend,
                am.impressions,
                am.clicks,
                am.reach,
                am.frequency,
                am.ctr,
                am.cpc,
                am.cpm,
                am.quality_ranking,
                am.engagement_ranking,
                am.conversion_ranking,
                am.days_active,
                am.total_leads,
                ac.ad_name,
                ac.campaign_name,
                ac.campaign_objective,
                ac.media_type,
                ac.optimization_goal,
                ac.billing_event,
                cf.headline_length,
                cf.body_length,
                cf.cta_type,
                cf.has_video,
                cf.has_image
            FROM ad_metrics am
            LEFT JOIN ad_config ac ON am.ad_id = ac.ad_id
            LEFT JOIN creative_features cf ON ac.creative_id = cf.creative_id
            ORDER BY am.total_leads DESC
        """)

        params = {
            'start_date': start_date,
            'end_date': end_date,
            'min_impressions': min_impressions
        }
        if account_ids:
            params['account_ids'] = account_ids

        result = self.db.execute(query, params)
        rows = result.fetchall()

        if rows:
            columns = [
                'ad_id', 'campaign_id', 'adset_id', 'account_id',
                'spend', 'impressions', 'clicks', 'reach', 'frequency',
                'ctr', 'cpc', 'cpm', 'quality_ranking', 'engagement_ranking',
                'conversion_ranking', 'days_active', 'total_leads',
                'ad_name', 'campaign_name', 'campaign_objective', 'media_type',
                'optimization_goal', 'billing_event', 'headline_length',
                'body_length', 'cta_type', 'has_video', 'has_image'
            ]
            df = pd.DataFrame(rows, columns=columns)
        else:
            df = pd.DataFrame()

        logger.info(f"Fetched {len(df)} ads from database")

        if df.empty:
            logger.warning("No data returned from query")
            return df

        # Calculate derived features
        df['cost_per_reach'] = df['spend'] / df['reach'].replace(0, np.nan)
        df['clicks_per_1000_reach'] = (df['clicks'] / df['reach'].replace(0, np.nan)) * 1000
        df['cost_per_lead'] = df['spend'] / df['total_leads'].replace(0, np.nan)
        df['lead_rate'] = df['total_leads'] / df['clicks'].replace(0, np.nan) * 100
        df['clicks_per_day'] = df['clicks'] / df['days_active'].replace(0, np.nan)
        df['spend_per_day'] = df['spend'] / df['days_active'].replace(0, np.nan)
        df['impressions_per_day'] = df['impressions'] / df['days_active'].replace(0, np.nan)

        # Fill NaN values
        df = df.fillna(0)

        # Binary target: has leads or not
        df['has_leads'] = (df['total_leads'] > 0).astype(int)

        logger.success(f"Created training dataset with {len(df)} ads and {len(df.columns)} features")
        return df

    def get_ads_for_account(
        self,
        account_id: str,
        lookback_days: int = 90
    ) -> pd.DataFrame:
        """
        Get ad-level data for a specific Meta Ads account.

        Args:
            account_id: Meta Ads account ID
            lookback_days: Days to look back

        Returns:
            DataFrame with ad metrics and leads
        """
        logger.info(f"Getting ads for account: {account_id}")

        end_date = datetime.now()
        start_date = end_date - timedelta(days=lookback_days)

        return self.create_training_dataset(
            start_date=start_date,
            end_date=end_date,
            min_impressions=50,
            account_ids=[account_id]
        )

    def get_ads_for_campaign(
        self,
        campaign_id: str,
        lookback_days: int = 90
    ) -> pd.DataFrame:
        """
        Get ad-level data for a specific Meta campaign.

        Args:
            campaign_id: Meta campaign ID
            lookback_days: Days to look back

        Returns:
            DataFrame with ad metrics and leads
        """
        logger.info(f"Getting ads for campaign: {campaign_id}")

        end_date = datetime.now()
        start_date = end_date - timedelta(days=lookback_days)

        query = text("""
            WITH ad_metrics AS (
                SELECT
                    i.ad_id,
                    i.campaign_id,
                    i.adset_id,
                    i.account_id,
                    SUM(i.spend)::float as spend,
                    SUM(i.impressions)::float as impressions,
                    SUM(i.clicks)::float as clicks,
                    SUM(i.reach)::float as reach,
                    AVG(i.frequency)::float as frequency,
                    AVG(i.ctr)::float as ctr,
                    AVG(i.cpc)::float as cpc,
                    AVG(i.cpm)::float as cpm,
                    MAX(i.quality_ranking) as quality_ranking,
                    MAX(i.engagement_rate_ranking) as engagement_ranking,
                    MAX(i.conversion_rate_ranking) as conversion_ranking,
                    COUNT(DISTINCT DATE(i.date))::float as days_active,
                    SUM(
                        CASE
                            WHEN i.actions IS NOT NULL AND jsonb_typeof(i.actions) = 'array' THEN
                                COALESCE(
                                    (
                                        SELECT SUM((elem->>'value')::int)
                                        FROM jsonb_array_elements(i.actions) AS elem
                                        WHERE elem->>'action_type' IN ('lead', 'leadgen_grouped', 'onsite_conversion.lead_grouped', 'offsite_conversion.fb_pixel_lead')
                                    ), 0
                                )
                            ELSE 0
                        END
                    )::float as total_leads
                FROM meta_ads_insights_daily i
                WHERE i.date >= :start_date
                    AND i.date <= :end_date
                    AND i.campaign_id = :campaign_id
                    AND i.ad_id IS NOT NULL
                GROUP BY i.ad_id, i.campaign_id, i.adset_id, i.account_id
                HAVING SUM(i.impressions) >= 50
            ),
            ad_config AS (
                SELECT
                    a.ad_id,
                    a.creative_id,
                    a.media_type,
                    a.name as ad_name,
                    s.optimization_goal,
                    s.billing_event,
                    c.name as campaign_name,
                    c.objective as campaign_objective
                FROM meta_ads_ads a
                LEFT JOIN meta_ads_ad_sets s ON a.adset_id = s.adset_id
                LEFT JOIN meta_ads_campaigns c ON a.campaign_id = c.campaign_id
            ),
            creative_features AS (
                SELECT
                    cr.creative_id,
                    LENGTH(COALESCE(cr.headline, ''))::float as headline_length,
                    LENGTH(COALESCE(cr.body, ''))::float as body_length,
                    cr.cta_type,
                    CASE WHEN cr.video_id IS NOT NULL THEN 1 ELSE 0 END as has_video,
                    CASE WHEN cr.image_hash IS NOT NULL THEN 1 ELSE 0 END as has_image
                FROM meta_ads_creatives cr
            )
            SELECT
                am.ad_id,
                am.campaign_id,
                am.adset_id,
                am.account_id,
                am.spend,
                am.impressions,
                am.clicks,
                am.reach,
                am.frequency,
                am.ctr,
                am.cpc,
                am.cpm,
                am.quality_ranking,
                am.engagement_ranking,
                am.conversion_ranking,
                am.days_active,
                am.total_leads,
                ac.ad_name,
                ac.campaign_name,
                ac.campaign_objective,
                ac.media_type,
                ac.optimization_goal,
                ac.billing_event,
                cf.headline_length,
                cf.body_length,
                cf.cta_type,
                cf.has_video,
                cf.has_image
            FROM ad_metrics am
            LEFT JOIN ad_config ac ON am.ad_id = ac.ad_id
            LEFT JOIN creative_features cf ON ac.creative_id = cf.creative_id
            ORDER BY am.total_leads DESC
        """)

        result = self.db.execute(query, {
            'start_date': start_date,
            'end_date': end_date,
            'campaign_id': campaign_id
        })

        rows = result.fetchall()
        if rows:
            columns = [
                'ad_id', 'campaign_id', 'adset_id', 'account_id',
                'spend', 'impressions', 'clicks', 'reach', 'frequency',
                'ctr', 'cpc', 'cpm', 'quality_ranking', 'engagement_ranking',
                'conversion_ranking', 'days_active', 'total_leads',
                'ad_name', 'campaign_name', 'campaign_objective', 'media_type',
                'optimization_goal', 'billing_event', 'headline_length',
                'body_length', 'cta_type', 'has_video', 'has_image'
            ]
            df = pd.DataFrame(rows, columns=columns)
        else:
            df = pd.DataFrame()

        if df.empty:
            return df

        # Calculate derived features
        df['cost_per_reach'] = df['spend'] / df['reach'].replace(0, np.nan)
        df['clicks_per_1000_reach'] = (df['clicks'] / df['reach'].replace(0, np.nan)) * 1000
        df['cost_per_lead'] = df['spend'] / df['total_leads'].replace(0, np.nan)
        df['lead_rate'] = df['total_leads'] / df['clicks'].replace(0, np.nan) * 100
        df['clicks_per_day'] = df['clicks'] / df['days_active'].replace(0, np.nan)

        df = df.fillna(0)
        df['has_leads'] = (df['total_leads'] > 0).astype(int)

        return df


class MetaLeadPredictionModel:
    """
    ML Model for predicting lead generation from Meta Ads.
    Uses LightGBM regressor to predict expected leads at ad level.
    """

    # Feature columns for model training
    FEATURE_COLUMNS = [
        # Performance metrics (strongest predictors)
        'spend', 'impressions', 'clicks', 'reach', 'frequency',
        'ctr', 'cpc', 'cpm',
        # Derived features
        'cost_per_reach', 'clicks_per_1000_reach', 'days_active',
        'clicks_per_day', 'spend_per_day',
        # Creative features
        'headline_length', 'body_length', 'has_video', 'has_image',
        # Encoded categorical features
        'quality_ranking_encoded', 'engagement_ranking_encoded',
        'conversion_ranking_encoded', 'optimization_goal_encoded',
        'billing_event_encoded', 'cta_type_encoded', 'media_type_encoded'
    ]

    def __init__(self, model_dir: str = "./models/meta_lead_prediction"):
        self.model_dir = model_dir
        os.makedirs(model_dir, exist_ok=True)

        self.regressor = None
        self.feature_columns = None
        self.label_encoders: Dict[str, LabelEncoder] = {}

    def _encode_categorical(self, df: pd.DataFrame, column: str, fit: bool = True) -> pd.Series:
        """Encode a categorical column using LabelEncoder."""
        encoded_col = f"{column}_encoded"

        if column not in df.columns:
            return pd.Series([0] * len(df), name=encoded_col)

        values = df[column].fillna('unknown').astype(str)

        if fit:
            if column not in self.label_encoders:
                self.label_encoders[column] = LabelEncoder()
            # Fit on all unique values including 'unknown'
            unique_values = list(values.unique())
            if 'unknown' not in unique_values:
                unique_values.append('unknown')
            self.label_encoders[column].fit(unique_values)

        if column in self.label_encoders:
            # Handle unseen labels
            encoder = self.label_encoders[column]
            known_classes = set(encoder.classes_)
            values = values.apply(lambda x: x if x in known_classes else 'unknown')
            return pd.Series(encoder.transform(values), name=encoded_col)
        else:
            return pd.Series([0] * len(df), name=encoded_col)

    def prepare_features(
        self,
        df: pd.DataFrame,
        fit_encoders: bool = True
    ) -> Tuple[pd.DataFrame, pd.Series]:
        """
        Prepare features for training/prediction.

        Args:
            df: Input dataframe
            fit_encoders: Whether to fit label encoders (True for training)

        Returns:
            Tuple of (X features, y target)
        """
        df = df.copy()

        # Encode categorical columns
        categorical_cols = [
            'quality_ranking', 'engagement_ranking', 'conversion_ranking',
            'optimization_goal', 'billing_event', 'cta_type', 'media_type'
        ]

        for col in categorical_cols:
            df[f'{col}_encoded'] = self._encode_categorical(df, col, fit=fit_encoders)

        # Ensure derived features exist
        if 'spend_per_day' not in df.columns:
            df['spend_per_day'] = df['spend'] / df['days_active'].replace(0, np.nan)
            df['spend_per_day'] = df['spend_per_day'].fillna(0)

        # Select feature columns that exist
        available_features = [col for col in self.FEATURE_COLUMNS if col in df.columns]
        self.feature_columns = available_features

        X = df[self.feature_columns].copy()
        y = df['total_leads']

        # Fill any remaining NaN
        X = X.fillna(0)

        return X, y

    def train(
        self,
        df: pd.DataFrame,
        test_size: float = 0.2,
        random_state: int = 42
    ) -> Dict:
        """
        Train the lead prediction model.

        Args:
            df: Training dataframe
            test_size: Test split ratio
            random_state: Random seed

        Returns:
            Dictionary with training metrics
        """
        logger.info("Starting Meta lead model training...")

        X, y = self.prepare_features(df, fit_encoders=True)

        if len(X) < 10:
            logger.warning(f"Insufficient data for training: {len(X)} samples")
            return {
                'error': 'Insufficient data',
                'samples': len(X)
            }

        # Split data
        X_train, X_test, y_train, y_test = train_test_split(
            X, y, test_size=test_size, random_state=random_state
        )

        logger.info(f"Training set: {len(X_train)} ads, Test set: {len(X_test)} ads")

        # Train LightGBM regressor
        self.regressor = lgb.LGBMRegressor(
            objective='regression',
            num_leaves=31,
            learning_rate=0.05,
            n_estimators=100,
            subsample=0.8,
            colsample_bytree=0.8,
            min_child_samples=5,
            random_state=random_state,
            verbose=-1
        )

        self.regressor.fit(
            X_train, y_train,
            eval_set=[(X_test, y_test)],
        )

        # Predictions
        y_pred = self.regressor.predict(X_test)
        y_pred = np.maximum(y_pred, 0)  # No negative predictions

        # Metrics
        metrics = {
            'mae': float(mean_absolute_error(y_test, y_pred)),
            'rmse': float(np.sqrt(mean_squared_error(y_test, y_pred))),
            'r2': float(r2_score(y_test, y_pred))
        }

        logger.info(f"Meta Lead Model MAE: {metrics['mae']:.4f}")
        logger.info(f"Meta Lead Model R²: {metrics['r2']:.4f}")

        # Feature importance
        feature_importance = pd.DataFrame({
            'feature': self.feature_columns,
            'importance': self.regressor.feature_importances_
        }).sort_values('importance', ascending=False)

        logger.success("Meta lead model training complete!")

        return {
            'metrics': metrics,
            'feature_importance': feature_importance.to_dict('records'),
            'train_samples': len(X_train),
            'test_samples': len(X_test),
            'total_leads': int(y.sum()),
            'ads_with_leads': int((y > 0).sum())
        }

    def predict(self, df: pd.DataFrame) -> np.ndarray:
        """
        Predict expected leads for ads.

        Args:
            df: DataFrame with ad features

        Returns:
            Array of predicted lead counts
        """
        if self.regressor is None:
            raise ValueError("Model not trained. Call train() or load() first.")

        X, _ = self.prepare_features(df, fit_encoders=False)

        # Ensure feature columns match
        missing_cols = set(self.feature_columns) - set(X.columns)
        for col in missing_cols:
            X[col] = 0

        X = X[self.feature_columns]

        # Predict
        predictions = self.regressor.predict(X)
        predictions = np.maximum(predictions, 0)  # No negative predictions

        return predictions

    def score_ads(self, df: pd.DataFrame) -> pd.DataFrame:
        """
        Score ads based on lead potential.

        Args:
            df: DataFrame with ad data

        Returns:
            DataFrame with scores and recommendations
        """
        if self.regressor is None:
            raise ValueError("Model not trained. Call train() or load() first.")

        df = df.copy()
        df['predicted_leads'] = self.predict(df)

        # Calculate lead score (0-100)
        max_predicted = df['predicted_leads'].max() if df['predicted_leads'].max() > 0 else 1
        max_lead_rate = df['lead_rate'].max() if 'lead_rate' in df.columns and df['lead_rate'].max() > 0 else 1

        df['prediction_score'] = (df['predicted_leads'] / max_predicted) * 50
        df['performance_score'] = (df.get('lead_rate', 0) / max_lead_rate) * 30

        # Efficiency score based on CPL
        if 'cost_per_lead' in df.columns:
            max_cpl = df[df['cost_per_lead'] > 0]['cost_per_lead'].max() if (df['cost_per_lead'] > 0).any() else 1
            df['efficiency_score'] = np.where(
                df['cost_per_lead'] > 0,
                20 * (1 - np.clip(df['cost_per_lead'] / max_cpl, 0, 1)),
                0
            )
        else:
            df['efficiency_score'] = 0

        df['lead_score'] = (
            df['prediction_score'] +
            df['performance_score'] +
            df['efficiency_score']
        ).clip(0, 100).round(0).astype(int)

        return df

    def save(self):
        """Save trained model to disk."""
        if self.regressor is None:
            raise ValueError("No model to save")

        joblib.dump(self.regressor, os.path.join(self.model_dir, 'regressor.pkl'))
        joblib.dump(self.feature_columns, os.path.join(self.model_dir, 'feature_columns.pkl'))
        joblib.dump(self.label_encoders, os.path.join(self.model_dir, 'label_encoders.pkl'))

        logger.success(f"Meta lead model saved to {self.model_dir}")

    def load(self):
        """Load trained model from disk."""
        regressor_path = os.path.join(self.model_dir, 'regressor.pkl')
        features_path = os.path.join(self.model_dir, 'feature_columns.pkl')
        encoders_path = os.path.join(self.model_dir, 'label_encoders.pkl')

        if not os.path.exists(regressor_path):
            raise FileNotFoundError(f"No trained model found at {regressor_path}")

        self.regressor = joblib.load(regressor_path)
        self.feature_columns = joblib.load(features_path)

        if os.path.exists(encoders_path):
            self.label_encoders = joblib.load(encoders_path)
        else:
            # Initialize empty encoders if file missing - categorical features will use defaults
            self.label_encoders = {}
            logger.warning(f"Label encoders not found at {encoders_path} - categorical encoding will use defaults")

        logger.success(f"Meta lead model loaded from {self.model_dir}")


class MetaLeadOptimizationEngine:
    """
    Uses ML predictions to generate Meta Ads optimization recommendations.
    """

    def __init__(self, db: Session, model: MetaLeadPredictionModel):
        self.db = db
        self.model = model
        self.feature_engineer = MetaLeadFeatureEngineer(db)

    def analyze_account_ads(
        self,
        account_id: str,
        lookback_days: int = 90
    ) -> Dict:
        """
        Analyze ads for a Meta Ads account.

        Args:
            account_id: Meta Ads account ID
            lookback_days: Days to look back

        Returns:
            Dictionary with analysis and recommendations
        """
        logger.info(f"Analyzing ads for account: {account_id}")

        df = self.feature_engineer.get_ads_for_account(
            account_id=account_id,
            lookback_days=lookback_days
        )

        if df.empty:
            return {
                'status': 'no_data',
                'message': f'No ads found for account {account_id}'
            }

        # Score ads
        df = self.model.score_ads(df)

        # Calculate totals
        total_clicks = df['clicks'].sum()
        total_leads = df['total_leads'].sum()
        total_spend = df['spend'].sum()

        overall_lead_rate = (total_leads / total_clicks * 100) if total_clicks > 0 else 0
        overall_cpl = (total_spend / total_leads) if total_leads > 0 else 0

        # Rank ads
        df_sorted = df.sort_values('lead_score', ascending=False)

        # Generate recommendations
        recommendations = self._generate_recommendations(df_sorted, total_spend, total_leads)

        # Format ad data for response
        ads = []
        for _, row in df_sorted.iterrows():
            ads.append({
                'ad_id': str(row['ad_id']),
                'ad_name': row.get('ad_name', 'Unknown'),
                'campaign_name': row.get('campaign_name', 'Unknown'),
                'clicks': int(row['clicks']),
                'leads': int(row['total_leads']),
                'lead_rate': round(row.get('lead_rate', 0), 2),
                'spend': round(row['spend'], 2),
                'cost_per_lead': round(row.get('cost_per_lead', 0), 2) if row.get('cost_per_lead', 0) > 0 else None,
                'predicted_leads': round(row['predicted_leads'], 1),
                'lead_score': int(row['lead_score']),
                'status': self._get_status(row)
            })

        return {
            'status': 'success',
            'account_id': account_id,
            'period': f'Last {lookback_days} days',
            'summary': {
                'total_ads': len(df),
                'ads_with_leads': int((df['total_leads'] > 0).sum()),
                'total_clicks': int(total_clicks),
                'total_leads': int(total_leads),
                'total_spend': round(total_spend, 2),
                'overall_lead_rate': round(overall_lead_rate, 2),
                'overall_cpl': round(overall_cpl, 2) if overall_cpl > 0 else None
            },
            'ads': ads,
            'recommendations': recommendations
        }

    def analyze_campaign_ads(
        self,
        campaign_id: str,
        lookback_days: int = 90
    ) -> Dict:
        """
        Analyze ads for a specific Meta campaign.

        Args:
            campaign_id: Meta campaign ID
            lookback_days: Days to look back

        Returns:
            Dictionary with analysis and recommendations
        """
        logger.info(f"Analyzing ads for campaign: {campaign_id}")

        df = self.feature_engineer.get_ads_for_campaign(
            campaign_id=campaign_id,
            lookback_days=lookback_days
        )

        if df.empty:
            return {
                'status': 'no_data',
                'message': f'No ads found for campaign {campaign_id}'
            }

        # Score ads
        df = self.model.score_ads(df)

        # Calculate totals
        total_clicks = df['clicks'].sum()
        total_leads = df['total_leads'].sum()
        total_spend = df['spend'].sum()
        campaign_name = df['campaign_name'].iloc[0] if 'campaign_name' in df.columns else 'Unknown'

        overall_lead_rate = (total_leads / total_clicks * 100) if total_clicks > 0 else 0
        overall_cpl = (total_spend / total_leads) if total_leads > 0 else 0

        df_sorted = df.sort_values('lead_score', ascending=False)
        recommendations = self._generate_recommendations(df_sorted, total_spend, total_leads)

        ads = []
        for _, row in df_sorted.iterrows():
            ads.append({
                'ad_id': str(row['ad_id']),
                'ad_name': row.get('ad_name', 'Unknown'),
                'clicks': int(row['clicks']),
                'leads': int(row['total_leads']),
                'lead_rate': round(row.get('lead_rate', 0), 2),
                'spend': round(row['spend'], 2),
                'cost_per_lead': round(row.get('cost_per_lead', 0), 2) if row.get('cost_per_lead', 0) > 0 else None,
                'predicted_leads': round(row['predicted_leads'], 1),
                'lead_score': int(row['lead_score']),
                'status': self._get_status(row)
            })

        return {
            'status': 'success',
            'campaign_id': campaign_id,
            'campaign_name': campaign_name,
            'period': f'Last {lookback_days} days',
            'summary': {
                'total_ads': len(df),
                'ads_with_leads': int((df['total_leads'] > 0).sum()),
                'total_clicks': int(total_clicks),
                'total_leads': int(total_leads),
                'total_spend': round(total_spend, 2),
                'overall_lead_rate': round(overall_lead_rate, 2),
                'overall_cpl': round(overall_cpl, 2) if overall_cpl > 0 else None
            },
            'ads': ads,
            'recommendations': recommendations
        }

    def _get_status(self, row) -> str:
        """Determine ad status based on metrics."""
        if row['lead_score'] >= 60:
            return 'top_performer'
        elif row['lead_score'] >= 30:
            return 'moderate'
        elif row['total_leads'] == 0 and row['clicks'] > 100:
            return 'underperforming'
        elif row['total_leads'] == 0:
            return 'no_leads'
        else:
            return 'low_performer'

    def _generate_recommendations(
        self,
        df: pd.DataFrame,
        total_spend: float,
        total_leads: int
    ) -> List[Dict]:
        """Generate actionable recommendations."""
        recommendations = []
        avg_cpl = total_spend / total_leads if total_leads > 0 else 0

        # 1. Scale top performers
        top_performers = df[df['lead_score'] >= 60]
        for _, row in top_performers.head(3).iterrows():
            recommendations.append({
                'type': 'scale',
                'priority': 'high',
                'ad_id': str(row['ad_id']),
                'ad_name': row.get('ad_name', 'Unknown'),
                'reason': f"Lead score: {int(row['lead_score'])}/100, {row.get('lead_rate', 0):.2f}% lead rate",
                'action': f"Increase budget by 20-30%",
                'potential_impact': f"Could generate {row['predicted_leads']:.0f} more leads"
            })

        # 2. Reduce underperformers
        underperformers = df[(df['total_leads'] == 0) & (df['clicks'] >= 100)]
        for _, row in underperformers.head(3).iterrows():
            recommendations.append({
                'type': 'reduce',
                'priority': 'high',
                'ad_id': str(row['ad_id']),
                'ad_name': row.get('ad_name', 'Unknown'),
                'reason': f"0 leads from {int(row['clicks'])} clicks (${row['spend']:,.0f} spent)",
                'action': f"Reduce budget by 40-50%",
                'potential_savings': f"${row['spend'] * 0.4:,.0f}"
            })

        # 3. Pause zero performers with high spend
        if avg_cpl > 0:
            zero_performers = df[(df['total_leads'] == 0) & (df['spend'] > avg_cpl * 2)]
            for _, row in zero_performers.head(2).iterrows():
                if str(row['ad_id']) not in [r['ad_id'] for r in recommendations]:
                    recommendations.append({
                        'type': 'pause',
                        'priority': 'medium',
                        'ad_id': str(row['ad_id']),
                        'ad_name': row.get('ad_name', 'Unknown'),
                        'reason': f"Spent ${row['spend']:,.0f} with 0 leads (2x avg CPL)",
                        'action': f"Consider pausing this ad",
                        'potential_savings': f"${row['spend']:,.0f}"
                    })

        # 4. Optimize moderate performers
        moderate = df[(df['lead_score'] >= 30) & (df['lead_score'] < 60) & (df['total_leads'] > 0)]
        if len(moderate) > 0:
            best_moderate = moderate.nlargest(2, 'predicted_leads')
            for _, row in best_moderate.iterrows():
                if str(row['ad_id']) not in [r['ad_id'] for r in recommendations]:
                    recommendations.append({
                        'type': 'optimize',
                        'priority': 'medium',
                        'ad_id': str(row['ad_id']),
                        'ad_name': row.get('ad_name', 'Unknown'),
                        'reason': f"Model predicts potential for {row['predicted_leads']:.0f} leads",
                        'action': f"Test creative variations or audience adjustments",
                        'current_leads': int(row['total_leads'])
                    })

        return recommendations[:10]  # Limit to top 10 recommendations
