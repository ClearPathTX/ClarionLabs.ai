"""
Age-Based Priority Dialing Configuration

Single-agent model with 4 age groups:
- New: 0-24 hours - Fresh leads, aggressive calling (up to 7 attempts)
- Recent: 1-3 days (24-72 hours) - Moderate follow-up (up to 10 cumulative attempts)
- Older: 3-7 days (72-168 hours) - Moderate follow-up (up to 13 cumulative attempts)
- Stale: 7+ days (168+ hours) - Minimal calling (up to 15 cumulative attempts)

Max attempts are CUMULATIVE - a lead aging from New to Recent retains attempts already made.
Example: Lead with 5 attempts in New (0-24h) has 5 remaining when aging to Recent (10 - 5 = 5).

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
        "max_attempts": 7,
        # 7 total attempts: Attempt 1→2: +2min, 2→3: +15min, 3→4: +30min, 4→5: +60min, 5→6: +240min, 6→7: +1440min
        "cadence_minutes": [2, 15, 30, 60, 240, 1440],
        "color": "green",
        "description": "Fresh leads - aggressive same-day calling"
    },
    "recent": {
        "id": "recent",
        "display_name": "Recent (1-3 days)",
        "age_min_hours": 24,
        "age_max_hours": 72,
        "max_attempts": 10,  # Cumulative: 7 + 3
        "cadence_minutes": [180, 240],
        "color": "blue",
        "description": "Recent leads - moderate follow-up"
    },
    "older": {
        "id": "older",
        "display_name": "Older (3-7 days)",
        "age_min_hours": 72,
        "age_max_hours": 168,
        "max_attempts": 13,  # Cumulative: 10 + 3
        "cadence_minutes": [180, 240],
        "color": "yellow",
        "description": "Older leads - moderate follow-up"
    },
    "stale": {
        "id": "stale",
        "display_name": "Stale (7+ days)",
        "age_min_hours": 168,
        "age_max_hours": float('inf'),
        "max_attempts": 15,  # Cumulative: 13 + 2
        "cadence_minutes": [360],
        "color": "gray",
        "description": "Stale leads - minimal calling"
    },
}

VALID_AGE_GROUPS = ['all', 'new', 'recent', 'older', 'stale']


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
        return [180, 240]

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
