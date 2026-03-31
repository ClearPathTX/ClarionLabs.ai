"""
Live Coach — Real Claude Run

Simulates a full intake call using the ACTUAL Claude API (no mocks).
Shows exactly what coaching card fires after each caller turn.

Run:
    python3 tests/test_live_coach_live_run.py

This does NOT go through the WebSocket stack — it calls _generate_coaching()
directly with a realistic caller script so you can see the raw AI output.
"""
import os
import sys
import asyncio

# Must be set before app imports
os.environ.setdefault("SECRET_KEY", "test-secret-key-for-live-coach-tests-minimum-32-chars")
os.environ.setdefault("ENVIRONMENT", "development")
os.environ.setdefault("POSTGRES_PASSWORD", "testpassword")
os.environ.setdefault("POSTGRES_SERVER", "localhost")
os.environ.setdefault("POSTGRES_DB", "clarion_postgres")
os.environ.setdefault("REDIS_URL", "redis://localhost:6379/0")

# Patch DB/Redis so the import doesn't fail
from unittest.mock import MagicMock, AsyncMock, patch

# Suppress RAG (needs live DB + pgvector)
async def _no_rag(*a, **kw):
    return None

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

import app.routes.live_coach_api as lc
lc._retrieve_similar_chunk = _no_rag  # bypass DB


# ─── Realistic Maple Moon Recovery intake call ─────────────────────────────────
# Based on the coaching script. Each tuple is (speaker, text).
# Cards fire after every CALLER turn.

CALL_SCRIPT = [
    # Stage 1 — Intro
    ("agent",  "Hi, is this James?"),
    ("caller", "Yes, this is James."),

    ("agent",  "Hey James, this is Alex with Maple Moon Recovery. I see you filled out a form about getting some help. Is now a good time to talk?"),
    ("caller", "Yeah I got a few minutes."),

    # Stage 2 — Rapport
    ("agent",  "I'm really glad you reached out. Can I ask — is this for yourself, or for someone you love?"),
    ("caller", "It's for me. I've been drinking pretty heavily for the past couple years."),

    ("agent",  "I hear you. That takes real courage to say. Can you tell me a bit more about what's been going on?"),
    ("caller", "I just got a DUI last week and my wife said if I don't get help she's leaving. I'm scared I'm going to lose my family."),

    # Stage 3 — Discovery
    ("agent",  "I'm so sorry you're going through that. How long has the drinking been at this level?"),
    ("caller", "Honestly probably two years bad, but I've been drinking since college so like 15 years total."),

    ("agent",  "Have you ever tried to get help before?"),
    ("caller", "I went to AA for a bit but it didn't stick. I couldn't stay sober more than a few weeks."),

    ("agent",  "What made today the day you decided to reach out?"),
    ("caller", "My wife gave me an ultimatum this morning. I don't want to lose my family."),

    # Stage 4 — Insurance
    ("agent",  "I really hear that. Before we go any further — do you have any insurance that might help cover the cost of treatment?"),
    ("caller", "Yeah I have Blue Cross Blue Shield through my job."),

    ("agent",  "Great, Blue Cross is one we work with. Let me pull that up for you."),
    ("caller", "Okay. Do you know if they cover inpatient?"),

    # Objection — outpatient preference
    ("agent",  "Most BCBS plans do cover residential. We'll verify that in our Two-Step."),
    ("caller", "I was kind of hoping for outpatient though. I have a job I can't lose."),

    # Stage 5 — Two-Step
    ("agent",  "We can absolutely look at outpatient too — our Two-Step process will find what's covered and what fits your schedule. Does that sound okay?"),
    ("caller", "Yeah that actually sounds good. What do you need from me?"),

    # Stage 6 — Close
    ("agent",  "Perfect. I just need your date of birth and your Blue Cross member ID to get this started."),
    ("caller", "My birthday is March 12, 1985. Member ID is XYZ123456."),
]


# ─── Lead info (simulates DB lookup) ──────────────────────────────────────────
LEAD_INFO = {
    "name": "James",
    "status": "new",
    "insurance": "Blue Cross Blue Shield",
    "source": "Google Ads",
    "campaign": "Competitor Campaign",
    "state": "CA",
}


# ─── Runner ───────────────────────────────────────────────────────────────────

async def run():
    segments = []
    card_count = 0

    print("\n" + "="*70)
    print("  MAPLE MOON RECOVERY — LIVE COACH SIMULATION")
    print("  Real Claude API · No mocks · Caller script from intake playbook")
    print("="*70 + "\n")

    for i, (speaker, text) in enumerate(CALL_SCRIPT):
        label = "PATIENT" if speaker == "caller" else "REP   "
        print(f"  {label}: {text}")
        segments.append({"speaker": speaker, "text": text})

        # Card fires after every caller turn (new trigger behavior)
        if speaker == "caller":
            card = await lc._generate_coaching(
                transcript_segments=list(segments),
                lead_info=LEAD_INFO,
                rep_name="Alex",
                org_name="Maple Moon Recovery",
            )
            card_count += 1
            seg_num = len(segments)
            if card:
                print(f"\n  ┌─ COACHING CARD (seg {seg_num}) {'─'*40}")
                print(f"  │  {card}")
                print(f"  └{'─'*55}\n")
            else:
                print(f"  [no card — seg {seg_num}]\n")

    print("="*70)
    print(f"  Done. {card_count} caller turns → {card_count} coaching cards generated.")
    print("="*70 + "\n")


if __name__ == "__main__":
    asyncio.run(run())
