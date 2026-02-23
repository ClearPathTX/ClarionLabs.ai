"""Check Google Ads accounts and data_sync_jobs for the internal org."""
from sqlalchemy import text
from app.db.session import SessionLocal

db = SessionLocal()
try:
    # Google Ads accounts
    rows = db.execute(text(
        "SELECT customer_id, customer_name, oauth_connection_id, is_active, "
        "sync_enabled, historical_sync_status "
        "FROM organization_google_ads_accounts "
        "WHERE organization_id = 'eef80486-bb5a-476e-8abf-0abe044d3356' "
        "ORDER BY customer_id"
    )).fetchall()
    print(f"=== Google Ads Accounts ({len(rows)}) ===")
    for r in rows:
        print(f"  {r[0]}  name={r[1]}  conn_id={r[2]}  active={r[3]}  sync={r[4]}  hist={r[5]}")

    # Data sync jobs for google_ads
    jobs = db.execute(text(
        "SELECT id, platform, job_type, account_id, status, created_at, started_at, completed_at "
        "FROM data_sync_jobs "
        "WHERE organization_id = 'eef80486-bb5a-476e-8abf-0abe044d3356' "
        "AND platform = 'google_ads' "
        "ORDER BY created_at DESC"
    )).fetchall()
    print(f"\n=== Google Ads Sync Jobs ({len(jobs)}) ===")
    for j in jobs:
        print(f"  id={j[0]}  platform={j[1]}  type={j[2]}  acct={j[3]}  status={j[4]}  created={j[5]}  started={j[6]}  done={j[7]}")

    # Also check all sync jobs (any platform)
    all_jobs = db.execute(text(
        "SELECT platform, job_type, status, count(*) "
        "FROM data_sync_jobs "
        "WHERE organization_id = 'eef80486-bb5a-476e-8abf-0abe044d3356' "
        "GROUP BY platform, job_type, status ORDER BY platform, status"
    )).fetchall()
    print(f"\n=== All Sync Jobs Summary ===")
    for j in all_jobs:
        print(f"  {j[0]}  {j[1]}  {j[2]}  count={j[3]}")
finally:
    db.close()
