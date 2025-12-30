"""
Ad Group Cost Categorization Logic

Categorizes ad groups based on cost thresholds to determine if they're providing good value.
"""
from typing import Dict, Optional, Tuple
from loguru import logger


class AdGroupCostCategorizer:
    """
    Categorizes ad groups based on their cost metrics.

    Cost thresholds:
    - <= $500: "Good Lead Cost"
    - <= $2,500: "Good VOB Cost"
    - <= $10,000: "Good Admit Cost"
    - > $10,000: "Too Expensive"
    """

    # Cost thresholds in dollars
    LEAD_COST_THRESHOLD = 500
    VOB_COST_THRESHOLD = 2500
    ADMIT_COST_THRESHOLD = 10000

    @staticmethod
    def categorize_by_cost(cost: float) -> str:
        """
        Categorize an ad group based on its cost.

        Args:
            cost: Cost in dollars (should be total cost or cost per lead/conversion)

        Returns:
            Category string: "Good Lead Cost", "Good VOB Cost", "Good Admit Cost", or "Too Expensive"
        """
        if cost <= AdGroupCostCategorizer.LEAD_COST_THRESHOLD:
            return "Good Lead Cost"
        elif cost <= AdGroupCostCategorizer.VOB_COST_THRESHOLD:
            return "Good VOB Cost"
        elif cost <= AdGroupCostCategorizer.ADMIT_COST_THRESHOLD:
            return "Good Admit Cost"
        else:
            return "Too Expensive"

    @staticmethod
    def get_category_with_details(cost: float) -> Dict[str, any]:
        """
        Get category and additional metadata about the cost.

        Args:
            cost: Cost in dollars

        Returns:
            Dictionary with:
            - category: The category string
            - is_good: Boolean indicating if it's a "good" cost (not "Too Expensive")
            - threshold_met: Which threshold was met
            - below_best: How far below the best threshold (if applicable)
        """
        category = AdGroupCostCategorizer.categorize_by_cost(cost)

        is_good = category != "Too Expensive"

        # Determine which threshold was met
        if cost <= AdGroupCostCategorizer.LEAD_COST_THRESHOLD:
            threshold_met = "lead"
            below_best = AdGroupCostCategorizer.LEAD_COST_THRESHOLD - cost
        elif cost <= AdGroupCostCategorizer.VOB_COST_THRESHOLD:
            threshold_met = "vob"
            below_best = AdGroupCostCategorizer.VOB_COST_THRESHOLD - cost
        elif cost <= AdGroupCostCategorizer.ADMIT_COST_THRESHOLD:
            threshold_met = "admit"
            below_best = AdGroupCostCategorizer.ADMIT_COST_THRESHOLD - cost
        else:
            threshold_met = None
            below_best = cost - AdGroupCostCategorizer.ADMIT_COST_THRESHOLD

        return {
            "category": category,
            "is_good": is_good,
            "threshold_met": threshold_met,
            "below_best": below_best,
            "cost": cost
        }

    @staticmethod
    def categorize_ad_group(
        ad_group_name: str,
        cost: Optional[float] = None,
        cost_per_lead: Optional[float] = None,
        cost_per_conversion: Optional[float] = None,
        **kwargs
    ) -> Dict[str, any]:
        """
        Categorize an entire ad group based on available cost metrics.

        Tries metrics in order: cost, cost_per_lead, cost_per_conversion
        Uses the first available metric to determine category.

        Args:
            ad_group_name: Name of the ad group (for logging)
            cost: Total cost (optional)
            cost_per_lead: Cost per lead (optional)
            cost_per_conversion: Cost per conversion (optional)
            **kwargs: Additional metadata about the ad group

        Returns:
            Dictionary with:
            - ad_group_name: The ad group name
            - category: The cost category
            - used_metric: Which metric was used for categorization
            - details: Full category details
            - metadata: Additional ad group data
        """
        # Try to use metrics in order of priority
        metric_used = None
        cost_value = None

        if cost is not None and cost > 0:
            cost_value = cost
            metric_used = "total_cost"
        elif cost_per_lead is not None and cost_per_lead > 0:
            cost_value = cost_per_lead
            metric_used = "cost_per_lead"
        elif cost_per_conversion is not None and cost_per_conversion > 0:
            cost_value = cost_per_conversion
            metric_used = "cost_per_conversion"

        if cost_value is None:
            logger.warning(f"No valid cost metric found for ad group: {ad_group_name}")
            return {
                "ad_group_name": ad_group_name,
                "category": "Unknown",
                "used_metric": None,
                "details": None,
                "metadata": kwargs
            }

        details = AdGroupCostCategorizer.get_category_with_details(cost_value)

        return {
            "ad_group_name": ad_group_name,
            "category": details["category"],
            "used_metric": metric_used,
            "details": details,
            "metadata": kwargs
        }


def categorize_recommendation_cost(
    recommendation_data: Optional[Dict] = None,
    cost_value: Optional[float] = None,
    ad_group_name: Optional[str] = None
) -> Optional[str]:
    """
    Helper function to extract cost from recommendation data and categorize it.

    Args:
        recommendation_data: JSONB dictionary from recommendation that might contain cost
        cost_value: Direct cost value if available
        ad_group_name: Ad group name for logging

    Returns:
        Category string or None if no cost data available
    """
    # Try to extract cost from recommendation_data
    if recommendation_data and isinstance(recommendation_data, dict):
        # Check for various cost field names
        for key in ['cost', 'total_cost', 'cost_per_lead', 'cost_per_conversion', 'cpl', 'cpc']:
            if key in recommendation_data:
                try:
                    cost = float(recommendation_data[key])
                    if cost > 0:
                        return AdGroupCostCategorizer.categorize_by_cost(cost)
                except (ValueError, TypeError):
                    continue

    # Use provided cost_value
    if cost_value and cost_value > 0:
        return AdGroupCostCategorizer.categorize_by_cost(float(cost_value))

    if ad_group_name:
        logger.warning(f"Could not categorize cost for ad group: {ad_group_name}")

    return None
