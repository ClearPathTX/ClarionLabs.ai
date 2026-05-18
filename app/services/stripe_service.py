"""
Stripe Service Module

Handles all Stripe API interactions for SaaS billing:
- Customer creation
- Checkout session creation
- Subscription management
- Webhook event processing
- Customer portal sessions
"""

import os
from datetime import datetime
from typing import Optional

import stripe
from loguru import logger
from sqlalchemy.orm import Session

from app.models.sqlalchemy_models import User, Organization, OrganizationMember, OrganizationBillingEvent

# Initialize Stripe
stripe.api_key = os.getenv("STRIPE_SECRET_KEY")
# Pin to stable API version — 2026-02-25.clover removed payment_intent from Invoice
stripe.api_version = "2024-12-18.acacia"

# Configuration
STRIPE_PRICE_ID_STANDARD = os.getenv("STRIPE_PRICE_ID_STANDARD") or os.getenv("STRIPE_PRICE_ID")
STRIPE_SUCCESS_URL = os.getenv("STRIPE_SUCCESS_URL", "http://localhost:5173/saas/billing/success")
STRIPE_CANCEL_URL = os.getenv("STRIPE_CANCEL_URL", "http://localhost:5173/saas/register?canceled=true")

# Add-on module price IDs
STRIPE_PRICE_ID_BEN = os.getenv("STRIPE_PRICE_ID_BEN")
STRIPE_PRICE_ID_MEDIA_GENERATOR = os.getenv("STRIPE_PRICE_ID_MEDIA_GENERATOR")

ADD_ON_PRICE_MAP = {
    "ben": STRIPE_PRICE_ID_BEN,
    "media_generator": STRIPE_PRICE_ID_MEDIA_GENERATOR,
}


class StripeService:
    """Service class for Stripe operations"""

    @staticmethod
    def create_customer(user: User, org: Organization) -> stripe.Customer:
        """
        Create a Stripe customer for an organization.

        Args:
            user: The User who owns the organization
            org: The Organization to create a customer for

        Returns:
            stripe.Customer object
        """
        logger.info(f"Creating Stripe customer for org: {org.id} (user: {user.id})")

        customer = stripe.Customer.create(
            email=user.email,
            name=org.name or f"{user.first_name or ''} {user.last_name or ''}".strip() or user.email,
            metadata={
                "organization_id": org.id,
                "user_id": str(user.id),
                "company_name": org.name
            }
        )

        logger.info(f"Created Stripe customer: {customer.id} for org: {org.id}")
        return customer

    @staticmethod
    def create_checkout_session(
        user: User,
        org: Organization,
        success_url: Optional[str] = None,
        cancel_url: Optional[str] = None,
        add_on: Optional[str] = None,
    ) -> stripe.checkout.Session:
        """
        Create a Stripe Checkout session for subscription signup or add-on purchase.

        Args:
            user: The User starting checkout
            org: The Organization being billed
            success_url: Override success redirect URL
            cancel_url: Override cancel redirect URL
            add_on: Optional add-on module key ("ben", "media_generator")

        Returns:
            stripe.checkout.Session object with URL to redirect to
        """
        logger.info(f"Creating checkout session for org: {org.id} (user: {user.id}, add_on={add_on})")

        if not org.stripe_customer_id:
            raise ValueError("Organization does not have a Stripe customer ID")

        # Determine price ID and checkout type
        if add_on:
            price_id = ADD_ON_PRICE_MAP.get(add_on)
            if not price_id:
                raise ValueError(f"Unknown add-on module: {add_on}")
            checkout_type = "add_on"
        else:
            price_id = STRIPE_PRICE_ID_STANDARD
            checkout_type = "subscription"

        if not price_id:
            raise ValueError("Stripe price ID not configured")

        session = stripe.checkout.Session.create(
            customer=org.stripe_customer_id,
            payment_method_types=["card"],
            line_items=[
                {
                    "price": price_id,
                    "quantity": 1,
                }
            ],
            mode="subscription",
            success_url=success_url or f"{STRIPE_SUCCESS_URL}?session_id={{CHECKOUT_SESSION_ID}}",
            cancel_url=cancel_url or STRIPE_CANCEL_URL,
            metadata={
                "organization_id": org.id,
                "user_id": str(user.id),
                "checkout_type": checkout_type,
                "add_on": add_on or "",
            },
            subscription_data={
                "metadata": {
                    "organization_id": org.id,
                }
            },
            allow_promotion_codes=True,
        )

        logger.info(f"Created checkout session: {session.id} for org: {org.id} (type={checkout_type})")
        return session

    @staticmethod
    def create_customer_portal_session(
        customer_id: str,
        return_url: str
    ) -> stripe.billing_portal.Session:
        """
        Create a Stripe Customer Portal session.

        Allows customers to manage their subscription, update payment
        methods, and view invoices.

        Args:
            customer_id: Stripe customer ID
            return_url: URL to redirect to after portal

        Returns:
            stripe.billing_portal.Session with URL
        """
        logger.info(f"Creating portal session for customer: {customer_id}")

        session = stripe.billing_portal.Session.create(
            customer=customer_id,
            return_url=return_url
        )

        logger.info(f"Created portal session: {session.id}")
        return session

    @staticmethod
    def get_subscription(subscription_id: str) -> stripe.Subscription:
        """Retrieve a Stripe subscription by ID"""
        return stripe.Subscription.retrieve(subscription_id)

    @staticmethod
    def cancel_subscription(
        subscription_id: str,
        at_period_end: bool = True
    ) -> stripe.Subscription:
        """
        Cancel a subscription.

        Args:
            subscription_id: Stripe subscription ID
            at_period_end: If True, cancel at end of billing period

        Returns:
            Updated stripe.Subscription
        """
        logger.info(f"Canceling subscription: {subscription_id}, at_period_end={at_period_end}")

        if at_period_end:
            subscription = stripe.Subscription.modify(
                subscription_id,
                cancel_at_period_end=True
            )
        else:
            subscription = stripe.Subscription.delete(subscription_id)

        return subscription

    @staticmethod
    def construct_webhook_event(
        payload: bytes,
        sig_header: str,
        webhook_secret: str
    ) -> stripe.Event:
        """
        Construct and verify a Stripe webhook event.

        Args:
            payload: Raw request body
            sig_header: Stripe-Signature header value
            webhook_secret: Webhook endpoint secret

        Returns:
            Verified stripe.Event

        Raises:
            stripe.error.SignatureVerificationError: If verification fails
        """
        return stripe.Webhook.construct_event(
            payload, sig_header, webhook_secret
        )


def _find_org_by_stripe_customer(db: Session, customer_id: str) -> Optional[Organization]:
    """Look up an Organization by its Stripe customer ID."""
    return db.query(Organization).filter(
        Organization.stripe_customer_id == customer_id
    ).first()


def _find_org_by_stripe_subscription(db: Session, subscription_id: str) -> Optional[Organization]:
    """Look up an Organization by its Stripe subscription ID."""
    return db.query(Organization).filter(
        Organization.stripe_subscription_id == subscription_id
    ).first()


def _find_org_from_metadata(db: Session, metadata: dict) -> Optional[Organization]:
    """Find org from Stripe metadata via organization_id."""
    org_id = metadata.get("organization_id")
    if org_id:
        return db.query(Organization).filter(Organization.id == org_id).first()
    return None


def _log_billing_event(db: Session, org: Organization, event: stripe.Event, **kwargs):
    """Write a billing event to both org and legacy tables."""
    import uuid
    billing_event = OrganizationBillingEvent(
        id=str(uuid.uuid4()),
        organization_id=org.id,
        stripe_event_id=event.id,
        event_type=event.type,
        **kwargs
    )
    db.add(billing_event)


def handle_checkout_completed(
    db: Session,
    event: stripe.Event
) -> Optional[Organization]:
    """
    Handle checkout.session.completed webhook event.

    Updates organization subscription status after successful payment.
    """
    session = event.data.object
    subscription_id = session.subscription

    org = _find_org_from_metadata(db, session.metadata or {})
    if not org:
        # Fallback: look up by customer
        org = _find_org_by_stripe_customer(db, session.customer)
    if not org:
        logger.error(f"No organization found for checkout completion: {session.metadata}")
        raise ValueError(f"Organization not found for checkout session: {session.id}")

    logger.info(f"Checkout completed for org: {org.id}, subscription: {subscription_id}")

    # Get subscription details
    subscription = stripe.Subscription.retrieve(subscription_id)

    # Update organization
    # Detect if this was an add-on checkout or main subscription
    checkout_type = (session.metadata or {}).get("checkout_type", "subscription")
    add_on_key = (session.metadata or {}).get("add_on", "")

    if checkout_type == "add_on" and add_on_key:
        # Enable the add-on module on the org
        current_add_ons = org.add_ons or {}
        current_add_ons[add_on_key] = True
        org.add_ons = current_add_ons
        logger.info(f"Enabled add-on '{add_on_key}' for org {org.id}")
    else:
        # Main subscription activation.
        #
        # Legacy orgs (backfilled by migration 196) should never have their
        # tier flipped by Stripe events — they're on a comped plan and any
        # Stripe activity against their customer object is a billing-test
        # accident or a misrouted webhook. Log loudly and bail.
        if getattr(org, "is_legacy", False):
            logger.error(
                "Refusing to flip legacy org %s subscription tier from a "
                "Stripe checkout event. session=%s subscription=%s",
                org.id, session.id, subscription_id,
            )
            return org

        # Derive the new tier from the price metadata. Each Stripe Price
        # created from `app.core.tiers.CATALOG` will carry
        # `metadata.tier_key` ∈ {"pro","business","operator","enterprise"}.
        # Fall back to "pro" if metadata is missing so a misconfigured
        # Price doesn't silently grant Operator-tier access.
        new_tier = "pro"
        try:
            items = subscription.get("items", {}).get("data", []) or []
            for item in items:
                price = item.get("price") or {}
                price_metadata = price.get("metadata") or {}
                tier_key = price_metadata.get("tier_key")
                if tier_key:
                    new_tier = tier_key
                    break
        except Exception as e:
            logger.warning(
                "checkout_completed: could not read tier_key from Stripe "
                "price metadata; defaulting to 'pro'. err=%s", e
            )

        org.stripe_subscription_id = subscription_id
        org.subscription_tier = new_tier
        org.subscription_status = "active"
        org.subscription_current_period_end = datetime.fromtimestamp(
            subscription.current_period_end
        )
        org.trial_ends_at = None
        # Clear any pending dunning timestamp so a future trial doesn't
        # inherit a stale grace-end from this billing cycle.
        org.grace_ends_at = None

    _log_billing_event(
        db, org, event,
        amount_cents=session.amount_total,
        currency=session.currency,
        status="completed",
        event_metadata={"session_id": session.id, "subscription_id": subscription_id}
    )
    db.commit()

    logger.info(f"Org {org.id} subscription activated")
    return org


def handle_subscription_updated(
    db: Session,
    event: stripe.Event
) -> Optional[Organization]:
    """
    Handle customer.subscription.updated webhook event.

    Updates organization subscription status when changes occur.
    """
    subscription = event.data.object

    org = _find_org_from_metadata(db, subscription.metadata or {})
    if not org:
        org = _find_org_by_stripe_subscription(db, subscription.id)
    if not org:
        logger.warning(f"No organization found for subscription: {subscription.id}")
        return None

    logger.info(f"Subscription updated for org: {org.id}, status: {subscription.status}")

    # Legacy orgs are comped — they shouldn't be on a paid Stripe sub at
    # all. If a webhook arrives for one, something upstream is wrong.
    if getattr(org, "is_legacy", False):
        logger.error(
            "Refusing to update legacy org %s subscription from a Stripe "
            "event. subscription=%s status=%s",
            org.id, subscription.id, subscription.status,
        )
        return org

    status_map = {
        "active": "active",
        "past_due": "past_due",
        "canceled": "canceled",
        "unpaid": "past_due",
        "trialing": "trialing",
        "incomplete": "incomplete",
        "incomplete_expired": "canceled"
    }

    org.subscription_status = status_map.get(subscription.status, subscription.status)
    org.subscription_current_period_end = datetime.fromtimestamp(
        subscription.current_period_end
    )
    org.subscription_cancel_at_period_end = subscription.cancel_at_period_end

    # Clear dunning timestamp on reactivation. If the org transitions back to
    # active/trialing from a grace_period or past_due state, any stale
    # `grace_ends_at` would re-trigger gating after the worker's next tick.
    if org.subscription_status in ("active", "trialing"):
        org.grace_ends_at = None

    _log_billing_event(
        db, org, event,
        status=subscription.status,
        event_metadata={"subscription_id": subscription.id}
    )
    db.commit()

    return org


def handle_subscription_deleted(
    db: Session,
    event: stripe.Event
) -> Optional[Organization]:
    """
    Handle customer.subscription.deleted webhook event.

    Marks organization subscription as canceled.
    """
    subscription = event.data.object

    org = _find_org_by_stripe_subscription(db, subscription.id)
    if not org:
        logger.warning(f"No organization found for deleted subscription: {subscription.id}")
        return None

    logger.info(f"Subscription deleted for org: {org.id}")

    # Legacy orgs don't churn through Stripe — refuse the transition.
    if getattr(org, "is_legacy", False):
        logger.error(
            "Refusing to cancel legacy org %s subscription from a Stripe "
            "deletion event. subscription=%s",
            org.id, subscription.id,
        )
        return org

    # On cancellation, drop the org to the lowest tier (`pro`) and mark
    # the subscription canceled. Keep their data intact — `tenant.py`
    # access tier logic will gate them to `locked` based on the status.
    # Previously this set `subscription_tier = "free"` but `free` isn't
    # in the post-launch catalog and would make every tier-keyed lookup
    # fall through to the default.
    org.subscription_status = "canceled"
    org.subscription_tier = "pro"

    _log_billing_event(
        db, org, event,
        status="canceled",
        event_metadata={"subscription_id": subscription.id}
    )
    db.commit()

    return org


def handle_invoice_paid(
    db: Session,
    event: stripe.Event
) -> Optional[Organization]:
    """
    Handle invoice.paid webhook event.

    Ensures organization subscription stays active after renewal.
    """
    invoice = event.data.object
    subscription_id = invoice.subscription

    if not subscription_id:
        return None

    org = _find_org_by_stripe_subscription(db, subscription_id)
    if not org:
        return None

    logger.info(f"Invoice paid for org: {org.id}, amount: {invoice.amount_paid}")

    org.subscription_status = "active"
    org.grace_ends_at = None

    _log_billing_event(
        db, org, event,
        amount_cents=invoice.amount_paid,
        currency=invoice.currency,
        status="paid",
        event_metadata={"invoice_id": invoice.id, "subscription_id": subscription_id}
    )
    db.commit()

    return org


def handle_invoice_payment_failed(
    db: Session,
    event: stripe.Event
) -> Optional[Organization]:
    """
    Handle invoice.payment_failed webhook event.

    Marks organization subscription as past_due.
    """
    invoice = event.data.object
    subscription_id = invoice.subscription

    if not subscription_id:
        return None

    org = _find_org_by_stripe_subscription(db, subscription_id)
    if not org:
        return None

    logger.warning(f"Invoice payment failed for org: {org.id}")

    org.subscription_status = "past_due"

    _log_billing_event(
        db, org, event,
        amount_cents=invoice.amount_due,
        currency=invoice.currency,
        status="failed",
        event_metadata={"invoice_id": invoice.id, "subscription_id": subscription_id}
    )
    db.commit()

    return org
