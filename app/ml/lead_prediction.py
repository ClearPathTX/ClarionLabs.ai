"""
ML Models for Lead Prediction and Ad Group Optimization

This module implements ML models to predict lead generation from Google Ads
ad groups, enabling AI-powered recommendations for budget allocation.

Trigger: Questions containing "ad group" + campaign name
Example: "How are my ad groups for ForwardRecovery doing?"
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
from sklearn.metrics import (
    mean_absolute_error,
    mean_squared_error,
    r2_score
)
import joblib
import os


class LeadPredictionFeatureEngineer:
    """
    Feature engineering for lead prediction models.
    Works at the ad group level, joining keyword_performance with crm_enhancement.
    """

    def __init__(self, db: Session):
        self.db = db

    def get_campaign_list(self) -> List[Dict]:
        """
        Get list of campaigns with lead data.

        Returns:
            List of campaigns with their ad group counts
        """
        query = text("""
            SELECT DISTINCT
                kp.campaign_id,
                kp.campaign_name,
                COUNT(DISTINCT kp.ad_group_id) as ad_group_count
            FROM keyword_performance kp
            WHERE kp.campaign_name IS NOT NULL
            GROUP BY kp.campaign_id, kp.campaign_name
            ORDER BY ad_group_count DESC
        """)

        result = self.db.execute(query)
        rows = result.fetchall()

        return [
            {
                'campaign_id': row[0],
                'campaign_name': row[1],
                'ad_group_count': row[2]
            }
            for row in rows
        ]

    def create_training_dataset(
        self,
        start_date: Optional[datetime] = None,
        end_date: Optional[datetime] = None,
        min_clicks: int = 5
    ) -> pd.DataFrame:
        """
        Create training dataset at ad group level for lead prediction.

        Args:
            start_date: Start date for data
            end_date: End date for data
            min_clicks: Minimum clicks to include ad group

        Returns:
            DataFrame ready for ML training
        """
        logger.info("Creating lead prediction training dataset")

        if not start_date:
            start_date = datetime.now() - timedelta(days=180)
        if not end_date:
            end_date = datetime.now()

        # Query to aggregate keyword performance by ad group and join with CRM leads
        query = text("""
            WITH adgroup_metrics AS (
                SELECT
                    kp.ad_group_id,
                    kp.ad_group_name,
                    kp.campaign_id,
                    kp.campaign_name,
                    SUM(kp.clicks)::float as clicks,
                    SUM(kp.impressions)::float as impressions,
                    AVG(kp.quality_score)::float as quality_score,
                    AVG(kp.click_through_rate)::float as ctr,
                    SUM(kp.cost_micros)::float / 1000000.0 as cost,
                    SUM(kp.conversions)::float as conversions,
                    AVG(kp.search_impression_share)::float as impression_share,
                    AVG(kp.top_impression_percentage)::float as top_impression,
                    COUNT(DISTINCT kp.keyword_text)::float as unique_keywords,
                    COUNT(DISTINCT DATE(kp.date))::float as days_active
                FROM keyword_performance kp
                WHERE kp.date >= :start_date
                    AND kp.date <= :end_date
                GROUP BY kp.ad_group_id, kp.ad_group_name, kp.campaign_id, kp.campaign_name
                HAVING SUM(kp.clicks) >= :min_clicks
            ),
            adgroup_leads AS (
                SELECT
                    ad_group_id,
                    COUNT(*)::float as leads,
                    SUM(CASE WHEN admitted THEN 1 ELSE 0 END)::float as admissions,
                    SUM(CASE WHEN vob_verified THEN 1 ELSE 0 END)::float as vob_verified
                FROM crm_enhancement
                WHERE lead_created_at >= :start_date
                    AND lead_created_at <= :end_date
                GROUP BY ad_group_id
            )
            SELECT
                am.ad_group_id,
                am.ad_group_name,
                am.campaign_id,
                am.campaign_name,
                am.clicks,
                am.impressions,
                am.quality_score,
                am.ctr,
                am.cost,
                am.conversions,
                am.impression_share,
                am.top_impression,
                am.unique_keywords,
                am.days_active,
                COALESCE(al.leads, 0) as leads,
                COALESCE(al.admissions, 0) as admissions,
                COALESCE(al.vob_verified, 0) as vob_verified
            FROM adgroup_metrics am
            LEFT JOIN adgroup_leads al ON am.ad_group_id = al.ad_group_id
            ORDER BY leads DESC
        """)

        result = self.db.execute(
            query,
            {
                'start_date': start_date,
                'end_date': end_date,
                'min_clicks': min_clicks
            }
        )

        rows = result.fetchall()
        if rows:
            df = pd.DataFrame(rows, columns=[
                'ad_group_id', 'ad_group_name', 'campaign_id', 'campaign_name',
                'clicks', 'impressions', 'quality_score', 'ctr', 'cost',
                'conversions', 'impression_share', 'top_impression',
                'unique_keywords', 'days_active', 'leads', 'admissions', 'vob_verified'
            ])
        else:
            df = pd.DataFrame()

        logger.info(f"Fetched {len(df)} ad groups from database")

        if df.empty:
            logger.warning("No data returned from query")
            return df

        # Calculate derived features
        df['cost_per_click'] = df['cost'] / df['clicks'].replace(0, np.nan)
        df['lead_rate'] = df['leads'] / df['clicks'].replace(0, np.nan) * 100
        df['conversion_rate'] = df['conversions'] / df['clicks'].replace(0, np.nan) * 100
        df['clicks_per_day'] = df['clicks'] / df['days_active'].replace(0, np.nan)
        df['cost_per_lead'] = df['cost'] / df['leads'].replace(0, np.nan)
        df['admission_rate'] = df['admissions'] / df['leads'].replace(0, np.nan) * 100

        # Fill NaN values
        df = df.fillna(0)

        # Binary target: has leads or not
        df['has_leads'] = (df['leads'] > 0).astype(int)

        logger.success(f"Created training dataset with {len(df)} ad groups and {len(df.columns)} features")
        return df

    def get_ad_groups_for_campaign(
        self,
        campaign_name: str,
        lookback_days: int = 90
    ) -> pd.DataFrame:
        """
        Get ad group data for a specific campaign.

        Args:
            campaign_name: Name of the campaign (partial match supported)
            lookback_days: Days to look back

        Returns:
            DataFrame with ad group metrics and leads
        """
        logger.info(f"Getting ad groups for campaign: {campaign_name}")

        end_date = datetime.now()
        start_date = end_date - timedelta(days=lookback_days)

        query = text("""
            WITH adgroup_metrics AS (
                SELECT
                    kp.ad_group_id,
                    kp.ad_group_name,
                    kp.campaign_id,
                    kp.campaign_name,
                    SUM(kp.clicks)::float as clicks,
                    SUM(kp.impressions)::float as impressions,
                    AVG(kp.quality_score)::float as quality_score,
                    AVG(kp.click_through_rate)::float as ctr,
                    SUM(kp.cost_micros)::float / 1000000.0 as cost,
                    SUM(kp.conversions)::float as conversions,
                    AVG(kp.search_impression_share)::float as impression_share,
                    AVG(kp.top_impression_percentage)::float as top_impression,
                    COUNT(DISTINCT kp.keyword_text)::float as unique_keywords,
                    COUNT(DISTINCT DATE(kp.date))::float as days_active
                FROM keyword_performance kp
                WHERE kp.date >= :start_date
                    AND kp.date <= :end_date
                    AND LOWER(kp.campaign_name) LIKE LOWER(:campaign_pattern)
                GROUP BY kp.ad_group_id, kp.ad_group_name, kp.campaign_id, kp.campaign_name
            ),
            adgroup_leads AS (
                SELECT
                    ad_group_id,
                    COUNT(*)::float as leads,
                    SUM(CASE WHEN admitted THEN 1 ELSE 0 END)::float as admissions,
                    SUM(CASE WHEN vob_verified THEN 1 ELSE 0 END)::float as vob_verified
                FROM crm_enhancement
                WHERE lead_created_at >= :start_date
                    AND lead_created_at <= :end_date
                GROUP BY ad_group_id
            )
            SELECT
                am.ad_group_id,
                am.ad_group_name,
                am.campaign_id,
                am.campaign_name,
                am.clicks,
                am.impressions,
                am.quality_score,
                am.ctr,
                am.cost,
                am.conversions,
                am.impression_share,
                am.top_impression,
                am.unique_keywords,
                am.days_active,
                COALESCE(al.leads, 0) as leads,
                COALESCE(al.admissions, 0) as admissions,
                COALESCE(al.vob_verified, 0) as vob_verified
            FROM adgroup_metrics am
            LEFT JOIN adgroup_leads al ON am.ad_group_id = al.ad_group_id
            ORDER BY leads DESC, clicks DESC
        """)

        result = self.db.execute(
            query,
            {
                'start_date': start_date,
                'end_date': end_date,
                'campaign_pattern': f'%{campaign_name}%'
            }
        )

        rows = result.fetchall()
        if rows:
            df = pd.DataFrame(rows, columns=[
                'ad_group_id', 'ad_group_name', 'campaign_id', 'campaign_name',
                'clicks', 'impressions', 'quality_score', 'ctr', 'cost',
                'conversions', 'impression_share', 'top_impression',
                'unique_keywords', 'days_active', 'leads', 'admissions', 'vob_verified'
            ])
        else:
            df = pd.DataFrame()

        if df.empty:
            return df

        # Calculate derived features
        df['cost_per_click'] = df['cost'] / df['clicks'].replace(0, np.nan)
        df['lead_rate'] = df['leads'] / df['clicks'].replace(0, np.nan) * 100
        df['conversion_rate'] = df['conversions'] / df['clicks'].replace(0, np.nan) * 100
        df['clicks_per_day'] = df['clicks'] / df['days_active'].replace(0, np.nan)
        df['cost_per_lead'] = df['cost'] / df['leads'].replace(0, np.nan)

        df = df.fillna(0)

        return df


class LeadPredictionModel:
    """
    ML Model for predicting lead generation at ad group level.
    Uses LightGBM regressor to predict expected leads.
    """

    # All possible feature columns (based on correlation analysis)
    ALL_FEATURE_COLUMNS = [
        # Performance metrics (strongest predictors)
        'conversions',      # r=0.92 - strongest predictor
        'cost',             # r=0.88
        'clicks',           # r=0.60
        'impressions',      # r=0.69

        # Quality metrics
        'quality_score',    # r=0.46
        'ctr',

        # Derived features
        'unique_keywords',  # r=0.76
        'days_active',      # r=0.90
        'cost_per_click',   # r=0.59
        'conversion_rate',
        'clicks_per_day',

        # Position metrics
        'impression_share',
        'top_impression'
    ]

    def __init__(self, model_dir: str = "./models/lead_prediction"):
        self.model_dir = model_dir
        os.makedirs(model_dir, exist_ok=True)

        self.regressor = None
        self.feature_columns = None  # Set during training, loaded from disk

    def prepare_features(self, df: pd.DataFrame, is_training: bool = True) -> Tuple[pd.DataFrame, pd.Series]:
        """
        Prepare features for training or prediction.

        Args:
            df: Input dataframe
            is_training: If True, determine feature columns from data. If False, use saved columns.

        Returns:
            Tuple of (X features, y target)
        """
        if is_training:
            # During training: determine which features are available and save them
            available_features = [col for col in self.ALL_FEATURE_COLUMNS if col in df.columns]
            self.feature_columns = available_features
            logger.info(f"Training with {len(self.feature_columns)} features")
        else:
            # During prediction: use saved feature columns
            if self.feature_columns is None:
                raise ValueError("Model not trained or loaded. feature_columns is None.")

        # Build feature matrix with all required columns (fill missing with 0)
        X = pd.DataFrame(index=df.index)
        for col in self.feature_columns:
            if col in df.columns:
                X[col] = df[col].fillna(0)
            else:
                X[col] = 0

        y = df['leads'] if 'leads' in df.columns else pd.Series([0] * len(df))

        return X, y

    def train(
        self,
        df: pd.DataFrame,
        test_size: float = 0.2,
        random_state: int = 42,
        sample_weights: Optional[np.ndarray] = None
    ) -> Dict:
        """
        Train the lead prediction model.

        Args:
            df: Training dataframe
            test_size: Test split ratio
            random_state: Random seed
            sample_weights: Optional per-sample weights from feedback loop

        Returns:
            Dictionary with training metrics
        """
        logger.info("Starting lead model training...")

        X, y = self.prepare_features(df)

        # Split data
        X_train, X_test, y_train, y_test = train_test_split(
            X, y, test_size=test_size, random_state=random_state
        )

        # Split sample weights to match train/test split
        train_weights = None
        if sample_weights is not None:
            sw_train, sw_test = train_test_split(
                sample_weights, test_size=test_size, random_state=random_state
            )
            train_weights = sw_train
            weighted_count = int((train_weights != 1.0).sum())
            logger.info(
                f"Sample weights applied: {weighted_count}/{len(train_weights)} weighted samples, "
                f"min={train_weights.min():.3f}, max={train_weights.max():.3f}, "
                f"mean={train_weights.mean():.3f}"
            )

        logger.info(f"Training set: {len(X_train)} ad groups, Test set: {len(X_test)} ad groups")

        # Train LightGBM regressor
        self.regressor = lgb.LGBMRegressor(
            objective='regression',
            num_leaves=31,
            learning_rate=0.05,
            n_estimators=100,
            subsample=0.8,
            colsample_bytree=0.8,
            min_child_samples=5,  # Allow smaller leaf nodes for small dataset
            random_state=random_state,
            verbose=-1
        )

        self.regressor.fit(
            X_train, y_train,
            sample_weight=train_weights,
            eval_set=[(X_test, y_test)],
        )

        # Predictions
        y_pred = self.regressor.predict(X_test)
        y_pred = np.maximum(y_pred, 0)  # No negative predictions

        # Metrics
        metrics = {
            'mae': mean_absolute_error(y_test, y_pred),
            'rmse': np.sqrt(mean_squared_error(y_test, y_pred)),
            'r2': r2_score(y_test, y_pred)
        }

        logger.info(f"Lead Model MAE: {metrics['mae']:.4f}")
        logger.info(f"Lead Model R²: {metrics['r2']:.4f}")

        # Feature importance
        feature_importance = pd.DataFrame({
            'feature': self.feature_columns,
            'importance': self.regressor.feature_importances_
        }).sort_values('importance', ascending=False)

        logger.success("Lead model training complete!")

        return {
            'metrics': metrics,
            'feature_importance': feature_importance,
            'train_samples': len(X_train),
            'test_samples': len(X_test),
            'total_leads': int(y.sum()),
            'ad_groups_with_leads': int((y > 0).sum())
        }

    def predict(self, df: pd.DataFrame) -> np.ndarray:
        """
        Predict expected leads for ad groups.

        Args:
            df: DataFrame with ad group features

        Returns:
            Array of predicted lead counts
        """
        if self.regressor is None:
            raise ValueError("Model not trained. Call train() first.")

        # Prepare features using saved feature columns (is_training=False)
        X, _ = self.prepare_features(df, is_training=False)

        # Predict
        predictions = self.regressor.predict(X)
        predictions = np.maximum(predictions, 0)  # No negative predictions

        return predictions

    def score_ad_groups(self, df: pd.DataFrame) -> pd.DataFrame:
        """
        Score ad groups based on lead potential.

        Args:
            df: DataFrame with ad group data

        Returns:
            DataFrame with scores and recommendations
        """
        if self.regressor is None:
            raise ValueError("Model not trained. Call train() first.")

        # Get predictions
        df = df.copy()
        df['predicted_leads'] = self.predict(df)

        # Calculate lead score (0-100)
        # Based on: predicted leads, actual performance, efficiency
        max_predicted = df['predicted_leads'].max() if df['predicted_leads'].max() > 0 else 1
        max_lead_rate = df['lead_rate'].max() if df['lead_rate'].max() > 0 else 1

        df['prediction_score'] = (df['predicted_leads'] / max_predicted) * 50
        df['performance_score'] = (df['lead_rate'] / max_lead_rate) * 30
        df['efficiency_score'] = np.where(
            df['cost_per_lead'] > 0,
            20 * (1 - np.clip(df['cost_per_lead'] / df['cost_per_lead'].max(), 0, 1)),
            0
        )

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

        logger.success(f"Lead model saved to {self.model_dir}")

    def load(self):
        """Load trained model from disk."""
        regressor_path = os.path.join(self.model_dir, 'regressor.pkl')
        features_path = os.path.join(self.model_dir, 'feature_columns.pkl')

        if not os.path.exists(regressor_path):
            raise FileNotFoundError(f"No trained model found at {regressor_path}")

        self.regressor = joblib.load(regressor_path)
        self.feature_columns = joblib.load(features_path)

        logger.success(f"Lead model loaded from {self.model_dir}")

    def evaluate(self, df: pd.DataFrame) -> Dict:
        """
        Evaluate model performance on a dataset.

        Args:
            df: DataFrame with features and 'leads' target column

        Returns:
            Dictionary with regression metrics
        """
        if self.regressor is None:
            raise ValueError("Model not loaded. Call load() first.")

        # Prepare features using saved feature columns (is_training=False)
        X, y = self.prepare_features(df, is_training=False)

        # Predictions
        y_pred = self.regressor.predict(X)
        y_pred = np.maximum(y_pred, 0)  # No negative predictions

        # Metrics
        metrics = {
            'mae': float(mean_absolute_error(y, y_pred)),
            'rmse': float(np.sqrt(mean_squared_error(y, y_pred))),
            'r2': float(r2_score(y, y_pred))
        }

        logger.info(f"Lead model evaluation: MAE={metrics['mae']:.4f}, R²={metrics['r2']:.4f}")

        return {
            'metrics': metrics,
            'samples_evaluated': len(df),
            'total_actual_leads': int(y.sum()),
            'total_predicted_leads': int(y_pred.sum())
        }


class LeadOptimizationEngine:
    """
    Uses ML predictions to generate ad group recommendations.
    """

    def __init__(self, db: Session, model: LeadPredictionModel):
        self.db = db
        self.model = model
        self.feature_engineer = LeadPredictionFeatureEngineer(db)

    def analyze_campaign_ad_groups(
        self,
        campaign_name: str,
        lookback_days: int = 90
    ) -> Dict:
        """
        Analyze ad groups for a specific campaign.

        Args:
            campaign_name: Name of the campaign
            lookback_days: Days to look back

        Returns:
            Dictionary with analysis and recommendations
        """
        logger.info(f"Analyzing ad groups for campaign: {campaign_name}")

        # Get ad group data
        df = self.feature_engineer.get_ad_groups_for_campaign(
            campaign_name=campaign_name,
            lookback_days=lookback_days
        )

        if df.empty:
            return {
                'status': 'no_data',
                'message': f'No ad groups found for campaign matching "{campaign_name}"'
            }

        # Score ad groups
        df = self.model.score_ad_groups(df)

        # Calculate totals
        total_clicks = df['clicks'].sum()
        total_leads = df['leads'].sum()
        total_cost = df['cost'].sum()
        total_admissions = df['admissions'].sum()

        overall_lead_rate = (total_leads / total_clicks * 100) if total_clicks > 0 else 0
        overall_cpl = (total_cost / total_leads) if total_leads > 0 else 0

        # Rank ad groups
        df_sorted = df.sort_values('lead_score', ascending=False)

        # Generate recommendations
        recommendations = self._generate_recommendations(df_sorted, total_cost, total_leads)

        # Format ad group data for response
        ad_groups = []
        for _, row in df_sorted.iterrows():
            ad_groups.append({
                'ad_group_id': int(row['ad_group_id']),
                'ad_group_name': row['ad_group_name'],
                'campaign_name': row['campaign_name'],
                'clicks': int(row['clicks']),
                'leads': int(row['leads']),
                'admissions': int(row['admissions']),
                'lead_rate': round(row['lead_rate'], 2),
                'cost': round(row['cost'], 2),
                'cost_per_lead': round(row['cost_per_lead'], 2) if row['cost_per_lead'] > 0 else None,
                'predicted_leads': round(row['predicted_leads'], 1),
                'lead_score': int(row['lead_score']),
                'status': self._get_status(row)
            })

        return {
            'status': 'success',
            'campaign_name': campaign_name,
            'period': f'Last {lookback_days} days',
            'summary': {
                'total_ad_groups': len(df),
                'ad_groups_with_leads': int((df['leads'] > 0).sum()),
                'total_clicks': int(total_clicks),
                'total_leads': int(total_leads),
                'total_admissions': int(total_admissions),
                'total_cost': round(total_cost, 2),
                'overall_lead_rate': round(overall_lead_rate, 2),
                'overall_cpl': round(overall_cpl, 2) if overall_cpl > 0 else None
            },
            'ad_groups': ad_groups,
            'recommendations': recommendations
        }

    def _get_status(self, row) -> str:
        """Determine ad group status based on metrics."""
        if row['lead_score'] >= 60:
            return 'top_performer'
        elif row['lead_score'] >= 30:
            return 'moderate'
        elif row['leads'] == 0 and row['clicks'] > 100:
            return 'underperforming'
        elif row['leads'] == 0:
            return 'no_leads'
        else:
            return 'low_performer'

    def _generate_recommendations(
        self,
        df: pd.DataFrame,
        total_cost: float,
        total_leads: int
    ) -> List[Dict]:
        """Generate actionable recommendations."""
        recommendations = []
        avg_cpl = total_cost / total_leads if total_leads > 0 else 0

        # 1. Scale top performers
        top_performers = df[df['lead_score'] >= 60]
        for _, row in top_performers.iterrows():
            recommendations.append({
                'type': 'scale',
                'priority': 'high',
                'ad_group': row['ad_group_name'],
                'reason': f"Lead score: {int(row['lead_score'])}/100, {row['lead_rate']:.2f}% lead rate",
                'action': f"Increase budget on '{row['ad_group_name']}' by 20-30%",
                'potential_impact': f"Could generate {row['predicted_leads']:.0f} more leads"
            })

        # 2. Reduce underperformers
        underperformers = df[(df['leads'] == 0) & (df['clicks'] >= 100)]
        for _, row in underperformers.iterrows():
            recommendations.append({
                'type': 'reduce',
                'priority': 'high',
                'ad_group': row['ad_group_name'],
                'reason': f"0 leads from {int(row['clicks'])} clicks (${row['cost']:,.0f} spent)",
                'action': f"Reduce budget on '{row['ad_group_name']}' by 40-50%",
                'potential_savings': f"${row['cost'] * 0.4:,.0f}"
            })

        # 3. Pause zero performers with high spend
        zero_performers = df[(df['leads'] == 0) & (df['cost'] > avg_cpl * 2)]
        for _, row in zero_performers.head(3).iterrows():
            if row['ad_group_name'] not in [r['ad_group'] for r in recommendations]:
                recommendations.append({
                    'type': 'pause',
                    'priority': 'medium',
                    'ad_group': row['ad_group_name'],
                    'reason': f"Spent ${row['cost']:,.0f} with 0 leads (2x avg CPL)",
                    'action': f"Consider pausing '{row['ad_group_name']}'",
                    'potential_savings': f"${row['cost']:,.0f}"
                })

        # 4. Optimize moderate performers
        moderate = df[(df['lead_score'] >= 30) & (df['lead_score'] < 60) & (df['leads'] > 0)]
        if len(moderate) > 0:
            best_moderate = moderate.nlargest(2, 'predicted_leads')
            for _, row in best_moderate.iterrows():
                if row['ad_group_name'] not in [r['ad_group'] for r in recommendations]:
                    recommendations.append({
                        'type': 'optimize',
                        'priority': 'medium',
                        'ad_group': row['ad_group_name'],
                        'reason': f"Model predicts potential for {row['predicted_leads']:.0f} leads",
                        'action': f"Test bid increases on '{row['ad_group_name']}'",
                        'current_leads': int(row['leads'])
                    })

        return recommendations[:10]  # Limit to top 10 recommendations


def detect_ad_group_question(question: str) -> Tuple[bool, Optional[str]]:
    """
    Detect if a question is about ad groups for a specific campaign.

    Args:
        question: User's question

    Returns:
        Tuple of (is_ad_group_question, campaign_name)
    """
    question_lower = question.lower()

    # Check for ad group mention
    ad_group_terms = ['ad group', 'adgroup', 'ad groups', 'adgroups']
    has_ad_group = any(term in question_lower for term in ad_group_terms)

    if not has_ad_group:
        return False, None

    # Try to extract campaign name
    # Common patterns: "for X campaign", "for X", "in X"
    campaign_keywords = [
        'forwardrecovery', 'forward recovery',
        'wellness haven', 'wellnesshaven',
        'cpts', 'flagler'
    ]

    for keyword in campaign_keywords:
        if keyword in question_lower:
            return True, keyword

    # If we have "ad group" but no recognized campaign, still return True
    # The API can then ask for clarification or show all campaigns
    return True, None
