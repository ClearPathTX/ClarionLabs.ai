"""
Change Type Scoring Rules Configuration

Universal weighted metrics for outcome scoring across all change types:
- Conversions (40%): Primary business goal
- Cost per conversion (30%): Efficiency indicator
- CTR (20%): Quality/relevance indicator
- Clicks (10%): Traffic driver

Thresholds:
- Conversions: ±5%
- Cost per conversion: ±5% (lower is better)
- CTR: ±3%
- Clicks: ±5%
"""

UNIVERSAL_SCORING_RULES = {
    "conversions": {
        "weight": 0.40,
        "threshold": 5,
        "positive_direction": "increase",  # Increase is good
    },
    "cost_per_conversion": {
        "weight": 0.30,
        "threshold": 5,
        "positive_direction": "decrease",  # Decrease is good (lower CPA)
    },
    "ctr": {
        "weight": 0.20,
        "threshold": 3,
        "positive_direction": "increase",  # Increase is good
    },
    "clicks": {
        "weight": 0.10,
        "threshold": 5,
        "positive_direction": "increase",  # Increase is good
    },
}

# Change types that should be evaluated with special logic
SPECIAL_CASE_CHANGE_TYPES = {
    "CAMPAIGN_BUDGET": {
        "learning_mode_budget_increase_threshold": 0.20,  # 20% increase triggers learning mode
        "learning_mode_delay_days": 7,  # Wait 7 days before scoring
    },
    "CAMPAIGN": {
        "learning_mode_budget_increase_threshold": 0.20,
        "learning_mode_delay_days": 7,
    },
}


def get_scoring_rules(change_resource_type: str = None) -> dict:
    """
    Get scoring rules for a change type.
    All change types use the universal rules (no type-specific customization).

    Args:
        change_resource_type: The type of change (e.g., "AD", "CAMPAIGN_BUDGET")

    Returns:
        Dictionary with scoring rules and thresholds
    """
    return {
        "rules": UNIVERSAL_SCORING_RULES,
        "special_case": SPECIAL_CASE_CHANGE_TYPES.get(change_resource_type) if change_resource_type else None,
    }


def should_flag_learning_mode(change_resource_type: str, budget_change_pct: float) -> bool:
    """
    Determine if a change should be flagged as learning mode.
    Learning mode is triggered for budget changes >20%.

    Args:
        change_resource_type: Type of change
        budget_change_pct: Percentage change in budget (e.g., 25 for +25%)

    Returns:
        True if learning mode should be triggered
    """
    if change_resource_type not in SPECIAL_CASE_CHANGE_TYPES:
        return False

    threshold = SPECIAL_CASE_CHANGE_TYPES[change_resource_type]["learning_mode_budget_increase_threshold"]
    # Only trigger learning mode for increases, not decreases
    return budget_change_pct > (threshold * 100)
