#!/usr/bin/env python3
"""
Realtime STT Test — Live Coach

Tests transcription through the OpenAI Realtime WebSocket API using the exact
same settings as the live coach backend (same model, VAD, silence_duration_ms).
This validates the actual production pipeline, not just the transcription API.

Usage:
    python3 scripts/test_realtime_stt.py
    python3 scripts/test_realtime_stt.py --limit 10
    python3 scripts/test_realtime_stt.py --duration 6
"""

import argparse
import asyncio
import base64
import json
import os
import subprocess
import time

import numpy as np
import sounddevice as sd
import websockets

# ─── Config — must match live_coach_api.py exactly ───────────────────────────
REALTIME_MODEL      = "gpt-4o-realtime-preview-2024-12-17"
TRANSCRIBE_MODEL    = "gpt-4o-transcribe"
VAD_THRESHOLD       = 0.55
SILENCE_DURATION_MS = 1200
PREFIX_PADDING_MS   = 300
SAMPLE_RATE         = 24000   # live coach uses 24kHz
CHANNELS            = 1
PHRASES_FILE        = os.path.join(os.path.dirname(__file__), "stt_test_phrases.txt")

# Terminal colors
GREEN  = "\033[92m"
RED    = "\033[91m"
YELLOW = "\033[93m"
CYAN   = "\033[96m"
BOLD   = "\033[1m"
DIM    = "\033[2m"
RESET  = "\033[0m"

REALTIME_URL = f"wss://api.openai.com/v1/realtime?model={REALTIME_MODEL}"


def load_phrases(path, limit=0):
    phrases = []
    with open(path) as f:
        for line in f:
            line = line.strip()
            if line and not line.startswith("#"):
                phrases.append(line)
    return phrases[:limit] if limit else phrases


def word_error_rate(reference, hypothesis):
    from difflib import SequenceMatcher
    ref = reference.lower().split()
    hyp = hypothesis.lower().split()
    if not ref:
        return 0.0
    matcher = SequenceMatcher(None, ref, hyp)
    matches = sum(b.size for b in matcher.get_matching_blocks())
    errors = len(ref) + len(hyp) - 2 * matches
    return errors / len(ref)


def accuracy_bar(wer, width=20):
    pct = max(0.0, 1.0 - wer)
    filled = int(pct * width)
    color = GREEN if pct >= 0.9 else YELLOW if pct >= 0.7 else RED
    return f"{color}{'█' * filled}{'░' * (width - filled)}{RESET} {pct*100:.0f}%"


def highlight_diff(reference, hypothesis):
    from difflib import SequenceMatcher
    ref_words = reference.lower().split()
    hyp_words = hypothesis.split()
    hyp_lower = hypothesis.lower().split()
    matcher = SequenceMatcher(None, ref_words, hyp_lower)
    out = []
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == "equal":
            out.append(GREEN + " ".join(hyp_words[j1:j2]) + RESET)
        elif tag in ("replace", "insert"):
            out.append(RED + " ".join(hyp_words[j1:j2]) + RESET)
    return " ".join(out) if out else hypothesis


def get_api_key():
    key = os.environ.get("OPENAI_API_KEY")
    if key:
        return key
    env = os.path.join(os.path.dirname(__file__), "..", ".env")
    if os.path.exists(env):
        with open(env) as f:
            for line in f:
                if line.startswith("OPENAI_API_KEY="):
                    return line.split("=", 1)[1].strip()
    raise RuntimeError("OPENAI_API_KEY not found")


async def transcribe_phrase_realtime(api_key, audio_pcm16: np.ndarray, phrase: str) -> str:
    """
    Stream a recorded audio buffer through the OpenAI Realtime API
    using the exact same session config as live_coach_api.py.
    Returns the completed transcript.
    """
    headers = {
        "Authorization": f"Bearer {api_key}",
        "OpenAI-Beta": "realtime=v1",
    }

    transcript_parts = []
    completed = asyncio.Event()

    async with websockets.connect(REALTIME_URL, additional_headers=headers) as ws:
        # Session config — mirrors live_coach_api.py RealtimeSession._run()
        await ws.send(json.dumps({
            "type": "session.update",
            "session": {
                "modalities": ["text"],
                "input_audio_format": "pcm16",
                "input_audio_transcription": {"model": TRANSCRIBE_MODEL},
                "instructions": "Transcribe only. Do not generate any response text.",
                "turn_detection": {
                    "type": "server_vad",
                    "threshold": VAD_THRESHOLD,
                    "prefix_padding_ms": PREFIX_PADDING_MS,
                    "silence_duration_ms": SILENCE_DURATION_MS,
                },
            },
        }))

        # Stream audio in 100ms chunks (same as browser frontend)
        CHUNK = int(SAMPLE_RATE * 0.1)  # 2400 samples @ 24kHz

        async def send_audio():
            for i in range(0, len(audio_pcm16), CHUNK):
                chunk = audio_pcm16[i:i + CHUNK]
                b64 = base64.b64encode(chunk.tobytes()).decode()
                await ws.send(json.dumps({
                    "type": "input_audio_buffer.append",
                    "audio": b64,
                }))
                await asyncio.sleep(0.1)  # real-time pacing

        async def receive_events():
            async for raw in ws:
                event = json.loads(raw)
                etype = event.get("type", "")

                if etype == "conversation.item.input_audio_transcription.delta":
                    delta = event.get("delta", "")
                    if delta:
                        transcript_parts.append(delta)

                elif etype == "conversation.item.input_audio_transcription.completed":
                    text = event.get("transcript", "").strip()
                    if not text and transcript_parts:
                        text = "".join(transcript_parts).strip()
                    if text:
                        completed.set()
                        return

                elif etype == "error":
                    completed.set()
                    return

                if completed.is_set():
                    return

        send_task    = asyncio.create_task(send_audio())
        receive_task = asyncio.create_task(receive_events())

        await send_task
        # Wait up to 10s for transcription to complete after audio finishes
        try:
            await asyncio.wait_for(completed.wait(), timeout=10)
        except asyncio.TimeoutError:
            pass
        receive_task.cancel()

    return "".join(transcript_parts).strip()


async def run(args):
    api_key = get_api_key()
    phrases = load_phrases(PHRASES_FILE, args.limit)

    print(f"\n{BOLD}{'─'*60}{RESET}")
    print(f"{BOLD}  Live Coach — Realtime STT Test{RESET}")
    print(f"  Model     : {CYAN}{TRANSCRIBE_MODEL}{RESET} via Realtime API")
    print(f"  VAD       : threshold={VAD_THRESHOLD}, silence={SILENCE_DURATION_MS}ms")
    print(f"  Phrases   : {len(phrases)}")
    print(f"  Duration  : {args.duration}s per phrase")
    print(f"{BOLD}{'─'*60}{RESET}\n")
    print(f"  A dialog will appear for each phrase.")
    print(f"  Click {BOLD}Record{RESET} then say the phrase immediately.\n")

    results = []

    for i, phrase in enumerate(phrases, 1):
        dialog = (
            f'display dialog "{phrase}" '
            f'with title "Phrase {i} of {len(phrases)} — click Record then speak" '
            f'buttons {{"Skip", "Record"}} default button "Record"'
        )
        result = subprocess.run(["osascript", "-e", dialog], capture_output=True, text=True)
        if "Skip" in result.stdout or result.returncode != 0:
            print(f"  {DIM}[{i}/{len(phrases)}] Skipped{RESET}")
            continue

        print(f"\n{BOLD}[{i}/{len(phrases)}]{RESET}  {BOLD}{phrase}{RESET}")
        print(f"  {CYAN}Recording {args.duration}s...{RESET}", flush=True)

        audio = sd.rec(
            int(args.duration * SAMPLE_RATE),
            samplerate=SAMPLE_RATE,
            channels=CHANNELS,
            dtype="int16",
        )
        sd.wait()
        print(f"  {DIM}Sending to Realtime API...{RESET}", flush=True)

        transcript = await transcribe_phrase_realtime(api_key, audio.flatten(), phrase)

        wer = word_error_rate(phrase, transcript)
        results.append((phrase, transcript, wer))

        diff = highlight_diff(phrase, transcript) if transcript else f"{RED}(no transcript){RESET}"
        print(f"  Expected  : {DIM}{phrase}{RESET}")
        print(f"  Got       : {diff}")
        print(f"  Accuracy  : {accuracy_bar(wer)}  (WER {wer*100:.0f}%)")

    # ─── Summary ──────────────────────────────────────────────────────────────
    if not results:
        return

    avg_wer = sum(r[2] for r in results) / len(results)
    print(f"\n{BOLD}{'─'*60}")
    print(f"  SUMMARY — {TRANSCRIBE_MODEL} via Realtime API")
    print(f"{'─'*60}{RESET}")
    print(f"  Phrases tested : {len(results)}")
    print(f"  Avg accuracy   : {accuracy_bar(avg_wer)}  (avg WER {avg_wer*100:.1f}%)")

    worst = sorted(results, key=lambda r: r[2], reverse=True)[:3]
    if worst[0][2] > 0:
        print(f"  Worst phrases  :")
        for phrase, transcript, wer in worst:
            if wer > 0:
                print(f"    {RED}{wer*100:.0f}% WER{RESET}  \"{phrase}\"")
                print(f"           → \"{transcript}\"")
    print()


def main():
    parser = argparse.ArgumentParser(description="Test Realtime API STT accuracy for Live Coach")
    parser.add_argument("--limit",    type=int, default=10, help="Phrases to test (default: 10)")
    parser.add_argument("--duration", type=int, default=5,  help="Seconds to record per phrase (default: 5)")
    asyncio.run(run(parser.parse_args()))


if __name__ == "__main__":
    main()
