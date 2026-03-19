"""
Live Call Coach — Manual Test Script

Simulates CTM firing webhooks for a realistic behavioral health intake call.

Usage:
    python scripts/test_live_coach.py

Before running:
    1. Open http://localhost:3002/live-coach in your browser (logged in)
    2. Open http://localhost:3002/home (or any other page) in a SECOND tab
       so the CtmPhoneWidget WebSocket connects and registers your agent_id
    3. Run this script — watch coaching cards appear in real time
"""

import time
import sys
import requests

BASE_URL = "http://localhost:8000/live-coach"

# CTM webhook secret — must match CTM_WEBHOOK_SECRET in .env
CTM_WEBHOOK_SECRET = "a1b2c3d4e5f6a7b8c9d0e1f2a3b4c5d6e7f8a9b0c1d2e3f4a5b6c7d8e9f0a1b2"

# Simulated CTM call payload
CALL_ID = "TEST-CALL-001"
CALLER_NUMBER = "+13105551234"   # Change to a real lead phone number in your DB to test lead lookup
TRACKING_NUMBER = "+13105559999"

CONVERSATION = [
    # (speaker, text, pause_before_seconds)
    ("caller", "Hi, um, I saw your ad and I'm looking for help with my son. He's been struggling with addiction for a few years now.", 1),
    ("agent",  "Thank you so much for calling. I'm really glad you reached out. Can I get your name?", 1),
    ("caller", "Yeah, my name is Maria. His name is Carlos. He's 28.", 1),
    ("agent",  "Hi Maria. Tell me a little about what's going on with Carlos.", 1),
    ("caller", "He's been using fentanyl for like two years. He tried to stop on his own but he just can't. We're really scared.", 2),
    ("agent",  "I'm so sorry you're going through this. Has Carlos expressed any interest in getting help?", 1),
    ("caller", "He said he wants to stop but he's scared. He doesn't think he can afford it.", 2),
    ("agent",  "That's a really common concern. Do you know what insurance he has?", 1),
    ("caller", "I think it's Medi-Cal. Or maybe Cigna through his work. I'm not sure.", 2),
    ("agent",  "Okay, we work with both of those. Is Carlos with you right now?", 1),
    ("caller", "No he's at home. I'm calling without him knowing because I'm worried he'll say no.", 2),
    ("agent",  "I understand. A lot of families do the same thing. How long has this been going on?", 1),
    ("caller", "About two years. It started with pain pills after a car accident and it just got worse from there.", 2),
    ("caller", "I'm just worried about the cost honestly. We've heard these places are really expensive.", 2),
    ("agent",  "Totally understandable. Most of our clients use insurance to cover most or all of the cost.", 1),
    ("caller", "Really? Even Medi-Cal?", 1),
    ("agent",  "Yes, we work with Medi-Cal. Can I ask — is Carlos currently using every day?", 1),
    ("caller", "Yes, every day. He can't go a day without it. He gets really sick.", 2),
    ("agent",  "Okay, that tells me he likely needs a medical detox first. We have that on-site.", 1),
    ("caller", "What does that mean exactly?", 1),
    ("agent",  "It means doctors and nurses monitor him 24/7 as the substance leaves his system safely.", 1),
    ("caller", "How long would that take?", 1),
    ("agent",  "Usually 5-7 days for opioids. Then residential treatment which is typically 30-90 days.", 2),
    ("caller", "That's a long time. I don't know if he'd agree to that.", 2),
    ("agent",  "That's okay. We can start with just getting him evaluated. Would Carlos be open to a call?", 1),
    ("caller", "Maybe. I can try to get him on the phone. Would today work?", 1),
]


def check_status():
    r = requests.get(f"{BASE_URL}/status")
    data = r.json()
    print(f"\n📊 Status: {data['active_reps']} reps connected, {data['active_calls']} active calls")
    return data


def get_agent_id():
    """
    Pull connected agent_ids from /status.
    Returns the agent_id to use for the test call, or None if none connected.
    """
    data = check_status()
    agent_ids = data.get("connected_agent_ids", [])

    if not agent_ids:
        print("\n❌ No reps connected via WebSocket.")
        print("   Open http://localhost:3002/home in a browser tab (while logged in) and try again.")
        return None

    if len(agent_ids) == 1:
        agent_id = agent_ids[0]
        print(f"   ✅ Using agent_id: {agent_id}")
        return agent_id

    # Multiple reps connected — let user pick
    print(f"\n   Multiple reps connected: {agent_ids}")
    agent_id = agent_ids[0]
    print(f"   Using first: {agent_id}")
    return agent_id


def fire_call_start(agent_id: str):
    print(f"\n📞 Firing call-start webhook (call_id={CALL_ID}, agent_id={agent_id})...")
    r = requests.post(
        f"{BASE_URL}/webhook/call-start?secret={CTM_WEBHOOK_SECRET}",
        json={
            "id": CALL_ID,
            "caller_number": CALLER_NUMBER,
            "called_number": TRACKING_NUMBER,
            "tracking_number": TRACKING_NUMBER,
            "agent_id": agent_id,
        },
    )
    print(f"   → {r.status_code} {r.json()}")


def fire_transcription(speaker: str, text: str):
    r = requests.post(f"{BASE_URL}/webhook/transcription", json={
        "id": CALL_ID,
        "call_id": CALL_ID,
        "speaker": speaker,
        "transcript": text,
        "text": text,
    })
    coached = r.json().get("coached", False)
    label = "🧠 coached" if coached else "     "
    speaker_label = "PATIENT" if speaker == "caller" else "REP    "
    print(f"   {label}  [{speaker_label}] {text[:80]}")


def fire_call_end(duration: int):
    print(f"\n📵 Firing call-end webhook (duration={duration}s)...")
    r = requests.post(
        f"{BASE_URL}/webhook/call-end?secret={CTM_WEBHOOK_SECRET}",
        json={
            "id": CALL_ID,
            "duration": duration,
        },
    )
    print(f"   → {r.status_code} {r.json()}")


if __name__ == "__main__":
    print("=" * 60)
    print("  Live Call Coach — Test Simulation")
    print("=" * 60)
    print("\n⚠️  Before running, make sure you have:")
    print("   Tab 1: http://localhost:3002/live-coach  (coaching display)")
    print("   Tab 2: http://localhost:3002/home        (CTM widget — registers your agent_id)\n")
    input("Press Enter when both tabs are open and logged in...")

    # Auto-discover connected agent_id
    agent_id = get_agent_id()
    if not agent_id:
        sys.exit(1)

    # Fire call start — includes agent_id so backend routes immediately (no CTM API lookup)
    fire_call_start(agent_id)
    time.sleep(1.5)

    # Fire each conversation turn
    print(f"\n💬 Simulating conversation ({len(CONVERSATION)} turns)...\n")
    total_time = 0
    for speaker, text, pause in CONVERSATION:
        time.sleep(pause)
        total_time += pause
        fire_transcription(speaker, text)

    time.sleep(2)
    total_time += 2

    fire_call_end(duration=total_time + 30)

    print("\n✅ Simulation complete!")
    print("   Check Tab 1 (/live-coach) — you should see coaching cards and the full transcript.")
    check_status()
