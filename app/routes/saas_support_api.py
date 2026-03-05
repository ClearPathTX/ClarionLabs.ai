"""
SaaS Support & Help API

Endpoints for support contact forms and feature requests.
Sends emails via SMTP to the ClarionLabs support team.
"""
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from loguru import logger
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.core.tenant import TenantContext, get_tenant_context
from app.db.session import get_db
from app.services.email_service import email_service

router = APIRouter(prefix="/saas/support", tags=["SaaS Support"])


# =============================================================================
# Request Models
# =============================================================================

class ContactFormRequest(BaseModel):
    subject: str
    category: str
    description: str
    screenshot_url: Optional[str] = None


class FeatureRequestRequest(BaseModel):
    title: str
    description: str
    impact: str


# =============================================================================
# Endpoints
# =============================================================================

@router.post("/contact")
async def submit_contact_form(
    request: ContactFormRequest,
    ctx: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
):
    """Submit a support request via contact form."""
    user = ctx.user
    org = ctx.organization
    user_name = getattr(user, "full_name", None) or user.email

    subject = f"[Support] {request.subject} — {org.name}"

    screenshot_section = ""
    if request.screenshot_url:
        screenshot_section = (
            f'<p><strong>Screenshot:</strong> '
            f'<a href="{request.screenshot_url}">{request.screenshot_url}</a></p>'
        )

    body_html = f"""
    <div style="font-family: Arial, sans-serif; max-width: 600px; margin: 0 auto; padding: 20px;">
        <h2 style="color: #0891b2;">Support Request</h2>
        <table style="width: 100%; border-collapse: collapse;">
            <tr><td style="padding: 8px; font-weight: bold;">From:</td>
                <td style="padding: 8px;">{user_name} ({user.email})</td></tr>
            <tr><td style="padding: 8px; font-weight: bold;">Organization:</td>
                <td style="padding: 8px;">{org.name} ({org.id})</td></tr>
            <tr><td style="padding: 8px; font-weight: bold;">Category:</td>
                <td style="padding: 8px;">{request.category}</td></tr>
            <tr><td style="padding: 8px; font-weight: bold;">Subject:</td>
                <td style="padding: 8px;">{request.subject}</td></tr>
        </table>
        <hr style="border: 1px solid #e5e7eb; margin: 16px 0;">
        <div style="white-space: pre-wrap;">{request.description}</div>
        {screenshot_section}
    </div>
    """

    body_text = (
        f"Support Request from {user_name} ({user.email})\n"
        f"Organization: {org.name} ({org.id})\n"
        f"Category: {request.category}\n"
        f"Subject: {request.subject}\n\n"
        f"{request.description}\n\n"
        f"Screenshot: {request.screenshot_url or 'None'}"
    )

    success = email_service.send_email(
        to_email="support@clarionlabs.ai",
        subject=subject,
        body_html=body_html,
        body_text=body_text,
    )

    if not success:
        logger.error(f"Failed to send support email from user {user.id}")
        raise HTTPException(
            status_code=500,
            detail="Failed to send support request. Please try again.",
        )

    logger.info(f"Support request sent from user {user.id} org {org.id}: {request.subject}")
    return {"message": "Support request submitted successfully. We'll respond within 24 hours."}


@router.post("/feature-request")
async def submit_feature_request(
    request: FeatureRequestRequest,
    ctx: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
):
    """Submit a feature request."""
    user = ctx.user
    org = ctx.organization
    user_name = getattr(user, "full_name", None) or user.email

    subject = f"[Feature Request] {request.title} — {org.name}"

    body_html = f"""
    <div style="font-family: Arial, sans-serif; max-width: 600px; margin: 0 auto; padding: 20px;">
        <h2 style="color: #0891b2;">Feature Request</h2>
        <table style="width: 100%; border-collapse: collapse;">
            <tr><td style="padding: 8px; font-weight: bold;">From:</td>
                <td style="padding: 8px;">{user_name} ({user.email})</td></tr>
            <tr><td style="padding: 8px; font-weight: bold;">Organization:</td>
                <td style="padding: 8px;">{org.name} ({org.id})</td></tr>
            <tr><td style="padding: 8px; font-weight: bold;">Impact:</td>
                <td style="padding: 8px;">{request.impact}</td></tr>
        </table>
        <hr style="border: 1px solid #e5e7eb; margin: 16px 0;">
        <h3>{request.title}</h3>
        <div style="white-space: pre-wrap;">{request.description}</div>
    </div>
    """

    body_text = (
        f"Feature Request from {user_name} ({user.email})\n"
        f"Organization: {org.name} ({org.id})\n"
        f"Impact: {request.impact}\n"
        f"Title: {request.title}\n\n"
        f"{request.description}"
    )

    success = email_service.send_email(
        to_email="support@clarionlabs.ai",
        subject=subject,
        body_html=body_html,
        body_text=body_text,
    )

    if not success:
        logger.error(f"Failed to send feature request email from user {user.id}")
        raise HTTPException(
            status_code=500,
            detail="Failed to submit feature request. Please try again.",
        )

    logger.info(f"Feature request submitted from user {user.id} org {org.id}: {request.title}")
    return {"message": "Feature request submitted successfully. We review every request!"}
