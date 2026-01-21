"""
Meta Ads Demographic Segment Optimizer

Analyzes performance by age/gender segments to optimize budget allocation.
Clusters segments by performance patterns and recommends budget shifts.

Features:
- Aggregates demographic performance data
- Calculates efficiency scores per segment
- Clusters similar segments using K-Means
- Recommends budget reallocation
"""

import pandas as pd
import numpy as np
from datetime import datetime, timedelta
from typing import Dict, List, Optional, Tuple
from sqlalchemy.orm import Session
from sqlalchemy import text
from loguru import logger

from sklearn.cluster import KMeans
from sklearn.preprocessing import StandardScaler
import joblib
import os


class MetaDemographicFeatureEngineer:
    """
    Feature engineering for demographic optimization.
    Aggregates performance data by age/gender segments.
    """

    AGE_RANGES = ['18-24', '25-34', '35-44', '45-54', '55-64', '65+']
    GENDERS = ['male', 'female']

    def __init__(self, db: Session):
        self.db = db

    def create_dataset(
        self,
        account_ids: Optional[List[str]] = None,
        campaign_ids: Optional[List[str]] = None,
        start_date: Optional[datetime] = None,
        end_date: Optional[datetime] = None
    ) -> pd.DataFrame:
        """
        Aggregate demographic performance data.

        Args:
            account_ids: Optional list of account IDs to filter
            campaign_ids: Optional list of campaign IDs to filter
            start_date: Start date (default: 30 days ago)
            end_date: End date (default: today)

        Returns:
            DataFrame with demographic segment metrics
        """
        logger.info("Creating demographic performance dataset")

        if not start_date:
            start_date = datetime.now() - timedelta(days=30)
        if not end_date:
            end_date = datetime.now()

        # Build filters
        filters = ["d.date >= :start_date", "d.date <= :end_date"]
        params = {'start_date': start_date, 'end_date': end_date}

        if account_ids:
            filters.append("d.account_id = ANY(:account_ids)")
            params['account_ids'] = account_ids
        if campaign_ids:
            filters.append("d.campaign_id = ANY(:campaign_ids)")
            params['campaign_ids'] = campaign_ids

        filter_clause = " AND ".join(filters)

        query = text(f"""
            SELECT
                d.age,
                d.gender,
                d.account_id,
                SUM(d.spend)::float as spend,
                SUM(d.impressions)::float as impressions,
                SUM(d.clicks)::float as clicks,
                SUM(d.reach)::float as reach,
                -- Calculate CTR, CPC, CPM from raw values
                CASE WHEN SUM(d.impressions) > 0 THEN (SUM(d.clicks)::float / SUM(d.impressions)::float * 100) ELSE 0 END as avg_ctr,
                CASE WHEN SUM(d.clicks) > 0 THEN (SUM(d.spend)::float / SUM(d.clicks)::float) ELSE 0 END as avg_cpc,
                CASE WHEN SUM(d.impressions) > 0 THEN (SUM(d.spend)::float / SUM(d.impressions)::float * 1000) ELSE 0 END as avg_cpm,
                -- Extract leads from actions JSONB (handle NULL and non-array values)
                SUM(
                    CASE
                        WHEN d.actions IS NOT NULL AND jsonb_typeof(d.actions) = 'array' THEN
                            COALESCE(
                                (
                                    SELECT SUM((elem->>'value')::int)
                                    FROM jsonb_array_elements(d.actions) AS elem
                                    WHERE elem->>'action_type' IN ('lead', 'leadgen_grouped', 'onsite_conversion.lead_grouped')
                                ), 0
                            )
                        ELSE 0
                    END
                )::float as leads
            FROM meta_ads_insights_demographics d
            WHERE {filter_clause}
                AND d.age IS NOT NULL
                AND d.gender IS NOT NULL
            GROUP BY d.age, d.gender, d.account_id
            HAVING SUM(d.impressions) >= 100
            ORDER BY d.age, d.gender
        """)

        result = self.db.execute(query, params)
        rows = result.fetchall()

        if rows:
            columns = [
                'age', 'gender', 'account_id',
                'spend', 'impressions', 'clicks', 'reach',
                'avg_ctr', 'avg_cpc', 'avg_cpm', 'leads'
            ]
            df = pd.DataFrame(rows, columns=columns)
        else:
            df = pd.DataFrame()

        logger.info(f"Fetched {len(df)} demographic segments")

        if df.empty:
            return df

        # Calculate derived metrics
        df['cpl'] = df['spend'] / df['leads'].replace(0, np.nan)
        df['ctr'] = (df['clicks'] / df['impressions']) * 100
        df['lead_rate'] = (df['leads'] / df['clicks'].replace(0, np.nan)) * 100

        # Fill NaN
        df = df.fillna(0)

        return df

    def get_demographics_for_account(
        self,
        account_id: str,
        lookback_days: int = 30
    ) -> pd.DataFrame:
        """
        Get demographic data for a specific account.

        Args:
            account_id: Meta Ads account ID
            lookback_days: Days to look back

        Returns:
            DataFrame with demographic metrics
        """
        end_date = datetime.now()
        start_date = end_date - timedelta(days=lookback_days)

        return self.create_dataset(
            account_ids=[account_id],
            start_date=start_date,
            end_date=end_date
        )

    def get_demographics_for_campaign(
        self,
        campaign_id: str,
        lookback_days: int = 30
    ) -> pd.DataFrame:
        """
        Get demographic data for a specific campaign.

        Args:
            campaign_id: Meta campaign ID
            lookback_days: Days to look back

        Returns:
            DataFrame with demographic metrics
        """
        end_date = datetime.now()
        start_date = end_date - timedelta(days=lookback_days)

        return self.create_dataset(
            campaign_ids=[campaign_id],
            start_date=start_date,
            end_date=end_date
        )


class MetaDemographicOptimizer:
    """
    ML-powered demographic segment optimizer.
    Analyzes performance patterns and recommends budget allocation.
    """

    AGE_RANGES = ['18-24', '25-34', '35-44', '45-54', '55-64', '65+']
    GENDERS = ['male', 'female']

    def __init__(self, model_dir: str = "./models/meta_demographic_optimizer"):
        self.model_dir = model_dir
        os.makedirs(model_dir, exist_ok=True)

        self.scaler = StandardScaler()
        self.segment_clusters = None
        self.cluster_model = None

    def analyze_segments(self, df: pd.DataFrame) -> pd.DataFrame:
        """
        Analyze performance by demographic segment.

        Args:
            df: DataFrame with demographic metrics

        Returns:
            DataFrame with segment-level metrics and recommendations
        """
        if df.empty:
            return df

        df = df.copy()

        # Aggregate by age + gender if not already
        if 'account_id' in df.columns:
            segment_metrics = df.groupby(['age', 'gender']).agg({
                'spend': 'sum',
                'impressions': 'sum',
                'clicks': 'sum',
                'leads': 'sum',
                'reach': 'sum'
            }).reset_index()
        else:
            segment_metrics = df.copy()

        # Calculate segment KPIs
        segment_metrics['cpl'] = segment_metrics['spend'] / segment_metrics['leads'].replace(0, np.nan)
        segment_metrics['ctr'] = (segment_metrics['clicks'] / segment_metrics['impressions']) * 100
        segment_metrics['spend_pct'] = segment_metrics['spend'] / segment_metrics['spend'].sum() * 100
        segment_metrics['leads_pct'] = segment_metrics['leads'] / segment_metrics['leads'].sum() * 100

        # Efficiency score: leads_pct / spend_pct (>1 = efficient)
        segment_metrics['efficiency'] = (
            segment_metrics['leads_pct'] /
            segment_metrics['spend_pct'].replace(0, np.nan)
        )

        # Fill NaN
        segment_metrics = segment_metrics.fillna(0)

        # Recommendations
        segment_metrics['recommendation'] = segment_metrics.apply(
            self._get_segment_recommendation, axis=1
        )

        segment_metrics['status'] = segment_metrics.apply(
            self._get_segment_status, axis=1
        )

        return segment_metrics.sort_values('efficiency', ascending=False)

    def _get_segment_status(self, row) -> str:
        """Determine segment status."""
        if row['efficiency'] > 1.2:
            return 'high_performer'
        elif row['efficiency'] > 0.8:
            return 'average'
        elif row['efficiency'] > 0.5:
            return 'below_average'
        else:
            return 'underperformer'

    def _get_segment_recommendation(self, row) -> str:
        """Generate recommendation for a segment."""
        if row['efficiency'] > 1.5:
            return f"INCREASE: High efficiency ({row['efficiency']:.2f}x) - increase budget by 30-40%"
        elif row['efficiency'] > 1.2:
            return f"INCREASE: Good efficiency ({row['efficiency']:.2f}x) - increase budget by 20-30%"
        elif row['efficiency'] > 0.8:
            return f"MAINTAIN: Average efficiency ({row['efficiency']:.2f}x)"
        elif row['efficiency'] > 0.5:
            return f"REDUCE: Below average ({row['efficiency']:.2f}x) - reduce budget by 20%"
        elif row['leads'] == 0 and row['spend'] > 0:
            return f"EXCLUDE: No leads from ${row['spend']:,.0f} spend - consider excluding"
        else:
            return f"EXCLUDE: Poor efficiency ({row['efficiency']:.2f}x) - consider excluding"

    def cluster_segments(
        self,
        df: pd.DataFrame,
        n_clusters: int = 4
    ) -> Dict:
        """
        Cluster demographic segments by performance patterns.

        Args:
            df: DataFrame with segment metrics
            n_clusters: Number of clusters

        Returns:
            Dictionary with cluster assignments and characteristics
        """
        if df.empty or len(df) < n_clusters:
            return {
                'error': 'Insufficient data for clustering',
                'segments': len(df)
            }

        df = df.copy()

        # Features for clustering
        features = ['cpl', 'ctr', 'efficiency', 'spend_pct']
        available_features = [f for f in features if f in df.columns]

        X = df[available_features].fillna(0)

        # Handle infinite values
        X = X.replace([np.inf, -np.inf], 0)

        # Scale features
        X_scaled = self.scaler.fit_transform(X)

        # K-Means clustering
        self.cluster_model = KMeans(n_clusters=n_clusters, random_state=42, n_init=10)
        df['cluster'] = self.cluster_model.fit_predict(X_scaled)

        # Characterize clusters
        cluster_profiles = {}
        for cluster_id in range(n_clusters):
            cluster_data = df[df['cluster'] == cluster_id]
            cluster_profiles[cluster_id] = {
                'avg_cpl': round(cluster_data['cpl'].mean(), 2) if 'cpl' in cluster_data else 0,
                'avg_ctr': round(cluster_data['ctr'].mean(), 4) if 'ctr' in cluster_data else 0,
                'avg_efficiency': round(cluster_data['efficiency'].mean(), 2) if 'efficiency' in cluster_data else 0,
                'total_spend': round(cluster_data['spend'].sum(), 2),
                'total_leads': int(cluster_data['leads'].sum()),
                'segments': [
                    {'age': row['age'], 'gender': row['gender']}
                    for _, row in cluster_data.iterrows()
                ],
                'label': self._get_cluster_label(cluster_data)
            }

        self.segment_clusters = cluster_profiles

        return {
            'segments': df.to_dict('records'),
            'clusters': cluster_profiles,
            'n_clusters': n_clusters
        }

    def _get_cluster_label(self, cluster_data: pd.DataFrame) -> str:
        """Generate a descriptive label for a cluster."""
        avg_efficiency = cluster_data['efficiency'].mean() if 'efficiency' in cluster_data else 0
        avg_cpl = cluster_data['cpl'].mean() if 'cpl' in cluster_data else 0

        if avg_efficiency > 1.2:
            return 'High Performers'
        elif avg_efficiency > 0.8:
            return 'Average Performers'
        elif avg_efficiency > 0.5:
            return 'Below Average'
        else:
            return 'Underperformers'

    def recommend_budget_allocation(
        self,
        current_df: pd.DataFrame,
        total_budget: float
    ) -> Dict:
        """
        Recommend optimal budget allocation across segments.

        Args:
            current_df: Current demographic performance data
            total_budget: Total budget to allocate

        Returns:
            Dictionary with allocation recommendations
        """
        if current_df.empty:
            return {
                'error': 'No demographic data available',
                'segments': 0
            }

        segments = self.analyze_segments(current_df)

        if segments.empty:
            return {
                'error': 'No segments to analyze',
                'segments': 0
            }

        # Calculate optimal allocation based on efficiency
        # Give more weight to high efficiency segments
        segments['optimal_weight'] = segments['efficiency'].clip(lower=0.1)

        # Normalize weights
        segments['optimal_weight'] = segments['optimal_weight'] / segments['optimal_weight'].sum()

        # Calculate recommended budget
        segments['recommended_budget'] = segments['optimal_weight'] * total_budget

        # Calculate budget change
        current_total = segments['spend'].sum()
        if current_total > 0:
            segments['current_budget_pct'] = segments['spend'] / current_total
            segments['current_budget_allocation'] = segments['current_budget_pct'] * total_budget
        else:
            segments['current_budget_allocation'] = total_budget / len(segments)

        segments['budget_change'] = segments['recommended_budget'] - segments['current_budget_allocation']
        segments['budget_change_pct'] = (
            segments['budget_change'] /
            segments['current_budget_allocation'].replace(0, np.nan) * 100
        ).fillna(0)

        # Format allocations
        allocations = []
        for _, row in segments.iterrows():
            allocations.append({
                'age': row['age'],
                'gender': row['gender'],
                'current_spend': round(row['spend'], 2),
                'leads': int(row['leads']),
                'cpl': round(row['cpl'], 2) if row['cpl'] > 0 else None,
                'efficiency': round(row['efficiency'], 2),
                'current_allocation': round(row['current_budget_allocation'], 2),
                'recommended_budget': round(row['recommended_budget'], 2),
                'budget_change': round(row['budget_change'], 2),
                'budget_change_pct': round(row['budget_change_pct'], 1),
                'status': row['status'],
                'recommendation': row['recommendation']
            })

        # Sort by budget change (highest increase first)
        allocations = sorted(allocations, key=lambda x: x['budget_change'], reverse=True)

        # Calculate expected improvement
        improvement = self._estimate_improvement(segments)

        # Summary
        high_performers = segments[segments['status'] == 'high_performer']
        underperformers = segments[segments['status'] == 'underperformer']

        return {
            'status': 'success',
            'allocations': allocations,
            'total_budget': total_budget,
            'summary': {
                'total_segments': len(segments),
                'high_performers': len(high_performers),
                'underperformers': len(underperformers),
                'budget_to_increase': round(
                    segments[segments['budget_change'] > 0]['budget_change'].sum(), 2
                ),
                'budget_to_decrease': round(
                    abs(segments[segments['budget_change'] < 0]['budget_change'].sum()), 2
                )
            },
            'expected_improvement': improvement,
            'top_recommendations': self._generate_top_recommendations(segments)
        }

    def _estimate_improvement(self, segments: pd.DataFrame) -> Dict:
        """Estimate CPL improvement from reallocation."""
        if segments['leads'].sum() == 0:
            return {
                'estimated_cpl_improvement': 0,
                'message': 'Cannot estimate - no leads in data'
            }

        current_cpl = segments['spend'].sum() / segments['leads'].sum()

        # Estimate new CPL with optimal allocation
        # Assume leads scale proportionally with budget
        segments_copy = segments.copy()
        segments_copy['estimated_new_leads'] = (
            segments_copy['leads'] *
            segments_copy['optimal_weight'] /
            (segments_copy['spend_pct'] / 100).replace(0, np.nan)
        ).fillna(0)

        new_leads = segments_copy['estimated_new_leads'].sum()
        if new_leads > 0:
            estimated_new_cpl = segments['spend'].sum() / new_leads
            improvement_pct = (current_cpl - estimated_new_cpl) / current_cpl * 100
        else:
            improvement_pct = 0

        return {
            'current_cpl': round(current_cpl, 2),
            'estimated_new_cpl': round(estimated_new_cpl, 2) if new_leads > 0 else None,
            'estimated_cpl_improvement_pct': round(improvement_pct, 1),
            'message': f"Estimated CPL improvement: {improvement_pct:.1f}%"
        }

    def _generate_top_recommendations(self, segments: pd.DataFrame) -> List[Dict]:
        """Generate actionable recommendations."""
        recommendations = []

        # Increase budget for high performers
        high_perf = segments[segments['efficiency'] > 1.2].nlargest(3, 'efficiency')
        for _, row in high_perf.iterrows():
            recommendations.append({
                'type': 'increase',
                'priority': 'high',
                'segment': f"{row['age']} {row['gender']}",
                'reason': f"Efficiency {row['efficiency']:.2f}x (leads at {100/row['efficiency']:.0f}% of fair share of spend)",
                'action': f"Increase budget by ${abs(row['budget_change']):,.0f}",
                'potential_impact': f"Could generate ~{row['leads'] * 0.3:.0f} more leads"
            })

        # Decrease budget for underperformers
        under_perf = segments[segments['efficiency'] < 0.5].nsmallest(3, 'efficiency')
        for _, row in under_perf.iterrows():
            if row['spend'] > 0:
                recommendations.append({
                    'type': 'decrease',
                    'priority': 'high' if row['leads'] == 0 else 'medium',
                    'segment': f"{row['age']} {row['gender']}",
                    'reason': f"Efficiency {row['efficiency']:.2f}x - underperforming",
                    'action': f"Reduce budget by ${abs(row['budget_change']):,.0f}",
                    'potential_savings': f"${row['spend'] * 0.3:,.0f}"
                })

        return recommendations[:6]

    def save(self):
        """Save model components to disk."""
        joblib.dump(self.scaler, os.path.join(self.model_dir, 'scaler.pkl'))
        if self.segment_clusters:
            joblib.dump(self.segment_clusters, os.path.join(self.model_dir, 'clusters.pkl'))
        if self.cluster_model:
            joblib.dump(self.cluster_model, os.path.join(self.model_dir, 'cluster_model.pkl'))

        logger.success(f"Demographic optimizer saved to {self.model_dir}")

    def load(self):
        """Load model components from disk."""
        scaler_path = os.path.join(self.model_dir, 'scaler.pkl')
        if os.path.exists(scaler_path):
            self.scaler = joblib.load(scaler_path)

        clusters_path = os.path.join(self.model_dir, 'clusters.pkl')
        if os.path.exists(clusters_path):
            self.segment_clusters = joblib.load(clusters_path)

        model_path = os.path.join(self.model_dir, 'cluster_model.pkl')
        if os.path.exists(model_path):
            self.cluster_model = joblib.load(model_path)

        logger.success(f"Demographic optimizer loaded from {self.model_dir}")


class MetaDemographicAnalyzer:
    """
    High-level analyzer for demographic optimization.
    """

    def __init__(self, db: Session, optimizer: MetaDemographicOptimizer):
        self.db = db
        self.optimizer = optimizer
        self.feature_engineer = MetaDemographicFeatureEngineer(db)

    def analyze_account_demographics(
        self,
        account_id: str,
        lookback_days: int = 30,
        total_budget: Optional[float] = None
    ) -> Dict:
        """
        Full demographic analysis for an account.

        Args:
            account_id: Meta Ads account ID
            lookback_days: Days to look back
            total_budget: Optional budget for allocation recommendations

        Returns:
            Dictionary with demographic analysis
        """
        logger.info(f"Analyzing demographics for account: {account_id}")

        df = self.feature_engineer.get_demographics_for_account(
            account_id=account_id,
            lookback_days=lookback_days
        )

        if df.empty:
            return {
                'status': 'no_data',
                'message': f'No demographic data found for account {account_id}'
            }

        # Analyze segments
        segments = self.optimizer.analyze_segments(df)

        # Cluster segments
        cluster_result = self.optimizer.cluster_segments(segments)

        # Budget allocation (use current spend as budget if not specified)
        if total_budget is None:
            total_budget = df['spend'].sum()

        allocation = self.optimizer.recommend_budget_allocation(df, total_budget)

        # Summary stats
        total_spend = df['spend'].sum()
        total_leads = df['leads'].sum()
        overall_cpl = total_spend / total_leads if total_leads > 0 else 0

        # Best and worst segments
        best_segment = segments.iloc[0] if len(segments) > 0 else None
        worst_segment = segments.iloc[-1] if len(segments) > 0 else None

        return {
            'status': 'success',
            'account_id': account_id,
            'period': f'Last {lookback_days} days',
            'summary': {
                'total_segments': len(segments),
                'total_spend': round(total_spend, 2),
                'total_leads': int(total_leads),
                'overall_cpl': round(overall_cpl, 2) if overall_cpl > 0 else None,
                'best_segment': {
                    'age': best_segment['age'],
                    'gender': best_segment['gender'],
                    'efficiency': round(best_segment['efficiency'], 2)
                } if best_segment is not None else None,
                'worst_segment': {
                    'age': worst_segment['age'],
                    'gender': worst_segment['gender'],
                    'efficiency': round(worst_segment['efficiency'], 2)
                } if worst_segment is not None else None
            },
            'segments': segments.to_dict('records'),
            'clusters': cluster_result.get('clusters', {}),
            'allocation': allocation
        }

    def analyze_campaign_demographics(
        self,
        campaign_id: str,
        lookback_days: int = 30,
        total_budget: Optional[float] = None
    ) -> Dict:
        """
        Full demographic analysis for a campaign.

        Args:
            campaign_id: Meta campaign ID
            lookback_days: Days to look back
            total_budget: Optional budget for allocation recommendations

        Returns:
            Dictionary with demographic analysis
        """
        logger.info(f"Analyzing demographics for campaign: {campaign_id}")

        df = self.feature_engineer.get_demographics_for_campaign(
            campaign_id=campaign_id,
            lookback_days=lookback_days
        )

        if df.empty:
            return {
                'status': 'no_data',
                'message': f'No demographic data found for campaign {campaign_id}'
            }

        # Analyze segments
        segments = self.optimizer.analyze_segments(df)

        # Budget allocation
        if total_budget is None:
            total_budget = df['spend'].sum()

        allocation = self.optimizer.recommend_budget_allocation(df, total_budget)

        total_spend = df['spend'].sum()
        total_leads = df['leads'].sum()

        return {
            'status': 'success',
            'campaign_id': campaign_id,
            'period': f'Last {lookback_days} days',
            'summary': {
                'total_segments': len(segments),
                'total_spend': round(total_spend, 2),
                'total_leads': int(total_leads)
            },
            'segments': segments.to_dict('records'),
            'allocation': allocation
        }
