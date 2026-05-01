"""
SaaS Billing API Routes

Endpoints for Stripe subscription management:
- Create checkout session
- Handle webhooks
- Get subscription status
- Create customer portal session
"""

import os
from datetime import datetime
from typing import Optional, List

from fastapi import APIRouter, Depends, HTTPException, status, Request, Header
from pydantic import BaseModel
from loguru import logger
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.services.cache_service import get_redis_client
from app.services.rate_limit_service import rate_limit
from app.services.webhook_security import webhook_payload_limit, webhook_ip_allowlist
from app.models.sqlalchemy_models import (
    User, Organization, OrganizationMember, OrganizationBillingEvent
)

from app.core.saas_security import get_current_saas_user
from app.services.stripe_service import (
    StripeService,
    handle_checkout_completed,
    handle_subscription_updated,
    handle_subscription_deleted,
    handle_invoice_paid,
    handle_invoice_payment_failed
)
from app.core.config import settings
from app.core.tenant import TenantContext, get_tenant_context, org_query, apply_org_filter
from app.services.cache_service import get_redis_client
from app.services.rate_limit_service import rate_limit

router = APIRouter(prefix="/saas/billing", tags=["SaaS Billing"])

STRIPE_WEBHOOK_SECRET = os.getenv("STRIPE_WEBHOOK_SECRET")


def _require_billing_enabled() -> None:
    """Guard for mutating billing endpoints. Returns 503 while
    settings.BILLING_ENABLED is false so a misbehaving frontend can't trigger
    Stripe API calls before the merchant account is set up."""
    if not settings.BILLING_ENABLED:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Billing temporarily disabled",
        )

# Replay prevention constants
STRIPE_WEBHOOK_REDIS_PREFIX = "stripe_webhook:"
STRIPE_WEBHOOK_EVENT_TTL = 86400  # 24 hours


def _stripe_ip_key(request: Request) -> str:
    """Extract IP for rate limiting."""
    return f"ip:{request.client.host if request.client else 'unknown'}"


# =============================================================================
# Pydantic Models
# =============================================================================

class CheckoutSessionRequest(BaseModel):
    """Request to create a checkout session"""
    success_url: Optional[str] = None
    cancel_url: Optional[str] = None
    add_on: Optional[str] = None  # "ben" or "media_generator" for add-on checkout


class CheckoutSessionResponse(BaseModel):
    """Checkout session response with redirect URL"""
    session_id: str
    checkout_url: str


class PortalSessionRequest(BaseModel):
    """Request to create a customer portal session"""
    return_url: str


class PortalSessionResponse(BaseModel):
    """Customer portal session response"""
    portal_url: str


class SubscriptionStatusResponse(BaseModel):
    """Current subscription status"""
    subscription_tier: str
    subscription_status: str
    current_period_end: Optional[datetime] = None
    cancel_at_period_end: bool = False
    stripe_customer_id: Optional[str] = None
    stripe_subscription_id: Optional[str] = None


class CreateCustomerResponse(BaseModel):
    """Response after creating Stripe customer"""
    stripe_customer_id: str
    message: str


class BillingEventResponse(BaseModel):
    """Billing event in history"""
    id: str
    event_type: str
    amount_cents: Optional[int] = None
    currency: Optional[str] = None
    status: Optional[str] = None
    created_at: datetime


class CreateSubscriptionResponse(BaseModel):
    """Response with Stripe client secret for embedded payment"""
    subscription_id: str
    client_secret: str


# =============================================================================
# Endpoints
# =============================================================================

def _get_user_org(user_id: int, db: Session) -> Organization:
    """Get the user's organization."""
    member = db.query(OrganizationMember).filter(
        OrganizationMember.user_id == user_id,
        OrganizationMember.status == 'active'
    ).first()
    if not member:
        raise HTTPException(status_code=403, detail="No organization membership found")
    org = db.query(Organization).filter(Organization.id == member.organization_id).first()
    if not org:
        raise HTTPException(status_code=404, detail="Organization not found")
    return org


@router.post("/create-customer", response_model=CreateCustomerResponse)
async def create_stripe_customer(
    current_user: User = Depends(get_current_saas_user),
    db: Session = Depends(get_db),
    _: None = Depends(_require_billing_enabled),
):
    """
    Create a Stripe customer for the authenticated user's organization.

    Called during registration flow before checkout.
    Idempotent - returns existing customer if already created.
    """
    org = _get_user_org(current_user.id, db)

    if org.stripe_customer_id:
        logger.info(f"Org {org.id} already has Stripe customer: {org.stripe_customer_id}")
        return CreateCustomerResponse(
            stripe_customer_id=org.stripe_customer_id,
            message="Customer already exists"
        )

    try:
        customer = StripeService.create_customer(current_user, org)
        org.stripe_customer_id = customer.id
        db.commit()

        return CreateCustomerResponse(
            stripe_customer_id=customer.id,
            message="Customer created successfully"
        )
    except Exception as e:
        logger.error(f"Failed to create Stripe customer: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to create billing account: {str(e)}"
        )


@router.post("/create-subscription", response_model=CreateSubscriptionResponse)
async def create_subscription(
    current_user: User = Depends(get_current_saas_user),
    db: Session = Depends(get_db),
    _: None = Depends(_require_billing_enabled),
):
    """
    Create a Stripe subscription with an incomplete payment intent.

    Returns a client_secret the frontend uses with Stripe Elements to
    collect and confirm card details without leaving the page.
    """
    import stripe as stripe_module
    from app.services.stripe_service import STRIPE_PRICE_ID_STANDARD

    org = _get_user_org(current_user.id, db)

    if org.subscription_status == "active":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Organization already has an active subscription"
        )

    if not STRIPE_PRICE_ID_STANDARD:
        raise HTTPException(status_code=500, detail="Stripe price not configured")

    # Create customer if needed
    if not org.stripe_customer_id:
        customer = StripeService.create_customer(current_user, org)
        org.stripe_customer_id = customer.id
        db.commit()

    try:
        subscription = stripe_module.Subscription.create(
            customer=org.stripe_customer_id,
            items=[{"price": STRIPE_PRICE_ID_STANDARD}],
            payment_behavior="default_incomplete",
            payment_settings={"save_default_payment_method": "on_subscription"},
            metadata={"organization_id": org.id},
            expand=["latest_invoice.payment_intent"],
        )

        payment_intent = subscription.latest_invoice.payment_intent
        if not payment_intent:
            raise ValueError("No payment intent found on subscription invoice")
        client_secret = payment_intent.client_secret

        return CreateSubscriptionResponse(
            subscription_id=subscription.id,
            client_secret=client_secret,
        )
    except Exception as e:
        logger.error(f"Failed to create subscription: {e}")
        raise HTTPException(status_code=500, detail=f"Failed to create subscription: {str(e)}")


@router.post("/create-checkout-session", response_model=CheckoutSessionResponse)
async def create_checkout_session(
    request: CheckoutSessionRequest,
    current_user: User = Depends(get_current_saas_user),
    db: Session = Depends(get_db),
    _: None = Depends(_require_billing_enabled),
):
    """
    Create a Stripe Checkout session for subscription signup.

    Returns a URL to redirect the user to Stripe's hosted checkout page.
    """
    org = _get_user_org(current_user.id, db)

    # Ensure org has Stripe customer
    if not org.stripe_customer_id:
        customer = StripeService.create_customer(current_user, org)
        org.stripe_customer_id = customer.id
        db.commit()

    if org.subscription_status == "active":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Organization already has an active subscription"
        )

    try:
        session = StripeService.create_checkout_session(
            user=current_user,
            org=org,
            success_url=request.success_url,
            cancel_url=request.cancel_url,
            add_on=request.add_on,
        )

        return CheckoutSessionResponse(
            session_id=session.id,
            checkout_url=session.url
        )
    except Exception as e:
        logger.error(f"Failed to create checkout session: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to create checkout session: {str(e)}"
        )


STRIPE_WEBHOOK_REDIS_PREFIX = "stripe_webhook:"
STRIPE_WEBHOOK_EVENT_TTL = 86400  # 24 hours


def _ip_key(request: Request) -> str:
    """Rate limit key for webhook — use IP since webhooks are unauthenticated."""
    return f"ip:{request.client.host if request.client else 'unknown'}"


@router.post("/webhook")
async def stripe_webhook(
    request: Request,
    stripe_signature: str = Header(None, alias="Stripe-Signature"),
    db: Session = Depends(get_db),
    _rate_limit: None = Depends(rate_limit(100, 60, key_func=_stripe_ip_key)),
    _size: None = Depends(webhook_payload_limit(5_242_880)),
    _ip: None = Depends(webhook_ip_allowlist("STRIPE_WEBHOOK_IP_ALLOWLIST")),
):
    """
    Handle Stripe webhook events.

    Processes subscription lifecycle events:
    - checkout.session.completed
    - customer.subscription.updated
    - customer.subscription.deleted
    - invoice.paid
    - invoice.payment_failed

    Idempotent: duplicate events are detected via Redis (fast) and DB (durable)
    and return 200 without re-processing.
    """
    source_ip = request.client.host if request.client else "unknown"

    if not stripe_signature:
        raise HTTPException(status_code=400, detail="Missing Stripe-Signature header")

    if not STRIPE_WEBHOOK_SECRET:
        logger.error("STRIPE_WEBHOOK_SECRET not configured")
        raise HTTPException(status_code=500, detail="Webhook not configured")

    payload = await request.body()

    try:
        event = StripeService.construct_webhook_event(
            payload=payload,
            sig_header=stripe_signature,
            webhook_secret=STRIPE_WEBHOOK_SECRET
        )
    except Exception as e:
        logger.warning(f"Stripe webhook signature verification failed: {e}, source_ip={source_ip}")
        raise HTTPException(status_code=400, detail="Invalid signature")

    event_id = event.id
    logger.info(f"Processing Stripe webhook: {event.type}, event_id={event_id}")

    # --- Redis fast-path idempotency check ---
    redis_client = get_redis_client()
    redis_key = f"{STRIPE_WEBHOOK_REDIS_PREFIX}{event_id}"
    if redis_client:
        try:
            if redis_client.exists(redis_key):
                logger.info(f"Duplicate Stripe event (Redis): {event_id}, source_ip={source_ip}")
                return {"status": "already_processed"}
        except Exception as e:
            logger.warning(f"Redis idempotency check failed, falling through to DB: {e}")

    # --- DB durable idempotency check ---
    existing = db.query(OrganizationBillingEvent).filter(
        OrganizationBillingEvent.stripe_event_id == event_id
    ).first()
    if existing:
        # Backfill Redis if it was missed
        if redis_client:
            try:
                redis_client.setex(redis_key, STRIPE_WEBHOOK_EVENT_TTL, "1")
            except Exception:
                pass
        logger.info(f"Duplicate Stripe event (DB): {event_id}, source_ip={source_ip}")
        return {"status": "already_processed"}

    try:
        # Route to appropriate handler
        if event.type == "checkout.session.completed":
            handle_checkout_completed(db, event)
        elif event.type == "customer.subscription.updated":
            handle_subscription_updated(db, event)
        elif event.type == "customer.subscription.deleted":
            handle_subscription_deleted(db, event)
        elif event.type == "invoice.paid":
            handle_invoice_paid(db, event)
        elif event.type == "invoice.payment_failed":
            handle_invoice_payment_failed(db, event)
        else:
            logger.info(f"Unhandled webhook event type: {event.type}")

        # Mark as processed in Redis
        if redis_client:
            try:
                redis_client.setex(redis_key, STRIPE_WEBHOOK_EVENT_TTL, "1")
            except Exception as e:
                logger.warning(f"Failed to set Redis idempotency key: {e}")

        return {"status": "success"}
    except Exception as e:
        logger.exception(f"Webhook processing failed for {event_id}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Webhook processing failed"
        )


@router.get("/subscription", response_model=SubscriptionStatusResponse)
async def get_subscription_status(
    current_user: User = Depends(get_current_saas_user),
    db: Session = Depends(get_db)
):
    """
    Get current user's subscription status from their Organization.
    """
    org = _get_user_org(current_user.id, db)

    return SubscriptionStatusResponse(
        subscription_tier=org.subscription_tier,
        subscription_status=org.subscription_status,
        current_period_end=org.subscription_current_period_end,
        cancel_at_period_end=org.subscription_cancel_at_period_end or False,
        stripe_customer_id=org.stripe_customer_id,
        stripe_subscription_id=org.stripe_subscription_id
    )


@router.post("/customer-portal", response_model=PortalSessionResponse)
async def create_customer_portal_session(
    request: PortalSessionRequest,
    current_user: User = Depends(get_current_saas_user),
    db: Session = Depends(get_db),
    _: None = Depends(_require_billing_enabled),
):
    """
    Create a Stripe Customer Portal session.
    """
    org = _get_user_org(current_user.id, db)

    if not org.stripe_customer_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No billing account found. Please subscribe first."
        )

    try:
        session = StripeService.create_customer_portal_session(
            customer_id=org.stripe_customer_id,
            return_url=request.return_url
        )

        return PortalSessionResponse(portal_url=session.url)
    except Exception as e:
        logger.error(f"Failed to create portal session: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to access billing portal: {str(e)}"
        )


@router.get("/history", response_model=List[BillingEventResponse])
async def get_billing_history(
    current_user: User = Depends(get_current_saas_user),
    db: Session = Depends(get_db),
    limit: int = 20
):
    """
    Get organization's billing event history.
    """
    org_id = _get_user_org(current_user.id, db).id

    events = db.query(OrganizationBillingEvent).filter(
        OrganizationBillingEvent.organization_id == org_id
    ).order_by(
        OrganizationBillingEvent.created_at.desc()
    ).limit(limit).all()

    return [
        BillingEventResponse(
            id=event.id,
            event_type=event.event_type,
            amount_cents=event.amount_cents,
            currency=event.currency,
            status=event.status,
            created_at=event.created_at
        )
        for event in events
    ]


@router.get("/plans")
async def get_billing_plans(
    current_user: User = Depends(get_current_saas_user),
    db: Session = Depends(get_db)
):
    """
    Return subscription plan info and available add-on modules.

    Used by the frontend billing page and upgrade prompts.
    """
    org = _get_user_org(current_user.id, db)
    org_add_ons = org.add_ons or {}

    add_ons = []
    for key, module in settings.ADD_ON_MODULES.items():
        add_ons.append({
            "key": key,
            "display_name": module["display_name"],
            "feature": module["feature"],
            "active": org_add_ons.get(key, False),
        })

    return {
        "current_tier": org.subscription_tier,
        "current_status": org.subscription_status,
        "plan": {
            "name": "Standard",
            "price_monthly_cents": 50000,
            "features": settings.SUBSCRIPTION_TIERS["standard"]["features"],
        },
        "trial": {
            "duration_days": 14,
            "ends_at": org.trial_ends_at.isoformat() if org.trial_ends_at else None,
        },
        "add_ons": add_ons,
    }
