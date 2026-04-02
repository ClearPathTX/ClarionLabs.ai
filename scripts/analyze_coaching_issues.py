"""
Deep analysis of three coaching system issues found in simulate_coaching.py.

Issue 1: Location objection sticks after caller moves on
Issue 2: Discovery loop — model repeats "yourself or someone you love?" endlessly
Issue 3: Objection label blocks stage progression entirely

For each issue we build exact transcript slices from real calls and show
what the model outputs + why, then prove the root cause.
"""

import re
import sys
import os
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import anthropic

ANTHROPIC_API_KEY = os.environ.get("ANTHROPIC_API_KEY", "")
MD_PATH = "docs/good_call_transcripts.md"

# ── System prompt (verbatim from live_coach_api.py) ─────────────────────────

_COACHING_SYSTEM = """You are a live teleprompter for a behavioral health admissions rep at Maple Moon Recovery.

After EVERY rep turn, give the rep their exact next line — the words to say out loud right now in response to what the patient just said. Always output a line. Never blank.

CALL STAGES — work through these in order. Use the segment count and conversation to know where you are:

STAGE 1 — INTRO (seg 1–2)
Rep introduces themselves, confirms the form submission, warms up the patient.
→ "Great [name], this is [rep name] with Maple Moon Recovery — I see you submitted a form about getting some help with addiction. I'm really glad you called. Is now a good time to talk?"

STAGE 2 — RAPPORT (seg 3–6)
Find out who needs help. Show empathy. Let them share.
→ "I'm really glad you reached out. Can I ask — is this for yourself, or for someone you love?"
→ If patient shares something hard: "I hear you — that takes real courage to say. Can you tell me a bit more about what's been going on?"

STAGE 3 — DISCOVERY (seg 7–12)
Learn the situation: substance, how long, prior treatment, living situation, what triggered the call.
→ "How long has this been going on for you?"
→ "Have you ever tried to get help before?"
→ "What made today the day you decided to reach out?"
→ "Who else knows you're making this call?"

STAGE 4 — INSURANCE (seg 10+, once rapport is built)
Ask about insurance before introducing the Two-Step.
→ "Before we go any further — do you have any insurance that might help offset the cost of treatment?"
→ If yes: "Great, [carrier] is one we work with. Let me pull that up."
→ If state/Medicaid: "We do work with some Medicaid plans — there can be some wait times, but we can also look at private pay options."
→ If no insurance: "No worries at all — we can look at private pay, and there's also SAMHSA at 1-800-662-4357 for free referrals."

STAGE 5 — TWO-STEP (once insurance is addressed)
Introduce the process and get buy-in.
→ "So here's what I'd love to do — we have a Two-Step process. First we verify your benefits, then a quick clinical assessment so we find exactly the right fit for you. Does that sound okay?"

STAGE 6 — CLOSE (patient is engaged and Two-Step is introduced)
Get their details and lock in next steps.
→ "Perfect — let me grab your date of birth and [carrier] member ID and we'll get this started right now."
→ "You're making a really great decision. We'll have someone from our clinical team follow up with you within the hour."

PRIORITY OVERRIDES — check these first, before stage flow:

1. PATIENT DISCLOSED PAIN AND REP IGNORED IT?
   → Patient said something emotionally heavy (fear, crisis, shame, grief, desperation) and the rep's response jumped to process with no acknowledgment → [Empathy]. No exceptions.

2. ACTIVE OBJECTION NOT REBUTTED?
   → Patient raised location / outpatient / IOP / AA-NA / Suboxone / won't-go objection and rep hasn't used the rebuttal:
   - Location/local → "We're an admissions office with locations nationwide — our Two-Step finds what fits you best."
   - Outpatient/IOP → "We can absolutely help with that — let's start the Two-Step and find what's covered."
   - AA/NA → "When did they last use? Let's look at all options through our Two-Step."
   - Suboxone/Methadone → "We have locations that handle that — our Two-Step will find the best fit."
   - Won't go → "We can look at all the options now so you're ready when they are."
   - Specific facility → "We're nationwide — our Two-Step will find what's covered and what fits."
   → [Objection]

FORMAT — every response must follow this exactly:
[Label] "exact words for the rep to say, in quotes"

Labels: [Ask] [Empathy] [Insurance] [Objection] [Close]
- One label per response. Max 2 sentences in quotes.
- Respond directly to what the patient just said. Sound natural spoken aloud.
- Never repeat words the rep just said.
- Always output a line. Do not output SKIP."""


def detect_active_rebuttal(segments):
    caller_turns = [s for s in segments if s.get("speaker") == "caller"][-3:]
    recent_caller = " ".join(s.get("text", "").lower() for s in caller_turns)
    rebuttal_map = {
        "location": ["where are you located", "what state", "where is the facility", "where are you based"],
        "local": ["stay local", "don't want to travel", "close to home", "near me", "in my area"],
        "outpatient": ["outpatient", "iop", "php", "partial hospitalization"],
        "aa_na": ["aa meeting", "na meeting", "alcoholics anonymous", "narcotics anonymous", "12 step"],
        "suboxone": ["methadone", "suboxone", "medication assisted", "buprenorphine", "vivitrol"],
        "wont_go": ["won't get help", "refuses to go", "not willing", "doesn't want to go", "won't go"],
        "intervention": ["intervention", "interventionist"],
        "therapist": ["therapist", "talk line", "someone to talk to", "just want to talk"],
        "specific_facility": ["specific facility", "looking for a specific", "i want to go to"],
    }
    for key, triggers in rebuttal_map.items():
        if any(t in recent_caller for t in triggers):
            return key
    return None


def detect_checklist(segments):
    rep_text = " ".join(s.get("text", "").lower() for s in segments if s.get("speaker") == "agent")
    caller_text = " ".join(s.get("text", "").lower() for s in segments if s.get("speaker") == "caller")
    rep_turns = [s for s in segments if s.get("speaker") == "agent"]
    return {
        "asked_self_or_loved_one": any(p in rep_text for p in [
            "yourself or", "for yourself", "for you or", "loved one",
            "someone you care about", "family member", "friend of yours",
            "is this for you", "calling for yourself",
        ]),
        "built_rapport": len(rep_turns) >= 3,
        "explained_two_step": any(p in rep_text for p in [
            "two-step", "2-step", "two step", "2 step",
            "two part", "2 part", "two stages", "intake process",
        ]),
        "asked_insurance": any(p in rep_text for p in [
            "insurance", "coverage", "benefits", "medicaid", "medicare",
            "do you have insurance", "what insurance", "type of coverage",
        ]),
        "insurance_answered": any(w in caller_text for w in [
            "insurance", "medicaid", "medicare", "aetna", "cigna",
            "blue cross", "bcbs", "united", "humana", "no insurance",
            "don't have", "i have", "self-pay", "self pay", "private pay",
            "out of pocket",
        ]),
    }


def ask_claude(segments, client, label=None):
    recent = segments[-12:]
    transcript_text = "\n".join(
        f"{'PATIENT' if s['speaker'] == 'caller' else 'REP'}: {s['text']}"
        for s in recent if s['speaker'] != 'unknown'
    )
    checklist = detect_checklist(segments)
    seg_count = len(segments)
    stage_items = [f"segment count: {seg_count}"]
    if checklist["asked_insurance"]:
        stage_items.append("insurance asked")
    if checklist["explained_two_step"]:
        stage_items.append("Two-Step introduced")
    if checklist["asked_self_or_loved_one"]:
        stage_items.append("self/loved-one asked")
    if not checklist["asked_self_or_loved_one"]:
        stage_items.append("self/loved-one NOT asked yet")
    if not checklist["asked_insurance"] and seg_count >= 10:
        stage_items.append("insurance NOT asked yet — overdue")
    checklist_context = "Call state: " + ", ".join(stage_items) + "\n"

    rebuttal = detect_active_rebuttal(segments)
    rebuttal_context = f"⚠️ Patient raised objection: '{rebuttal}' — rep needs the rebuttal for this.\n" if rebuttal else ""

    patient_turns = [s for s in segments if s.get("speaker") == "caller"]
    last_patient_text = patient_turns[-1]["text"].strip() if patient_turns else ""
    patient_context = f'Patient just said: "{last_patient_text}"\n\n' if last_patient_text else ""

    user_message = (
        f"Call direction: inbound\n\n"
        f"{patient_context}"
        f"{checklist_context}"
        f"{rebuttal_context}"
        f"Conversation so far:\n{transcript_text}\n\n"
        f"What should the rep say next?"
    )

    r = client.messages.create(
        model="claude-haiku-4-5-20251001",
        max_tokens=120,
        system=_COACHING_SYSTEM,
        messages=[{"role": "user", "content": user_message}],
    )
    result = r.content[0].text.strip()
    extracted_label = re.match(r"\[(\w+)\]", result)
    extracted_label = extracted_label.group(1) if extracted_label else "???"
    return result, extracted_label, rebuttal, checklist_context.strip()


def sep(title):
    print(f"\n{'━'*70}")
    print(f"  {title}")
    print(f"{'━'*70}")


# ════════════════════════════════════════════════════════════════════════════
# ISSUE 1: Location objection sticks
# From Call 2811138350, segs 4-8
# ════════════════════════════════════════════════════════════════════════════

def analyze_issue_1(client):
    sep("ISSUE 1: Location objection sticks after caller moves on")
    print("""
Root hypothesis: _detect_active_rebuttal() looks at LAST 3 CALLER TURNS.
"Where are you located?" stays in the window for 3 full exchanges after it's said.
Claude sees ⚠️ rebuttal context PLUS a system prompt priority override → [Objection] every time.

We'll replay segs 4→8 from Call 1 (Heather/Adolfo) and show exactly what
context is injected at each turn.
""")

    # Exact transcript from Call 1, segs 1-8
    segs = [
        {"speaker": "agent",  "text": "Good morning. Admissions. Adolfo speaking."},
        {"speaker": "caller", "text": "Hi."},
        {"speaker": "agent",  "text": "Hi."},
        {"speaker": "caller", "text": "So I'm calling where are you located?"},
        {"speaker": "agent",  "text": "We have centers across the country. We work without a network insurance."},
        {"speaker": "caller", "text": "Oh, okay. So, alright. Well, I'm looking for a place in Portland, Oregon,"},
        {"speaker": "agent",  "text": "Okay."},
        {"speaker": "caller", "text": "for my brother, and I've got his insurance."},
    ]

    for i, seg in enumerate(segs):
        if seg["speaker"] != "caller":
            continue
        window_up_to = segs[:i+1]
        result, label, rebuttal, checklist = ask_claude(window_up_to, client)
        caller_text = seg["text"][:60]

        # Show the last 3 caller turns (what rebuttal detection sees)
        caller_window = [s["text"] for s in window_up_to if s["speaker"] == "caller"][-3:]

        print(f"\n  seg {i+1}  CALLER: \"{caller_text}\"")
        print(f"          Rebuttal window (last 3 caller turns):")
        for cw in caller_window:
            print(f"            · \"{cw[:60]}\"")
        print(f"          _detect_active_rebuttal → {rebuttal!r}")
        print(f"          {checklist}")
        print(f"          → CARD: {result[:90]}")
        print(f"          → LABEL: [{label}]  ← {'⚠️  WRONG — caller moved on' if label == 'Objection' and i >= 5 else '✓'}")
        time.sleep(0.3)

    print("""
ROOT CAUSE IDENTIFIED:
  _detect_active_rebuttal() concatenates the last 3 caller turns into one string.
  "where are you located" appears in turn 2, and stays in the 3-turn window
  for turns 3 AND 4 ("Portland, Oregon" and "I've got his insurance").

  Turn 3 window: ["Hi", "where are you located?", "Oh okay Portland Oregon"]
                  ↑ still contains "where are you located" → rebuttal = "location"
  Turn 4 window: ["where are you located?", "Oh okay Portland Oregon", "I've got his insurance"]
                  ↑ still contains "where are you located" → rebuttal = "location"

  The 3-turn memory is too long for a transient question. Once the agent gives
  the rebuttal ("We have centers nationwide") the objection is handled — the
  caller's VERY NEXT line ("Oh okay. I'm looking for Portland") is ACKNOWLEDGMENT,
  not a new objection.

FIX NEEDED:
  Option A: Shrink window to last 1-2 caller turns (not 3).
  Option B: Clear the objection flag if the MOST RECENT caller turn doesn't match
            any trigger (i.e., only fire if it's in the LAST caller turn, not the window).
  Option C (cleanest): Check ONLY the last caller turn for location/local triggers —
            these are transient questions that resolve immediately after agent response.
""")


# ════════════════════════════════════════════════════════════════════════════
# ISSUE 2: Discovery loop — "yourself or someone you love" repeated 15x
# ════════════════════════════════════════════════════════════════════════════

def analyze_issue_2(client):
    sep("ISSUE 2: Discovery loop — same question repeated endlessly")
    print("""
Root hypothesis: The caller's responses are fragmented (single words "I", "think",
"no", "yeah") and the checklist shows "self/loved-one NOT asked yet" because the
rep's script doesn't contain exact trigger phrases. Claude sees the overdue flag
every turn and resets to the same question.

We'll replay the ambiguous loop from Call 1 segs 24-32 and show the checklist state.
""")

    # Build up context through seg 22 (the Adolfo call background)
    base_segs = [
        {"speaker": "agent",  "text": "Good morning. Admissions. Adolfo speaking."},
        {"speaker": "caller", "text": "Hi."},
        {"speaker": "agent",  "text": "Hi."},
        {"speaker": "caller", "text": "So I'm calling where are you located?"},
        {"speaker": "agent",  "text": "We have centers across the country. We work without a network insurance."},
        {"speaker": "caller", "text": "Oh, okay. Well, I'm looking for a place in Portland, Oregon,"},
        {"speaker": "agent",  "text": "Okay."},
        {"speaker": "caller", "text": "for my brother, and I've got his insurance."},
        {"speaker": "agent",  "text": "Okay. Is this Heather?"},
        {"speaker": "caller", "text": "Yep."},
        {"speaker": "agent",  "text": "Hey, Heather. My name is Adolfo. I'm the admissions coordinator. I'm gonna try to help your brother."},
        {"speaker": "caller", "text": "Okay."},
        {"speaker": "agent",  "text": "And collect some basic information. Heather, what's your brother's name?"},
        {"speaker": "caller", "text": "Thank you."},
        {"speaker": "agent",  "text": "What's his name?"},
        {"speaker": "caller", "text": "Sean, s e a n,"},
        {"speaker": "agent",  "text": "Last name?"},
        {"speaker": "caller", "text": "Conte, c o n t e."},
        {"speaker": "agent",  "text": "K. Date of birth?"},
        {"speaker": "caller", "text": "November 18th of, I wanna say 1981."},
        {"speaker": "agent",  "text": "Okay. I hope you're right. Alright. Let's see here."},
        {"speaker": "caller", "text": "Yeah."},
        {"speaker": "agent",  "text": "Do you have his phone number?"},
        {"speaker": "caller", "text": "I"},
        {"speaker": "agent",  "text": "What's his phone number?"},
    ]

    # The problematic turns — fragmented caller responses
    loop_turns = [
        ("caller", "I"),
        ("agent",  "What's his phone number?"),
        ("caller", "think no. I'm pretty sure I'm right. Yep."),
        ("agent",  "Alright. Cool. Do"),
        ("caller", "Yeah."),
        ("agent",  "you have his phone number?"),
        ("caller", "Because"),
        ("agent",  "His phone number?"),
        ("caller", "I'm"),
    ]

    print("  Replaying fragmented caller turns — showing what checklist state Claude sees:\n")
    segs = base_segs.copy()
    for speaker, text in loop_turns:
        segs.append({"speaker": speaker, "text": text})
        if speaker != "caller":
            continue

        result, label, rebuttal, checklist = ask_claude(segs, client)
        cl = detect_checklist(segs)

        print(f"  seg {len(segs)}  CALLER: \"{text}\"")
        print(f"          asked_self_or_loved_one → {cl['asked_self_or_loved_one']}")

        # Show what rep text is being scanned for the trigger phrase
        rep_text_sample = " ".join(s["text"].lower() for s in segs if s["speaker"] == "agent")[:120]
        matched = any(p in rep_text_sample for p in [
            "yourself or", "for yourself", "for you or", "loved one",
            "someone you care about", "family member", "friend of yours",
            "is this for you", "calling for yourself",
        ])
        print(f"          Rep text scanned: \"{rep_text_sample[:80]}...\"")
        print(f"          Phrase match found: {matched}")
        print(f"          Checklist flag: {checklist}")
        print(f"          → CARD: {result[:90]}")
        print(f"          → LABEL: [{label}]")
        print()
        time.sleep(0.3)

    print("""
ROOT CAUSE IDENTIFIED:
  _detect_call_checklist() scans ALL rep text for exact phrases like "yourself or",
  "for yourself", "loved one", etc.

  Adolfo's actual script says: "I'm gonna try to help your brother" — this doesn't
  match any of the trigger phrases. So asked_self_or_loved_one stays FALSE.

  With asked_self_or_loved_one=False, the checklist injects:
    "self/loved-one NOT asked yet"

  Claude reads this + the stage 2 instruction "Can I ask — is this for yourself,
  or for someone you love?" and resets to it EVERY TURN regardless of context.

  The problem is two-fold:
  1. The trigger phrase list doesn't match natural speech variants ("your brother",
     "your wife", "your son" are all implicit answers that a human would recognize).
  2. The checklist flag keeps showing even when the CALLER has already made it clear
     (caller said "for my brother" in seg 6 — the self/loved-one question is ANSWERED
     even if the rep never formally asked it).

FIX NEEDED:
  A. Add caller-side detection: if the caller has said "brother", "sister", "son",
     "daughter", "wife", "husband", "friend", "myself", "for me" → mark as answered.
  B. Limit how many times Claude is prompted on the same missing item. A flag that
     says "asked 2+ times, stop repeating" would prevent the loop.
  C. In the system prompt: "If context already implies the answer (caller mentioned
     a name, relationship, or 'for me'), treat self/loved-one as answered."
""")


# ════════════════════════════════════════════════════════════════════════════
# ISSUE 3: Objection label blocks stage progression entirely
# From Call 3356466918 (Antonia) — "I'm very far away from you"
# ════════════════════════════════════════════════════════════════════════════

def analyze_issue_3(client):
    sep("ISSUE 3: [Objection] blocks all stage progression")
    print("""
Root hypothesis: Once ANY location/distance phrase appears, the rebuttal flag fires
EVERY SUBSEQUENT TURN because the phrase persists in the 3-turn window. The stage
logic never advances to [Insurance] because PRIORITY OVERRIDE #2 preempts it.

We'll replay the Antonia call (3356466918) segs 16-30 where "I'm very far away from
you" triggers the block.
""")

    # Antonia call segs 1-14 (background context)
    base_segs = [
        {"speaker": "agent",  "text": "Hello?"},
        {"speaker": "caller", "text": "Hello, yes it is Antonia."},
        {"speaker": "agent",  "text": "Hi Antonia. How are you doing today?"},
        {"speaker": "caller", "text": "Not so good."},
        {"speaker": "agent",  "text": "I'm sorry to hear that. Is this about getting some help?"},
        {"speaker": "caller", "text": "Yep, I am."},
        {"speaker": "agent",  "text": "I'm glad you reached out. What's going on?"},
        {"speaker": "caller", "text": "Yes."},
        {"speaker": "agent",  "text": "What can I help you with today?"},
        {"speaker": "caller", "text": "Okay. What do I do from here?"},
        {"speaker": "agent",  "text": "Let me get some info from you. Are you looking to go today?"},
        {"speaker": "caller", "text": "Like today."},
        {"speaker": "agent",  "text": "Great. What are you struggling with?"},
        {"speaker": "caller", "text": "I mean, because I've already had a week off from work due to some other thing, but then today I called in."},
    ]

    # The objection + aftermath turns
    loop_turns = [
        ("agent",  "I see. What substance are you dealing with?"),
        ("caller", "I'm very far away from you."),           # ← TRIGGERS OBJECTION
        ("agent",  "We're nationwide, we can help you. Where are you located?"),
        ("caller", "Which one is it?"),                       # moved past objection
        ("agent",  "We have locations all over. Let me look at what's near you."),
        ("caller", "Okay. All right. And then also have this other one going on too because I didn't know what to do"),
        ("agent",  "No worries. What substance are you struggling with?"),
        ("caller", "Well, you know, I didn't know. Someone got me into one, maybe into one here in Santa Rosa, but this other one"),
        ("agent",  "We can look at all your options. What about insurance?"),
        ("caller", "No, no, I'm not. I'm not. I'm not. I'm just taking, I just will take the first one that will help me"),
        ("agent",  "Perfect. Do you have insurance?"),
        ("caller", "Okay."),
        ("agent",  "Do you have any insurance coverage?"),
        ("caller", "Alcohol. I mean, like things are getting to the point where I'm going to lose my whole career"),
    ]

    print("  Tracking rebuttal flag across each turn:\n")
    segs = base_segs.copy()
    for speaker, text in loop_turns:
        segs.append({"speaker": speaker, "text": text})
        if speaker != "caller":
            continue

        rebuttal = detect_active_rebuttal(segs)
        caller_window = [s["text"] for s in segs if s["speaker"] == "caller"][-3:]
        result, label, _, checklist = ask_claude(segs, client)

        print(f"  seg {len(segs)}  CALLER: \"{text[:70]}\"")
        print(f"          Caller 3-turn window:")
        for cw in caller_window:
            print(f"            · \"{cw[:60]}\"")
        print(f"          _detect_active_rebuttal → {rebuttal!r}   {'⚠️  PHANTOM — objection already handled' if rebuttal and 'far away' not in text.lower() and 'located' not in text.lower() else ''}")
        print(f"          {checklist}")
        print(f"          → CARD: {result[:90]}")
        print(f"          → LABEL: [{label}]")
        print()
        time.sleep(0.3)

    print("""
ROOT CAUSE IDENTIFIED:
  "I'm very far away from you" matches the "local" trigger ("near me", "in my area"...
  wait — actually it doesn't match any trigger exactly. Let's check:

  local triggers: ["stay local", "don't want to travel", "close to home", "near me", "in my area"]
  "I'm very far away from you" → NONE of these match literally.

  BUT the system prompt says:
  "Location/local → We're an admissions office with locations nationwide"
  And Claude is INFERRING the objection from the phrase "far away" even without the
  Python flag, because the transcript text alone gives Claude enough signal.

  This is actually a DIFFERENT bug than Issue 1:
  - Issue 1: Python flag persists in window (code bug)
  - Issue 3: Claude infers objection from transcript text WITHOUT the Python flag
             (system prompt too sensitive — any distance/location phrase triggers [Objection])

  The system prompt says "Patient raised location / outpatient / IOP..." objection —
  Claude treats "I'm far away" as a location objection even though it's a practical
  statement, not a resistance to treatment.

  Furthermore: even after the agent says "We're nationwide", the NEXT caller turn
  ("Which one is it?") shows the patient ACCEPTED the answer. But Claude doesn't know
  the objection was resolved because there's no "objection resolved" signal.

  COMPOUND EFFECT:
  Priority Override #2 fires BEFORE stage checks. So even at seg 20+ when insurance
  is overdue, if any location mention is in context, [Objection] takes priority and
  [Insurance] never fires.

FIX NEEDED:
  A. Add "objection resolved" detection: if the agent has given the standard rebuttal
     AND the caller's VERY NEXT response is neutral/accepting, clear the flag.
  B. In the system prompt: explicitly state that once the agent delivers the location
     rebuttal and the patient moves on, the location objection is resolved — do NOT
     repeat [Objection] for the same topic.
  C. Narrower trigger phrases: "I don't want to travel" / "I want to stay local" /
     "can you come to me" rather than any mention of distance/location.
  D. Stage progression should NOT be blocked by a resolved objection — add rule:
     "If the patient's last message does not contain a new objection phrase, resume
     stage flow even if a prior objection was mentioned earlier in the call."
""")


# ════════════════════════════════════════════════════════════════════════════
# SUMMARY
# ════════════════════════════════════════════════════════════════════════════

def print_summary():
    sep("SUMMARY — ROOT CAUSES & FIX PRIORITY")
    print("""
┌──────────────────────────────────────────────────────────────────────────┐
│ ISSUE 1: Location objection sticks (3-turn window too wide)             │
│                                                                          │
│ Where: _detect_active_rebuttal() — Python code                          │
│ Cause: Joins last 3 caller turns; transient "where are you located?"    │
│        persists 2 turns after agent already gave the rebuttal           │
│ Fix:   Check ONLY last 1 caller turn for location/local/outpatient      │
│        triggers (these resolve immediately). Keep 3-turn window for     │
│        persistent objections (suboxone, won't-go, specific facility).   │
│ Impact: HIGH — fires wrong card on 3 consecutive good turns             │
├──────────────────────────────────────────────────────────────────────────┤
│ ISSUE 2: Discovery loop — same question 10-15x                          │
│                                                                          │
│ Where: _detect_call_checklist() + system prompt stage 2                 │
│ Cause: asked_self_or_loved_one uses AGENT phrases only; caller saying   │
│        "my brother" / "for myself" doesn't trip the flag → checklist    │
│        shows "NOT asked" forever → Claude re-asks every turn            │
│ Fix A: Add caller-side detection ("brother","sister","myself","for me") │
│ Fix B: System prompt: "If caller mentions a person or says 'myself',   │
│        treat self/loved-one as answered and advance the stage."         │
│ Impact: HIGH — ruins rep experience, floods card panel with [Ask]       │
├──────────────────────────────────────────────────────────────────────────┤
│ ISSUE 3: [Objection] blocks stage progression (Priority Override #2)   │
│                                                                          │
│ Where: System prompt Priority Override #2 + context window              │
│ Cause: Claude infers location objection from any distance phrase.       │
│        Priority override fires BEFORE stage logic — [Insurance] never   │
│        fires while objection phrase is in the 12-turn context window.  │
│ Fix A: System prompt: add "If agent gave the rebuttal and caller        │
│        moved on (neutral/accepting response), objection is RESOLVED —  │
│        resume stage flow. Do not repeat [Objection] for same topic."   │
│ Fix B: Code: add _detect_objection_resolved() — if agent's last turn   │
│        contains the rebuttal phrase AND caller's last turn is neutral,  │
│        suppress rebuttal context from Claude's prompt entirely.         │
│ Impact: MEDIUM — prevents insurance/close stages from firing            │
└──────────────────────────────────────────────────────────────────────────┘

RECOMMENDED FIX ORDER:
  1. Issue 2 (caller-side checklist) — pure code, no prompt change, high ROI
  2. Issue 1 (1-turn window for transient triggers) — 2-line Python fix
  3. Issue 3 (objection resolved signal) — requires both code + prompt change
""")


if __name__ == "__main__":
    if not ANTHROPIC_API_KEY:
        print("ERROR: ANTHROPIC_API_KEY not set")
        sys.exit(1)

    client = anthropic.Anthropic(api_key=ANTHROPIC_API_KEY)

    issue = None
    for arg in sys.argv[1:]:
        if arg in ("1", "2", "3"):
            issue = int(arg)

    if issue == 1 or issue is None:
        analyze_issue_1(client)
    if issue == 2 or issue is None:
        analyze_issue_2(client)
    if issue == 3 or issue is None:
        analyze_issue_3(client)

    print_summary()
