"""
Age-Based Priority Dialing Configuration

Simplified to 4 age groups (was 8 day-based agents):
- New: 0-24 hours
- Recent: 1-3 days (24-72 hours)
- Older: 3-7 days (72-168 hours)
- Stale: 7+ days (168+ hours)

Reps select which age group to work. STRICT mode = only dials from selected group.
"""

from typing import Dict, List, Optional


# ============================================================================
# Concurrent Calling Configuration
# ============================================================================

CONCURRENT_CALLS_PER_AGENT = 1  # One call at a time per rep


# ============================================================================
# Age Group Definitions (replaces 8 day-based agents)
# ============================================================================

AGE_GROUP_CONFIGS = {
    "new": {
        "id": "new",
        "display_name": "New (0-24h)",
        "age_min_hours": 0,
        "age_max_hours": 24,
        "max_attempts": 7,
        "cadence_minutes": [0, 15, 30, 60, 240, 1440],
        "color": "green",
        "description": "Fresh leads - aggressive same-day calling"
    },
    "recent": {
        "id": "recent",
        "display_name": "Recent (1-3 days)",
        "age_min_hours": 24,
        "age_max_hours": 72,
        "max_attempts": 3,
        "cadence_minutes": [180, 240],
        "color": "blue",
        "description": "Recent leads - moderate follow-up"
    },
    "older": {
        "id": "older",
        "display_name": "Older (3-7 days)",
        "age_min_hours": 72,
        "age_max_hours": 168,
        "max_attempts": 3,
        "cadence_minutes": [180, 240],
        "color": "yellow",
        "description": "Older leads - moderate follow-up"
    },
    "stale": {
        "id": "stale",
        "display_name": "Stale (7+ days)",
        "age_min_hours": 168,
        "age_max_hours": float('inf'),
        "max_attempts": 2,
        "cadence_minutes": [360],
        "color": "gray",
        "description": "Stale leads - minimal calling"
    },
}

VALID_AGE_GROUPS = ['all', 'new', 'recent', 'older', 'stale']


# ============================================================================
# Legacy AGENT_CONFIGS (for backward compatibility during transition)
# Maps old agent IDs to new age groups
# ============================================================================

AGENT_CONFIGS = {
    1: AGE_GROUP_CONFIGS["new"],      # Day 1 -> New
    2: AGE_GROUP_CONFIGS["recent"],   # Day 2 -> Recent
    3: AGE_GROUP_CONFIGS["recent"],   # Day 3 -> Recent
    4: AGE_GROUP_CONFIGS["older"],    # Day 4 -> Older
    5: AGE_GROUP_CONFIGS["older"],    # Day 5 -> Older
    6: AGE_GROUP_CONFIGS["older"],    # Day 6 -> Older
    7: AGE_GROUP_CONFIGS["older"],    # Day 7 -> Older
    8: AGE_GROUP_CONFIGS["stale"],    # 7+ days -> Stale
}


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


# Legacy functions for backward compatibility
def get_agent_id_for_age(age_hours: float) -> int:
    """Legacy: Get agent ID based on lead age in hours."""
    if age_hours < 24:
        return 1
    elif age_hours < 48:
        return 2
    elif age_hours < 72:
        return 3
    elif age_hours < 96:
        return 4
    elif age_hours < 120:
        return 5
    elif age_hours < 144:
        return 6
    elif age_hours < 168:
        return 7
    else:
        return 8


def get_max_attempts_for_age(age_hours: float) -> int:
    """Legacy: Get max attempts allowed for a lead of given age."""
    age_group = get_age_group_for_lead(age_hours)
    return get_max_attempts_for_age_group(age_group)


def get_retry_cadence_for_age(age_hours: float) -> List[int]:
    """Legacy: Get retry cadence (in minutes) for a lead of given age."""
    age_group = get_age_group_for_lead(age_hours)
    return get_retry_cadence_for_age_group(age_group)


def get_agent_description(agent_id: int) -> str:
    """Legacy: Get human-readable description of agent."""
    return AGENT_CONFIGS.get(agent_id, {}).get("description", "Unknown agent")


# ============================================================================
# Summary for Logging
# ============================================================================

def print_agent_summary():
    """Print a summary of all age group configurations."""
    print("\n" + "="*80)
    print("AGE-BASED PRIORITY DIALING CONFIGURATION")
    print("="*80)
    print("\nAge Groups (rep selects which group to work):")
    print(f"CONCURRENT CALLING: {CONCURRENT_CALLS_PER_AGENT} call at a time per rep\n")

    for group_id, config in AGE_GROUP_CONFIGS.items():
        print(f"\n{config['display_name']}: {config['description']}")
        print(f"  Age Range: {config['age_min_hours']}-{config['age_max_hours']} hours")
        print(f"  Max Attempts: {config['max_attempts']}")
        print(f"  Retry Cadence: {config['cadence_minutes']} minutes")
        print(f"  Color: {config['color']}")

    print("\n" + "="*80 + "\n")


if __name__ == "__main__":
    print_agent_summary()
