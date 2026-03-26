"""
Transcribe the long CTM calls (>23 min) that exceeded Whisper's 1400s limit.
Strategy: split into 20-min chunks with ffmpeg, transcribe each, concatenate.

Usage:
    python scripts/transcribe_long_calls.py
"""

import re
import os
import time
import tempfile
import subprocess
import requests
from openai import OpenAI

CTM_AUTH = "YTM4OTk1NGQ2YmMyNzVkODgyMmMyNjQxYTA1NzMxZGEwN2VhY2I0NTplNjZmOGFjMTU3OWFlYmNmYmU0MzlmYTk4MWQ0ZWU5ODQwNmE="
CTM_ACCOUNT_ID = "389954"
BASE_URL = f"https://api.calltrackingmetrics.com/api/v1/accounts/{CTM_ACCOUNT_ID}"
CTM_HEADERS = {"Authorization": f"Basic {CTM_AUTH}"}

OPENAI_API_KEY = os.environ.get("OPENAI_API_KEY", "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")
MD_PATH = "docs/good_call_transcripts.md"

CHUNK_SECONDS = 1200  # 20 minutes per chunk

openai_client = OpenAI(api_key=OPENAI_API_KEY)

# These are the calls that failed due to duration limit
LONG_CALL_IDS = [
    "2842913504",
    "2910548977",
    "2944737070",
    "3098999305",
    "3198790773",
    "3265506807",
    "3327837993",
    "3353634945",
    "3405365799",
    "3431799912",
    "3446263092",
    "3929933799",
]


def fetch_call_details(call_id):
    r = requests.get(f"{BASE_URL}/calls/{call_id}", headers=CTM_HEADERS, timeout=15)
    return r.json() if r.status_code == 200 else {}


def download_recording(audio_url):
    r = requests.get(audio_url, headers=CTM_HEADERS, timeout=120, stream=True)
    if r.status_code == 200:
        return r.content
    print(f"  [WARN] Recording download failed: HTTP {r.status_code}")
    return None


def compress_audio(input_path, output_path):
    result = subprocess.run(
        ["ffmpeg", "-y", "-i", input_path,
         "-ac", "1", "-ar", "16000", "-ab", "16k", "-f", "mp3", output_path],
        capture_output=True, timeout=120
    )
    return result.returncode == 0


def split_audio(input_path, chunk_dir, chunk_seconds=CHUNK_SECONDS):
    """Split audio into fixed-length chunks. Returns list of chunk file paths."""
    pattern = os.path.join(chunk_dir, "chunk_%03d.mp3")
    result = subprocess.run(
        ["ffmpeg", "-y", "-i", input_path,
         "-f", "segment",
         "-segment_time", str(chunk_seconds),
         "-ac", "1", "-ar", "16000", "-ab", "16k",
         pattern],
        capture_output=True, timeout=300
    )
    if result.returncode != 0:
        print(f"  [ERROR] ffmpeg split failed: {result.stderr.decode()[:200]}")
        return []
    chunks = sorted([
        os.path.join(chunk_dir, f)
        for f in os.listdir(chunk_dir)
        if f.startswith("chunk_") and f.endswith(".mp3")
    ])
    return chunks


def transcribe_chunk(chunk_path, chunk_idx):
    """Transcribe a single audio chunk via Whisper."""
    try:
        with open(chunk_path, "rb") as f:
            result = openai_client.audio.transcriptions.create(
                model="gpt-4o-transcribe",
                file=f,
                response_format="text",
            )
        text = result if isinstance(result, str) else getattr(result, "text", str(result))
        return text.strip()
    except Exception as e:
        print(f"  [ERROR] Whisper chunk {chunk_idx}: {e}")
        return ""


def label_speakers(transcript_text, agent_name, direction):
    system = (
        "You are labeling a phone call transcript between an admissions rep and a caller.\n"
        f"The rep's name is: {agent_name or 'Rep'}\n"
        f"Call direction: {direction}\n\n"
        "Rules:\n"
        "- The rep works at a behavioral health admissions center. They use phrases like: "
        "'admissions', 'two-step process', 'insurance verification', 'clinical assessment', "
        "'maple moon', 'yourself or a loved one', 'we can definitely help', 'date of birth', "
        "'my name is', 'let me get', 'who am i speaking with'.\n"
        "- The caller is the patient or family member seeking help.\n"
        "- Output ONLY the labeled transcript, one turn per line:\n"
        "  REP: <text>\n"
        "  CALLER: <text>\n"
        "- Do not add commentary, headers, or blank lines between turns.\n"
        "- Preserve the exact words. If ambiguous, use context clues."
    )
    try:
        response = openai_client.chat.completions.create(
            model="gpt-4o",
            max_tokens=4096,
            messages=[
                {"role": "system", "content": system},
                {"role": "user", "content": f"Label this transcript:\n\n{transcript_text[:12000]}"},
            ],
        )
        return response.choices[0].message.content.strip()
    except Exception as e:
        print(f"  [WARN] Speaker labeling failed: {e} — returning raw text")
        return transcript_text


def parse_existing_calls(content):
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


def build_call_block(c):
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


def save_md(header, calls):
    blocks = [build_call_block(c) for c in calls]
    new_content = header + "\n" + "\n---\n\n".join(blocks)
    with open(MD_PATH, "w") as f:
        f.write(new_content)


def main():
    with open(MD_PATH, "r") as f:
        content = f.read()

    header = content.split("\n## Call ")[0]
    calls = parse_existing_calls(content)
    call_map = {c["call_id"]: c for c in calls}

    targets = [cid for cid in LONG_CALL_IDS if cid in call_map and not call_map[cid]["has_transcript"]]
    print(f"Chunked transcription for {len(targets)} long calls.\n")

    newly_done = 0

    for idx, call_id in enumerate(targets):
        c = call_map[call_id]
        print(f"[{idx+1}/{len(targets)}] Call {call_id} — fetching details...", end=" ", flush=True)

        details = fetch_call_details(call_id)
        if not details:
            print("no details")
            continue

        audio_url = details.get("audio")
        if not audio_url:
            print("no audio URL")
            continue

        direction = details.get("direction", "inbound")
        agent_name = (details.get("agent") or {}).get("name") or c.get("agent", "Rep")
        duration_s = int(details.get("duration") or 0)

        print(f"downloading ({duration_s//60}m{duration_s%60:02d}s)...", end=" ", flush=True)
        audio_bytes = download_recording(audio_url)
        if not audio_bytes:
            continue

        with tempfile.TemporaryDirectory() as tmpdir:
            raw_path = os.path.join(tmpdir, "recording.mp3")
            with open(raw_path, "wb") as f:
                f.write(audio_bytes)

            print(f"splitting into {duration_s // CHUNK_SECONDS + 1} chunks...", end=" ", flush=True)
            chunks = split_audio(raw_path, tmpdir)
            if not chunks:
                print("split failed")
                c["transcript"] = "(audio split failed)"
                continue

            print(f"transcribing {len(chunks)} chunks...", end=" ", flush=True)
            chunk_texts = []
            for i, chunk_path in enumerate(chunks):
                text = transcribe_chunk(chunk_path, i + 1)
                if text:
                    chunk_texts.append(text)
                    print(f"{i+1}✓", end=" ", flush=True)
                else:
                    print(f"{i+1}✗", end=" ", flush=True)
                time.sleep(0.3)

        if not chunk_texts:
            print("\n  no text from any chunk")
            c["transcript"] = "(transcription failed)"
            continue

        full_text = " ".join(chunk_texts)
        print(f"\n  labeling speakers ({len(full_text)} chars)...", end=" ", flush=True)
        labeled = label_speakers(full_text, agent_name, direction)
        c["transcript"] = labeled
        c["has_transcript"] = True
        newly_done += 1
        print(f"done ({len(labeled.splitlines())} lines)")

        # Save after each call
        save_md(header, calls)
        time.sleep(0.5)

    save_md(header, calls)
    total = sum(1 for c in calls if c.get("has_transcript") or (c.get("transcript") and len(c.get("transcript", "")) > 50))
    print(f"\nDone. {newly_done} long calls transcribed. ~{total}/52 calls now have transcripts.")


if __name__ == "__main__":
    main()
