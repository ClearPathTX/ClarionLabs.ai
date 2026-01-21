"""
Meta Ads Creative Performance Predictor

Uses image features + text features to predict CTR and CPL.
Helps identify which creatives will perform best before launch.

Features:
- Extracts visual features from ad images (brightness, saturation, etc.)
- Extracts text features from headlines and body copy
- XGBoost models for CTR and CPL prediction
- Creative scoring for A/B test prioritization
"""

import pandas as pd
import numpy as np
from datetime import datetime, timedelta
from typing import Dict, List, Optional, Tuple
from sqlalchemy.orm import Session
from sqlalchemy import text
from loguru import logger
from io import BytesIO

import xgboost as xgb
from sklearn.model_selection import train_test_split
from sklearn.preprocessing import LabelEncoder, StandardScaler
from sklearn.metrics import mean_absolute_error, r2_score
import joblib
import os

try:
    from PIL import Image
    PIL_AVAILABLE = True
except ImportError:
    PIL_AVAILABLE = False
    logger.warning("PIL not available - image feature extraction disabled")


class MetaCreativeFeatureEngineer:
    """
    Feature engineering for creative performance prediction.
    Extracts features from images and text.
    """

    def __init__(self, db: Session, s3_client=None):
        self.db = db
        self.s3_client = s3_client

    def create_training_dataset(
        self,
        start_date: Optional[datetime] = None,
        end_date: Optional[datetime] = None,
        min_impressions: int = 1000,
        account_ids: Optional[List[str]] = None
    ) -> pd.DataFrame:
        """
        Create training dataset with creative features and performance.

        Args:
            start_date: Start date (default: 120 days ago)
            end_date: End date (default: today)
            min_impressions: Minimum impressions to include
            account_ids: Optional list of account IDs to filter

        Returns:
            DataFrame with creative features and performance metrics
        """
        logger.info("Creating creative performance training dataset")

        if not start_date:
            start_date = datetime.now() - timedelta(days=120)
        if not end_date:
            end_date = datetime.now()

        # Build account filter
        account_filter = ""
        if account_ids:
            account_filter = "AND i.account_id = ANY(:account_ids)"

        query = text(f"""
            SELECT
                c.creative_id,
                c.headline,
                c.body,
                c.cta_type,
                c.image_hash,
                c.video_id,
                img.s3_path,
                img.width as image_width,
                img.height as image_height,
                SUM(i.spend)::float as spend,
                SUM(i.impressions)::float as impressions,
                SUM(i.clicks)::float as clicks,
                AVG(i.ctr)::float as ctr,
                AVG(i.cpc)::float as cpc,
                AVG(i.cpm)::float as cpm,
                -- Extract leads (handle NULL and non-array values)
                SUM(
                    CASE
                        WHEN i.actions IS NOT NULL AND jsonb_typeof(i.actions) = 'array' THEN
                            COALESCE(
                                (
                                    SELECT SUM((elem->>'value')::int)
                                    FROM jsonb_array_elements(i.actions) AS elem
                                    WHERE elem->>'action_type' IN ('lead', 'leadgen_grouped')
                                ), 0
                            )
                        ELSE 0
                    END
                )::float as leads
            FROM meta_ads_creatives c
            JOIN meta_ads_ads a ON a.creative_id = c.creative_id
            JOIN meta_ads_insights_daily i ON i.ad_id = a.ad_id
            LEFT JOIN meta_ads_images img ON img.image_hash = c.image_hash
            WHERE i.date >= :start_date
                AND i.date <= :end_date
                {account_filter}
            GROUP BY c.creative_id, c.headline, c.body, c.cta_type,
                     c.image_hash, c.video_id, img.s3_path, img.width, img.height
            HAVING SUM(i.impressions) >= :min_impressions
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
                'creative_id', 'headline', 'body', 'cta_type',
                'image_hash', 'video_id', 's3_path',
                'image_width', 'image_height',
                'spend', 'impressions', 'clicks', 'ctr', 'cpc', 'cpm', 'leads'
            ]
            df = pd.DataFrame(rows, columns=columns)
        else:
            df = pd.DataFrame()

        logger.info(f"Fetched {len(df)} creatives for analysis")

        if df.empty:
            return df

        # Calculate CPL
        df['cpl'] = df['spend'] / df['leads'].replace(0, np.nan)

        # Extract text features
        df = self._extract_text_features(df)

        # Extract image features if available
        df = self._extract_basic_image_features(df)

        # Fill NaN
        df = df.fillna(0)

        return df

    def _extract_text_features(self, df: pd.DataFrame) -> pd.DataFrame:
        """Extract features from headline and body text."""
        df = df.copy()

        # Headline features
        df['headline_length'] = df['headline'].fillna('').str.len()
        df['headline_word_count'] = df['headline'].fillna('').str.split().str.len()
        df['headline_has_question'] = df['headline'].fillna('').str.contains(r'\?').astype(int)
        df['headline_has_number'] = df['headline'].fillna('').str.contains(r'\d').astype(int)
        df['headline_has_exclamation'] = df['headline'].fillna('').str.contains(r'!').astype(int)
        df['headline_all_caps_words'] = df['headline'].fillna('').apply(
            lambda x: sum(1 for word in x.split() if word.isupper() and len(word) > 1)
        )

        # Body features
        df['body_length'] = df['body'].fillna('').str.len()
        df['body_word_count'] = df['body'].fillna('').str.split().str.len()
        df['body_has_question'] = df['body'].fillna('').str.contains(r'\?').astype(int)
        df['body_has_number'] = df['body'].fillna('').str.contains(r'\d').astype(int)
        df['body_sentence_count'] = df['body'].fillna('').str.count(r'[.!?]+')

        # Combined text features
        df['has_question'] = ((df['headline_has_question'] == 1) | (df['body_has_question'] == 1)).astype(int)
        df['has_number'] = ((df['headline_has_number'] == 1) | (df['body_has_number'] == 1)).astype(int)

        # Check for emoji (simplified - checks for characters outside basic ASCII)
        df['has_emoji'] = df.apply(
            lambda row: int(any(ord(c) > 127 for c in str(row['headline'] or '') + str(row['body'] or ''))),
            axis=1
        )

        # Creative type flags
        df['has_video'] = (df['video_id'].notna() & (df['video_id'] != '')).astype(int)
        df['has_image'] = (df['image_hash'].notna() & (df['image_hash'] != '')).astype(int)

        return df

    def _extract_basic_image_features(self, df: pd.DataFrame) -> pd.DataFrame:
        """Extract basic image features from metadata."""
        df = df.copy()

        # Aspect ratio from dimensions
        df['aspect_ratio'] = df['image_width'] / df['image_height'].replace(0, np.nan)
        df['aspect_ratio'] = df['aspect_ratio'].fillna(1.0)

        # Image size category
        df['is_square'] = ((df['aspect_ratio'] >= 0.9) & (df['aspect_ratio'] <= 1.1)).astype(int)
        df['is_landscape'] = (df['aspect_ratio'] > 1.1).astype(int)
        df['is_portrait'] = (df['aspect_ratio'] < 0.9).astype(int)

        # Image resolution
        df['image_pixels'] = df['image_width'] * df['image_height']
        df['is_high_res'] = (df['image_pixels'] > 500000).astype(int)

        return df

    def extract_image_features_from_bytes(self, image_bytes: bytes) -> Dict:
        """
        Extract visual features from image bytes using PIL.

        Args:
            image_bytes: Raw image bytes

        Returns:
            Dictionary of image features
        """
        if not PIL_AVAILABLE:
            return {}

        try:
            image = Image.open(BytesIO(image_bytes))
            width, height = image.size

            # Convert to RGB array
            if image.mode != 'RGB':
                image = image.convert('RGB')
            img_array = np.array(image) / 255.0

            # Calculate visual features
            brightness = float(np.mean(img_array))
            saturation = float(np.std(img_array))
            contrast = float(np.max(img_array) - np.min(img_array))

            # Color channel means
            r_mean = float(np.mean(img_array[:, :, 0]))
            g_mean = float(np.mean(img_array[:, :, 1]))
            b_mean = float(np.mean(img_array[:, :, 2]))

            # Dominant color check
            is_warm = int(r_mean > (b_mean + 0.1))  # Red/orange dominant
            is_cool = int(b_mean > (r_mean + 0.1))  # Blue dominant

            return {
                'image_width': width,
                'image_height': height,
                'aspect_ratio': width / height,
                'brightness': brightness,
                'saturation': saturation,
                'contrast': contrast,
                'r_mean': r_mean,
                'g_mean': g_mean,
                'b_mean': b_mean,
                'is_warm_colors': is_warm,
                'is_cool_colors': is_cool,
                'is_high_res': int(width * height > 500000)
            }

        except Exception as e:
            logger.error(f"Error extracting image features: {e}")
            return {}

    def get_creative_features(self, creative_id: str) -> Dict:
        """
        Get features for a specific creative.

        Args:
            creative_id: Meta creative ID

        Returns:
            Dictionary of features
        """
        query = text("""
            SELECT
                c.creative_id,
                c.headline,
                c.body,
                c.cta_type,
                c.image_hash,
                c.video_id,
                img.s3_path,
                img.width as image_width,
                img.height as image_height
            FROM meta_ads_creatives c
            LEFT JOIN meta_ads_images img ON img.image_hash = c.image_hash
            WHERE c.creative_id = :creative_id
        """)

        result = self.db.execute(query, {'creative_id': creative_id})
        row = result.fetchone()

        if not row:
            return {}

        features = {
            'creative_id': row[0],
            'headline': row[1],
            'body': row[2],
            'cta_type': row[3],
            'image_hash': row[4],
            'video_id': row[5],
            's3_path': row[6],
            'image_width': row[7] or 0,
            'image_height': row[8] or 0
        }

        # Extract text features
        df = pd.DataFrame([features])
        df = self._extract_text_features(df)
        df = self._extract_basic_image_features(df)

        return df.iloc[0].to_dict()


class MetaCreativePerformanceModel:
    """
    ML Model for predicting creative performance (CTR and CPL).
    """

    FEATURE_COLUMNS = [
        # Text features
        'headline_length', 'headline_word_count', 'headline_has_question',
        'headline_has_number', 'headline_has_exclamation', 'headline_all_caps_words',
        'body_length', 'body_word_count', 'body_has_question', 'body_has_number',
        'body_sentence_count',
        'has_question', 'has_number', 'has_emoji',
        # Media type
        'has_video', 'has_image',
        # Image features
        'image_width', 'image_height', 'aspect_ratio',
        'is_square', 'is_landscape', 'is_portrait', 'is_high_res',
        # CTA type encoded
        'cta_type_encoded'
    ]

    def __init__(self, model_dir: str = "./models/meta_creative_prediction"):
        self.model_dir = model_dir
        os.makedirs(model_dir, exist_ok=True)

        self.ctr_model = None
        self.cpl_model = None
        self.label_encoders: Dict[str, LabelEncoder] = {}
        self.scaler = StandardScaler()
        self.feature_columns = None

    def _encode_categorical(self, df: pd.DataFrame, column: str, fit: bool = True) -> pd.Series:
        """Encode a categorical column."""
        encoded_col = f"{column}_encoded"

        if column not in df.columns:
            return pd.Series([0] * len(df), name=encoded_col)

        values = df[column].fillna('unknown').astype(str)

        if fit:
            if column not in self.label_encoders:
                self.label_encoders[column] = LabelEncoder()
            unique_values = list(values.unique())
            if 'unknown' not in unique_values:
                unique_values.append('unknown')
            self.label_encoders[column].fit(unique_values)

        if column in self.label_encoders:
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
    ) -> pd.DataFrame:
        """
        Prepare features for training/prediction.

        Args:
            df: Input dataframe
            fit_encoders: Whether to fit encoders (True for training)

        Returns:
            Feature dataframe
        """
        df = df.copy()

        # Encode CTA type
        df['cta_type_encoded'] = self._encode_categorical(df, 'cta_type', fit=fit_encoders)

        # Select available feature columns
        available_features = [col for col in self.FEATURE_COLUMNS if col in df.columns]
        self.feature_columns = available_features

        X = df[self.feature_columns].copy()
        X = X.fillna(0)

        return X

    def train(
        self,
        df: pd.DataFrame,
        test_size: float = 0.2,
        random_state: int = 42
    ) -> Dict:
        """
        Train CTR and CPL prediction models.

        Args:
            df: Training dataframe
            test_size: Test split ratio
            random_state: Random seed

        Returns:
            Dictionary with training metrics
        """
        logger.info("Starting creative performance model training...")

        X = self.prepare_features(df, fit_encoders=True)

        if len(X) < 10:
            logger.warning(f"Insufficient data for training: {len(X)} samples")
            return {
                'error': 'Insufficient data',
                'samples': len(X)
            }

        results = {}

        # Train CTR model
        if 'ctr' in df.columns:
            y_ctr = df['ctr']
            X_train, X_test, y_train, y_test = train_test_split(
                X, y_ctr, test_size=test_size, random_state=random_state
            )

            self.ctr_model = xgb.XGBRegressor(
                objective='reg:squarederror',
                max_depth=6,
                learning_rate=0.1,
                n_estimators=100,
                subsample=0.8,
                colsample_bytree=0.8,
                random_state=random_state,
                verbosity=0
            )

            self.ctr_model.fit(X_train, y_train)

            y_pred = self.ctr_model.predict(X_test)
            results['ctr'] = {
                'mae': float(mean_absolute_error(y_test, y_pred)),
                'r2': float(r2_score(y_test, y_pred))
            }
            logger.info(f"CTR Model MAE: {results['ctr']['mae']:.6f}")

        # Train CPL model (only on creatives with leads)
        if 'cpl' in df.columns:
            df_leads = df[df['leads'] > 0].copy()
            if len(df_leads) >= 10:
                X_leads = self.prepare_features(df_leads, fit_encoders=False)
                y_cpl = df_leads['cpl']

                X_train, X_test, y_train, y_test = train_test_split(
                    X_leads, y_cpl, test_size=test_size, random_state=random_state
                )

                self.cpl_model = xgb.XGBRegressor(
                    objective='reg:squarederror',
                    max_depth=6,
                    learning_rate=0.1,
                    n_estimators=100,
                    subsample=0.8,
                    colsample_bytree=0.8,
                    random_state=random_state,
                    verbosity=0
                )

                self.cpl_model.fit(X_train, y_train)

                y_pred = self.cpl_model.predict(X_test)
                results['cpl'] = {
                    'mae': float(mean_absolute_error(y_test, y_pred)),
                    'r2': float(r2_score(y_test, y_pred))
                }
                logger.info(f"CPL Model MAE: {results['cpl']['mae']:.2f}")
            else:
                results['cpl'] = {'error': 'Insufficient lead data'}

        # Feature importance
        if self.ctr_model:
            feature_importance = pd.DataFrame({
                'feature': self.feature_columns,
                'importance': self.ctr_model.feature_importances_
            }).sort_values('importance', ascending=False)
            results['feature_importance'] = feature_importance.to_dict('records')

        results['train_samples'] = len(X)
        results['features_used'] = len(self.feature_columns)

        logger.success("Creative performance model training complete!")

        return results

    def predict_performance(self, features: Dict) -> Dict:
        """
        Predict performance for a creative.

        Args:
            features: Dictionary of creative features

        Returns:
            Dictionary with predicted CTR and CPL
        """
        X = pd.DataFrame([features])
        X = self.prepare_features(X, fit_encoders=False)

        # Ensure feature columns match
        missing_cols = set(self.feature_columns) - set(X.columns)
        for col in missing_cols:
            X[col] = 0
        X = X[self.feature_columns]

        predictions = {}

        if self.ctr_model:
            predictions['predicted_ctr'] = float(max(self.ctr_model.predict(X)[0], 0))

        if self.cpl_model:
            predictions['predicted_cpl'] = float(max(self.cpl_model.predict(X)[0], 0))

        return predictions

    def score_creative(self, features: Dict, predictions: Dict) -> Dict:
        """
        Generate a creative score and recommendations.

        Args:
            features: Creative features
            predictions: Predicted performance

        Returns:
            Dictionary with score and recommendations
        """
        score = 50  # Base score
        recommendations = []

        # CTR contribution
        predicted_ctr = predictions.get('predicted_ctr', 0)
        if predicted_ctr > 2.0:
            score += 20
        elif predicted_ctr > 1.0:
            score += 10
        elif predicted_ctr < 0.5:
            score -= 10
            recommendations.append("CTR predicted to be low - consider revising copy or creative")

        # Headline analysis
        headline_length = features.get('headline_length', 0)
        if 25 <= headline_length <= 40:
            score += 5
        elif headline_length < 15:
            score -= 5
            recommendations.append("Headline too short - aim for 25-40 characters")
        elif headline_length > 65:
            score -= 5
            recommendations.append("Headline too long - may be truncated on mobile")

        # Question in headline
        if features.get('headline_has_question', 0):
            score += 5
            recommendations.append("Good: Question in headline can increase engagement")

        # Number in copy
        if features.get('has_number', 0):
            score += 3
            recommendations.append("Good: Numbers in copy tend to improve credibility")

        # Media type
        if features.get('has_video', 0):
            score += 10
            recommendations.append("Video creatives typically outperform static images")
        elif features.get('has_image', 0):
            score += 5

        # Image format
        if features.get('is_square', 0):
            score += 3
            recommendations.append("Good: Square format works well across placements")

        # High resolution
        if features.get('is_high_res', 0):
            score += 2

        score = max(0, min(100, score))

        return {
            'score': score,
            'rating': self._get_rating(score),
            'recommendations': recommendations
        }

    def _get_rating(self, score: int) -> str:
        """Get rating from score."""
        if score >= 80:
            return 'excellent'
        elif score >= 60:
            return 'good'
        elif score >= 40:
            return 'average'
        else:
            return 'needs_improvement'

    def save(self):
        """Save models to disk."""
        if self.ctr_model:
            joblib.dump(self.ctr_model, os.path.join(self.model_dir, 'ctr_model.pkl'))
        if self.cpl_model:
            joblib.dump(self.cpl_model, os.path.join(self.model_dir, 'cpl_model.pkl'))
        joblib.dump(self.label_encoders, os.path.join(self.model_dir, 'label_encoders.pkl'))
        joblib.dump(self.feature_columns, os.path.join(self.model_dir, 'feature_columns.pkl'))

        logger.success(f"Creative performance model saved to {self.model_dir}")

    def load(self):
        """Load models from disk."""
        ctr_path = os.path.join(self.model_dir, 'ctr_model.pkl')
        cpl_path = os.path.join(self.model_dir, 'cpl_model.pkl')
        encoders_path = os.path.join(self.model_dir, 'label_encoders.pkl')
        features_path = os.path.join(self.model_dir, 'feature_columns.pkl')

        if os.path.exists(ctr_path):
            self.ctr_model = joblib.load(ctr_path)
        if os.path.exists(cpl_path):
            self.cpl_model = joblib.load(cpl_path)
        if os.path.exists(encoders_path):
            self.label_encoders = joblib.load(encoders_path)
        if os.path.exists(features_path):
            self.feature_columns = joblib.load(features_path)

        logger.success(f"Creative performance model loaded from {self.model_dir}")


class MetaCreativeAnalyzer:
    """
    High-level analyzer for creative performance.
    """

    def __init__(self, db: Session, model: MetaCreativePerformanceModel):
        self.db = db
        self.model = model
        self.feature_engineer = MetaCreativeFeatureEngineer(db)

    def analyze_creative(self, creative_id: str) -> Dict:
        """
        Analyze a specific creative's predicted performance.

        Args:
            creative_id: Meta creative ID

        Returns:
            Dictionary with analysis results
        """
        logger.info(f"Analyzing creative: {creative_id}")

        features = self.feature_engineer.get_creative_features(creative_id)

        if not features:
            return {
                'status': 'not_found',
                'message': f'Creative {creative_id} not found'
            }

        predictions = self.model.predict_performance(features)
        scoring = self.model.score_creative(features, predictions)

        return {
            'status': 'success',
            'creative_id': creative_id,
            'features': {
                'headline': features.get('headline'),
                'headline_length': int(features.get('headline_length', 0)),
                'body_length': int(features.get('body_length', 0)),
                'has_video': bool(features.get('has_video')),
                'has_image': bool(features.get('has_image')),
                'cta_type': features.get('cta_type')
            },
            'predictions': predictions,
            'scoring': scoring
        }

    def compare_creatives(self, creative_ids: List[str]) -> Dict:
        """
        Compare multiple creatives.

        Args:
            creative_ids: List of creative IDs to compare

        Returns:
            Dictionary with comparison results
        """
        logger.info(f"Comparing {len(creative_ids)} creatives")

        results = []
        for cid in creative_ids:
            analysis = self.analyze_creative(cid)
            if analysis['status'] == 'success':
                results.append({
                    'creative_id': cid,
                    'headline': analysis['features']['headline'],
                    'predicted_ctr': analysis['predictions'].get('predicted_ctr'),
                    'score': analysis['scoring']['score'],
                    'rating': analysis['scoring']['rating']
                })

        # Sort by score
        results = sorted(results, key=lambda x: x['score'], reverse=True)

        return {
            'status': 'success',
            'creatives': results,
            'best_creative': results[0] if results else None,
            'recommendation': f"Launch {results[0]['creative_id']} first (score: {results[0]['score']})" if results else None
        }

    def analyze_account_creatives(
        self,
        account_id: str,
        lookback_days: int = 30
    ) -> Dict:
        """
        Analyze all creatives for an account.

        Args:
            account_id: Meta Ads account ID
            lookback_days: Days to look back

        Returns:
            Dictionary with analysis results
        """
        logger.info(f"Analyzing creatives for account: {account_id}")

        end_date = datetime.now()
        start_date = end_date - timedelta(days=lookback_days)

        df = self.feature_engineer.create_training_dataset(
            start_date=start_date,
            end_date=end_date,
            min_impressions=100,
            account_ids=[account_id]
        )

        if df.empty:
            return {
                'status': 'no_data',
                'message': f'No creatives found for account {account_id}'
            }

        # Analyze each creative
        results = []
        for _, row in df.iterrows():
            features = row.to_dict()
            predictions = self.model.predict_performance(features)
            scoring = self.model.score_creative(features, predictions)

            results.append({
                'creative_id': str(row['creative_id']),
                'headline': row.get('headline', '')[:50] + '...' if len(str(row.get('headline', ''))) > 50 else row.get('headline'),
                'actual_ctr': round(row.get('ctr', 0), 4),
                'predicted_ctr': round(predictions.get('predicted_ctr', 0), 4),
                'actual_cpl': round(row.get('cpl', 0), 2) if row.get('cpl', 0) > 0 else None,
                'impressions': int(row.get('impressions', 0)),
                'clicks': int(row.get('clicks', 0)),
                'leads': int(row.get('leads', 0)),
                'score': scoring['score'],
                'rating': scoring['rating']
            })

        # Sort by score
        results = sorted(results, key=lambda x: x['score'], reverse=True)

        # Summary stats
        total_impressions = df['impressions'].sum()
        total_clicks = df['clicks'].sum()
        total_leads = df['leads'].sum()
        avg_ctr = (total_clicks / total_impressions * 100) if total_impressions > 0 else 0

        return {
            'status': 'success',
            'account_id': account_id,
            'period': f'Last {lookback_days} days',
            'summary': {
                'total_creatives': len(results),
                'total_impressions': int(total_impressions),
                'total_clicks': int(total_clicks),
                'total_leads': int(total_leads),
                'avg_ctr': round(avg_ctr, 4),
                'top_rated_count': len([r for r in results if r['rating'] in ['excellent', 'good']])
            },
            'creatives': results[:20],  # Top 20
            'top_recommendations': [
                {
                    'creative_id': results[i]['creative_id'],
                    'reason': f"Score: {results[i]['score']}/100, CTR: {results[i]['actual_ctr']:.4f}%"
                }
                for i in range(min(3, len(results)))
            ]
        }
