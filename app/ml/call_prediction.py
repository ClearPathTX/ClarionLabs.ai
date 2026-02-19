"""
ML Models for Phone Call Prediction and Optimization

This module implements ML models to predict and optimize phone call generation
from Google Ads campaigns, enabling AI-powered recommendations.
"""

import pandas as pd
import numpy as np
from datetime import datetime, timedelta
from typing import Dict, List, Optional, Tuple
from sqlalchemy.orm import Session
from sqlalchemy import text
from loguru import logger

import xgboost as xgb
import lightgbm as lgb
from sklearn.model_selection import train_test_split, TimeSeriesSplit
from sklearn.preprocessing import LabelEncoder
from sklearn.metrics import (
    mean_absolute_error,
    mean_squared_error,
    r2_score,
    classification_report,
    roc_auc_score
)
import joblib
import os


class CallPredictionFeatureEngineer:
    """
    Feature engineering specifically for call prediction models
    """

    def __init__(self, db: Session):
        self.db = db

    def extract_keyword_intent_features(self, keyword_text: str) -> Dict:
        """
        Extract intent signals from keyword text

        Args:
            keyword_text: The keyword string

        Returns:
            Dictionary of boolean/numeric features
        """
        kw_lower = keyword_text.lower()

        return {
            'has_near_me': int('near me' in kw_lower),
            'has_inpatient': int('inpatient' in kw_lower),
            'has_insurance': int(any(word in kw_lower for word in ['insurance', 'ppo', 'covered'])),
            'has_detox': int('detox' in kw_lower),
            'has_pet': int('pet' in kw_lower),
            'has_luxury': int(any(word in kw_lower for word in ['luxury', 'private'])),
            'has_phone': int('phone' in kw_lower),
            'has_duration': int(any(word in kw_lower for word in ['30 day', '90 day', '60 day'])),
            'is_alcohol': int('alcohol' in kw_lower),
            'is_drug': int(any(word in kw_lower for word in ['drug', 'substance'])),
            'has_treatment': int('treatment' in kw_lower),
            'has_rehab': int('rehab' in kw_lower),
            'has_center': int('center' in kw_lower or 'centers' in kw_lower),
            'word_count': len(keyword_text.split()),
            'char_count': len(keyword_text)
        }

    def create_training_dataset(
        self,
        start_date: Optional[datetime] = None,
        end_date: Optional[datetime] = None,
        min_impressions: int = 10
    ) -> pd.DataFrame:
        """
        Create training dataset for call prediction models

        Args:
            start_date: Start date for data
            end_date: End date for data
            min_impressions: Minimum impressions to include keyword

        Returns:
            DataFrame ready for ML training
        """
        logger.info("Creating call prediction training dataset")

        if not start_date:
            start_date = datetime.now() - timedelta(days=120)
        if not end_date:
            end_date = datetime.now()

        # Query to join keyword performance with call data
        query = text("""
            WITH daily_keyword_perf AS (
                SELECT
                    DATE(kp.date) as date,
                    kp.keyword_text,
                    kp.match_type,
                    kp.campaign_id,
                    SUM(kp.clicks) as clicks,
                    SUM(kp.impressions) as impressions,
                    AVG(kp.quality_score) as quality_score,
                    AVG(kp.click_through_rate) as ctr,
                    SUM(kp.conversions) as conversions,
                    AVG(kp.search_impression_share) as impression_share,
                    AVG(kp.top_impression_percentage) as top_impression_pct,
                    AVG(kp.average_cost_per_click) as avg_cpc,
                    SUM(kp.cost_micros) / 1000000.0 as cost_dollars
                FROM keyword_performance kp
                WHERE kp.date >= :start_date
                    AND kp.date <= :end_date
                    AND kp.impressions >= :min_impressions
                GROUP BY DATE(kp.date), kp.keyword_text, kp.match_type, kp.campaign_id
            ),
            daily_calls AS (
                SELECT
                    DATE(call_datetime) as date,
                    keyword,
                    campaign_id,
                    COUNT(DISTINCT call_id) as call_count,
                    COUNT(DISTINCT CASE WHEN call_outcome = 'answered' THEN call_id END) as answered_count,
                    AVG(call_duration_seconds) as avg_call_duration
                FROM call_level_data
                WHERE call_datetime >= :start_date
                    AND call_datetime <= :end_date
                    AND keyword IS NOT NULL
                GROUP BY DATE(call_datetime), keyword, campaign_id
            )
            SELECT
                kp.*,
                COALESCE(dc.call_count, 0) as calls,
                COALESCE(dc.answered_count, 0) as answered_calls,
                COALESCE(dc.avg_call_duration, 0) as avg_duration,
                EXTRACT(DOW FROM kp.date) as day_of_week,
                CASE WHEN EXTRACT(DOW FROM kp.date) BETWEEN 1 AND 5 THEN 1 ELSE 0 END as is_weekday,
                CASE WHEN EXTRACT(DOW FROM kp.date) IN (2, 3) THEN 1 ELSE 0 END as is_peak_day
            FROM daily_keyword_perf kp
            LEFT JOIN daily_calls dc ON
                kp.date = dc.date
                AND kp.keyword_text = dc.keyword
                AND kp.campaign_id = dc.campaign_id
            ORDER BY kp.date DESC
        """)

        result = self.db.execute(
            query,
            {
                'start_date': start_date,
                'end_date': end_date,
                'min_impressions': min_impressions
            }
        )

        rows = result.fetchall()
        if rows:
            df = pd.DataFrame(rows, columns=rows[0]._mapping.keys())
        else:
            df = pd.DataFrame()
        logger.info(f"Fetched {len(df)} rows from database")

        if df.empty:
            logger.warning("No data returned from query")
            return df

        # Extract keyword intent features
        logger.info("Extracting keyword intent features...")
        intent_features = df['keyword_text'].apply(self.extract_keyword_intent_features)
        intent_df = pd.DataFrame(intent_features.tolist())

        # Combine with main dataset
        df = pd.concat([df, intent_df], axis=1)

        # Encode match type
        if 'match_type' in df.columns:
            le = LabelEncoder()
            df['match_type_encoded'] = le.fit_transform(df['match_type'].fillna('EXACT'))

        # Convert object columns to numeric (fix for XGBoost)
        numeric_column_names = [
            'quality_score', 'cost_dollars', 'day_of_week', 'avg_cpc',
            'clicks', 'impressions', 'conversions', 'ctr',
            'impression_share', 'top_impression_pct', 'calls'
        ]
        for col in numeric_column_names:
            if col in df.columns:
                df[col] = pd.to_numeric(df[col], errors='coerce')

        # Fill nulls
        numeric_cols = df.select_dtypes(include=[np.number]).columns
        df[numeric_cols] = df[numeric_cols].fillna(0)

        # Create call efficiency metrics
        df['calls_per_click'] = np.where(
            df['clicks'] > 0,
            df['calls'] / df['clicks'],
            0
        )
        df['calls_per_1000_imp'] = np.where(
            df['impressions'] > 0,
            (df['calls'] / df['impressions']) * 1000,
            0
        )

        # Binary target: has calls or not
        df['has_calls'] = (df['calls'] > 0).astype(int)

        logger.success(f"Created training dataset with {len(df)} samples and {len(df.columns)} features")
        return df


class CallPredictionModel:
    """
    ML Model for predicting phone call generation
    """

    def __init__(self, model_dir: str = "./models/call_prediction"):
        self.model_dir = model_dir
        os.makedirs(model_dir, exist_ok=True)

        self.classifier = None  # Predicts probability of calls
        self.regressor = None   # Predicts call volume
        self.feature_columns = None
        self.label_encoders = {}

    def prepare_features(self, df: pd.DataFrame) -> Tuple[pd.DataFrame, pd.Series, pd.Series]:
        """
        Prepare features for training

        Args:
            df: Input dataframe

        Returns:
            Tuple of (X, y_classification, y_regression)
        """
        # Define feature columns
        self.feature_columns = [
            # Performance metrics
            'clicks', 'impressions', 'quality_score', 'ctr', 'conversions',
            'impression_share', 'top_impression_pct', 'avg_cpc', 'cost_dollars',

            # Keyword intent features
            'has_near_me', 'has_inpatient', 'has_insurance', 'has_detox',
            'has_pet', 'has_luxury', 'has_phone', 'has_duration',
            'is_alcohol', 'is_drug', 'has_treatment', 'has_rehab', 'has_center',
            'word_count', 'char_count',

            # Match type
            'match_type_encoded',

            # Temporal features
            'day_of_week', 'is_weekday', 'is_peak_day'
        ]

        # Only use columns that exist
        available_features = [col for col in self.feature_columns if col in df.columns]
        self.feature_columns = available_features

        X = df[self.feature_columns].copy()
        y_class = df['has_calls']
        y_reg = df['calls']

        return X, y_class, y_reg

    def train(
        self,
        df: pd.DataFrame,
        test_size: float = 0.2,
        random_state: int = 42,
        sample_weights: Optional[np.ndarray] = None
    ) -> Dict:
        """
        Train both classification and regression models

        Args:
            df: Training dataframe
            test_size: Test split ratio
            random_state: Random seed
            sample_weights: Optional per-sample weights from feedback loop

        Returns:
            Dictionary with training metrics
        """
        logger.info("Starting model training...")

        X, y_class, y_reg = self.prepare_features(df)

        # Time-based split (most recent data for test)
        df_sorted = df.sort_values('date')
        split_idx = int(len(df_sorted) * (1 - test_size))

        X_train = X.iloc[:split_idx]
        X_test = X.iloc[split_idx:]
        y_class_train = y_class.iloc[:split_idx]
        y_class_test = y_class.iloc[split_idx:]
        y_reg_train = y_reg.iloc[:split_idx]
        y_reg_test = y_reg.iloc[split_idx:]

        # Split sample weights to match train/test split
        train_weights = None
        if sample_weights is not None:
            train_weights = sample_weights[:split_idx]
            weighted_count = int((train_weights != 1.0).sum())
            logger.info(
                f"Sample weights applied: {weighted_count}/{len(train_weights)} weighted samples, "
                f"min={train_weights.min():.3f}, max={train_weights.max():.3f}, "
                f"mean={train_weights.mean():.3f}"
            )

        logger.info(f"Training set: {len(X_train)} samples, Test set: {len(X_test)} samples")

        # Train classification model (has calls or not)
        logger.info("Training classification model...")
        self.classifier = xgb.XGBClassifier(
            objective='binary:logistic',
            max_depth=6,
            learning_rate=0.1,
            n_estimators=100,
            subsample=0.8,
            colsample_bytree=0.8,
            eval_metric='auc',
            random_state=random_state
        )

        self.classifier.fit(
            X_train,
            y_class_train,
            sample_weight=train_weights,
            eval_set=[(X_test, y_class_test)],
            verbose=False
        )

        # Classification metrics
        y_class_pred = self.classifier.predict(X_test)
        y_class_proba = self.classifier.predict_proba(X_test)[:, 1]

        class_metrics = {
            'auc': roc_auc_score(y_class_test, y_class_proba),
            'accuracy': (y_class_pred == y_class_test).mean()
        }

        logger.info(f"Classification AUC: {class_metrics['auc']:.4f}")

        # Train regression model (call volume)
        logger.info("Training regression model...")

        # Only train on samples with calls
        X_train_with_calls = X_train[y_reg_train > 0]
        y_reg_train_with_calls = y_reg_train[y_reg_train > 0]

        # Slice regression weights to match the calls-only subset
        reg_train_weights = None
        if train_weights is not None:
            reg_train_weights = train_weights[y_reg_train > 0]

        if len(X_train_with_calls) > 0:
            self.regressor = lgb.LGBMRegressor(
                objective='regression',
                num_leaves=31,
                learning_rate=0.05,
                n_estimators=100,
                subsample=0.8,
                colsample_bytree=0.8,
                random_state=random_state
            )

            self.regressor.fit(
                X_train_with_calls, y_reg_train_with_calls,
                sample_weight=reg_train_weights
            )

            # Regression metrics (on all test data)
            y_reg_pred_raw = self.regressor.predict(X_test)
            y_reg_pred_raw = np.maximum(y_reg_pred_raw, 0)  # No negative predictions

            # Combine: predicted_volume * probability_of_calls
            y_reg_pred_combined = y_reg_pred_raw * y_class_proba

            reg_metrics = {
                'mae': mean_absolute_error(y_reg_test, y_reg_pred_combined),
                'rmse': np.sqrt(mean_squared_error(y_reg_test, y_reg_pred_combined)),
                'r2': r2_score(y_reg_test, y_reg_pred_combined)
            }

            logger.info(f"Regression MAE: {reg_metrics['mae']:.4f}")
        else:
            logger.warning("Not enough samples with calls to train regressor")
            reg_metrics = {}

        # Feature importance
        feature_importance = pd.DataFrame({
            'feature': self.feature_columns,
            'importance': self.classifier.feature_importances_
        }).sort_values('importance', ascending=False)

        logger.success("Model training complete!")

        return {
            'classification': class_metrics,
            'regression': reg_metrics,
            'feature_importance': feature_importance,
            'train_samples': len(X_train),
            'test_samples': len(X_test)
        }

    def predict(self, X: pd.DataFrame) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
        """
        Predict call probability and volume

        Args:
            X: Feature dataframe

        Returns:
            Tuple of (call_probability, predicted_volume, combined_score)
        """
        if self.classifier is None:
            raise ValueError("Model not trained. Call train() first.")

        # Ensure features match training
        X_features = X[self.feature_columns]

        # Predict probability of getting calls
        call_probability = self.classifier.predict_proba(X_features)[:, 1]

        # Predict call volume
        if self.regressor is not None:
            predicted_volume = self.regressor.predict(X_features)
            predicted_volume = np.maximum(predicted_volume, 0)
        else:
            # No regressor trained - combined_score will be zero
            # This happens when training data had no samples with calls > 0
            predicted_volume = np.zeros(len(X))
            logger.warning("Regressor not available - using call_probability only (combined_score will be zero)")

        # Combined score
        combined_score = call_probability * predicted_volume

        return call_probability, predicted_volume, combined_score

    def save(self):
        """Save trained models to disk"""
        if self.classifier is None:
            raise ValueError("No classifier to save")

        joblib.dump(self.classifier, os.path.join(self.model_dir, 'classifier.pkl'))
        if self.regressor is not None:
            joblib.dump(self.regressor, os.path.join(self.model_dir, 'regressor.pkl'))
        joblib.dump(self.feature_columns, os.path.join(self.model_dir, 'feature_columns.pkl'))

        logger.success(f"Models saved to {self.model_dir}")

    def load(self):
        """Load trained models from disk"""
        self.classifier = joblib.load(os.path.join(self.model_dir, 'classifier.pkl'))
        regressor_path = os.path.join(self.model_dir, 'regressor.pkl')
        if os.path.exists(regressor_path):
            self.regressor = joblib.load(regressor_path)
        self.feature_columns = joblib.load(os.path.join(self.model_dir, 'feature_columns.pkl'))

        logger.success(f"Models loaded from {self.model_dir}")

    def evaluate(self, df: pd.DataFrame) -> Dict:
        """
        Evaluate model performance on a dataset.

        Args:
            df: DataFrame with features and targets (must have 'has_calls' and 'calls' columns)

        Returns:
            Dictionary with classification and regression metrics
        """
        if self.classifier is None:
            raise ValueError("Model not loaded. Call load() first.")

        # Build feature matrix with all required columns (fill missing with 0)
        X = pd.DataFrame(index=df.index)
        missing_features = []
        for col in self.feature_columns:
            if col in df.columns:
                X[col] = df[col].fillna(0)
            else:
                X[col] = 0
                missing_features.append(col)

        if missing_features:
            logger.warning(f"Missing {len(missing_features)} features (filled with 0): {missing_features[:5]}...")

        y_class = df['has_calls'] if 'has_calls' in df.columns else (df['calls'] > 0).astype(int)
        y_reg = df['calls']

        # Classification metrics
        y_class_pred = self.classifier.predict(X)
        y_class_proba = self.classifier.predict_proba(X)[:, 1]

        class_metrics = {
            'auc': roc_auc_score(y_class, y_class_proba) if len(np.unique(y_class)) > 1 else 0.5,
            'accuracy': float((y_class_pred == y_class).mean())
        }

        # Regression metrics
        reg_metrics = {}
        if self.regressor is not None:
            y_reg_pred = self.regressor.predict(X)
            y_reg_pred = np.maximum(y_reg_pred, 0)
            y_reg_pred_combined = y_reg_pred * y_class_proba

            reg_metrics = {
                'mae': float(mean_absolute_error(y_reg, y_reg_pred_combined)),
                'rmse': float(np.sqrt(mean_squared_error(y_reg, y_reg_pred_combined))),
                'r2': float(r2_score(y_reg, y_reg_pred_combined))
            }

        logger.info(f"Evaluation complete: AUC={class_metrics['auc']:.4f}, Accuracy={class_metrics['accuracy']:.4f}")

        return {
            'classification': class_metrics,
            'regression': reg_metrics,
            'samples_evaluated': len(df)
        }


class CallOptimizationEngine:
    """
    Uses ML predictions to generate actionable recommendations
    """

    def __init__(self, db: Session, model: CallPredictionModel):
        self.db = db
        self.model = model
        self.feature_engineer = CallPredictionFeatureEngineer(db)

    def analyze_campaign_performance(
        self,
        campaign_id: int,
        lookback_days: int = 14
    ) -> Dict:
        """
        Analyze what's working and not working for a campaign

        Args:
            campaign_id: Campaign to analyze
            lookback_days: Days to look back

        Returns:
            Dictionary with analysis results
        """
        logger.info(f"Analyzing campaign {campaign_id} performance")

        end_date = datetime.now()
        start_date = end_date - timedelta(days=lookback_days)

        # Get keyword performance with calls
        query = text("""
            WITH deduped_keywords AS (
                -- Deduplicate by taking max values per date/keyword/match_type
                SELECT DISTINCT ON (date, keyword_text, match_type, campaign_id)
                    keyword_text,
                    match_type,
                    date,
                    clicks,
                    impressions,
                    quality_score,
                    click_through_rate,
                    conversions,
                    search_impression_share,
                    cost_micros
                FROM keyword_performance
                WHERE campaign_id = :campaign_id
                    AND date >= :start_date
                    AND date <= :end_date
                ORDER BY date, keyword_text, match_type, campaign_id, id DESC
            ),
            keyword_perf AS (
                SELECT
                    keyword_text,
                    match_type,
                    SUM(clicks) as total_clicks,
                    SUM(impressions) as total_impressions,
                    AVG(quality_score) as avg_quality_score,
                    AVG(click_through_rate) as avg_ctr,
                    SUM(conversions) as total_conversions,
                    AVG(search_impression_share) as avg_impression_share,
                    SUM(cost_micros) / 1000000.0 as total_cost
                FROM deduped_keywords
                GROUP BY keyword_text, match_type
            ),
            keyword_calls AS (
                SELECT
                    keyword,
                    COUNT(DISTINCT call_id) as call_count,
                    COUNT(DISTINCT CASE WHEN call_outcome = 'answered' THEN call_id END) as answered_count
                FROM call_level_data
                WHERE campaign_id = :campaign_id
                    AND call_datetime >= :start_date
                    AND call_datetime <= :end_date
                    AND keyword IS NOT NULL
                GROUP BY keyword
            ),
            keyword_crm AS (
                SELECT
                    cld.keyword,
                    COUNT(DISTINCT ce.lead_id) as lead_count,
                    COUNT(DISTINCT CASE WHEN ce.vob_verified THEN ce.lead_id END) as vob_count,
                    COUNT(DISTINCT CASE WHEN ce.admitted THEN ce.lead_id END) as admit_count
                FROM call_level_data cld
                LEFT JOIN crm_enhancement ce ON cld.gclid = ce.gclid
                WHERE cld.campaign_id = :campaign_id
                    AND cld.call_datetime >= :start_date
                    AND cld.call_datetime <= :end_date
                    AND cld.keyword IS NOT NULL
                GROUP BY cld.keyword
            )
            SELECT
                kp.*,
                COALESCE(kc.call_count, 0) as calls,
                COALESCE(kc.answered_count, 0) as answered_calls,
                COALESCE(kcrm.lead_count, 0) as leads,
                COALESCE(kcrm.vob_count, 0) as vobs,
                COALESCE(kcrm.admit_count, 0) as admits
            FROM keyword_perf kp
            LEFT JOIN keyword_calls kc ON kp.keyword_text = kc.keyword
            LEFT JOIN keyword_crm kcrm ON kp.keyword_text = kcrm.keyword
            ORDER BY calls DESC, total_clicks DESC
        """)

        result = self.db.execute(
            query,
            {
                'campaign_id': campaign_id,
                'start_date': start_date,
                'end_date': end_date
            }
        )

        rows = result.fetchall()
        if rows:
            df = pd.DataFrame(rows, columns=rows[0]._mapping.keys())
        else:
            df = pd.DataFrame()

        if df.empty:
            return {
                'status': 'no_data',
                'message': f'No data found for campaign {campaign_id}'
            }

        # Convert Decimal columns to float (fix for division by zero with Decimals)
        numeric_cols = ['total_clicks', 'total_impressions', 'avg_quality_score', 'avg_ctr',
                       'total_conversions', 'avg_impression_share', 'total_cost', 'calls', 'answered_calls',
                       'leads', 'vobs', 'admits']
        for col in numeric_cols:
            if col in df.columns:
                df[col] = pd.to_numeric(df[col], errors='coerce').fillna(0)

        # Calculate efficiency metrics
        df['calls_per_click'] = np.where(df['total_clicks'] > 0, df['calls'] / df['total_clicks'], 0)
        df['cost_per_call'] = np.where(df['calls'] > 0, df['total_cost'] / df['calls'], 0)
        df['avg_cpc'] = np.where(df['total_clicks'] > 0, df['total_cost'] / df['total_clicks'], 0)

        # Format keywords with Google Ads match type notation
        def format_keyword_with_match_type(row):
            keyword = row['keyword_text']
            match_type = row['match_type']
            if match_type == 'EXACT':
                return f'[{keyword}]'
            elif match_type == 'PHRASE':
                return f'"{keyword}"'
            else:  # BROAD
                return keyword

        df['formatted_keyword'] = df.apply(format_keyword_with_match_type, axis=1)

        # Categorize keywords
        top_performers = df[df['calls'] > 0].nlargest(10, 'calls')
        underperformers = df[(df['total_clicks'] >= 10) & (df['calls'] == 0)]
        high_efficiency = df[df['calls_per_click'] > df['calls_per_click'].quantile(0.75)]

        return {
            'status': 'success',
            'period': f'Last {lookback_days} days',
            'total_keywords': int(len(df)),
            'keywords_with_calls': int((df['calls'] > 0).sum()),
            'total_calls': float(df['calls'].sum()),
            'total_cost': float(df['total_cost'].sum()),
            'avg_cost_per_call': float(df['total_cost'].sum() / max(df['calls'].sum(), 1)),
            'top_performers': top_performers[['formatted_keyword', 'calls', 'leads', 'vobs', 'admits', 'total_conversions', 'calls_per_click', 'avg_cpc', 'total_cost']].astype(object).to_dict('records'),
            'underperformers': underperformers[['formatted_keyword', 'total_clicks', 'total_impressions', 'leads', 'vobs', 'admits', 'total_conversions', 'avg_cpc', 'total_cost']].head(10).astype(object).to_dict('records'),
            'high_efficiency_keywords': high_efficiency[['formatted_keyword', 'calls_per_click', 'leads', 'vobs', 'admits', 'total_conversions', 'avg_cpc', 'calls']].head(5).astype(object).to_dict('records')
        }

    def compare_periods(
        self,
        campaign_id: int,
        current_days: int = 7,
        previous_days: int = 7
    ) -> Dict:
        """
        Compare two time periods to identify changes

        Args:
            campaign_id: Campaign to analyze
            current_days: Days in current period
            previous_days: Days in previous period

        Returns:
            Week-over-week comparison
        """
        logger.info(f"Comparing periods for campaign {campaign_id}")

        end_date = datetime.now()
        current_start = end_date - timedelta(days=current_days)
        previous_start = current_start - timedelta(days=previous_days)
        previous_end = current_start

        # Get current period data
        current_query = text("""
            SELECT
                SUM(kp.clicks) as clicks,
                SUM(kp.impressions) as impressions,
                SUM(kp.conversions) as conversions,
                SUM(kp.cost_micros) / 1000000.0 as cost,
                COUNT(DISTINCT c.call_id) as calls
            FROM keyword_performance kp
            LEFT JOIN call_level_data c ON
                kp.campaign_id = c.campaign_id
                AND DATE(kp.date) = DATE(c.call_datetime)
            WHERE kp.campaign_id = :campaign_id
                AND kp.date >= :start_date
                AND kp.date <= :end_date
        """)

        current_result = self.db.execute(
            current_query,
            {'campaign_id': campaign_id, 'start_date': current_start, 'end_date': end_date}
        ).fetchone()

        previous_result = self.db.execute(
            current_query,
            {'campaign_id': campaign_id, 'start_date': previous_start, 'end_date': previous_end}
        ).fetchone()

        # Calculate changes
        def calc_change(current, previous):
            if previous == 0:
                return 0 if current == 0 else 100
            return ((current - previous) / previous) * 100

        # Convert SQLAlchemy Row to dict
        current_dict = dict(current_result._mapping) if current_result else {}
        previous_dict = dict(previous_result._mapping) if previous_result else {}

        comparison = {
            'current_period': f'Last {current_days} days',
            'previous_period': f'{previous_days} days before that',
            'metrics': {}
        }

        for metric in ['clicks', 'impressions', 'conversions', 'cost', 'calls']:
            curr_val = current_dict.get(metric, 0) or 0
            prev_val = previous_dict.get(metric, 0) or 0
            change_pct = calc_change(curr_val, prev_val)

            comparison['metrics'][metric] = {
                'current': float(curr_val),
                'previous': float(prev_val),
                'change_pct': float(change_pct),
                'direction': 'up' if change_pct > 0 else 'down' if change_pct < 0 else 'flat'
            }

        return comparison

    def generate_recommendations(
        self,
        campaign_id: int,
        top_n: int = 10
    ) -> Dict:
        """
        Generate ML-powered recommendations to increase calls

        Args:
            campaign_id: Campaign to analyze
            top_n: Number of recommendations

        Returns:
            List of actionable recommendations
        """
        logger.info(f"Generating recommendations for campaign {campaign_id}")

        # Get current keyword performance
        df = self.feature_engineer.create_training_dataset(
            start_date=datetime.now() - timedelta(days=30),
            end_date=datetime.now()
        )

        if df.empty:
            return {'status': 'no_data', 'recommendations': []}

        # Filter to this campaign
        campaign_df = df[df['campaign_id'] == campaign_id].copy()

        if campaign_df.empty:
            return {'status': 'no_campaign_data', 'recommendations': []}

        # Get ML predictions
        X = campaign_df[self.model.feature_columns]
        call_prob, predicted_volume, combined_score = self.model.predict(X)

        campaign_df['call_probability'] = call_prob
        campaign_df['predicted_calls'] = predicted_volume
        campaign_df['opportunity_score'] = combined_score

        recommendations = []

        # 1. High-opportunity keywords (high prediction, currently underperforming)
        high_opportunity = campaign_df[
            (campaign_df['call_probability'] > 0.5) &
            (campaign_df['calls'] < campaign_df['predicted_calls'])
        ].nlargest(5, 'opportunity_score')

        if not high_opportunity.empty:
            for _, row in high_opportunity.iterrows():
                recommendations.append({
                    'type': 'increase_bids',
                    'priority': 'high',
                    'keyword': row['keyword_text'],
                    'reason': f"High call probability ({row['call_probability']:.2%}) but underperforming",
                    'predicted_calls': float(row['predicted_calls']),
                    'current_calls': int(row['calls']),
                    'call_probability': float(row['call_probability']),
                    'action': f"Increase bids by 30-50% for '{row['keyword_text']}'"
                })

        # 2. Add "near me" variants
        non_near_me = campaign_df[
            (~campaign_df['keyword_text'].str.contains('near me', case=False)) &
            (campaign_df['conversions'] > 0)
        ].nlargest(5, 'conversions')

        for _, row in non_near_me.iterrows():
            recommendations.append({
                'type': 'keyword_expansion',
                'priority': 'medium',
                'keyword': row['keyword_text'],
                'reason': '"Near me" keywords have 3-5x higher call rates',
                'action': f"Add keyword: '{row['keyword_text']} near me' (phrase match)"
            })

        # 3. Convert to phrase match
        exact_match_performers = campaign_df[
            (campaign_df['match_type'] == 'EXACT') &
            (campaign_df['calls'] > 0)
        ].nlargest(3, 'calls')

        for _, row in exact_match_performers.iterrows():
            recommendations.append({
                'type': 'match_type_optimization',
                'priority': 'medium',
                'keyword': row['keyword_text'],
                'reason': 'Phrase match has 80% higher call efficiency than exact match',
                'action': f"Add phrase match variant of '{row['keyword_text']}'"
            })

        # 4. Pause low performers
        low_performers = campaign_df[
            (campaign_df['clicks'] >= 20) &
            (campaign_df['calls'] == 0) &
            (campaign_df['call_probability'] < 0.2)
        ].nlargest(5, 'cost_dollars')

        for _, row in low_performers.iterrows():
            recommendations.append({
                'type': 'pause_keyword',
                'priority': 'high',  # High priority to stop wasting money
                'keyword': row['keyword_text'],
                'reason': f"Low call probability ({row['call_probability']:.2%}) with ${row['cost_dollars']:.2f} spend",
                'call_probability': float(row['call_probability']),
                'cost_wasted': float(row['cost_dollars']),
                'action': f"Pause or reduce bids on '{row['keyword_text']}'"
            })

        return {
            'status': 'success',
            'campaign_id': campaign_id,
            'total_recommendations': len(recommendations),
            'recommendations': recommendations[:top_n]
        }
