"""
Meta Ads Anomaly Detection

Detect unusual performance patterns (sudden drops/spikes) in Meta Ads.
Uses Isolation Forest for unsupervised anomaly detection.

Features:
- Detects metric anomalies (spend, CTR, CPL, etc.)
- Identifies root cause of anomalies
- Generates alerts and recommendations
- Tracks baseline statistics for comparison
"""

import pandas as pd
import numpy as np
from datetime import datetime, timedelta
from typing import Dict, List, Optional, Tuple
from sqlalchemy.orm import Session
from sqlalchemy import text
from loguru import logger

from sklearn.ensemble import IsolationForest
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
    ML Model for detecting anomalies in Meta Ads performance.
    Uses Isolation Forest for unsupervised anomaly detection.
    """

    METRICS = ['spend', 'impressions', 'clicks', 'ctr', 'cpl', 'frequency', 'leads']

    def __init__(self, model_dir: str = "./models/meta_anomaly_detection"):
        self.model_dir = model_dir
        os.makedirs(model_dir, exist_ok=True)

        self.model = None
        self.scaler = StandardScaler()
        self.baseline_stats: Dict[str, Dict] = {}

    def fit(self, df: pd.DataFrame):
        """
        Fit anomaly detector on historical data.

        Args:
            df: Historical daily metrics dataframe
        """
        logger.info("Fitting anomaly detection model...")

        if df.empty:
            logger.warning("Empty dataframe - cannot fit model")
            return

        # Calculate baseline statistics
        for metric in self.METRICS:
            if metric in df.columns:
                values = df[metric].replace([np.inf, -np.inf], np.nan).dropna()
                if len(values) > 0:
                    self.baseline_stats[metric] = {
                        'mean': float(values.mean()),
                        'std': float(values.std()) if len(values) > 1 else 0,
                        'p5': float(values.quantile(0.05)),
                        'p25': float(values.quantile(0.25)),
                        'p50': float(values.quantile(0.50)),
                        'p75': float(values.quantile(0.75)),
                        'p95': float(values.quantile(0.95)),
                        'min': float(values.min()),
                        'max': float(values.max())
                    }

        # Prepare features for Isolation Forest
        available_metrics = [m for m in self.METRICS if m in df.columns]
        X = df[available_metrics].fillna(0)
        X = X.replace([np.inf, -np.inf], 0)

        # Scale features
        X_scaled = self.scaler.fit_transform(X)

        # Fit Isolation Forest
        self.model = IsolationForest(
            n_estimators=100,
            contamination=0.05,  # Expect ~5% anomalies
            random_state=42,
            n_jobs=-1
        )
        self.model.fit(X_scaled)

        logger.success(f"Anomaly detection model fitted on {len(df)} days of data")

    def detect(self, current_metrics: Dict) -> Dict:
        """
        Detect if current metrics are anomalous.

        Args:
            current_metrics: Dictionary with current day's metrics

        Returns:
            Dictionary with anomaly status and details
        """
        if self.model is None:
            raise ValueError("Model not fitted. Call fit() first.")

        # Prepare features
        available_metrics = [m for m in self.METRICS if m in self.baseline_stats]
        X = pd.DataFrame([{m: current_metrics.get(m, 0) for m in available_metrics}])
        X = X.fillna(0).replace([np.inf, -np.inf], 0)

        # Scale
        X_scaled = self.scaler.transform(X)

        # Predict (-1 = anomaly, 1 = normal)
        prediction = self.model.predict(X_scaled)[0]
        anomaly_score = self.model.score_samples(X_scaled)[0]

        # Identify which metrics are anomalous
        anomalous_metrics = []
        for metric in available_metrics:
            value = current_metrics.get(metric, 0)
            stats = self.baseline_stats.get(metric, {})

            if stats and stats.get('std', 0) > 0:
                z_score = (value - stats['mean']) / stats['std']
                if abs(z_score) > 2:
                    direction = "spike" if z_score > 0 else "drop"
                    anomalous_metrics.append({
                        'metric': metric,
                        'value': round(value, 4),
                        'expected': round(stats['mean'], 4),
                        'z_score': round(z_score, 2),
                        'direction': direction,
                        'severity': self._get_severity(abs(z_score)),
                        'percentile_range': f"p5-p95: {stats['p5']:.2f} - {stats['p95']:.2f}"
                    })

        return {
            'is_anomaly': prediction == -1,
            'anomaly_score': float(anomaly_score),
            'severity': self._get_overall_severity(anomalous_metrics),
            'anomalous_metrics': anomalous_metrics,
            'recommendation': self._get_recommendation(anomalous_metrics)
        }

    def _get_severity(self, z_score: float) -> str:
        """Get severity level from z-score."""
        if z_score < 2:
            return 'low'
        elif z_score < 3:
            return 'medium'
        elif z_score < 4:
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

    def _get_recommendation(self, anomalous_metrics: List[Dict]) -> str:
        """Generate recommendation based on anomalous metrics."""
        if not anomalous_metrics:
            return "No anomalies detected - performance within normal range"

        recommendations = []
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
        if self.model is None:
            raise ValueError("Model not fitted. Call fit() first.")

        anomalies = []
        for _, row in daily_df.iterrows():
            result = self.detect(row.to_dict())
            if result['is_anomaly']:
                anomalies.append({
                    'date': row['date'].strftime('%Y-%m-%d') if hasattr(row['date'], 'strftime') else str(row['date']),
                    'severity': result['severity'],
                    'anomaly_score': result['anomaly_score'],
                    'anomalous_metrics': result['anomalous_metrics'],
                    'recommendation': result['recommendation']
                })

        return anomalies

    def get_baseline_summary(self) -> Dict:
        """Get summary of baseline statistics."""
        return {
            metric: {
                'mean': round(stats['mean'], 2),
                'std': round(stats['std'], 2),
                'range': f"{stats['p5']:.2f} - {stats['p95']:.2f}"
            }
            for metric, stats in self.baseline_stats.items()
        }

    def save(self):
        """Save model to disk."""
        if self.model is None:
            raise ValueError("No model to save")

        joblib.dump(self.model, os.path.join(self.model_dir, 'isolation_forest.pkl'))
        joblib.dump(self.scaler, os.path.join(self.model_dir, 'scaler.pkl'))
        joblib.dump(self.baseline_stats, os.path.join(self.model_dir, 'baseline_stats.pkl'))

        logger.success(f"Anomaly detection model saved to {self.model_dir}")

    def load(self):
        """Load model from disk."""
        model_path = os.path.join(self.model_dir, 'isolation_forest.pkl')
        scaler_path = os.path.join(self.model_dir, 'scaler.pkl')
        stats_path = os.path.join(self.model_dir, 'baseline_stats.pkl')

        if not os.path.exists(model_path):
            raise FileNotFoundError(f"No trained model found at {model_path}")

        self.model = joblib.load(model_path)
        self.scaler = joblib.load(scaler_path)
        self.baseline_stats = joblib.load(stats_path)

        logger.success(f"Anomaly detection model loaded from {self.model_dir}")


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
                'severity': today_status['severity'] if today_status else 'none'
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
            'severity': result['severity'],
            'anomalous_metrics': result['anomalous_metrics'],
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
            recommendations.append({
                'type': 'immediate',
                'priority': 'high',
                'message': f"Today shows {today_status['severity']} anomaly - {today_status.get('recommendation', 'Review metrics')}"
            })

        # Pattern analysis
        if anomalies:
            # Check for recurring metric issues
            metric_counts = {}
            for a in anomalies:
                for am in a.get('anomalous_metrics', []):
                    metric = am['metric']
                    direction = am['direction']
                    key = f"{metric}_{direction}"
                    metric_counts[key] = metric_counts.get(key, 0) + 1

            # Most common issues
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
