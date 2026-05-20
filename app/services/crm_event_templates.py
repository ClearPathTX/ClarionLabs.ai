"""Branded templates for CRM event emails (R6).

Before: notify_crm_event() built the email body inline with f-strings —
opaque, unbrandable, and no org-level customization without code deploy.

Now: this module owns the default templates per event_type, and orgs can
override per-event via the existing CRMEmailTemplate table with
template_type = f"event_{event_type}" (facility_name NULL = org default).

The defaults stay in Python (not the DB) so a brand-new org gets a
sensible email without a seed migration. The table override path means
adding/updating an org's email copy is a single INSERT/UPDATE, not a
code deploy.
"""
from __future__ import annotations

from typing import Optional, Tuple

from loguru import logger
from sqlalchemy.orm import Session

from app.models.sqlalchemy_models import CRMEmailTemplate

# ---------- Default branded HTML per event ---------------------------------
# Placeholder syntax matches CRMEmailTemplate / render_and_send_template:
# {{title}}, {{message}}, {{link}}, {{user_first_name}}, {{event_type}}.
# Body wrappers stay identical across events; only the headline/preheader
# varies — keeps consistency and lets all events share one design review.

_BASE_HTML = """<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="font-family:'Inter',-apple-system,'Segoe UI',sans-serif;color:#0c1a2a;">
  <tr><td>
    <p style="margin:0 0 12px 0;font-size:16px;font-weight:600;letter-spacing:-0.01em;">{{title}}</p>
    <p style="margin:0 0 18px 0;font-size:14px;line-height:1.55;color:#3d4a5c;">{{message}}</p>
    {{link_block}}
    <p style="margin:24px 0 0 0;font-size:12px;color:#7a8694;">
      You're receiving this because your CRM notification preferences include
      <code style="background:#f4f8fb;padding:1px 4px;border-radius:3px;">{{event_type}}</code>.
      Update at /saas/settings/notifications.
    </p>
  </td></tr>
</table>"""

_LINK_BLOCK = """<table role="presentation" cellpadding="0" cellspacing="0" border="0" align="left" style="margin:6px 0;">
  <tr><td style="border-radius:10px;background:#00c3b4;border:1px solid #00c3b4;">
    <a href="{{link}}" style="display:inline-block;padding:11px 20px;font-family:'Inter',-apple-system,sans-serif;font-size:13px;font-weight:600;color:#ffffff;text-decoration:none;border-radius:10px;">View in ClarionLabs</a>
  </td></tr>
</table>"""

# Per-event default subject lines. Keeping a small dict (not 40 entries) —
# events without a custom subject fall back to "ClarionLabs CRM: {title}".
_DEFAULT_SUBJECTS = {
    "lead_assigned":       "New lead assigned to you: {{title}}",
    "lead_status_changed": "Lead status update: {{title}}",
    "vob_sent":            "VOB sent: {{title}}",
    "vob_status_changed":  "VOB status update: {{title}}",
    "task_assigned":       "New task: {{title}}",
    "task_overdue":        "Overdue task: {{title}}",
    "lead_stale":          "Lead needs follow-up: {{title}}",
    "mention":             "You were mentioned: {{title}}",
    "messenger_message":   "New CRM message: {{title}}",
}


def _substitute(template: str, ctx: dict) -> str:
    """Tiny {{key}} substitution. Matches the existing render_template
    placeholder syntax, but operates on a flat dict rather than a
    CRMEnhancement row. Missing keys render as empty string — same forgiving
    behavior as render_template, prevents an absent placeholder from
    nuking an entire send."""
    out = template
    for key, value in ctx.items():
        out = out.replace(f"{{{{{key}}}}}", str(value or ""))
    return out


def render_crm_event_email(
    db: Session,
    org_id: Optional[str],
    event_type: str,
    *,
    title: str,
    message: str,
    link: Optional[str],
    user_first_name: Optional[str] = None,
) -> Tuple[str, str, str]:
    """Build (subject, body_html, body_text) for a CRM event email.

    Lookup order:
      1. Per-org CRMEmailTemplate row with template_type=f"event_{event_type}"
         and facility_name NULL — use its subject + body_html verbatim
         (after placeholder substitution).
      2. Default branded shell from this module.

    Plain-text body is always generated (used by SMTP multipart/alternative).
    """
    ctx = {
        "title": title,
        "message": message,
        "link": link or "",
        "link_block": _substitute(_LINK_BLOCK, {"link": link}) if link else "",
        "user_first_name": user_first_name or "there",
        "event_type": event_type,
    }

    # 1) Org-specific override?
    if org_id:
        try:
            override = db.query(CRMEmailTemplate).filter(
                CRMEmailTemplate.organization_id == org_id,
                CRMEmailTemplate.template_type == f"event_{event_type}",
                CRMEmailTemplate.facility_name == None,  # noqa: E711 - SQLAlchemy NULL comparison
                CRMEmailTemplate.is_active == True,      # noqa: E712
            ).first()
            if override:
                subject = _substitute(override.subject or _DEFAULT_SUBJECTS.get(event_type, "ClarionLabs CRM: {{title}}"), ctx)
                body_html = _substitute(override.body_html or _BASE_HTML, ctx)
                body_text = f"{message}\n\nView: {link}" if link else message
                return subject, body_html, body_text
        except Exception as e:
            # Don't let an override lookup failure kill the send — fall through.
            logger.warning(f"CRMEmailTemplate lookup failed for event_{event_type}: {e}")

    # 2) Default branded shell.
    subject_tmpl = _DEFAULT_SUBJECTS.get(event_type, "ClarionLabs CRM: {{title}}")
    subject = _substitute(subject_tmpl, ctx)
    body_html = _substitute(_BASE_HTML, ctx)
    body_text = f"{message}\n\nView: {link}" if link else message
    return subject, body_html, body_text
