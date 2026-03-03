"""
Realistic payload generators for all load test scenarios.

LLM queries are deliberately short to control API costs.
"""
import random


# --- LLM / AI Analyst payloads ---

LLM_QUERIES = [
    "How did our campaigns perform last week?",
    "What is the average cost per lead this month?",
    "Which campaigns have the highest conversion rate?",
    "Show me the top 5 performing keywords",
    "What is our ROAS trend for the last 30 days?",
]

META_ANALYST_QUERIES = [
    "How are our Facebook ads performing?",
    "What is the best performing ad set?",
    "Compare CPL across all campaigns",
    "Which creative has the best CTR?",
    "Show me lead volume by day this week",
]


def random_llm_query() -> dict:
    """Return a realistic but short LLM query payload."""
    return {"message": random.choice(LLM_QUERIES)}


def random_meta_analyst_query() -> dict:
    """Return a Meta analyst insight request."""
    return {
        "message": random.choice(META_ANALYST_QUERIES),
        "conversation_history": [],
    }


# --- CRM Lead payloads ---

FIRST_NAMES = ["John", "Jane", "Michael", "Sarah", "David", "Emily", "Robert", "Lisa"]
LAST_NAMES = ["Smith", "Johnson", "Williams", "Brown", "Jones", "Garcia", "Miller"]


def random_lead_create() -> dict:
    """Generate a realistic CRM lead creation payload."""
    first = random.choice(FIRST_NAMES)
    last = random.choice(LAST_NAMES)
    return {
        "first_name": first,
        "last_name": last,
        "phone": f"+1{random.randint(2000000000, 9999999999)}",
        "email": f"{first.lower()}.{last.lower()}{random.randint(1, 999)}@example.com",
        "lead_source": random.choice(
            ["meta_leads", "google_ads", "website", "referral"]
        ),
        "facility_name": random.choice(
            ["Wellness Haven", "Spark To Recovery", "New Beginnings"]
        ),
    }


# --- Meta Webhook payloads ---


def meta_lead_sync_payload(
    form_id: str = "123456789",
) -> dict:
    """Generate a Meta Lead Ads sync payload for /meta-leads/sync."""
    return {
        "form_id": form_id,
        "facility_name": "Wellness Haven",
        "days_back": 1,
    }


# --- Messenger payloads ---

MESSAGES = [
    "Hi, just following up on your inquiry.",
    "Are you available for a call today?",
    "We have availability this week if you're interested.",
    "Just checking in - how are you doing?",
]


def random_message_send(lead_id: int) -> dict:
    """Generate a message send payload."""
    return {"message": random.choice(MESSAGES), "provider": "sms"}