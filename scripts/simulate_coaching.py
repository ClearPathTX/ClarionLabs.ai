"""
Replay real CTM transcripts through the coaching model.

Parses docs/good_call_transcripts.md → plays each call turn-by-turn →
fires the coaching model after each CALLER turn (mirrors production) →
prints what card fires.

Usage:
    python scripts/simulate_coaching.py              # 6 sampled calls
    python scripts/simulate_coaching.py --all        # all calls with transcripts
    python scripts/simulate_coaching.py --call N     # single call by index (0-based)
"""

import re
import sys
import os
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import anthropic

# ── Config ────────────────────────────────────────────────────────────────────

MD_PATH = "docs/good_call_transcripts.md"
ANTHROPIC_API_KEY = os.environ.get("ANTHROPIC_API_KEY", "")

# ── System prompt (copied verbatim from live_coach_api.py) ────────────────────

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
→ If yes (private carrier): "Great, [carrier] is one we work with. Let me pull that up."
→ If Medicaid/Medicare: "We actually work with private insurance plans — we don't accept Medicaid or Medicare directly. But there's SAMHSA at 1-800-662-4357 that can connect you with free resources, and we can also look at private pay options. Is there any private insurance through an employer or family member?"
→ If no insurance: "No worries at all — we can look at private pay options. There's also SAMHSA at 1-800-662-4357 for free referrals."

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
   IMPORTANT: If the rep already gave the rebuttal above and the patient's last response was neutral or accepting (e.g. "okay", "which one?", "alright"), the objection is RESOLVED. Do NOT repeat [Objection]. Resume the stage flow.

FORMAT — every response must follow this exactly:
[Label] "exact words for the rep to say, in quotes"

Labels: [Ask] [Empathy] [Insurance] [Objection] [Close]
- One label per response. Max 2 sentences in quotes.
- Respond directly to what the patient just said. Sound natural spoken aloud.
- Never repeat words the rep just said.
- Always output a line. Do not output SKIP."""


# ── Parser ────────────────────────────────────────────────────────────────────

def parse_calls(md_path: str) -> list:
    with open(md_path) as f:
        content = f.read()

    raw_calls = content.split("\n## Call ")[1:]
    calls = []

    for raw in raw_calls:
        def _get(pattern):
            m = re.search(pattern, raw)
            return m.group(1).strip() if m else ""

        call_id = _get(r"\*\*Call ID:\*\*\s*(\S+)")
        agent = _get(r"\*\*Agent:\*\*\s*(.+)")
        duration = _get(r"\*\*Duration:\*\*\s*(.+)")
        outcome = _get(r"\*\*Outcome:\*\*\s*(.+)")

        if "### Transcript" not in raw:
            continue
        transcript_raw = raw.split("### Transcript")[1].strip()
        lines = [l.strip() for l in transcript_raw.split("\n") if l.strip()]
        lines = [l for l in lines if not l.startswith("(") and not l.startswith("#")]

        if len(lines) < 5:
            continue

        # Normalize turns: detect speaker from "Name: text" format
        agent_name = agent.strip() if agent and agent.lower() not in ("unknown", "") else None
        turns = []
        for line in lines:
            if ":" not in line:
                continue
            prefix, _, text = line.partition(":")
            text = text.strip()
            if not text:
                continue
            prefix_lower = prefix.lower().strip()
            # Caller detection: common caller labels
            if prefix_lower in ("caller", "patient", "client"):
                speaker = "caller"
            elif agent_name and agent_name.lower() in prefix_lower:
                speaker = "agent"
            elif prefix_lower in ("rep", "agent", "admissions", "coordinator"):
                speaker = "agent"
            else:
                # Default: if no agent name match, guess by position (first speaker = agent for outbound?
                # Actually for admissions inbound the agent typically answers first)
                # We'll label as agent if it looks like an intro, else caller
                text_lower = text.lower()
                if any(w in text_lower for w in ["good morning", "good afternoon", "admissions", "my name is", "how can i help"]):
                    speaker = "agent"
                else:
                    speaker = "caller"

            turns.append({"speaker": speaker, "text": text})

        if len(turns) < 5:
            continue

        calls.append({
            "call_id": call_id,
            "agent": agent,
            "duration": duration,
            "outcome": outcome,
            "turns": turns,
        })

    return calls


# ── Checklist (mirrored from live_coach_api.py) ───────────────────────────────

def _detect_call_checklist(segments: list) -> dict:
    rep_text = " ".join(s.get("text", "").lower() for s in segments if s.get("speaker") == "agent")
    caller_text = " ".join(s.get("text", "").lower() for s in segments if s.get("speaker") == "caller")
    rep_turns = [s for s in segments if s.get("speaker") == "agent"]
    # Fix 2: caller-side detection — if caller revealed who needs help, mark as answered
    caller_revealed_who = any(w in caller_text for w in [
        "for myself", "for me ", "it's me", "i need help", "i'm calling for myself",
        "my brother", "my sister", "my son", "my daughter", "my husband",
        "my wife", "my mom", "my dad", "my father", "my mother",
        "my friend", "my partner", "my boyfriend", "my girlfriend",
        "someone i love", "a family member",
    ])
    # Fix 5: if caller gave a date of birth they are clearly calling for themselves
    caller_gave_dob = bool(re.search(r"\b\d{1,2}[/\-]\d{1,2}[/\-]\d{2,4}\b|\b\d{8}\b", caller_text))
    return {
        "asked_self_or_loved_one": (
            any(p in rep_text for p in [
                "yourself or", "for yourself", "for you or", "loved one",
                "someone you care about", "family member", "friend of yours",
                "is this for you", "calling for yourself",
            ])
            or caller_revealed_who
            or caller_gave_dob
        ),
        "built_rapport": len(rep_turns) >= 3,
        "explained_two_step": any(p in rep_text for p in [
            "two-step", "2-step", "two step", "2 step",
            "two part", "2 part", "two stages", "intake process",
        ]),
        "asked_insurance": (
            any(p in rep_text for p in [
                "insurance", "coverage", "benefits",
                "do you have insurance", "what insurance", "type of coverage",
            ])
            or any(w in caller_text for w in [
                "i have insurance", "i have aetna", "i have cigna", "i have blue cross",
                "i have bcbs", "i have united", "i have humana", "i have anthem",
                "i have tricare", "i have kaiser", "i have ambetter", "i have molina",
                "my insurance", "i'm insured", "really good insurance", "great insurance",
                "through my employer", "through my job", "through my wife", "through my husband",
                "through my parent", "no insurance", "self-pay", "self pay",
                "private pay", "out of pocket", "don't have insurance", "i have medical mutual",
                "i have primera", "i have regence",
            ])
        ),
        "insurance_answered": any(w in caller_text for w in [
            "aetna", "cigna", "blue cross", "bcbs", "united", "humana", "anthem",
            "tricare", "kaiser", "ambetter", "molina", "medical mutual", "primera",
            "regence", "no insurance", "don't have", "self-pay", "self pay",
            "private pay", "out of pocket",
        ]),
        "caller_has_government_insurance_only": (
            any(w in caller_text for w in ["medicaid", "medicare", "medi-cal", "medi cal"])
            and not any(w in caller_text for w in [
                "aetna", "cigna", "blue cross", "bcbs", "united", "humana", "anthem",
                "tricare", "kaiser", "ambetter", "molina", "medical mutual", "primera",
                "regence", "private", "employer", "through my job",
            ])
        ),
    }


def _detect_active_rebuttal(segments: list):
    # Fix 1: transient objections check last 1 caller turn only;
    # persistent objections keep 3-turn window.
    all_caller = [s for s in segments if s.get("speaker") == "caller"]
    if not all_caller:
        return None
    last_1 = all_caller[-1]["text"].lower()
    last_3 = " ".join(s["text"].lower() for s in all_caller[-3:])
    transient_map = {
        "location": ["where are you located", "what state", "where is the facility", "where are you based"],
        "local": ["stay local", "don't want to travel", "close to home", "near me", "in my area"],
        "outpatient": ["outpatient", "iop", "php", "partial hospitalization"],
        "aa_na": ["aa meeting", "na meeting", "alcoholics anonymous", "narcotics anonymous", "12 step"],
        "therapist": ["talk line", "just want to talk to someone", "just need someone to talk to"],
    }
    for key, triggers in transient_map.items():
        if any(t in last_1 for t in triggers):
            return key
    persistent_map = {
        "suboxone": ["methadone", "suboxone", "medication assisted", "buprenorphine", "vivitrol"],
        "wont_go": ["won't get help", "refuses to go", "not willing", "doesn't want to go", "won't go"],
        "intervention": ["intervention", "interventionist"],
        "specific_facility": ["specific facility", "looking for a specific", "i want to go to"],
    }
    for key, triggers in persistent_map.items():
        if any(t in last_3 for t in triggers):
            return key
    return None


def _detect_objection_resolved(segments: list) -> bool:
    # Fix 3: if agent gave the rebuttal and caller accepted, suppress rebuttal context
    agent_turns = [s for s in segments if s.get("speaker") == "agent"]
    caller_turns = [s for s in segments if s.get("speaker") == "caller"]
    if not agent_turns or not caller_turns:
        return False
    last_agent = agent_turns[-1]["text"].lower()
    last_caller = caller_turns[-1]["text"].lower()
    agent_gave_rebuttal = any(p in last_agent for p in [
        "locations nationwide", "two-step", "find what's covered",
        "find what fits", "all options", "we can help with that",
        "we can absolutely help", "nationwide",
    ])
    caller_accepted = (
        len(last_caller.split()) <= 20
        and not any(t in last_caller for t in [
            "don't want", "won't", "can't", "not willing", "refuse",
            "too far", "outpatient", "suboxone", "methadone", "no i",
        ])
    )
    return agent_gave_rebuttal and caller_accepted


# ── Core coaching call (sync, no asyncio needed for simulation) ───────────────

def generate_coaching_sync(segments: list, agent: str, client: anthropic.Anthropic) -> str:
    recent_segments = segments[-12:]
    transcript_text = "\n".join(
        f"{'PATIENT' if s['speaker'] == 'caller' else 'REP'}: {s['text']}"
        for s in recent_segments
        if s['speaker'] != 'unknown'
    )

    call_context = f"Call direction: inbound\nRep: {agent}\n\n" if agent else "Call direction: inbound\n\n"

    checklist = _detect_call_checklist(segments)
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
    if not checklist["explained_two_step"] and seg_count >= 14:
        stage_items.append("Two-Step NOT introduced yet — overdue")
    if checklist["caller_has_government_insurance_only"]:
        stage_items.append("⚠️ caller mentioned Medicaid/Medicare only — we do NOT accept these, pivot to private pay or SAMHSA")
    checklist_context = "Call state: " + ", ".join(stage_items) + "\n"

    rebuttal = _detect_active_rebuttal(segments)
    if rebuttal and _detect_objection_resolved(segments):
        rebuttal = None
    rebuttal_context = f"⚠️ Patient raised objection: '{rebuttal}' — rep needs the rebuttal for this.\n" if rebuttal else ""

    patient_turns = [s for s in segments if s.get("speaker") == "caller"]
    last_patient_text = patient_turns[-1]["text"].strip() if patient_turns else ""
    patient_context = f'Patient just said: "{last_patient_text}"\n\n' if last_patient_text else ""

    user_message = (
        f"{call_context}"
        f"{patient_context}"
        f"{checklist_context}"
        f"{rebuttal_context}"
        f"Conversation so far:\n{transcript_text}\n\n"
        f"What should the rep say next?"
    )

    response = client.messages.create(
        model="claude-haiku-4-5-20251001",
        max_tokens=120,
        system=_COACHING_SYSTEM,
        messages=[{"role": "user", "content": user_message}],
    )
    return response.content[0].text.strip()


# ── Simulator ─────────────────────────────────────────────────────────────────

def simulate_call(call: dict, client: anthropic.Anthropic, call_num: int, total: int):
    turns = call["turns"]
    agent = call["agent"] or "Unknown Agent"
    call_id = call["call_id"]
    outcome = call["outcome"][:80] if call["outcome"] else "—"

    print(f"\n{'='*70}")
    print(f"CALL {call_num}/{total}  |  ID: {call_id}  |  Agent: {agent}")
    print(f"Duration: {call['duration']}  |  Outcome: {outcome}")
    print(f"Turns: {len(turns)}")
    print(f"{'='*70}")

    # Count how many agent vs caller turns (sanity check)
    agent_turns = sum(1 for t in turns if t["speaker"] == "agent")
    caller_turns_count = sum(1 for t in turns if t["speaker"] == "caller")
    print(f"Speaker split — Agent: {agent_turns}, Caller: {caller_turns_count}")

    if caller_turns_count == 0:
        print("  ⚠️  No caller turns detected — skipping (speaker normalization failed)")
        return {"skipped": True}

    segments = []
    cards = []
    label_counts = {}

    max_turns = int(os.environ.get("SIM_MAX_TURNS", "40"))
    for turn in turns[:max_turns]:
        segments.append(turn)
        seg_count = len(segments)

        if turn["speaker"] != "caller":
            continue  # only coach after caller turns

        # Show the caller line
        caller_text = turn["text"][:100]
        print(f"\n  seg {seg_count:2d}  CALLER: {caller_text}")

        try:
            card = generate_coaching_sync(segments, agent, client)
            cards.append(card)

            # Extract label
            label_match = re.match(r"\[(\w+)\]", card)
            label = label_match.group(1) if label_match else "???"
            label_counts[label] = label_counts.get(label, 0) + 1

            print(f"           → {card[:100]}")
            time.sleep(0.3)  # avoid rate limiting

        except Exception as e:
            print(f"           ⚠️  Claude error: {e}")
            time.sleep(1)

    print(f"\n  SUMMARY: {len(cards)} cards fired across {len(turns)} turns")
    if label_counts:
        label_str = "  |  ".join(f"[{k}]×{v}" for k, v in sorted(label_counts.items(), key=lambda x: -x[1]))
        print(f"  Labels:  {label_str}")

    return {"cards": cards, "label_counts": label_counts, "total_turns": len(turns)}


def main():
    all_flag = "--all" in sys.argv
    single_idx = None
    for arg in sys.argv[1:]:
        if arg.startswith("--call"):
            parts = arg.split("=")
            if len(parts) == 2:
                single_idx = int(parts[1])
            elif sys.argv.index(arg) + 1 < len(sys.argv):
                try:
                    single_idx = int(sys.argv[sys.argv.index(arg) + 1])
                except ValueError:
                    pass

    if not ANTHROPIC_API_KEY:
        print("ERROR: ANTHROPIC_API_KEY not set")
        sys.exit(1)

    client = anthropic.Anthropic(api_key=ANTHROPIC_API_KEY)

    print(f"Parsing {MD_PATH}...")
    calls = parse_calls(MD_PATH)
    print(f"Found {len(calls)} calls with usable transcripts\n")

    if single_idx is not None:
        if single_idx >= len(calls):
            print(f"ERROR: index {single_idx} out of range (0–{len(calls)-1})")
            sys.exit(1)
        to_run = [(single_idx, calls[single_idx])]
    elif all_flag:
        to_run = list(enumerate(calls))
    else:
        # Representative sample: spread across the list
        n = len(calls)
        indices = sorted(set([
            0,
            n // 5,
            2 * n // 5,
            3 * n // 5,
            4 * n // 5,
            n - 1,
        ]))
        indices = [i for i in indices if i < n]
        to_run = [(i, calls[i]) for i in indices]

    print(f"Running simulation on {len(to_run)} call(s)...")

    all_results = []
    for rank, (_, call) in enumerate(to_run, 1):
        result = simulate_call(call, client, rank, len(to_run))
        all_results.append(result)

    # Global summary
    non_skipped = [r for r in all_results if not r.get("skipped")]
    if non_skipped:
        total_cards = sum(len(r.get("cards", [])) for r in non_skipped)
        total_turns = sum(r.get("total_turns", 0) for r in non_skipped)
        all_labels = {}
        for r in non_skipped:
            for k, v in r.get("label_counts", {}).items():
                all_labels[k] = all_labels.get(k, 0) + v
        print(f"\n{'='*70}")
        print(f"GLOBAL SUMMARY — {len(non_skipped)} calls, {total_turns} turns, {total_cards} cards")
        if total_turns > 0:
            print(f"Cards per turn: {total_cards/total_turns:.2f}")
        if all_labels:
            label_str = "  |  ".join(f"[{k}]×{v}" for k, v in sorted(all_labels.items(), key=lambda x: -x[1]))
            print(f"Label breakdown: {label_str}")


if __name__ == "__main__":
    main()
