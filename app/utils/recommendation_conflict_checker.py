"""
Recommendation Conflict Detection

Prevents duplicate or conflicting recommendations by checking recent recommendation history.
For example, don't recommend pausing a keyword that was already paused in the last 30 days.
"""
from datetime import datetime, timedelta
from typing import Optional, List, Dict, Tuple
from loguru import logger
from sqlalchemy.orm import Session
from sqlalchemy import and_, text

from app.models.recommendation_feedback import RecommendationFeedback


class RecommendationConflictChecker:
    """
    Checks for conflicting or duplicate recommendations.

    Prevents:
    - Recommending to pause a keyword that's already paused
    - Recommending to scale a campaign that's already been scaled recently
    - Conflicting actions on the same entity within the lookback period
    """

    # Lookback period for checking conflicts
    DEFAULT_LOOKBACK_DAYS = 30

    # Map recommendation types to their conflicting types
    CONFLICTING_RECOMMENDATIONS = {
        'Pause Keyword': ['Pause Keyword', 'Scale Campaign'],  # Don't pause if already scaled
        'Scale Campaign': ['Pause Keyword'],  # Don't scale if paused
        'Budget Adjustment': ['Budget Adjustment'],  # Don't adjust budget twice
        'Bid Adjustment': ['Bid Adjustment'],  # Don't adjust bids twice
        'Add Keywords': ['Add Keywords'],  # Don't add same keywords twice
        'Negative Keywords': ['Negative Keywords'],  # Don't add same negatives twice
    }

    @staticmethod
    def get_recent_recommendations(
        db: Session,
        user_id: int,
        campaign_id: int,
        lookback_days: int = DEFAULT_LOOKBACK_DAYS,
        exclude_status: Optional[List[str]] = None
    ) -> List[RecommendationFeedback]:
        """
        Get recent recommendations for a user and campaign.

        Args:
            db: Database session
            user_id: User ID
            campaign_id: Campaign ID
            lookback_days: How many days back to look
            exclude_status: List of statuses to exclude (default: 'rejected')

        Returns:
            List of recent recommendations
        """
        if exclude_status is None:
            exclude_status = ['rejected']

        start_date = datetime.utcnow() - timedelta(days=lookback_days)

        query = db.query(RecommendationFeedback).filter(
            and_(
                RecommendationFeedback.user_id == user_id,
                RecommendationFeedback.campaign_id == campaign_id,
                RecommendationFeedback.created_at >= start_date,
                ~RecommendationFeedback.feedback_status.in_(exclude_status)
            )
        )

        return query.all()

    @staticmethod
    def has_recent_action(
        db: Session,
        user_id: int,
        campaign_id: int,
        recommendation_type: str,
        keyword: Optional[str] = None,
        lookback_days: int = DEFAULT_LOOKBACK_DAYS
    ) -> bool:
        """
        Check if a similar action was taken recently.

        Args:
            db: Database session
            user_id: User ID
            campaign_id: Campaign ID
            recommendation_type: Type of recommendation to check
            keyword: Optional keyword to match (for keyword-level actions)
            lookback_days: Lookback period in days

        Returns:
            True if a similar recent action exists
        """
        recent = RecommendationConflictChecker.get_recent_recommendations(
            db, user_id, campaign_id, lookback_days
        )

        # Get conflicting types for this recommendation
        conflicting_types = RecommendationConflictChecker.CONFLICTING_RECOMMENDATIONS.get(
            recommendation_type, [recommendation_type]
        )

        for rec in recent:
            # Check if recommendation type conflicts
            if rec.recommendation_type not in conflicting_types:
                continue

            # For keyword-level checks, match the keyword in recommendation data
            if keyword:
                rec_data = rec.recommendation_data or {}
                rec_keywords = rec_data.get('keywords', [])

                # Check if keyword appears in recommendation data
                if isinstance(rec_keywords, list):
                    if any(kw.lower() == keyword.lower() for kw in rec_keywords):
                        return True
                elif isinstance(rec_keywords, str):
                    if rec_keywords.lower() == keyword.lower():
                        return True

                # Also check recommendation_text for keyword mentions
                if keyword.lower() in rec.recommendation_text.lower():
                    return True
            else:
                # Campaign-level check - any conflicting type matches
                return True

        return False

    @staticmethod
    def check_conflicts(
        db: Session,
        user_id: int,
        campaign_id: int,
        recommendation_type: str,
        recommendation_text: str,
        recommendation_data: Optional[Dict] = None,
        lookback_days: int = DEFAULT_LOOKBACK_DAYS,
        check_google_ads: bool = True,
        organization_id: Optional[str] = None,
    ) -> Dict:
        """
        Check for conflicts with a proposed recommendation.

        Args:
            db: Database session
            user_id: User ID
            campaign_id: Campaign ID
            recommendation_type: Type of recommendation
            recommendation_text: Text of recommendation
            recommendation_data: Structured data with keywords, amounts, etc.
            lookback_days: Lookback period in days
            check_google_ads: Whether to check Google Ads for actual status (default: True)
            organization_id: Pass to short-circuit Google Ads checks for demo orgs

        Returns:
            Dictionary with:
            - has_conflict: Boolean
            - conflicts: List of conflicting recommendations
            - severity: 'none', 'low', 'medium', 'high'
            - message: Human-readable message
            - google_ads_conflict: Dict with Google Ads status check result (if applicable)
            - recommendations: List of conflicting recommendation details
        """
        conflicts = []
        google_ads_conflict = None
        recent = RecommendationConflictChecker.get_recent_recommendations(
            db, user_id, campaign_id, lookback_days
        )

        # Get conflicting types
        conflicting_types = RecommendationConflictChecker.CONFLICTING_RECOMMENDATIONS.get(
            recommendation_type, [recommendation_type]
        )

        # Extract keywords from recommendation data
        keywords = RecommendationConflictChecker._extract_keywords(
            recommendation_text, recommendation_data
        )

        # Check Google Ads for actual keyword status (for pause/bid adjustment recommendations)
        if check_google_ads and keywords and recommendation_type in ['Pause Keyword', 'Bid Adjustment']:
            google_ads_conflict = RecommendationConflictChecker._check_google_ads_status(
                recommendation_type, keywords, organization_id=organization_id
            )
            if google_ads_conflict and google_ads_conflict.get('has_conflict'):
                # Add Google Ads conflict to conflicts list
                # Mark severity as 'high' for Google Ads conflicts since they're blocking the recommendation
                conflicts.append({
                    'id': None,
                    'type': 'Google Ads Status',
                    'text': google_ads_conflict.get('message', ''),
                    'status': 'active',
                    'created_at': None,
                    'days_ago': 0,
                    'matching_keywords': google_ads_conflict.get('keywords', []),
                    'source': 'google_ads'
                })

        for rec in recent:
            # Check type conflict
            if rec.recommendation_type not in conflicting_types:
                continue

            # For keyword-level actions, check if keywords match
            conflict = False
            matching_keywords = []

            if keywords:
                rec_text_lower = rec.recommendation_text.lower()
                for kw in keywords:
                    if kw.lower() in rec_text_lower:
                        conflict = True
                        matching_keywords.append(kw)
            else:
                # Campaign-level action
                conflict = True

            if conflict:
                conflicts.append({
                    'id': rec.id,
                    'type': rec.recommendation_type,
                    'text': rec.recommendation_text,
                    'status': rec.feedback_status,
                    'created_at': rec.created_at.isoformat(),
                    'days_ago': (datetime.utcnow() - rec.created_at).days,
                    'matching_keywords': matching_keywords
                })

        # Determine severity
        severity = RecommendationConflictChecker._calculate_severity(conflicts)

        # Generate message
        message = RecommendationConflictChecker._generate_message(
            recommendation_type, conflicts, severity
        )

        return {
            'has_conflict': len(conflicts) > 0,
            'conflicts': conflicts,
            'severity': severity,
            'message': message,
            'recommendation_count': len(conflicts),
            'lookback_days': lookback_days,
            'google_ads_conflict': google_ads_conflict
        }

    @staticmethod
    def _check_google_ads_status(
        recommendation_type: str,
        keywords: List[str],
        organization_id: Optional[str] = None,
    ) -> Optional[Dict]:
        """
        Check Google Ads for actual keyword status.

        Args:
            recommendation_type: Type of recommendation (e.g., 'Pause Keyword')
            keywords: List of keywords to check
            organization_id: Pass to short-circuit for demo orgs

        Returns:
            Dict with conflict info or None if no conflict
        """
        try:
            from app.services.google_ads_service import GoogleAdsService

            if recommendation_type == 'Pause Keyword':
                # Check if keywords are already paused
                paused_keywords = []
                for keyword in keywords:
                    is_paused = GoogleAdsService.is_keyword_paused(
                        keyword, organization_id=organization_id
                    )
                    if is_paused is True:
                        paused_keywords.append(keyword)

                if paused_keywords:
                    return {
                        'has_conflict': True,
                        'keywords': paused_keywords,
                        'message': f"These keywords are already paused in Google Ads: {', '.join(paused_keywords)}"
                    }

            elif recommendation_type == 'Bid Adjustment':
                # Check if keywords exist in Google Ads
                not_found = []
                for keyword in keywords:
                    status = GoogleAdsService.get_keyword_status(
                        keyword, organization_id=organization_id
                    )
                    if status is None:
                        not_found.append(keyword)

                if not_found:
                    return {
                        'has_conflict': True,
                        'keywords': not_found,
                        'message': f"These keywords were not found in Google Ads: {', '.join(not_found)}"
                    }

        except Exception as e:
            logger.warning(f"Error checking Google Ads status: {e}")

        return None

    @staticmethod
    def _extract_keywords(
        recommendation_text: str,
        recommendation_data: Optional[Dict] = None
    ) -> List[str]:
        """
        Extract keywords from recommendation text and data.

        Args:
            recommendation_text: The recommendation text
            recommendation_data: Structured recommendation data

        Returns:
            List of keywords mentioned
        """
        keywords = []

        # Try to extract from recommendation_data first
        if recommendation_data:
            if isinstance(recommendation_data, dict):
                # Check for keywords field
                if 'keywords' in recommendation_data:
                    kw_value = recommendation_data['keywords']
                    if isinstance(kw_value, list):
                        keywords.extend(kw_value)
                    else:
                        keywords.append(str(kw_value))

                # Check for keyword field (singular)
                if 'keyword' in recommendation_data:
                    keywords.append(str(recommendation_data['keyword']))

        # Extract from brackets [keyword] format
        import re
        bracketed = re.findall(r'\[([^\]]+)\]', recommendation_text)
        keywords.extend(bracketed)

        # Remove duplicates and clean
        keywords = list(set(kw.strip() for kw in keywords if kw.strip()))

        return keywords

    @staticmethod
    def _calculate_severity(conflicts: List[Dict]) -> str:
        """
        Calculate severity based on conflicts.

        Args:
            conflicts: List of conflicts

        Returns:
            'none', 'low', 'medium', or 'high'
        """
        if not conflicts:
            return 'none'

        # Google Ads conflicts are always high severity (they're real-time, not historical)
        if any(c.get('source') == 'google_ads' for c in conflicts):
            return 'high'

        if len(conflicts) > 2:
            return 'high'

        # Check if any are recent (< 7 days)
        recent_count = sum(1 for c in conflicts if c['days_ago'] <= 7)
        if recent_count > 0:
            return 'high'

        # Check status of conflicting recommendations
        implemented = sum(1 for c in conflicts if c['status'] == 'implemented')
        if implemented > 0:
            return 'medium'

        # Pending or measuring
        if len(conflicts) > 1:
            return 'medium'

        return 'low'

    @staticmethod
    def _generate_message(
        recommendation_type: str,
        conflicts: List[Dict],
        severity: str
    ) -> str:
        """
        Generate human-readable message about conflicts.

        Args:
            recommendation_type: Type of recommendation
            conflicts: List of conflicts
            severity: Calculated severity

        Returns:
            Message string
        """
        if not conflicts:
            return 'No conflicts found'

        if len(conflicts) == 1:
            conflict = conflicts[0]
            days = conflict['days_ago']
            status = conflict['status']
            return (
                f"Similar recommendation ({conflict['type']}) was {status} "
                f"{days} days ago. Consider if this action is still needed."
            )
        else:
            return (
                f"Found {len(conflicts)} conflicting recommendations in the last 30 days. "
                f"This recommendation may be redundant or conflicting with recent actions."
            )

    @staticmethod
    def should_filter_recommendation(
        db: Session,
        user_id: int,
        campaign_id: int,
        recommendation_type: str,
        recommendation_text: str,
        recommendation_data: Optional[Dict] = None,
        min_severity: str = 'medium',
        organization_id: Optional[str] = None,
    ) -> Tuple[bool, Optional[str]]:
        """
        Determine if a recommendation should be filtered out (not shown to user).

        Args:
            db: Database session
            user_id: User ID
            campaign_id: Campaign ID
            recommendation_type: Type of recommendation
            recommendation_text: Text of recommendation
            recommendation_data: Structured data
            min_severity: Only filter if severity >= this level

        Returns:
            Tuple of (should_filter, reason)
            - should_filter: True if recommendation should be filtered
            - reason: String explaining why it was filtered
        """
        severity_levels = {'none': 0, 'low': 1, 'medium': 2, 'high': 3}
        min_level = severity_levels.get(min_severity, 2)

        result = RecommendationConflictChecker.check_conflicts(
            db, user_id, campaign_id, recommendation_type,
            recommendation_text, recommendation_data,
            organization_id=organization_id,
        )

        if result['severity'] == 'none':
            return False, None

        current_level = severity_levels.get(result['severity'], 0)

        if current_level >= min_level:
            return True, result['message']

        return False, None


def has_conflicting_recommendation(
    db: Session,
    user_id: int,
    campaign_id: int,
    recommendation_type: str,
    recommendation_text: str,
    recommendation_data: Optional[Dict] = None,
    organization_id: Optional[str] = None,
) -> bool:
    """
    Quick helper to check if a recommendation has conflicts.

    Args:
        db: Database session
        user_id: User ID
        campaign_id: Campaign ID
        recommendation_type: Type of recommendation
        recommendation_text: Text of recommendation
        recommendation_data: Structured recommendation data
        organization_id: Pass to short-circuit Google Ads checks for demo orgs

    Returns:
        True if conflicts exist
    """
    result = RecommendationConflictChecker.check_conflicts(
        db, user_id, campaign_id, recommendation_type,
        recommendation_text, recommendation_data,
        organization_id=organization_id,
    )
    return result['has_conflict']
