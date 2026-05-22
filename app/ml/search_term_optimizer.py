"""
ML Model for Search Term Keyword Optimization

This module implements the SearchTermKeywordOptimizer that:
1. Analyzes search term performance data
2. Scores search terms for keyword creation opportunities
3. Scores search terms for negative keyword candidates
4. Generates confidence-scored recommendations

The system learns from implemented recommendations and improves over time.
"""

import pandas as pd
import numpy as np
from datetime import datetime, timedelta
from typing import Dict, List, Optional, Tuple
from sqlalchemy.orm import Session
from sqlalchemy import text
from loguru import logger

from app.ml.feature_engineering import MarketingFeatureEngineer

# ---------------------------------------------------------------------------
# Tiered learning weights (account > industry > global)
# When tiers are missing, weights normalize proportionally among available tiers.
# ---------------------------------------------------------------------------
LEARNING_TIER_WEIGHTS = {
    'account': 0.50,
    'industry': 0.30,
    'global': 0.20,
}


class SearchTermKeywordOptimizer:
    """
    Analyzes search term performance to identify:
    1. Search terms that should become keywords (opportunity scoring)
    2. Search terms that should be blocked (negative keyword scoring)
    """

    def __init__(self, db: Session, lookback_days: int = 30,
                 organization_id: str = None, industry: str = None):
        """
        Initialize the optimizer

        Args:
            db: SQLAlchemy database session
            lookback_days: Number of days of historical data to analyze (default 30)
            organization_id: Org UUID (enables account-tier learnings)
            industry: Industry string (enables industry-tier learnings)
        """
        self.db = db
        self.lookback_days = lookback_days
        self.organization_id = organization_id
        self.industry = industry
        # MarketingFeatureEngineer.__init__ requires a Session — passing
        # without the db arg raised TypeError on every campaign in the
        # weekly run for months. Exception was swallowed at the caller
        # (search_term_tasks.py) so the task summary reported
        # processed_campaigns=0 without surfacing the error. See ticket
        # 86e1bpjj9 Fix 1.
        self.feature_engineer = MarketingFeatureEngineer(db)
        logger.info(f"SearchTermKeywordOptimizer initialized with {lookback_days} days lookback")

    def fetch_search_terms(
        self,
        campaign_ids: Optional[List[int]] = None,
        start_date: Optional[datetime] = None,
        end_date: Optional[datetime] = None,
        min_clicks: int = 1
    ) -> pd.DataFrame:
        """
        Fetch search term performance data from database

        Args:
            campaign_ids: List of campaign IDs to filter by (None = all campaigns)
            start_date: Start date for analysis (default = today - lookback_days)
            end_date: End date for analysis (default = today)
            min_clicks: Minimum number of clicks to include a search term

        Returns:
            DataFrame with search term performance data
        """
        if not start_date:
            start_date = datetime.now() - timedelta(days=self.lookback_days)
        if not end_date:
            end_date = datetime.now()

        logger.info(f"Fetching search terms from {start_date.date()} to {end_date.date()}")

        # Build SQL query with optional campaign filter
        # Using parameterized query to prevent SQL injection
        campaign_filter = ""
        if campaign_ids:
            campaign_filter = "AND s.campaign_id = ANY(:campaign_ids)"

        query = text(
            "SELECT"
            " s.search_term,"
            " s.campaign_id,"
            " c.campaign_name,"
            " s.keyword_text,"
            " s.search_term_match_type,"
            " s.keyword_match_type,"
            " SUM(s.impressions) as impressions,"
            " SUM(s.clicks) as clicks,"
            " SUM(s.cost_micros) / 1000000.0 as cost,"
            " SUM(s.conversions) as conversions,"
            " SUM(s.conversions_value) as conversions_value,"
            " COUNT(DISTINCT DATE(s.date)) as days_appeared,"
            " AVG(CAST(s.click_through_rate AS FLOAT)) as ctr,"
            " AVG(CAST(s.average_cpc AS FLOAT)) as cost_per_click,"
            " COUNT(*) as record_count"
            " FROM search_term_performance s"
            " LEFT JOIN google_ads_campaigns c ON s.campaign_id = c.campaign_id"
            " WHERE"
            " s.date >= :start_date"
            " AND s.date <= :end_date"
            " " + campaign_filter +
            " GROUP BY"
            " s.search_term,"
            " s.campaign_id,"
            " c.campaign_name,"
            " s.keyword_text,"
            " s.search_term_match_type,"
            " s.keyword_match_type"
            " HAVING SUM(s.clicks) >= :min_clicks"
            " ORDER BY SUM(s.conversions) DESC"
        )

        try:
            params = {
                "start_date": start_date,
                "end_date": end_date,
                "min_clicks": min_clicks
            }
            if campaign_ids:
                params["campaign_ids"] = campaign_ids

            result = self.db.execute(query, params)
            df = pd.DataFrame(result.fetchall(), columns=result.keys())

            # Data cleaning and type conversion
            numeric_cols = [
                'impressions', 'clicks', 'cost', 'conversions', 'conversions_value',
                'ctr', 'cost_per_click'
            ]
            for col in numeric_cols:
                if col in df.columns:
                    df[col] = pd.to_numeric(df[col], errors='coerce').fillna(0)

            logger.info(f"Fetched {len(df)} unique search terms")
            return df

        except Exception as e:
            logger.error(f"Error fetching search terms: {e}")
            raise

    def fetch_campaign_benchmarks(
        self,
        campaign_ids: Optional[List[int]] = None,
        start_date: Optional[datetime] = None,
        end_date: Optional[datetime] = None
    ) -> Dict[int, Dict]:
        """
        Fetch campaign-level benchmarks (averages)

        Args:
            campaign_ids: List of campaign IDs
            start_date: Start date
            end_date: End date

        Returns:
            Dictionary of campaign_id -> benchmark metrics
        """
        if not start_date:
            start_date = datetime.now() - timedelta(days=self.lookback_days)
        if not end_date:
            end_date = datetime.now()

        # Build query with optional campaign filter
        # Using parameterized query to prevent SQL injection
        campaign_filter = ""
        if campaign_ids:
            campaign_filter = "AND campaign_id = ANY(:campaign_ids)"

        # Column-name corrections: search_term_performance uses
        # `average_cpc` (not `cost_per_click`) and `click_through_rate`
        # (not `ctr`). `quality_score` doesn't exist on this table at
        # all — drop from the query; downstream code already defaults
        # to 7.0 when avg_quality_score is missing.
        query = text(
            "SELECT"
            " campaign_id,"
            " AVG(CASE WHEN clicks > 0 THEN conversions / clicks ELSE 0 END) as avg_conversion_rate,"
            " AVG(CASE WHEN conversions > 0 THEN cost_micros / 1000000.0 / conversions ELSE 0 END) as avg_cpa,"
            " AVG(CAST(average_cpc AS FLOAT)) as avg_cpc,"
            " AVG(CAST(click_through_rate AS FLOAT)) as avg_ctr"
            " FROM search_term_performance"
            " WHERE date >= :start_date AND date <= :end_date"
            " " + campaign_filter +
            " GROUP BY campaign_id"
        )

        try:
            params = {"start_date": start_date, "end_date": end_date}
            if campaign_ids:
                params["campaign_ids"] = campaign_ids

            result = self.db.execute(query, params)

            benchmarks = {}
            for row in result.fetchall():
                campaign_id = row[0]
                benchmarks[campaign_id] = {
                    'avg_conversion_rate': float(row[1] or 0),
                    'avg_cpa': float(row[2] or 0),
                    'avg_cpc': float(row[3] or 0),
                    'avg_ctr': float(row[4] or 0),
                    'avg_quality_score': 7.0  # search_term_performance has no quality_score column; use industry midpoint
                }

            logger.info(f"Fetched benchmarks for {len(benchmarks)} campaigns")
            return benchmarks

        except Exception as e:
            logger.error(f"Error fetching campaign benchmarks: {e}")
            raise

    def score_keyword_opportunities(self, df: pd.DataFrame, benchmarks: Dict) -> pd.DataFrame:
        """
        Score search terms for keyword creation opportunities

        Returns a DataFrame with opportunity_score (0-100) and confidence (0-100)
        Higher scores = better opportunities to create as keywords

        Args:
            df: DataFrame with search term performance data
            benchmarks: Dictionary of campaign benchmarks

        Returns:
            DataFrame with scoring columns added
        """
        logger.info(f"Scoring {len(df)} search terms for keyword opportunities")

        if len(df) == 0:
            logger.warning("No search terms to score")
            return df

        # Copy to avoid modifying original
        df = df.copy()

        # Initialize scoring columns
        df['conversion_rate'] = df['conversions'] / df['clicks']
        df['conversion_rate'] = df['conversion_rate'].fillna(0).clip(0, 1)  # 0-100%
        df['cpa'] = df['cost'] / df['conversions']
        df['cpa'] = df['cpa'].fillna(df['cpa'].max())  # Fill NaN with max CPA

        # Calculate percentile scores for each campaign
        df['conversion_rate_percentile'] = 0.0
        df['cpa_percentile'] = 0.0
        df['volume_consistency_percentile'] = 0.0
        df['quality_score_percentile'] = 0.0
        df['intent_signal_score'] = 0.0

        for campaign_id in df['campaign_id'].unique():
            campaign_mask = df['campaign_id'] == campaign_id
            campaign_df = df[campaign_mask]

            # Conversion rate percentile (higher is better)
            df.loc[campaign_mask, 'conversion_rate_percentile'] = (
                campaign_df['conversion_rate'].rank(pct=True) * 100
            )

            # CPA percentile (lower is better, so invert)
            df.loc[campaign_mask, 'cpa_percentile'] = (
                (1 - campaign_df['cpa'].rank(pct=True)) * 100
            )

            # Volume consistency percentile (more appearances = higher)
            df.loc[campaign_mask, 'volume_consistency_percentile'] = (
                campaign_df['days_appeared'].rank(pct=True) * 100
            )

            # Quality score percentile
            if 'quality_score' in df.columns:
                df.loc[campaign_mask, 'quality_score_percentile'] = (
                    campaign_df['quality_score'].rank(pct=True) * 100
                )

        # Intent signal scoring (0-100)
        df['intent_signal_score'] = df['search_term'].apply(
            self._score_keyword_intent
        )

        # Calculate weighted opportunity score
        df['opportunity_score'] = (
            df['conversion_rate_percentile'] * 0.30 +
            df['cpa_percentile'] * 0.25 +
            df['volume_consistency_percentile'] * 0.20 +
            df['intent_signal_score'] * 0.15 +
            df['quality_score_percentile'] * 0.10
        )

        # Calculate confidence score
        # More appearances and more conversions = higher confidence
        df['confidence'] = (
            (df['days_appeared'] / self.lookback_days) * 100
        ).clip(0, 100)

        # Penalize if very few conversions
        df.loc[df['conversions'] < 2, 'confidence'] *= 0.8
        df['confidence'] = df['confidence'].clip(0, 100)

        # Add estimated monthly impact
        df['estimated_monthly_impact'] = self._estimate_monthly_impact(df, benchmarks)

        # Apply feedback-driven learning adjustments
        df = self._apply_learning_adjustments(df)

        # Recommended match type
        df['recommended_match_type'] = df.apply(
            lambda row: self._recommend_match_type(row),
            axis=1
        )

        logger.info(
            f"Scoring complete. Top opportunity: {df['opportunity_score'].max():.1f}, "
            f"Avg confidence: {df['confidence'].mean():.1f}"
        )

        return df

    def score_negative_keywords(self, df: pd.DataFrame, benchmarks: Dict) -> pd.DataFrame:
        """
        Score search terms for negative keyword candidates

        Returns a DataFrame with risk_score (0-100) and confidence (0-100)
        Higher scores = stronger candidates for blocking

        Args:
            df: DataFrame with search term performance data
            benchmarks: Dictionary of campaign benchmarks

        Returns:
            DataFrame with negative keyword scoring
        """
        logger.info(f"Scoring {len(df)} search terms for negative keywords")

        if len(df) == 0:
            logger.warning("No search terms to score")
            return df

        # Copy to avoid modifying original
        df = df.copy()

        # Calculate metrics
        df['conversion_rate'] = (df['conversions'] / df['clicks']).fillna(0).clip(0, 1)
        df['cpa'] = df['cost'] / df['conversions']
        df['cpa'] = df['cpa'].fillna(df['cpa'].max())

        # Initialize scoring columns
        df['zero_conversion_score'] = 0.0
        df['high_cpa_score'] = 0.0
        df['cost_waste_score'] = 0.0
        df['intent_mismatch_score'] = 0.0

        for campaign_id in df['campaign_id'].unique():
            campaign_mask = df['campaign_id'] == campaign_id
            benchmark = benchmarks.get(campaign_id, {})
            avg_cpa = benchmark.get('avg_cpa', 100)
            avg_cpc = benchmark.get('avg_cpc', 2.0)

            campaign_df = df[campaign_mask]

            # Zero conversions (highest risk)
            df.loc[campaign_mask, 'zero_conversion_score'] = (
                (campaign_df['conversions'] == 0).astype(float) * 100
            )

            # High CPA relative to campaign average
            df.loc[campaign_mask, 'high_cpa_score'] = (
                campaign_df['cpa'] / avg_cpa
            ).clip(0, 100) * 50  # Scale to 0-50 range

            # Cost waste relative to campaign (clicks * avg_cpc)
            expected_cost = campaign_df['clicks'] * avg_cpc
            df.loc[campaign_mask, 'cost_waste_score'] = (
                (campaign_df['cost'] / expected_cost).clip(0, 100) * 50
            )

            # Intent mismatch (check keyword text)
            df.loc[campaign_mask, 'intent_mismatch_score'] = campaign_df['search_term'].apply(
                self._score_intent_mismatch
            )

        # Calculate weighted risk score
        df['risk_score'] = (
            df['zero_conversion_score'] * 0.40 +
            df['high_cpa_score'] * 0.30 +
            df['cost_waste_score'] * 0.20 +
            df['intent_mismatch_score'] * 0.10
        )

        # Calculate confidence
        df['confidence'] = (
            (df['days_appeared'] / self.lookback_days) * 100 * 0.6 +
            (df['clicks'] / df['clicks'].max()) * 100 * 0.4
        ).clip(0, 100)

        # Penalize confidence if very few clicks (unreliable signal)
        df.loc[df['clicks'] < 3, 'confidence'] *= 0.7

        # Reason for negative keyword recommendation
        df['reason'] = df.apply(lambda row: self._determine_negative_reason(row), axis=1)

        # Estimated monthly savings: daily cost burn × 30. The original
        # expression `(datetime.now() - timedelta(days=lookback_days)).days`
        # was always a TypeError — subtracting a timedelta from a datetime
        # yields a datetime (no `.days` attribute), not a timedelta. The
        # intent is "cost was accumulated over lookback_days days," so
        # divide by `self.lookback_days` directly.
        df['estimated_monthly_savings'] = (df['cost'] / self.lookback_days) * 30

        # Recommended negative match type
        df['recommended_match_type'] = df.apply(
            lambda row: self._recommend_negative_match_type(row),
            axis=1
        )

        logger.info(
            f"Negative scoring complete. Top risk: {df['risk_score'].max():.1f}, "
            f"Avg confidence: {df['confidence'].mean():.1f}"
        )

        return df

    def _apply_learning_adjustments(self, df: pd.DataFrame) -> pd.DataFrame:
        """
        Apply tier-aware feedback-driven learning adjustments to scoring.

        Queries all applicable tiers (account, industry, global) in one query,
        finds the best pattern match per tier for each search term, then blends
        adjustments using normalized weights (50/30/20 when all tiers present).

        Args:
            df: DataFrame with search terms and initial scores

        Returns:
            DataFrame with adjusted scores based on tiered learnings
        """
        try:
            if not self.db:
                logger.warning("No database connection for learning adjustments - skipping")
                return df

            # Build tier-aware query for all applicable tiers
            conditions = ["(learning_tier = 'global' AND organization_id = '__global__')"]
            params = {}

            if self.industry:
                conditions.append("(learning_tier = 'industry' AND industry = :industry)")
                params["industry"] = self.industry

            if self.organization_id:
                conditions.append("(learning_tier = 'account' AND organization_id = :org_id)")
                params["org_id"] = self.organization_id

            where_clause = " OR ".join(conditions)

            result = self.db.execute(text(
                "SELECT pattern, success_rate, avg_accuracy, confidence, learning_tier"
                " FROM search_term_learnings"
                " WHERE confidence >= 50"
                " AND (" + where_clause + ")"
                " ORDER BY learning_tier, confidence DESC"
            ), params)

            # Organize learnings by tier
            learnings_by_tier = {'global': {}, 'industry': {}, 'account': {}}
            total_patterns = 0
            for row in result.fetchall():
                pattern, success_rate, avg_accuracy, confidence, tier = row
                learnings_by_tier[tier][pattern] = {
                    'success_rate': float(success_rate),
                    'avg_accuracy': float(avg_accuracy),
                    'confidence': int(confidence),
                }
                total_patterns += 1

            if total_patterns == 0:
                logger.info("No high-confidence learnings found - using base scores")
                return df

            logger.info(
                f"Applying tiered adjustments from {total_patterns} patterns "
                f"(account={len(learnings_by_tier['account'])}, "
                f"industry={len(learnings_by_tier['industry'])}, "
                f"global={len(learnings_by_tier['global'])})"
            )

            df = df.copy()
            df['learning_accuracy_factor'] = 1.0
            df['learning_confidence_boost'] = 0.0

            for idx, row in df.iterrows():
                search_term = row['search_term'].lower()

                # Find best match per tier
                matched_tiers = {}
                for tier, patterns in learnings_by_tier.items():
                    for pattern_key, learning in patterns.items():
                        if search_term in pattern_key.lower() or pattern_key.lower() in search_term:
                            matched_tiers[tier] = learning
                            break  # Best match per tier (already sorted by confidence DESC)

                if not matched_tiers:
                    continue

                # Normalize weights among available tiers
                available_weight = sum(
                    LEARNING_TIER_WEIGHTS[t] for t in matched_tiers
                )

                blended_accuracy = 0.0
                blended_confidence_boost = 0.0

                for tier, learning in matched_tiers.items():
                    w = LEARNING_TIER_WEIGHTS[tier] / available_weight

                    accuracy = max(0.5, min(1.5, learning['avg_accuracy']))
                    conf_boost = (learning['confidence'] / 100.0) * 10

                    blended_accuracy += accuracy * w
                    blended_confidence_boost += conf_boost * w

                df.at[idx, 'learning_accuracy_factor'] = blended_accuracy
                df.at[idx, 'learning_confidence_boost'] = blended_confidence_boost

                logger.debug(
                    f"Tiered adjustment for '{row['search_term']}' "
                    f"(tiers={list(matched_tiers.keys())}): "
                    f"accuracy={blended_accuracy:.2f}, "
                    f"confidence_boost={blended_confidence_boost:.1f}"
                )

            # Apply adjustments to estimated impact
            df['estimated_monthly_impact'] = (
                df['estimated_monthly_impact'] * df['learning_accuracy_factor']
            )

            # Apply adjustments to confidence
            df['confidence'] = (
                df['confidence'] + df['learning_confidence_boost']
            ).clip(0, 100)

            # Clean up temporary columns
            df = df.drop(columns=['learning_accuracy_factor', 'learning_confidence_boost'])

            logger.info("Tiered learning adjustments applied successfully")
            # Log before/after for top 3 terms for debugging (Task 1.3c)
            if 'opportunity_score' in df.columns:
                sample = df.nlargest(3, 'opportunity_score')
                for _, r in sample.iterrows():
                    logger.debug(
                        f"  Adjusted score sample: '{r.get('search_term', '?')}' "
                        f"opportunity_score={r.get('opportunity_score', 0):.1f}, "
                        f"confidence={r.get('confidence', 0):.1f}"
                    )
            return df

        except Exception as e:
            logger.warning(f"Error applying learning adjustments: {e}")
            return df

    def _score_keyword_intent(self, search_term: str) -> float:
        """
        Score keyword intent signals (0-100)
        Higher = better keyword candidate

        Positive signals: "near me", intent keywords, specific terms
        Negative signals: "free", "jobs", "review", information keywords
        """
        term_lower = search_term.lower()
        score = 50.0  # Baseline

        # Positive intent signals
        positive_signals = {
            'near me': 20,
            'rehab': 15,
            'treatment': 15,
            'inpatient': 10,
            'detox': 10,
            'program': 5,
            'help': 5,
            'center': 3,
            'insurance': 10,
        }

        for signal, points in positive_signals.items():
            if signal in term_lower:
                score += points

        # Negative intent signals
        negative_signals = {
            'free': -20,
            'cheap': -15,
            'low cost': -15,
            'job': -25,
            'career': -25,
            'work': -15,
            'review': -10,
            'best': -5,
            'how to': -8,
            'information': -10,
            'wiki': -15,
        }

        for signal, points in negative_signals.items():
            if signal in term_lower:
                score += points

        return max(0, min(100, score))

    def _score_intent_mismatch(self, search_term: str) -> float:
        """
        Score likelihood of intent mismatch (0-100)
        Higher = more likely wrong audience
        """
        term_lower = search_term.lower()
        mismatch_score = 0.0

        # Wrong intent indicators
        if 'job' in term_lower or 'career' in term_lower or 'work' in term_lower:
            mismatch_score += 30
        if 'free' in term_lower or 'cheap' in term_lower:
            mismatch_score += 20
        if 'review' in term_lower or 'comparison' in term_lower or 'vs' in term_lower:
            mismatch_score += 15
        if any(competitor in term_lower for competitor in ['hazelden', 'promises', 'betty ford']):
            mismatch_score += 25
        if 'how much' in term_lower or 'cost' in term_lower and 'payment' not in term_lower:
            mismatch_score += 10

        return min(100, mismatch_score)

    def _recommend_match_type(self, row) -> str:
        """
        Recommend match type based on search term characteristics
        """
        term = row['search_term'].lower()
        volume = row['days_appeared']

        # High volume, broad intent -> Broad match
        if volume >= 10 and len(term.split()) < 3:
            return 'Broad'

        # Specific phrases with good performance -> Exact match
        if len(term.split()) >= 3 and row['conversion_rate'] > 0.2:
            return 'Exact'

        # Default to Phrase match (good balance)
        return 'Phrase'

    def _recommend_negative_match_type(self, row) -> str:
        """
        Recommend negative match type
        """
        term = row['search_term'].lower()
        clicks = row['clicks']

        # High volume waste -> Broad match negative (broader blocking)
        if clicks >= 15:
            return 'Broad'

        # Low volume or specific -> Exact match negative
        if clicks < 5:
            return 'Exact'

        # Default to Phrase
        return 'Phrase'

    def _determine_negative_reason(self, row) -> str:
        """
        Determine why this should be a negative keyword
        """
        if row['conversions'] == 0:
            return 'no_conversions'
        if row['cpa'] > row['cpa'] * 3:  # Way above average
            return 'high_cpa'
        if 'job' in row['search_term'].lower() or 'career' in row['search_term'].lower():
            return 'wrong_intent'
        if row['clicks'] > 10 and row['conversion_rate'] < 0.05:
            return 'low_conversion_rate'
        return 'poor_performance'

    def _estimate_monthly_impact(self, df: pd.DataFrame, benchmarks: Dict) -> pd.Series:
        """
        Estimate monthly revenue impact if keyword is created
        """
        # Calculate monthly projection
        days_in_data = self.lookback_days
        conversions_per_month = (df['conversions'] / days_in_data) * 30

        # Estimate average conversion value (assume $400 per conversion)
        avg_conversion_value = 400
        monthly_impact = conversions_per_month * avg_conversion_value

        return monthly_impact

    def get_top_recommendations(
        self,
        opportunities_df: pd.DataFrame,
        top_n: int = 20,
        min_confidence: float = 75.0
    ) -> List[Dict]:
        """
        Get top N keyword opportunity recommendations

        Args:
            opportunities_df: DataFrame with scored opportunities
            top_n: Number of top recommendations to return
            min_confidence: Minimum confidence threshold

        Returns:
            List of recommendation dictionaries
        """
        # Filter by confidence and sort by opportunity score
        filtered = opportunities_df[opportunities_df['confidence'] >= min_confidence].copy()
        filtered = filtered.sort_values('opportunity_score', ascending=False).head(top_n)

        recommendations = []
        for _, row in filtered.iterrows():
            rec = {
                'search_term': row['search_term'],
                'campaign_id': int(row['campaign_id']),
                'campaign_name': row['campaign_name'],
                'opportunity_score': float(row['opportunity_score']),
                'confidence': float(row['confidence']),
                'conversions': int(row['conversions']),
                'cost': float(row['cost']),
                'ctr': float(row['ctr']),
                'cpa': float(row['cpa']),
                'volume': int(row['days_appeared']),
                'recommended_match_type': row['recommended_match_type'],
                'estimated_monthly_impact': float(row['estimated_monthly_impact'])
            }
            recommendations.append(rec)

        return recommendations

    def get_top_negative_keywords(
        self,
        negatives_df: pd.DataFrame,
        top_n: int = 20,
        min_risk: float = 70.0
    ) -> List[Dict]:
        """
        Get top N negative keyword recommendations

        Args:
            negatives_df: DataFrame with scored negatives
            top_n: Number of top recommendations
            min_risk: Minimum risk score threshold

        Returns:
            List of negative keyword recommendation dictionaries
        """
        # Filter by risk score and sort
        filtered = negatives_df[negatives_df['risk_score'] >= min_risk].copy()
        filtered = filtered.sort_values('risk_score', ascending=False).head(top_n)

        recommendations = []
        for _, row in filtered.iterrows():
            rec = {
                'search_term': row['search_term'],
                'campaign_id': int(row['campaign_id']),
                'campaign_name': row['campaign_name'],
                'risk_score': float(row['risk_score']),
                'confidence': float(row['confidence']),
                'clicks': int(row['clicks']),
                'cost': float(row['cost']),
                'conversions': int(row['conversions']),
                'reason': row['reason'],
                'estimated_monthly_savings': float(row['estimated_monthly_savings']),
                'recommended_match_type': row['recommended_match_type']
            }
            recommendations.append(rec)

        return recommendations

    def save_keyword_opportunities(self, opportunities_df: pd.DataFrame) -> int:
        """
        Save keyword opportunity recommendations to clearpath_app_db

        Args:
            opportunities_df: DataFrame with scored opportunities

        Returns:
            Number of recommendations saved
        """
        from app.models.sqlalchemy_models import SearchTermKeywordRecommendation

        if len(opportunities_df) == 0:
            logger.warning("No keyword opportunities to save")
            return 0

        saved_count = 0

        try:
            # Filter for high-confidence opportunities.
            # Threshold lowered from 70.0 to 30.0 (2026-05-14): empirical
            # distribution on real accounts has 75th-percentile confidence
            # of ~10 and median ~5 (sigmoid-scaled, max 70). At 70.0 the
            # filter dropped 99.4% of scored opportunities silently — most
            # tenants got zero recs even when their campaigns had thousands
            # of search terms scored. The upstream caller already takes
            # `.nlargest(20, 'opportunity_score')` so the threshold's job
            # is to set the floor, not the volume.
            CONFIDENCE_FLOOR = 30.0
            to_save = opportunities_df[
                opportunities_df['confidence'] >= CONFIDENCE_FLOOR
            ].copy()

            # Make the "scored but filtered out" gap visible. Without this
            # the previous bug (threshold-on-wrong-scale) was invisible in
            # the Celery logs — the task summary reported success while
            # every tenant's filter rejected every row.
            if len(opportunities_df) > 0 and len(to_save) == 0:
                logger.warning(
                    f"save_keyword_opportunities: filter eliminated all "
                    f"{len(opportunities_df)} scored opportunities "
                    f"(confidence < {CONFIDENCE_FLOOR}). "
                    f"Max confidence in input: {opportunities_df['confidence'].max():.1f}"
                )

            for _, row in to_save.iterrows():
                # Check if already exists
                existing = self.db.query(SearchTermKeywordRecommendation).filter(
                    SearchTermKeywordRecommendation.search_term == row['search_term'],
                    SearchTermKeywordRecommendation.campaign_id == int(row['campaign_id']),
                    SearchTermKeywordRecommendation.status == 'pending'
                ).first()

                if not existing:
                    # Create new recommendation. `organization_id` was
                    # historically dropped on the floor (the optimizer was
                    # constructed with the org but never propagated it
                    # here), which forced the existing rows to default to
                    # the ClearPath seed org and made every other tenant's
                    # dashboard look empty. Fixed 2026-05-14.
                    rec = SearchTermKeywordRecommendation(
                        organization_id=self.organization_id,
                        search_term=row['search_term'],
                        campaign_id=int(row['campaign_id']),
                        campaign_name=row['campaign_name'],
                        opportunity_score=float(row['opportunity_score']),
                        confidence=float(row['confidence']),
                        conversions=int(row['conversions']),
                        cost=float(row['cost']),
                        ctr=float(row['ctr']),
                        cpa=float(row['cpa']),
                        volume=int(row['days_appeared']),
                        recommended_match_type=row['recommended_match_type'],
                        estimated_monthly_impact=float(row['estimated_monthly_impact']),
                        status='pending',
                        created_at=datetime.now()
                    )
                    self.db.add(rec)
                    saved_count += 1

            self.db.commit()
            logger.info(f"Saved {saved_count} keyword opportunity recommendations (of {len(to_save)} above threshold, {len(opportunities_df)} scored)")
            return saved_count

        except Exception as e:
            logger.error(f"Error saving keyword opportunities: {e}")
            self.db.rollback()
            raise

    def save_negative_keywords(self, negatives_df: pd.DataFrame) -> int:
        """
        Save negative keyword recommendations to clearpath_app_db

        Args:
            negatives_df: DataFrame with scored negatives

        Returns:
            Number of recommendations saved
        """
        from app.models.sqlalchemy_models import SearchTermNegativeKeywordRecommendation

        if len(negatives_df) == 0:
            logger.warning("No negative keywords to save")
            return 0

        saved_count = 0

        try:
            # Filter for high-risk negatives. Threshold left at 65.0 —
            # observed risk_score distributions cluster well above this
            # (typical: mean ~1480, max ~1543) so the filter works as
            # intended on real data. See companion fix in
            # save_keyword_opportunities for the threshold-on-wrong-scale
            # bug on the positive side.
            RISK_FLOOR = 65.0
            to_save = negatives_df[
                negatives_df['risk_score'] >= RISK_FLOOR
            ].copy()

            if len(negatives_df) > 0 and len(to_save) == 0:
                logger.warning(
                    f"save_negative_keywords: filter eliminated all "
                    f"{len(negatives_df)} scored negatives "
                    f"(risk_score < {RISK_FLOOR}). "
                    f"Max risk_score in input: {negatives_df['risk_score'].max():.1f}"
                )

            for _, row in to_save.iterrows():
                # Check if already exists
                existing = self.db.query(SearchTermNegativeKeywordRecommendation).filter(
                    SearchTermNegativeKeywordRecommendation.search_term == row['search_term'],
                    SearchTermNegativeKeywordRecommendation.campaign_id == int(row['campaign_id']),
                    SearchTermNegativeKeywordRecommendation.status == 'pending'
                ).first()

                if not existing:
                    # Create new recommendation. organization_id was
                    # dropped on the floor by the previous version of this
                    # method; see save_keyword_opportunities for the full
                    # diagnosis. Fixed 2026-05-14.
                    rec = SearchTermNegativeKeywordRecommendation(
                        organization_id=self.organization_id,
                        search_term=row['search_term'],
                        campaign_id=int(row['campaign_id']),
                        campaign_name=row['campaign_name'],
                        risk_score=float(row['risk_score']),
                        confidence=float(row['confidence']),
                        clicks=int(row['clicks']),
                        cost=float(row['cost']),
                        conversions=int(row['conversions']),
                        reason=row['reason'],
                        recommended_match_type=row['recommended_match_type'],
                        estimated_monthly_savings=float(row['estimated_monthly_savings']),
                        status='pending',
                        created_at=datetime.now()
                    )
                    self.db.add(rec)
                    saved_count += 1

            self.db.commit()
            logger.info(f"Saved {saved_count} negative keyword recommendations (of {len(to_save)} above threshold, {len(negatives_df)} scored)")
            return saved_count

        except Exception as e:
            logger.error(f"Error saving negative keywords: {e}")
            self.db.rollback()
            raise
