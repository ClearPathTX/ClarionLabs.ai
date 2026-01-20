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

from app.models.saas_models import SaaSUser, SaaSBillingEvent

# Initialize Stripe
stripe.api_key = os.getenv("STRIPE_SECRET_KEY")

# Configuration
STRIPE_PRICE_ID = os.getenv("STRIPE_PRICE_ID")
STRIPE_SUCCESS_URL = os.getenv("STRIPE_SUCCESS_URL", "http://localhost:5173/saas/billing/success")
STRIPE_CANCEL_URL = os.getenv("STRIPE_CANCEL_URL", "http://localhost:5173/saas/register?canceled=true")


class StripeService:
    """Service class for Stripe operations"""

    @staticmethod
    def create_customer(user: SaaSUser) -> stripe.Customer:
        """
        Create a Stripe customer for a SaaS user.

        Args:
            user: The SaaSUser to create a customer for

        Returns:
            stripe.Customer object
        """
        logger.info(f"Creating Stripe customer for user: {user.id}")

        customer = stripe.Customer.create(
            email=user.email,
            name=f"{user.first_name or ''} {user.last_name or ''}".strip() or user.email,
            metadata={
                "saas_user_id": user.id,
                "company_name": user.company_name
            }
        )

        logger.info(f"Created Stripe customer: {customer.id} for user: {user.id}")
        return customer

    @staticmethod
    def create_checkout_session(
        user: SaaSUser,
        success_url: Optional[str] = None,
        cancel_url: Optional[str] = None
    ) -> stripe.checkout.Session:
        """
        Create a Stripe Checkout session for subscription signup.

        Args:
            user: The SaaSUser starting checkout
            success_url: Override success redirect URL
            cancel_url: Override cancel redirect URL

        Returns:
            stripe.checkout.Session object with URL to redirect to
        """
        logger.info(f"Creating checkout session for user: {user.id}")

        # Ensure customer exists
        if not user.stripe_customer_id:
            raise ValueError("User does not have a Stripe customer ID")

        session = stripe.checkout.Session.create(
            customer=user.stripe_customer_id,
            payment_method_types=["card"],
            line_items=[
                {
                    "price": STRIPE_PRICE_ID,
                    "quantity": 1,
                }
            ],
            mode="subscription",
            success_url=success_url or f"{STRIPE_SUCCESS_URL}?session_id={{CHECKOUT_SESSION_ID}}",
            cancel_url=cancel_url or STRIPE_CANCEL_URL,
            metadata={
                "saas_user_id": user.id
            },
            subscription_data={
                "metadata": {
                    "saas_user_id": user.id
                }
            },
            # Allow promotion codes
            allow_promotion_codes=True,
        )

        logger.info(f"Created checkout session: {session.id} for user: {user.id}")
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


def handle_checkout_completed(
    db: Session,
    event: stripe.Event
) -> SaaSUser:
    """
    Handle checkout.session.completed webhook event.

    Updates user subscription status after successful payment.
    """
    session = event.data.object
    user_id = session.metadata.get("saas_user_id")
    subscription_id = session.subscription

    logger.info(f"Checkout completed for user: {user_id}, subscription: {subscription_id}")

    user = db.query(SaaSUser).filter(SaaSUser.id == user_id).first()
    if not user:
        logger.error(f"User not found for checkout completion: {user_id}")
        raise ValueError(f"User not found: {user_id}")

    # Get subscription details
    subscription = stripe.Subscription.retrieve(subscription_id)

    # Update user
    user.stripe_subscription_id = subscription_id
    user.subscription_tier = "professional"
    user.subscription_status = "active"
    user.subscription_current_period_end = datetime.fromtimestamp(
        subscription.current_period_end
    )
    user.trial_ends_at = None  # Clear trial

    # Log event
    billing_event = SaaSBillingEvent(
        user_id=user.id,
        stripe_event_id=event.id,
        event_type=event.type,
        amount_cents=session.amount_total,
        currency=session.currency,
        status="completed",
        event_metadata={"session_id": session.id, "subscription_id": subscription_id}
    )
    db.add(billing_event)
    db.commit()

    logger.info(f"User {user_id} subscription activated")
    return user


def handle_subscription_updated(
    db: Session,
    event: stripe.Event
) -> Optional[SaaSUser]:
    """
    Handle customer.subscription.updated webhook event.

    Updates subscription status when changes occur.
    """
    subscription = event.data.object
    user_id = subscription.metadata.get("saas_user_id")

    if not user_id:
        # Try to find user by stripe_subscription_id
        user = db.query(SaaSUser).filter(
            SaaSUser.stripe_subscription_id == subscription.id
        ).first()
        if not user:
            logger.warning(f"No user found for subscription: {subscription.id}")
            return None
    else:
        user = db.query(SaaSUser).filter(SaaSUser.id == user_id).first()

    if not user:
        return None

    logger.info(f"Subscription updated for user: {user.id}, status: {subscription.status}")

    # Map Stripe status to our status
    status_map = {
        "active": "active",
        "past_due": "past_due",
        "canceled": "canceled",
        "unpaid": "past_due",
        "trialing": "trialing",
        "incomplete": "incomplete",
        "incomplete_expired": "canceled"
    }

    user.subscription_status = status_map.get(subscription.status, subscription.status)
    user.subscription_current_period_end = datetime.fromtimestamp(
        subscription.current_period_end
    )
    user.subscription_cancel_at_period_end = subscription.cancel_at_period_end

    # Log event
    billing_event = SaaSBillingEvent(
        user_id=user.id,
        stripe_event_id=event.id,
        event_type=event.type,
        status=subscription.status,
        event_metadata={"subscription_id": subscription.id}
    )
    db.add(billing_event)
    db.commit()

    return user


def handle_subscription_deleted(
    db: Session,
    event: stripe.Event
) -> Optional[SaaSUser]:
    """
    Handle customer.subscription.deleted webhook event.

    Marks subscription as canceled.
    """
    subscription = event.data.object

    user = db.query(SaaSUser).filter(
        SaaSUser.stripe_subscription_id == subscription.id
    ).first()

    if not user:
        logger.warning(f"No user found for deleted subscription: {subscription.id}")
        return None

    logger.info(f"Subscription deleted for user: {user.id}")

    user.subscription_status = "canceled"
    user.subscription_tier = "free"

    # Log event
    billing_event = SaaSBillingEvent(
        user_id=user.id,
        stripe_event_id=event.id,
        event_type=event.type,
        status="canceled",
        event_metadata={"subscription_id": subscription.id}
    )
    db.add(billing_event)
    db.commit()

    return user


def handle_invoice_paid(
    db: Session,
    event: stripe.Event
) -> Optional[SaaSUser]:
    """
    Handle invoice.paid webhook event.

    Ensures subscription stays active after renewal.
    """
    invoice = event.data.object
    subscription_id = invoice.subscription

    if not subscription_id:
        return None

    user = db.query(SaaSUser).filter(
        SaaSUser.stripe_subscription_id == subscription_id
    ).first()

    if not user:
        return None

    logger.info(f"Invoice paid for user: {user.id}, amount: {invoice.amount_paid}")

    # Ensure status is active
    user.subscription_status = "active"

    # Log event
    billing_event = SaaSBillingEvent(
        user_id=user.id,
        stripe_event_id=event.id,
        event_type=event.type,
        amount_cents=invoice.amount_paid,
        currency=invoice.currency,
        status="paid",
        event_metadata={"invoice_id": invoice.id, "subscription_id": subscription_id}
    )
    db.add(billing_event)
    db.commit()

    return user


def handle_invoice_payment_failed(
    db: Session,
    event: stripe.Event
) -> Optional[SaaSUser]:
    """
    Handle invoice.payment_failed webhook event.

    Marks subscription as past_due.
    """
    invoice = event.data.object
    subscription_id = invoice.subscription

    if not subscription_id:
        return None

    user = db.query(SaaSUser).filter(
        SaaSUser.stripe_subscription_id == subscription_id
    ).first()

    if not user:
        return None

    logger.warning(f"Invoice payment failed for user: {user.id}")

    user.subscription_status = "past_due"

    # Log event
    billing_event = SaaSBillingEvent(
        user_id=user.id,
        stripe_event_id=event.id,
        event_type=event.type,
        amount_cents=invoice.amount_due,
        currency=invoice.currency,
        status="failed",
        event_metadata={"invoice_id": invoice.id, "subscription_id": subscription_id}
    )
    db.add(billing_event)
    db.commit()

    return user
