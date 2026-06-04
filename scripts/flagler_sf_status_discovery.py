"""Discovery: what Salesforce status/stage values exist for Flagler?

Read-only. Lists distinct SF Lead.Status and SF Opportunity.StageName values
in Flagler's tenant rows so we can build a real-data-grounded mapping to
crm_enhancement.status before running any backfill.

Standalone — no app imports, so it can run with just psycopg2 against any
Postgres URI. Set DATABASE_URL or POSTGRES_* env vars and run:

    python scripts/flagler_sf_status_discovery.py

The script never writes — all queries are SELECT.
"""
import os
import sys
from urllib.parse import quote_plus

try:
    import psycopg2
    from psycopg2.extras import RealDictCursor
except ImportError:
    print("psycopg2 not installed. pip install psycopg2-binary", file=sys.stderr)
    sys.exit(2)


def build_dsn() -> str:
    url = os.environ.get("DATABASE_URL")
    if url:
        return url
    host = os.environ.get("POSTGRES_SERVER") or os.environ.get("POSTGRES_HOST")
    user = os.environ.get("POSTGRES_USER", "postgres")
    pwd = os.environ.get("POSTGRES_PASSWORD", "")
    db = os.environ.get("POSTGRES_DB", "clarion_postgres")
    port = os.environ.get("POSTGRES_PORT", "5432")
    if not host:
        print(
            "Missing host: set DATABASE_URL or POSTGRES_SERVER",
            file=sys.stderr,
        )
        sys.exit(2)
    return (
        f"host={host} port={port} dbname={db} "
        f"user={user} password={pwd} sslmode=require"
    )


def find_flagler_org_id(cur) -> tuple[str, str]:
    """Return (org_id, org_name) for Flagler. Tries name match first."""
    cur.execute(
        "SELECT id, name FROM organizations "
        "WHERE name ILIKE %s OR name ILIKE %s "
        "ORDER BY created_at ASC LIMIT 5",
        ("%flagler%", "%Flagler%"),
    )
    rows = cur.fetchall()
    if not rows:
        print("Could not find any organization with 'flagler' in the name", file=sys.stderr)
        sys.exit(3)
    if len(rows) > 1:
        print("Multiple matches — pick one:", file=sys.stderr)
        for r in rows:
            print(f"  {r['id']}  {r['name']}", file=sys.stderr)
        print("Set FLAGLER_ORG_ID env var to disambiguate.", file=sys.stderr)
        forced = os.environ.get("FLAGLER_ORG_ID")
        if not forced:
            sys.exit(3)
        for r in rows:
            if r["id"] == forced:
                return r["id"], r["name"]
        sys.exit(3)
    return rows[0]["id"], rows[0]["name"]


def section(title: str) -> None:
    print("=" * 78)
    print(title)
    print("=" * 78)


def run_distribution(cur, sql: str, params: dict, title: str) -> None:
    section(title)
    cur.execute(sql, params)
    rows = cur.fetchall()
    if not rows:
        print("  (no rows)")
        return
    total = sum(r["n"] for r in rows)
    print(f"  total rows: {total:,}")
    for r in rows:
        value = r.get("value")
        count = r["n"]
        pct = (count / total * 100) if total else 0.0
        display = value if value is not None else "(null)"
        print(f"  {str(display):<60} {count:>10,} ({pct:5.1f}%)")
    print()


def main() -> int:
    dsn = build_dsn()
    print(f"Connecting to: {dsn.split('password=')[0]}***")
    conn = psycopg2.connect(dsn)
    conn.set_session(readonly=True)
    cur = conn.cursor(cursor_factory=RealDictCursor)

    org_id_override = os.environ.get("FLAGLER_ORG_ID")
    if org_id_override:
        cur.execute("SELECT id, name FROM organizations WHERE id = %s", (org_id_override,))
        row = cur.fetchone()
        if not row:
            print(f"FLAGLER_ORG_ID={org_id_override} not found", file=sys.stderr)
            sys.exit(3)
        org_id, org_name = row["id"], row["name"]
    else:
        org_id, org_name = find_flagler_org_id(cur)

    print(f"\nFlagler org: {org_name} ({org_id})\n")

    # ---- Q1: SF Lead.status distribution ------------------------------------
    run_distribution(
        cur,
        """
        SELECT status AS value, COUNT(*) AS n
          FROM organization_salesforce_leads
         WHERE organization_id = %(org_id)s
           AND is_deleted = false
         GROUP BY status
         ORDER BY n DESC
        """,
        {"org_id": org_id},
        "Q1 — organization_salesforce_leads.status distribution (Flagler)",
    )

    # ---- Q1b: stage_status (separate column) --------------------------------
    run_distribution(
        cur,
        """
        SELECT stage_status AS value, COUNT(*) AS n
          FROM organization_salesforce_leads
         WHERE organization_id = %(org_id)s
           AND is_deleted = false
         GROUP BY stage_status
         ORDER BY n DESC
        """,
        {"org_id": org_id},
        "Q1b — organization_salesforce_leads.stage_status distribution",
    )

    # ---- Q2: SF Opportunity.stage_name --------------------------------------
    run_distribution(
        cur,
        """
        SELECT stage_name AS value, COUNT(*) AS n
          FROM organization_salesforce_opportunities
         WHERE organization_id = %(org_id)s
           AND is_deleted = false
         GROUP BY stage_name
         ORDER BY n DESC
        """,
        {"org_id": org_id},
        "Q2 — organization_salesforce_opportunities.stage_name distribution",
    )

    # ---- Q3: Current crm_enhancement.status ---------------------------------
    run_distribution(
        cur,
        """
        SELECT status AS value, COUNT(*) AS n
          FROM crm_enhancement
         WHERE organization_id = %(org_id)s
         GROUP BY status
         ORDER BY n DESC
        """,
        {"org_id": org_id},
        "Q3 — crm_enhancement.status (CURRENT, mis-set)",
    )

    # ---- Q4: Join coverage between crm_enhancement and SF leads -------------
    section("Q4 -- crm_enhancement join organization_salesforce_leads coverage")
    cur.execute(
        """
        SELECT
          (SELECT COUNT(*) FROM crm_enhancement
            WHERE organization_id = %(org_id)s) AS total_crm,
          (SELECT COUNT(*) FROM crm_enhancement
            WHERE organization_id = %(org_id)s AND salesforce_id IS NOT NULL) AS crm_with_sf_id,
          (SELECT COUNT(*) FROM organization_salesforce_leads
            WHERE organization_id = %(org_id)s AND is_deleted = false) AS total_sf_leads,
          (SELECT COUNT(*)
             FROM crm_enhancement ce
             JOIN organization_salesforce_leads sl
               ON sl.organization_id = ce.organization_id
              AND sl.salesforce_id = ce.salesforce_id
            WHERE ce.organization_id = %(org_id)s
              AND sl.is_deleted = false) AS joinable_rows
        """,
        {"org_id": org_id},
    )
    r = cur.fetchone()
    if r:
        print(f"  crm_enhancement total:                    {r['total_crm']:>10,}")
        print(f"  crm_enhancement with salesforce_id:       {r['crm_with_sf_id']:>10,}")
        print(f"  organization_salesforce_leads total:      {r['total_sf_leads']:>10,}")
        print(f"  joinable on (org_id, salesforce_id):      {r['joinable_rows']:>10,}")
    print()

    # ---- Q5: Join coverage between crm_enhancement and SF opps --------------
    section("Q5 -- crm_enhancement join organization_salesforce_opportunities coverage")
    cur.execute(
        """
        SELECT
          (SELECT COUNT(*) FROM organization_salesforce_opportunities
            WHERE organization_id = %(org_id)s AND is_deleted = false) AS total_sf_opps,
          (SELECT COUNT(*)
             FROM crm_enhancement ce
             JOIN organization_salesforce_opportunities so
               ON so.organization_id = ce.organization_id
              AND so.salesforce_id = ce.salesforce_id
            WHERE ce.organization_id = %(org_id)s
              AND so.is_deleted = false) AS joinable_opp_rows
        """,
        {"org_id": org_id},
    )
    r = cur.fetchone()
    if r:
        print(f"  organization_salesforce_opportunities total: {r['total_sf_opps']:>10,}")
        print(f"  joinable on (org_id, salesforce_id):         {r['joinable_opp_rows']:>10,}")
    print()

    # ---- Q6: Cross-tab -- current crm status vs sf lead status --------------
    section("Q6 -- Cross-tab: crm_enhancement.status vs SF Lead.status (top 30)")
    cur.execute(
        """
        SELECT ce.status AS current_status,
               sl.status AS sf_status,
               COUNT(*) AS n
          FROM crm_enhancement ce
          JOIN organization_salesforce_leads sl
            ON sl.organization_id = ce.organization_id
           AND sl.salesforce_id = ce.salesforce_id
         WHERE ce.organization_id = %(org_id)s
           AND sl.is_deleted = false
         GROUP BY ce.status, sl.status
         ORDER BY n DESC
         LIMIT 30
        """,
        {"org_id": org_id},
    )
    rows = cur.fetchall()
    if rows:
        for r in rows:
            cur_s = str(r["current_status"] or "(null)")
            sf_s = str(r["sf_status"] or "(null)")
            print(f"  current={cur_s:<22} | sf={sf_s:<40} | {r['n']:>10,}")
    else:
        print("  (no joinable rows)")
    print()

    print("Done.")
    cur.close()
    conn.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
