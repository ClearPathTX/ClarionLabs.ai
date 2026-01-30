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

from app.db.session import get_app_db, set_rls_context
from app.models.saas_models import SaaSUser, SaaSBillingEvent
from app.core.saas_security import get_current_saas_user
from app.core.security import get_current_organization, OrganizationContext
from app.services.stripe_service import (
    StripeService,
    handle_checkout_completed,
    handle_subscription_updated,
    handle_subscription_deleted,
    handle_invoice_paid,
    handle_invoice_payment_failed
)

router = APIRouter(prefix="/saas/billing", tags=["SaaS Billing"])

STRIPE_WEBHOOK_SECRET = os.getenv("STRIPE_WEBHOOK_SECRET")


# =============================================================================
# Pydantic Models
# =============================================================================

class CheckoutSessionRequest(BaseModel):
    """Request to create a checkout session"""
    success_url: Optional[str] = None
    cancel_url: Optional[str] = None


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


# =============================================================================
# Endpoints
# =============================================================================

@router.post("/create-customer", response_model=CreateCustomerResponse)
async def create_stripe_customer(
    current_user: SaaSUser = Depends(get_current_saas_user),
    db: Session = Depends(get_app_db)
):
    """
    Create a Stripe customer for the authenticated user.

    Called during registration flow before checkout.
    Idempotent - returns existing customer if already created.
    """
    if current_user.stripe_customer_id:
        logger.info(f"User {current_user.id} already has Stripe customer: {current_user.stripe_customer_id}")
        return CreateCustomerResponse(
            stripe_customer_id=current_user.stripe_customer_id,
            message="Customer already exists"
        )

    try:
        customer = StripeService.create_customer(current_user)
        current_user.stripe_customer_id = customer.id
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


@router.post("/create-checkout-session", response_model=CheckoutSessionResponse)
async def create_checkout_session(
    request: CheckoutSessionRequest,
    current_user: SaaSUser = Depends(get_current_saas_user),
    db: Session = Depends(get_app_db)
):
    """
    Create a Stripe Checkout session for subscription signup.

    Returns a URL to redirect the user to Stripe's hosted checkout page.
    """
    # Ensure user has Stripe customer
    if not current_user.stripe_customer_id:
        # Auto-create customer
        customer = StripeService.create_customer(current_user)
        current_user.stripe_customer_id = customer.id
        db.commit()

    # Check if already subscribed
    if current_user.subscription_status == "active":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="User already has an active subscription"
        )

    try:
        session = StripeService.create_checkout_session(
            user=current_user,
            success_url=request.success_url,
            cancel_url=request.cancel_url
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


@router.post("/webhook")
async def stripe_webhook(
    request: Request,
    stripe_signature: str = Header(None, alias="Stripe-Signature"),
    db: Session = Depends(get_app_db)
):
    """
    Handle Stripe webhook events.

    Processes subscription lifecycle events:
    - checkout.session.completed
    - customer.subscription.updated
    - customer.subscription.deleted
    - invoice.paid
    - invoice.payment_failed
    """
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
        logger.error(f"Webhook signature verification failed: {e}")
        raise HTTPException(status_code=400, detail="Invalid signature")

    logger.info(f"Processing Stripe webhook: {event.type}")

    # Check for duplicate event
    existing = db.query(SaaSBillingEvent).filter(
        SaaSBillingEvent.stripe_event_id == event.id
    ).first()
    if existing:
        logger.info(f"Duplicate webhook event ignored: {event.id}")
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

        return {"status": "success"}
    except Exception as e:
        logger.error(f"Webhook processing error: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Webhook processing failed: {str(e)}"
        )


@router.get("/subscription", response_model=SubscriptionStatusResponse)
async def get_subscription_status(
    current_user: SaaSUser = Depends(get_current_saas_user)
):
    """
    Get current user's subscription status.

    Returns subscription tier, status, and billing period info.
    """
    return SubscriptionStatusResponse(
        subscription_tier=current_user.subscription_tier,
        subscription_status=current_user.subscription_status,
        current_period_end=current_user.subscription_current_period_end,
        cancel_at_period_end=current_user.subscription_cancel_at_period_end or False,
        stripe_customer_id=current_user.stripe_customer_id,
        stripe_subscription_id=current_user.stripe_subscription_id
    )


@router.post("/customer-portal", response_model=PortalSessionResponse)
async def create_customer_portal_session(
    request: PortalSessionRequest,
    current_user: SaaSUser = Depends(get_current_saas_user)
):
    """
    Create a Stripe Customer Portal session.

    Allows users to manage their subscription, update payment methods,
    view invoices, and cancel subscription.
    """
    if not current_user.stripe_customer_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No billing account found. Please subscribe first."
        )

    try:
        session = StripeService.create_customer_portal_session(
            customer_id=current_user.stripe_customer_id,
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
    current_user: SaaSUser = Depends(get_current_saas_user),
    db: Session = Depends(get_app_db),
    limit: int = 20
):
    """
    Get user's billing event history.

    Returns recent billing events (payments, status changes).
    """
    events = db.query(SaaSBillingEvent).filter(
        SaaSBillingEvent.user_id == current_user.id
    ).order_by(
        SaaSBillingEvent.created_at.desc()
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
