"""
Download CTM call recordings and transcribe via OpenAI Whisper (gpt-4o-transcribe).
Then use GPT-4o to label speakers (REP vs CALLER) and write results back to good_call_transcripts.md.

Usage:
    python scripts/transcribe_ctm_recordings.py

Cost estimate: ~$0.006/min × ~15min avg × 49 calls ≈ $4.40 total
"""

import re
import os
import time
import json
import tempfile
import requests
from openai import OpenAI

CTM_AUTH = "YTM4OTk1NGQ2YmMyNzVkODgyMmMyNjQxYTA1NzMxZGEwN2VhY2I0NTplNjZmOGFjMTU3OWFlYmNmYmU0MzlmYTk4MWQ0ZWU5ODQwNmE="
CTM_ACCOUNT_ID = "389954"
BASE_URL = f"https://api.calltrackingmetrics.com/api/v1/accounts/{CTM_ACCOUNT_ID}"
CTM_HEADERS = {"Authorization": f"Basic {CTM_AUTH}"}

OPENAI_API_KEY = os.environ.get("OPENAI_API_KEY", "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")
MD_PATH = "docs/good_call_transcripts.md"

openai_client = OpenAI(api_key=OPENAI_API_KEY)

REP_PHRASES = [
    "admissions", "two-step", "two step", "2-step", "insurance verification",
    "clinical assessment", "maple moon", "we can definitely help",
    "yourself or a loved one", "offset the cost", "private pay",
    "1,000 per day", "25,000 for 30", "SAMHSA", "i'm going to",
    "let me get", "let me look", "date of birth", "what's your",
    "who am i speaking with", "my name is", "i'm the admissions"
]


def fetch_call_details(call_id: str) -> dict:
    r = requests.get(f"{BASE_URL}/calls/{call_id}", headers=CTM_HEADERS, timeout=15)
    return r.json() if r.status_code == 200 else {}


def download_recording(audio_url: str):
    """Download the call recording audio. Returns raw bytes or None."""
    r = requests.get(audio_url, headers=CTM_HEADERS, timeout=60, stream=True)
    if r.status_code == 200:
        return r.content
    print(f"  [WARN] Recording download failed: HTTP {r.status_code}")
    return None


def compress_audio(input_path: str, output_path: str) -> bool:
    """Use ffmpeg to convert audio to mono 16kHz MP3 (~3MB per 30min). Returns True on success."""
    import subprocess
    try:
        result = subprocess.run(
            [
                "ffmpeg", "-y", "-i", input_path,
                "-ac", "1",          # mono
                "-ar", "16000",      # 16kHz sample rate
                "-ab", "16k",        # 16kbps bitrate (~3.6MB/30min)
                "-f", "mp3",
                output_path,
            ],
            capture_output=True, timeout=120
        )
        return result.returncode == 0
    except Exception as e:
        print(f"  [WARN] ffmpeg failed: {e}")
        return False


def transcribe_audio(audio_bytes: bytes, call_id: str):
    """Send audio to OpenAI gpt-4o-transcribe. Compresses with ffmpeg first to stay under 25MB."""
    raw_path = None
    compressed_path = None
    try:
        # Write raw download to temp file
        suffix = ".mp3"
        with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as f:
            f.write(audio_bytes)
            raw_path = f.name

        # Compress to mono 16kHz regardless of input size — keeps quality good + handles format issues
        compressed_path = raw_path.replace(suffix, "_compressed.mp3")
        ok = compress_audio(raw_path, compressed_path)
        send_path = compressed_path if ok else raw_path

        file_size_mb = os.path.getsize(send_path) / (1024 * 1024)
        if file_size_mb > 24:
            print(f"  [WARN] Compressed file still {file_size_mb:.1f}MB — may hit OpenAI limit")

        with open(send_path, "rb") as audio_file:
            result = openai_client.audio.transcriptions.create(
                model="gpt-4o-transcribe",
                file=audio_file,
                response_format="text",
            )
        # text response_format returns a plain string
        text = result if isinstance(result, str) else getattr(result, "text", str(result))
        return {"text": text}

    except Exception as e:
        print(f"  [ERROR] Whisper failed for {call_id}: {e}")
        return None
    finally:
        for p in [raw_path, compressed_path]:
            if p and os.path.exists(p):
                os.unlink(p)


def label_speakers(transcript_text: str, agent_name: str, direction: str) -> str:
    """
    Use GPT-4o to split the raw transcript into REP vs CALLER turns.
    Falls back to heuristic labeling if GPT call fails.
    """
    system = (
        "You are labeling a phone call transcript between an admissions rep and a caller.\n"
        f"The rep's name is: {agent_name or 'Rep'}\n"
        f"Call direction: {direction}\n\n"
        "Rules:\n"
        "- The rep works at a behavioral health admissions center. They use phrases like: "
        "'admissions', 'two-step process', 'insurance verification', 'clinical assessment', "
        "'yourself or a loved one', 'we can definitely help', 'date of birth', 'my name is'.\n"
        "- The caller is the patient or family member seeking help.\n"
        "- Output ONLY the labeled transcript in this exact format, one turn per line:\n"
        "  REP: <text>\n"
        "  CALLER: <text>\n"
        "- Do not add any commentary, headers, or blank lines between turns.\n"
        "- Preserve the exact words, do not summarize.\n"
        "- If a segment is ambiguous, use context clues to decide."
    )
    try:
        response = openai_client.chat.completions.create(
            model="gpt-4o",
            max_tokens=4096,
            messages=[
                {"role": "system", "content": system},
                {"role": "user", "content": f"Label this transcript:\n\n{transcript_text}"},
            ],
        )
        return response.choices[0].message.content.strip()
    except Exception as e:
        print(f"  [WARN] Speaker labeling failed: {e} — using heuristic fallback")
        return heuristic_label(transcript_text)


def heuristic_label(text: str) -> str:
    """Simple heuristic: lines with rep phrases → REP, others → CALLER."""
    lines = [l.strip() for l in text.split("\n") if l.strip()]
    labeled = []
    last_speaker = "CALLER"
    for line in lines:
        line_lower = line.lower()
        is_rep = any(phrase in line_lower for phrase in REP_PHRASES)
        speaker = "REP" if is_rep else last_speaker
        labeled.append(f"{speaker}: {line}")
        last_speaker = speaker
    return "\n".join(labeled)


def parse_existing_calls(content: str) -> list:
    raw_calls = content.split("\n## Call ")[1:]
    calls = []
    for raw in raw_calls:
        c = {"raw": raw}

        def _get(pattern):
            m = re.search(pattern, raw)
            return m.group(1).strip() if m else ""

        c["call_id"] = _get(r"\*\*Call ID:\*\*\s*(\S+)")
        c["date"] = _get(r"\*\*Date:\*\*\s*(.+)")
        c["duration"] = _get(r"\*\*Duration:\*\*\s*(.+)")
        c["caller"] = _get(r"\*\*Caller:\*\*\s*(.+)")
        c["called_number"] = _get(r"\*\*Called Number:\*\*\s*(.+)")
        c["agent"] = _get(r"\*\*Agent:\*\*\s*(.+)")
        c["outcome"] = _get(r"\*\*Outcome:\*\*\s*(.+)") or "(to be filled)"
        c["notes"] = _get(r"\*\*Notes:\*\*\s*(.+)") or "(to be filled)"

        heading_m = re.match(r"(.+?)\n", raw)
        c["heading"] = heading_m.group(1).strip() if heading_m else f"— ID: {c['call_id']}"

        if "### Transcript" in raw:
            transcript_part = raw.split("### Transcript")[1].strip()
            existing_lines = [l for l in transcript_part.split("\n") if l.strip()]
            c["has_transcript"] = len(existing_lines) >= 3
            c["transcript"] = transcript_part.strip() if c["has_transcript"] else ""
        else:
            c["has_transcript"] = False
            c["transcript"] = ""

        calls.append(c)
    return calls


def build_call_block(c: dict) -> str:
    transcript = c.get("transcript") or "(not available)"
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

    missing = [c for c in calls if not c["has_transcript"]]
    print(f"Found {len(calls)} calls. {len(calls) - len(missing)} have transcripts. Transcribing {len(missing)} via Whisper.\n")

    newly_transcribed = 0

    for i, c in enumerate(calls):
        call_id = c["call_id"]

        if c["has_transcript"]:
            print(f"[{calls.index(c)+1}/{len(calls)}] {call_id} — already has transcript, skipping")
            continue

        print(f"[{calls.index(c)+1}/{len(calls)}] {call_id} — fetching details...", end=" ", flush=True)

        details = fetch_call_details(call_id)
        if not details:
            print("no details, skipping")
            continue

        audio_url = details.get("audio")
        if not audio_url:
            print("no audio URL, skipping")
            c["transcript"] = "(no recording available)"
            continue

        direction = details.get("direction", "inbound")
        agent_name = (details.get("agent") or {}).get("name") or c.get("agent", "Rep")
        duration_s = int(details.get("duration") or 0)
        duration_min = duration_s / 60

        # Skip very short calls (< 60s) — likely voicemail/hangup
        if duration_s < 60:
            print(f"call too short ({duration_s}s), skipping")
            c["transcript"] = f"(call too short to transcribe — {duration_s}s)"
            continue

        print(f"downloading ({duration_min:.1f}min)...", end=" ", flush=True)
        audio_bytes = download_recording(audio_url)
        if not audio_bytes:
            c["transcript"] = "(recording download failed)"
            continue

        print(f"transcribing ({len(audio_bytes)//1024}KB)...", end=" ", flush=True)
        result = transcribe_audio(audio_bytes, call_id)
        if not result:
            c["transcript"] = "(transcription failed)"
            continue

        raw_text = result.get("text", "").strip()
        if not raw_text:
            c["transcript"] = "(empty transcription)"
            print("empty")
            continue

        print(f"labeling speakers...", end=" ", flush=True)
        labeled = label_speakers(raw_text, agent_name, direction)
        c["transcript"] = labeled
        newly_transcribed += 1
        print(f"done ({len(labeled.splitlines())} lines)")

        # Save progress after every call in case of interruption
        blocks = [build_call_block(x) for x in calls]
        new_content = header + "\n" + "\n---\n\n".join(blocks)
        with open(MD_PATH, "w") as f:
            f.write(new_content)

        time.sleep(0.5)  # Rate limit

    # Final save
    blocks = [build_call_block(c) for c in calls]
    new_content = header + "\n" + "\n---\n\n".join(blocks)
    with open(MD_PATH, "w") as f:
        f.write(new_content)

    total_with = sum(1 for c in calls if c.get("transcript") and "not available" not in c.get("transcript", "") and "too short" not in c.get("transcript", ""))
    print(f"\nDone. {newly_transcribed} newly transcribed. {total_with}/52 calls now have transcripts.")
    print(f"File updated: {MD_PATH}")


if __name__ == "__main__":
    main()
