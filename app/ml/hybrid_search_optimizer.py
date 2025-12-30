"""
Hybrid Search Term Optimizer

Combines algorithmic scoring with intelligent business rules and intent classification
to provide more accurate negative keyword recommendations.

Features:
1. Intent classification (informational, job seeker, location-based, etc.)
2. Variant detection (same term across different match types)
3. Business rules engine (category-specific thresholds)
4. Context-aware decision logic (keeps high-intent terms even if underperforming)
5. Decision explanations (why each term should be blocked, monitored, or kept)
"""

import pandas as pd
import numpy as np
from enum import Enum
from typing import Dict, List, Optional, Tuple
from dataclasses import dataclass
from loguru import logger


class IntentCategory(str, Enum):
    """Intent categories for search terms"""
    INFORMATIONAL = "informational"  # Research phase, not ready to buy
    JOB_SEEKER = "job_seeker"  # Job hunting, not patient seeking
    LOCATION_BASED = "location_based"  # Strong intent, high conversion
    WRONG_SERVICE = "wrong_service"  # Service mismatch
    DIY_SOLUTIONS = "diy_solutions"  # At-home, DIY, online only
    FINANCIAL = "financial"  # Insurance/payment focused only
    COMPETITOR = "competitor"  # Competitor research
    LOW_QUALITY = "low_quality"  # Cheap, discount, poor quality signals
    GENERIC = "generic"  # No clear intent signal


class Decision(str, Enum):
    """Decision on whether to block, monitor, or keep a term"""
    BLOCK = "block"  # Strong signal to block as negative keyword
    MONITOR = "monitor"  # Underperforming but keep watch
    KEEP = "keep"  # Good performer, keep it


@dataclass
class TermAnalysis:
    """Analysis result for a single search term"""
    search_term: str
    intent: IntentCategory
    risk_score: float
    confidence: float
    conversions: int
    clicks: int
    cost: float
    decision: Decision
    reason: str
    estimated_monthly_savings: float
    recommended_match_type: str
    variant_group: Optional[str] = None
    best_variant: Optional[str] = None


class IntentClassifier:
    """Classifies search terms by intent category"""

    # Intent keyword signals
    INFORMATIONAL_KEYWORDS = {
        'what is', 'how much', 'how long', 'how does', 'what does',
        'definition', 'meaning', 'difference', 'types of', 'best',
        'reviews', 'ratings', 'compare', 'comparison', 'guide',
        'article', 'blog', 'pdf', 'video', 'documentary',
        'youtube', 'reddit', 'quora', 'wikipedia'
    }

    JOB_KEYWORDS = {
        'jobs', 'careers', 'employment', 'hiring', 'salary',
        'work at', 'apply', 'counselor jobs', 'therapist positions',
        'become a', 'training programs', 'certification', 'license',
        'recruiter', 'recruitement'
    }

    LOCATION_KEYWORDS = {
        'near me', 'local', 'in my area', 'nearby', 'close to me'
    }

    WRONG_SERVICE_KEYWORDS = {
        'detox only', 'outpatient only', 'sober living',
        'halfway house', 'transitional housing', 'intervention',
        'court ordered', 'mandated', 'luxury rehab', 'executive rehab',
        'celebrity rehab'
    }

    DIY_KEYWORDS = {
        'at home', 'home remedies', 'do it yourself', 'diy',
        'self help', 'online only', 'virtual only', 'app',
        'free programs', 'no cost', 'cheap'
    }

    FINANCIAL_KEYWORDS = {
        'insurance coverage', 'does insurance cover', 'payment plans',
        'financial aid', 'scholarships', 'grants', 'pay later',
        'financing'
    }

    COMPETITOR_KEYWORDS = {
        'vs', 'better than', 'alternative to', 'instead of',
        'hazelden', 'promises', 'betty ford', 'century',
        'promises malibu', 'meadows', 'hazelden betty ford'
    }

    LOW_QUALITY_KEYWORDS = {
        'cheap', 'cheapest', 'discount', 'coupon', 'free',
        'images', 'pictures', 'photos', 'gallery'
    }

    def classify(self, search_term: str) -> IntentCategory:
        """Classify a search term into an intent category"""
        term_lower = search_term.lower()

        # Check each category in priority order
        if self._matches_keywords(term_lower, self.INFORMATIONAL_KEYWORDS):
            return IntentCategory.INFORMATIONAL

        if self._matches_keywords(term_lower, self.JOB_KEYWORDS):
            return IntentCategory.JOB_SEEKER

        if self._matches_keywords(term_lower, self.COMPETITOR_KEYWORDS):
            return IntentCategory.COMPETITOR

        if self._matches_keywords(term_lower, self.WRONG_SERVICE_KEYWORDS):
            return IntentCategory.WRONG_SERVICE

        if self._matches_keywords(term_lower, self.DIY_KEYWORDS):
            return IntentCategory.DIY_SOLUTIONS

        if self._matches_keywords(term_lower, self.FINANCIAL_KEYWORDS):
            return IntentCategory.FINANCIAL

        if self._matches_keywords(term_lower, self.LOW_QUALITY_KEYWORDS):
            return IntentCategory.LOW_QUALITY

        if self._matches_keywords(term_lower, self.LOCATION_KEYWORDS):
            return IntentCategory.LOCATION_BASED

        return IntentCategory.GENERIC

    def _matches_keywords(self, term_lower: str, keywords: set) -> bool:
        """Check if term contains any of the keywords"""
        return any(keyword in term_lower for keyword in keywords)


class VariantDetector:
    """Detects and compares variants of the same search term"""

    def find_variants(self, search_term: str, df: pd.DataFrame) -> List[pd.Series]:
        """Find all variants of a search term (different match types, word order, etc.)"""
        term_lower = search_term.lower()
        variants = []

        # Exact match
        exact = df[df['search_term'].str.lower() == term_lower]
        if len(exact) > 0:
            variants.extend(exact.to_dict('records'))

        # Word variations (same words, different order)
        term_words = set(term_lower.split())
        for _, row in df.iterrows():
            row_words = set(str(row['search_term']).lower().split())
            if term_words == row_words and len(variants) < 10:  # Limit to 10 variants
                if row['search_term'].lower() != term_lower:
                    variants.append(row)

        return variants

    def get_variant_group(self, search_term: str, df: pd.DataFrame) -> str:
        """Create a canonical variant group name"""
        words = sorted(search_term.lower().split())
        return ' '.join(words)


class BusinessRulesEngine:
    """Applies business rules to make context-aware decisions"""

    def __init__(self, intent_classifier: IntentClassifier):
        self.classifier = intent_classifier

    def decide(
        self,
        term: str,
        risk_score: float,
        confidence: float,
        conversions: int,
        clicks: int,
        has_converting_variants: bool = False
    ) -> Tuple[Decision, str]:
        """
        Make a decision on whether to block, monitor, or keep a term.

        Returns: (Decision, Reason)
        """
        intent = self.classifier.classify(term)

        # RULE 1: Informational intent always block (low conversion probability)
        if intent == IntentCategory.INFORMATIONAL:
            return Decision.BLOCK, f"Informational intent ({intent.value}) - research phase, not ready to convert"

        # RULE 2: Job seeker always block (wrong audience)
        if intent == IntentCategory.JOB_SEEKER:
            return Decision.BLOCK, f"Job seeker audience - wrong intent ({intent.value})"

        # RULE 3: Competitor research always block
        if intent == IntentCategory.COMPETITOR:
            return Decision.BLOCK, f"Competitor research intent - comparing alternatives instead of seeking service"

        # RULE 4: Wrong service match block
        if intent == IntentCategory.WRONG_SERVICE:
            return Decision.BLOCK, f"Wrong service type ({intent.value}) - mismatched expectations"

        # RULE 5: DIY solutions block
        if intent == IntentCategory.DIY_SOLUTIONS:
            return Decision.BLOCK, f"DIY/Online solutions intent - not seeking facility-based treatment"

        # RULE 6: Financial-only queries block (unless strong conversion signal)
        if intent == IntentCategory.FINANCIAL and conversions == 0:
            return Decision.BLOCK, f"Financial/Insurance only query - tire-kicker traffic"

        # RULE 7: Low quality traffic block
        if intent == IntentCategory.LOW_QUALITY:
            return Decision.BLOCK, f"Low quality traffic signal - budget conscious keywords"

        # RULE 8: Location-based terms (high intent) - more lenient thresholds
        if intent == IntentCategory.LOCATION_BASED:
            if conversions > 0:
                return Decision.KEEP, f"Location-based with {int(conversions)} conversions - high intent term"
            if risk_score >= 90:
                return Decision.BLOCK, f"Location-based but extremely poor performance (risk: {risk_score:.0f})"
            if risk_score >= 70:
                return Decision.MONITOR, f"Location-based underperforming - monitor before blocking"
            return Decision.KEEP, f"Location-based high-intent term - keep despite low volume"

        # RULE 9: Variants - keep if best variant converts well
        if has_converting_variants and conversions == 0 and clicks < 20:
            return Decision.MONITOR, f"Zero conversions but better variant exists - monitor this variant"

        # RULE 10: Generic terms with zero conversions and high clicks
        if conversions == 0 and clicks >= 15:
            return Decision.BLOCK, f"Zero conversions with {int(clicks)} clicks - clear waste"

        # RULE 11: Zero conversions, low clicks - monitor
        if conversions == 0 and clicks < 5:
            return Decision.MONITOR, f"Very low volume - insufficient data to block"

        # RULE 12: Very high risk score
        if risk_score >= 80:
            return Decision.BLOCK, f"Very high risk score ({risk_score:.0f}) - poor performance"

        # RULE 13: High risk, medium volume
        if risk_score >= 65 and clicks >= 10:
            return Decision.BLOCK, f"High risk score ({risk_score:.0f}) with consistent underperformance"

        # RULE 14: Default - keep if any conversion signal
        if conversions > 0:
            return Decision.KEEP, f"Converting term with {int(conversions)} conversions - keep it"

        # RULE 15: Low risk, low volume
        if risk_score < 50:
            return Decision.KEEP, f"Low risk score ({risk_score:.0f}) - insufficient signal to block"

        return Decision.MONITOR, f"Unclear signal - monitor performance"


class HybridSearchTermOptimizer:
    """
    Hybrid optimizer combining algorithmic scoring with intent classification
    and business rules for smarter negative keyword recommendations.
    """

    def __init__(self, lookback_days: int = 30):
        self.lookback_days = lookback_days
        self.intent_classifier = IntentClassifier()
        self.variant_detector = VariantDetector()
        self.rules_engine = BusinessRulesEngine(self.intent_classifier)
        logger.info("HybridSearchTermOptimizer initialized")

    def analyze_terms(self, df: pd.DataFrame) -> List[TermAnalysis]:
        """
        Analyze search terms and return recommendations.

        Args:
            df: DataFrame with columns: search_term, clicks, conversions, cost, days_appeared, etc.

        Returns:
            List of TermAnalysis objects with decisions
        """
        if len(df) == 0:
            logger.warning("No search terms to analyze")
            return []

        # Convert to float
        for col in ['clicks', 'conversions', 'cost', 'days_appeared']:
            if col in df.columns:
                df[col] = pd.to_numeric(df[col], errors='coerce').fillna(0)

        # IMPORTANT: Detect actual days of data (not calendar days)
        # The data may have duplicates/multiple records per day, so use days_appeared
        actual_days = df['days_appeared'].max() if 'days_appeared' in df.columns else self.lookback_days
        actual_days = max(actual_days, 1)  # Avoid division by zero

        logger.info(f"Actual data period: {actual_days} days (calendar lookback: {self.lookback_days} days)")

        # Calculate metrics
        df['conversion_rate'] = (df['conversions'] / df['clicks']).fillna(0).clip(0, 1)
        df['cpa'] = df['cost'] / df['conversions'].replace(0, 1)
        df['cpa'] = df['cpa'].replace([np.inf, -np.inf], 100)

        # Calculate algorithmic risk score
        df['risk_score'] = self._calculate_risk_score(df)

        # Calculate confidence
        max_clicks = df['clicks'].max() if df['clicks'].max() > 0 else 1
        df['confidence'] = (
            (df['days_appeared'] / actual_days) * 100 * 0.6 +
            (df['clicks'] / max_clicks) * 100 * 0.4
        ).clip(0, 100)

        # Calculate monthly savings projection - SCALE BY ACTUAL DAYS, NOT CALENDAR DAYS
        # If data spans 19 days, project to full month: (cost / 19) * 30
        df['estimated_monthly_savings'] = (df['cost'] / actual_days) * 30

        # Recommend match type for negatives
        df['recommended_match_type'] = df.apply(self._recommend_negative_match_type, axis=1)

        # Classify intent for each term
        df['intent'] = df['search_term'].apply(lambda x: self.intent_classifier.classify(x).value)

        # Find variant groups
        df['variant_group'] = df['search_term'].apply(
            lambda x: self.variant_detector.get_variant_group(x, df)
        )

        # Apply business rules and make decisions
        results = []
        for _, row in df.iterrows():
            # Check for converting variants
            variants = self.variant_detector.find_variants(row['search_term'], df)
            has_converting_variants = any(v.get('conversions', 0) > 0 for v in variants if v.get('search_term') != row['search_term'])

            decision, reason = self.rules_engine.decide(
                term=row['search_term'],
                risk_score=row['risk_score'],
                confidence=row['confidence'],
                conversions=int(row['conversions']),
                clicks=int(row['clicks']),
                has_converting_variants=has_converting_variants
            )

            # Get best variant for reference
            best_variant = None
            if len(variants) > 1:
                best = max(variants, key=lambda v: v.get('conversions', 0))
                if best['search_term'] != row['search_term']:
                    best_variant = best['search_term']

            results.append(TermAnalysis(
                search_term=row['search_term'],
                intent=IntentCategory(row['intent']),
                risk_score=row['risk_score'],
                confidence=row['confidence'],
                conversions=int(row['conversions']),
                clicks=int(row['clicks']),
                cost=row['cost'],
                decision=decision,
                reason=reason,
                estimated_monthly_savings=row['estimated_monthly_savings'],
                recommended_match_type=row['recommended_match_type'],
                variant_group=row['variant_group'],
                best_variant=best_variant
            ))

        return results

    def _calculate_risk_score(self, df: pd.DataFrame) -> pd.Series:
        """Calculate algorithmic risk score"""
        # Get benchmarks
        avg_cpa = df['cpa'].median() if len(df) > 0 else 100
        avg_cpc = df['cost'].sum() / df['clicks'].sum() if df['clicks'].sum() > 0 else 2.0

        # Calculate components
        zero_conv_score = (df['conversions'] == 0).astype(float) * 100
        high_cpa_score = (df['cpa'] / avg_cpa).clip(0, 100) * 50
        expected_cost = df['clicks'] * avg_cpc
        expected_cost = expected_cost.replace(0, 1)
        cost_waste_score = (df['cost'] / expected_cost).clip(0, 100) * 50

        # Intent mismatch score (from search term analysis)
        intent_mismatch_score = df['search_term'].apply(self._score_intent_mismatch)

        # Weighted risk score
        risk_score = (
            zero_conv_score * 0.40 +
            high_cpa_score * 0.30 +
            cost_waste_score * 0.20 +
            intent_mismatch_score * 0.10
        )

        return risk_score

    def _score_intent_mismatch(self, term: str) -> float:
        """Score intent mismatch for algorithmic scoring"""
        term_lower = str(term).lower()
        score = 0.0

        if 'job' in term_lower or 'career' in term_lower or 'work' in term_lower:
            score += 30
        if 'free' in term_lower or 'cheap' in term_lower:
            score += 20
        if 'review' in term_lower or 'comparison' in term_lower:
            score += 15

        return min(100, score)

    def _recommend_negative_match_type(self, row) -> str:
        """Recommend negative match type for blocking"""
        clicks = row['clicks']

        if clicks >= 15:
            return 'Broad'
        if clicks < 5:
            return 'Exact'
        return 'Phrase'

    def get_recommendations(
        self,
        analyses: List[TermAnalysis],
        decision_type: Decision = Decision.BLOCK,
        limit: int = 20
    ) -> List[TermAnalysis]:
        """Get top N recommendations of a specific type"""
        filtered = [a for a in analyses if a.decision == decision_type]
        filtered.sort(key=lambda x: (x.risk_score if decision_type == Decision.BLOCK else -x.cost), reverse=True)
        return filtered[:limit]

    def summarize(self, analyses: List[TermAnalysis]) -> Dict:
        """Generate summary statistics"""
        block_terms = [a for a in analyses if a.decision == Decision.BLOCK]
        monitor_terms = [a for a in analyses if a.decision == Decision.MONITOR]
        keep_terms = [a for a in analyses if a.decision == Decision.KEEP]

        return {
            'total_terms': len(analyses),
            'block_count': len(block_terms),
            'monitor_count': len(monitor_terms),
            'keep_count': len(keep_terms),
            'block_cost': sum(a.cost for a in block_terms),
            'block_monthly_savings': sum(a.estimated_monthly_savings for a in block_terms),
            'monitor_cost': sum(a.cost for a in monitor_terms),
            'keep_cost': sum(a.cost for a in keep_terms),
            'by_intent': self._summarize_by_intent(analyses),
            'by_decision': {
                'block': len(block_terms),
                'monitor': len(monitor_terms),
                'keep': len(keep_terms)
            }
        }

    def _summarize_by_intent(self, analyses: List[TermAnalysis]) -> Dict:
        """Summarize by intent category"""
        by_intent = {}
        for analysis in analyses:
            intent = analysis.intent.value
            if intent not in by_intent:
                by_intent[intent] = {'count': 0, 'block': 0, 'monitor': 0, 'keep': 0}
            by_intent[intent]['count'] += 1
            by_intent[intent][analysis.decision.value] += 1
        return by_intent
