"""
CTM Webhook Settings — Per-org CRUD for webhook config, tracking numbers, routing rules.

All endpoints require SaaS admin auth + RLS-scoped get_db().
Mounted at /saas/ctm/... in main.py.
"""

import secrets
import uuid
import hmac
import hashlib
import base64
import time
import json
from datetime import datetime
from typing import Optional, List

from fastapi import APIRouter, Depends, HTTPException, Body
from loguru import logger
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.saas_security import get_current_saas_user
from app.core.encryption import encrypt_token, decrypt_token
from app.db.session import get_db, activate_rls
from app.models.sqlalchemy_models import (
    CTMWebhookConfig,
    CTMTrackingNumberMapping,
    CTMLeadRoutingRule,
    OrganizationMember,
    User,
)

router = APIRouter(prefix="/saas/ctm", tags=["SaaS - CTM Webhook Integration"])


def _get_user_org_id(user_id: int, db: Session) -> str:
    """Resolve the caller's org from OrganizationMember and activate RLS."""
    member = db.query(OrganizationMember).filter(
        OrganizationMember.user_id == user_id,
        OrganizationMember.status == "active",
    ).first()
    if not member:
        raise HTTPException(status_code=403, detail="No organization membership found")
    activate_rls(db, member.organization_id)
    return member.organization_id


# =============================================================================
# Pydantic Schemas
# =============================================================================

class WebhookConfigResponse(BaseModel):
    enabled: bool
    ctm_account_id: Optional[str] = None
    last_webhook_at: Optional[str] = None
    last_webhook_status: Optional[str] = None
    last_error_message: Optional[str] = None
    webhooks_received_today: int = 0
    webhook_url: str = ""
    created_at: Optional[str] = None


class EnableWebhookRequest(BaseModel):
    ctm_account_id: str = Field(..., min_length=1, description="CTM sub-account ID")


class EnableWebhookResponse(BaseModel):
    signing_secret: str  # Shown once, then masked
    webhook_url: str
    enabled: bool = True


class TrackingNumberIn(BaseModel):
    ctm_tracking_number_id: str
    phone_number: str
    source_label: str
    campaign_label: Optional[str] = None
    facility_id: Optional[str] = None
    is_active: bool = True


class TrackingNumberOut(BaseModel):
    id: str
    ctm_tracking_number_id: str
    phone_number: str
    source_label: str
    campaign_label: Optional[str] = None
    facility_id: Optional[str] = None
    is_active: bool


class RoutingRuleIn(BaseModel):
    name: str
    match_type: str  # tracking_number | source | facility | time_of_day | any
    match_value: Optional[str] = None
    assignment_type: str  # round_robin | specific_user | queue | unassigned
    assignment_target: Optional[str] = None
    is_active: bool = True


class RoutingRuleOut(BaseModel):
    id: str
    priority: int
    name: str
    match_type: str
    match_value: Optional[str] = None
    assignment_type: str
    assignment_target: Optional[str] = None
    is_active: bool


class RoutingTestRequest(BaseModel):
    tracking_number_id: Optional[str] = None
    source_label: Optional[str] = None
    facility_id: Optional[str] = None


class RoutingTestResponse(BaseModel):
    matched_rule: Optional[str] = None
    assigned_to: Optional[str] = None


WEBHOOK_URL = "https://api.clarionlabs.ai/crm/ctm-lead-sync/webhook"


# =============================================================================
# Webhook Config Endpoints
# =============================================================================

@router.get("/webhook-config")
async def get_webhook_config(
    current_user: User = Depends(get_current_saas_user),
    db: Session = Depends(get_db),
) -> WebhookConfigResponse:
    """Get CTM webhook config and health status for the current org."""
    org_id = _get_user_org_id(current_user.id, db)
    config = db.query(CTMWebhookConfig).filter(
        CTMWebhookConfig.organization_id == org_id,
    ).first()

    if not config:
        return WebhookConfigResponse(
            enabled=False,
            webhook_url=WEBHOOK_URL,
        )

    return WebhookConfigResponse(
        enabled=config.enabled,
        ctm_account_id=config.ctm_account_id,
        last_webhook_at=config.last_webhook_at.isoformat() if config.last_webhook_at else None,
        last_webhook_status=config.last_webhook_status,
        last_error_message=config.last_error_message,
        webhooks_received_today=config.webhooks_received_today,
        webhook_url=WEBHOOK_URL,
        created_at=config.created_at.isoformat() if config.created_at else None,
    )


@router.post("/webhook-config/enable")
async def enable_webhook(
    body: EnableWebhookRequest,
    current_user: User = Depends(get_current_saas_user),
    db: Session = Depends(get_db),
) -> EnableWebhookResponse:
    """
    Enable CTM webhook for this org. Generates a signing secret shown once.
    If config already exists, regenerates the secret.
    """
    org_id = _get_user_org_id(current_user.id, db)
    signing_secret = secrets.token_hex(32)

    config = db.query(CTMWebhookConfig).filter(
        CTMWebhookConfig.organization_id == org_id,
    ).first()

    if config:
        config.ctm_account_id = body.ctm_account_id
        config.signing_secret_encrypted = encrypt_token(signing_secret)
        config.enabled = True
        config.updated_at = datetime.utcnow()
    else:
        config = CTMWebhookConfig(
            id=str(uuid.uuid4()),
            organization_id=org_id,
            ctm_account_id=body.ctm_account_id,
            signing_secret_encrypted=encrypt_token(signing_secret),
            enabled=True,
        )
        db.add(config)

    db.commit()
    logger.info(f"[CTM-SETTINGS] Webhook enabled for org {org_id}")

    return EnableWebhookResponse(
        signing_secret=signing_secret,
        webhook_url=WEBHOOK_URL,
    )


@router.post("/webhook-config/regenerate-secret")
async def regenerate_secret(
    current_user: User = Depends(get_current_saas_user),
    db: Session = Depends(get_db),
) -> EnableWebhookResponse:
    """Rotate the signing secret. Invalidates the existing CTM webhook config until updated in CTM."""
    org_id = _get_user_org_id(current_user.id, db)
    config = db.query(CTMWebhookConfig).filter(
        CTMWebhookConfig.organization_id == org_id,
    ).first()

    if not config:
        raise HTTPException(status_code=404, detail="Webhook not configured. Enable it first.")

    new_secret = secrets.token_hex(32)
    config.signing_secret_encrypted = encrypt_token(new_secret)
    config.updated_at = datetime.utcnow()
    db.commit()

    logger.info(f"[CTM-SETTINGS] Secret regenerated for org {org_id}")

    return EnableWebhookResponse(
        signing_secret=new_secret,
        webhook_url=WEBHOOK_URL,
    )


@router.post("/webhook-config/test")
async def test_webhook(
    current_user: User = Depends(get_current_saas_user),
    db: Session = Depends(get_db),
):
    """
    Fire a synthetic signed CTM payload at our own webhook to verify round-trip.
    Returns the result of the internal call.
    """
    org_id = _get_user_org_id(current_user.id, db)
    config = db.query(CTMWebhookConfig).filter(
        CTMWebhookConfig.organization_id == org_id,
        CTMWebhookConfig.enabled == True,
    ).first()

    if not config:
        raise HTTPException(status_code=400, detail="Webhook not enabled.")

    signing_secret = decrypt_token(config.signing_secret_encrypted)

    # Build a synthetic CTM-like payload
    test_payload = {
        "id": f"test-{uuid.uuid4().hex[:8]}",
        "account_id": config.ctm_account_id,
        "caller_number": "+15555550100",
        "caller_name": "CTM Test Call",
        "call_status": "completed",
        "tracking_source": "Test Webhook",
        "duration": 0,
    }
    body_str = json.dumps(test_payload)
    ts = str(int(time.time()))
    sig = base64.b64encode(
        hmac.new(
            signing_secret.encode("utf-8"),
            (ts + body_str).encode("utf-8"),
            hashlib.sha1,
        ).digest()
    ).decode("utf-8")

    # Call our own webhook handler internally via httpx (avoids circular import)
    try:
        import httpx
        async with httpx.AsyncClient() as client:
            resp = await client.post(
                f"http://127.0.0.1:8000/crm/ctm-lead-sync/webhook",
                content=body_str,
                headers={
                    "Content-Type": "application/json",
                    "X-CTM-Signature": sig,
                    "X-CTM-Time": ts,
                },
                timeout=10.0,
            )
        return {"status": "ok", "response_code": resp.status_code, "body": resp.json()}
    except Exception as e:
        logger.error(f"[CTM-SETTINGS] Test webhook failed: {e}")
        return {"status": "error", "message": str(e)}


@router.delete("/webhook-config")
async def disable_webhook(
    current_user: User = Depends(get_current_saas_user),
    db: Session = Depends(get_db),
):
    """Disable webhook (keeps row for re-enable)."""
    org_id = _get_user_org_id(current_user.id, db)
    config = db.query(CTMWebhookConfig).filter(
        CTMWebhookConfig.organization_id == org_id,
    ).first()

    if not config:
        raise HTTPException(status_code=404, detail="Webhook not configured.")

    config.enabled = False
    config.updated_at = datetime.utcnow()
    db.commit()

    return {"status": "disabled"}


# =============================================================================
# Tracking Number Endpoints
# =============================================================================

@router.get("/tracking-numbers")
async def list_tracking_numbers(
    current_user: User = Depends(get_current_saas_user),
    db: Session = Depends(get_db),
) -> List[TrackingNumberOut]:
    """List all tracking number mappings for this org."""
    org_id = _get_user_org_id(current_user.id, db)
    rows = db.query(CTMTrackingNumberMapping).filter(
        CTMTrackingNumberMapping.organization_id == org_id,
    ).order_by(CTMTrackingNumberMapping.source_label).all()

    return [
        TrackingNumberOut(
            id=r.id,
            ctm_tracking_number_id=r.ctm_tracking_number_id,
            phone_number=r.phone_number,
            source_label=r.source_label,
            campaign_label=r.campaign_label,
            facility_id=r.facility_id,
            is_active=r.is_active,
        )
        for r in rows
    ]


@router.post("/tracking-numbers")
async def create_tracking_number(
    body: TrackingNumberIn,
    current_user: User = Depends(get_current_saas_user),
    db: Session = Depends(get_db),
) -> TrackingNumberOut:
    """Create or update a tracking number mapping."""
    org_id = _get_user_org_id(current_user.id, db)

    existing = db.query(CTMTrackingNumberMapping).filter(
        CTMTrackingNumberMapping.organization_id == org_id,
        CTMTrackingNumberMapping.ctm_tracking_number_id == body.ctm_tracking_number_id,
    ).first()

    if existing:
        existing.phone_number = body.phone_number
        existing.source_label = body.source_label
        existing.campaign_label = body.campaign_label
        existing.facility_id = body.facility_id
        existing.is_active = body.is_active
        existing.updated_at = datetime.utcnow()
        db.commit()
        row = existing
    else:
        row = CTMTrackingNumberMapping(
            id=str(uuid.uuid4()),
            organization_id=org_id,
            ctm_tracking_number_id=body.ctm_tracking_number_id,
            phone_number=body.phone_number,
            source_label=body.source_label,
            campaign_label=body.campaign_label,
            facility_id=body.facility_id,
            is_active=body.is_active,
        )
        db.add(row)
        db.commit()

    return TrackingNumberOut(
        id=row.id,
        ctm_tracking_number_id=row.ctm_tracking_number_id,
        phone_number=row.phone_number,
        source_label=row.source_label,
        campaign_label=row.campaign_label,
        facility_id=row.facility_id,
        is_active=row.is_active,
    )


@router.put("/tracking-numbers/{number_id}")
async def update_tracking_number(
    number_id: str,
    body: TrackingNumberIn,
    current_user: User = Depends(get_current_saas_user),
    db: Session = Depends(get_db),
) -> TrackingNumberOut:
    """Update a tracking number mapping."""
    org_id = _get_user_org_id(current_user.id, db)
    row = db.query(CTMTrackingNumberMapping).filter(
        CTMTrackingNumberMapping.id == number_id,
        CTMTrackingNumberMapping.organization_id == org_id,
    ).first()

    if not row:
        raise HTTPException(status_code=404, detail="Tracking number not found.")

    row.ctm_tracking_number_id = body.ctm_tracking_number_id
    row.phone_number = body.phone_number
    row.source_label = body.source_label
    row.campaign_label = body.campaign_label
    row.facility_id = body.facility_id
    row.is_active = body.is_active
    row.updated_at = datetime.utcnow()
    db.commit()

    return TrackingNumberOut(
        id=row.id,
        ctm_tracking_number_id=row.ctm_tracking_number_id,
        phone_number=row.phone_number,
        source_label=row.source_label,
        campaign_label=row.campaign_label,
        facility_id=row.facility_id,
        is_active=row.is_active,
    )


@router.delete("/tracking-numbers/{number_id}")
async def delete_tracking_number(
    number_id: str,
    current_user: User = Depends(get_current_saas_user),
    db: Session = Depends(get_db),
):
    """Delete a tracking number mapping."""
    org_id = _get_user_org_id(current_user.id, db)
    row = db.query(CTMTrackingNumberMapping).filter(
        CTMTrackingNumberMapping.id == number_id,
        CTMTrackingNumberMapping.organization_id == org_id,
    ).first()

    if not row:
        raise HTTPException(status_code=404, detail="Tracking number not found.")

    db.delete(row)
    db.commit()
    return {"status": "deleted"}


@router.post("/tracking-numbers/discover")
async def discover_tracking_numbers(
    current_user: User = Depends(get_current_saas_user),
    db: Session = Depends(get_db),
) -> List[dict]:
    """
    Fetch tracking numbers from CTM API using existing OAuth connection.
    Returns discovered numbers that can be labeled by the admin.
    """
    from app.models.sqlalchemy_models import OrganizationOAuthConnection

    org_id = _get_user_org_id(current_user.id, db)

    # Find CTM OAuth connection for this org
    conn = db.query(OrganizationOAuthConnection).filter(
        OrganizationOAuthConnection.organization_id == org_id,
        OrganizationOAuthConnection.service == "ctm",
        OrganizationOAuthConnection.is_active == True,
    ).first()

    if not conn:
        raise HTTPException(status_code=400, detail="CTM not connected. Connect via Integrations first.")

    api_key = decrypt_token(conn.access_token) if conn.access_token else None
    api_secret = decrypt_token(conn.refresh_token) if conn.refresh_token else None
    account_id = conn.account_id

    if not api_key or not account_id:
        raise HTTPException(status_code=400, detail="CTM credentials incomplete.")

    # Call CTM API to list tracking numbers
    try:
        import httpx
        auth_token = base64.b64encode(f"{api_key}:{api_secret}".encode()).decode()
        async with httpx.AsyncClient() as client:
            resp = await client.get(
                f"https://api.calltrackingmetrics.com/api/v1/accounts/{account_id}/numbers.json",
                headers={"Authorization": f"Basic {auth_token}"},
                timeout=15.0,
            )
        if resp.status_code != 200:
            raise HTTPException(status_code=502, detail=f"CTM API returned {resp.status_code}")

        data = resp.json()
        numbers = data.get("numbers", data) if isinstance(data, dict) else data

        # Get already-mapped IDs to mark them
        existing_ids = {
            r.ctm_tracking_number_id
            for r in db.query(CTMTrackingNumberMapping.ctm_tracking_number_id).filter(
                CTMTrackingNumberMapping.organization_id == org_id
            ).all()
        }

        result = []
        for n in (numbers if isinstance(numbers, list) else []):
            num_id = str(n.get("id", ""))
            result.append({
                "ctm_tracking_number_id": num_id,
                "phone_number": n.get("number", ""),
                "name": n.get("name", ""),
                "source": n.get("source", ""),
                "already_mapped": num_id in existing_ids,
            })

        return result

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"[CTM-SETTINGS] Discover numbers failed: {e}")
        raise HTTPException(status_code=502, detail=f"Failed to fetch numbers from CTM: {e}")


# =============================================================================
# Routing Rule Endpoints
# =============================================================================

@router.get("/routing-rules")
async def list_routing_rules(
    current_user: User = Depends(get_current_saas_user),
    db: Session = Depends(get_db),
) -> List[RoutingRuleOut]:
    """List routing rules for this org, ordered by priority."""
    org_id = _get_user_org_id(current_user.id, db)
    rules = db.query(CTMLeadRoutingRule).filter(
        CTMLeadRoutingRule.organization_id == org_id,
    ).order_by(CTMLeadRoutingRule.priority.asc()).all()

    return [
        RoutingRuleOut(
            id=r.id,
            priority=r.priority,
            name=r.name,
            match_type=r.match_type,
            match_value=r.match_value,
            assignment_type=r.assignment_type,
            assignment_target=r.assignment_target,
            is_active=r.is_active,
        )
        for r in rules
    ]


@router.post("/routing-rules")
async def create_routing_rule(
    body: RoutingRuleIn,
    current_user: User = Depends(get_current_saas_user),
    db: Session = Depends(get_db),
) -> RoutingRuleOut:
    """Add a new routing rule. Inserted at the next available priority."""
    org_id = _get_user_org_id(current_user.id, db)

    # Get max existing priority
    from sqlalchemy import func
    max_priority = db.query(func.max(CTMLeadRoutingRule.priority)).filter(
        CTMLeadRoutingRule.organization_id == org_id,
    ).scalar() or 0

    # Default catch-all sits at 999; new rules go before it
    priority = min(max_priority + 1, 998)

    rule = CTMLeadRoutingRule(
        id=str(uuid.uuid4()),
        organization_id=org_id,
        priority=priority,
        name=body.name,
        match_type=body.match_type,
        match_value=body.match_value,
        assignment_type=body.assignment_type,
        assignment_target=body.assignment_target,
        is_active=body.is_active,
    )
    db.add(rule)

    # Ensure default catch-all exists
    default = db.query(CTMLeadRoutingRule).filter(
        CTMLeadRoutingRule.organization_id == org_id,
        CTMLeadRoutingRule.match_type == "any",
        CTMLeadRoutingRule.priority == 999,
    ).first()

    if not default:
        db.add(CTMLeadRoutingRule(
            id=str(uuid.uuid4()),
            organization_id=org_id,
            priority=999,
            name="Default — Round Robin",
            match_type="any",
            assignment_type="round_robin",
            is_active=True,
        ))

    db.commit()

    return RoutingRuleOut(
        id=rule.id,
        priority=rule.priority,
        name=rule.name,
        match_type=rule.match_type,
        match_value=rule.match_value,
        assignment_type=rule.assignment_type,
        assignment_target=rule.assignment_target,
        is_active=rule.is_active,
    )


@router.put("/routing-rules/{rule_id}")
async def update_routing_rule(
    rule_id: str,
    body: RoutingRuleIn,
    current_user: User = Depends(get_current_saas_user),
    db: Session = Depends(get_db),
) -> RoutingRuleOut:
    """Update a routing rule."""
    org_id = _get_user_org_id(current_user.id, db)
    rule = db.query(CTMLeadRoutingRule).filter(
        CTMLeadRoutingRule.id == rule_id,
        CTMLeadRoutingRule.organization_id == org_id,
    ).first()

    if not rule:
        raise HTTPException(status_code=404, detail="Routing rule not found.")

    rule.name = body.name
    rule.match_type = body.match_type
    rule.match_value = body.match_value
    rule.assignment_type = body.assignment_type
    rule.assignment_target = body.assignment_target
    rule.is_active = body.is_active
    rule.updated_at = datetime.utcnow()
    db.commit()

    return RoutingRuleOut(
        id=rule.id,
        priority=rule.priority,
        name=rule.name,
        match_type=rule.match_type,
        match_value=rule.match_value,
        assignment_type=rule.assignment_type,
        assignment_target=rule.assignment_target,
        is_active=rule.is_active,
    )


@router.delete("/routing-rules/{rule_id}")
async def delete_routing_rule(
    rule_id: str,
    current_user: User = Depends(get_current_saas_user),
    db: Session = Depends(get_db),
):
    """Delete a routing rule. Cannot delete the default catch-all."""
    org_id = _get_user_org_id(current_user.id, db)
    rule = db.query(CTMLeadRoutingRule).filter(
        CTMLeadRoutingRule.id == rule_id,
        CTMLeadRoutingRule.organization_id == org_id,
    ).first()

    if not rule:
        raise HTTPException(status_code=404, detail="Routing rule not found.")

    if rule.match_type == "any" and rule.priority == 999:
        raise HTTPException(status_code=400, detail="Cannot delete the default catch-all rule. Edit it instead.")

    db.delete(rule)
    db.commit()
    return {"status": "deleted"}


@router.put("/routing-rules/reorder")
async def reorder_routing_rules(
    rule_ids: List[str] = Body(..., description="Ordered list of rule IDs (first = highest priority)"),
    current_user: User = Depends(get_current_saas_user),
    db: Session = Depends(get_db),
):
    """Reorder routing rules by providing the list of IDs in desired priority order."""
    org_id = _get_user_org_id(current_user.id, db)

    rules = db.query(CTMLeadRoutingRule).filter(
        CTMLeadRoutingRule.organization_id == org_id,
    ).all()

    rule_map = {r.id: r for r in rules}

    for idx, rid in enumerate(rule_ids):
        if rid in rule_map:
            rule_map[rid].priority = idx + 1
            rule_map[rid].updated_at = datetime.utcnow()

    # Ensure default catch-all stays last
    for r in rules:
        if r.id not in rule_ids and r.match_type == "any" and r.priority == 999:
            pass  # Keep at 999

    db.commit()
    return {"status": "reordered"}


@router.post("/routing-rules/test")
async def test_routing_rule(
    body: RoutingTestRequest,
    current_user: User = Depends(get_current_saas_user),
    db: Session = Depends(get_db),
) -> RoutingTestResponse:
    """Given sample lead attributes, return which routing rule would match."""
    from app.services.ctm_routing_service import apply_routing_rules

    org_id = _get_user_org_id(current_user.id, db)
    assigned = apply_routing_rules(
        db, org_id,
        tracking_number_id=body.tracking_number_id,
        source_label=body.source_label,
        facility_id=body.facility_id,
    )

    # Find which rule matched
    rules = db.query(CTMLeadRoutingRule).filter(
        CTMLeadRoutingRule.organization_id == org_id,
        CTMLeadRoutingRule.is_active == True,
    ).order_by(CTMLeadRoutingRule.priority.asc()).all()

    from app.services.ctm_routing_service import _matches_rule
    matched_name = None
    for r in rules:
        if _matches_rule(r, body.tracking_number_id, body.source_label, body.facility_id):
            matched_name = r.name
            break

    return RoutingTestResponse(matched_rule=matched_name, assigned_to=assigned)
