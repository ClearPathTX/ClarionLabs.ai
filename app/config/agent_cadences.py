"""
Age-Based Priority Dialing Configuration

This file defines the retry cadences for each "agent" (age bracket).
Agents are NOT ownership - they're just configuration sets applied based on lead age.

Priority Rule: NEWEST LEADS ALWAYS GET CALLED FIRST (ORDER BY created_at DESC)
Each lead follows its age-appropriate cadence while in the priority queue.
"""

from typing import Dict, List


# ============================================================================
# Concurrent Calling Configuration
# ============================================================================

# Number of simultaneous calls each agent can make
# Set to 1 for sequential calling (one call at a time per agent)
# (realistically only Agent 1 will use this many since fresh leads are prioritized)
CONCURRENT_CALLS_PER_AGENT = 1

# ============================================================================
# Agent Definitions (by Lead Age)
# ============================================================================

AGENT_CONFIGS = {
    # Agent 1: Day 1 leads (0-24 hours old) - AGGRESSIVE
    1: {
        "age_min_hours": 0,
        "age_max_hours": 24,
        "max_attempts": 7,
        "cadence_minutes": [
            0,      # Attempt 2: IMMEDIATE callback (no delay)
            15,     # Attempt 3: +15 minutes
            30,     # Attempt 4: +30 minutes
            60,     # Attempt 5: +1 hour
            240,    # Attempt 6: +4 hours
            1440,   # Attempt 7: +1 day (24 hours)
        ],
        "description": "Fresh leads - aggressive same-day calling"
    },

    # Agent 2: Day 2 leads (24-48 hours old) - MODERATE
    2: {
        "age_min_hours": 24,
        "age_max_hours": 48,
        "max_attempts": 3,
        "cadence_minutes": [
            180,    # Attempt 2: +3 hours
            240,    # Attempt 3: +4 hours
        ],
        "description": "Day 2 leads - moderate follow-up"
    },

    # Agent 3: Day 3 leads (48-72 hours old) - MODERATE
    3: {
        "age_min_hours": 48,
        "age_max_hours": 72,
        "max_attempts": 3,
        "cadence_minutes": [
            180,    # Attempt 2: +3 hours
            240,    # Attempt 3: +4 hours
        ],
        "description": "Day 3 leads - moderate follow-up"
    },

    # Agent 4: Day 4 leads (72-96 hours old) - MODERATE
    4: {
        "age_min_hours": 72,
        "age_max_hours": 96,
        "max_attempts": 3,
        "cadence_minutes": [
            180,    # Attempt 2: +3 hours
            240,    # Attempt 3: +4 hours
        ],
        "description": "Day 4 leads - moderate follow-up"
    },

    # Agent 5: Day 5 leads (96-120 hours old) - MODERATE
    5: {
        "age_min_hours": 96,
        "age_max_hours": 120,
        "max_attempts": 3,
        "cadence_minutes": [
            180,    # Attempt 2: +3 hours
            240,    # Attempt 3: +4 hours
        ],
        "description": "Day 5 leads - moderate follow-up"
    },

    # Agent 6: Day 6 leads (120-144 hours old) - MODERATE
    6: {
        "age_min_hours": 120,
        "age_max_hours": 144,
        "max_attempts": 3,
        "cadence_minutes": [
            180,    # Attempt 2: +3 hours
            240,    # Attempt 3: +4 hours
        ],
        "description": "Day 6 leads - moderate follow-up"
    },

    # Agent 7: Day 7 leads (144-168 hours old) - MODERATE
    7: {
        "age_min_hours": 144,
        "age_max_hours": 168,
        "max_attempts": 3,
        "cadence_minutes": [
            180,    # Attempt 2: +3 hours
            240,    # Attempt 3: +4 hours
        ],
        "description": "Day 7 leads - final moderate follow-up"
    },

    # Agent 8: Stale leads (168+ hours / 7+ days old) - SPARSE
    8: {
        "age_min_hours": 168,
        "age_max_hours": float('inf'),
        "max_attempts": 2,
        "cadence_minutes": [
            360,    # Attempt 2: +6 hours (will be randomized 3-12h)
        ],
        "description": "Stale leads - minimal random calling, max 2/day"
    },
}


# ============================================================================
# Helper Functions
# ============================================================================

def get_agent_id_for_age(age_hours: float) -> int:
    """Get agent ID based on lead age in hours."""
    for agent_id, config in AGENT_CONFIGS.items():
        if config["age_min_hours"] <= age_hours < config["age_max_hours"]:
            return agent_id
    return 8  # Default to stale agent


def get_max_attempts_for_age(age_hours: float) -> int:
    """Get max attempts allowed for a lead of given age."""
    agent_id = get_agent_id_for_age(age_hours)
    return AGENT_CONFIGS[agent_id]["max_attempts"]


def get_retry_cadence_for_age(age_hours: float) -> List[int]:
    """Get retry cadence (in minutes) for a lead of given age."""
    agent_id = get_agent_id_for_age(age_hours)
    cadence = AGENT_CONFIGS[agent_id]["cadence_minutes"].copy()

    # For stale leads (Agent 8), randomize the delay
    if agent_id == 8:
        import random
        cadence = [random.randint(180, 720)]  # 3-12 hours random

    return cadence


def get_agent_description(agent_id: int) -> str:
    """Get human-readable description of agent."""
    return AGENT_CONFIGS.get(agent_id, {}).get("description", "Unknown agent")


# ============================================================================
# Summary for Logging
# ============================================================================

def print_agent_summary():
    """Print a summary of all agent configurations."""
    print("\n" + "="*80)
    print("AGE-BASED PRIORITY DIALING CONFIGURATION")
    print("="*80)
    print("\nPRIORITY RULE: Newest leads are ALWAYS called first (ORDER BY created_at DESC)")
    print("Each lead follows its age-appropriate cadence while in the queue.")
    print(f"\nCONCURRENT CALLING: Each agent can make {CONCURRENT_CALLS_PER_AGENT} simultaneous calls\n")

    for agent_id in sorted(AGENT_CONFIGS.keys()):
        config = AGENT_CONFIGS[agent_id]
        print(f"\nAgent {agent_id}: {config['description']}")
        print(f"  Age Range: {config['age_min_hours']}-{config['age_max_hours']} hours")
        print(f"  Max Attempts: {config['max_attempts']}")
        print(f"  Retry Cadence: {config['cadence_minutes']} minutes")

    print("\n" + "="*80 + "\n")


if __name__ == "__main__":
    # Print summary when run directly
    print_agent_summary()
