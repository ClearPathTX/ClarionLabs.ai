"""Validate BCBS alpha-prefix -> home-plan mappings against Stedi's payer directory.

Cross-checks three sources for each prefix and reports where they disagree:

  1. in-code   -- app.services.smart_payer_service.BCBS_ALPHA_PREFIX_MAP (what we
                  route on TODAY; the hand-maintained map).
  2. reference -- the curated CSV (docs/ben/BCBS_ALPHA_PREFIX_MAPPING.csv).
  3. Stedi     -- the payer directory we actually route 270s through. A prefix is
                  "confirmed" by Stedi when some payer record advertises it as an
                  alias; that payer's displayName + stediId is the routing truth.

Stedi is the authority that matters for whether a 271 comes back correct, so an
in-code entry that DISAGREES with Stedi (especially one with a hard-coded
stedi_id pointing somewhere else) is a live mis-route. The report flags those.

This is the cheap "prove the approach" pass: it runs the ~100 in-code prefixes
(which contain all 85 in-code<->reference conflicts) and/or the top-volume
reference prefixes -- NOT all 18.7k -- and tells us how often Stedi actually has
an opinion.

Self-contained: only needs httpx + STEDI_API_KEY (read from .env). No DB. The
only app import is the in-code map constant, whose module has stdlib-only
top-level imports.

Usage (from repo root):
    python scripts/validate_bcbs_prefixes.py                       # in-code subset
    python scripts/validate_bcbs_prefixes.py --mode top --top 100  # top-volume refs
    python scripts/validate_bcbs_prefixes.py --mode both --top 100
    python scripts/validate_bcbs_prefixes.py --limit 5             # smoke test (5 calls)

Read-only against Stedi (payer directory search; no PHI, no 270 transaction).
Writes the per-prefix report to scripts/bcbs_prefix_validation.csv.
"""
import argparse
import csv
import os
import re
import sys
import time
from collections import Counter

import httpx

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.services.smart_payer_service import BCBS_ALPHA_PREFIX_MAP

STEDI_API_BASE = "https://healthcare.us.stedi.com/2024-04-01"

PREFIX_RE = re.compile(r"^[A-Z][A-Z0-9]{2}$")
SKIP_NAME_RE = re.compile(r"unass?igned|^assigned$", re.IGNORECASE)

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

# Distinctive brand tokens that disambiguate the multi-plan states (CA, NY, PA,
# VA, MO, ID, WA) where "same state" is NOT enough to say "same payer".
_BRANDS = [
    ("florida blue", "floridablue"),
    ("anthem", "anthem"),
    ("highmark", "highmark"),
    ("capital blue", "capital"),
    ("independence", "independence"),
    ("excellus", "excellus"),
    ("empire", "empire"),
    ("premera", "premera"),
    ("regence", "regence"),
    ("wellmark", "wellmark"),
    ("horizon", "horizon"),
    ("carefirst", "carefirst"),
    ("hmsa", "hmsa"),
    ("triple-s", "triples"),
]


def _read_stedi_key(env_file):
    key = os.getenv("STEDI_API_KEY")
    if key:
        return key.strip()
    if env_file and os.path.exists(env_file):
        with open(env_file, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line.startswith("STEDI_API_KEY="):
                    return line.split("=", 1)[1].strip().strip('"').strip("'")
    return ""


def _state_of(name):
    low = (name or "").lower()
    for state_name, code in _STATE_NAMES.items():
        if state_name in low:
            return code
    return None


def _brand_of(name):
    low = (name or "").lower()
    for token, brand in _BRANDS:
        if token in low:
            return brand
    # Pure "Blue Shield of X" (no "blue cross") is its own payer (e.g. BSCA).
    if "blue shield" in low and "blue cross" not in low:
        return "blueshield"
    return ""


def plan_agreement(a, b):
    """AGREE / DISAGREE / AMBIGUOUS between two plan-name strings."""
    if not a or not b:
        return "AMBIGUOUS"
    sa, sb = _state_of(a), _state_of(b)
    ba, bb = _brand_of(a), _brand_of(b)
    if sa and sb and sa != sb:
        return "DISAGREE"
    if ba and bb and ba != bb:
        return "DISAGREE"
    if (sa and sa == sb) or (ba and ba == bb):
        return "AGREE"
    return "AMBIGUOUS"


def parse_reference(path):
    """CSV -> {prefix: plan_name}. Last non-placeholder row wins on dup prefix."""
    rows = {}
    with open(path, newline="", encoding="utf-8-sig") as f:
        for raw in csv.reader(f):
            if not raw or len(raw) < 2:
                continue
            prefix = raw[0].strip().upper()
            name = raw[1].strip()
            if not PREFIX_RE.match(prefix) or not name or SKIP_NAME_RE.search(name):
                continue
            rows[prefix] = name
    return rows


def reference_volume(path):
    """{plan_name: prefix_count} for picking top-volume plans."""
    counts = Counter()
    with open(path, newline="", encoding="utf-8-sig") as f:
        for raw in csv.reader(f):
            if not raw or len(raw) < 2:
                continue
            prefix = raw[0].strip().upper()
            name = raw[1].strip()
            if not PREFIX_RE.match(prefix) or not name or SKIP_NAME_RE.search(name):
                continue
            counts[name] += 1
    return counts


def stedi_lookup(client, key, prefix):
    """Return (stedi_name, stedi_id, states, n_alias_matches) for a prefix.

    A match means some eligibility-supported payer advertises the prefix in its
    aliases. Returns (None, None, None, 0) when Stedi has no alias opinion.
    """
    try:
        resp = client.get(
            f"{STEDI_API_BASE}/payers/search",
            headers={"Authorization": f"Key {key}", "Content-Type": "application/json"},
            params={"query": prefix, "pageSize": 20, "eligibilityCheck": "SUPPORTED"},
        )
    except Exception as e:
        return (f"<error: {e}>", None, None, -1)
    if resp.status_code != 200:
        return (f"<http {resp.status_code}>", None, None, -1)

    matches = []
    for item in resp.json().get("items", []):
        p = item.get("payer", {})
        if not p:
            continue
        if p.get("transactionSupport", {}).get("eligibilityCheck") != "SUPPORTED":
            continue
        aliases = [str(a).strip().upper() for a in (p.get("aliases") or [])]
        if prefix in aliases:
            matches.append(p)
    if not matches:
        return (None, None, None, 0)
    best = matches[0]
    return (
        best.get("displayName", ""),
        best.get("stediId", ""),
        ",".join(best.get("operatingStates", []) or []),
        len(matches),
    )


def verdict(incode, incode_sid, ref, st_name, st_id, n):
    """Severity-ranked verdict string for one prefix."""
    have_stedi = bool(st_name) and n > 0
    if have_stedi:
        inc_vs = plan_agreement(incode, st_name) if incode else None
        ref_vs = plan_agreement(ref, st_name) if ref else None
        if inc_vs == "DISAGREE":
            # Worst case: we hard-route to a stedi_id Stedi says is a different plan.
            if incode_sid and st_id and incode_sid != st_id:
                base = "1_INCODE_WRONG_ROUTE"
            else:
                base = "2_INCODE_SUSPECT"
            if ref_vs == "AGREE":
                return base + " (ref matches Stedi)"
            return base
        if inc_vs == "AGREE":
            return "5_INCODE_OK"
        if inc_vs == "AMBIGUOUS":
            return "3_REVIEW_AMBIGUOUS"
        # no in-code entry, but Stedi has an opinion -> usable for reference rows
        if ref_vs == "DISAGREE":
            return "2_REF_SUSPECT (Stedi differs)"
        return "5_STEDI_CONFIRMED"
    # Stedi silent
    if incode and ref:
        a = plan_agreement(incode, ref)
        if a == "DISAGREE":
            return "4_CONFLICT_NO_STEDI"
        if a == "AGREE":
            return "6_OK_NO_STEDI"
        return "4_REVIEW_NO_STEDI"
    return "7_STEDI_SILENT"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--file", default="docs/ben/BCBS_ALPHA_PREFIX_MAPPING.csv")
    ap.add_argument("--mode", choices=["incode", "top", "both"], default="incode")
    ap.add_argument("--top", type=int, default=50,
                    help="When mode includes 'top': validate one prefix from each of "
                         "the N highest-volume reference plans.")
    ap.add_argument("--env-file", default=".env")
    ap.add_argument("--throttle", type=float, default=0.35, help="Seconds between Stedi calls")
    ap.add_argument("--limit", type=int, default=0, help="Cap total prefixes checked (0 = no cap)")
    ap.add_argument("--out", default="scripts/bcbs_prefix_validation.csv")
    args = ap.parse_args()

    key = _read_stedi_key(args.env_file)
    if not key:
        print("ERROR: STEDI_API_KEY not found in env or", args.env_file)
        sys.exit(1)

    ref = parse_reference(args.file)

    # Build the target prefix set.
    targets = []
    if args.mode in ("incode", "both"):
        targets += [p for p in BCBS_ALPHA_PREFIX_MAP if p != "R"]
    if args.mode in ("top", "both"):
        vol = reference_volume(args.file)
        top_plans = {name for name, _ in vol.most_common(args.top)}
        # one representative prefix per top plan (first seen in the CSV)
        seen_plans = set()
        for prefix, name in ref.items():
            if name in top_plans and name not in seen_plans:
                targets.append(prefix)
                seen_plans.add(name)
    # de-dup preserving order
    targets = list(dict.fromkeys(targets))
    if args.limit:
        targets = targets[: args.limit]

    print(f"Validating {len(targets)} prefixes against Stedi "
          f"(mode={args.mode}, throttle={args.throttle}s)\n")

    results = []
    with httpx.Client(timeout=15.0) as client:
        for i, prefix in enumerate(targets, 1):
            incode_entry = BCBS_ALPHA_PREFIX_MAP.get(prefix)
            incode_name = incode_entry["name"] if incode_entry else ""
            incode_sid = (incode_entry or {}).get("stedi_id") or ""
            ref_name = ref.get(prefix, "")
            st_name, st_id, st_states, n = stedi_lookup(client, key, prefix)
            v = verdict(incode_name, incode_sid, ref_name, st_name, st_id, n)
            results.append({
                "prefix": prefix,
                "incode_name": incode_name,
                "incode_stedi_id": incode_sid,
                "ref_name": ref_name,
                "stedi_name": st_name or "",
                "stedi_id": st_id or "",
                "stedi_states": st_states or "",
                "stedi_alias_matches": n,
                "verdict": v,
            })
            if i % 10 == 0 or i == len(targets):
                print(f"  ...{i}/{len(targets)}")
            time.sleep(args.throttle)

    results.sort(key=lambda r: r["verdict"])

    with open(args.out, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(results[0].keys()))
        w.writeheader()
        w.writerows(results)

    # Summary
    print("\n=== VERDICT SUMMARY ===")
    for v, c in Counter(r["verdict"] for r in results).most_common():
        print(f"  {c:4}  {v}")

    stedi_opinion = sum(1 for r in results if r["stedi_alias_matches"] > 0)
    print(f"\nStedi had an alias opinion on {stedi_opinion}/{len(results)} prefixes "
          f"({100*stedi_opinion//max(len(results),1)}%).")

    print("\n=== FLAGGED (in-code likely wrong / needs review) ===")
    for r in results:
        if r["verdict"][0] in ("1", "2", "3", "4"):
            sid = f"  [incode_id={r['incode_stedi_id']} vs stedi_id={r['stedi_id']}]" \
                  if r["incode_stedi_id"] else ""
            print(f"  {r['prefix']}  {r['verdict']}")
            print(f"        in-code : {r['incode_name'] or '-'}")
            print(f"        ref     : {r['ref_name'] or '-'}")
            print(f"        Stedi   : {r['stedi_name'] or '-'} ({r['stedi_id'] or 'n/a'}, {r['stedi_states'] or '?'}){sid}")

    print(f"\nFull report: {args.out}")


if __name__ == "__main__":
    main()
