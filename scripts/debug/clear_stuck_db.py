#!/usr/bin/env python3
"""Clear stuck database processes blocking the power_dialer_leads table."""

import os
from sqlalchemy import create_engine, text

app_db_server = os.getenv("APP_DB_SERVER", "localhost")
app_db_user = os.getenv("APP_DB_USER", "postgres")
app_db_password = os.getenv("APP_DB_PASSWORD", "")
app_db_name = os.getenv("APP_DB_NAME", "clearpath_app_db")
app_db_port = os.getenv("APP_DB_PORT", "5432")

db_url = f"postgresql://{app_db_user}:{app_db_password}@{app_db_server}:{app_db_port}/{app_db_name}"
engine = create_engine(db_url)

with engine.connect() as conn:
    # Find all blocking PIDs
    result = conn.execute(text("""
        SELECT DISTINCT blocking_locks.pid
        FROM pg_catalog.pg_locks blocked_locks
        JOIN pg_catalog.pg_locks blocking_locks
            ON blocking_locks.locktype = blocked_locks.locktype
            AND blocking_locks.relation IS NOT DISTINCT FROM blocked_locks.relation
            AND blocking_locks.pid != blocked_locks.pid
        JOIN pg_catalog.pg_stat_activity blocking_activity ON blocking_activity.pid = blocking_locks.pid
        WHERE NOT blocked_locks.granted
        AND blocking_activity.state = 'idle in transaction'
    """))

    blocking_pids = [row[0] for row in result.fetchall()]

    if blocking_pids:
        print(f"Found {len(blocking_pids)} blocking processes: {blocking_pids}")
        for pid in blocking_pids:
            print(f"Terminating PID {pid}...")
            conn.execute(text(f"SELECT pg_terminate_backend({pid})"))
        conn.commit()
        print("Done!")
    else:
        print("No blocking idle-in-transaction processes found")

    # Also terminate any old idle-in-transaction connections
    result2 = conn.execute(text("""
        SELECT pid FROM pg_stat_activity
        WHERE state = 'idle in transaction'
        AND now() - query_start > interval '5 minutes'
    """))

    old_pids = [row[0] for row in result2.fetchall()]
    if old_pids:
        print(f"\nTerminating {len(old_pids)} old idle-in-transaction processes: {old_pids}")
        for pid in old_pids:
            conn.execute(text(f"SELECT pg_terminate_backend({pid})"))
        conn.commit()
        print("Done!")
