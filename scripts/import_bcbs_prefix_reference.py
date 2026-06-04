"""Import the curated BlueCard alpha-prefix → home-plan reference into the DB.

Reads a headerless CSV of ``prefix,plan_name`` (the official BCBS prefix list,
~18.8k rows) and upserts it into ``bcbs_prefix_mappings`` as the ``reference``
layer (confidence 90). This gives correct home-plan identity for the long tail
of prefixes the hand-maintained in-code map never covered — replacing the old
wrong-but-confident "BCBS Texas" fallback with the real plan.

Resolution of plan name → Stedi trading-partner ID (so the verification can route
DIRECT instead of via the thin BlueCard hub) uses the project's own
``normalize_insurance`` plus a small expansion/supplement layer. Rows whose plan
can't be resolved to a Stedi ID are still imported name-only — the route layer
falls back to a Stedi name search, and the quarterly refresh / observation
learning can fill in the ID later.

Safety:
  - Default is DRY-RUN. Pass --apply to write.
  - Never overwrites hand-verified rows (source 'manual'/'seed'); conflicts with
    those are reported for human review (this is the audit of the in-code map).
  - Skips 'Unassigned'/'Assigned' placeholder rows.

Usage:
    docker exec clearpath-backend python scripts/import_bcbs_prefix_reference.py \
        --file docs/ben/BCBS_ALPHA_PREFIX_MAPPING.csv            # dry-run
    docker exec clearpath-backend python scripts/import_bcbs_prefix_reference.py \
        --file docs/ben/BCBS_ALPHA_PREFIX_MAPPING.csv --apply     # write
"""
import argparse
import csv
import os
import re
import sys
from collections import Counter

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from loguru import logger

from app.services.insurance_normalizer import normalize_insurance
from app.services.smart_payer_service import BCBS_ALPHA_PREFIX_MAP

REFERENCE_SOURCE = "reference"
REFERENCE_CONFIDENCE = 90

PREFIX_RE = re.compile(r"^[A-Z][A-Z0-9]{2}$")
# Placeholder / non-plan rows in the reference — must never be routed on.
SKIP_NAME_RE = re.compile(r"unass?igned|^assigned$", re.IGNORECASE)

# Plan-name → Stedi ID for high-volume names the normalizer doesn't resolve even
# after BCBS expansion. Keep this conservative: a wrong Stedi ID mis-routes,
# whereas leaving it blank just costs a name-search round-trip. Only add entries
# whose mapping is unambiguous.
PLAN_STEDI_SUPPLEMENT = {
    "empire blue cross blue shield": "OLQXL",   # Empire NY (same as "Empire BCBS of New York")
    "empire bcbs": "OLQXL",
    "blue cross of california": "LAESW",         # legacy name for Anthem Blue Cross of CA
}

# US state name → 2-letter code, for deriving home_plan_state from the plan name
# (improves the route-layer name-search filter for name-only rows).
_STATE_NAMES = {
    "alabama": "AL", "alaska": "AK", "arizona": "AZ", "arkansas": "AR",
    "california": "CA", "colorado": "CO", "connecticut": "CT", "delaware": "DE",
    "florida": "FL", "georgia": "GA", "hawaii": "HI", "idaho": "ID",
    "illinois": "IL", "indiana": "IN", "iowa": "IA", "kansas": "KS",
    "kentucky": "KY", "louisiana": "LA", "maine": "ME", "maryland": "MD",
    "massachusetts": "MA", "michigan": "MI", "minnesota": "MN", "mississippi": "MS",
    "missouri": "MO", "montana": "MT", "nebraska": "NE", "nevada": "NV",
    "new hampshire": "NH", "new jersey": "NJ", "new mexico": "NM", "new york": "NY",
    "north carolina": "NC", "north dakota": "ND", "ohio": "OH", "oklahoma": "OK",
    "oregon": "OR", "pennsylvania": "PA", "rhode island": "RI",
    "south carolina": "SC", "south dakota": "SD", "tennessee": "TN", "texas": "TX",
    "utah": "UT", "vermont": "VT", "virginia": "VA", "washington": "WA",
    "west virginia": "WV", "wisconsin": "WI", "wyoming": "WY",
}


def _expand_bcbs(name: str) -> str:
    """Expand 'BCBS' → 'Blue Cross Blue Shield' so the normalizer's full-name
    entries match the reference's abbreviated spellings."""
    return re.sub(r"\bBCBS\b", "Blue Cross Blue Shield", name, flags=re.IGNORECASE)


def _resolve_stedi(name: str):
    """Best-effort plan name → Stedi trading-partner ID. Returns None when we
    can't confidently resolve (row is then imported name-only)."""
    for candidate in (name, _expand_bcbs(name)):
        try:
            sid = normalize_insurance(candidate).stedi_payer_id
        except Exception:
            sid = None
        if sid:
            return sid
    return PLAN_STEDI_SUPPLEMENT.get(name.strip().lower())


def _derive_state(name: str):
    low = name.lower()
    for state_name, code in _STATE_NAMES.items():
        if state_name in low:
            return code
    return None


def parse_reference(path: str):
    """Parse the CSV → (rows, stats). rows: dict prefix → {name, stedi_id, state}.
    Last non-placeholder row wins on duplicate prefixes."""
    rows = {}
    stats = Counter()
    intra_conflicts = []  # (prefix, existing_name, new_name)
    with open(path, newline="", encoding="utf-8-sig") as f:
        for raw in csv.reader(f):
            if not raw or len(raw) < 2:
                stats["malformed"] += 1
                continue
            prefix = raw[0].strip().upper()
            name = raw[1].strip()
            if not PREFIX_RE.match(prefix):
                stats["bad_prefix"] += 1
                continue
            if not name or SKIP_NAME_RE.search(name):
                stats["skipped_unassigned"] += 1
                continue
            if prefix in rows and rows[prefix]["name"].lower() != name.lower():
                intra_conflicts.append((prefix, rows[prefix]["name"], name))
            rows[prefix] = {
                "name": name,
                "stedi_id": _resolve_stedi(name),
                "state": _derive_state(name),
            }
    stats["rows"] = len(rows)
    stats["with_stedi"] = sum(1 for r in rows.values() if r["stedi_id"])
    stats["name_only"] = stats["rows"] - stats["with_stedi"]
    return rows, stats, intra_conflicts


def diff_against_incode(rows):
    """Compare reference rows against the hand-maintained in-code map.
    Returns (conflicts, agreements) on overlapping prefixes — the audit of our
    existing entries against the authoritative list."""
    conflicts, agreements = [], 0
    for prefix, entry in BCBS_ALPHA_PREFIX_MAP.items():
        if prefix not in rows:
            continue
        incode = (entry["name"] or "").lower()
        ref = rows[prefix]["name"].lower()
        # Loose match: share a meaningful token (state or distinctive word).
        if _plans_agree(incode, ref):
            agreements += 1
        else:
            conflicts.append((prefix, entry["name"], rows[prefix]["name"], entry.get("stedi_id")))
    return conflicts, agreements


def _plans_agree(a: str, b: str) -> bool:
    sa = _derive_state(a)
    sb = _derive_state(b)
    if sa and sb:
        return sa == sb
    # Fall back to shared distinctive token when no state in one of them.
    stop = {"blue", "cross", "shield", "bcbs", "of", "and", "the", "anthem", "plan"}
    ta = {t for t in re.findall(r"[a-z]+", a) if t not in stop}
    tb = {t for t in re.findall(r"[a-z]+", b) if t not in stop}
    return bool(ta & tb)


def apply_rows(db, rows):
    from sqlalchemy import text
    inserted_or_updated = 0
    for prefix, r in rows.items():
        result = db.execute(
            text(
                """
                INSERT INTO bcbs_prefix_mappings
                    (prefix, home_plan_name, home_plan_state, stedi_payer_id,
                     source, confidence, first_seen_at, last_seen_at, seen_count)
                VALUES
                    (:prefix, :name, :state, :stedi_id, :source, :conf, NOW(), NOW(), 1)
                ON CONFLICT (prefix) DO UPDATE SET
                    home_plan_name = EXCLUDED.home_plan_name,
                    home_plan_state = EXCLUDED.home_plan_state,
                    stedi_payer_id = EXCLUDED.stedi_payer_id,
                    source = EXCLUDED.source,
                    confidence = EXCLUDED.confidence,
                    last_seen_at = NOW()
                -- Protect BOTH hand-verified rows ('manual'/'seed') AND live-271
                -- corrections ('learned'). A CSV re-import must not clobber a
                -- mapping the self-heal loop already fixed from real responses —
                -- learned rows came from authoritative 271 evidence, the CSV did not.
                WHERE bcbs_prefix_mappings.source NOT IN ('manual', 'seed', 'learned')
                """
            ),
            {
                "prefix": prefix,
                "name": r["name"],
                "state": r["state"],
                "stedi_id": r["stedi_id"],
                "source": REFERENCE_SOURCE,
                "conf": REFERENCE_CONFIDENCE,
            },
        )
        inserted_or_updated += getattr(result, "rowcount", 0) or 0
    return inserted_or_updated


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--file", required=True, help="Path to the prefix,plan CSV")
    ap.add_argument("--apply", action="store_true", help="Write to DB (default: dry-run)")
    args = ap.parse_args()
    logger.remove()  # keep normalizer DEBUG out of the report

    rows, stats, intra_conflicts = parse_reference(args.file)
    incode_conflicts, agreements = diff_against_incode(rows)

    print("=== PARSE ===")
    print(f"  valid prefix rows:     {stats['rows']}")
    print(f"  resolved to Stedi ID:  {stats['with_stedi']} (direct routing)")
    print(f"  name-only:             {stats['name_only']} (route via Stedi name search)")
    print(f"  skipped Unassigned:    {stats['skipped_unassigned']}")
    print(f"  bad prefix / malformed:{stats['bad_prefix']} / {stats['malformed']}")
    if intra_conflicts:
        print(f"  intra-file dup-prefix conflicts (last wins): {len(intra_conflicts)}")
        for p, a, b in intra_conflicts[:10]:
            print(f"      {p}: '{a}'  vs  '{b}'")

    print("\n=== AUDIT vs in-code BCBS_ALPHA_PREFIX_MAP ===")
    print(f"  overlapping prefixes in agreement: {agreements}")
    print(f"  CONFLICTS (in-code says X, reference says Y) — review these: {len(incode_conflicts)}")
    for prefix, incode_name, ref_name, sid in incode_conflicts:
        flag = "  <<< DIRECT-ROUTED, fix priority" if sid else ""
        print(f"      {prefix}: in-code='{incode_name}'  |  reference='{ref_name}'{flag}")

    if not args.apply:
        print("\nDRY-RUN — no changes written. Re-run with --apply to upsert.")
        return

    from app.db.session import SessionLocal
    db = SessionLocal()
    try:
        n = apply_rows(db, rows)
        db.commit()
        print(f"\nAPPLIED — {n} rows inserted/updated (manual/seed rows protected).")
    finally:
        db.close()


if __name__ == "__main__":
    main()
