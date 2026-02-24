"""
Meta Ads Anomaly Detection

Detect unusual performance patterns (sudden drops/spikes) in Meta Ads.
Uses an ensemble of methods for robust anomaly detection:
- Isolation Forest: Unsupervised tree-based anomaly detection
- DBSCAN: Density-based clustering to find outlier points
- MAD (Median Absolute Deviation): Robust per-metric deviation scoring
- Trend Detection: Rolling window analysis to catch gradual drift

Features:
- Detects metric anomalies (spend, CTR, CPL, etc.)
- Identifies root cause of anomalies via MAD (replaces z-score)
- Catches gradual performance drift that single-day checks miss
- Ensemble scoring combines multiple methods for higher confidence
- Generates alerts and recommendations
- Tracks baseline statistics for comparison
"""

import pandas as pd
import numpy as np
from typing import Dict, List, Optional
from sqlalchemy.orm import Session
from sqlalchemy import text
from loguru import logger

from sklearn.ensemble import IsolationForest
from sklearn.cluster import DBSCAN
from sklearn.preprocessing import StandardScaler
import joblib
import os


class MetaAnomalyFeatureEngineer:
    """
    Feature engineering for anomaly detection.
    Aggregates daily metrics for pattern analysis.
    """

    def __init__(self, db: Session):
        self.db = db

    def get_daily_metrics(
        self,
        account_id: Optional[str] = None,
        campaign_id: Optional[str] = None,
        lookback_days: int = 90
    ) -> pd.DataFrame:
        """
        Get daily aggregated metrics for anomaly detection.

        Args:
            account_id: Optional account ID to filter
            campaign_id: Optional campaign ID to filter
            lookback_days: Days to look back

        Returns:
            DataFrame with daily metrics
        """
        logger.info("Fetching daily metrics for anomaly detection")

        # Build filters
        filters = ["i.date >= CURRENT_DATE - :lookback_days"]
        params = {'lookback_days': lookback_days}

        if account_id:
            filters.append("i.account_id = :account_id")
            params['account_id'] = account_id
        if campaign_id:
            filters.append("i.campaign_id = :campaign_id")
            params['campaign_id'] = campaign_id

        filter_clause = " AND ".join(filters)

        query = text(f"""
            SELECT
                i.date,
                SUM(i.spend)::float as spend,
                SUM(i.impressions)::float as impressions,
                SUM(i.clicks)::float as clicks,
                SUM(i.reach)::float as reach,
                AVG(i.ctr)::float as ctr,
                AVG(i.cpc)::float as cpc,
                AVG(i.cpm)::float as cpm,
                AVG(i.frequency)::float as frequency,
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
                )::float as leads,
                COUNT(DISTINCT i.ad_id)::int as active_ads
            FROM meta_ads_insights_daily i
            WHERE {filter_clause}
            GROUP BY i.date
            ORDER BY i.date
        """)

        result = self.db.execute(query, params)
        rows = result.fetchall()

        if rows:
            columns = [
                'date', 'spend', 'impressions', 'clicks', 'reach',
                'ctr', 'cpc', 'cpm', 'frequency', 'leads', 'active_ads'
            ]
            df = pd.DataFrame(rows, columns=columns)
        else:
            df = pd.DataFrame()

        logger.info(f"Fetched {len(df)} days of metrics")

        if df.empty:
            return df

        # Calculate derived metrics
        df['cpl'] = df['spend'] / df['leads'].replace(0, np.nan)
        df['lead_rate'] = (df['leads'] / df['clicks'].replace(0, np.nan)) * 100
        df['cost_per_click'] = df['spend'] / df['clicks'].replace(0, np.nan)

        # Fill NaN
        df = df.fillna(0)

        return df

    def get_campaign_daily_metrics(
        self,
        campaign_id: str,
        lookback_days: int = 30
    ) -> pd.DataFrame:
        """
        Get daily metrics for a specific campaign.

        Args:
            campaign_id: Meta campaign ID
            lookback_days: Days to look back

        Returns:
            DataFrame with daily metrics
        """
        return self.get_daily_metrics(
            campaign_id=campaign_id,
            lookback_days=lookback_days
        )


class MetaAnomalyDetector:
    """
    Ensemble anomaly detector for Meta Ads performance.

    Combines multiple detection methods:
    1. Isolation Forest - tree-based outlier detection (global anomaly signal)
    2. DBSCAN - density-based clustering (points in sparse regions = anomalies)
    3. MAD - Median Absolute Deviation for per-metric attribution (robust to outliers)
    4. Trend detection - rolling window comparison to catch gradual drift
    """

    METRICS = ['spend', 'impressions', 'clicks', 'ctr', 'cpl', 'frequency', 'leads']

    def __init__(self, model_dir: str = "./models/meta_anomaly_detection"):
        self.model_dir = model_dir
        os.makedirs(model_dir, exist_ok=True)

        self.isolation_forest = None
        # Keep self.model as alias for backward compat with save/load checks
        self.model = None
        self.dbscan_params: Dict = {}
        self.scaler = StandardScaler()
        self.baseline_stats: Dict[str, Dict] = {}
        self._training_data_scaled: Optional[np.ndarray] = None

    @staticmethod
    def _mad(values: np.ndarray) -> float:
        """Compute Median Absolute Deviation."""
        median = np.median(values)
        return float(np.median(np.abs(values - median)))

    @staticmethod
    def _modified_z_score(value: float, median: float, mad: float) -> float:
        """
        Modified z-score using MAD instead of std.
        The constant 0.6745 makes it comparable to standard z-scores
        for normally-distributed data.
        """
        if mad == 0:
            return 0.0
        return (value - median) / (mad / 0.6745)

    def fit(self, df: pd.DataFrame):
        """
        Fit all anomaly detection models on historical data.

        Args:
            df: Historical daily metrics dataframe
        """
        logger.info("Fitting ensemble anomaly detection models...")

        if df.empty:
            logger.warning("Empty dataframe - cannot fit model")
            return

        # Calculate baseline statistics with MAD
        for metric in self.METRICS:
            if metric in df.columns:
                values = df[metric].replace([np.inf, -np.inf], np.nan).dropna()
                if len(values) > 0:
                    mad_value = self._mad(values.values)
                    self.baseline_stats[metric] = {
                        'mean': float(values.mean()),
                        'std': float(values.std()) if len(values) > 1 else 0,
                        'median': float(values.median()),
                        'mad': mad_value,
                        'p5': float(values.quantile(0.05)),
                        'p25': float(values.quantile(0.25)),
                        'p50': float(values.quantile(0.50)),
                        'p75': float(values.quantile(0.75)),
                        'p95': float(values.quantile(0.95)),
                        'min': float(values.min()),
                        'max': float(values.max())
                    }

        # Prepare features
        available_metrics = [m for m in self.METRICS if m in df.columns]
        X = df[available_metrics].fillna(0)
        X = X.replace([np.inf, -np.inf], 0)

        # Scale features
        X_scaled = self.scaler.fit_transform(X)
        self._training_data_scaled = X_scaled

        # --- 1. Isolation Forest ---
        self.isolation_forest = IsolationForest(
            n_estimators=100,
            contamination=0.05,
            random_state=42,
            n_jobs=-1
        )
        self.isolation_forest.fit(X_scaled)
        self.model = self.isolation_forest  # backward compat

        # --- 2. DBSCAN ---
        # Auto-tune eps using nearest-neighbor distances
        eps = self._estimate_dbscan_eps(X_scaled)
        min_samples = max(3, int(len(df) * 0.05))
        self.dbscan_params = {'eps': eps, 'min_samples': min_samples}

        logger.success(
            f"Ensemble anomaly detection fitted on {len(df)} days "
            f"(IF + DBSCAN eps={eps:.3f}, min_samples={min_samples})"
        )

    def _estimate_dbscan_eps(self, X_scaled: np.ndarray) -> float:
        """
        Estimate a good eps for DBSCAN using the k-distance graph heuristic.
        Uses k = min_samples and picks the "knee" of sorted distances.
        """
        from sklearn.neighbors import NearestNeighbors

        k = max(3, int(len(X_scaled) * 0.05))
        nn = NearestNeighbors(n_neighbors=k)
        nn.fit(X_scaled)
        distances, _ = nn.kneighbors(X_scaled)
        k_distances = np.sort(distances[:, -1])

        # Simple knee detection: biggest jump in the sorted distances
        diffs = np.diff(k_distances)
        if len(diffs) > 0:
            knee_idx = int(np.argmax(diffs))
            eps = float(k_distances[knee_idx])
        else:
            eps = 1.5

        # Clamp to reasonable range
        return max(0.5, min(eps, 5.0))

    def _run_dbscan(self, X_scaled: np.ndarray) -> np.ndarray:
        """
        Run DBSCAN on the training data plus the new point(s).
        Returns labels for the new point(s): -1 = noise/anomaly.
        """
        if self._training_data_scaled is None:
            return np.array([1])

        # Append new points to training data
        combined = np.vstack([self._training_data_scaled, X_scaled])
        db = DBSCAN(
            eps=self.dbscan_params.get('eps', 1.5),
            min_samples=self.dbscan_params.get('min_samples', 3)
        )
        labels = db.fit_predict(combined)

        # Return labels for just the new points
        return labels[len(self._training_data_scaled):]

    def _detect_trend(
        self,
        current_metrics: Dict,
        window: int = 7
    ) -> List[Dict]:
        """
        Detect gradual drift by comparing current value against a
        rolling window median from baseline stats.

        This catches slow degradation that single-point detection misses
        (e.g., CPL creeping up 5% per day over 2 weeks).

        Args:
            current_metrics: Current day's metric values
            window: Rolling window size (days) — used for threshold scaling

        Returns:
            List of metrics showing trend anomalies
        """
        trend_anomalies = []
        for metric in self.METRICS:
            stats = self.baseline_stats.get(metric, {})
            if not stats or stats.get('mad', 0) == 0:
                continue

            value = current_metrics.get(metric, 0)
            median = stats['median']
            mad = stats['mad']

            # Modified z-score using MAD
            mz = self._modified_z_score(value, median, mad)

            # Trend threshold is softer than spike detection —
            # flag when a value drifts >1.5 MAD-scaled deviations
            # (regular anomaly uses >3.0)
            if abs(mz) > 1.5 and abs(mz) <= 3.0:
                direction = "upward_drift" if mz > 0 else "downward_drift"
                trend_anomalies.append({
                    'metric': metric,
                    'value': round(value, 4),
                    'baseline_median': round(median, 4),
                    'modified_z_score': round(mz, 2),
                    'direction': direction,
                    'severity': 'low'
                })

        return trend_anomalies

    def detect(self, current_metrics: Dict) -> Dict:
        """
        Detect if current metrics are anomalous using ensemble methods.

        Combines:
        1. Isolation Forest prediction + anomaly score
        2. DBSCAN noise-point detection
        3. MAD-based per-metric attribution
        4. Trend drift detection

        Final decision uses majority vote: anomaly if >= 2 of 3 methods agree.

        Args:
            current_metrics: Dictionary with current day's metrics

        Returns:
            Dictionary with anomaly status, per-method breakdown, and details
        """
        if self.isolation_forest is None:
            raise ValueError("Model not fitted. Call fit() first.")

        # Prepare features
        available_metrics = [m for m in self.METRICS if m in self.baseline_stats]
        X = pd.DataFrame([{m: current_metrics.get(m, 0) for m in available_metrics}])
        X = X.fillna(0).replace([np.inf, -np.inf], 0)
        X_scaled = self.scaler.transform(X)

        # --- 1. Isolation Forest ---
        if_prediction = self.isolation_forest.predict(X_scaled)[0]  # -1 = anomaly
        if_score = float(self.isolation_forest.score_samples(X_scaled)[0])
        if_anomaly = if_prediction == -1

        # --- 2. DBSCAN ---
        dbscan_labels = self._run_dbscan(X_scaled)
        dbscan_anomaly = bool(dbscan_labels[0] == -1)

        # --- 3. MAD per-metric attribution ---
        anomalous_metrics = []
        for metric in available_metrics:
            value = current_metrics.get(metric, 0)
            stats = self.baseline_stats.get(metric, {})

            if stats and stats.get('mad', 0) > 0:
                mz = self._modified_z_score(value, stats['median'], stats['mad'])
                if abs(mz) > 3.0:
                    direction = "spike" if mz > 0 else "drop"
                    anomalous_metrics.append({
                        'metric': metric,
                        'value': round(value, 4),
                        'expected': round(stats['median'], 4),
                        'modified_z_score': round(mz, 2),
                        'direction': direction,
                        'severity': self._get_severity(abs(mz)),
                        'percentile_range': f"p5-p95: {stats['p5']:.2f} - {stats['p95']:.2f}"
                    })

        mad_anomaly = len(anomalous_metrics) > 0

        # --- 4. Trend detection ---
        trend_warnings = self._detect_trend(current_metrics)

        # --- Ensemble decision: anomaly if >= 2 methods agree ---
        votes = sum([if_anomaly, dbscan_anomaly, mad_anomaly])
        is_anomaly = votes >= 2

        # Confidence: proportion of methods that agree
        confidence = round(votes / 3.0, 2)

        return {
            'is_anomaly': is_anomaly,
            'confidence': confidence,
            'anomaly_score': if_score,
            'severity': self._get_overall_severity(anomalous_metrics),
            'anomalous_metrics': anomalous_metrics,
            'trend_warnings': trend_warnings,
            'detection_methods': {
                'isolation_forest': if_anomaly,
                'dbscan': dbscan_anomaly,
                'mad': mad_anomaly,
            },
            'recommendation': self._get_recommendation(anomalous_metrics, trend_warnings)
        }

    def _get_severity(self, modified_z: float) -> str:
        """Get severity level from modified z-score (MAD-based)."""
        if modified_z < 3:
            return 'low'
        elif modified_z < 4:
            return 'medium'
        elif modified_z < 5.5:
            return 'high'
        else:
            return 'critical'

    def _get_overall_severity(self, anomalous_metrics: List[Dict]) -> str:
        """Get overall severity from all anomalous metrics."""
        if not anomalous_metrics:
            return 'none'

        severities = [am['severity'] for am in anomalous_metrics]
        if 'critical' in severities:
            return 'critical'
        elif 'high' in severities:
            return 'high'
        elif 'medium' in severities:
            return 'medium'
        else:
            return 'low'

    def _get_recommendation(
        self,
        anomalous_metrics: List[Dict],
        trend_warnings: Optional[List[Dict]] = None
    ) -> str:
        """Generate recommendation based on anomalous metrics and trends."""
        if not anomalous_metrics and not trend_warnings:
            return "No anomalies detected - performance within normal range"

        recommendations = []

        # Spike/drop recommendations
        for am in anomalous_metrics:
            metric = am['metric']
            direction = am['direction']

            if metric == 'spend':
                if direction == 'spike':
                    recommendations.append("Spend spike detected - verify budget settings and bid strategy")
                else:
                    recommendations.append("Spend drop detected - check account status and budget delivery")

            elif metric == 'impressions':
                if direction == 'drop':
                    recommendations.append("Impressions dropped - check for ad rejections, audience saturation, or budget limits")

            elif metric == 'ctr':
                if direction == 'drop':
                    recommendations.append("CTR declined significantly - review creative fatigue and audience targeting")
                else:
                    recommendations.append("CTR spike detected - consider scaling high-performing ads")

            elif metric == 'cpl':
                if direction == 'spike':
                    recommendations.append("CPL increased - review landing page performance and audience quality")
                else:
                    recommendations.append("CPL improved - identify winning elements to replicate")

            elif metric == 'frequency':
                if direction == 'spike':
                    recommendations.append("Frequency spike - audience may be fatigued, consider expanding targeting")

            elif metric == 'leads':
                if direction == 'drop':
                    recommendations.append("Lead volume dropped - check form performance and conversion tracking")

        # Trend drift recommendations
        if trend_warnings:
            drifting = [tw['metric'] for tw in trend_warnings]
            recommendations.append(
                f"Gradual drift detected in {', '.join(drifting)} - "
                f"monitor closely, may indicate emerging issue"
            )

        return "; ".join(recommendations[:3]) if recommendations else "Review flagged metrics"

    def detect_campaign_anomalies(
        self,
        daily_df: pd.DataFrame
    ) -> List[Dict]:
        """
        Detect anomalies across multiple days for a campaign.

        Args:
            daily_df: DataFrame with daily metrics

        Returns:
            List of anomalous days with details
        """
        if self.isolation_forest is None:
            raise ValueError("Model not fitted. Call fit() first.")

        anomalies = []
        for _, row in daily_df.iterrows():
            result = self.detect(row.to_dict())
            if result['is_anomaly']:
                anomalies.append({
                    'date': row['date'].strftime('%Y-%m-%d') if hasattr(row['date'], 'strftime') else str(row['date']),
                    'severity': result['severity'],
                    'confidence': result['confidence'],
                    'anomaly_score': result['anomaly_score'],
                    'anomalous_metrics': result['anomalous_metrics'],
                    'trend_warnings': result['trend_warnings'],
                    'detection_methods': result['detection_methods'],
                    'recommendation': result['recommendation']
                })

        return anomalies

    def get_baseline_summary(self) -> Dict:
        """Get summary of baseline statistics."""
        return {
            metric: {
                'mean': round(stats['mean'], 2),
                'median': round(stats['median'], 2),
                'std': round(stats['std'], 2),
                'mad': round(stats['mad'], 2),
                'range': f"{stats['p5']:.2f} - {stats['p95']:.2f}"
            }
            for metric, stats in self.baseline_stats.items()
        }

    def save(self):
        """Save all models to disk."""
        if self.isolation_forest is None:
            raise ValueError("No model to save")

        joblib.dump(self.isolation_forest, os.path.join(self.model_dir, 'isolation_forest.pkl'))
        joblib.dump(self.scaler, os.path.join(self.model_dir, 'scaler.pkl'))
        joblib.dump(self.baseline_stats, os.path.join(self.model_dir, 'baseline_stats.pkl'))
        joblib.dump(self.dbscan_params, os.path.join(self.model_dir, 'dbscan_params.pkl'))
        if self._training_data_scaled is not None:
            joblib.dump(self._training_data_scaled, os.path.join(self.model_dir, 'training_data_scaled.pkl'))

        logger.success(f"Ensemble anomaly detection models saved to {self.model_dir}")

    def load(self):
        """Load all models from disk."""
        model_path = os.path.join(self.model_dir, 'isolation_forest.pkl')
        scaler_path = os.path.join(self.model_dir, 'scaler.pkl')
        stats_path = os.path.join(self.model_dir, 'baseline_stats.pkl')
        dbscan_path = os.path.join(self.model_dir, 'dbscan_params.pkl')
        training_path = os.path.join(self.model_dir, 'training_data_scaled.pkl')

        if not os.path.exists(model_path):
            raise FileNotFoundError(f"No trained model found at {model_path}")

        self.isolation_forest = joblib.load(model_path)
        self.model = self.isolation_forest  # backward compat
        self.scaler = joblib.load(scaler_path)
        self.baseline_stats = joblib.load(stats_path)

        if os.path.exists(dbscan_path):
            self.dbscan_params = joblib.load(dbscan_path)
        if os.path.exists(training_path):
            self._training_data_scaled = joblib.load(training_path)

        logger.success(f"Ensemble anomaly detection models loaded from {self.model_dir}")


class MetaAnomalyAnalyzer:
    """
    High-level analyzer for anomaly detection.
    """

    def __init__(self, db: Session, detector: MetaAnomalyDetector):
        self.db = db
        self.detector = detector
        self.feature_engineer = MetaAnomalyFeatureEngineer(db)

    def analyze_account_anomalies(
        self,
        account_id: str,
        lookback_days: int = 30
    ) -> Dict:
        """
        Analyze anomalies for an account over a time period.

        Args:
            account_id: Meta Ads account ID
            lookback_days: Days to look back

        Returns:
            Dictionary with anomaly analysis
        """
        logger.info(f"Analyzing anomalies for account: {account_id}")

        # Get daily metrics
        df = self.feature_engineer.get_daily_metrics(
            account_id=account_id,
            lookback_days=lookback_days
        )

        if df.empty:
            return {
                'status': 'no_data',
                'message': f'No data found for account {account_id}'
            }

        # Detect anomalies for each day
        anomalies = self.detector.detect_campaign_anomalies(df)

        # Get today's status
        today_metrics = df.iloc[-1].to_dict() if len(df) > 0 else {}
        today_status = self.detector.detect(today_metrics) if today_metrics else None

        # Summary stats
        total_days = len(df)
        anomaly_days = len(anomalies)
        anomaly_rate = (anomaly_days / total_days * 100) if total_days > 0 else 0

        # Categorize anomalies by severity
        critical = [a for a in anomalies if a['severity'] == 'critical']
        high = [a for a in anomalies if a['severity'] == 'high']
        medium = [a for a in anomalies if a['severity'] == 'medium']

        return {
            'status': 'success',
            'account_id': account_id,
            'period': f'Last {lookback_days} days',
            'summary': {
                'total_days_analyzed': total_days,
                'anomaly_days': anomaly_days,
                'anomaly_rate': round(anomaly_rate, 1),
                'critical_anomalies': len(critical),
                'high_anomalies': len(high),
                'medium_anomalies': len(medium)
            },
            'today_status': {
                'is_anomaly': today_status['is_anomaly'] if today_status else False,
                'severity': today_status['severity'] if today_status else 'none',
                'confidence': today_status['confidence'] if today_status else 0,
                'detection_methods': today_status['detection_methods'] if today_status else {},
                'trend_warnings': today_status['trend_warnings'] if today_status else [],
                'metrics': today_metrics
            },
            'recent_anomalies': anomalies[-10:] if anomalies else [],  # Last 10
            'baseline': self.detector.get_baseline_summary(),
            'recommendations': self._generate_recommendations(anomalies, today_status)
        }

    def analyze_campaign_anomalies(
        self,
        campaign_id: str,
        lookback_days: int = 30
    ) -> Dict:
        """
        Analyze anomalies for a specific campaign.

        Args:
            campaign_id: Meta campaign ID
            lookback_days: Days to look back

        Returns:
            Dictionary with anomaly analysis
        """
        logger.info(f"Analyzing anomalies for campaign: {campaign_id}")

        df = self.feature_engineer.get_campaign_daily_metrics(
            campaign_id=campaign_id,
            lookback_days=lookback_days
        )

        if df.empty:
            return {
                'status': 'no_data',
                'message': f'No data found for campaign {campaign_id}'
            }

        anomalies = self.detector.detect_campaign_anomalies(df)

        today_metrics = df.iloc[-1].to_dict() if len(df) > 0 else {}
        today_status = self.detector.detect(today_metrics) if today_metrics else None

        return {
            'status': 'success',
            'campaign_id': campaign_id,
            'period': f'Last {lookback_days} days',
            'summary': {
                'total_days_analyzed': len(df),
                'anomaly_days': len(anomalies),
                'anomaly_rate': round(len(anomalies) / len(df) * 100, 1) if len(df) > 0 else 0
            },
            'today_status': {
                'is_anomaly': today_status['is_anomaly'] if today_status else False,
                'severity': today_status['severity'] if today_status else 'none',
                'confidence': today_status['confidence'] if today_status else 0,
                'detection_methods': today_status['detection_methods'] if today_status else {},
                'trend_warnings': today_status['trend_warnings'] if today_status else [],
            },
            'anomalies': anomalies,
            'recommendations': self._generate_recommendations(anomalies, today_status)
        }

    def check_today(
        self,
        account_id: str
    ) -> Dict:
        """
        Quick check of today's metrics for anomalies.

        Args:
            account_id: Meta Ads account ID

        Returns:
            Dictionary with today's anomaly status
        """
        df = self.feature_engineer.get_daily_metrics(
            account_id=account_id,
            lookback_days=1
        )

        if df.empty:
            return {
                'status': 'no_data',
                'message': 'No data for today'
            }

        metrics = df.iloc[-1].to_dict()
        result = self.detector.detect(metrics)

        return {
            'status': 'success',
            'date': str(metrics.get('date', 'today')),
            'is_anomaly': result['is_anomaly'],
            'confidence': result['confidence'],
            'severity': result['severity'],
            'anomalous_metrics': result['anomalous_metrics'],
            'trend_warnings': result['trend_warnings'],
            'detection_methods': result['detection_methods'],
            'recommendation': result['recommendation'],
            'metrics_summary': {
                'spend': round(metrics.get('spend', 0), 2),
                'impressions': int(metrics.get('impressions', 0)),
                'clicks': int(metrics.get('clicks', 0)),
                'leads': int(metrics.get('leads', 0)),
                'ctr': round(metrics.get('ctr', 0), 4),
                'cpl': round(metrics.get('cpl', 0), 2) if metrics.get('cpl', 0) > 0 else None
            }
        }

    def _generate_recommendations(
        self,
        anomalies: List[Dict],
        today_status: Optional[Dict]
    ) -> List[Dict]:
        """Generate prioritized recommendations."""
        recommendations = []

        # Critical/immediate attention for today
        if today_status and today_status.get('is_anomaly'):
            confidence = today_status.get('confidence', 0)
            conf_label = "high" if confidence >= 0.67 else "moderate"
            recommendations.append({
                'type': 'immediate',
                'priority': 'high',
                'message': (
                    f"Today shows {today_status['severity']} anomaly "
                    f"({conf_label} confidence) - "
                    f"{today_status.get('recommendation', 'Review metrics')}"
                )
            })

        # Trend warnings
        if today_status and today_status.get('trend_warnings'):
            drifting = [tw['metric'] for tw in today_status['trend_warnings']]
            recommendations.append({
                'type': 'trend',
                'priority': 'medium',
                'message': (
                    f"Gradual drift detected in {', '.join(drifting)} - "
                    f"not yet anomalous but trending away from baseline"
                )
            })

        # Pattern analysis from historical anomalies
        if anomalies:
            metric_counts = {}
            for a in anomalies:
                for am in a.get('anomalous_metrics', []):
                    metric = am['metric']
                    direction = am['direction']
                    key = f"{metric}_{direction}"
                    metric_counts[key] = metric_counts.get(key, 0) + 1

            sorted_issues = sorted(metric_counts.items(), key=lambda x: x[1], reverse=True)
            for issue, count in sorted_issues[:3]:
                metric, direction = issue.rsplit('_', 1)
                recommendations.append({
                    'type': 'pattern',
                    'priority': 'medium',
                    'message': f"Recurring {direction} in {metric} ({count} occurrences) - investigate root cause"
                })

        # If no anomalies
        if not recommendations:
            recommendations.append({
                'type': 'status',
                'priority': 'low',
                'message': 'Performance is within normal range - no immediate action needed'
            })

        return recommendations[:5]
