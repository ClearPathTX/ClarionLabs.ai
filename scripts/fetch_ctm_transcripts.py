"""
Fetch CTM call details + transcriptions for all calls in good_call_transcripts.md
and fill in the Outcome, Notes, and Transcript sections.

Usage:
    python scripts/fetch_ctm_transcripts.py
"""

import re
import time
import requests

CTM_AUTH = "YTM4OTk1NGQ2YmMyNzVkODgyMmMyNjQxYTA1NzMxZGEwN2VhY2I0NTplNjZmOGFjMTU3OWFlYmNmYmU0MzlmYTk4MWQ0ZWU5ODQwNmE="
CTM_ACCOUNT_ID = "389954"
BASE_URL = f"https://api.calltrackingmetrics.com/api/v1/accounts/{CTM_ACCOUNT_ID}"
HEADERS = {"Authorization": f"Basic {CTM_AUTH}"}
MD_PATH = "docs/good_call_transcripts.md"


def fetch_call_details(call_id: str) -> dict:
    url = f"{BASE_URL}/calls/{call_id}"
    r = requests.get(url, headers=HEADERS, timeout=15)
    if r.status_code == 200:
        return r.json()
    print(f"  [WARN] Call details {call_id}: HTTP {r.status_code}")
    return {}


def parse_outcome_from_details(details: dict) -> str:
    """Extract the most useful outcome info from CTM call data."""
    if not details:
        return "(to be filled)"
    parts = []
    # Tags (vob, admitted, booked, etc.)
    tags = details.get("tag_list") or details.get("tags") or []
    if isinstance(tags, list) and tags:
        tag_names = [t.get("name", t) if isinstance(t, dict) else str(t) for t in tags]
        parts.append("tags: " + ", ".join(tag_names))
    # Sale/conversion
    sale = details.get("sale") or {}
    if sale.get("conversion"):
        parts.append(f"CONVERSION | value: {sale.get('value', '0')}")
    # Status
    status = details.get("status") or details.get("dial_status") or ""
    if status:
        parts.append(f"status: {status}")
    # Duration
    duration = details.get("duration")
    if duration:
        mins, secs = divmod(int(duration), 60)
        parts.append(f"duration: {mins}m{secs:02d}s")
    return " | ".join(parts) if parts else "(to be filled)"


def extract_transcript_from_details(details: dict) -> str:
    """Pull transcription_text from the call detail response (already diarized)."""
    text = (details.get("transcription_text") or "").strip()
    return text


def parse_existing_calls(content: str) -> list:
    """Parse the markdown into a list of call dicts."""
    raw_calls = content.split("\n## Call ")[1:]
    calls = []
    for raw in raw_calls:
        c = {}
        c["raw"] = raw

        m = re.search(r"\*\*Call ID:\*\*\s*(\S+)", raw)
        c["call_id"] = m.group(1) if m else None

        m = re.search(r"\*\*Date:\*\*\s*(.+)", raw)
        c["date"] = m.group(1).strip() if m else ""

        m = re.search(r"\*\*Duration:\*\*\s*(.+)", raw)
        c["duration"] = m.group(1).strip() if m else ""

        m = re.search(r"\*\*Caller:\*\*\s*(.+)", raw)
        c["caller"] = m.group(1).strip() if m else ""

        m = re.search(r"\*\*Called Number:\*\*\s*(.+)", raw)
        c["called_number"] = m.group(1).strip() if m else ""

        m = re.search(r"\*\*Agent:\*\*\s*(.+)", raw)
        c["agent"] = m.group(1).strip() if m else ""

        m = re.search(r"\*\*Outcome:\*\*\s*(.+)", raw)
        c["outcome"] = m.group(1).strip() if m else "(to be filled)"

        m = re.search(r"\*\*Notes:\*\*\s*(.+)", raw)
        c["notes"] = m.group(1).strip() if m else "(to be filled)"

        # Extract heading (e.g. "1 — ID: 2811138350")
        heading_m = re.match(r"(.+?)\n", raw)
        c["heading"] = heading_m.group(1).strip() if heading_m else f"— ID: {c['call_id']}"

        # Check if transcript already exists
        if "### Transcript" in raw:
            transcript_part = raw.split("### Transcript")[1].strip()
            existing_lines = [l for l in transcript_part.split("\n") if l.strip()]
            c["has_transcript"] = len(existing_lines) >= 3
            c["existing_transcript"] = transcript_part.strip() if c["has_transcript"] else ""
        else:
            c["has_transcript"] = False
            c["existing_transcript"] = ""

        calls.append(c)
    return calls


def build_call_block(c: dict) -> str:
    """Render one call entry as markdown."""
    transcript = c.get("existing_transcript") or c.get("fetched_transcript") or "(not available)"
    return (
        f"## Call {c['heading']}\n"
        f"**Call ID:** {c['call_id']}  \n"
        f"**Date:** {c['date']}  \n"
        f"**Duration:** {c['duration']}  \n"
        f"**Caller:** {c['caller']}  \n"
        f"**Called Number:** {c['called_number']}  \n"
        f"**Agent:** {c['agent']}  \n"
        f"**Outcome:** {c['outcome']}  \n"
        f"**Notes:** {c['notes']}  \n"
        f"\n"
        f"### Transcript\n"
        f"\n"
        f"{transcript}\n"
    )


def main():
    with open(MD_PATH, "r") as f:
        content = f.read()

    header = content.split("\n## Call ")[0]
    calls = parse_existing_calls(content)

    print(f"Found {len(calls)} calls. {sum(1 for c in calls if c['has_transcript'])} already have transcripts.\n")

    for i, c in enumerate(calls):
        call_id = c["call_id"]
        print(f"[{i+1}/{len(calls)}] Call {call_id} — ", end="", flush=True)

        details = fetch_call_details(call_id)
        if details:
            # Outcome
            outcome = parse_outcome_from_details(details)
            if "(to be filled)" in c["outcome"] or not c["outcome"]:
                c["outcome"] = outcome

            # Notes: AI summary + keyword spots
            if "(to be filled)" in c["notes"] or not c["notes"]:
                notes_parts = []
                summary = (details.get("summary") or "").strip()
                if summary:
                    notes_parts.append(summary)
                spotted = details.get("spotted") or []
                if spotted:
                    keywords = list({s["keyword"] for s in spotted if s.get("keyword")})
                    notes_parts.append("Spotted: " + ", ".join(keywords[:10]))
                sentiment = (details.get("voice_analysis") or {}).get("sentiment")
                if sentiment is not None:
                    notes_parts.append(f"Sentiment: {sentiment:.2f}")
                c["notes"] = " | ".join(notes_parts) if notes_parts else "(to be filled)"

            # Transcript from call detail response
            if not c["has_transcript"]:
                transcript = extract_transcript_from_details(details)
                if transcript:
                    c["fetched_transcript"] = transcript
                    print(f"transcript from detail ({len(transcript)} chars)")
                else:
                    c["fetched_transcript"] = "(not available)"
                    print("no transcript in detail")
            else:
                print("transcript already present")

            print(f"  outcome={outcome[:60]!r}")
        else:
            print("no details fetched")

        time.sleep(0.3)

    # Rebuild the markdown
    blocks = [build_call_block(c) for c in calls]
    new_content = header + "\n" + "\n---\n\n".join(blocks)

    with open(MD_PATH, "w") as f:
        f.write(new_content)

    filled = sum(1 for c in calls if c.get("fetched_transcript") and "not available" not in c.get("fetched_transcript", ""))
    already = sum(1 for c in calls if c["has_transcript"])
    total_with_transcript = already + filled
    print(f"\nDone. {already} already had transcripts. {filled} newly fetched from call detail API.")
    print(f"Total calls with transcripts: {total_with_transcript}/52. File updated: {MD_PATH}")


if __name__ == "__main__":
    main()
