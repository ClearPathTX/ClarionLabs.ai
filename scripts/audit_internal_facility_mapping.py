"""Audit the internal org's facility mapping coverage (Epic 12 Phase 7.1).

Migration 212 (Phase 2.5c) seeded ~14 facility rows for the internal org
and re-mapped its Google + Meta ad accounts to the right facilities. Two
surfaces were NOT touched by that migration:

  1. CTM tracking numbers (`organization_ctm_tracking_numbers.facility_id`)
  2. Salesforce lead sources (`facility_lead_source_overrides`)

This script inventories what's mapped vs. unmapped for both surfaces under
INTERNAL_ORG_ID, then proposes facility assignments for the unmapped rows
by fuzzy-matching against `FACILITY_REGISTRY_DATA` (the same hardcoded
mapping migration 212 used for ad accounts).

Operator workflow:

  # Step 1 — generate the report. Writes JSON to /tmp/<timestamp>.json.
  python scripts/audit_internal_facility_mapping.py --report

  # Step 2 — review the JSON. Edit the `decision` field on individual rows
  # if the script's fuzzy match is wrong. High-confidence proposals
  # (score >= --confidence-threshold) come pre-set to "apply".

  # Step 3 — commit the proposals. `--apply` only writes rows whose
  # decision is "apply"; everything else is skipped.
  python scripts/audit_internal_facility_mapping.py --apply \\
      --report-file=/tmp/audit-2026-05-21T12-00.json

The script is operator-run; it does NOT live as a Celery task or API
endpoint. Re-run quarterly when new ad accounts get added to internal.
"""
from __future__ import annotations

import argparse
import dataclasses
import json
import re
import sys
import uuid
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from typing import Optional

from sqlalchemy import text

from app.core.constants import INTERNAL_ORG_ID
from app.db.session import get_unscoped_session
from app.llm.facility_registry import FACILITY_REGISTRY_DATA


# ---------------------------------------------------------------------------
# Fuzzy matching
# ---------------------------------------------------------------------------


def _normalize(s: str) -> str:
    """Lowercase, strip non-alphanumerics. Mirrors what a casual user would
    type to search — drops punctuation, hyphens, spaces, and case."""
    return re.sub(r"[^a-z0-9]+", "", (s or "").lower())


def _score_match(needle: str, hay: str) -> float:
    """Crude fuzzy score in [0, 1]. Returns 1.0 on exact normalized match,
    0.8 on substring containment, 0.0 on no overlap.

    Not Levenshtein — the registry already exhaustively lists variations
    per facility ("forward recovery", "forwardrecovery", "fwd recovery",
    etc.), so substring containment is sufficient + fast.
    """
    n_needle = _normalize(needle)
    n_hay = _normalize(hay)
    if not n_needle or not n_hay:
        return 0.0
    if n_needle == n_hay:
        return 1.0
    if n_needle in n_hay or n_hay in n_needle:
        return 0.85
    return 0.0


def _best_facility_for(label: str) -> tuple[Optional[str], float, Optional[str]]:
    """Match `label` against every variation in FACILITY_REGISTRY_DATA.

    Returns `(canonical_name, score, matched_variation)`. `canonical_name`
    is None when no variation scores above 0. Caller looks up the
    facility row by canonical_name in the live DB (the registry doesn't
    know facility row ids).
    """
    best_score = 0.0
    best_name: Optional[str] = None
    best_variation: Optional[str] = None
    for facility in FACILITY_REGISTRY_DATA:
        candidates = [facility.canonical_name, *facility.variations]
        for variation in candidates:
            score = _score_match(label, variation)
            if score > best_score:
                best_score = score
                best_name = facility.canonical_name
                best_variation = variation
                if score >= 1.0:
                    return best_name, best_score, best_variation
    return best_name, best_score, best_variation


# ---------------------------------------------------------------------------
# Report data shapes
# ---------------------------------------------------------------------------


@dataclasses.dataclass
class CtmRow:
    id: int
    name: Optional[str]
    source_name: Optional[str]
    phone_number: str
    facility_id: Optional[str]


@dataclasses.dataclass
class LeadSourceRow:
    source_value: str
    filter_field: Optional[str]
    filter_value: Optional[str]
    facility_id: Optional[str]


@dataclasses.dataclass
class FacilityRow:
    id: str
    slug: str
    name: str


@dataclasses.dataclass
class Proposal:
    """One row recommended for assignment to a facility."""
    surface: str                    # "ctm" or "lead_source"
    row_key: dict                   # primary key fields for the row
    label: str                      # the string we matched on
    proposed_facility_id: str
    proposed_facility_name: str
    matched_variation: str
    confidence: float
    decision: str                   # "apply" / "skip" — operator may edit


@dataclasses.dataclass
class Unmapped:
    """Row that has no facility_id and no proposal scored above threshold."""
    surface: str
    row_key: dict
    label: str
    best_guess_name: Optional[str]
    best_guess_score: float


# ---------------------------------------------------------------------------
# Inventory
# ---------------------------------------------------------------------------


def _load_internal_facilities(db) -> dict[str, FacilityRow]:
    """Map canonical name → FacilityRow for the internal org.

    Slugs were generated from canonical names in migration 212; we look
    up by normalized name so the registry's canonical_name resolves to
    the actual facility.id we'll write into `facility_id`.
    """
    rows = db.execute(
        text(
            """
            SELECT id, slug, name
            FROM facilities
            WHERE organization_id = :org_id
              AND is_active = true
            """
        ),
        {"org_id": INTERNAL_ORG_ID},
    ).fetchall()
    out: dict[str, FacilityRow] = {}
    for row in rows:
        out[_normalize(row[2])] = FacilityRow(id=row[0], slug=row[1], name=row[2])
    return out


def _load_ctm_rows(db) -> list[CtmRow]:
    rows = db.execute(
        text(
            """
            SELECT id, name, source_name, phone_number, facility_id
            FROM organization_ctm_tracking_numbers
            WHERE organization_id = :org_id
              AND is_active = true
            ORDER BY id
            """
        ),
        {"org_id": INTERNAL_ORG_ID},
    ).fetchall()
    return [
        CtmRow(id=r[0], name=r[1], source_name=r[2], phone_number=r[3], facility_id=r[4])
        for r in rows
    ]


def _load_lead_source_rows(db) -> list[LeadSourceRow]:
    """Existing rows + (optionally) discovered source values from leads.

    The override table starts empty for the internal org. We don't yet
    have a programmatic discovery path for SF source strings — those
    live in `organization_salesforce_leads.lead_source`. For now this
    script only reports on the override table itself; SF source
    discovery is left as a manual follow-up the operator runs via the
    audit's troubleshooting section.
    """
    rows = db.execute(
        text(
            """
            SELECT source_value, filter_field, filter_value, facility_id
            FROM facility_lead_source_overrides
            WHERE organization_id = :org_id
              AND is_active = true
            ORDER BY source_value
            """
        ),
        {"org_id": INTERNAL_ORG_ID},
    ).fetchall()
    return [
        LeadSourceRow(
            source_value=r[0],
            filter_field=r[1],
            filter_value=r[2],
            facility_id=r[3],
        )
        for r in rows
    ]


# ---------------------------------------------------------------------------
# Proposal generation
# ---------------------------------------------------------------------------


def _propose_ctm(
    rows: list[CtmRow],
    facilities: dict[str, FacilityRow],
    threshold: float,
) -> tuple[list[Proposal], list[Unmapped]]:
    """For each unmapped CTM row, propose a facility based on `name` or
    `source_name`. Confidence above threshold → "apply"; below → unmapped."""
    proposals: list[Proposal] = []
    unmapped: list[Unmapped] = []
    for row in rows:
        if row.facility_id is not None:
            continue
        label = row.name or row.source_name or row.phone_number
        canonical, score, variation = _best_facility_for(label)
        if canonical is None or score < threshold:
            unmapped.append(
                Unmapped(
                    surface="ctm",
                    row_key={"id": row.id},
                    label=label,
                    best_guess_name=canonical,
                    best_guess_score=score,
                )
            )
            continue
        facility = facilities.get(_normalize(canonical))
        if facility is None:
            # Registry knows about this canonical_name but the facilities
            # table doesn't have a matching row. Falls into the "needs
            # manual" bucket — operator must create the facility first.
            unmapped.append(
                Unmapped(
                    surface="ctm",
                    row_key={"id": row.id},
                    label=label,
                    best_guess_name=canonical,
                    best_guess_score=score,
                )
            )
            continue
        proposals.append(
            Proposal(
                surface="ctm",
                row_key={"id": row.id},
                label=label,
                proposed_facility_id=facility.id,
                proposed_facility_name=facility.name,
                matched_variation=variation or "",
                confidence=score,
                decision="apply",
            )
        )
    return proposals, unmapped


# ---------------------------------------------------------------------------
# Application
# ---------------------------------------------------------------------------


def _apply_proposals(db, proposals: list[Proposal]) -> dict[str, int]:
    """Commit the proposals to the DB. Returns a count summary."""
    counts = defaultdict(int)
    for p in proposals:
        if p.decision != "apply":
            counts["skipped"] += 1
            continue
        if p.surface == "ctm":
            db.execute(
                text(
                    """
                    UPDATE organization_ctm_tracking_numbers
                    SET facility_id = :facility_id,
                        last_updated = now()
                    WHERE id = :id
                      AND organization_id = :org_id
                      AND facility_id IS NULL
                    """
                ),
                {
                    "facility_id": p.proposed_facility_id,
                    "id": p.row_key["id"],
                    "org_id": INTERNAL_ORG_ID,
                },
            )
            counts["ctm_updated"] += 1
        elif p.surface == "lead_source":
            db.execute(
                text(
                    """
                    INSERT INTO facility_lead_source_overrides (
                        id, organization_id, facility_id, source_value, is_active, created_at
                    ) VALUES (
                        :id, :org_id, :facility_id, :source_value, true, now()
                    )
                    """
                ),
                {
                    "id": str(uuid.uuid4()),
                    "org_id": INTERNAL_ORG_ID,
                    "facility_id": p.proposed_facility_id,
                    "source_value": p.row_key["source_value"],
                },
            )
            counts["lead_source_inserted"] += 1
    db.commit()
    return dict(counts)


# ---------------------------------------------------------------------------
# Coverage table
# ---------------------------------------------------------------------------


def _coverage_table(rows: list[CtmRow]) -> dict[str, int]:
    """Counts: total, mapped, unmapped."""
    total = len(rows)
    mapped = sum(1 for r in rows if r.facility_id is not None)
    return {"total": total, "mapped": mapped, "unmapped": total - mapped}


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def _run_report(threshold: float, output_path: Path) -> int:
    db = get_unscoped_session()
    try:
        facilities = _load_internal_facilities(db)
        ctm_rows = _load_ctm_rows(db)
        lead_source_rows = _load_lead_source_rows(db)

        ctm_proposals, ctm_unmapped = _propose_ctm(ctm_rows, facilities, threshold)
        # Lead-source rows are NOT auto-proposed: the table starts empty
        # for internal, so there's no "unmapped row" to match. We report
        # what's there for visibility.
        coverage_ctm = _coverage_table(ctm_rows)

        report = {
            "generated_at": datetime.utcnow().isoformat() + "Z",
            "internal_org_id": INTERNAL_ORG_ID,
            "confidence_threshold": threshold,
            "facilities_in_registry": len(FACILITY_REGISTRY_DATA),
            "facilities_in_db": len(facilities),
            "coverage": {
                "ctm_tracking_numbers": coverage_ctm,
                "lead_source_overrides": {
                    "total_active_rows": len(lead_source_rows),
                },
            },
            "ctm_proposals": [dataclasses.asdict(p) for p in ctm_proposals],
            "ctm_unmapped": [dataclasses.asdict(u) for u in ctm_unmapped],
            "lead_source_existing": [
                dataclasses.asdict(r) for r in lead_source_rows
            ],
        }

        output_path.write_text(json.dumps(report, indent=2, default=str))

        # Human-readable summary on stdout.
        print(f"Audit report saved to {output_path}")
        print()
        print("CTM tracking numbers (internal org):")
        print(f"  total active: {coverage_ctm['total']}")
        print(f"  mapped:       {coverage_ctm['mapped']}")
        print(f"  unmapped:     {coverage_ctm['unmapped']}")
        print(f"    proposed:   {len(ctm_proposals)} (>= {threshold} confidence)")
        print(f"    no match:   {len(ctm_unmapped)}")
        print()
        print("SF lead source overrides (internal org):")
        print(f"  active rows:  {len(lead_source_rows)}")
        print()
        if ctm_proposals:
            print("Sample of high-confidence CTM proposals:")
            for p in ctm_proposals[:5]:
                print(
                    f"  ctm.id={p.row_key['id']:>5}  "
                    f"label={p.label!r}  ->  {p.proposed_facility_name} "
                    f"(matched on {p.matched_variation!r}, score={p.confidence})"
                )
            if len(ctm_proposals) > 5:
                print(f"  ... and {len(ctm_proposals) - 5} more (see JSON)")
        if ctm_unmapped:
            print()
            print("Sample of unmapped CTM rows (need manual review):")
            for u in ctm_unmapped[:5]:
                hint = (
                    f" — best guess {u.best_guess_name!r} (score {u.best_guess_score})"
                    if u.best_guess_name
                    else " — no registry match at all"
                )
                print(f"  ctm.id={u.row_key['id']:>5}  label={u.label!r}{hint}")
            if len(ctm_unmapped) > 5:
                print(f"  ... and {len(ctm_unmapped) - 5} more (see JSON)")
        print()
        print("Next: review the JSON, then re-run with --apply --report-file=<path>")
        return 0
    finally:
        db.close()


def _run_apply(report_file: Path) -> int:
    if not report_file.exists():
        print(f"Report file not found: {report_file}", file=sys.stderr)
        return 1
    payload = json.loads(report_file.read_text())
    proposals_data = payload.get("ctm_proposals", []) + payload.get("lead_source_proposals", [])
    proposals = [Proposal(**p) for p in proposals_data]

    db = get_unscoped_session()
    try:
        counts = _apply_proposals(db, proposals)
    finally:
        db.close()

    print(f"Applied proposals from {report_file}")
    for k, v in counts.items():
        print(f"  {k}: {v}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Audit + propose facility assignments for the internal org.",
    )
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument(
        "--report",
        action="store_true",
        help="Inventory mapped vs. unmapped rows + generate proposal JSON.",
    )
    mode.add_argument(
        "--apply",
        action="store_true",
        help="Commit the proposals from a --report run.",
    )
    parser.add_argument(
        "--confidence-threshold",
        type=float,
        default=0.85,
        help="Minimum match score to auto-propose 'apply' (default: 0.85).",
    )
    parser.add_argument(
        "--report-file",
        type=Path,
        default=None,
        help=(
            "Where to write/read the JSON report. Defaults to "
            "/tmp/audit-internal-facility-<ts>.json for --report. Required "
            "for --apply."
        ),
    )
    args = parser.parse_args()

    if args.report:
        ts = datetime.utcnow().strftime("%Y-%m-%dT%H-%M-%S")
        out = args.report_file or Path(f"/tmp/audit-internal-facility-{ts}.json")
        return _run_report(args.confidence_threshold, out)
    elif args.apply:
        if args.report_file is None:
            print(
                "--apply requires --report-file pointing at a prior --report's JSON",
                file=sys.stderr,
            )
            return 1
        return _run_apply(args.report_file)
    return 1


if __name__ == "__main__":
    sys.exit(main())
