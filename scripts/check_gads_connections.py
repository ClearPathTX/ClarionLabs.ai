"""Check Google Ads connections and accounts in production DB."""
import json
from sqlalchemy import text
from app.db.session import SessionLocal

db = SessionLocal()
try:
    # Check recent Google Ads connections
    conns = db.execute(
        text(
            "SELECT id, organization_id, service, label, is_connected, connected_at, "
            "error_message "
            "FROM organization_oauth_connections "
            "WHERE service = 'google_ads' ORDER BY connected_at DESC NULLS LAST LIMIT 5"
        )
    ).fetchall()
    print("=== Google Ads Connections ===")
    for c in conns:
        print(json.dumps({
            "id": c[0], "org_id": c[1], "service": c[2],
            "label": str(c[3]), "connected": c[4],
            "connected_at": str(c[5]), "error": str(c[6]),
        }, indent=2))

    # Check Google Ads accounts
    accts = db.execute(
        text(
            "SELECT id, organization_id, customer_id, customer_name, "
            "oauth_connection_id, is_active "
            "FROM organization_google_ads_accounts ORDER BY id DESC LIMIT 10"
        )
    ).fetchall()
    print("\n=== Google Ads Accounts ===")
    for a in accts:
        print(json.dumps({
            "id": a[0], "org_id": a[1], "customer_id": a[2],
            "name": str(a[3]), "oauth_conn_id": str(a[4]), "active": a[5],
        }, indent=2))
finally:
    db.close()
