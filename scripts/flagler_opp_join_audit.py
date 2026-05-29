"""Why are only 7,400 of 45,974 Flagler opportunities joined to crm_enhancement?

Hypothesis: crm_enhancement.salesforce_id stores the SF Lead Id for imported
leads. SF Opportunities have their own (different) Id. When a Lead converts in
SF, the Lead's converted_opportunity_id points at the new Opp Id. So to join
crm_enhancement to Opps we should join via converted_opportunity_id, not
directly on salesforce_id.

Read-only. Run with:
  POSTGRES_SERVER=... POSTGRES_PASSWORD=... FLAGLER_ORG_ID=...
  python scripts/flagler_opp_join_audit.py
"""
import os
import sys

try:
    import psycopg2
    from psycopg2.extras import RealDictCursor
except ImportError:
    print("pip install psycopg2-binary", file=sys.stderr)
    sys.exit(2)


def build_dsn() -> str:
    host = os.environ["POSTGRES_SERVER"]
    user = os.environ.get("POSTGRES_USER", "postgres")
    pwd = os.environ.get("POSTGRES_PASSWORD", "")
    db = os.environ.get("POSTGRES_DB", "clarion_postgres")
    port = os.environ.get("POSTGRES_PORT", "5432")
    return (
        f"host={host} port={port} dbname={db} "
        f"user={user} password={pwd} sslmode=require"
    )


def section(t):
    print("=" * 78)
    print(t)
    print("=" * 78)


def main() -> int:
    org_id = os.environ["FLAGLER_ORG_ID"]
    conn = psycopg2.connect(build_dsn())
    conn.set_session(readonly=True)
    cur = conn.cursor(cursor_factory=RealDictCursor)

    # Q1: How many SF leads have a converted_opportunity_id?
    section("Q1 -- SF leads with converted_opportunity_id (conversion rate)")
    cur.execute(
        """
        SELECT
          COUNT(*) AS total,
          COUNT(converted_opportunity_id) AS with_opp_id,
          COUNT(*) FILTER (WHERE is_converted = true) AS marked_converted
        FROM organization_salesforce_leads
        WHERE organization_id = %(org)s AND is_deleted = false
        """,
        {"org": org_id},
    )
    r = cur.fetchone()
    print(f"  total SF leads:                   {r['total']:>10,}")
    print(f"  with converted_opportunity_id:    {r['with_opp_id']:>10,}")
    print(f"  is_converted=true:                {r['marked_converted']:>10,}")
    print()

    # Q2: Cross-tab the converted_opportunity_id vs the opp table
    section("Q2 -- Are the converted_opportunity_ids actually in the opps table?")
    cur.execute(
        """
        WITH lead_opps AS (
          SELECT DISTINCT converted_opportunity_id AS opp_id
          FROM organization_salesforce_leads
          WHERE organization_id = %(org)s
            AND is_deleted = false
            AND converted_opportunity_id IS NOT NULL
        )
        SELECT
          (SELECT COUNT(*) FROM lead_opps)                                    AS unique_lead_opp_ids,
          (SELECT COUNT(*) FROM lead_opps lo
              JOIN organization_salesforce_opportunities o
                ON o.organization_id = %(org)s
               AND o.salesforce_id = lo.opp_id
             WHERE o.is_deleted = false)                                      AS lead_opps_in_opps_table,
          (SELECT COUNT(*) FROM organization_salesforce_opportunities
            WHERE organization_id = %(org)s AND is_deleted = false)           AS total_opps
        """,
        {"org": org_id},
    )
    r = cur.fetchone()
    print(f"  unique converted_opportunity_ids on SF Leads: {r['unique_lead_opp_ids']:>10,}")
    print(f"  of those, found in opportunities table:       {r['lead_opps_in_opps_table']:>10,}")
    print(f"  total opportunities for org:                  {r['total_opps']:>10,}")
    orphan = r["total_opps"] - r["lead_opps_in_opps_table"]
    print(f"  opps NOT reachable from any SF Lead:          {orphan:>10,}")
    print()

    # Q3: How many crm_enhancement rows could reach an opp via the lead chain?
    section("Q3 -- crm_enhancement -> SF Lead -> Opportunity reachability")
    cur.execute(
        """
        SELECT COUNT(*) AS reachable
        FROM crm_enhancement ce
        JOIN organization_salesforce_leads sl
          ON sl.organization_id = ce.organization_id
         AND sl.salesforce_id = ce.salesforce_id
        JOIN organization_salesforce_opportunities so
          ON so.organization_id = ce.organization_id
         AND so.salesforce_id = sl.converted_opportunity_id
        WHERE ce.organization_id = %(org)s
          AND sl.is_deleted = false
          AND so.is_deleted = false
        """,
        {"org": org_id},
    )
    r = cur.fetchone()
    print(f"  crm rows reachable to an Opp via SF Lead chain: {r['reachable']:>10,}")
    print()

    # Q4: Status distribution of those reachable rows -- where the opp tells us
    # something different than the lead. This is the "use opp as the truth" case.
    section("Q4 -- For reachable rows: SF Lead.status vs Opportunity.stage_name (top 25)")
    cur.execute(
        """
        SELECT sl.status AS lead_status, so.stage_name AS opp_stage, COUNT(*) AS n
          FROM crm_enhancement ce
          JOIN organization_salesforce_leads sl
            ON sl.organization_id = ce.organization_id
           AND sl.salesforce_id = ce.salesforce_id
          JOIN organization_salesforce_opportunities so
            ON so.organization_id = ce.organization_id
           AND so.salesforce_id = sl.converted_opportunity_id
         WHERE ce.organization_id = %(org)s
           AND sl.is_deleted = false
           AND so.is_deleted = false
         GROUP BY sl.status, so.stage_name
         ORDER BY n DESC
         LIMIT 25
        """,
        {"org": org_id},
    )
    rows = cur.fetchall()
    for row in rows:
        print(
            f"  lead.status={str(row['lead_status'] or '(null)'):<35} | "
            f"opp.stage={str(row['opp_stage'] or '(null)'):<30} | "
            f"{row['n']:>8,}"
        )
    print()

    # Q5: Why the other 38,574 opps don't reach a crm_enhancement row.
    section("Q5 -- Sample the 'orphan' opportunities (top 25 stages)")
    cur.execute(
        """
        SELECT so.stage_name AS value, COUNT(*) AS n
          FROM organization_salesforce_opportunities so
         WHERE so.organization_id = %(org)s
           AND so.is_deleted = false
           AND NOT EXISTS (
             SELECT 1 FROM organization_salesforce_leads sl
              WHERE sl.organization_id = so.organization_id
                AND sl.is_deleted = false
                AND sl.converted_opportunity_id = so.salesforce_id
           )
         GROUP BY so.stage_name
         ORDER BY n DESC
         LIMIT 25
        """,
        {"org": org_id},
    )
    rows = cur.fetchall()
    for row in rows:
        print(
            f"  orphan opp stage={str(row['value'] or '(null)'):<45} | "
            f"{row['n']:>8,}"
        )
    print()

    # Q6: Do orphan opps have account_id, primary_contact_id we could match?
    section("Q6 -- Orphan opps: how are they linked? (account_id / contact_id presence)")
    cur.execute(
        """
        SELECT
          COUNT(*)                                            AS orphan_total,
          COUNT(account_id) FILTER (WHERE account_id <> '')    AS has_account,
          COUNT(primary_contact_id) FILTER (WHERE primary_contact_id <> '') AS has_contact
        FROM organization_salesforce_opportunities so
        WHERE so.organization_id = %(org)s
          AND so.is_deleted = false
          AND NOT EXISTS (
            SELECT 1 FROM organization_salesforce_leads sl
             WHERE sl.organization_id = so.organization_id
               AND sl.is_deleted = false
               AND sl.converted_opportunity_id = so.salesforce_id
          )
        """,
        {"org": org_id},
    )
    r = cur.fetchone()
    print(f"  orphan total:          {r['orphan_total']:>10,}")
    print(f"  with account_id:       {r['has_account']:>10,}")
    print(f"  with primary_contact:  {r['has_contact']:>10,}")
    print()

    # Q7: For orphans with an account_id, do the contacts on that account
    # link back to a crm_enhancement row by phone or email hash?
    section("Q7 -- Sample 5 orphan opps to inspect their account/contact wiring")
    cur.execute(
        """
        SELECT so.salesforce_id, so.stage_name, so.account_id, so.account_name,
               so.primary_contact_id, so.primary_contact_name, so.created_date
          FROM organization_salesforce_opportunities so
         WHERE so.organization_id = %(org)s
           AND so.is_deleted = false
           AND NOT EXISTS (
             SELECT 1 FROM organization_salesforce_leads sl
              WHERE sl.organization_id = so.organization_id
                AND sl.is_deleted = false
                AND sl.converted_opportunity_id = so.salesforce_id
           )
         ORDER BY so.created_date DESC NULLS LAST
         LIMIT 5
        """,
        {"org": org_id},
    )
    rows = cur.fetchall()
    for row in rows:
        print(f"  opp_id={row['salesforce_id']}  stage={row['stage_name']}")
        print(f"     account_id={row['account_id']}  account_name={row['account_name']}")
        print(f"     primary_contact_id={row['primary_contact_id']}  "
              f"name={row['primary_contact_name']}  created={row['created_date']}")
    print()

    # Q8: Are there contacts in organization_salesforce_contacts that link to
    # the orphan opps' accounts -- and do those contacts have hashes that join
    # to crm_enhancement?
    section("Q8 -- Orphan opp accounts -> contacts -> crm_enhancement by phone/email hash")
    cur.execute(
        """
        WITH orphan_opps AS (
          SELECT salesforce_id, account_id
            FROM organization_salesforce_opportunities so
           WHERE so.organization_id = %(org)s
             AND so.is_deleted = false
             AND so.account_id IS NOT NULL AND so.account_id <> ''
             AND NOT EXISTS (
               SELECT 1 FROM organization_salesforce_leads sl
                WHERE sl.organization_id = so.organization_id
                  AND sl.is_deleted = false
                  AND sl.converted_opportunity_id = so.salesforce_id
             )
        ),
        orphan_contacts AS (
          SELECT DISTINCT c.phone_hash, c.email_hash, oo.salesforce_id AS opp_id
            FROM orphan_opps oo
            JOIN organization_salesforce_contacts c
              ON c.organization_id = %(org)s
             AND c.account_id = oo.account_id
             AND c.is_deleted = false
        )
        SELECT
          (SELECT COUNT(DISTINCT opp_id) FROM orphan_contacts)                AS orphan_opps_with_contacts,
          (SELECT COUNT(DISTINCT oc.opp_id)
             FROM orphan_contacts oc
             JOIN crm_enhancement ce
               ON ce.organization_id = %(org)s
              AND (
                (ce.contact_phone_hash IS NOT NULL AND ce.contact_phone_hash = oc.phone_hash)
                OR (ce.contact_email_hash IS NOT NULL AND ce.contact_email_hash = oc.email_hash)
              ))                                                              AS reachable_via_hash
        """,
        {"org": org_id},
    )
    r = cur.fetchone()
    print(f"  orphan opps with contacts on their account: {r['orphan_opps_with_contacts']:>10,}")
    print(f"  of those, reachable via phone/email hash:   {r['reachable_via_hash']:>10,}")
    print()

    print("Done.")
    cur.close()
    conn.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
