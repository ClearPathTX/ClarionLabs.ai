"""Facility-aware notifications (Epic 12 Phase 4.7).

When a new campaign appears in a *shared* ad account — one that already
has at least one row in `facility_campaign_overrides` — the campaign
needs a routing decision (which facility owns it?). Without that
decision, the campaign silently defaults to the account's facility,
which is wrong for shared accounts.

This module emits a `crm_unmapped_campaign` notification to org admins
when the Meta webhook (or future Google/CTM syncs) lands a lead from
such a campaign. The notification carries a deep_link into
Settings → Facilities pre-targeted at the new campaign so admins can
map it with one click.

Dedup: at most one notification per (org_id, campaign_id) per 24 hours.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Optional

from loguru import logger
from sqlalchemy.orm import Session

from app.models.sqlalchemy_models import (
    FacilityCampaignOverride,
    Notification,
)
from app.services.crm_notification_service import notify_managers


_UNMAPPED_CAMPAIGN_EVENT = "unmapped_campaign"  # becomes crm_unmapped_campaign
_DEDUP_WINDOW = timedelta(hours=24)


def _is_shared_account(
    db: Session, *, organization_id: str, platform: str, account_id: str
) -> bool:
    """An account is "shared" if it carries at least one campaign-level
    override row. Accounts with zero overrides are single-facility — no
    notification needed.
    """
    return db.query(FacilityCampaignOverride.id).filter(
        FacilityCampaignOverride.organization_id == organization_id,
        FacilityCampaignOverride.platform == platform,
        FacilityCampaignOverride.account_id == account_id,
        FacilityCampaignOverride.is_active == True,  # noqa: E712
    ).limit(1).first() is not None


def _campaign_already_mapped(
    db: Session,
    *,
    organization_id: str,
    platform: str,
    account_id: str,
    campaign_id: str,
) -> bool:
    """True iff this campaign already has an active override row."""
    return db.query(FacilityCampaignOverride.id).filter(
        FacilityCampaignOverride.organization_id == organization_id,
        FacilityCampaignOverride.platform == platform,
        FacilityCampaignOverride.account_id == account_id,
        FacilityCampaignOverride.campaign_id == campaign_id,
        FacilityCampaignOverride.is_active == True,  # noqa: E712
    ).limit(1).first() is not None


def _recent_notification_exists(
    db: Session,
    *,
    organization_id: str,
    campaign_id: str,
) -> bool:
    """Dedup guard. Look for a notification of type `crm_unmapped_campaign`
    for this (org, campaign) inside the last 24h. Matches the campaign_id
    on the JSONB extra_data column.

    Uses a JSONB-friendly query that works on Postgres (production +
    local prod-clone). On non-Postgres test backends the JSONB attr
    access returns NULL — so the LIKE on cast(text) is the portable
    fallback; matches anything containing the campaign id.
    """
    cutoff = datetime.utcnow() - _DEDUP_WINDOW
    base = (
        db.query(Notification.id)
        .filter(
            Notification.organization_id == organization_id,
            Notification.notification_type == f"crm_{_UNMAPPED_CAMPAIGN_EVENT}",
            Notification.created_at >= cutoff,
        )
    )
    try:
        from sqlalchemy import cast
        from sqlalchemy.types import Text

        existing = (
            base.filter(
                cast(Notification.extra_data, Text).like(f'%"{campaign_id}"%')
            )
            .limit(1)
            .first()
        )
    except Exception:
        # Fall back to a coarse org+type+window dedup. Worse than ideal
        # (might suppress an unrelated unmapped notification within 24h)
        # but never duplicates within window. Tests don't hit this path.
        existing = base.limit(1).first()
    return existing is not None


def notify_unmapped_campaign(
    db: Session,
    *,
    organization_id: str,
    platform: str,
    account_id: Optional[str],
    campaign_id: Optional[str],
    campaign_name: Optional[str] = None,
) -> bool:
    """Fire an `unmapped_campaign` notification if all of:
      1. account_id + campaign_id are known,
      2. the account is shared (has ≥1 override row),
      3. this specific campaign has NO override row,
      4. no notification for the same campaign was sent in the last 24h.

    Returns True iff a notification was emitted (useful for tests + logging).
    Safe to call from any ingest path — fails silently on errors so the
    ingest never fails.
    """
    if not account_id or not campaign_id:
        return False

    try:
        if _campaign_already_mapped(
            db,
            organization_id=organization_id,
            platform=platform,
            account_id=account_id,
            campaign_id=campaign_id,
        ):
            return False

        if not _is_shared_account(
            db,
            organization_id=organization_id,
            platform=platform,
            account_id=account_id,
        ):
            return False

        if _recent_notification_exists(
            db, organization_id=organization_id, campaign_id=campaign_id
        ):
            return False

        title = f"New unmapped {platform.title()} campaign in shared account"
        message = (
            f"Campaign \"{campaign_name or campaign_id}\" (id={campaign_id}) "
            f"started receiving leads in shared {platform} account {account_id}. "
            f"Map it to a facility so leads route correctly."
        )
        deep_link = (
            f"/settings/facilities?open_override="
            f"{platform}:{account_id}:{campaign_id}"
        )
        extra_data = {
            "platform": platform,
            "account_id": account_id,
            "campaign_id": campaign_id,
            "campaign_name": campaign_name,
            "deep_link": deep_link,
        }

        notify_managers(
            db,
            org_id=organization_id,
            event_type=_UNMAPPED_CAMPAIGN_EVENT,
            title=title,
            message=message,
            extra_data=extra_data,
            facility_id=None,  # cross-facility notification: org admins see it everywhere
        )
        logger.info(
            f"[FACILITY-NOTIFY] unmapped_campaign fired for org={organization_id} "
            f"{platform}:{account_id}:{campaign_id}"
        )
        return True
    except Exception as e:
        logger.warning(
            f"[FACILITY-NOTIFY] notify_unmapped_campaign failed for "
            f"{platform}:{account_id}:{campaign_id} in org {organization_id}: {e}"
        )
        return False
