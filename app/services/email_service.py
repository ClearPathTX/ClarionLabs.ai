"""Email service for sending notifications.

All transactional + notification emails are wrapped in a shared Clarion
shell so the brand mark, palette, typography, and footer stay consistent
across the surface. Helpers below are deliberately table-based to maximize
client compatibility (Outlook 365/desktop, Gmail mobile, Apple Mail).
"""
import hashlib
import smtplib
import time
from email.message import Message
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from email.mime.application import MIMEApplication
from typing import List, Optional, Tuple
from loguru import logger

from app.core.config import settings
from app.services.email_suppression import is_suppressed
from app.services.outbound_email_log import log_email_attempt
from app.services.email_rate_limit import check_email_quota
from app.services.email_sender import get_org_sender

# Boot-time visibility: the SES bounce/complaint -> SNS -> EmailSuppression
# pipeline only kicks in when outbound mail carries the
# X-SES-CONFIGURATION-SET header. Without it the webhook + suppression
# tables exist but receive nothing. Surface that loudly so it isn't a
# silent capability hole.
if not getattr(settings, "AWS_SES_CONFIGURATION_SET", None):
    logger.warning(
        "AWS_SES_CONFIGURATION_SET is unset — outbound mail will not be "
        "tagged for SES bounce/complaint events. EmailSuppression will not "
        "be populated automatically. Set this env var to a configured SES "
        "configuration set name to enable the pipeline."
    )

# Retry policy for transient SMTP failures (R1).
# 3 attempts total with backoff 0s, 1s, 3s. Caps total wall time at ~5s per
# send-after-retries so we don't stall a request handler beyond a normal
# slow-network budget. Retries only on transient classes (see _is_transient).
_RETRY_DELAYS = (0.0, 1.0, 3.0)


class EmailService:
    """Service for sending emails via SMTP."""

    # ---- Brand assets ----
    # Hosted via the same CloudFront distribution that serves the SPA
    # (Front_End_UI/clearpath-ui/public/brand/), so the URL is stable across
    # staging and prod and works in every email client. PNGs only — Outlook
    # desktop won't render SVG.
    BRAND_BASE_URL = "https://www.clarionlabs.ai/brand"
    # Light-surface variant (dark navy ink). Email always renders on a light
    # canvas, so the white-ink apple-touch-icon.png used for dark UI surfaces
    # would be near-invisible here.
    BRAND_MARK_URL = f"{BRAND_BASE_URL}/clarion-mark-light-180.png"

    # ---- Clarion design tokens (light mode) ----
    # Email always renders in light mode — most clients ignore prefers-color-scheme
    # and the dark-mode variant looks broken when only half the styles flip.
    CLARION_TEAL       = "#00c3b4"
    CLARION_TEAL_INK   = "#00302c"
    CLARION_TEAL_SOFT  = "#e6faf8"
    CLARION_TEAL_LINE  = "#9be3da"

    CLARION_INK        = "#0c1a2a"
    CLARION_INK_SOFT   = "#3d4a5c"
    CLARION_INK_MUTE   = "#7a8694"

    CLARION_CANVAS     = "#e8f1f6"
    CLARION_SURFACE    = "#ffffff"
    CLARION_SURFACE_2  = "#f4f8fb"
    CLARION_HAIRLINE   = "#dde7ef"

    CLARION_OK         = "#0e8c52"
    CLARION_OK_SOFT    = "#e1f4ea"
    CLARION_WARN       = "#b86a00"
    CLARION_WARN_SOFT  = "#fbf1de"
    CLARION_CRIT       = "#d61f1f"
    CLARION_CRIT_SOFT  = "#fbe5e5"

    FONT_STACK = (
        "'Inter', -apple-system, BlinkMacSystemFont, 'Segoe UI', "
        "system-ui, Roboto, 'Helvetica Neue', Arial, sans-serif"
    )

    def __init__(self):
        self.smtp_host = settings.SMTP_HOST
        self.smtp_port = settings.SMTP_PORT
        self.smtp_user = settings.SMTP_USER
        self.smtp_password = settings.SMTP_PASSWORD
        self.from_email = settings.FROM_EMAIL
        self.from_name = settings.FROM_NAME
        self.ses_configuration_set = settings.AWS_SES_CONFIGURATION_SET

    # =========================================================================
    # SMTP transport
    # =========================================================================

    def send_email(
        self,
        to_email: str,
        subject: str,
        body_html: str,
        body_text: Optional[str] = None,
        *,
        template_name: Optional[str] = None,
        organization_id: Optional[str] = None,
        user_id: Optional[int] = None,
    ) -> bool:
        """Send an email to a single recipient. Returns True on success.

        Keyword-only context fields (template_name / organization_id /
        user_id) are optional and threaded into the OutboundEmailLog row
        for auditing. organization_id also drives per-org sender resolution
        (R4) — when the org has a verified OrganizationEmailSettings row,
        outbound mail goes from that address instead of the env default.
        Existing callers continue to work without changes.
        """
        msg = MIMEMultipart('alternative')
        self._set_envelope(msg, subject, to_email, organization_id)
        if body_text:
            msg.attach(MIMEText(body_text, 'plain'))
        msg.attach(MIMEText(body_html, 'html'))

        return self._dispatch(
            msg=msg,
            to_email=to_email,
            subject=subject,
            template_name=template_name,
            has_attachment=False,
            body_sha256=hashlib.sha256(body_html.encode("utf-8", "replace")).hexdigest(),
            organization_id=organization_id,
            user_id=user_id,
        )

    def send_email_with_attachment(
        self,
        to_email: str,
        subject: str,
        body_html: str,
        body_text: Optional[str] = None,
        attachments: Optional[List[Tuple[str, bytes, str]]] = None,
        *,
        template_name: Optional[str] = None,
        organization_id: Optional[str] = None,
        user_id: Optional[int] = None,
    ) -> bool:
        """Send an email with optional file attachments.

        Args:
            attachments: List of (filename, file_bytes, content_type) tuples.
                         e.g. [("report.pdf", pdf_bytes, "application/pdf")]
        """
        msg = MIMEMultipart('mixed')
        self._set_envelope(msg, subject, to_email, organization_id)

        body_part = MIMEMultipart('alternative')
        if body_text:
            body_part.attach(MIMEText(body_text, 'plain'))
        body_part.attach(MIMEText(body_html, 'html'))
        msg.attach(body_part)

        for filename, file_bytes, content_type in (attachments or []):
            _, subtype = content_type.split('/', 1) if '/' in content_type else ('application', 'octet-stream')
            attachment = MIMEApplication(file_bytes, _subtype=subtype)
            attachment.add_header('Content-Disposition', 'attachment', filename=filename)
            msg.attach(attachment)

        return self._dispatch(
            msg=msg,
            to_email=to_email,
            subject=subject,
            template_name=template_name,
            has_attachment=bool(attachments),
            body_sha256=hashlib.sha256(body_html.encode("utf-8", "replace")).hexdigest(),
            organization_id=organization_id,
            user_id=user_id,
        )

    # =========================================================================
    # Internal: envelope assembly + dispatch with retry + logging
    # =========================================================================

    def _set_envelope(
        self,
        msg: Message,
        subject: str,
        to_email: str,
        organization_id: Optional[str] = None,
    ) -> None:
        """Populate the standard headers on a MIME message.

        From/From-Name resolution (R4): if organization_id is provided and
        the org has a verified OrganizationEmailSettings row, use it.
        Otherwise fall back to FROM_EMAIL / FROM_NAME from env.
        """
        msg['Subject'] = subject
        from_email, from_name, reply_to = get_org_sender(organization_id)
        msg['From'] = f"{from_name} <{from_email}>"
        if reply_to:
            msg['Reply-To'] = reply_to
        msg['To'] = to_email
        # Tag outbound mail so SES bounce/complaint events flow to our SNS
        # topic. No-op if the env var isn't set (warning logged at module load).
        if self.ses_configuration_set:
            msg['X-SES-CONFIGURATION-SET'] = self.ses_configuration_set

    @staticmethod
    def _is_transient(exc: BaseException) -> bool:
        """Return True if a send failure is worth retrying.

        Transient classes:
          * SMTPServerDisconnected — TLS/connection dropped mid-session
          * SMTPConnectError       — couldn't open the socket
          * SMTPHeloError          — server rejected EHLO (rare, retries cheap)
          * SMTPResponseException with 4xx code — SES rate-limit / temp defer
          * socket.timeout / OSError — connection-layer hiccup

        Non-transient (4xx-data, 5xx, auth, recipients refused) → return False
        so we don't pile retries onto a permanent failure.
        """
        if isinstance(exc, (
            smtplib.SMTPServerDisconnected,
            smtplib.SMTPConnectError,
            smtplib.SMTPHeloError,
            TimeoutError,
        )):
            return True
        if isinstance(exc, smtplib.SMTPResponseException):
            code = getattr(exc, "smtp_code", None) or 0
            return 400 <= code < 500
        if isinstance(exc, OSError) and not isinstance(exc, smtplib.SMTPException):
            return True
        return False

    def _dispatch(
        self,
        *,
        msg: Message,
        to_email: str,
        subject: str,
        template_name: Optional[str],
        has_attachment: bool,
        body_sha256: Optional[str],
        organization_id: Optional[str],
        user_id: Optional[int],
    ) -> bool:
        """Send a fully-built MIME message with retry + audit logging.

        Single funnel for every outbound send: suppression check, retry on
        transient SMTP errors, then write an OutboundEmailLog row with the
        outcome. Returns True on success, False on suppression or final
        failure. Never raises — callers (request handlers, Celery tasks,
        FastAPI BackgroundTasks) consume only a bool today.
        """
        # Audit-write wrapper: an exception inside log_email_attempt (e.g. an
        # import-time failure, or a mock raising in a test) must NEVER flip
        # the send result. The send already happened (or didn't); the log
        # row is best-effort observability. Bind the per-call invariants
        # (to_email, subject, body hash, soft pointers) once so call sites
        # only need to pass status/attempts/error.
        def _safe_log(*, status: str, attempts: int, error_message: Optional[str]) -> None:
            try:
                log_email_attempt(
                    to_email=to_email,
                    subject=subject,
                    template_name=template_name,
                    status=status,
                    attempts=attempts,
                    error_message=error_message,
                    has_attachment=has_attachment,
                    body_sha256=body_sha256,
                    organization_id=organization_id,
                    user_id=user_id,
                )
            except Exception as log_exc:  # pragma: no cover - defensive
                logger.error(f"OutboundEmailLog write raised, ignoring: {log_exc}")

        # Suppression — skip without attempting, log as 'suppressed'.
        if is_suppressed(to_email):
            logger.warning(f"Skipping send to {to_email}: address is on the suppression list")
            _safe_log(status="suppressed", attempts=0, error_message="recipient on suppression list")
            return False

        # Rate limit — defend SES sender reputation against storms.
        # Reuses the 'suppressed' status (with a distinct error_message) so
        # quota drops show up in audit queries alongside list-suppressed sends.
        quota_block = check_email_quota(to_email, organization_id)
        if quota_block:
            logger.warning(f"Skipping send to {to_email}: rate-limited ({quota_block})")
            _safe_log(status="suppressed", attempts=0, error_message=quota_block)
            return False

        last_error: Optional[BaseException] = None
        attempt_idx = 0
        for attempt_idx, delay in enumerate(_RETRY_DELAYS, start=1):
            if delay:
                time.sleep(delay)
            try:
                with smtplib.SMTP(self.smtp_host, self.smtp_port) as server:
                    server.starttls()
                    server.login(self.smtp_user, self.smtp_password)
                    server.send_message(msg)
                if attempt_idx == 1:
                    logger.info(f"Email sent to {to_email}: {subject}")
                else:
                    logger.info(f"Email sent to {to_email} on attempt {attempt_idx}: {subject}")
                _safe_log(status="sent", attempts=attempt_idx, error_message=None)
                return True
            except Exception as e:
                last_error = e
                if self._is_transient(e) and attempt_idx < len(_RETRY_DELAYS):
                    logger.warning(
                        f"Transient SMTP error sending to {to_email} (attempt {attempt_idx}/"
                        f"{len(_RETRY_DELAYS)}): {e}"
                    )
                    continue
                break

        logger.error(f"Failed to send email to {to_email}: {last_error}")
        _safe_log(
            status="failed",
            attempts=attempt_idx,
            error_message=str(last_error)[:1000] if last_error else "unknown error",
        )
        return False

    def send_bulk_email(
        self,
        to_emails: List[str],
        subject: str,
        body_html: str,
        body_text: Optional[str] = None,
    ) -> dict:
        """Iterate send_email per recipient. Returns success/failure counts."""
        results = {"success": 0, "failed": 0, "failed_emails": []}
        for email in to_emails:
            if self.send_email(email, subject, body_html, body_text):
                results["success"] += 1
            else:
                results["failed"] += 1
                results["failed_emails"].append(email)
        return results

    def send_bulk_email_branded(
        self,
        to_emails: List[str],
        subject: str,
        body_text: str,
        preheader: Optional[str] = None,
    ) -> dict:
        """Send a branded CRM email blast using the Clarion email chrome.

        Converts plain-text body to HTML, wraps it in the standard Clarion
        branded shell (logo, footer, palette), then dispatches via send_bulk_email.
        """
        # Convert newlines to <br> for basic paragraph formatting
        body_html_inner = (
            f'<div style="font-family:{self.FONT_STACK}; font-size:15px; '
            f'line-height:1.7; color:{self.CLARION_INK_SOFT};">'
            + body_text.replace("\n\n", f'</div><div style="font-family:{self.FONT_STACK}; font-size:15px; line-height:1.7; color:{self.CLARION_INK_SOFT}; margin-top:14px;">')
            .replace("\n", "<br>")
            + "</div>"
        )
        unsubscribe_footer = (
            f'<p style="margin:24px 0 0 0; font-family:{self.FONT_STACK}; '
            f'font-size:11px; color:{self.CLARION_INK_MUTE}; text-align:center;">'
            "You received this email from ClarionLabs. Reply with <em>unsubscribe</em> "
            "in the subject line to opt out of future emails."
            "</p>"
        )
        body_html = self._email_chrome(
            preheader=preheader or subject,
            body_html=body_html_inner + unsubscribe_footer,
        )
        return self.send_bulk_email(to_emails, subject, body_html, body_text)

    # =========================================================================
    # Branded chrome + reusable building blocks
    # =========================================================================

    @property
    def _frontend_url(self) -> str:
        from app.core.config import settings
        return settings.FRONTEND_URL

    def _email_chrome(self, preheader: str, body_html: str) -> str:
        """Wrap body content in the standard Clarion email shell.

        preheader: short summary shown next to the subject in the inbox preview;
                   hidden in the body so it doesn't visibly duplicate the H1.
        body_html: rendered content for the white surface card.
        """
        return f"""<!DOCTYPE html>
<html>
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>ClarionLabs</title>
</head>
<body style="margin:0; padding:0; background:{self.CLARION_CANVAS}; font-family:{self.FONT_STACK}; color:{self.CLARION_INK}; -webkit-font-smoothing:antialiased;">
  <!-- Inbox-preview line. Hidden in body. -->
  <div style="display:none; max-height:0; overflow:hidden; mso-hide:all;">
    {preheader}
  </div>
  <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="background:{self.CLARION_CANVAS}; padding:32px 16px;">
    <tr><td align="center">
      <table role="presentation" width="600" cellpadding="0" cellspacing="0" border="0" style="max-width:600px; background:{self.CLARION_SURFACE}; border:1px solid {self.CLARION_HAIRLINE}; border-radius:16px; overflow:hidden;">
        <!-- Header -->
        <tr><td style="padding:22px 32px; border-bottom:1px solid {self.CLARION_HAIRLINE}; background:{self.CLARION_SURFACE};">
          <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0">
            <tr>
              <td width="40" valign="middle" style="width:40px;">
                <img src="{self.BRAND_MARK_URL}" alt="" width="40" height="40" style="display:block; border:0; outline:none; text-decoration:none; border-radius:8px;" />
              </td>
              <td valign="middle" style="padding-left:14px;">
                <span style="font-family:{self.FONT_STACK}; font-size:18px; font-weight:700; letter-spacing:-0.01em; color:{self.CLARION_INK};">ClarionLabs</span>
              </td>
            </tr>
          </table>
        </td></tr>
        <!-- Body -->
        <tr><td style="padding:32px;">
          {body_html}
        </td></tr>
        <!-- Footer -->
        <tr><td style="padding:20px 32px; background:{self.CLARION_SURFACE_2}; border-top:1px solid {self.CLARION_HAIRLINE};">
          <p style="margin:0 0 8px 0; font-family:{self.FONT_STACK}; font-size:13px; font-weight:500; color:{self.CLARION_INK_SOFT}; line-height:1.5;">
            &mdash; The Clarion team
          </p>
          <p style="margin:0; font-family:{self.FONT_STACK}; font-size:11px; color:{self.CLARION_INK_MUTE}; line-height:1.6;">
            ClarionLabs &middot; AI-powered marketing analytics for behavioral health<br/>
            Need help? <a href="mailto:support@clarionlabs.ai" style="color:{self.CLARION_TEAL}; text-decoration:none;">support@clarionlabs.ai</a>
          </p>
        </td></tr>
      </table>
    </td></tr>
  </table>
</body>
</html>"""

    def _clarion_button(self, label: str, url: str, tone: str = "primary") -> str:
        """Render a centered CTA pill. tone: primary|crit|warn|ghost."""
        if tone == "crit":
            bg, ink, border = self.CLARION_CRIT, "#ffffff", self.CLARION_CRIT
        elif tone == "warn":
            bg, ink, border = self.CLARION_WARN, "#ffffff", self.CLARION_WARN
        elif tone == "ghost":
            bg, ink, border = self.CLARION_SURFACE, self.CLARION_TEAL, self.CLARION_TEAL_LINE
        else:  # primary
            bg, ink, border = self.CLARION_TEAL, "#ffffff", self.CLARION_TEAL
        return f"""
<table role="presentation" cellpadding="0" cellspacing="0" border="0" align="center" style="margin:24px auto;">
  <tr><td style="border-radius:10px; background:{bg}; border:1px solid {border};">
    <a href="{url}" style="display:inline-block; padding:14px 28px; font-family:{self.FONT_STACK}; font-size:14px; font-weight:600; letter-spacing:-0.005em; color:{ink}; text-decoration:none; border-radius:10px;">
      {label}
    </a>
  </td></tr>
</table>"""

    def _alert_box(self, message: str, tone: str = "info") -> str:
        """Colored callout. tone: info|ok|warn|crit."""
        if tone == "ok":
            bg, line, ink = self.CLARION_OK_SOFT, self.CLARION_OK, self.CLARION_INK
        elif tone == "warn":
            bg, line, ink = self.CLARION_WARN_SOFT, self.CLARION_WARN, self.CLARION_INK
        elif tone == "crit":
            bg, line, ink = self.CLARION_CRIT_SOFT, self.CLARION_CRIT, self.CLARION_INK
        else:  # info
            bg, line, ink = self.CLARION_TEAL_SOFT, self.CLARION_TEAL, self.CLARION_INK
        return f"""
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="margin:18px 0;">
  <tr><td style="background:{bg}; border-left:3px solid {line}; border-radius:8px; padding:14px 16px; font-family:{self.FONT_STACK}; font-size:14px; line-height:1.55; color:{ink};">
    {message}
  </td></tr>
</table>"""

    def _heading(self, text: str) -> str:
        return (
            f'<h1 style="margin:0 0 8px 0; font-family:{self.FONT_STACK}; '
            f'font-size:22px; font-weight:700; letter-spacing:-0.015em; color:{self.CLARION_INK};">{text}</h1>'
        )

    def _paragraph(self, text: str) -> str:
        return (
            f'<p style="margin:0 0 14px 0; font-family:{self.FONT_STACK}; '
            f'font-size:15px; line-height:1.6; color:{self.CLARION_INK_SOFT};">{text}</p>'
        )

    def _eyebrow(self, text: str) -> str:
        return (
            f'<p style="margin:0 0 8px 0; font-family:{self.FONT_STACK}; '
            f'font-size:11px; font-weight:700; letter-spacing:0.18em; '
            f'text-transform:uppercase; color:{self.CLARION_TEAL};">{text}</p>'
        )

    def _kpi_card(self, label: str, value: str, delta_html: str = "") -> str:
        return f"""
<td style="padding:6px;">
  <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="background:{self.CLARION_SURFACE_2}; border:1px solid {self.CLARION_HAIRLINE}; border-radius:10px;">
    <tr><td style="padding:14px 16px;">
      <div style="font-family:{self.FONT_STACK}; font-size:11px; font-weight:600; letter-spacing:0.08em; text-transform:uppercase; color:{self.CLARION_INK_MUTE};">{label}</div>
      <div style="font-family:{self.FONT_STACK}; font-size:22px; font-weight:700; letter-spacing:-0.01em; color:{self.CLARION_INK}; padding-top:4px;">{value}{delta_html}</div>
    </td></tr>
  </table>
</td>"""

    def _wow_delta(self, pct: Optional[float]) -> str:
        if pct is None:
            return ""
        color = self.CLARION_OK if pct >= 0 else self.CLARION_CRIT
        arrow = "&uarr;" if pct >= 0 else "&darr;"
        return (
            f'<span style="display:inline-block; margin-left:6px; '
            f'font-family:{self.FONT_STACK}; font-size:11px; font-weight:700; '
            f'color:{color}; vertical-align:middle;">{arrow} {abs(pct):.1f}%</span>'
        )

    # =========================================================================
    # Campaign alert
    # =========================================================================

    def send_campaign_alert_email(
        self,
        to_email: str,
        campaign_name: str,
        alert_type: str,
        threshold_value: float,
        current_value: float,
        comparison: str,
    ) -> bool:
        subject = f"Campaign Alert: {campaign_name} — {alert_type.upper()}"
        body = (
            self._eyebrow("Campaign alert")
            + self._heading(f"{campaign_name}")
            + self._paragraph(
                f"A campaign alert has been triggered for <strong>{campaign_name}</strong>. "
                "Review performance and take action if needed."
            )
            + f"""
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="margin:8px 0 18px 0;">
  <tr><td style="background:{self.CLARION_CRIT_SOFT}; border-left:3px solid {self.CLARION_CRIT}; border-radius:8px; padding:16px;">
    <div style="font-family:{self.FONT_STACK}; font-size:12px; font-weight:600; color:{self.CLARION_INK_MUTE}; text-transform:uppercase; letter-spacing:0.08em;">Alert details</div>
    <p style="margin:8px 0 4px 0; font-family:{self.FONT_STACK}; font-size:14px; color:{self.CLARION_INK};"><strong>Metric:</strong> {alert_type.replace('_', ' ').title()}</p>
    <p style="margin:0 0 4px 0; font-family:{self.FONT_STACK}; font-size:14px; color:{self.CLARION_INK};"><strong>Condition:</strong> {comparison} {threshold_value}</p>
    <p style="margin:0; font-family:{self.FONT_STACK}; font-size:20px; font-weight:700; color:{self.CLARION_CRIT};">Current: {current_value}</p>
  </td></tr>
</table>"""
            + self._clarion_button("View campaign performance", f"{self._frontend_url}/saas/dashboard")
            + self._paragraph(
                f'<span style="font-size:12px; color:{self.CLARION_INK_MUTE};">'
                f"You're receiving this email because you have campaign alerts enabled. "
                "Manage your notification preferences in your account settings.</span>"
            )
        )
        body_html = self._email_chrome(
            preheader=f"{alert_type} alert on {campaign_name}",
            body_html=body,
        )
        body_text = (
            f"Campaign Alert: {campaign_name}\n\n"
            f"Metric: {alert_type.replace('_', ' ').title()}\n"
            f"Condition: {comparison} {threshold_value}\n"
            f"Current: {current_value}\n\n"
            f"View at {self._frontend_url}/saas/dashboard\n"
        )
        return self.send_email(to_email, subject, body_html, body_text)

    # =========================================================================
    # Weekly digest
    # =========================================================================

    def send_weekly_digest_email(
        self,
        to_email: str,
        user_name: str,
        summary_data: dict,
    ) -> bool:
        subject = "Your Weekly Campaign Performance Digest"

        total_spend = summary_data.get('total_spend', 0)
        total_conversions = summary_data.get('total_conversions', 0)
        avg_roas = summary_data.get('avg_roas', 0)
        total_clicks = summary_data.get('total_clicks', 0)
        total_leads = summary_data.get('total_leads', 0)
        total_admits = summary_data.get('total_admits', 0)
        top_campaigns = summary_data.get('top_campaigns', [])
        digest_text = summary_data.get('digest_text', '')

        wow_spend = self._wow_delta(summary_data.get('wow_spend'))
        wow_conv = self._wow_delta(summary_data.get('wow_conversions'))
        wow_clicks = self._wow_delta(summary_data.get('wow_clicks'))

        # KPI grid (2 rows × 2 cells; each cell uses _kpi_card)
        kpi_grid = f"""
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="margin:8px -6px 16px -6px;">
  <tr>
    {self._kpi_card("Total spend", f"${total_spend:,.2f}", wow_spend)}
    {self._kpi_card("Conversions", f"{total_conversions:,.0f}", wow_conv)}
  </tr>
  <tr>
    {self._kpi_card("ROAS", f"{avg_roas:.2f}x")}
    {self._kpi_card("Clicks", f"{total_clicks:,}", wow_clicks)}
  </tr>
</table>"""

        # Leads block (only when present)
        leads_html = ""
        if total_leads > 0:
            leads_html = f"""
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="margin:0 -6px 16px -6px;">
  <tr>
    {self._kpi_card("New leads", f"{total_leads:,}")}
    {self._kpi_card("Admitted", f"{total_admits:,}")}
  </tr>
</table>"""

        # Top campaigns table
        campaigns_html = ""
        if top_campaigns:
            rows = ""
            for tc in top_campaigns:
                rows += f"""
<tr>
  <td style="padding:10px 12px; border-bottom:1px solid {self.CLARION_HAIRLINE}; font-family:{self.FONT_STACK}; font-size:13px; color:{self.CLARION_INK};">{tc['name']}</td>
  <td style="padding:10px 12px; border-bottom:1px solid {self.CLARION_HAIRLINE}; font-family:{self.FONT_STACK}; font-size:13px; color:{self.CLARION_INK}; text-align:right;">{tc['conversions']:.1f}</td>
  <td style="padding:10px 12px; border-bottom:1px solid {self.CLARION_HAIRLINE}; font-family:{self.FONT_STACK}; font-size:13px; color:{self.CLARION_INK}; text-align:right;">${tc['spend']:,.2f}</td>
</tr>"""
            campaigns_html = f"""
<div style="margin:18px 0 8px 0; font-family:{self.FONT_STACK}; font-size:11px; font-weight:700; letter-spacing:0.12em; text-transform:uppercase; color:{self.CLARION_INK_MUTE};">Top campaigns</div>
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="background:{self.CLARION_SURFACE}; border:1px solid {self.CLARION_HAIRLINE}; border-radius:10px; overflow:hidden;">
  <tr style="background:{self.CLARION_SURFACE_2};">
    <th style="padding:10px 12px; text-align:left; font-family:{self.FONT_STACK}; font-size:11px; font-weight:600; color:{self.CLARION_INK_MUTE}; text-transform:uppercase; letter-spacing:0.08em;">Campaign</th>
    <th style="padding:10px 12px; text-align:right; font-family:{self.FONT_STACK}; font-size:11px; font-weight:600; color:{self.CLARION_INK_MUTE}; text-transform:uppercase; letter-spacing:0.08em;">Conv.</th>
    <th style="padding:10px 12px; text-align:right; font-family:{self.FONT_STACK}; font-size:11px; font-weight:600; color:{self.CLARION_INK_MUTE}; text-transform:uppercase; letter-spacing:0.08em;">Spend</th>
  </tr>
  {rows}
</table>"""

        # AI analysis section
        analysis_html = ""
        if digest_text:
            formatted = digest_text.replace("## ", f'<h4 style="color:{self.CLARION_TEAL}; margin:14px 0 6px 0; font-family:{self.FONT_STACK}; font-size:14px;">')
            formatted = formatted.replace("\n- ", "\n<br/>&bull; ")
            analysis_html = f"""
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="margin:18px 0 8px 0;">
  <tr><td style="background:{self.CLARION_TEAL_SOFT}; border-left:3px solid {self.CLARION_TEAL}; border-radius:8px; padding:16px;">
    <div style="font-family:{self.FONT_STACK}; font-size:11px; font-weight:700; letter-spacing:0.12em; text-transform:uppercase; color:{self.CLARION_TEAL};">AI analysis</div>
    <div style="margin-top:6px; font-family:{self.FONT_STACK}; font-size:14px; color:{self.CLARION_INK}; line-height:1.7;">{formatted}</div>
  </td></tr>
</table>"""

        body = (
            self._eyebrow("Weekly digest")
            + self._heading(f"Hi {user_name},")
            + self._paragraph("Here's your campaign performance summary for the past 7 days.")
            + kpi_grid
            + leads_html
            + campaigns_html
            + analysis_html
            + self._clarion_button("View full dashboard", f"{self._frontend_url}/saas/dashboard")
            + f"""
<p style="margin:18px 0 0 0; font-family:{self.FONT_STACK}; font-size:12px; color:{self.CLARION_INK_MUTE}; text-align:center;">
  You're receiving this because weekly digests are enabled.
  <a href="{self._frontend_url}/saas/admin?tab=settings" style="color:{self.CLARION_TEAL}; text-decoration:none;">Manage preferences</a>
</p>"""
        )

        body_html = self._email_chrome(
            preheader=f"${total_spend:,.0f} spend, {total_conversions:.0f} conversions, {total_clicks:,} clicks this week",
            body_html=body,
        )
        body_text = (
            f"Weekly Performance Digest\n\n"
            f"Hi {user_name},\n\n"
            f"Total Spend: ${total_spend:,.2f}\n"
            f"Total Conversions: {total_conversions:,.0f}\n"
            f"ROAS: {avg_roas:.2f}x\n"
            f"Total Clicks: {total_clicks:,}\n"
            f"New Leads: {total_leads:,}\n"
            f"Admitted: {total_admits:,}\n\n"
            f"{digest_text}\n\n"
            f"View dashboard: {self._frontend_url}/saas/dashboard\n"
        )
        return self.send_email(to_email, subject, body_html, body_text)

    # =========================================================================
    # Email verification
    # =========================================================================

    def send_verification_email(
        self,
        to_email: str,
        verification_token: str,
        user_name: Optional[str] = None,
    ) -> bool:
        verification_url = f"{self._frontend_url}/verify-email?token={verification_token}"
        display_name = user_name or "there"
        subject = "Verify Your Email Address"

        body = (
            self._eyebrow("One quick step")
            + self._heading("Verify your email")
            + self._paragraph(f"Hi {display_name},")
            + self._paragraph(
                "Thanks for signing up for ClarionLabs. Click the button below to verify your email address."
            )
            + self._clarion_button("Verify email address", verification_url)
            + self._paragraph(
                f'Or copy and paste this link into your browser:<br/>'
                f'<a href="{verification_url}" style="color:{self.CLARION_TEAL}; word-break:break-all; font-size:13px;">{verification_url}</a>'
            )
            + self._alert_box(
                "If you didn't add this email address, you can safely ignore this message. "
                "This link will expire in 24 hours.",
                tone="info",
            )
        )
        body_html = self._email_chrome(
            preheader="Verify your email to activate your ClarionLabs account.",
            body_html=body,
        )
        body_text = (
            f"Verify Your Email Address\n\n"
            f"Hi {display_name},\n\n"
            f"Click this link to verify your email:\n{verification_url}\n\n"
            f"If you didn't add this email address, you can safely ignore this message.\n"
            f"This link expires in 24 hours.\n"
        )
        return self.send_email(to_email, subject, body_html, body_text)

    # =========================================================================
    # Password reset & change confirmation
    # =========================================================================

    def send_password_reset_email(
        self,
        to_email: str,
        user_name: str,
        reset_token: str,
    ) -> bool:
        reset_url = f"{self._frontend_url}/reset-password?token={reset_token}"
        subject = "Reset Your ClarionLabs Password"

        body = (
            self._eyebrow("Password reset")
            + self._heading("Reset your password")
            + self._paragraph(f"Hi {user_name},")
            + self._paragraph(
                "We received a request to reset your password. Click the button below to set a new one."
            )
            + self._clarion_button("Reset password", reset_url)
            + self._alert_box(
                "<strong>This link will expire in 1 hour.</strong> If you didn't request a reset, "
                "you can safely ignore this email.",
                tone="warn",
            )
            + self._paragraph(
                f'Or copy and paste this link into your browser:<br/>'
                f'<a href="{reset_url}" style="color:{self.CLARION_TEAL}; word-break:break-all; font-size:12px;">{reset_url}</a>'
            )
        )
        body_html = self._email_chrome(
            preheader="Reset your ClarionLabs password (link expires in 1 hour).",
            body_html=body,
        )
        body_text = (
            f"Password Reset Request\n\n"
            f"Hi {user_name},\n\n"
            f"Reset your password: {reset_url}\n\n"
            f"This link expires in 1 hour. If you didn't request this, you can ignore this email.\n"
        )
        return self.send_email(to_email, subject, body_html, body_text)

    def send_password_changed_email(
        self,
        to_email: str,
        user_name: Optional[str] = None,
    ) -> bool:
        subject = "Your ClarionLabs Password Was Changed"
        display_name = user_name or "there"

        body = (
            self._eyebrow("Confirmation")
            + self._heading("Password changed")
            + self._paragraph(f"Hi {display_name},")
            + self._alert_box("Your ClarionLabs password has been successfully changed.", tone="ok")
            + self._alert_box(
                "<strong>Didn't make this change?</strong> If you didn't reset your password, "
                "please contact support immediately at "
                f'<a href="mailto:support@clarionlabs.ai" style="color:{self.CLARION_TEAL}; text-decoration:none;">support@clarionlabs.ai</a>.',
                tone="warn",
            )
            + self._paragraph("You can now log in with your new password.")
        )
        body_html = self._email_chrome(
            preheader="Your ClarionLabs password was changed.",
            body_html=body,
        )
        body_text = (
            f"Password Changed Successfully\n\n"
            f"Hi {display_name},\n\n"
            f"Your ClarionLabs password has been changed.\n\n"
            f"If you didn't make this change, contact support@clarionlabs.ai immediately.\n"
        )
        return self.send_email(to_email, subject, body_html, body_text)

    # =========================================================================
    # Account lockout
    # =========================================================================

    def send_account_lockout_email(
        self,
        to_email: str,
        user_name: Optional[str] = None,
        ip_address: Optional[str] = None,
        lockout_duration_minutes: int = 1,
        lockout_number: int = 1,
    ) -> bool:
        """Notify user that their account has been locked from failed logins."""
        subject = "Security Alert: Your ClarionLabs Account Has Been Locked"
        display_name = user_name or "there"
        ip_info = f' from IP address <strong>{ip_address}</strong>' if ip_address else ''
        plural = "s" if lockout_duration_minutes != 1 else ""

        body = (
            self._eyebrow("Security alert")
            + self._heading("Account temporarily locked")
            + self._paragraph(f"Hi {display_name},")
            + self._alert_box(
                f"Your ClarionLabs account has been temporarily locked after multiple "
                f"failed login attempts{ip_info}.",
                tone="crit",
            )
            + f"""
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="margin:8px 0 18px 0;">
  <tr><td style="background:{self.CLARION_SURFACE_2}; border:1px solid {self.CLARION_HAIRLINE}; border-radius:8px; padding:14px 16px;">
    <div style="font-family:{self.FONT_STACK}; font-size:12px; font-weight:700; letter-spacing:0.08em; text-transform:uppercase; color:{self.CLARION_INK_MUTE};">Lockout details</div>
    <p style="margin:6px 0 0 0; font-family:{self.FONT_STACK}; font-size:14px; color:{self.CLARION_INK};">Duration: <strong>{lockout_duration_minutes} minute{plural}</strong></p>
    <p style="margin:0; font-family:{self.FONT_STACK}; font-size:14px; color:{self.CLARION_INK};">Lockout #{lockout_number} &mdash; repeated lockouts increase the duration.</p>
  </td></tr>
</table>"""
            + self._paragraph(
                "Your account will automatically unlock after the lockout period. "
                "If you need immediate access, contact your administrator."
            )
            + self._alert_box(
                "<strong>Wasn't you?</strong> If you didn't attempt to log in, someone may be "
                "trying to access your account. Change your password as soon as the lockout expires.",
                tone="warn",
            )
        )
        body_html = self._email_chrome(
            preheader=f"Your account is locked for {lockout_duration_minutes} minute{plural}.",
            body_html=body,
        )
        body_text = (
            f"Security Alert: Account Locked\n\n"
            f"Hi {display_name},\n\n"
            f"Your account is temporarily locked after multiple failed login attempts"
            f"{f' from IP {ip_address}' if ip_address else ''}.\n\n"
            f"Duration: {lockout_duration_minutes} minute{plural}\n"
            f"Lockout #{lockout_number}\n\n"
            f"If this wasn't you, change your password as soon as the lockout expires.\n"
        )
        return self.send_email(to_email, subject, body_html, body_text)

    # =========================================================================
    # Trial lifecycle
    # =========================================================================

    def send_trial_expiring_email(
        self,
        to_email: str,
        user_name: str,
        org_name: str,
        days_remaining: int,
    ) -> bool:
        plural = "s" if days_remaining != 1 else ""
        subject = f"Your ClarionLabs trial expires in {days_remaining} day{plural}"
        body = (
            self._eyebrow("Trial expiring soon")
            + self._heading(f"{days_remaining} day{plural} left on your trial")
            + self._paragraph(f"Hi {user_name},")
            + self._paragraph(
                f"Your ClarionLabs free trial for <strong>{org_name}</strong> expires "
                f"in <strong>{days_remaining} day{plural}</strong>. Upgrade to keep your "
                "campaigns optimized and your data flowing."
            )
            + self._clarion_button("Upgrade to Standard", f"{self._frontend_url}/saas/settings?tab=billing")
            + self._paragraph(
                f'<span style="font-size:13px; color:{self.CLARION_INK_MUTE};">'
                "After your trial ends, you'll have a 7-day grace period — "
                "full access for the first 3 days, then read-only for 4. After "
                "that, access is paused until billing is added.</span>"
            )
        )
        body_html = self._email_chrome(
            preheader=f"Your free trial for {org_name} ends in {days_remaining} day{plural}.",
            body_html=body,
        )
        return self.send_email(to_email, subject, body_html)

    def send_trial_expired_email(
        self,
        to_email: str,
        user_name: str,
        org_name: str,
    ) -> bool:
        subject = "Your ClarionLabs free trial has expired"
        body = (
            self._eyebrow("Trial ended")
            + self._heading("Your free trial has expired")
            + self._paragraph(f"Hi {user_name},")
            + self._paragraph(
                f"Your free trial for <strong>{org_name}</strong> has expired and the "
                "grace period has ended. Access is paused until billing is added. "
                "Your data is safe — adding billing restores everything immediately."
            )
            + self._clarion_button("Add billing", f"{self._frontend_url}/saas/settings?tab=billing")
        )
        body_html = self._email_chrome(
            preheader=f"Your trial for {org_name} has expired. Add billing to restore access.",
            body_html=body,
        )
        return self.send_email(to_email, subject, body_html)

    def send_trial_ending_tomorrow_email(
        self,
        to_email: str,
        user_name: str,
        org_name: str,
    ) -> bool:
        """Day-13 dunning — sent 1 day before `trial_ends_at`.

        Distinct from `send_trial_expiring_email` (the 3-day heads-up): this
        is the urgent last-call before the org enters the 7-day grace
        period. Copy emphasizes "tomorrow" to drive action.
        """
        subject = f"Last day of your ClarionLabs trial — {org_name}"
        body = (
            self._eyebrow("Trial ending tomorrow")
            + self._heading("Your trial ends tomorrow")
            + self._paragraph(f"Hi {user_name},")
            + self._paragraph(
                f"Your free trial for <strong>{org_name}</strong> ends tomorrow. "
                "Add billing now to keep your campaigns optimized without interruption."
            )
            + self._paragraph(
                f'<span style="font-size:13px; color:{self.CLARION_INK_MUTE};">'
                "If you don't add billing before your trial ends, your account moves "
                "into a 7-day grace period: full access for the first 3 days, "
                "read-only for the next 4. After that, access is paused until "
                "billing is added.</span>"
            )
            + self._clarion_button("Add billing", f"{self._frontend_url}/saas/settings?tab=billing")
        )
        body_html = self._email_chrome(
            preheader=f"Your free trial for {org_name} ends tomorrow.",
            body_html=body,
        )
        return self.send_email(to_email, subject, body_html)

    def send_grace_started_email(
        self,
        to_email: str,
        user_name: str,
        org_name: str,
        grace_days: int,
    ) -> bool:
        """Sent inline when an org transitions trialing -> grace_period.

        First message users get post-expiry. Goal is to make clear the
        account isn't broken — they have a soft-landing window — and to
        get them to billing before the next escalation.
        """
        subject = f"Your trial ended — {grace_days} days to add billing"
        body = (
            self._eyebrow("Trial ended — grace period")
            + self._heading(f"You have {grace_days} days to add billing")
            + self._paragraph(f"Hi {user_name},")
            + self._paragraph(
                f"Your free trial for <strong>{org_name}</strong> has ended. "
                f"You're now in a <strong>{grace_days}-day grace period</strong>: "
                "everything keeps working for the next 3 days, then read-only "
                f"for the remaining {max(grace_days - 3, 0)}. After that, the "
                "account is paused until billing is added."
            )
            + self._clarion_button("Add billing", f"{self._frontend_url}/saas/settings?tab=billing")
            + self._paragraph(
                f'<span style="font-size:13px; color:{self.CLARION_INK_MUTE};">'
                "Your data stays put throughout the grace period and after — "
                "adding billing at any time restores full access immediately.</span>"
            )
        )
        body_html = self._email_chrome(
            preheader=(
                f"Your trial for {org_name} ended. Add billing in the next "
                f"{grace_days} days to keep using Clarion."
            ),
            body_html=body,
        )
        return self.send_email(to_email, subject, body_html)

    def send_grace_final_warning_email(
        self,
        to_email: str,
        user_name: str,
        org_name: str,
        days_remaining: int,
    ) -> bool:
        """Day-4-of-grace dunning — sent 3 days before `grace_ends_at`.

        At this point the org is already in read-only and the next event
        is full lockout. Copy is the most urgent in the ladder.
        """
        plural = "s" if days_remaining != 1 else ""
        subject = f"Final warning — {days_remaining} day{plural} until lockout"
        body = (
            self._eyebrow("Final warning")
            + self._heading(f"{days_remaining} day{plural} until access locks")
            + self._paragraph(f"Hi {user_name},")
            + self._paragraph(
                f"Your grace period for <strong>{org_name}</strong> ends in "
                f"<strong>{days_remaining} day{plural}</strong>. Writes are "
                "already paused — after the deadline, dashboards, the Analyst, "
                "and any scheduled syncs are paused too until billing is added."
            )
            + self._clarion_button("Add billing now", f"{self._frontend_url}/saas/settings?tab=billing")
            + self._paragraph(
                f'<span style="font-size:13px; color:{self.CLARION_INK_MUTE};">'
                "Your data isn't deleted when access locks — adding billing "
                "later still restores everything. But scheduled syncs pause, "
                "so the longer you wait, the more catch-up there is.</span>"
            )
        )
        body_html = self._email_chrome(
            preheader=(
                f"Final warning: {days_remaining} day{plural} until "
                f"{org_name} locks. Add billing to avoid interruption."
            ),
            body_html=body,
        )
        return self.send_email(to_email, subject, body_html)

    # =========================================================================
    # Team invitation
    # =========================================================================

    def send_invitation_email(
        self,
        to_email: str,
        org_name: str,
        inviter_name: str,
        role: str,
        accept_url: str,
    ) -> bool:
        subject = f"You've been invited to join {org_name} on ClarionLabs"
        body = (
            self._eyebrow("Team invitation")
            + self._heading(f"Join {org_name}")
            + self._paragraph(f"Hi there,")
            + self._paragraph(
                f"<strong>{inviter_name}</strong> has invited you to join "
                f"<strong>{org_name}</strong> on ClarionLabs as a <strong>{role}</strong>."
            )
            + self._clarion_button("Accept invitation", accept_url)
            + self._paragraph(
                f'<span style="font-size:13px; color:{self.CLARION_INK_MUTE};">'
                "This invitation expires in 7 days. If you didn't expect this email, "
                "you can safely ignore it.</span>"
            )
        )
        body_html = self._email_chrome(
            preheader=f"{inviter_name} invited you to {org_name} as {role}.",
            body_html=body,
        )
        return self.send_email(to_email, subject, body_html)

    def send_ownership_transferred_to_new_owner(
        self,
        to_email: str,
        new_owner_name: str,
        previous_owner_name: str,
        previous_owner_email: str,
        org_name: str,
        workspace_url: str,
    ) -> bool:
        """Notify the new owner that they now have full control of the workspace.

        Sent immediately after `POST /saas/org/transfer-ownership` succeeds.
        The previous owner gets a separate confirmation via
        `send_ownership_transferred_to_previous_owner`.
        """
        subject = f"You're now the owner of {org_name} on ClarionLabs"
        body = (
            self._eyebrow("Ownership transferred")
            + self._heading(f"You're now the owner of {org_name}")
            + self._paragraph(f"Hi {new_owner_name},")
            + self._paragraph(
                f"<strong>{previous_owner_name}</strong> "
                f"(<a href=\"mailto:{previous_owner_email}\">{previous_owner_email}</a>) "
                f"just transferred ownership of <strong>{org_name}</strong> to you. "
                f"You now have full control of the workspace, including billing, "
                f"team management, and the danger-zone actions in settings."
            )
            + self._paragraph(
                "The previous owner has been demoted to an Admin in your place. "
                "They keep their access to the workspace; only their authority "
                "over ownership-level actions was reassigned to you."
            )
            + self._clarion_button("Open ClarionLabs", workspace_url)
            + self._paragraph(
                f'<span style="font-size:13px; color:{self.CLARION_INK_MUTE};">'
                "If this transfer was unexpected — for example, you didn't know "
                "this was happening — reply to this email immediately so we can "
                "investigate. The transfer is recorded in your workspace's "
                "immutable audit log.</span>"
            )
        )
        body_html = self._email_chrome(
            preheader=f"You are now the owner of {org_name}.",
            body_html=body,
        )
        return self.send_email(to_email, subject, body_html)

    def send_ownership_transferred_to_previous_owner(
        self,
        to_email: str,
        previous_owner_name: str,
        new_owner_name: str,
        new_owner_email: str,
        org_name: str,
    ) -> bool:
        """Confirmation receipt sent to the previous owner.

        Closes the loop on the action they just performed and gives them a
        breadcrumb if the transfer was actually unauthorized — they can
        contact support fast.
        """
        subject = f"Ownership of {org_name} transferred"
        body = (
            self._eyebrow("Confirmation")
            + self._heading(f"You transferred ownership of {org_name}")
            + self._paragraph(f"Hi {previous_owner_name},")
            + self._paragraph(
                f"This confirms that you just transferred ownership of "
                f"<strong>{org_name}</strong> to <strong>{new_owner_name}</strong> "
                f"(<a href=\"mailto:{new_owner_email}\">{new_owner_email}</a>). "
                f"Your role is now <strong>Admin</strong> — you keep your access "
                f"to the workspace, but ownership-level actions (billing, "
                f"deleting the workspace, transferring again) belong to the new "
                f"owner."
            )
            + self._paragraph(
                f'<span style="font-size:13px; color:{self.CLARION_INK_MUTE};">'
                "The transfer is logged in your workspace's immutable audit "
                "trail. If you did NOT initiate this transfer, contact "
                '<a href="mailto:support@clarionlabs.io">support@clarionlabs.io</a> '
                "immediately — we will roll the transfer back and lock the "
                "account pending investigation.</span>"
            )
        )
        body_html = self._email_chrome(
            preheader=f"You transferred {org_name} to {new_owner_name}.",
            body_html=body,
        )
        return self.send_email(to_email, subject, body_html)

    # =========================================================================
    # Onboarding drip — shared CTA wrapper
    # =========================================================================

    def _onboarding_email_wrapper(self, title: str, body_content: str) -> str:
        """Legacy entry point kept for callers; defers to the Clarion shell."""
        body = self._eyebrow("Get started") + self._heading(title) + body_content
        return self._email_chrome(preheader=title, body_html=body)

    def _onboarding_cta_button(self, label: str, url: str) -> str:
        return self._clarion_button(label, url)

    def send_welcome_email(
        self,
        to_email: str,
        user_name: str,
        org_name: str,
    ) -> bool:
        subject = "Welcome to ClarionLabs — Let's Get Started"
        display_name = user_name or "there"
        body_content = (
            self._paragraph(f"Hi {display_name},")
            + self._paragraph(
                f"Welcome to ClarionLabs. Your organization "
                f"<strong>{org_name}</strong> is set up and ready to go."
            )
            + self._paragraph("Here's what to do next:")
            + f"""
<ol style="margin:0 0 18px 0; padding-left:20px; font-family:{self.FONT_STACK}; font-size:15px; color:{self.CLARION_INK_SOFT}; line-height:2;">
  <li><strong>Connect a platform</strong> &mdash; Link Google Ads, Meta Ads, or GA4</li>
  <li><strong>Invite your team</strong> &mdash; Add colleagues to collaborate</li>
  <li><strong>Explore AI insights</strong> &mdash; Ask questions about your data</li>
</ol>"""
            + self._clarion_button("Go to your dashboard", f"{self._frontend_url}/saas/dashboard")
            + self._alert_box(
                "Your 14-day free trial is now active. You have full access to all features.",
                tone="info",
            )
            + self._paragraph("We're excited to have you on board.")
        )
        body_html = self._onboarding_email_wrapper("Welcome to ClarionLabs", body_content)
        return self.send_email(to_email, subject, body_html)

    def send_connect_platforms_email(
        self,
        to_email: str,
        user_name: str,
    ) -> bool:
        subject = "Connect Your First Platform in 2 Minutes"
        display_name = user_name or "there"
        body_content = (
            self._paragraph(f"Hi {display_name},")
            + self._paragraph(
                "The fastest way to unlock ClarionLabs is to connect your first "
                "advertising platform. It takes about 2 minutes."
            )
            + self._paragraph("We support:")
            + f"""
<ul style="margin:0 0 18px 0; padding-left:20px; font-family:{self.FONT_STACK}; font-size:15px; color:{self.CLARION_INK_SOFT}; line-height:2;">
  <li><strong>Google Ads</strong> &mdash; Campaign performance, search terms, conversions</li>
  <li><strong>Meta Ads</strong> &mdash; Facebook &amp; Instagram campaigns, creatives, audiences</li>
  <li><strong>Google Analytics 4</strong> &mdash; Website traffic and conversion data</li>
</ul>"""
            + self._paragraph("Once connected, your data starts syncing automatically — no manual uploads needed.")
            + self._clarion_button("Connect a platform", f"{self._frontend_url}/saas/connections")
        )
        body_html = self._onboarding_email_wrapper("Connect your data", body_content)
        return self.send_email(to_email, subject, body_html)

    def send_invite_team_email(
        self,
        to_email: str,
        user_name: str,
        org_name: str,
    ) -> bool:
        subject = "Your Team is Missing Out"
        display_name = user_name or "there"
        body_content = (
            self._paragraph(f"Hi {display_name},")
            + self._paragraph(
                f"ClarionLabs works best as a team tool. Invite your colleagues to "
                f"<strong>{org_name}</strong> so everyone can access the same insights."
            )
            + self._paragraph("Team members can:")
            + f"""
<ul style="margin:0 0 18px 0; padding-left:20px; font-family:{self.FONT_STACK}; font-size:15px; color:{self.CLARION_INK_SOFT}; line-height:2;">
  <li>Ask the AI Analyst questions about your campaigns</li>
  <li>View real-time performance dashboards</li>
  <li>Receive automated alerts and weekly digests</li>
</ul>"""
            + self._clarion_button("Invite team members", f"{self._frontend_url}/saas/admin?tab=team")
            + self._paragraph(
                f'<span style="font-size:13px; color:{self.CLARION_INK_MUTE};">'
                "You can add up to 10 team members on your current plan.</span>"
            )
        )
        body_html = self._onboarding_email_wrapper("Collaborate with your team", body_content)
        return self.send_email(to_email, subject, body_html)

    def send_first_insights_email(
        self,
        to_email: str,
        user_name: str,
    ) -> bool:
        subject = "Your First Insights Are Ready"
        display_name = user_name or "there"
        body_content = (
            self._paragraph(f"Hi {display_name},")
            + self._paragraph("Great news — your data has synced and your AI-powered insights are ready.")
            + self._paragraph("Try asking the AI Analyst things like:")
            + f"""
<ul style="margin:0 0 18px 0; padding-left:20px; font-family:{self.FONT_STACK}; font-size:15px; color:{self.CLARION_INK_SOFT}; line-height:2;">
  <li>"Which campaigns had the best ROAS this week?"</li>
  <li>"Show me my top converting search terms"</li>
  <li>"How is my spend trending month over month?"</li>
</ul>"""
            + self._paragraph("The more data that flows in, the smarter the insights get.")
            + self._clarion_button("Ask the AI Analyst", f"{self._frontend_url}/saas/analyst")
        )
        body_html = self._onboarding_email_wrapper("Your insights are ready", body_content)
        return self.send_email(to_email, subject, body_html)

    def send_power_features_email(
        self,
        to_email: str,
        user_name: str,
    ) -> bool:
        subject = "5 Things Most Users Miss"
        display_name = user_name or "there"
        body_content = (
            self._paragraph(f"Hi {display_name},")
            + self._paragraph(
                "You've been using ClarionLabs for a week — here are some features "
                "you might not have tried yet:"
            )
            + f"""
<ol style="margin:0 0 18px 0; padding-left:20px; font-family:{self.FONT_STACK}; font-size:15px; color:{self.CLARION_INK_SOFT}; line-height:2;">
  <li><strong>Weekly Digests</strong> &mdash; Automated performance summaries delivered every Monday</li>
  <li><strong>Campaign Alerts</strong> &mdash; Get notified when spend or conversions cross your thresholds</li>
  <li><strong>Cross-Platform Analysis</strong> &mdash; Compare Google Ads vs Meta Ads side by side</li>
  <li><strong>Natural Language Queries</strong> &mdash; Ask complex questions in plain English</li>
  <li><strong>BAA Compliance</strong> &mdash; HIPAA-compliant data handling with signed BAAs</li>
</ol>"""
            + self._clarion_button("Explore features", f"{self._frontend_url}/saas/dashboard")
        )
        body_html = self._onboarding_email_wrapper("Get more from ClarionLabs", body_content)
        return self.send_email(to_email, subject, body_html)

    def send_checkin_email(
        self,
        to_email: str,
        user_name: str,
        org_name: str,
    ) -> bool:
        subject = "How's It Going? We're Here to Help"
        display_name = user_name or "there"
        body_content = (
            self._paragraph(f"Hi {display_name},")
            + self._paragraph(
                f"You've had <strong>{org_name}</strong> on ClarionLabs for 10 days now. "
                "How's everything going?"
            )
            + self._paragraph(
                "If you have any questions about setup, features, or best practices &mdash; "
                "we're here to help. Just reply to this email and a real person will get back to you."
            )
            + self._paragraph("A few things to check on:")
            + f"""
<ul style="margin:0 0 18px 0; padding-left:20px; font-family:{self.FONT_STACK}; font-size:15px; color:{self.CLARION_INK_SOFT}; line-height:2;">
  <li>Are all your ad accounts connected and syncing?</li>
  <li>Have you tried the AI Analyst yet?</li>
  <li>Is your team set up with the right access levels?</li>
</ul>"""
            + self._clarion_button("View your dashboard", f"{self._frontend_url}/saas/dashboard")
            + self._paragraph(
                f'<span style="font-size:13px; color:{self.CLARION_INK_MUTE};">'
                "Your free trial has a few days left. Upgrade anytime to keep your data flowing.</span>"
            )
        )
        body_html = self._onboarding_email_wrapper("Quick check-in", body_content)
        return self.send_email(to_email, subject, body_html)

    # =========================================================================
    # GDPR/CCPA deletion lifecycle
    # =========================================================================

    def send_deletion_requested_email(
        self,
        to_email: str,
        user_name: Optional[str] = None,
        scheduled_date: Optional[str] = None,
    ) -> bool:
        subject = "ClarionLabs — Account Deletion Requested"
        display_name = user_name or "there"
        cancel_url = f"{self._frontend_url}/auth/cancel-deletion"

        body = (
            self._eyebrow("Account deletion")
            + self._heading("Deletion requested")
            + self._paragraph(f"Hi {display_name},")
            + self._alert_box(
                f"<strong>Your account is scheduled for deletion on {scheduled_date}.</strong><br/>"
                "All your data will be permanently removed after this date.",
                tone="warn",
            )
            + self._alert_box(
                f'<strong>Changed your mind?</strong> Cancel the request any time before '
                f'the scheduled date by <a href="{cancel_url}" style="color:{self.CLARION_TEAL}; text-decoration:none;">clicking here</a> '
                "or logging in and visiting your account settings.",
                tone="info",
            )
            + self._clarion_button("Cancel deletion", cancel_url, tone="ghost")
            + self._paragraph(
                "If you didn't request this deletion, please contact us immediately at "
                f'<a href="mailto:support@clarionlabs.ai" style="color:{self.CLARION_TEAL}; text-decoration:none;">support@clarionlabs.ai</a>.'
            )
        )
        body_html = self._email_chrome(
            preheader=f"Your account will be deleted on {scheduled_date}.",
            body_html=body,
        )
        body_text = (
            f"Account Deletion Requested\n\n"
            f"Hi {display_name},\n\n"
            f"Your account is scheduled for deletion on {scheduled_date}.\n\n"
            f"Cancel at: {cancel_url}\n\n"
            f"If you didn't request this, contact support@clarionlabs.ai immediately.\n"
        )
        return self.send_email(to_email, subject, body_html, body_text)

    def send_deletion_cancelled_email(
        self,
        to_email: str,
        user_name: Optional[str] = None,
    ) -> bool:
        subject = "ClarionLabs — Account Deletion Cancelled"
        display_name = user_name or "there"

        body = (
            self._eyebrow("Account deletion")
            + self._heading("Deletion cancelled")
            + self._paragraph(f"Hi {display_name},")
            + self._alert_box(
                "Your account deletion has been cancelled. Your account is fully active again.",
                tone="ok",
            )
            + self._paragraph("All your data remains intact. You can continue using ClarionLabs as normal.")
        )
        body_html = self._email_chrome(
            preheader="Your account is active again.",
            body_html=body,
        )
        body_text = (
            f"Account Deletion Cancelled\n\n"
            f"Hi {display_name},\n\n"
            f"Your account deletion has been cancelled. Your account is fully active.\n"
        )
        return self.send_email(to_email, subject, body_html, body_text)

    def send_deletion_reminder_email(
        self,
        to_email: str,
        user_name: Optional[str] = None,
        days_remaining: int = 7,
    ) -> bool:
        plural = "s" if days_remaining != 1 else ""
        subject = f"ClarionLabs — Account Deletion in {days_remaining} Day{plural}"
        display_name = user_name or "there"
        cancel_url = f"{self._frontend_url}/auth/cancel-deletion"

        body = (
            self._eyebrow("Reminder")
            + self._heading(f"Deletion in {days_remaining} day{plural}")
            + self._paragraph(f"Hi {display_name},")
            + self._alert_box(
                f"<strong>Your account will be permanently deleted in {days_remaining} day{plural}.</strong><br/>"
                "Once deleted, your data cannot be recovered.",
                tone="warn",
            )
            + self._paragraph(
                "If you'd like to keep your account, you can cancel the deletion below."
            )
            + self._clarion_button("Keep my account", cancel_url)
        )
        body_html = self._email_chrome(
            preheader=f"Your account will be deleted in {days_remaining} day{plural}.",
            body_html=body,
        )
        body_text = (
            f"Account Deletion Reminder\n\n"
            f"Hi {display_name},\n\n"
            f"Your account will be permanently deleted in {days_remaining} day{plural}.\n\n"
            f"Keep your account: {cancel_url}\n"
        )
        return self.send_email(to_email, subject, body_html, body_text)


# Singleton instance
email_service = EmailService()
