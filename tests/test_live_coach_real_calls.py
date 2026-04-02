"""
Live Coach — Real Call Transcripts Test

Parses docs/good_call_transcripts.md (52 real CTM calls), replays the
caller dialogue through _generate_coaching() with the real Claude API,
and prints the coaching card that fires after each caller turn.

Run:
    python3 tests/test_live_coach_real_calls.py

Options (edit at bottom):
    MAX_CALLS   — how many of the 52 calls to run (default 5)
    MAX_CARDS   — max coaching cards to fire per call (default 8)
"""
import os, sys, re, asyncio, textwrap

os.environ.setdefault("SECRET_KEY", "test-secret-key-for-live-coach-tests-minimum-32-chars")
os.environ.setdefault("ENVIRONMENT", "development")
os.environ.setdefault("POSTGRES_PASSWORD", "testpassword")
os.environ.setdefault("POSTGRES_SERVER", "localhost")
os.environ.setdefault("POSTGRES_DB", "clarion_postgres")
os.environ.setdefault("REDIS_URL", "redis://localhost:6379/0")

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

import app.routes.live_coach_api as lc

# Suppress RAG (needs live DB + pgvector)
async def _no_rag(*a, **kw):
    return None
lc._retrieve_similar_chunk = _no_rag


# ─── Parser ───────────────────────────────────────────────────────────────────

def parse_calls(md_path: str) -> list[dict]:
    """
    Parse the markdown file into a list of call dicts:
      {id, date, duration, agent_name, caller_name, turns: [{speaker, text}]}

    Merges consecutive same-speaker fragments into single turns so Claude
    gets coherent utterances rather than 1-word bursts.
    """
    with open(md_path) as f:
        content = f.read()

    call_blocks = re.split(r"\n## Call \d+", content)
    calls = []

    for block in call_blocks[1:]:  # skip header
        # Metadata
        call_id_m = re.search(r"\*\*Call ID:\*\* (\S+)", block)
        agent_m   = re.search(r"\*\*Agent:\*\* (.+)", block)
        caller_m  = re.search(r"\*\*Caller:\*\* (.+?)(?:\s*\(|$)", block)
        date_m    = re.search(r"\*\*Date:\*\* (.+)", block)
        dur_m     = re.search(r"\*\*Duration:\*\* (.+)", block)

        agent_name  = agent_m.group(1).strip()  if agent_m  else "Rep"
        raw_caller  = caller_m.group(1).strip() if caller_m else "CALLER"
        call_id_val = call_id_m.group(1).strip() if call_id_m else "?"
        date_val    = date_m.group(1).strip()   if date_m   else ""
        dur_val     = dur_m.group(1).strip()    if dur_m    else ""

        # Transcript section
        transcript_m = re.search(r"### Transcript\n(.+)", block, re.DOTALL)
        if not transcript_m:
            continue
        transcript_raw = transcript_m.group(1).strip()
        if not transcript_raw or transcript_raw.startswith("(not available)"):
            continue

        # Collect all speaker prefixes that appear in the transcript
        all_prefixes = set(
            m.group(1).strip()
            for m in re.finditer(r"^([^:\n]+):", transcript_raw, re.MULTILINE)
            if m.group(1).strip()
        )

        # Identify agent vs caller prefixes.
        # Many calls use generic "REP:"/"CALLER:" labels.
        # Others use actual names (e.g. "Adolfo Castellano:", "HEATHER CONTE:").
        agent_prefixes = set()
        caller_prefixes = set()

        for p in all_prefixes:
            p_upper = p.upper()
            # Generic labels
            if p_upper in ("REP", "CALLER"):
                if p_upper == "REP":
                    agent_prefixes.add(p)
                else:
                    caller_prefixes.add(p)
            # Named agent match
            elif agent_name not in ("Unknown", "Rep") and (
                p == agent_name or p.lower().startswith(agent_name.split()[0].lower())
            ):
                agent_prefixes.add(p)
            # Everything else is the caller
            else:
                caller_prefixes.add(p)

        if not caller_prefixes:
            continue

        # Build raw turns
        raw_turns = []
        current_speaker = None
        current_text = []

        for line in transcript_raw.splitlines():
            line = line.strip()
            if not line:
                continue

            colon_pos = line.find(":")
            if colon_pos > 0:
                prefix = line[:colon_pos].strip()
                rest   = line[colon_pos+1:].strip()

                if prefix in agent_prefixes:
                    if current_speaker is not None:
                        raw_turns.append((current_speaker, " ".join(current_text)))
                    current_speaker = "agent"
                    current_text = [rest] if rest else []
                    continue
                elif prefix in caller_prefixes:
                    if current_speaker is not None:
                        raw_turns.append((current_speaker, " ".join(current_text)))
                    current_speaker = "caller"
                    current_text = [rest] if rest else []
                    continue

            # Continuation
            if current_speaker:
                current_text.append(line)

        if current_speaker:
            raw_turns.append((current_speaker, " ".join(current_text)))

        # Merge consecutive same-speaker fragments into single turn
        merged = []
        for speaker, text in raw_turns:
            text = text.strip()
            if not text:
                continue
            if merged and merged[-1]["speaker"] == speaker:
                merged[-1]["text"] += " " + text
            else:
                merged.append({"speaker": speaker, "text": text})

        if not merged:
            continue

        calls.append({
            "id":          call_id_val,
            "date":        date_val,
            "duration":    dur_val,
            "agent_name":  agent_name,
            "caller_name": raw_caller,
            "turns":       merged,
        })

    return calls


# ─── Runner ───────────────────────────────────────────────────────────────────

async def run_call(call: dict, max_cards: int):
    segments = []
    cards_fired = 0

    agent  = call["agent_name"]
    caller = call["caller_name"].title()  # "HEATHER CONTE" → "Heather Conte"

    print(f"\n{'═'*70}")
    print(f"  CALL {call['id']}  |  {call['date']}  |  {call['duration']}")
    print(f"  Agent: {agent}   Caller: {caller}")
    print(f"{'═'*70}\n")

    for turn in call["turns"]:
        speaker = turn["speaker"]
        text    = turn["text"]

        label = "PATIENT" if speaker == "caller" else "REP   "
        # Wrap long lines
        wrapped = textwrap.fill(text, width=65, subsequent_indent="          ")
        print(f"  {label}: {wrapped}")

        segments.append({"speaker": speaker, "text": text})

        # Fire coaching card after every caller turn (up to max_cards)
        if speaker == "caller" and cards_fired < max_cards:
            seg_num = len(segments)
            card = await lc._generate_coaching(
                transcript_segments=list(segments),
                lead_info=None,
                rep_name=agent,
                org_name="Maple Moon Recovery",
            )
            cards_fired += 1
            if card:
                print(f"\n  ┌─ CARD (seg {seg_num}) {'─'*44}")
                wrapped_card = textwrap.fill(card, width=62, subsequent_indent="  │  ")
                print(f"  │  {wrapped_card}")
                print(f"  └{'─'*57}\n")
            else:
                print(f"  [no card — seg {seg_num}]\n")

    print(f"\n  → {cards_fired} coaching cards fired across {len(call['turns'])} turns.\n")


async def main(max_calls=5, max_cards=8):
    md_path = os.path.join(
        os.path.dirname(os.path.dirname(__file__)),
        "docs", "good_call_transcripts.md"
    )
    calls = parse_calls(md_path)
    print(f"\nLoaded {len(calls)} calls from {md_path}")
    print(f"Running first {max_calls} calls, up to {max_cards} coaching cards each.\n")

    for call in calls[:max_calls]:
        await run_call(call, max_cards=max_cards)

    print(f"\n{'═'*70}")
    print(f"  Done. Ran {max_calls} real CTM calls through the coaching AI.")
    print(f"{'═'*70}\n")


if __name__ == "__main__":
    MAX_CALLS = 5   # ← change to run more/fewer calls
    MAX_CARDS = 8   # ← max coaching cards per call (avoids hundreds of API calls)
    asyncio.run(main(MAX_CALLS, MAX_CARDS))
