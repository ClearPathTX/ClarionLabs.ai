"""
Automated Insight Digest — Weekly AI-generated performance summaries.

Queries active organizations, fetches 7-day cross-platform data,
generates a concise digest via Claude, stores as Notification, and emails.
"""

import json
import os
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta, timezone
from loguru import logger
from sqlalchemy import text

from app.workers.celery_app import celery_app
from app.db.session import get_unscoped_session, get_org_scoped_session
from app.core.config import settings


# ---------------------------------------------------------------------------
# Per-execution counters (Fix #3 of Epic 11 ops hardening ticket).
#
# Task emits email directly without always writing a Notification row, so
# we can't tell "no eligible orgs" from "all attempts failed" by querying
# the DB after the fact. Persist a Redis hash per execution with the
# bucket counts; 30-day TTL so audits can verify execution.
# ---------------------------------------------------------------------------

_DIGEST_METRIC_TTL_SECONDS = 60 * 60 * 24 * 30  # 30 days

# Bucket constants — keep stable across runs so dashboard queries don't
# break when we add new skip reasons.
DIGEST_BUCKET_EVALUATED = "evaluated"
DIGEST_BUCKET_ELIGIBLE = "eligible"
DIGEST_BUCKET_ATTEMPTED = "attempted"
DIGEST_BUCKET_SUCCEEDED = "succeeded"
DIGEST_BUCKET_FAILED = "failed"
# Skip subtypes (sum == evaluated - eligible)
DIGEST_BUCKET_SKIP_OPTED_OUT = "skip_opted_out"
DIGEST_BUCKET_SKIP_SUBSCRIPTION = "skip_subscription_inactive"
DIGEST_BUCKET_SKIP_DEDUP = "skip_already_sent_this_week"
DIGEST_BUCKET_SKIP_NO_ACCOUNTS = "skip_no_active_accounts"
DIGEST_BUCKET_SKIP_NO_DATA = "skip_no_data_last_7d"
DIGEST_BUCKET_SKIP_EMPTY_CLAUDE = "skip_empty_claude_response"


def _get_redis_metrics_client():
    """Lazy redis client for digest execution metrics. Returns None on
    any failure — metrics are diagnostic, never block the task."""
    try:
        import redis
        url = os.getenv("REDIS_URL", "redis://localhost:6379/0")
        return redis.from_url(url, decode_responses=True)
    except Exception as e:
        logger.warning(f"Digest metrics: redis unavailable ({e}); counters not persisted")
        return None


def _emit_digest_counters(counters: dict, execution_id: str) -> None:
    """Persist execution counters to a Redis hash keyed by execution_id.

    Key shape: digest_run:<iso_week>:<execution_id>
    Why iso_week: lets a single SCAN against digest_run:2026-W20:* list
    every run for a given week. Useful when auditing 'did the digest run
    last Monday' months after the fact.
    """
    rc = _get_redis_metrics_client()
    if rc is None:
        return
    try:
        iso_year, iso_week, _ = datetime.now(timezone.utc).isocalendar()
        key = f"digest_run:{iso_year}-W{iso_week:02d}:{execution_id}"
        # Coerce values to strings so hset accepts them on all redis-py.
        rc.hset(key, mapping={k: str(v) for k, v in counters.items()})
        rc.expire(key, _DIGEST_METRIC_TTL_SECONDS)
    except Exception as e:
        logger.warning(f"Digest metrics: failed to write counters ({e})")


def _emit_digest_sentinel(execution_id: str) -> None:
    """R9: floor counter incremented BEFORE any real work begins.

    Distinguishes 'task didn't run' from 'ran but Redis was down at emit
    time' from 'ran but crashed mid-flight'. If even this fails, we log
    a CRITICAL so the silence is loud.

    Key shape: digest_run_sentinel:<iso_week> (INCR + EXPIRE).
    """
    rc = _get_redis_metrics_client()
    if rc is None:
        logger.critical(
            "Digest sentinel: Redis client unavailable at startup — "
            f"execution_id={execution_id} will produce NO metrics. "
            "If the digest succeeds, only logs will record it."
        )
        return
    try:
        iso_year, iso_week, _ = datetime.now(timezone.utc).isocalendar()
        key = f"digest_run_sentinel:{iso_year}-W{iso_week:02d}"
        rc.incr(key)
        rc.expire(key, _DIGEST_METRIC_TTL_SECONDS)
        # Also pin the execution_id under the sentinel hash so we can correlate
        # to the (possibly missing) per-execution counter row above.
        rc.sadd(f"{key}:execution_ids", execution_id)
        rc.expire(f"{key}:execution_ids", _DIGEST_METRIC_TTL_SECONDS)
    except Exception as e:
        logger.critical(
            f"Digest sentinel: failed to increment floor counter "
            f"execution_id={execution_id}: {e}. Run is opaque."
        )

# Max parallel Claude calls during weekly digest. 5 is a safe default —
# Anthropic's rate limits on Sonnet 4.5 easily handle this, and at 30s per
# digest we drain 10 orgs in ~60s instead of 300s serially.
_DIGEST_PARALLELISM = int(os.getenv("DIGEST_PARALLELISM", "5"))


DIGEST_PROMPT = """You are generating a weekly performance digest for a behavioral health marketing team.
Based on the data provided, create a concise digest (300 words max) with:

## 3 Wins This Week
- Highlight the top 3 positive metrics or improvements, with exact numbers.

## 3 Concerns
- Flag the top 3 areas that need attention, with exact numbers.

## 1 Top Recommendation
- Give one specific, actionable recommendation for next week.

Rules:
- Use exact numbers from the data. Never estimate.
- Keep bullet points short (1-2 sentences each).
- Focus on week-over-week changes when data is available.
- If a metric is missing, skip it — don't mention data you don't have.
"""


@celery_app.task(
    name="app.workers.insight_digest_tasks.generate_weekly_digests",
    bind=True,
    max_retries=2,
    soft_time_limit=600,
    time_limit=660,
)
def generate_weekly_digests(self):
    """
    Generate weekly insight digests for all active organizations.

    Fetches 7-day data from both Google Ads and Meta Ads,
    calls Claude for a structured digest, stores as Notification,
    and sends email to org admins/owners.
    """
    # R9: increment the sentinel floor counter BEFORE any other work, so a
    # crash mid-flight still leaves a Redis trace that the task started.
    # execution_id is derived from Celery task id; falls back to a UTC stamp
    # if running outside Celery (e.g. manual invocation, tests).
    sentinel_execution_id = (getattr(self, "request", None) and self.request.id) or \
                             datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S")
    _emit_digest_sentinel(sentinel_execution_id)

    db = get_unscoped_session()
    try:
        logger.info("Starting weekly insight digest generation")

        # 1. Get all active organizations with connected ad accounts
        orgs = db.execute(text("""
            SELECT DISTINCT o.id, o.name
            FROM organizations o
            WHERE o.status = 'active'
              AND (
                  EXISTS (SELECT 1 FROM organization_google_ads_accounts g
                          WHERE g.organization_id = o.id AND g.is_active = true)
                  OR EXISTS (SELECT 1 FROM organization_meta_ads_accounts m
                             WHERE m.organization_id = o.id AND m.is_active = true)
              )
        """)).fetchall()

        if not orgs:
            logger.info("No active organizations with ad accounts found")
            return {"status": "no_orgs", "count": 0}

        logger.info(f"Found {len(orgs)} active organizations for digest generation")

        end_date = datetime.now(timezone.utc)
        start_date = end_date - timedelta(days=7)

        # Counters per Item 3 of the ops-hardening ticket. evaluated ≥
        # eligible ≥ attempted ≥ succeeded. failed + skip_* fill the gap.
        counters = {
            DIGEST_BUCKET_EVALUATED: len(orgs),
            DIGEST_BUCKET_ELIGIBLE: 0,
            DIGEST_BUCKET_ATTEMPTED: 0,
            DIGEST_BUCKET_SUCCEEDED: 0,
            DIGEST_BUCKET_FAILED: 0,
            DIGEST_BUCKET_SKIP_OPTED_OUT: 0,
            DIGEST_BUCKET_SKIP_SUBSCRIPTION: 0,
            DIGEST_BUCKET_SKIP_DEDUP: 0,
            DIGEST_BUCKET_SKIP_NO_ACCOUNTS: 0,
            DIGEST_BUCKET_SKIP_NO_DATA: 0,
            DIGEST_BUCKET_SKIP_EMPTY_CLAUDE: 0,
        }

        # Parallelize across orgs. Each worker uses its own DB session +
        # Anthropic client, so there's no shared mutable state. ThreadPool
        # is safe for I/O-bound work (Anthropic HTTP + DB queries).
        with ThreadPoolExecutor(max_workers=_DIGEST_PARALLELISM, thread_name_prefix="digest") as pool:
            futures = {
                pool.submit(
                    _generate_digest_for_org,
                    org_id=org_id,
                    org_name=org_name,
                    start_date=start_date,
                    end_date=end_date,
                ): (org_id, org_name)
                for org_id, org_name in orgs
            }
            # Buckets that imply "we got past the eligibility filters."
            _ELIGIBLE_BUCKETS = {
                DIGEST_BUCKET_SUCCEEDED,
                DIGEST_BUCKET_SKIP_NO_DATA,
                DIGEST_BUCKET_SKIP_EMPTY_CLAUDE,
            }
            # Buckets that imply "we actually called Claude (or tried to)."
            _ATTEMPTED_BUCKETS = {
                DIGEST_BUCKET_SUCCEEDED,
                DIGEST_BUCKET_SKIP_EMPTY_CLAUDE,
            }

            for future in as_completed(futures):
                org_id, org_name = futures[future]
                try:
                    bucket = future.result()
                    counters[bucket] = counters.get(bucket, 0) + 1
                    if bucket in _ELIGIBLE_BUCKETS:
                        counters[DIGEST_BUCKET_ELIGIBLE] += 1
                    if bucket in _ATTEMPTED_BUCKETS:
                        counters[DIGEST_BUCKET_ATTEMPTED] += 1
                except Exception as e:
                    logger.error(f"Failed to generate digest for org {org_name} ({org_id}): {e}")
                    counters[DIGEST_BUCKET_FAILED] += 1
                    # Failure inside the worker means we got past the
                    # eligibility filters (skips return cleanly, not raise).
                    counters[DIGEST_BUCKET_ELIGIBLE] += 1
                    counters[DIGEST_BUCKET_ATTEMPTED] += 1

        execution_id = self.request.id or datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S")
        _emit_digest_counters(counters, execution_id)

        logger.info(
            f"Weekly digest complete (execution_id={execution_id}): "
            f"evaluated={counters[DIGEST_BUCKET_EVALUATED]} "
            f"eligible={counters[DIGEST_BUCKET_ELIGIBLE]} "
            f"attempted={counters[DIGEST_BUCKET_ATTEMPTED]} "
            f"succeeded={counters[DIGEST_BUCKET_SUCCEEDED]} "
            f"failed={counters[DIGEST_BUCKET_FAILED]}"
        )
        return counters

    except Exception as e:
        logger.error(f"Weekly digest generation failed: {e}")
        raise self.retry(exc=e, countdown=300)
    finally:
        db.close()


def _generate_digest_for_org(
    org_id: str,
    org_name: str,
    start_date: datetime,
    end_date: datetime,
) -> str:
    """Generate and store a digest for a single organization.

    Returns one of the DIGEST_BUCKET_* constants so the parent task can
    aggregate per-execution counters. Raises only on unexpected errors;
    expected skip conditions return the appropriate bucket instead.
    """
    db = get_org_scoped_session(org_id)
    try:
        # Check opt-out: skip if org has disabled email digests
        org_row = db.execute(text("""
            SELECT settings, subscription_status FROM organizations WHERE id = :org_id
        """), {"org_id": org_id}).fetchone()

        if org_row:
            org_settings = json.loads(org_row[0]) if isinstance(org_row[0], str) else (org_row[0] or {})
            if not org_settings.get("notifications", {}).get("email_digest", True):
                logger.info(f"Skipping {org_name}: digest disabled in settings")
                return DIGEST_BUCKET_SKIP_OPTED_OUT
            if org_row[1] in ("trial_expired", "cancelled"):
                logger.info(f"Skipping {org_name}: subscription status is {org_row[1]}")
                return DIGEST_BUCKET_SKIP_SUBSCRIPTION

        # Dedup: skip if a digest was already generated this ISO week for this org
        week_start = datetime.now(timezone.utc) - timedelta(days=datetime.now(timezone.utc).weekday())
        week_start = week_start.replace(hour=0, minute=0, second=0, microsecond=0)
        already_sent = db.execute(text("""
            SELECT 1 FROM notifications
            WHERE organization_id = :org_id
              AND notification_type = 'weekly_digest'
              AND created_at >= :week_start
            LIMIT 1
        """), {"org_id": org_id, "week_start": week_start}).fetchone()
        if already_sent:
            logger.info(f"Skipping {org_name}: weekly digest already generated this week")
            return DIGEST_BUCKET_SKIP_DEDUP

        logger.info(f"Generating digest for {org_name} ({org_id})")

        # Get connected account IDs
        google_accounts = db.execute(text("""
            SELECT customer_id FROM organization_google_ads_accounts
            WHERE organization_id = :org_id AND is_active = true
        """), {"org_id": org_id}).fetchall()

        meta_accounts = db.execute(text("""
            SELECT account_id FROM organization_meta_ads_accounts
            WHERE organization_id = :org_id AND is_active = true
        """), {"org_id": org_id}).fetchall()

        google_ids = [r[0] for r in google_accounts] if google_accounts else []
        meta_ids = [r[0] for r in meta_accounts] if meta_accounts else []

        if not google_ids and not meta_ids:
            logger.info(f"Skipping {org_name}: no active ad accounts")
            return DIGEST_BUCKET_SKIP_NO_ACCOUNTS

        # Fetch cross-platform summary data
        digest_data = _fetch_digest_data(db, google_ids, meta_ids, start_date, end_date)

        if not digest_data:
            logger.info(f"Skipping {org_name}: no data for last 7 days")
            return DIGEST_BUCKET_SKIP_NO_DATA

        # Generate digest via Claude
        digest_text = _call_claude_for_digest(digest_data, org_name)

        if not digest_text:
            logger.warning(f"Claude returned empty digest for {org_name}")
            return DIGEST_BUCKET_SKIP_EMPTY_CLAUDE

        # Store as Notification for org admins/owners
        _store_digest_notifications(db, org_id, org_name, digest_text, digest_data)

        # Email org admins
        _email_digest_to_admins(db, org_id, org_name, digest_text, digest_data)

        db.commit()
        logger.info(f"Digest generated and stored for {org_name}")
        return DIGEST_BUCKET_SUCCEEDED

    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def _fetch_digest_data(
    db, google_ids, meta_ids, start_date, end_date
) -> dict:
    """Fetch summary data for the digest including WoW comparison and top campaigns."""
    data = {}
    prior_start = start_date - timedelta(days=7)
    prior_end = start_date

    # Google Ads — current period
    if google_ids:
        google_row = db.execute(text("""
            SELECT
                SUM(cost_micros) / 1000000.0 AS total_spend,
                SUM(clicks) AS total_clicks,
                SUM(impressions) AS total_impressions,
                SUM(conversions) AS total_conversions,
                SUM(conversion_value) AS total_conversion_value,
                CASE WHEN SUM(cost_micros) > 0
                     THEN SUM(conversion_value) / (SUM(cost_micros) / 1000000.0)
                     ELSE 0 END AS roas
            FROM campaign_performance
            WHERE date >= :start_date AND date <= :end_date
              AND customer_id = ANY(:google_ids)
        """), {"start_date": start_date, "end_date": end_date, "google_ids": google_ids}).fetchone()

        if google_row and google_row[0]:
            data["google"] = {
                "spend": round(float(google_row[0] or 0), 2),
                "clicks": int(google_row[1] or 0),
                "impressions": int(google_row[2] or 0),
                "conversions": round(float(google_row[3] or 0), 1),
                "conversion_value": round(float(google_row[4] or 0), 2),
                "roas": round(float(google_row[5] or 0), 2),
            }

        # Google Ads — prior period for WoW comparison
        google_prior = db.execute(text("""
            SELECT
                SUM(cost_micros) / 1000000.0,
                SUM(clicks),
                SUM(conversions),
                SUM(conversion_value)
            FROM campaign_performance
            WHERE date >= :prior_start AND date < :prior_end
              AND customer_id = ANY(:google_ids)
        """), {"prior_start": prior_start, "prior_end": prior_end, "google_ids": google_ids}).fetchone()

        if google_prior and google_prior[0]:
            data["google_prior"] = {
                "spend": round(float(google_prior[0] or 0), 2),
                "clicks": int(google_prior[1] or 0),
                "conversions": round(float(google_prior[2] or 0), 1),
                "conversion_value": round(float(google_prior[3] or 0), 2),
            }

        # Google Ads — top 3 campaigns by conversions
        top_campaigns = db.execute(text("""
            SELECT
                campaign_name,
                SUM(conversions) AS total_conv,
                SUM(cost_micros) / 1000000.0 AS total_spend,
                SUM(clicks) AS total_clicks
            FROM campaign_performance
            WHERE date >= :start_date AND date <= :end_date
              AND customer_id = ANY(:google_ids)
              AND campaign_name IS NOT NULL
            GROUP BY campaign_name
            ORDER BY SUM(conversions) DESC NULLS LAST
            LIMIT 3
        """), {"start_date": start_date, "end_date": end_date, "google_ids": google_ids}).fetchall()

        if top_campaigns:
            data["top_campaigns"] = [
                {
                    "name": row[0],
                    "conversions": round(float(row[1] or 0), 1),
                    "spend": round(float(row[2] or 0), 2),
                    "clicks": int(row[3] or 0),
                }
                for row in top_campaigns
            ]

    # Meta Ads — current period
    if meta_ids:
        meta_row = db.execute(text("""
            SELECT
                SUM(spend) AS total_spend,
                SUM(clicks) AS total_clicks,
                SUM(impressions) AS total_impressions
            FROM meta_ads_insights_daily
            WHERE date >= :start_date AND date <= :end_date
              AND account_id = ANY(:meta_ids)
        """), {"start_date": start_date, "end_date": end_date, "meta_ids": meta_ids}).fetchone()

        if meta_row and meta_row[0]:
            data["meta"] = {
                "spend": round(float(meta_row[0] or 0), 2),
                "clicks": int(meta_row[1] or 0),
                "impressions": int(meta_row[2] or 0),
            }

        # Meta Ads — prior period
        meta_prior = db.execute(text("""
            SELECT SUM(spend), SUM(clicks)
            FROM meta_ads_insights_daily
            WHERE date >= :prior_start AND date < :prior_end
              AND account_id = ANY(:meta_ids)
        """), {"prior_start": prior_start, "prior_end": prior_end, "meta_ids": meta_ids}).fetchone()

        if meta_prior and meta_prior[0]:
            data["meta_prior"] = {
                "spend": round(float(meta_prior[0] or 0), 2),
                "clicks": int(meta_prior[1] or 0),
            }

    # CRM leads summary
    crm_row = db.execute(text("""
        SELECT
            COUNT(*) AS total_leads,
            COUNT(CASE WHEN vob_verified = true THEN 1 END) AS vob_count,
            COUNT(CASE WHEN admitted = true THEN 1 END) AS admit_count
        FROM crm_enhancement
        WHERE lead_created_at >= :start_date AND lead_created_at <= :end_date
          AND organization_id = :org_id
    """), {"start_date": start_date, "end_date": end_date, "org_id": org_id}).fetchone()

    if crm_row and crm_row[0]:
        data["crm"] = {
            "total_leads": int(crm_row[0] or 0),
            "vob_verified": int(crm_row[1] or 0),
            "admitted": int(crm_row[2] or 0),
        }

    # Meta leads
    meta_leads_row = db.execute(text("""
        SELECT
            COUNT(*) AS total_leads,
            COUNT(CASE WHEN vob_verified = true THEN 1 END) AS vob_count,
            COUNT(CASE WHEN admitted = true THEN 1 END) AS admit_count
        FROM power_dialer_leads
        WHERE created_time >= :start_date AND created_time <= :end_date
          AND organization_id = :org_id
    """), {"start_date": start_date, "end_date": end_date, "org_id": org_id}).fetchone()

    if meta_leads_row and meta_leads_row[0]:
        data["meta_leads"] = {
            "total_leads": int(meta_leads_row[0] or 0),
            "vob_verified": int(meta_leads_row[1] or 0),
            "admitted": int(meta_leads_row[2] or 0),
        }

    return data


def _call_claude_for_digest(digest_data: dict, org_name: str) -> str:
    """Call Claude to generate the digest text."""
    try:
        import anthropic
        from app.core.config import settings

        client = anthropic.Anthropic(api_key=settings.ANTHROPIC_API_KEY)

        # Format data as structured text
        data_text = f"Organization: {org_name}\nPeriod: Last 7 days\n\n"

        if "google" in digest_data:
            g = digest_data["google"]
            data_text += "GOOGLE ADS (This Week):\n"
            data_text += f"  Spend: ${g['spend']:,.2f}\n"
            data_text += f"  Clicks: {g['clicks']:,}\n"
            data_text += f"  Impressions: {g['impressions']:,}\n"
            data_text += f"  Conversions: {g['conversions']:.1f}\n"
            data_text += f"  Conversion Value: ${g.get('conversion_value', 0):,.2f}\n"
            data_text += f"  ROAS: {g.get('roas', 0):.2f}x\n\n"

        if "google_prior" in digest_data:
            gp = digest_data["google_prior"]
            data_text += "GOOGLE ADS (Prior Week):\n"
            data_text += f"  Spend: ${gp['spend']:,.2f}\n"
            data_text += f"  Clicks: {gp['clicks']:,}\n"
            data_text += f"  Conversions: {gp['conversions']:.1f}\n\n"

        if "top_campaigns" in digest_data:
            data_text += "TOP CAMPAIGNS (by conversions):\n"
            for i, tc in enumerate(digest_data["top_campaigns"], 1):
                data_text += f"  {i}. {tc['name']}: {tc['conversions']:.1f} conv, ${tc['spend']:,.2f} spend\n"
            data_text += "\n"

        if "meta" in digest_data:
            m = digest_data["meta"]
            data_text += "META ADS (This Week):\n"
            data_text += f"  Spend: ${m['spend']:,.2f}\n"
            data_text += f"  Clicks: {m['clicks']:,}\n"
            data_text += f"  Impressions: {m['impressions']:,}\n\n"

        if "meta_prior" in digest_data:
            mp = digest_data["meta_prior"]
            data_text += "META ADS (Prior Week):\n"
            data_text += f"  Spend: ${mp['spend']:,.2f}\n"
            data_text += f"  Clicks: {mp['clicks']:,}\n\n"

        if "crm" in digest_data:
            c = digest_data["crm"]
            data_text += "GOOGLE ADS LEADS (CRM):\n"
            data_text += f"  Total Leads: {c['total_leads']}\n"
            data_text += f"  VOB Verified: {c['vob_verified']}\n"
            data_text += f"  Admitted: {c['admitted']}\n\n"

        if "meta_leads" in digest_data:
            ml = digest_data["meta_leads"]
            data_text += "META ADS LEADS:\n"
            data_text += f"  Total Leads: {ml['total_leads']}\n"
            data_text += f"  VOB Verified: {ml['vob_verified']}\n"
            data_text += f"  Admitted: {ml['admitted']}\n\n"

        response = client.messages.create(
            model=settings.ANTHROPIC_MODEL,
            max_tokens=800,
            system=DIGEST_PROMPT,
            messages=[{"role": "user", "content": data_text}],
        )

        return response.content[0].text if response.content else ""

    except Exception as e:
        logger.error(f"Claude digest generation failed: {e}")
        return ""


def _store_digest_notifications(db, org_id, org_name, digest_text, digest_data):
    """Store the digest as a Notification for org admins/owners."""
    # Get admin/owner user IDs for this org
    admin_rows = db.execute(text("""
        SELECT om.user_id
        FROM organization_members om
        WHERE om.organization_id = :org_id
          AND om.role IN ('owner', 'admin')
    """), {"org_id": org_id}).fetchall()

    if not admin_rows:
        logger.info(f"No admins found for org {org_name}, skipping notification storage")
        return

    for (user_id,) in admin_rows:
        db.execute(text("""
            INSERT INTO notifications (organization_id, user_id, title, message,
                                       notification_type, severity, extra_data, created_at)
            VALUES (:org_id, :user_id, :title, :message,
                    'weekly_digest', 'info', :extra_data, :created_at)
        """), {
            "org_id": org_id,
            "user_id": user_id,
            "title": f"Weekly Performance Digest — {org_name}",
            "message": digest_text,
            "extra_data": json.dumps(digest_data),
            "created_at": datetime.now(timezone.utc),
        })

    logger.info(f"Stored digest notifications for {len(admin_rows)} admins in {org_name}")


def _email_digest_to_admins(db, org_id, org_name, digest_text, digest_data):
    """Email the digest to org admins."""
    try:
        from app.services.email_service import EmailService
        from app.models.sqlalchemy_models import User, OrganizationMember

        email_service = EmailService()

        # Get admin users via ORM so EncryptedString auto-decrypts
        admin_member_ids = db.query(OrganizationMember.user_id).filter(
            OrganizationMember.organization_id == org_id,
            OrganizationMember.role.in_(['owner', 'admin']),
        )
        admin_users = db.query(User).filter(
            User.id.in_(admin_member_ids),
            User.email.isnot(None),
        ).all()

        if not admin_users:
            return

        admin_rows = [(u.email, u.full_name) for u in admin_users]

        # Build summary_data for the email template
        total_spend = 0
        total_clicks = 0
        total_conversions = 0
        total_conversion_value = 0
        total_leads = 0
        total_admits = 0
        prior_spend = 0
        prior_clicks = 0
        prior_conversions = 0

        if "google" in digest_data:
            total_spend += digest_data["google"].get("spend", 0)
            total_clicks += digest_data["google"].get("clicks", 0)
            total_conversions += digest_data["google"].get("conversions", 0)
            total_conversion_value += digest_data["google"].get("conversion_value", 0)
        if "meta" in digest_data:
            total_spend += digest_data["meta"].get("spend", 0)
            total_clicks += digest_data["meta"].get("clicks", 0)
        if "google_prior" in digest_data:
            prior_spend += digest_data["google_prior"].get("spend", 0)
            prior_clicks += digest_data["google_prior"].get("clicks", 0)
            prior_conversions += digest_data["google_prior"].get("conversions", 0)
        if "meta_prior" in digest_data:
            prior_spend += digest_data["meta_prior"].get("spend", 0)
            prior_clicks += digest_data["meta_prior"].get("clicks", 0)
        if "crm" in digest_data:
            total_leads += digest_data["crm"].get("total_leads", 0)
            total_admits += digest_data["crm"].get("admitted", 0)
        if "meta_leads" in digest_data:
            total_leads += digest_data["meta_leads"].get("total_leads", 0)
            total_admits += digest_data["meta_leads"].get("admitted", 0)

        avg_roas = round(total_conversion_value / total_spend, 2) if total_spend > 0 else 0

        def _wow_pct(current, prior):
            if prior > 0:
                return round(((current - prior) / prior) * 100, 1)
            return None

        summary_for_email = {
            "total_spend": total_spend,
            "total_clicks": total_clicks,
            "total_conversions": total_conversions,
            "avg_roas": avg_roas,
            "total_leads": total_leads,
            "total_admits": total_admits,
            "digest_text": digest_text,
            "top_campaigns": digest_data.get("top_campaigns", []),
            "wow_spend": _wow_pct(total_spend, prior_spend),
            "wow_clicks": _wow_pct(total_clicks, prior_clicks),
            "wow_conversions": _wow_pct(total_conversions, prior_conversions),
        }

        for email, name in admin_rows:
            try:
                email_service.send_weekly_digest_email(
                    to_email=email,
                    user_name=name or "Team",
                    summary_data=summary_for_email,
                )
                from app.core.pii_masking import mask_email
                logger.info(f"Digest email sent to {mask_email(email)} for {org_name}")
            except Exception as e:
                from app.core.pii_masking import mask_email
                logger.warning(f"Failed to send digest email to {mask_email(email)}: {e}")

    except Exception as e:
        logger.warning(f"Email digest delivery failed for {org_name}: {e}")
