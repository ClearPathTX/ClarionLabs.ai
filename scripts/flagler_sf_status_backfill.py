"""Repair crm_enhancement.status for Flagler from Salesforce data.

Why this exists
---------------
The CRM Import Wizard that loaded Flagler's historical SF data normalized
Lead.Status into a small set of buckets (prospect / disqualified / qualified
/ contacted / follow_up / new / closed_lost / admitted). The original SF
Status was lost on crm_enhancement. This script reverses that flattening
using two source-of-truth layers:

  Layer 1 (base)     — organization_salesforce_leads.status
                        Reaches ~380K of 401K Flagler crm rows.
  Layer 2 (override) — organization_salesforce_opportunities.stage_name,
                        via converted_opportunity_id on the SF Lead.
                        Reaches ~38K rows. Wins over Layer 1 because the
                        Opp holds the post-conversion truth (the Lead row
                        freezes at "Qualified" in SF after conversion).

How to use
----------
Read-only audit / dry-run (default) — writes a CSV diff report, no DB writes:

    POSTGRES_SERVER=... POSTGRES_PASSWORD=... FLAGLER_ORG_ID=cf436d1f-...
    python scripts/flagler_sf_status_backfill.py
    # → scripts/flagler_sf_status_backfill_report.csv

Execute (writes the UPDATE statements, batched, with confirmation):

    python scripts/flagler_sf_status_backfill.py --execute

Both modes always produce the CSV. Execute mode also writes UPDATEs in
batches of 1000 with progress logging. Idempotent — re-running after a
successful execute produces zero changes.
"""
import argparse
import csv
import os
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

try:
    import psycopg2
    from psycopg2.extras import RealDictCursor
except ImportError:
    print("pip install psycopg2-binary", file=sys.stderr)
    sys.exit(2)


# ---------------------------------------------------------------------------
# Mapping tables — locked with user 2026-05-29
# ---------------------------------------------------------------------------
# Layer 1: Salesforce Lead.Status (verbatim) -> crm_enhancement.status
# Keys are lowercased for case-insensitive lookup at runtime.
SF_LEAD_STATUS_MAP: dict[str, str] = {
    # ---- open ----
    # SF "New" = lead exists in SF, no rep activity yet. Maps to `open` per
    # 2026-05-29 client decision (matches the new lead_status default).
    # The legacy `new` picklist value is preserved in the dropdown for
    # backward compat but isn't a backfill target.
    "new": "open",
    "open": "open",
    # ---- needs_followup ----
    "attempted contact": "needs_followup",
    "not answering": "needs_followup",
    "missed call": "needs_followup",
    "hang up": "needs_followup",
    "hang up/dead air": "needs_followup",
    "dead air/bad connection": "needs_followup",
    "follow-up": "needs_followup",
    "cb dnlvm": "needs_followup",
    "cb lvm": "needs_followup",
    "added to dialer": "needs_followup",
    # ---- needs_follow_up (legacy) ----
    "needs follow up": "needs_follow_up",
    "needs follow up - insurance": "needs_follow_up",
    "needs follow up - private pay": "needs_follow_up",
    # ---- needs_assessment ----
    "engaged": "needs_assessment",
    "working": "needs_assessment",
    "need info": "needs_assessment",
    "privacy policy not pulled": "needs_assessment",
    "private policy not pulled": "needs_assessment",
    "potential private pay": "needs_assessment",
    "potential cash pay": "needs_assessment",
    "needs assessment": "needs_assessment",
    # ---- qualified ----
    "qualified": "qualified",
    # ---- pending_vob / vob / approved ----
    "pending vob": "pending_vob",
    "vob": "vob",
    "viable vob": "approved_for_admission",
    "pitched vob": "approved_for_admission",
    # ---- pending_admit ----
    "pending admit": "pending_admit",
    "pending transferred": "pending_admit",
    # ---- rebook ----
    "booked and backed out": "rebook",
    # ---- admitted ----
    "admitted": "admitted",
    # ---- referred_out ----
    "spanish speaking": "referred_out",
    "spanish only": "referred_out",
    "adolescent": "referred_out",
    "adolescent under 18": "referred_out",
    "looking for a different facility": "referred_out",
    "looking for treatment in there area": "referred_out",
    "referred out": "referred_out",
    "referred out - cpts handled": "referred_out",
    "referred out - facility handled": "referred_out",
    "referred out admitted": "referred_out",
    "transferred - compassion referral": "referred_out",
    "transferred - quadrant referral": "referred_out",
    "transferred - treatment x viable vob": "referred_out",
    "pending referral": "referred_out",
    "no funds/state insurance": "referred_out",
    "state insurance/medicaid/medicare/no insurance": "referred_out",
    "financially denied": "referred_out",
    "clinically denied": "referred_out",
    # ---- long_term_follow_up / long_term_sober / ltfu_potential ----
    "long term follow up": "long_term_follow_up",
    "long term sober": "long_term_sober",
    "ltfu potential": "ltfu_potential",
    # ---- closed ----
    "closed": "closed",
    # ---- lost ----
    "do not call": "lost",
    "not seeking help": "lost",
    "not sa/mh": "lost",
    "unqualified": "lost",
    "facility call": "lost",
    "comp call": "lost",
    "al-anon": "lost",
    "language barrier": "lost",
    "not seeking substance abuse/wrong number": "lost",
    "invalid number": "lost",
    "duplicate call": "lost",
}

# Layer 2: Salesforce Opportunity.StageName -> crm_enhancement.status (override)
SF_OPP_STAGE_MAP: dict[str, str] = {
    "long term follow up": "long_term_follow_up",
    "admitted": "admitted",
    "pending vob": "pending_vob",
    "pending admit": "pending_admit",
    "approved for admission": "approved_for_admission",
    "needs assessment": "needs_assessment",
    "needs fu": "needs_followup",
    "needs follow up - ins": "needs_follow_up",
    "follow up needed": "needs_followup",
    "rebook": "rebook",
    "transfer successful": "admitted",
    "closed lost": "closed",
    "referred out": "referred_out",
    "financially declined": "referred_out",
    "clinically denied": "referred_out",
    "medically denied": "referred_out",
    "no coverage/state insurance": "referred_out",
    "spanish only": "referred_out",
    "medicare": "referred_out",
    "waiting on direction": "needs_assessment",
    "no contact info": "lost",
    "do not call": "lost",
    "dwa": "lost",
    "already in tx": "lost",
}


def lookup(map_: dict[str, str], raw: str | None) -> str | None:
    if not raw:
        return None
    return map_.get(raw.strip().lower())


# ---------------------------------------------------------------------------
# DB connection
# ---------------------------------------------------------------------------
def build_dsn() -> str:
    host = os.environ.get("POSTGRES_SERVER") or os.environ.get("POSTGRES_HOST")
    if not host:
        print("Missing POSTGRES_SERVER", file=sys.stderr)
        sys.exit(2)
    user = os.environ.get("POSTGRES_USER", "postgres")
    pwd = os.environ.get("POSTGRES_PASSWORD", "")
    db = os.environ.get("POSTGRES_DB", "clarion_postgres")
    port = os.environ.get("POSTGRES_PORT", "5432")
    return f"host={host} port={port} dbname={db} user={user} password={pwd} sslmode=require"


# ---------------------------------------------------------------------------
# Planning
# ---------------------------------------------------------------------------
def fetch_plan(cur, org_id: str) -> list[dict]:
    """Build a row-by-row plan: (lead_id, current_status, proposed_status, source).

    A single SQL query joins crm_enhancement to its SF Lead and (optionally)
    its SF Opportunity via the converted_opportunity_id chain. We compute
    the proposed status in Python so the mapping logic stays here, not in
    SQL CASE statements that would have to mirror it.
    """
    sql = """
        SELECT
          ce.id                                AS crm_id,
          ce.lead_id                           AS lead_id,
          ce.salesforce_id                     AS sf_id,
          ce.status                            AS current_status,
          sl.status                            AS sf_lead_status,
          sl.converted_opportunity_id          AS converted_opp_id,
          so.stage_name                        AS sf_opp_stage
        FROM crm_enhancement ce
        JOIN organization_salesforce_leads sl
          ON sl.organization_id = ce.organization_id
         AND sl.salesforce_id   = ce.salesforce_id
         AND sl.is_deleted      = false
        LEFT JOIN organization_salesforce_opportunities so
          ON so.organization_id = ce.organization_id
         AND so.salesforce_id   = sl.converted_opportunity_id
         AND so.is_deleted      = false
        WHERE ce.organization_id = %(org)s
    """
    cur.execute(sql, {"org": org_id})
    return cur.fetchall()


def plan_row(row: dict) -> dict | None:
    """Return a plan dict for one DB row, or None if no mapping applies.

    Proposed = Opp.stage_name lookup if joined and mapped,
               else SF Lead.status lookup if mapped,
               else None (skip — emit to unmapped report).
    """
    proposed = None
    source = None
    if row["sf_opp_stage"]:
        proposed = lookup(SF_OPP_STAGE_MAP, row["sf_opp_stage"])
        if proposed:
            source = f"opp:{row['sf_opp_stage']}"
    if not proposed and row["sf_lead_status"]:
        proposed = lookup(SF_LEAD_STATUS_MAP, row["sf_lead_status"])
        if proposed:
            source = f"lead:{row['sf_lead_status']}"

    if not proposed:
        # Unmapped — emit as None so caller can write to a separate report
        return {
            "crm_id": row["crm_id"],
            "lead_id": row["lead_id"],
            "salesforce_id": row["sf_id"],
            "current_status": row["current_status"],
            "sf_lead_status": row["sf_lead_status"],
            "sf_opp_stage": row["sf_opp_stage"],
            "proposed_status": None,
            "source": "UNMAPPED",
            "will_update": False,
        }

    return {
        "crm_id": row["crm_id"],
        "lead_id": row["lead_id"],
        "salesforce_id": row["sf_id"],
        "current_status": row["current_status"],
        "sf_lead_status": row["sf_lead_status"],
        "sf_opp_stage": row["sf_opp_stage"],
        "proposed_status": proposed,
        "source": source,
        "will_update": (row["current_status"] != proposed),
    }


# ---------------------------------------------------------------------------
# Reporting
# ---------------------------------------------------------------------------
def write_report(plan: list[dict], path: Path) -> tuple[int, int, int, Counter]:
    path.parent.mkdir(parents=True, exist_ok=True)
    will_update = unchanged = unmapped = 0
    transitions: Counter = Counter()
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow([
            "crm_id", "lead_id", "salesforce_id",
            "current_status", "sf_lead_status", "sf_opp_stage",
            "proposed_status", "source", "will_update",
        ])
        for p in plan:
            w.writerow([
                p["crm_id"], p["lead_id"], p["salesforce_id"],
                p["current_status"] or "", p["sf_lead_status"] or "",
                p["sf_opp_stage"] or "", p["proposed_status"] or "",
                p["source"], "Y" if p["will_update"] else "N",
            ])
            if p["source"] == "UNMAPPED":
                unmapped += 1
            elif p["will_update"]:
                will_update += 1
                transitions[(p["current_status"] or "(null)", p["proposed_status"])] += 1
            else:
                unchanged += 1
    return will_update, unchanged, unmapped, transitions


# ---------------------------------------------------------------------------
# Apply (execute mode)
# ---------------------------------------------------------------------------
def _do_batch(cur, org_id: str, batch: list[tuple[int, str]]) -> int:
    """Apply a single UPDATE batch. Returns rowcount.

    Builds an UPDATE ... FROM (VALUES ...) statement. We mogrify the VALUES
    inline (still safely quoted) so we can pass org_id as a separate %s
    param without execute_values' incompatibility with extra params.
    """
    values_sql = ",".join(
        cur.mogrify("(%s,%s)", (cid, st)).decode("utf-8") for cid, st in batch
    )
    sql = f"""
        UPDATE crm_enhancement AS ce
           SET status = data.new_status,
               updated_at = NOW()
          FROM (VALUES {values_sql}) AS data(crm_id, new_status)
         WHERE ce.id = data.crm_id
           AND ce.organization_id = %s
    """
    cur.execute(sql, (org_id,))
    return cur.rowcount


def apply_updates(conn, org_id: str, plan: list[dict], batch_size: int = 1000) -> int:
    """Apply UPDATEs in batches. Commits each batch."""
    updates = [
        (p["crm_id"], p["proposed_status"])
        for p in plan
        if p["will_update"] and p["proposed_status"]
    ]
    if not updates:
        print("Nothing to update.")
        return 0

    print(f"Applying {len(updates):,} UPDATEs in batches of {batch_size}...")
    total = 0
    cur = conn.cursor()
    for i in range(0, len(updates), batch_size):
        batch = updates[i : i + batch_size]
        n = _do_batch(cur, org_id, batch)
        conn.commit()
        total += n
        if (i // batch_size) % 10 == 0 or (i + batch_size) >= len(updates):
            print(f"  ...batch {i // batch_size + 1}: applied {total:,} so far")
    cur.close()
    print(f"Applied {total:,} UPDATEs total.")
    return total


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------
def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--execute", action="store_true",
        help="Actually write UPDATEs. Default is dry-run (report only)."
    )
    parser.add_argument(
        "--report", default="scripts/flagler_sf_status_backfill_report.csv",
        help="CSV report path (default: scripts/flagler_sf_status_backfill_report.csv)",
    )
    parser.add_argument(
        "--batch-size", type=int, default=1000,
        help="UPDATE batch size (default 1000)",
    )
    args = parser.parse_args()

    org_id = os.environ.get("FLAGLER_ORG_ID")
    if not org_id:
        print("Set FLAGLER_ORG_ID env var", file=sys.stderr)
        return 2

    dsn = build_dsn()
    print(f"Connecting to: {dsn.split('password=')[0]}***")
    conn = psycopg2.connect(dsn)
    cur = conn.cursor(cursor_factory=RealDictCursor)

    print(f"Org: {org_id}")
    print("Fetching plan (this may take ~30s for 400K rows)...")
    rows = fetch_plan(cur, org_id)
    print(f"Fetched {len(rows):,} crm rows joinable to SF Lead.")

    plan: list[dict] = []
    for row in rows:
        p = plan_row(row)
        if p:
            plan.append(p)

    report_path = Path(args.report)
    print(f"Writing report to {report_path} ...")
    will_update, unchanged, unmapped, transitions = write_report(plan, report_path)

    print()
    print("=" * 70)
    print("PLAN SUMMARY")
    print("=" * 70)
    print(f"  total joinable rows:     {len(plan):>10,}")
    print(f"  will update:             {will_update:>10,}")
    print(f"  unchanged (already ok):  {unchanged:>10,}")
    print(f"  UNMAPPED (no rule):      {unmapped:>10,}")
    print()
    print("Top 20 transitions (current -> proposed):")
    for (cur_s, new_s), n in transitions.most_common(20):
        print(f"  {str(cur_s):<25} -> {str(new_s):<25} {n:>10,}")
    print()

    if not args.execute:
        print("DRY RUN — no DB writes. Review the CSV, then re-run with --execute.")
        cur.close()
        conn.close()
        return 0

    if will_update == 0:
        print("Nothing to update. Done.")
        cur.close()
        conn.close()
        return 0

    print()
    print("=" * 70)
    print(f"  ABOUT TO WRITE {will_update:,} UPDATEs to crm_enhancement.status")
    print(f"  Org: {org_id}")
    print(f"  Batch size: {args.batch_size}")
    print("=" * 70)
    confirm = input("Type 'yes' to proceed: ")
    if confirm.strip().lower() != "yes":
        print("Aborted.")
        cur.close()
        conn.close()
        return 0

    cur.close()
    started_at = datetime.now(timezone.utc)
    applied = apply_updates(conn, org_id, plan, batch_size=args.batch_size)
    elapsed = (datetime.now(timezone.utc) - started_at).total_seconds()
    print(f"\nApplied {applied:,} updates in {elapsed:.1f}s")
    conn.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
