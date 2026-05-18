"""
Celery tasks for Meta Leads Access health monitoring.

Meta lead-ad webhooks require a manual "Business Settings → Integrations →
Leads Access → Assign CRM" step in Meta Business Manager. Without it, our
`subscribed_apps` webhook subscription succeeds silently but no leads
actually deliver. There is no Meta API to programmatically perform that
assignment — it's strictly a human step by the org's Business admin.

This module probes each subscribed Meta Page every 6h and detects:

  - **revoked**: Meta returned an explicit error code that maps to "no lead
    access" — typically (code=100, error_subcode=33) on GET /{form_id}/leads.
  - **stale**: Probe was healthy (200 OK), but the Page previously received
    leads (last_lead_received_at != NULL) and hasn't seen one in > 14 days.
    Heuristic — catches silent revocations Meta doesn't surface as errors.
  - **healthy**: 200 OK from the probe and no stale signal.

When a Page transitions away from healthy, we emit a Notification for org
admins so the existing notifications pipeline picks it up.

Tasks:
- probe_meta_leads_access:        Beat task, every 6h.
- probe_org_meta_leads_access:    On-demand probe for a single org (banner
                                  "Re-check Leads Access" button dispatches it).
"""

from datetime import datetime, timedelta, timezone
from typing import Optional

import httpx
from loguru import logger
from sqlalchemy.orm import Session

from app.db.session import SessionLocal
from app.models.sqlalchemy_models import (
    Notification,
    Organization,
    OrganizationMember,
    OrganizationMetaPage,
)
from app.workers.celery_app import celery_app


_META_GRAPH_API_VERSION = "v21.0"
_META_GRAPH_API_BASE = f"https://graph.facebook.com/{_META_GRAPH_API_VERSION}"

# Heuristic threshold: a Page that's been healthy on the probe but hasn't
# received an actual lead in this many days is marked `stale`.
_STALE_DAYS = 14

# Hint substrings that, combined with Meta error code 200, indicate
# lead-access trouble (rather than rate-limit / unrelated permission noise).
_LEAD_ACCESS_HINTS = (
    "lead access",
    "missing permissions",
    "ads_management",
    "manage_pages",
    "revoked",
)

# Truncate stored error JSON to keep DB payload bounded.
_ERROR_TEXT_MAX = 1024


def is_lead_access_error(err: dict) -> bool:
    """Match Meta Graph API error JSON for the "Lead Access revoked /
    not assigned" failure shape.

    Canonical: GraphMethodException code=100 subcode=33 ("object does not
    exist, cannot be loaded due to missing permissions, or does not support
    this operation"). Stable across 4+ years of Meta API.

    Variant: OAuthException code=200 with a lead-access-related message
    substring. Narrow the noisy code=200 bucket via the hint substrings.

    Not a match: code=190 (token revoked) — handled by the OAuth refresh
    path, not the Leads Access banner.
    """
    code = err.get("code")
    sub = err.get("error_subcode")
    msg = (err.get("message") or "").lower()
    if code == 100 and sub == 33:
        return True
    if code == 200 and any(h in msg for h in _LEAD_ACCESS_HINTS):
        return True
    return False


def _fetch_first_form_id(page_id: str, access_token: str) -> Optional[str]:
    """Return the first leadgen form id for a Page, or None if it has no
    forms (or the call fails for an unrelated reason)."""
    url = f"{_META_GRAPH_API_BASE}/{page_id}/leadgen_forms"
    params = {"access_token": access_token, "limit": 1, "fields": "id"}
    try:
        with httpx.Client(timeout=30.0) as client:
            resp = client.get(url, params=params)
            if resp.status_code != 200:
                logger.warning(
                    f"[meta-leads-health] leadgen_forms probe for page {page_id} "
                    f"returned {resp.status_code}: {resp.text[:200]}"
                )
                return None
            data = resp.json().get("data") or []
            if not data:
                return None
            return data[0].get("id")
    except Exception as exc:  # noqa: BLE001
        logger.warning(f"[meta-leads-health] leadgen_forms probe failed for page {page_id}: {exc}")
        return None


def _probe_form_leads(form_id: str, access_token: str) -> tuple[bool, Optional[dict]]:
    """Hit GET /{form_id}/leads?limit=1.

    Returns (lead_access_ok, error_dict). `lead_access_ok` is False ONLY
    when the response matches `is_lead_access_error`. Auth/token errors
    (code=190) and other non-lead-access failures leave lead_access_ok=True
    (no signal) so we don't false-positive.
    """
    url = f"{_META_GRAPH_API_BASE}/{form_id}/leads"
    params = {"access_token": access_token, "limit": 1, "fields": "id"}
    try:
        with httpx.Client(timeout=30.0) as client:
            resp = client.get(url, params=params)
        if resp.status_code == 200:
            return True, None
        try:
            body = resp.json()
        except Exception:  # noqa: BLE001
            body = {}
        err = body.get("error") if isinstance(body, dict) else None
        if not isinstance(err, dict):
            return True, None
        if is_lead_access_error(err):
            return False, err
        # Other Meta error — log and treat as no-signal (existing token-refresh
        # / monitoring paths handle code=190 etc).
        logger.info(
            f"[meta-leads-health] form {form_id} probe got non-lead-access "
            f"error code={err.get('code')} sub={err.get('error_subcode')} "
            f"msg={(err.get('message') or '')[:120]}"
        )
        return True, None
    except Exception as exc:  # noqa: BLE001
        logger.warning(f"[meta-leads-health] /leads probe failed for form {form_id}: {exc}")
        return True, None


def _check_stale(page: OrganizationMetaPage) -> bool:
    """Return True when the Page has had at least one lead in its history
    but none in the last _STALE_DAYS — signals a silent revocation Meta
    doesn't return an error code for."""
    if page.last_lead_received_at is None:
        return False
    cutoff = datetime.utcnow() - timedelta(days=_STALE_DAYS)
    return page.last_lead_received_at < cutoff


def _emit_notification_for_transition(
    db: Session,
    page: OrganizationMetaPage,
    new_status: str,
    error: Optional[dict],
) -> None:
    """Notify org admins when a Page transitions away from healthy. We notify
    once per admin per org per day to avoid spam — the connection_health
    module uses the same anti-spam pattern."""
    member_user_ids = (
        db.query(OrganizationMember.user_id)
        .filter(
            OrganizationMember.organization_id == page.organization_id,
            OrganizationMember.status == "active",
            OrganizationMember.role.in_(["owner", "admin"]),
        )
        .all()
    )
    if not member_user_ids:
        return

    cutoff = datetime.utcnow() - timedelta(hours=24)
    for (user_id,) in member_user_ids:
        recent = (
            db.query(Notification.id)
            .filter(
                Notification.user_id == user_id,
                Notification.notification_type == "meta_leads_access",
                Notification.created_at >= cutoff,
            )
            .first()
        )
        if recent:
            continue
        if new_status == "revoked":
            title = "Meta Leads Access needs reassignment"
            body = (
                f"Leads aren't reaching ClarionLabs for the '{page.page_name or page.page_id}' "
                f"Meta Page. Open Meta Business Manager → Business Settings → Integrations → "
                f"Leads Access and assign ClarionLabs as a CRM."
            )
        else:  # stale
            title = "Meta Page hasn't delivered leads recently"
            body = (
                f"The '{page.page_name or page.page_id}' Meta Page hasn't sent a lead in "
                f"over {_STALE_DAYS} days. Check Leads Access assignment in Meta "
                f"Business Manager if you expect activity."
            )
        db.add(
            Notification(
                organization_id=page.organization_id,
                user_id=user_id,
                title=title,
                message=body,
                notification_type="meta_leads_access",
                severity="warning",
                extra_data={
                    "page_id": page.page_id,
                    "page_name": page.page_name,
                    "status": new_status,
                    "error_code": (error or {}).get("code"),
                    "error_subcode": (error or {}).get("error_subcode"),
                },
            )
        )


def _probe_one_page(db: Session, page: OrganizationMetaPage) -> str:
    """Run the probe for a single Page and persist the result. Returns the
    new status (`healthy`, `revoked`, `stale`)."""
    token = page.get_page_access_token()
    if not token:
        # No token to probe with — treat as unchecked, don't notify.
        page.lead_access_status = "unchecked"
        page.lead_access_last_checked_at = datetime.now(timezone.utc)
        page.lead_access_last_error = "No page access token stored"
        return "unchecked"

    prior_status = page.lead_access_status
    new_status = "healthy"
    error_dict: Optional[dict] = None

    form_id = _fetch_first_form_id(page.page_id, token)
    if form_id is None:
        # No forms yet (or transient API hiccup) — leave as healthy; we
        # can't determine without a form to query against.
        pass
    else:
        ok, error_dict = _probe_form_leads(form_id, token)
        if not ok:
            new_status = "revoked"

    if new_status == "healthy" and _check_stale(page):
        new_status = "stale"

    page.lead_access_status = new_status
    page.lead_access_last_checked_at = datetime.now(timezone.utc)
    if new_status == "revoked" and error_dict is not None:
        import json as _json
        try:
            page.lead_access_last_error = _json.dumps(error_dict)[:_ERROR_TEXT_MAX]
        except (TypeError, ValueError):
            page.lead_access_last_error = str(error_dict)[:_ERROR_TEXT_MAX]
    elif new_status == "healthy":
        page.lead_access_last_error = None
    # On `stale` we leave any prior error text intact (it may explain history).

    if new_status != "healthy" and prior_status in (None, "", "healthy", "unchecked"):
        _emit_notification_for_transition(db, page, new_status, error_dict)

    return new_status


def _probe_pages_for_orgs(db: Session, org_ids: Optional[list[str]] = None) -> dict:
    """Iterate subscribed Pages and probe each. If `org_ids` is None, probe
    every org with active subscription. Returns a summary dict."""
    q = db.query(OrganizationMetaPage).filter(
        OrganizationMetaPage.is_active.is_(True),
        OrganizationMetaPage.is_subscribed.is_(True),
    )
    if org_ids:
        q = q.filter(OrganizationMetaPage.organization_id.in_(org_ids))

    pages = q.all()
    counts = {"healthy": 0, "revoked": 0, "stale": 0, "unchecked": 0, "pages_checked": 0}
    for page in pages:
        try:
            new_status = _probe_one_page(db, page)
        except Exception as exc:  # noqa: BLE001
            logger.error(
                f"[meta-leads-health] probe error org={page.organization_id} "
                f"page={page.page_id}: {exc}"
            )
            continue
        counts[new_status] = counts.get(new_status, 0) + 1
        counts["pages_checked"] += 1

    db.commit()
    return counts


@celery_app.task(name="app.workers.meta_leads_health_tasks.probe_meta_leads_access")
def probe_meta_leads_access() -> dict:
    """Beat task — every 6h. Probe all subscribed Meta Pages."""
    db = SessionLocal()
    try:
        result = _probe_pages_for_orgs(db, org_ids=None)
        logger.info(f"[meta-leads-health] probe summary: {result}")
        return result
    except Exception as exc:  # noqa: BLE001
        db.rollback()
        logger.error(f"[meta-leads-health] probe_meta_leads_access failed: {exc}")
        raise
    finally:
        db.close()


@celery_app.task(name="app.workers.meta_leads_health_tasks.probe_org_meta_leads_access")
def probe_org_meta_leads_access(org_id: str) -> dict:
    """On-demand probe for a single org — dispatched by the banner's
    "Re-check Leads Access" button."""
    db = SessionLocal()
    try:
        result = _probe_pages_for_orgs(db, org_ids=[org_id])
        logger.info(f"[meta-leads-health] org={org_id} probe summary: {result}")
        return result
    except Exception as exc:  # noqa: BLE001
        db.rollback()
        logger.error(f"[meta-leads-health] probe_org_meta_leads_access org={org_id} failed: {exc}")
        raise
    finally:
        db.close()
