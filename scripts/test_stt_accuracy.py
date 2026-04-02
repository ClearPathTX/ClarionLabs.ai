#!/usr/bin/env python3
"""
STT Accuracy Test — Live Coach

Records you reading predetermined phrases and measures transcription accuracy
against the known ground truth.  Lets you compare whisper-1 vs gpt-4o-transcribe
side-by-side so you can see the real-world difference before upgrading.

Usage:
    python3 scripts/test_stt_accuracy.py
    python3 scripts/test_stt_accuracy.py --model gpt-4o-transcribe
    python3 scripts/test_stt_accuracy.py --compare          # runs both models on every phrase
    python3 scripts/test_stt_accuracy.py --phrases scripts/stt_test_phrases.txt
    python3 scripts/test_stt_accuracy.py --duration 6       # seconds to record per phrase (default 5)

Requirements:
    pip install sounddevice openai numpy
"""

import argparse
import io
import os
import subprocess
import sys
import time
import wave
from difflib import SequenceMatcher

import numpy as np
import sounddevice as sd
from openai import OpenAI

# ─── Config ──────────────────────────────────────────────────────────────────

DEFAULT_PHRASES_FILE = os.path.join(os.path.dirname(__file__), "stt_test_phrases.txt")
SAMPLE_RATE = 16000   # 16kHz mono — standard for Whisper
CHANNELS = 1
RECORD_SECONDS = 5    # default seconds to record per phrase

# Terminal colors
GREEN  = "\033[92m"
RED    = "\033[91m"
YELLOW = "\033[93m"
CYAN   = "\033[96m"
BOLD   = "\033[1m"
DIM    = "\033[2m"
RESET  = "\033[0m"


# ─── Helpers ──────────────────────────────────────────────────────────────────

def load_phrases(path: str) -> list[str]:
    phrases = []
    with open(path) as f:
        for line in f:
            line = line.strip()
            if line and not line.startswith("#"):
                phrases.append(line)
    return phrases


def record_audio(seconds: int) -> np.ndarray:
    """Record mono audio from default mic for `seconds` seconds."""
    print(f"  {CYAN}Recording for {seconds}s...{RESET}  ", end="", flush=True)
    audio = sd.rec(
        int(seconds * SAMPLE_RATE),
        samplerate=SAMPLE_RATE,
        channels=CHANNELS,
        dtype="int16",
    )
    for remaining in range(seconds, 0, -1):
        print(f"\r  {CYAN}Recording... {remaining}s  {RESET}", end="", flush=True)
        time.sleep(1)
    sd.wait()
    print(f"\r  {DIM}Done recording.          {RESET}")
    return audio


def audio_to_wav_bytes(audio: np.ndarray) -> bytes:
    """Convert numpy int16 array to a WAV bytes object for the OpenAI API."""
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(CHANNELS)
        wf.setsampwidth(2)  # int16 = 2 bytes
        wf.setframerate(SAMPLE_RATE)
        wf.writeframes(audio.tobytes())
    buf.seek(0)
    return buf


def transcribe(client: OpenAI, wav_bytes: io.BytesIO, model: str) -> str:
    wav_bytes.seek(0)
    result = client.audio.transcriptions.create(
        model=model,
        file=("audio.wav", wav_bytes, "audio/wav"),
        language="en",
    )
    return result.text.strip()


def word_error_rate(reference: str, hypothesis: str) -> float:
    """Compute WER: (substitutions + deletions + insertions) / len(reference words)."""
    ref_words = reference.lower().split()
    hyp_words = hypothesis.lower().split()
    if not ref_words:
        return 0.0
    matcher = SequenceMatcher(None, ref_words, hyp_words)
    matches = sum(block.size for block in matcher.get_matching_blocks())
    # errors = total words - 2 * matches (standard WER approximation)
    errors = len(ref_words) + len(hyp_words) - 2 * matches
    return errors / len(ref_words)


def highlight_diff(reference: str, hypothesis: str) -> str:
    """Return hypothesis with wrong words highlighted in red, correct in green."""
    ref_words  = reference.lower().split()
    hyp_words  = hypothesis.split()
    hyp_lower  = hypothesis.lower().split()
    matcher    = SequenceMatcher(None, ref_words, hyp_lower)
    out = []
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == "equal":
            out.append(GREEN + " ".join(hyp_words[j1:j2]) + RESET)
        elif tag in ("replace", "insert"):
            out.append(RED + " ".join(hyp_words[j1:j2]) + RESET)
        # "delete" means a word was missed — mark nothing in hypothesis
    return " ".join(out) if out else hypothesis


def accuracy_bar(wer: float, width: int = 20) -> str:
    pct = max(0.0, 1.0 - wer)
    filled = int(pct * width)
    color = GREEN if pct >= 0.9 else YELLOW if pct >= 0.7 else RED
    return f"{color}{'█' * filled}{'░' * (width - filled)}{RESET} {pct * 100:.0f}%"


def countdown(seconds: int = 3):
    for i in range(seconds, 0, -1):
        print(f"  {YELLOW}{i}...{RESET}", end=" ", flush=True)
        time.sleep(1)
    print(f"  {BOLD}GO!{RESET}")


# ─── Main ─────────────────────────────────────────────────────────────────────

def run(args):
    api_key = os.environ.get("ANTHROPIC_API_KEY") and None  # not needed
    api_key = os.environ.get("OPENAI_API_KEY")
    if not api_key:
        # Try loading from .env in project root
        env_path = os.path.join(os.path.dirname(__file__), "..", ".env")
        if os.path.exists(env_path):
            with open(env_path) as f:
                for line in f:
                    if line.startswith("OPENAI_API_KEY="):
                        api_key = line.split("=", 1)[1].strip()
                        break
    if not api_key:
        print(f"{RED}OPENAI_API_KEY not set — export it or make sure .env exists{RESET}")
        sys.exit(1)

    client = OpenAI(api_key=api_key)
    phrases = load_phrases(args.phrases)
    if args.limit:
        phrases = phrases[:args.limit]

    models = []
    if args.compare:
        models = ["whisper-1", "gpt-4o-transcribe"]
    else:
        models = [args.model]

    print(f"\n{BOLD}{'─' * 60}{RESET}")
    print(f"{BOLD}  Live Coach — STT Accuracy Test{RESET}")
    print(f"  Model(s): {CYAN}{', '.join(models)}{RESET}")
    print(f"  Phrases : {len(phrases)}")
    print(f"  Duration: {args.duration}s per phrase")
    print(f"{BOLD}{'─' * 60}{RESET}\n")
    print(f"  A dialog will appear for each phrase.")
    print(f"  Click {BOLD}Record{RESET} then say the phrase immediately.\n")

    results = {m: [] for m in models}  # model → list of (phrase, transcription, wer)

    for i, phrase in enumerate(phrases, 1):
        # Show macOS dialog — user clicks Record when ready
        dialog_script = (
            f'display dialog "{phrase}" '
            f'with title "Phrase {i} of {len(phrases)} — click Record then speak" '
            f'buttons {{"Skip", "Record"}} '
            f'default button "Record"'
        )
        result = subprocess.run(["osascript", "-e", dialog_script], capture_output=True, text=True)
        if "Skip" in result.stdout or result.returncode != 0:
            print(f"  {DIM}[{i}/{len(phrases)}] Skipped: {phrase}{RESET}")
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
        print(f"  {DIM}Done.{RESET}", flush=True)
        wav_bytes = audio_to_wav_bytes(audio)

        for model in models:
            print(f"\n  {DIM}Transcribing with {model}...{RESET}")
            try:
                transcript = transcribe(client, wav_bytes, model)
            except Exception as e:
                print(f"  {RED}Error: {e}{RESET}")
                continue

            wer = word_error_rate(phrase, transcript)
            results[model].append((phrase, transcript, wer))

            diff = highlight_diff(phrase, transcript)
            label = f"{CYAN}{model}{RESET}" if len(models) > 1 else ""
            if label:
                print(f"\n  {label}")
            print(f"  Expected : {DIM}{phrase}{RESET}")
            print(f"  Got      : {diff}")
            print(f"  Accuracy : {accuracy_bar(wer)}  (WER {wer * 100:.0f}%)")

    # ─── Summary ──────────────────────────────────────────────────────────────

    print(f"\n{BOLD}{'─' * 60}")
    print(f"  SUMMARY")
    print(f"{'─' * 60}{RESET}\n")

    for model in models:
        model_results = results[model]
        if not model_results:
            continue
        avg_wer = sum(r[2] for r in model_results) / len(model_results)
        avg_acc = 1.0 - avg_wer
        print(f"  {CYAN}{BOLD}{model}{RESET}")
        print(f"  Phrases tested : {len(model_results)}")
        print(f"  Avg accuracy   : {accuracy_bar(avg_wer)}  (avg WER {avg_wer * 100:.1f}%)")

        # Worst phrases
        worst = sorted(model_results, key=lambda r: r[2], reverse=True)[:3]
        if worst[0][2] > 0:
            print(f"  Worst phrases  :")
            for phrase, transcript, wer in worst:
                if wer > 0:
                    print(f"    {RED}{wer * 100:.0f}% WER{RESET}  \"{phrase}\"")
                    print(f"           → \"{transcript}\"")
        print()

    if args.compare and all(results[m] for m in models):
        # Side-by-side WER comparison
        m1, m2 = models
        r1 = {r[0]: r[2] for r in results[m1]}
        r2 = {r[0]: r[2] for r in results[m2]}
        common = [p for p in r1 if p in r2]
        if common:
            improved = sum(1 for p in common if r2[p] < r1[p])
            worse    = sum(1 for p in common if r2[p] > r1[p])
            same     = len(common) - improved - worse
            print(f"  {BOLD}Comparison: {m1} vs {m2}{RESET}")
            print(f"  {GREEN}{m2} better{RESET}  : {improved}/{len(common)} phrases")
            print(f"  {RED}{m2} worse{RESET}   : {worse}/{len(common)} phrases")
            print(f"  Same          : {same}/{len(common)} phrases\n")


def main():
    parser = argparse.ArgumentParser(description="STT accuracy test for Live Coach")
    parser.add_argument("--model",    default="whisper-1",
                        help="OpenAI transcription model (default: whisper-1)")
    parser.add_argument("--compare",  action="store_true",
                        help="Run both whisper-1 and gpt-4o-transcribe on every phrase")
    parser.add_argument("--phrases",  default=DEFAULT_PHRASES_FILE,
                        help="Path to phrases file (default: scripts/stt_test_phrases.txt)")
    parser.add_argument("--duration", type=int, default=RECORD_SECONDS,
                        help="Seconds to record per phrase (default: 5)")
    parser.add_argument("--pause",    type=int, default=3,
                        help="Seconds between phrases (default: 3)")
    parser.add_argument("--limit",    type=int, default=0,
                        help="Only test first N phrases (default: all)")
    args = parser.parse_args()
    run(args)


if __name__ == "__main__":
    main()
