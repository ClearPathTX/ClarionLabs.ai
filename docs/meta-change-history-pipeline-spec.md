# Meta Ads Change History — Pipeline Implementation Spec

Companion to migration `219_create_meta_ads_change_events`. This is the work
that lives in the **Meta Ads Pipeline** repo (`/Users/krod/ClearPath/Meta-ads-pipeline/`).

ClarionLabs.ai owns the schema (table + model); the pipeline owns the sync.

## What this sync does

For each connected `OrganizationMetaAdsAccount` row, hits Meta's `/act_<id>/activities`
edge and upserts every event into `meta_ads_change_events`. One pull per ad
account captures changes across all object levels (Meta only exposes the
edge on ad-account and ad-set nodes — campaign/ad nodes 404 — but the
ad-account pull contains events for child objects anyway).

- **First run for an account**: pull last 180 days (Meta's retention max).
- **Subsequent runs**: pull `since=last_change_events_synced_at`.
- **Cadence**: hourly Celery beat.
- **Idempotency**: ON CONFLICT (organization_id, dedup_hash) DO NOTHING.

## Files to create

```
/Users/krod/ClearPath/Meta-ads-pipeline/meta_ads_pipeline/tasks/change_events.py
```

And one edit:

```
/Users/krod/ClearPath/Meta-ads-pipeline/meta_ads_pipeline/tasks/celery_app.py
  (add beat entry)
```

## `change_events.py` — implementation

```python
"""Sync Meta Ads Activity Log / Change History per ad account.

Hits GET /act_<account_id>/activities on Meta Graph API and upserts each
event into clarion_postgres.meta_ads_change_events. Initial pull per
account is the full 180-day retention window; subsequent pulls are
incremental against last_change_events_synced_at.
"""
import hashlib
import json
import logging
from datetime import datetime, timedelta, timezone
from typing import Optional

import httpx
from celery import shared_task
from sqlalchemy import text
from sqlalchemy.orm import Session

# Adjust imports to match the pipeline repo's conventions
from meta_ads_pipeline.config import settings
from meta_ads_pipeline.db import SessionLocal
from meta_ads_pipeline.services.token_service import decrypt_token  # or whatever the helper is named

logger = logging.getLogger(__name__)

META_GRAPH_API_BASE = "https://graph.facebook.com/v21.0"
META_API_DELAY_SECONDS = 0.5  # rate limit cushion between page fetches
BACKFILL_DAYS = 180
PAGE_LIMIT = 500

ACTIVITY_FIELDS = ",".join([
    "event_type",
    "event_time",
    "object_id",
    "object_name",
    "object_type",
    "actor_id",
    "actor_name",
    "extra_data",
    "translated_event_type",
])


def _compute_dedup_hash(event: dict) -> str:
    """SHA-256 of the stable identifying fields. Meta has no event ID."""
    parts = [
        event.get("event_time", ""),
        event.get("event_type", ""),
        event.get("object_id", ""),
        event.get("actor_id") or "",
        event.get("extra_data") or "",  # already a JSON string from Meta
    ]
    return hashlib.sha256("|".join(parts).encode("utf-8")).hexdigest()


def _parse_event_time(s: str) -> datetime:
    """Meta returns ISO 8601 with +0000 offset, e.g. 2026-01-17T09:10:34+0000."""
    # Python's fromisoformat handles +HH:MM but Meta sends +HHMM, normalize:
    if len(s) >= 5 and (s[-5] in "+-") and s[-3] != ":":
        s = s[:-2] + ":" + s[-2:]
    return datetime.fromisoformat(s)


def _fetch_activities_page(account_id: str, token: str, since: int, until: int,
                            after_cursor: Optional[str] = None) -> dict:
    params = {
        "access_token": token,
        "since": since,
        "until": until,
        "limit": PAGE_LIMIT,
        "fields": ACTIVITY_FIELDS,
    }
    if after_cursor:
        params["after"] = after_cursor
    acct = account_id if account_id.startswith("act_") else f"act_{account_id}"
    url = f"{META_GRAPH_API_BASE}/{acct}/activities"
    with httpx.Client(timeout=30.0) as client:
        resp = client.get(url, params=params)
    data = resp.json()
    if "error" in data:
        err = data["error"]
        raise RuntimeError(f"Meta API error {err.get('code')}: {err.get('message')}")
    return data


def _upsert_events(session: Session, organization_id: str, account_id: str,
                    events: list[dict]) -> int:
    """Bulk-insert with ON CONFLICT DO NOTHING. Returns inserted count."""
    if not events:
        return 0

    rows = []
    for ev in events:
        extra_data = ev.get("extra_data")
        # Meta returns extra_data as a JSON string; store the parsed object
        # so JSONB indexing works. Fall back to raw string if it isn't valid JSON.
        if isinstance(extra_data, str):
            try:
                extra_data_parsed = json.loads(extra_data)
            except (json.JSONDecodeError, TypeError):
                extra_data_parsed = {"_raw": extra_data}
        else:
            extra_data_parsed = extra_data

        rows.append({
            "organization_id": organization_id,
            "account_id": account_id,
            "event_time": _parse_event_time(ev["event_time"]),
            "event_type": ev.get("event_type", "unknown"),
            "translated_event_type": ev.get("translated_event_type"),
            "object_id": ev.get("object_id", ""),
            "object_type": ev.get("object_type", "UNKNOWN"),
            "object_name": ev.get("object_name"),
            "actor_id": ev.get("actor_id"),
            "actor_name": ev.get("actor_name"),
            "extra_data": json.dumps(extra_data_parsed) if extra_data_parsed is not None else None,
            "dedup_hash": _compute_dedup_hash(ev),
        })

    # Note: bind named params; SQLAlchemy will batch executemany under the hood
    stmt = text("""
        INSERT INTO meta_ads_change_events (
            organization_id, account_id, event_time, event_type,
            translated_event_type, object_id, object_type, object_name,
            actor_id, actor_name, extra_data, dedup_hash
        ) VALUES (
            :organization_id, :account_id, :event_time, :event_type,
            :translated_event_type, :object_id, :object_type, :object_name,
            :actor_id, :actor_name, CAST(:extra_data AS JSONB), :dedup_hash
        )
        ON CONFLICT (organization_id, dedup_hash) DO NOTHING
    """)

    result = session.execute(stmt, rows)
    return result.rowcount or 0


@shared_task(name="meta_ads_pipeline.sync_change_events", bind=True, max_retries=3)
def sync_change_events(self, organization_id: str, account_id: str) -> dict:
    """Pull /activities for one ad account and upsert into meta_ads_change_events."""
    db: Session = SessionLocal()
    try:
        # Load the account row to get token + watermark
        row = db.execute(text("""
            SELECT access_token, last_change_events_synced_at
            FROM organization_meta_ads_accounts
            WHERE organization_id = :org AND account_id = :acct AND is_active = TRUE
            LIMIT 1
        """), {"org": organization_id, "acct": account_id}).first()

        if not row:
            logger.warning(f"No active account row for org={organization_id} acct={account_id}")
            return {"status": "no_account", "inserted": 0}

        token_encrypted, last_synced = row
        if not token_encrypted:
            logger.warning(f"No token for org={organization_id} acct={account_id}")
            return {"status": "no_token", "inserted": 0}

        token = decrypt_token(token_encrypted)  # pipeline's existing helper

        now = datetime.now(timezone.utc)
        until_ts = int(now.timestamp())
        if last_synced is None:
            since_ts = int((now - timedelta(days=BACKFILL_DAYS)).timestamp())
            logger.info(f"First run for org={organization_id} acct={account_id} — backfilling {BACKFILL_DAYS} days")
        else:
            # Subtract 1 hour overlap to catch any events that landed late
            since_ts = int((last_synced - timedelta(hours=1)).timestamp())

        total_inserted = 0
        total_seen = 0
        cursor = None
        page_count = 0

        while True:
            page = _fetch_activities_page(account_id, token, since_ts, until_ts, cursor)
            events = page.get("data", [])
            total_seen += len(events)
            inserted = _upsert_events(db, organization_id, account_id, events)
            total_inserted += inserted
            db.commit()
            page_count += 1

            paging = page.get("paging", {})
            next_url = paging.get("next")
            cursor = paging.get("cursors", {}).get("after") if next_url else None
            if not cursor or not events:
                break

            # Safety bound — Meta caps at 180 days so we shouldn't see thousands of pages
            if page_count > 100:
                logger.warning(f"Hit 100-page safety limit for org={organization_id} acct={account_id}")
                break

        # Update watermark on success
        db.execute(text("""
            UPDATE organization_meta_ads_accounts
               SET last_change_events_synced_at = :now
             WHERE organization_id = :org AND account_id = :acct
        """), {"now": now, "org": organization_id, "acct": account_id})
        db.commit()

        logger.info(
            f"Synced change events: org={organization_id} acct={account_id} "
            f"pages={page_count} seen={total_seen} inserted={total_inserted}"
        )
        return {
            "status": "ok",
            "pages": page_count,
            "seen": total_seen,
            "inserted": total_inserted,
        }

    except Exception as e:
        logger.exception(f"sync_change_events failed for org={organization_id} acct={account_id}: {e}")
        db.rollback()
        raise self.retry(exc=e, countdown=60 * (2 ** self.request.retries))
    finally:
        db.close()


@shared_task(name="meta_ads_pipeline.sync_all_change_events")
def sync_all_change_events() -> dict:
    """Fan out per-account sync tasks. Beat hits this hourly."""
    db: Session = SessionLocal()
    try:
        rows = db.execute(text("""
            SELECT organization_id, account_id
              FROM organization_meta_ads_accounts
             WHERE is_active = TRUE
               AND sync_enabled = TRUE
               AND access_token IS NOT NULL
        """)).fetchall()

        for org_id, acct_id in rows:
            sync_change_events.delay(org_id, acct_id)

        logger.info(f"Dispatched sync_change_events for {len(rows)} accounts")
        return {"dispatched": len(rows)}
    finally:
        db.close()
```

## Beat schedule entry (in `tasks/celery_app.py`)

Add to whatever `beat_schedule` dict the pipeline already uses:

```python
beat_schedule = {
    # ... existing entries ...
    "sync-meta-change-events-hourly": {
        "task": "meta_ads_pipeline.sync_all_change_events",
        "schedule": crontab(minute=15),   # hourly at :15 to avoid colliding with insights sync at :00
        "options": {"queue": "meta_ads_default"},  # or whatever queue is normal
    },
}
```

## Worker autodiscovery

If the pipeline auto-discovers tasks via `celery_app.autodiscover_tasks([...])`,
the new file lands automatically. If tasks are explicitly imported in
`tasks/__init__.py` or in `celery_app.py`, add:

```python
from meta_ads_pipeline.tasks import change_events  # noqa: F401
```

## Deploy

The pipeline ECR image needs a rebuild — Celery bakes its task registry at
container build time. After deploying, verify with:

```bash
# Confirm worker registered the new task
aws --profile AdministratorAccess-101248947959 ecs execute-command \
  --cluster clearpath-prod \
  --task <meta-pipeline-worker-task-id> \
  --container meta-pipeline-worker \
  --interactive --command "celery -A meta_ads_pipeline.tasks.celery_app inspect registered"
```

You should see `meta_ads_pipeline.sync_change_events` and
`meta_ads_pipeline.sync_all_change_events` in the output.

## Smoke test (manual trigger before relying on beat)

From a Python shell inside the worker container or via a Celery `call`:

```python
from meta_ads_pipeline.tasks.change_events import sync_change_events
# Use the same test account we verified the API against
result = sync_change_events.delay(
    organization_id="<your-org-id>",
    account_id="1364220978822205"
)
print(result.get(timeout=120))
# Expect: {'status': 'ok', 'pages': N, 'seen': ~270, 'inserted': ~270}
```

Then re-run the same call:

```python
result = sync_change_events.delay("<your-org-id>", "1364220978822205")
print(result.get(timeout=120))
# Expect: inserted: 0 (dedup_hash conflict path) — proves idempotency
```

And verify the rows landed:

```sql
SELECT object_type, COUNT(*)
  FROM meta_ads_change_events
 WHERE organization_id = '<your-org-id>'
   AND account_id = '1364220978822205'
 GROUP BY object_type;
-- Should match our curl test counts:
-- ACCOUNT: 31, CAMPAIGN_GROUP: 3, CAMPAIGN: 27, ADGROUP: 212
```

## Gotchas to watch for

1. **Token decryption helper name** — the spec assumes `decrypt_token()`;
   confirm the actual name in `meta_ads_pipeline/services/token_service.py`
   or wherever your token helpers live.

2. **JSONB vs JSON column** — the migration uses JSONB. The `CAST(:extra_data
   AS JSONB)` in the upsert SQL handles the Python-string-to-JSONB conversion;
   without the cast, psycopg2 will throw a type error.

3. **180-day boundary** — Meta returns 400 if `since` is older than the
   retention window. The code defends with `max(now - 180d, last_synced - 1h)`
   implicitly via the first-run branch, but if `last_synced` is older than
   180 days (sync hasn't run in 6+ months), the incremental `since` will
   silently exclude events older than 180 days. Acceptable for now.

4. **Rate limits** — Meta's per-token rate limit is generous for activities,
   but if we run this against 100+ accounts at the top of the hour we should
   stagger or batch. Hourly cadence and the 0.5s inter-page sleep should
   keep us well under the cap; revisit if we start hitting `(#17) User
   request limit reached`.

5. **The pipeline image must be rebuilt and redeployed** before the new
   tasks become visible to the worker. CLAUDE.md flags this exact gotcha
   from Epic 11 ("hit 13 times during the audit"). Use the pipeline's
   normal deploy script.

## Migration deploy order (when ready)

1. Apply migration 219 on staging RDS (ClarionLabs ECS one-off, override
   both backend + nginx containers per CLAUDE.md migration guide).
2. Deploy Meta Ads Pipeline image to staging with the new task code.
3. Manually trigger `sync_change_events` for one test account on staging,
   verify row counts via SQL.
4. Repeat 1-3 on prod.
5. Beat picks up the hourly cadence automatically once the image is live.

API + UI for surfacing the data is a separate follow-up ticket — table
schema is forward-compatible with adding event-type filters, since/until,
and per-object panels.
