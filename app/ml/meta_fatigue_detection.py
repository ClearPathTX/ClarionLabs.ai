"""
Meta Ads Audience Fatigue Detection

Binary classifier to detect fatigued ads based on frequency trends.
High frequency + declining CTR/engagement = ad fatigue.

Features:
- Uses frequency and performance trends to identify fatigue
- Rule-based labeling for supervised learning
- XGBoost classifier with class imbalance handling
- Generates recommendations for fatigued ads
"""

import pandas as pd
import numpy as np
from datetime import datetime, timedelta
from typing import Dict, List, Optional, Tuple
from sqlalchemy.orm import Session
from sqlalchemy import text
from loguru import logger

import xgboost as xgb
from sklearn.model_selection import train_test_split
from sklearn.metrics import (
    classification_report,
    roc_auc_score,
    precision_recall_fscore_support
)
import joblib
import os


class MetaFatigueFeatureEngineer:
    """
    Feature engineering for fatigue detection.
    Calculates trend features from daily insights data.
    """

    def __init__(self, db: Session):
        self.db = db

    def create_training_dataset(
        self,
        lookback_days: int = 90,
        account_ids: Optional[List[str]] = None
    ) -> pd.DataFrame:
        """
        Create training dataset with trend features for fatigue detection.

        Calculates:
        - Current metrics (last 3 days average)
        - 7-day and 14-day trends
        - Reach saturation metrics

        Args:
            lookback_days: Days to look back
            account_ids: Optional list of account IDs to filter

        Returns:
            DataFrame with trend features for fatigue detection
        """
        logger.info("Creating fatigue detection training dataset")

        # Build account filter
        account_filter = ""
        if account_ids:
            account_filter = "AND i.account_id = ANY(:account_ids)"

        query = text(f"""
            WITH daily_metrics AS (
                SELECT
                    i.ad_id,
                    i.campaign_id,
                    i.account_id,
                    i.date,
                    i.frequency,
                    i.ctr,
                    i.cpm,
                    i.reach,
                    i.impressions,
                    i.spend,
                    -- Calculate CPL if leads exist (handle NULL and non-array values)
                    CASE
                        WHEN i.actions IS NOT NULL
                            AND jsonb_typeof(i.actions) = 'array'
                            AND (
                                SELECT SUM((elem->>'value')::int)
                                FROM jsonb_array_elements(i.actions) AS elem
                                WHERE elem->>'action_type' IN ('lead', 'leadgen_grouped')
                            ) > 0 THEN
                            i.spend / (
                                SELECT SUM((elem->>'value')::int)
                                FROM jsonb_array_elements(i.actions) AS elem
                                WHERE elem->>'action_type' IN ('lead', 'leadgen_grouped')
                            )
                        ELSE NULL
                    END as cpl
                FROM meta_ads_insights_daily i
                WHERE i.date >= CURRENT_DATE - :lookback_days
                    AND i.ad_id IS NOT NULL
                    {account_filter}
            ),
            ad_trends AS (
                SELECT
                    ad_id,
                    campaign_id,
                    account_id,
                    -- Current metrics (last 3 days)
                    AVG(CASE WHEN date >= CURRENT_DATE - 3 THEN frequency END) as current_frequency,
                    AVG(CASE WHEN date >= CURRENT_DATE - 3 THEN ctr END) as current_ctr,
                    AVG(CASE WHEN date >= CURRENT_DATE - 3 THEN cpl END) as current_cpl,
                    AVG(CASE WHEN date >= CURRENT_DATE - 3 THEN cpm END) as current_cpm,

                    -- Previous 7 days (days 4-10)
                    AVG(CASE WHEN date BETWEEN CURRENT_DATE - 10 AND CURRENT_DATE - 4 THEN ctr END) as prev_7d_ctr,
                    AVG(CASE WHEN date BETWEEN CURRENT_DATE - 10 AND CURRENT_DATE - 4 THEN cpl END) as prev_7d_cpl,
                    AVG(CASE WHEN date BETWEEN CURRENT_DATE - 10 AND CURRENT_DATE - 4 THEN frequency END) as prev_7d_frequency,

                    -- Previous 14 days (days 11-24)
                    AVG(CASE WHEN date BETWEEN CURRENT_DATE - 24 AND CURRENT_DATE - 11 THEN ctr END) as prev_14d_ctr,
                    AVG(CASE WHEN date BETWEEN CURRENT_DATE - 24 AND CURRENT_DATE - 11 THEN cpl END) as prev_14d_cpl,
                    AVG(CASE WHEN date BETWEEN CURRENT_DATE - 24 AND CURRENT_DATE - 11 THEN frequency END) as prev_14d_frequency,

                    -- Totals
                    SUM(reach) as total_reach,
                    SUM(impressions) as total_impressions,
                    SUM(spend) as total_spend,
                    COUNT(DISTINCT date) as days_active,

                    -- Peak CTR (to compare against current)
                    MAX(ctr) as peak_ctr,
                    MIN(date) as first_date
                FROM daily_metrics
                GROUP BY ad_id, campaign_id, account_id
                HAVING COUNT(DISTINCT date) >= 7  -- At least 7 days of data
            )
            SELECT
                ad_id,
                campaign_id,
                account_id,
                current_frequency,
                current_ctr,
                current_cpl,
                current_cpm,
                prev_7d_ctr,
                prev_7d_cpl,
                prev_7d_frequency,
                prev_14d_ctr,
                prev_14d_cpl,
                prev_14d_frequency,
                total_reach,
                total_impressions,
                total_spend,
                days_active,
                peak_ctr,
                first_date
            FROM ad_trends
            WHERE current_frequency IS NOT NULL
                AND current_ctr IS NOT NULL
        """)

        params = {'lookback_days': lookback_days}
        if account_ids:
            params['account_ids'] = account_ids

        result = self.db.execute(query, params)
        rows = result.fetchall()

        if rows:
            columns = [
                'ad_id', 'campaign_id', 'account_id',
                'current_frequency', 'current_ctr', 'current_cpl', 'current_cpm',
                'prev_7d_ctr', 'prev_7d_cpl', 'prev_7d_frequency',
                'prev_14d_ctr', 'prev_14d_cpl', 'prev_14d_frequency',
                'total_reach', 'total_impressions', 'total_spend',
                'days_active', 'peak_ctr', 'first_date'
            ]
            df = pd.DataFrame(rows, columns=columns)
        else:
            df = pd.DataFrame()

        logger.info(f"Fetched {len(df)} ads for fatigue analysis")

        if df.empty:
            return df

        # Convert numeric columns from Decimal/object to float
        numeric_cols = [
            'current_frequency', 'current_ctr', 'current_cpl', 'current_cpm',
            'prev_7d_ctr', 'prev_7d_cpl', 'prev_7d_frequency',
            'prev_14d_ctr', 'prev_14d_cpl', 'prev_14d_frequency',
            'total_reach', 'total_impressions', 'total_spend', 'days_active', 'peak_ctr'
        ]
        for col in numeric_cols:
            if col in df.columns:
                df[col] = pd.to_numeric(df[col], errors='coerce')

        # Calculate trend features
        df = self._calculate_trend_features(df)

        return df

    def _calculate_trend_features(self, df: pd.DataFrame) -> pd.DataFrame:
        """Calculate derived trend features."""
        df = df.copy()

        # 7-day trends (% change)
        df['ctr_trend_7d'] = (df['current_ctr'] - df['prev_7d_ctr']) / df['prev_7d_ctr'].replace(0, np.nan)
        df['cpl_trend_7d'] = (df['current_cpl'] - df['prev_7d_cpl']) / df['prev_7d_cpl'].replace(0, np.nan)
        df['frequency_trend_7d'] = (df['current_frequency'] - df['prev_7d_frequency']) / df['prev_7d_frequency'].replace(0, np.nan)

        # 14-day trends
        df['ctr_trend_14d'] = (df['current_ctr'] - df['prev_14d_ctr']) / df['prev_14d_ctr'].replace(0, np.nan)
        df['cpl_trend_14d'] = (df['current_cpl'] - df['prev_14d_cpl']) / df['prev_14d_cpl'].replace(0, np.nan)
        df['frequency_trend_14d'] = (df['current_frequency'] - df['prev_14d_frequency']) / df['prev_14d_frequency'].replace(0, np.nan)

        # Reach saturation: impressions / reach = avg times each person saw the ad
        df['reach_saturation'] = df['total_impressions'] / df['total_reach'].replace(0, np.nan)
        df['unique_reach_pct'] = df['total_reach'] / df['total_impressions'].replace(0, np.nan)

        # Days since peak CTR
        df['ctr_vs_peak'] = df['current_ctr'] / df['peak_ctr'].replace(0, np.nan)

        # Fill NaN values
        df = df.fillna(0)

        return df

    def get_ad_fatigue_data(
        self,
        ad_id: str,
        lookback_days: int = 30
    ) -> pd.DataFrame:
        """
        Get fatigue data for a specific ad.

        Args:
            ad_id: Meta ad ID
            lookback_days: Days to look back

        Returns:
            DataFrame with daily metrics for the ad
        """
        query = text("""
            SELECT
                i.date,
                i.frequency,
                i.ctr,
                i.cpm,
                i.reach,
                i.impressions,
                i.spend
            FROM meta_ads_insights_daily i
            WHERE i.ad_id = :ad_id
                AND i.date >= CURRENT_DATE - :lookback_days
            ORDER BY i.date
        """)

        result = self.db.execute(query, {
            'ad_id': ad_id,
            'lookback_days': lookback_days
        })

        rows = result.fetchall()
        if rows:
            columns = ['date', 'frequency', 'ctr', 'cpm', 'reach', 'impressions', 'spend']
            df = pd.DataFrame(rows, columns=columns)
        else:
            df = pd.DataFrame()

        return df


class MetaFatigueDetector:
    """
    ML Model for detecting ad fatigue in Meta Ads.
    Uses XGBoost classifier to predict fatigued vs healthy ads.
    """

    # Feature columns for model
    FEATURE_COLUMNS = [
        # Current metrics
        'current_frequency', 'current_ctr', 'current_cpl', 'current_cpm',
        # 7-day trends
        'ctr_trend_7d', 'cpl_trend_7d', 'frequency_trend_7d',
        # 14-day trends
        'ctr_trend_14d', 'cpl_trend_14d', 'frequency_trend_14d',
        # Reach/saturation
        'reach_saturation', 'unique_reach_pct',
        # Performance vs peak
        'ctr_vs_peak',
        # Activity
        'days_active'
    ]

    # Fatigue thresholds (from industry benchmarks)
    FATIGUE_RULES = {
        'frequency_threshold': 3.0,      # Optimal: 1.5-3.0
        'ctr_decline_threshold': 0.20,   # 20% decline
        'cpl_increase_threshold': 0.25,  # 25% increase
        'reach_saturation_threshold': 3.0  # Avg frequency > 3x indicates audience saturation
    }

    def __init__(self, model_dir: str = "./models/meta_fatigue_detection"):
        self.model_dir = model_dir
        os.makedirs(model_dir, exist_ok=True)

        self.classifier = None
        self.feature_columns = None  # Set during training, loaded from disk

    def create_fatigue_labels(self, df: pd.DataFrame) -> np.ndarray:
        """
        Label ads as fatigued (1) or healthy (0) based on rules.
        Used to create training labels for supervised learning.

        Args:
            df: DataFrame with trend features

        Returns:
            Array of binary labels
        """
        labels = np.zeros(len(df))

        # Rule 1: High frequency + declining CTR
        mask1 = (
            (df['current_frequency'] > self.FATIGUE_RULES['frequency_threshold']) &
            (df['ctr_trend_7d'] < -self.FATIGUE_RULES['ctr_decline_threshold'])
        )

        # Rule 2: Increasing CPL trend (costs rising)
        mask2 = df['cpl_trend_7d'] > self.FATIGUE_RULES['cpl_increase_threshold']

        # Rule 3: Reach saturation (audience exhausted)
        mask3 = df['reach_saturation'] > self.FATIGUE_RULES['reach_saturation_threshold']

        # Rule 4: Significant CTR decline from peak
        mask4 = df['ctr_vs_peak'] < 0.5  # CTR less than 50% of peak

        # Combined rule
        labels[(mask1) | (mask2 & mask3) | (mask4 & mask3)] = 1

        return labels

    def prepare_features(self, df: pd.DataFrame, is_training: bool = False) -> pd.DataFrame:
        """
        Prepare features for training/prediction.

        Args:
            df: Input DataFrame
            is_training: If True, set feature_columns from available data

        Returns:
            Feature DataFrame
        """
        # Determine which feature columns to use
        if is_training:
            # During training: determine available features and save them
            self.feature_columns = [col for col in self.FEATURE_COLUMNS if col in df.columns]
            feature_cols = self.feature_columns
        elif self.feature_columns is not None:
            # During prediction: use saved feature columns
            feature_cols = self.feature_columns
        else:
            # Fallback to class constant if not trained yet
            feature_cols = [col for col in self.FEATURE_COLUMNS if col in df.columns]

        # Build feature matrix with all required columns (fill missing with 0)
        X = pd.DataFrame(index=df.index)
        for col in feature_cols:
            if col in df.columns:
                X[col] = df[col].fillna(0)
            else:
                X[col] = 0

        return X

    def train(
        self,
        df: pd.DataFrame,
        test_size: float = 0.2,
        random_state: int = 42
    ) -> Dict:
        """
        Train the fatigue detection classifier.

        Args:
            df: Training dataframe with trend features
            test_size: Test split ratio
            random_state: Random seed

        Returns:
            Dictionary with training metrics
        """
        logger.info("Starting fatigue detection model training...")

        # Create labels
        y = self.create_fatigue_labels(df)
        X = self.prepare_features(df, is_training=True)

        fatigued_count = int(y.sum())
        healthy_count = len(y) - fatigued_count

        logger.info(f"Label distribution: {fatigued_count} fatigued, {healthy_count} healthy")

        if len(X) < 10:
            logger.warning(f"Insufficient data for training: {len(X)} samples")
            return {
                'error': 'Insufficient data',
                'samples': len(X)
            }

        # Split data
        X_train, X_test, y_train, y_test = train_test_split(
            X, y, test_size=test_size, random_state=random_state, stratify=y if fatigued_count >= 2 else None
        )

        # Calculate class weight for imbalanced data
        scale_pos_weight = healthy_count / max(fatigued_count, 1)

        logger.info(f"Training set: {len(X_train)}, Test set: {len(X_test)}")
        logger.info(f"Scale pos weight: {scale_pos_weight:.2f}")

        # Train XGBoost classifier
        self.classifier = xgb.XGBClassifier(
            objective='binary:logistic',
            max_depth=5,
            learning_rate=0.1,
            n_estimators=100,
            scale_pos_weight=scale_pos_weight,
            random_state=random_state,
            eval_metric='logloss',
            verbosity=0
        )

        self.classifier.fit(X_train, y_train)

        # Predictions
        y_pred = self.classifier.predict(X_test)
        y_prob = self.classifier.predict_proba(X_test)[:, 1]

        # Metrics
        precision, recall, f1, _ = precision_recall_fscore_support(
            y_test, y_pred, average='binary', zero_division=0
        )

        try:
            auc = roc_auc_score(y_test, y_prob)
        except ValueError:
            auc = 0.0  # If only one class in test set

        metrics = {
            'auc': float(auc),
            'precision': float(precision),
            'recall': float(recall),
            'f1': float(f1)
        }

        logger.info(f"Fatigue Detection AUC: {auc:.4f}")
        logger.info(f"Fatigue Detection F1: {f1:.4f}")

        # Feature importance
        feature_importance = pd.DataFrame({
            'feature': X.columns.tolist(),
            'importance': self.classifier.feature_importances_
        }).sort_values('importance', ascending=False)

        logger.success("Fatigue detection model training complete!")

        return {
            'metrics': metrics,
            'feature_importance': feature_importance.to_dict('records'),
            'train_samples': len(X_train),
            'test_samples': len(X_test),
            'fatigued_count': fatigued_count,
            'healthy_count': healthy_count,
            'classification_report': classification_report(y_test, y_pred, output_dict=True, zero_division=0)
        }

    def detect_fatigue(self, ad_features: Dict) -> Dict:
        """
        Detect if an ad is fatigued.

        Args:
            ad_features: Dictionary with ad features

        Returns:
            Dictionary with fatigue status and recommendation
        """
        if self.classifier is None:
            raise ValueError("Model not trained. Call train() or load() first.")

        X = pd.DataFrame([ad_features])
        X = self.prepare_features(X)

        # Predict probability
        prob = self.classifier.predict_proba(X)[0, 1]

        return {
            'is_fatigued': prob > 0.5,
            'fatigue_probability': float(prob),
            'fatigue_level': self._get_fatigue_level(prob),
            'recommendation': self._get_recommendation(prob, ad_features),
            'key_indicators': self._get_key_indicators(ad_features)
        }

    def _get_fatigue_level(self, prob: float) -> str:
        """Get fatigue level from probability."""
        if prob < 0.3:
            return 'healthy'
        elif prob < 0.5:
            return 'early_warning'
        elif prob < 0.7:
            return 'moderate_fatigue'
        else:
            return 'severe_fatigue'

    def _get_recommendation(self, prob: float, features: Dict) -> str:
        """Generate recommendation based on fatigue probability and features."""
        if prob < 0.3:
            return "Healthy - continue running"
        elif prob < 0.5:
            return "Early warning - monitor closely, consider refreshing creative soon"
        elif prob < 0.7:
            freq = features.get('current_frequency', 0)
            if freq > 3.0:
                return f"Moderate fatigue (frequency: {freq:.1f}) - reduce frequency cap or refresh creative"
            else:
                return "Moderate fatigue - refresh creative or adjust targeting"
        else:
            return "Severe fatigue - pause and launch new creative immediately"

    def _get_key_indicators(self, features: Dict) -> List[Dict]:
        """Identify key indicators contributing to fatigue."""
        indicators = []

        freq = features.get('current_frequency', 0)
        if freq > 3.0:
            indicators.append({
                'metric': 'frequency',
                'value': freq,
                'threshold': 3.0,
                'status': 'high',
                'message': f'Frequency {freq:.1f} exceeds optimal range (1.5-3.0)'
            })

        ctr_trend = features.get('ctr_trend_7d', 0)
        if ctr_trend < -0.2:
            indicators.append({
                'metric': 'ctr_trend_7d',
                'value': ctr_trend,
                'threshold': -0.2,
                'status': 'declining',
                'message': f'CTR declined {abs(ctr_trend)*100:.0f}% in 7 days'
            })

        cpl_trend = features.get('cpl_trend_7d', 0)
        if cpl_trend > 0.25:
            indicators.append({
                'metric': 'cpl_trend_7d',
                'value': cpl_trend,
                'threshold': 0.25,
                'status': 'increasing',
                'message': f'CPL increased {cpl_trend*100:.0f}% in 7 days'
            })

        saturation = features.get('reach_saturation', 0)
        if saturation > 3.0:
            indicators.append({
                'metric': 'reach_saturation',
                'value': saturation,
                'threshold': 3.0,
                'status': 'saturated',
                'message': f'Audience seeing ad {saturation:.1f}x on average (>3x indicates saturation)'
            })

        return indicators

    def save(self):
        """Save trained model to disk."""
        if self.classifier is None:
            raise ValueError("No model to save")

        joblib.dump(self.classifier, os.path.join(self.model_dir, 'classifier.pkl'))

        # Save feature columns to prevent version mismatch issues
        if self.feature_columns is not None:
            joblib.dump(self.feature_columns, os.path.join(self.model_dir, 'feature_columns.pkl'))

        logger.success(f"Fatigue detection model saved to {self.model_dir}")

    def load(self):
        """Load trained model from disk."""
        classifier_path = os.path.join(self.model_dir, 'classifier.pkl')
        features_path = os.path.join(self.model_dir, 'feature_columns.pkl')

        if not os.path.exists(classifier_path):
            raise FileNotFoundError(f"No trained model found at {classifier_path}")

        self.classifier = joblib.load(classifier_path)

        # Load feature columns if available (for backwards compatibility)
        if os.path.exists(features_path):
            self.feature_columns = joblib.load(features_path)
        else:
            # Fallback to class constant for old models
            self.feature_columns = self.FEATURE_COLUMNS.copy()
            logger.warning(f"Feature columns not found at {features_path} - using class default")

        logger.success(f"Fatigue detection model loaded from {self.model_dir}")


class MetaFatigueAnalyzer:
    """
    High-level analyzer for detecting and reporting ad fatigue.
    """

    def __init__(self, db: Session, model: MetaFatigueDetector):
        self.db = db
        self.model = model
        self.feature_engineer = MetaFatigueFeatureEngineer(db)

    def analyze_account_fatigue(
        self,
        account_id: str,
        lookback_days: int = 30
    ) -> Dict:
        """
        Analyze fatigue across all ads in an account.

        Args:
            account_id: Meta Ads account ID
            lookback_days: Days to look back

        Returns:
            Dictionary with fatigue analysis
        """
        logger.info(f"Analyzing fatigue for account: {account_id}")

        df = self.feature_engineer.create_training_dataset(
            lookback_days=lookback_days,
            account_ids=[account_id]
        )

        if df.empty:
            return {
                'status': 'no_data',
                'message': f'No ads with sufficient data found for account {account_id}'
            }

        # Detect fatigue for each ad
        results = []
        for _, row in df.iterrows():
            features = row.to_dict()
            fatigue_result = self.model.detect_fatigue(features)

            results.append({
                'ad_id': str(row['ad_id']),
                'campaign_id': str(row['campaign_id']),
                'current_frequency': round(row['current_frequency'], 2),
                'current_ctr': round(row['current_ctr'], 4),
                'ctr_trend_7d': round(row.get('ctr_trend_7d', 0), 4),
                'reach_saturation': round(row.get('reach_saturation', 0), 4),
                'days_active': int(row['days_active']),
                'total_spend': round(row['total_spend'], 2),
                'fatigue_probability': fatigue_result['fatigue_probability'],
                'fatigue_level': fatigue_result['fatigue_level'],
                'recommendation': fatigue_result['recommendation'],
                'key_indicators': fatigue_result['key_indicators']
            })

        # Sort by fatigue probability
        results = sorted(results, key=lambda x: x['fatigue_probability'], reverse=True)

        # Summary stats
        fatigued_ads = [r for r in results if r['fatigue_probability'] > 0.5]
        warning_ads = [r for r in results if 0.3 <= r['fatigue_probability'] <= 0.5]
        healthy_ads = [r for r in results if r['fatigue_probability'] < 0.3]

        summary = {
            'total_ads': len(results),
            'fatigued_ads': len(fatigued_ads),
            'warning_ads': len(warning_ads),
            'healthy_ads': len(healthy_ads),
            'fatigued_spend': sum(r['total_spend'] for r in fatigued_ads),
            'avg_frequency': round(df['current_frequency'].mean(), 2)
        }

        # Generate top recommendations
        recommendations = []
        for ad in fatigued_ads[:5]:
            recommendations.append({
                'type': 'fatigue_alert',
                'priority': 'high',
                'ad_id': ad['ad_id'],
                'fatigue_level': ad['fatigue_level'],
                'action': ad['recommendation'],
                'spend_at_risk': ad['total_spend']
            })

        return {
            'status': 'success',
            'account_id': account_id,
            'period': f'Last {lookback_days} days',
            'summary': summary,
            'ads': results,
            'recommendations': recommendations
        }

    def analyze_campaign_fatigue(
        self,
        campaign_id: str,
        lookback_days: int = 30
    ) -> Dict:
        """
        Analyze fatigue for a specific campaign.

        Args:
            campaign_id: Meta campaign ID
            lookback_days: Days to look back

        Returns:
            Dictionary with fatigue analysis
        """
        logger.info(f"Analyzing fatigue for campaign: {campaign_id}")

        # Get all ads for this campaign
        df = self.feature_engineer.create_training_dataset(
            lookback_days=lookback_days
        )

        if df.empty:
            return {
                'status': 'no_data',
                'message': f'No data found for campaign {campaign_id}'
            }

        # Filter to campaign
        df = df[df['campaign_id'] == campaign_id]

        if df.empty:
            return {
                'status': 'no_data',
                'message': f'No ads with sufficient data found for campaign {campaign_id}'
            }

        # Same analysis as account
        results = []
        for _, row in df.iterrows():
            features = row.to_dict()
            fatigue_result = self.model.detect_fatigue(features)

            results.append({
                'ad_id': str(row['ad_id']),
                'current_frequency': round(row['current_frequency'], 2),
                'current_ctr': round(row['current_ctr'], 4),
                'ctr_trend_7d': round(row.get('ctr_trend_7d', 0), 4),
                'reach_saturation': round(row.get('reach_saturation', 0), 4),
                'days_active': int(row['days_active']),
                'total_spend': round(row['total_spend'], 2),
                'fatigue_probability': fatigue_result['fatigue_probability'],
                'fatigue_level': fatigue_result['fatigue_level'],
                'recommendation': fatigue_result['recommendation']
            })

        results = sorted(results, key=lambda x: x['fatigue_probability'], reverse=True)

        fatigued_ads = [r for r in results if r['fatigue_probability'] > 0.5]

        return {
            'status': 'success',
            'campaign_id': campaign_id,
            'period': f'Last {lookback_days} days',
            'summary': {
                'total_ads': len(results),
                'fatigued_ads': len(fatigued_ads),
                'avg_frequency': round(df['current_frequency'].mean(), 2),
                'fatigued_spend': sum(r['total_spend'] for r in fatigued_ads)
            },
            'ads': results
        }
