"""
Recommendation Enhancer

Enhances AI recommendations to be more specific and actionable.
"""

import re
from typing import List, Dict, Optional

class RecommendationEnhancer:
    """Enhances recommendations with specific details from data"""

    @staticmethod
    def enhance_recommendation(recommendation: str, data_context: Dict) -> str:
        """
        Enhance a recommendation with specific data points.

        Args:
            recommendation: The original recommendation text
            data_context: Dictionary containing campaign data like keywords, costs, etc.

        Returns:
            Enhanced recommendation with specific details
        """
        enhanced = recommendation

        # If recommendation mentions "underperformers" or "keywords", add specifics
        if 'underperformer' in recommendation.lower() or 'keyword' in recommendation.lower():
            # Extract underperforming keywords from context
            if 'underperforming_keywords' in data_context:
                keywords = data_context['underperforming_keywords'][:5]  # Top 5
                if keywords:
                    keyword_list = ', '.join([f'[{kw["keyword"]}]' for kw in keywords])
                    costs = ', '.join([f'${kw["cost"]:.2f}' for kw in keywords])

                    # Replace vague references with specifics
                    enhanced = re.sub(
                        r'(?:the\s+)?(?:top\s+)?(\d+)?(?:\s+major)?\s+underperformers?',
                        f'these specific keywords: {keyword_list} (wasted {costs})',
                        enhanced,
                        flags=re.IGNORECASE
                    )

            # Also handle phrases like "bottom 10 keywords" or "5 keywords"
            pattern = r'(?:bottom\s+)?(?:top\s+)?(\d+)?\s+keywords?(?:\s+immediately)?'
            if re.search(pattern, recommendation.lower()):
                # Try to extract specific keyword names from the context
                if 'keywords_to_pause' in data_context:
                    kw_list = data_context['keywords_to_pause'][:10]
                    if kw_list:
                        specific_keywords = ', '.join([f'[{kw}]' for kw in kw_list])
                        enhanced = re.sub(
                            pattern,
                            f'these keywords: {specific_keywords}',
                            enhanced,
                            flags=re.IGNORECASE
                        )

        # If recommendation mentions budget amounts, be specific
        if 'budget' in recommendation.lower() and 'increase' in recommendation.lower():
            if 'recommended_budget' in data_context:
                amount = data_context['recommended_budget']
                enhanced = re.sub(
                    r'increase\s+budget',
                    f'increase budget to ${amount:.2f}',
                    enhanced,
                    flags=re.IGNORECASE
                )

        # Add specific campaign name if missing
        if 'campaign_name' in data_context and data_context['campaign_name'] not in enhanced:
            enhanced = f"{enhanced} for {data_context['campaign_name']}"

        return enhanced

    @staticmethod
    def extract_specific_actions(ai_response: str, campaign_data: Dict) -> List[Dict]:
        """
        Extract and enhance specific actionable recommendations from AI response.

        Args:
            ai_response: The full AI response text
            campaign_data: Campaign performance data

        Returns:
            List of enhanced recommendation dictionaries
        """
        recommendations = []

        # Look for common recommendation patterns
        patterns = [
            (r'pause.*?keywords?.*?(?:like|including|such as)\s+([^.]+)', 'pause_keyword'),
            (r'increase.*?budget.*?for\s+\[([^\]]+)\]', 'scale_budget'),
            (r'reduce.*?bids?.*?on\s+([^.]+)', 'bid_adjustment'),
            (r'investigate.*?why\s+([^.]+)', 'investigation'),
        ]

        for pattern, rec_type in patterns:
            matches = re.finditer(pattern, ai_response, re.IGNORECASE)
            for match in matches:
                detail = match.group(1) if match.lastindex else match.group(0)
                recommendations.append({
                    'type': rec_type,
                    'detail': detail.strip(),
                    'full_text': match.group(0)
                })

        return recommendations

    @staticmethod
    def format_specific_recommendation(rec_type: str, details: Dict) -> str:
        """
        Format a recommendation with specific details.

        Args:
            rec_type: Type of recommendation
            details: Specific details to include

        Returns:
            Formatted recommendation text
        """
        templates = {
            'pause_keyword': "Pause these keywords immediately: {keywords} - they've spent ${total_cost:.2f} with {conversions} conversions",
            'scale_budget': "Increase budget by ${amount:.2f} for [{keyword}] - currently at ${current:.2f} with {performance}",
            'bid_adjustment': "Reduce bids by {percentage}% on: {keywords} - current CPC ${cpc:.2f} is {comparison} average",
            'investigation': "Investigate landing page issues for: {keywords} - {clicks} clicks but only {conversions} conversions ({rate:.1f}% conversion rate)",
        }

        template = templates.get(rec_type, "Take action on: {details}")

        try:
            return template.format(**details)
        except:
            return f"{rec_type}: {details.get('keywords', 'See details')}"