"""
Parse good_call_transcripts.md → chunk into 10-turn windows →
embed with text-embedding-3-small → store in good_call_chunks DB table.

Run AFTER migration 100 has been applied to production.

Usage:
    python scripts/ingest_good_calls.py
    python scripts/ingest_good_calls.py --dry-run   # parse + chunk, no DB writes
    python scripts/ingest_good_calls.py --clear     # delete existing rows first
"""

import re
import sys
import os
from datetime import datetime

# Allow running from project root without installing the package
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from openai import OpenAI
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker

MD_PATH = "docs/good_call_transcripts.md"
CHUNK_SIZE = 10       # turns per chunk
CHUNK_OVERLAP = 2     # overlap between consecutive chunks
EMBED_MODEL = "text-embedding-3-small"

OPENAI_API_KEY = os.environ.get("OPENAI_API_KEY", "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")

# Build DB URL from env
POSTGRES_SERVER = os.environ.get("POSTGRES_SERVER", "clarion-postgres.cnqa0yi2ao9u.us-east-2.rds.amazonaws.com")
POSTGRES_USER = os.environ.get("POSTGRES_USER", "postgres")
POSTGRES_PASSWORD = os.environ.get("POSTGRES_PASSWORD", "clarionontop2026")
POSTGRES_DB = os.environ.get("POSTGRES_DB", "clarion_postgres")
DATABASE_URL = f"postgresql://{POSTGRES_USER}:{POSTGRES_PASSWORD}@{POSTGRES_SERVER}/{POSTGRES_DB}"

openai_client = OpenAI(api_key=OPENAI_API_KEY)


# ── Stage detection ────────────────────────────────────────────────────────────

STAGE_KEYWORDS = {
    "open":      ["who am i speaking with", "yourself or a loved one", "what are you struggling", "my name is", "admissions"],
    "pitch":     ["two-step", "2-step", "insurance verification", "clinical assessment", "best help available"],
    "insurance": ["insurance", "medicaid", "medicare", "aetna", "cigna", "blue cross", "state insurance", "employer", "offset the cost"],
    "private_pay": ["private pay", "1,000 per day", "25,000", "payment plan", "sliding scale", "samhsa"],
    "close":     ["date of birth", "address", "emergency contact", "social security", "demographics", "get you admitted"],
    "objection": ["where are you located", "stay local", "outpatient", "aa meeting", "na meeting",
                  "methadone", "suboxone", "won't go", "specific facility", "intervention", "therapist"],
}


def detect_stage(chunk_text: str) -> str:
    text_lower = chunk_text.lower()
    scores = {stage: sum(1 for kw in kws if kw in text_lower) for stage, kws in STAGE_KEYWORDS.items()}
    best = max(scores, key=scores.get)
    return best if scores[best] > 0 else "unknown"


# ── Markdown parsing ───────────────────────────────────────────────────────────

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
        call_date = _get(r"\*\*Date:\*\*\s*(.+)")
        agent = _get(r"\*\*Agent:\*\*\s*(.+)")
        outcome = _get(r"\*\*Outcome:\*\*\s*(.+)")
        duration_str = _get(r"\*\*Duration:\*\*\s*(.+)")

        # Parse duration to seconds
        duration_s = 0
        m = re.search(r"(\d+):(\d+)", duration_str)
        if m:
            duration_s = int(m.group(1)) * 60 + int(m.group(2))

        # Extract transcript
        if "### Transcript" not in raw:
            continue
        transcript_raw = raw.split("### Transcript")[1].strip()
        lines = [l.strip() for l in transcript_raw.split("\n") if l.strip()]

        # Filter to labeled turns only (REP: / CALLER: / agent name: / caller name:)
        turns = []
        for line in lines:
            if line.startswith("(") or line.startswith("#"):
                continue
            turns.append(line)

        if len(turns) < 5:
            continue  # skip calls with barely any transcript

        calls.append({
            "call_id": call_id,
            "call_date": call_date,
            "agent_name": agent,
            "duration_seconds": duration_s,
            "outcome": outcome,
            "turns": turns,
        })

    return calls


def chunk_turns(turns: list, chunk_size: int = CHUNK_SIZE, overlap: int = CHUNK_OVERLAP) -> list:
    """Sliding window over turns. Returns list of (chunk_index, chunk_text) tuples."""
    chunks = []
    step = chunk_size - overlap
    for i in range(0, len(turns), step):
        window = turns[i:i + chunk_size]
        if len(window) < 3:  # skip tiny trailing chunks
            break
        chunks.append("\n".join(window))
    return chunks


def embed_texts(texts: list) -> list:
    """Batch embed a list of texts. Returns list of float vectors."""
    response = openai_client.embeddings.create(
        model=EMBED_MODEL,
        input=texts,
    )
    return [item.embedding for item in sorted(response.data, key=lambda x: x.index)]


# ── Main ───────────────────────────────────────────────────────────────────────

def main():
    dry_run = "--dry-run" in sys.argv
    clear = "--clear" in sys.argv

    calls = parse_calls(MD_PATH)
    print(f"Parsed {len(calls)} calls with transcripts from {MD_PATH}")

    all_chunks = []
    for call in calls:
        windows = chunk_turns(call["turns"])
        total = len(windows)
        for idx, chunk_text in enumerate(windows):
            all_chunks.append({
                "ctm_call_id": call["call_id"],
                "call_date": call["call_date"],
                "agent_name": call["agent_name"],
                "duration_seconds": call["duration_seconds"],
                "outcome": call["outcome"],
                "chunk_index": idx,
                "total_chunks": total,
                "call_stage": detect_stage(chunk_text),
                "chunk_text": chunk_text,
            })

    print(f"Created {len(all_chunks)} chunks across {len(calls)} calls")

    if dry_run:
        for c in all_chunks[:3]:
            print(f"\n--- Call {c['ctm_call_id']} chunk {c['chunk_index']}/{c['total_chunks']} [{c['call_stage']}] ---")
            print(c["chunk_text"][:300])
        print("\nDry run complete — no DB writes.")
        return

    # Connect to DB
    engine = create_engine(DATABASE_URL, connect_args={"connect_timeout": 10})
    Session = sessionmaker(bind=engine)
    session = Session()

    try:
        if clear:
            deleted = session.execute(text("DELETE FROM good_call_chunks")).rowcount
            session.commit()
            print(f"Cleared {deleted} existing rows.")

        # Embed in batches of 50
        BATCH = 50
        texts = [c["chunk_text"] for c in all_chunks]
        embeddings = []
        for i in range(0, len(texts), BATCH):
            batch = texts[i:i + BATCH]
            print(f"Embedding batch {i//BATCH + 1}/{(len(texts)-1)//BATCH + 1} ({len(batch)} chunks)...", end=" ", flush=True)
            vecs = embed_texts(batch)
            embeddings.extend(vecs)
            print("done")

        # Insert rows
        now = datetime.utcnow()
        rows = []
        for chunk, vec in zip(all_chunks, embeddings):
            rows.append({
                **chunk,
                "embedding": vec,
                "embedded_at": now,
                "created_at": now,
            })

        # Use raw SQL with pgvector cast
        session.execute(
            text("""
                INSERT INTO good_call_chunks
                    (ctm_call_id, call_date, agent_name, duration_seconds, outcome,
                     chunk_index, total_chunks, call_stage, chunk_text, embedding, embedded_at, created_at)
                VALUES
                    (:ctm_call_id, :call_date, :agent_name, :duration_seconds, :outcome,
                     :chunk_index, :total_chunks, :call_stage, :chunk_text,
                     CAST(:embedding AS vector(1536)), :embedded_at, :created_at)
            """),
            [
                {**r, "embedding": "[" + ",".join(str(x) for x in r["embedding"]) + "]"}
                for r in rows
            ],
        )
        session.commit()
        print(f"\nInserted {len(rows)} chunks into good_call_chunks.")
        print("Done. RAG data is ready for live coaching.")

    except Exception as e:
        session.rollback()
        print(f"Error: {e}")
        raise
    finally:
        session.close()


if __name__ == "__main__":
    main()
