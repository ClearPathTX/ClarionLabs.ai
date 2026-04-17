"""
Age-Based Priority Dialing Configuration

Single-agent model with 3 age groups:
- New: 0-24 hours - Fresh leads, aggressive calling (up to 4 attempts)
- Recent: 1-7 days (24-168 hours) - 3 calls/day spread across business hours
- Stale: 7-30 days (168-720 hours) - 1 call/day for up to 30 days

Max attempts are CUMULATIVE - a lead aging from New to Recent retains attempts already made.

Each rep has their own dialer session that places one call at a time.
Rep selects which age group to work (or 'all' for any age).
"""

from typing import Dict, List, Optional


# ============================================================================
# Age Group Definitions
# ============================================================================

AGE_GROUP_CONFIGS = {
    "new": {
        "id": "new",
        "display_name": "New (0-24h)",
        "age_min_hours": 0,
        "age_max_hours": 24,
        "max_attempts": 4,
        "daily_target": 4,  # All 4 attempts happen in the first day
        # 4 total attempts: 1→2: +5min, 2→3: +30min, 3→4: +60min
        "cadence_minutes": [5, 30, 60],
        "color": "green",
        "description": "Fresh leads - aggressive same-day calling"
    },
    "recent": {
        "id": "recent",
        "display_name": "Recent (1-7 days)",
        "age_min_hours": 24,
        "age_max_hours": 168,
        "max_attempts": 22,  # Cumulative: 4 + (3/day × 6 days = 18)
        "daily_target": 3,  # 3 calls per day
        # 3 calls per day: 1hr apart within the day, then wait until next day
        # Pattern repeats: call, +1hr, +1hr, +~22hrs (next day), call, +1hr, +1hr, ...
        "cadence_minutes": [60, 60, 1320],  # 1hr, 1hr, then 22hrs to next day
        "color": "blue",
        "description": "Recent leads - 3 calls per day, 1hr apart"
    },
    "stale": {
        "id": "stale",
        "display_name": "Stale (7-30 days)",
        "age_min_hours": 168,
        "age_max_hours": 720,  # 30 days
        "max_attempts": 45,  # Cumulative: 22 + (1/day × 23 days = 23)
        "daily_target": 1,  # 1 call per day
        # 1 call per day
        "cadence_minutes": [1440],  # 24 hours
        "color": "gray",
        "description": "Stale leads - 1 call per day"
    },
}


def get_daily_target_for_age_group(age_group: str) -> int:
    """Get the per-day call target for an age group."""
    config = AGE_GROUP_CONFIGS.get(age_group)
    return config.get("daily_target", 1) if config else 1

VALID_AGE_GROUPS = ['all', 'new', 'recent', 'stale']


# ============================================================================
# Helper Functions
# ============================================================================

def get_age_group_for_lead(age_hours: float) -> str:
    """Get age group ID based on lead age in hours."""
    for group_id, config in AGE_GROUP_CONFIGS.items():
        if config["age_min_hours"] <= age_hours < config["age_max_hours"]:
            return group_id
    return "stale"  # Default to stale


def get_age_group_config(age_group: str) -> Optional[Dict]:
    """Get configuration for an age group."""
    return AGE_GROUP_CONFIGS.get(age_group)


def get_max_attempts_for_age_group(age_group: str) -> int:
    """Get max attempts allowed for an age group."""
    config = AGE_GROUP_CONFIGS.get(age_group)
    return config["max_attempts"] if config else 3


def get_retry_cadence_for_age_group(age_group: str) -> List[int]:
    """Get retry cadence (in minutes) for an age group."""
    config = AGE_GROUP_CONFIGS.get(age_group)
    if not config:
        return [120, 120]

    cadence = config["cadence_minutes"].copy()

    # For stale leads, randomize the delay
    if age_group == "stale":
        import random
        cadence = [random.randint(180, 720)]  # 3-12 hours random

    return cadence


# ============================================================================
# Summary for Logging
# ============================================================================

def print_dialer_summary():
    """Print a summary of all age group configurations."""
    print("\n" + "="*80)
    print("SINGLE-AGENT DIALER CONFIGURATION")
    print("="*80)
    print("\nAge Groups (rep selects which group to work):")
    print("Model: One call at a time per rep\n")

    for group_id, config in AGE_GROUP_CONFIGS.items():
        print(f"\n{config['display_name']}: {config['description']}")
        print(f"  Age Range: {config['age_min_hours']}-{config['age_max_hours']} hours")
        print(f"  Max Attempts: {config['max_attempts']}")
        print(f"  Retry Cadence: {config['cadence_minutes']} minutes")
        print(f"  Color: {config['color']}")

    print("\n" + "="*80 + "\n")


if __name__ == "__main__":
    print_dialer_summary()
