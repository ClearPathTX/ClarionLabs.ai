"""Email service for sending notifications"""
import smtplib
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from typing import List, Optional
from loguru import logger

from app.core.config import settings
from app.services.email_suppression import is_suppressed


class EmailService:
    """Service for sending emails via SMTP"""

    def __init__(self):
        self.smtp_host = settings.SMTP_HOST
        self.smtp_port = settings.SMTP_PORT
        self.smtp_user = settings.SMTP_USER
        self.smtp_password = settings.SMTP_PASSWORD
        self.from_email = settings.FROM_EMAIL
        self.from_name = settings.FROM_NAME
        self.ses_configuration_set = settings.AWS_SES_CONFIGURATION_SET

    def send_email(
        self,
        to_email: str,
        subject: str,
        body_html: str,
        body_text: Optional[str] = None
    ) -> bool:
        """
        Send an email to a single recipient

        Args:
            to_email: Recipient email address
            subject: Email subject
            body_html: HTML body content
            body_text: Plain text body content (optional fallback)

        Returns:
            bool: True if email sent successfully, False otherwise
        """
        # Skip recipients SES has previously told us bounced or complained.
        # Continuing to send to them degrades sender reputation and risks
        # SES throttling/sandbox suspension.
        if is_suppressed(to_email):
            logger.warning(f"Skipping send to {to_email}: address is on the suppression list")
            return False

        try:
            msg = MIMEMultipart('alternative')
            msg['Subject'] = subject
            msg['From'] = f"{self.from_name} <{self.from_email}>"
            msg['To'] = to_email
            # Tag outbound mail with the SES Configuration Set so bounce/complaint
            # events flow to our SNS topic. No-op if the env var isn't set.
            if self.ses_configuration_set:
                msg['X-SES-CONFIGURATION-SET'] = self.ses_configuration_set

            # Add plain text part if provided
            if body_text:
                part1 = MIMEText(body_text, 'plain')
                msg.attach(part1)

            # Add HTML part
            part2 = MIMEText(body_html, 'html')
            msg.attach(part2)

            # Send email
            with smtplib.SMTP(self.smtp_host, self.smtp_port) as server:
                server.starttls()
                server.login(self.smtp_user, self.smtp_password)
                server.send_message(msg)

            logger.info(f"Email sent successfully to {to_email}: {subject}")
            return True

        except Exception as e:
            logger.error(f"Failed to send email to {to_email}: {str(e)}")
            return False

    def send_bulk_email(
        self,
        to_emails: List[str],
        subject: str,
        body_html: str,
        body_text: Optional[str] = None
    ) -> dict:
        """
        Send email to multiple recipients

        Args:
            to_emails: List of recipient email addresses
            subject: Email subject
            body_html: HTML body content
            body_text: Plain text body content (optional fallback)

        Returns:
            dict: {"success": int, "failed": int, "failed_emails": List[str]}
        """
        results = {"success": 0, "failed": 0, "failed_emails": []}

        for email in to_emails:
            if self.send_email(email, subject, body_html, body_text):
                results["success"] += 1
            else:
                results["failed"] += 1
                results["failed_emails"].append(email)

        return results

    def send_campaign_alert_email(
        self,
        to_email: str,
        campaign_name: str,
        alert_type: str,
        threshold_value: float,
        current_value: float,
        comparison: str
    ) -> bool:
        """
        Send a campaign alert notification email

        Args:
            to_email: Recipient email
            campaign_name: Name of the campaign
            alert_type: Type of alert (cost, conversions, etc.)
            threshold_value: The threshold that was exceeded
            current_value: The current metric value
            comparison: Comparison operator used

        Returns:
            bool: True if sent successfully
        """
        subject = f"Campaign Alert: {campaign_name} - {alert_type.upper()}"

        body_html = f"""
        <html>
            <head>
                <style>
                    body {{ font-family: Arial, sans-serif; line-height: 1.6; color: #333; }}
                    .container {{ max-width: 600px; margin: 0 auto; padding: 20px; }}
                    .header {{ background: linear-gradient(135deg, #667eea 0%, #06b6d4 100%);
                              color: white; padding: 20px; border-radius: 8px 8px 0 0; }}
                    .content {{ background: #f9fafb; padding: 20px; border-radius: 0 0 8px 8px; }}
                    .alert-box {{ background: #fee; border-left: 4px solid #ef4444; padding: 15px; margin: 20px 0; }}
                    .metric {{ font-size: 24px; font-weight: bold; color: #ef4444; }}
                    .footer {{ margin-top: 20px; padding-top: 20px; border-top: 1px solid #ddd;
                              font-size: 12px; color: #666; }}
                </style>
            </head>
            <body>
                <div class="container">
                    <div class="header">
                        <h1 style="margin: 0;">Campaign Alert</h1>
                    </div>
                    <div class="content">
                        <p>Hello,</p>
                        <p>A campaign alert has been triggered for <strong>{campaign_name}</strong>.</p>

                        <div class="alert-box">
                            <h3 style="margin-top: 0;">Alert Details</h3>
                            <p><strong>Metric:</strong> {alert_type.replace('_', ' ').title()}</p>
                            <p><strong>Condition:</strong> {comparison} {threshold_value}</p>
                            <p><strong>Current Value:</strong> <span class="metric">{current_value}</span></p>
                        </div>

                        <p>Please review your campaign performance and take appropriate action if needed.</p>

                        <p>
                            <a href="https://your-app-domain.com/analytics"
                               style="background: #667eea; color: white; padding: 12px 24px;
                                      text-decoration: none; border-radius: 6px; display: inline-block;">
                                View Campaign Performance
                            </a>
                        </p>

                        <div class="footer">
                            <p>You're receiving this email because you have campaign alerts enabled.</p>
                            <p>Manage your notification preferences in your account settings.</p>
                        </div>
                    </div>
                </div>
            </body>
        </html>
        """

        body_text = f"""
Campaign Alert: {campaign_name}

A campaign alert has been triggered.

Alert Details:
- Metric: {alert_type.replace('_', ' ').title()}
- Condition: {comparison} {threshold_value}
- Current Value: {current_value}

Please review your campaign performance and take appropriate action if needed.

You're receiving this email because you have campaign alerts enabled.
Manage your notification preferences in your account settings.
        """

        return self.send_email(to_email, subject, body_html, body_text)

    def send_weekly_digest_email(
        self,
        to_email: str,
        user_name: str,
        summary_data: dict
    ) -> bool:
        """Send weekly performance digest email with KPIs, WoW changes, top campaigns, and AI analysis."""
        subject = "Your Weekly Campaign Performance Digest"

        total_spend = summary_data.get('total_spend', 0)
        total_conversions = summary_data.get('total_conversions', 0)
        avg_roas = summary_data.get('avg_roas', 0)
        total_clicks = summary_data.get('total_clicks', 0)
        total_leads = summary_data.get('total_leads', 0)
        total_admits = summary_data.get('total_admits', 0)
        top_campaigns = summary_data.get('top_campaigns', [])
        digest_text = summary_data.get('digest_text', '')

        def _wow_badge(pct):
            if pct is None:
                return ""
            color = "#10b981" if pct >= 0 else "#ef4444"
            arrow = "\u2191" if pct >= 0 else "\u2193"
            return (f'<span style="font-size: 12px; color: {color}; '
                    f'font-weight: bold; margin-left: 6px;">'
                    f'{arrow} {abs(pct):.1f}%</span>')

        wow_spend = _wow_badge(summary_data.get('wow_spend'))
        wow_conv = _wow_badge(summary_data.get('wow_conversions'))
        wow_clicks = _wow_badge(summary_data.get('wow_clicks'))

        # Top campaigns rows
        campaigns_html = ""
        if top_campaigns:
            rows = ""
            for tc in top_campaigns:
                rows += f"""
                <tr>
                    <td style="padding: 8px 12px; border-bottom: 1px solid #e5e7eb; font-size: 13px;
                               color: #374151;">{tc['name']}</td>
                    <td style="padding: 8px 12px; border-bottom: 1px solid #e5e7eb; font-size: 13px;
                               color: #374151; text-align: right;">{tc['conversions']:.1f}</td>
                    <td style="padding: 8px 12px; border-bottom: 1px solid #e5e7eb; font-size: 13px;
                               color: #374151; text-align: right;">${tc['spend']:,.2f}</td>
                </tr>"""
            campaigns_html = f"""
            <div style="margin-top: 24px;">
                <h3 style="color: #374151; font-size: 14px; text-transform: uppercase;
                           letter-spacing: 0.5px; margin-bottom: 8px;">Top Campaigns</h3>
                <table style="width: 100%; border-collapse: collapse; background: white;
                              border-radius: 8px; overflow: hidden; box-shadow: 0 1px 3px rgba(0,0,0,0.08);">
                    <tr style="background: #f3f4f6;">
                        <th style="padding: 8px 12px; text-align: left; font-size: 11px;
                                   color: #6b7280; text-transform: uppercase;">Campaign</th>
                        <th style="padding: 8px 12px; text-align: right; font-size: 11px;
                                   color: #6b7280; text-transform: uppercase;">Conv.</th>
                        <th style="padding: 8px 12px; text-align: right; font-size: 11px;
                                   color: #6b7280; text-transform: uppercase;">Spend</th>
                    </tr>
                    {rows}
                </table>
            </div>"""

        # AI analysis section
        analysis_html = ""
        if digest_text:
            # Convert markdown-style headers/bullets to simple HTML
            formatted = digest_text.replace("## ", "<h4 style='color: #06b6d4; margin: 12px 0 6px;'>")
            formatted = formatted.replace("\n- ", "\n<br>\u2022 ")
            analysis_html = f"""
            <div style="margin-top: 24px; background: #f0f9ff; border-left: 4px solid #06b6d4;
                        padding: 16px; border-radius: 0 8px 8px 0;">
                <h3 style="color: #0891b2; font-size: 14px; margin: 0 0 8px 0;">AI Analysis</h3>
                <div style="font-size: 13px; color: #374151; line-height: 1.7;">{formatted}</div>
            </div>"""

        # Leads section
        leads_html = ""
        if total_leads > 0:
            leads_html = f"""
            <div style="margin-top: 16px; display: flex; gap: 12px;">
                <div style="flex: 1; background: white; border-radius: 8px; padding: 14px;
                            box-shadow: 0 1px 3px rgba(0,0,0,0.08); text-align: center;">
                    <div style="font-size: 11px; color: #6b7280; text-transform: uppercase;">New Leads</div>
                    <div style="font-size: 24px; font-weight: bold; color: #06b6d4;">{total_leads:,}</div>
                </div>
                <div style="flex: 1; background: white; border-radius: 8px; padding: 14px;
                            box-shadow: 0 1px 3px rgba(0,0,0,0.08); text-align: center;">
                    <div style="font-size: 11px; color: #6b7280; text-transform: uppercase;">Admitted</div>
                    <div style="font-size: 24px; font-weight: bold; color: #10b981;">{total_admits:,}</div>
                </div>
            </div>"""

        body_html = f"""
        <div style="font-family: Arial, sans-serif; max-width: 600px; margin: 0 auto; padding: 20px;">
            <div style="background: linear-gradient(135deg, #06b6d4, #3b82f6); color: white;
                        padding: 30px; border-radius: 8px 8px 0 0; text-align: center;">
                <h1 style="margin: 0; font-size: 22px;">Weekly Performance Digest</h1>
                <p style="margin: 5px 0 0 0; opacity: 0.9; font-size: 14px;">
                    Your campaign summary for the past 7 days
                </p>
            </div>
            <div style="background: #f9fafb; padding: 24px; border-radius: 0 0 8px 8px;">
                <p style="color: #374151;">Hi {user_name},</p>

                <!-- KPI Cards Grid -->
                <div style="display: flex; flex-wrap: wrap; gap: 12px; margin-top: 16px;">
                    <div style="flex: 1; min-width: 120px; background: white; border-radius: 8px;
                                padding: 14px; box-shadow: 0 1px 3px rgba(0,0,0,0.08);">
                        <div style="font-size: 11px; color: #6b7280; text-transform: uppercase;">Total Spend</div>
                        <div style="font-size: 24px; font-weight: bold; color: #06b6d4;">
                            ${total_spend:,.2f}{wow_spend}
                        </div>
                    </div>
                    <div style="flex: 1; min-width: 120px; background: white; border-radius: 8px;
                                padding: 14px; box-shadow: 0 1px 3px rgba(0,0,0,0.08);">
                        <div style="font-size: 11px; color: #6b7280; text-transform: uppercase;">Conversions</div>
                        <div style="font-size: 24px; font-weight: bold; color: #06b6d4;">
                            {total_conversions:,.0f}{wow_conv}
                        </div>
                    </div>
                    <div style="flex: 1; min-width: 120px; background: white; border-radius: 8px;
                                padding: 14px; box-shadow: 0 1px 3px rgba(0,0,0,0.08);">
                        <div style="font-size: 11px; color: #6b7280; text-transform: uppercase;">ROAS</div>
                        <div style="font-size: 24px; font-weight: bold; color: #06b6d4;">
                            {avg_roas:.2f}x
                        </div>
                    </div>
                    <div style="flex: 1; min-width: 120px; background: white; border-radius: 8px;
                                padding: 14px; box-shadow: 0 1px 3px rgba(0,0,0,0.08);">
                        <div style="font-size: 11px; color: #6b7280; text-transform: uppercase;">Clicks</div>
                        <div style="font-size: 24px; font-weight: bold; color: #06b6d4;">
                            {total_clicks:,}{wow_clicks}
                        </div>
                    </div>
                </div>

                {leads_html}
                {campaigns_html}
                {analysis_html}

                <div style="text-align: center; margin: 30px 0 10px 0;">
                    <a href="{self._frontend_url}/saas/dashboard"
                       style="background: linear-gradient(135deg, #06b6d4, #3b82f6); color: white;
                              padding: 14px 32px; border-radius: 8px; text-decoration: none;
                              font-weight: bold; display: inline-block;">
                        View Full Dashboard
                    </a>
                </div>

                <div style="margin-top: 24px; padding-top: 16px; border-top: 1px solid #e5e7eb;
                            font-size: 12px; color: #9ca3af; text-align: center;">
                    <p>ClarionLabs.AI \u2014 AI-Powered Marketing Analytics</p>
                    <p>You're receiving this because weekly digests are enabled.
                    <a href="{self._frontend_url}/saas/admin?tab=settings"
                       style="color: #06b6d4;">Manage preferences</a></p>
                </div>
            </div>
        </div>
        """

        body_text = f"""
Weekly Performance Digest

Hi {user_name},

Here's your weekly campaign performance summary:

Total Spend: ${total_spend:,.2f}
Total Conversions: {total_conversions:,.0f}
ROAS: {avg_roas:.2f}x
Total Clicks: {total_clicks:,}
New Leads: {total_leads:,}
Admitted: {total_admits:,}

{digest_text}

View full dashboard at: {self._frontend_url}/saas/dashboard

You're receiving this because weekly digests are enabled in your preferences.
        """

        return self.send_email(to_email, subject, body_html, body_text)

    def send_verification_email(
        self,
        to_email: str,
        verification_token: str,
        user_name: str = None
    ) -> bool:
        """
        Send email verification link for SaaS user registration

        Args:
            to_email: Email to verify
            verification_token: Verification token
            user_name: User's name for personalization (optional)

        Returns:
            bool: True if sent successfully
        """
        frontend_url = getattr(settings, 'FRONTEND_URL', 'https://www.clarionlabs.ai')
        verification_url = f"{frontend_url}/verify-email?token={verification_token}"
        display_name = user_name or "there"
        subject = "Verify Your Email Address"

        body_html = f"""
        <html>
            <head>
                <style>
                    body {{ font-family: Arial, sans-serif; line-height: 1.6; color: #333; }}
                    .container {{ max-width: 600px; margin: 0 auto; padding: 20px; }}
                    .header {{ background: linear-gradient(135deg, #667eea 0%, #06b6d4 100%);
                              color: white; padding: 20px; border-radius: 8px 8px 0 0; text-align: center; }}
                    .content {{ background: #f9fafb; padding: 30px; border-radius: 0 0 8px 8px; }}
                    .button {{ background: #667eea; color: white; padding: 14px 28px;
                              text-decoration: none; border-radius: 6px; display: inline-block;
                              font-weight: bold; }}
                    .footer {{ margin-top: 20px; padding-top: 20px; border-top: 1px solid #ddd;
                              font-size: 12px; color: #666; }}
                </style>
            </head>
            <body>
                <div class="container">
                    <div class="header">
                        <h1 style="margin: 0;">Verify Your Email</h1>
                    </div>
                    <div class="content">
                        <p>Hi {display_name},</p>
                        <p>Thank you for signing up for ClarionLabs.AI! Please click the button below to verify your email address:</p>

                        <p style="text-align: center; margin: 30px 0;">
                            <a href="{verification_url}" class="button">Verify Email Address</a>
                        </p>

                        <p>Or copy and paste this link into your browser:</p>
                        <p style="word-break: break-all; color: #667eea;">{verification_url}</p>

                        <div class="footer">
                            <p>If you didn't add this email address, you can safely ignore this message.</p>
                            <p>This verification link will expire in 24 hours.</p>
                        </div>
                    </div>
                </div>
            </body>
        </html>
        """

        body_text = f"""
Verify Your Email Address

Thank you for adding this email address to your ClearPath account!

Please verify your email by clicking this link:
{verification_url}

If you didn't add this email address, you can safely ignore this message.
This verification link will expire in 24 hours.
        """

        return self.send_email(to_email, subject, body_html, body_text)

    def send_password_reset_email(
        self,
        to_email: str,
        user_name: str,
        reset_token: str
    ) -> bool:
        """
        Send password reset link email

        Args:
            to_email: User's email address
            user_name: User's display name
            reset_token: JWT token for password reset

        Returns:
            bool: True if sent successfully
        """
        frontend_url = getattr(settings, 'FRONTEND_URL', 'https://www.clarionlabs.ai')
        reset_url = f"{frontend_url}/reset-password?token={reset_token}"

        subject = "Reset Your ClarionLabs.AI Password"

        body_html = f"""
        <html>
            <head>
                <style>
                    body {{ font-family: Arial, sans-serif; line-height: 1.6; color: #333; }}
                    .container {{ max-width: 600px; margin: 0 auto; padding: 20px; }}
                    .header {{ background: linear-gradient(135deg, #667eea 0%, #06b6d4 100%);
                              color: white; padding: 30px; border-radius: 8px 8px 0 0; text-align: center; }}
                    .content {{ background: #f9fafb; padding: 30px; border-radius: 0 0 8px 8px; }}
                    .button {{ background: linear-gradient(135deg, #667eea 0%, #06b6d4 100%);
                              color: white; padding: 14px 28px;
                              text-decoration: none; border-radius: 6px; display: inline-block;
                              font-weight: bold; }}
                    .footer {{ margin-top: 20px; padding-top: 20px; border-top: 1px solid #ddd;
                              font-size: 12px; color: #666; }}
                    .warning {{ background: #fef3cd; border-left: 4px solid #ffc107;
                               padding: 12px; margin: 20px 0; font-size: 14px; }}
                </style>
            </head>
            <body>
                <div class="container">
                    <div class="header">
                        <h1 style="margin: 0;">Password Reset Request</h1>
                    </div>
                    <div class="content">
                        <p>Hi {user_name},</p>
                        <p>We received a request to reset your ClarionLabs.AI password. Click the button below to create a new password:</p>

                        <p style="text-align: center; margin: 30px 0;">
                            <a href="{reset_url}" class="button">Reset Password</a>
                        </p>

                        <div class="warning">
                            <strong>This link will expire in 1 hour.</strong><br>
                            If you didn't request this password reset, you can safely ignore this email.
                        </div>

                        <p>Or copy and paste this link into your browser:</p>
                        <p style="word-break: break-all; color: #667eea; font-size: 12px;">{reset_url}</p>

                        <div class="footer">
                            <p>This is an automated message from ClarionLabs.AI</p>
                            <p>If you're having trouble, contact support@clarionlabs.ai</p>
                        </div>
                    </div>
                </div>
            </body>
        </html>
        """

        body_text = f"""
Password Reset Request

Hi {user_name},

We received a request to reset your ClarionLabs.AI password.

Click this link to reset your password:
{reset_url}

This link will expire in 1 hour.

If you didn't request this password reset, you can safely ignore this email.

- The ClarionLabs.AI Team
        """

        return self.send_email(to_email, subject, body_html, body_text)

    def send_password_changed_email(
        self,
        to_email: str,
        user_name: Optional[str] = None
    ) -> bool:
        """
        Send confirmation that password was changed

        Args:
            to_email: User's email address
            user_name: User's display name (optional)

        Returns:
            bool: True if sent successfully
        """
        subject = "Your ClarionLabs.AI Password Was Changed"
        display_name = user_name or "there"

        body_html = f"""
        <html>
            <head>
                <style>
                    body {{ font-family: Arial, sans-serif; line-height: 1.6; color: #333; }}
                    .container {{ max-width: 600px; margin: 0 auto; padding: 20px; }}
                    .header {{ background: linear-gradient(135deg, #667eea 0%, #06b6d4 100%);
                              color: white; padding: 30px; border-radius: 8px 8px 0 0; text-align: center; }}
                    .content {{ background: #f9fafb; padding: 30px; border-radius: 0 0 8px 8px; }}
                    .success {{ background: #d4edda; border-left: 4px solid #28a745;
                               padding: 12px; margin: 20px 0; }}
                    .warning {{ background: #fef3cd; border-left: 4px solid #ffc107;
                               padding: 12px; margin: 20px 0; font-size: 14px; }}
                </style>
            </head>
            <body>
                <div class="container">
                    <div class="header">
                        <h1 style="margin: 0;">Password Changed</h1>
                    </div>
                    <div class="content">
                        <p>Hi {display_name},</p>

                        <div class="success">
                            Your ClarionLabs.AI password has been successfully changed.
                        </div>

                        <div class="warning">
                            <strong>Didn't make this change?</strong><br>
                            If you didn't reset your password, please contact our support team immediately at support@clarionlabs.ai
                        </div>

                        <p>You can now log in with your new password.</p>
                    </div>
                </div>
            </body>
        </html>
        """

        body_text = f"""
Password Changed Successfully

Hi {display_name},

Your ClarionLabs.AI password has been successfully changed.

If you didn't make this change, please contact support immediately at support@clarionlabs.ai

You can now log in with your new password.

- The ClarionLabs.AI Team
        """

        return self.send_email(to_email, subject, body_html, body_text)

    def send_account_lockout_email(
        self,
        to_email: str,
        user_name: Optional[str] = None,
        lockout_minutes: int = 1,
        ip_address: Optional[str] = None,
    ) -> bool:
        """Send notification that account has been temporarily locked."""
        subject = "ClarionLabs.AI — Account Temporarily Locked"
        display_name = user_name or "there"
        ip_info = f" from IP address {ip_address}" if ip_address else ""

        body_html = f"""
        <html>
            <head>
                <style>
                    body {{ font-family: Arial, sans-serif; line-height: 1.6; color: #333; }}
                    .container {{ max-width: 600px; margin: 0 auto; padding: 20px; }}
                    .header {{ background: linear-gradient(135deg, #ef4444 0%, #f59e0b 100%);
                              color: white; padding: 30px; border-radius: 8px 8px 0 0; text-align: center; }}
                    .content {{ background: #f9fafb; padding: 30px; border-radius: 0 0 8px 8px; }}
                    .warning {{ background: #fef3cd; border-left: 4px solid #ffc107;
                               padding: 12px; margin: 20px 0; }}
                    .info {{ background: #d1ecf1; border-left: 4px solid #17a2b8;
                            padding: 12px; margin: 20px 0; font-size: 14px; }}
                </style>
            </head>
            <body>
                <div class="container">
                    <div class="header">
                        <h1 style="margin: 0;">Account Temporarily Locked</h1>
                    </div>
                    <div class="content">
                        <p>Hi {display_name},</p>
                        <div class="warning">
                            Your ClarionLabs.AI account has been temporarily locked due to
                            multiple failed login attempts{ip_info}.
                        </div>
                        <p>Your account will automatically unlock in
                        <strong>{lockout_minutes} minute{'s' if lockout_minutes != 1 else ''}</strong>.</p>
                        <div class="info">
                            <strong>What to do:</strong><br>
                            &bull; Wait for the lockout to expire, then try again<br>
                            &bull; If you forgot your password, use the "Forgot Password" link on the login page<br>
                            &bull; If this wasn't you, contact your administrator or support@clarionlabs.ai
                        </div>
                    </div>
                </div>
            </body>
        </html>
        """

        body_text = f"""Account Temporarily Locked

Hi {display_name},

Your ClarionLabs.AI account has been temporarily locked due to multiple failed login attempts{ip_info}.

Your account will automatically unlock in {lockout_minutes} minute{'s' if lockout_minutes != 1 else ''}.

What to do:
- Wait for the lockout to expire, then try again
- If you forgot your password, use the "Forgot Password" link on the login page
- If this wasn't you, contact your administrator or support@clarionlabs.ai

- The ClarionLabs.AI Team
        """

        return self.send_email(to_email, subject, body_html, body_text)

    def send_trial_expiring_email(
        self,
        to_email: str,
        user_name: str,
        org_name: str,
        days_remaining: int
    ) -> bool:
        """Send trial expiration warning email."""
        subject = f"Your ClarionLabs.AI trial expires in {days_remaining} day{'s' if days_remaining != 1 else ''}"
        body_html = f"""
        <div style="font-family: Arial, sans-serif; max-width: 600px; margin: 0 auto; padding: 20px;">
            <h2 style="color: #0891b2;">Your Free Trial is Ending Soon</h2>
            <p>Hi {user_name},</p>
            <p>Your ClarionLabs.AI free trial for <strong>{org_name}</strong> expires in
            <strong>{days_remaining} day{'s' if days_remaining != 1 else ''}</strong>.</p>
            <p>To keep your campaigns optimized and your data flowing, upgrade to the Standard plan today.</p>
            <div style="text-align: center; margin: 30px 0;">
                <a href="{self._frontend_url}/saas/admin?tab=billing"
                   style="background: linear-gradient(135deg, #06b6d4, #3b82f6); color: white;
                          padding: 14px 32px; border-radius: 8px; text-decoration: none;
                          font-weight: bold; display: inline-block;">
                    Upgrade Now — $500/mo
                </a>
            </div>
            <p style="color: #6b7280; font-size: 14px;">
                After your trial ends, you'll still be able to view your data but won't be able to
                create or modify records until you upgrade.
            </p>
            <p>- The ClarionLabs.AI Team</p>
        </div>
        """
        return self.send_email(to_email, subject, body_html)

    def send_trial_expired_email(
        self,
        to_email: str,
        user_name: str,
        org_name: str,
    ) -> bool:
        """Send trial expired notification email."""
        subject = "Your ClarionLabs.AI free trial has expired"
        body_html = f"""
        <div style="font-family: Arial, sans-serif; max-width: 600px; margin: 0 auto; padding: 20px;">
            <h2 style="color: #ef4444;">Your Free Trial Has Expired</h2>
            <p>Hi {user_name},</p>
            <p>Your ClarionLabs.AI free trial for <strong>{org_name}</strong> has expired.</p>
            <p>Your data is safe — you can still log in and view everything. However, creating or
            modifying records is paused until you upgrade.</p>
            <div style="text-align: center; margin: 30px 0;">
                <a href="{self._frontend_url}/saas/admin?tab=billing"
                   style="background: linear-gradient(135deg, #06b6d4, #3b82f6); color: white;
                          padding: 14px 32px; border-radius: 8px; text-decoration: none;
                          font-weight: bold; display: inline-block;">
                    Upgrade Now — $500/mo
                </a>
            </div>
            <p>- The ClarionLabs.AI Team</p>
        </div>
        """
        return self.send_email(to_email, subject, body_html)

    def send_invitation_email(
        self,
        to_email: str,
        org_name: str,
        inviter_name: str,
        role: str,
        accept_url: str,
    ) -> bool:
        """Send team invitation email."""
        subject = f"You've been invited to join {org_name} on ClarionLabs.AI"
        body_html = f"""
        <div style="font-family: Arial, sans-serif; max-width: 600px; margin: 0 auto; padding: 20px;">
            <h2 style="color: #0891b2;">You're Invited!</h2>
            <p>Hi there,</p>
            <p><strong>{inviter_name}</strong> has invited you to join <strong>{org_name}</strong>
            on ClarionLabs.AI as a <strong>{role}</strong>.</p>
            <div style="text-align: center; margin: 30px 0;">
                <a href="{accept_url}"
                   style="background: linear-gradient(135deg, #06b6d4, #3b82f6); color: white;
                          padding: 14px 32px; border-radius: 8px; text-decoration: none;
                          font-weight: bold; display: inline-block;">
                    Accept Invitation
                </a>
            </div>
            <p style="color: #6b7280; font-size: 14px;">
                This invitation expires in 7 days. If you didn't expect this email, you can ignore it.
            </p>
            <p>- The ClarionLabs.AI Team</p>
        </div>
        """
        return self.send_email(to_email, subject, body_html)

    @property
    def _frontend_url(self) -> str:
        """Get frontend URL from settings."""
        from app.core.config import settings
        return settings.FRONTEND_URL

    def _onboarding_email_wrapper(self, title: str, body_content: str) -> str:
        """Wrap onboarding email body content in the standard template."""
        return f"""
        <div style="font-family: Arial, sans-serif; max-width: 600px; margin: 0 auto; padding: 20px;">
            <div style="background: linear-gradient(135deg, #06b6d4, #3b82f6); color: white;
                        padding: 30px; border-radius: 8px 8px 0 0; text-align: center;">
                <h1 style="margin: 0; font-size: 22px;">{title}</h1>
            </div>
            <div style="background: #f9fafb; padding: 30px; border-radius: 0 0 8px 8px;">
                {body_content}
                <div style="margin-top: 30px; padding-top: 20px; border-top: 1px solid #e5e7eb;
                            font-size: 12px; color: #9ca3af; text-align: center;">
                    <p>ClarionLabs.AI — AI-Powered Marketing Analytics</p>
                    <p>Questions? Reply to this email or reach us at support@clarionlabs.ai</p>
                </div>
            </div>
        </div>
        """

    def _onboarding_cta_button(self, label: str, url: str) -> str:
        """Generate a styled CTA button for onboarding emails."""
        return f"""
        <div style="text-align: center; margin: 30px 0;">
            <a href="{url}"
               style="background: linear-gradient(135deg, #06b6d4, #3b82f6); color: white;
                      padding: 14px 32px; border-radius: 8px; text-decoration: none;
                      font-weight: bold; display: inline-block;">
                {label}
            </a>
        </div>
        """

    def send_welcome_email(
        self,
        to_email: str,
        user_name: str,
        org_name: str,
    ) -> bool:
        """Day 0: Welcome email sent immediately after registration."""
        subject = "Welcome to ClarionLabs.AI \u2014 Let's Get Started"
        display_name = user_name or "there"
        body = f"""
            <p>Hi {display_name},</p>
            <p>Welcome to ClarionLabs.AI! Your organization <strong>{org_name}</strong> is set up
            and ready to go.</p>
            <p>Here's what to do next:</p>
            <ol style="color: #374151; line-height: 2;">
                <li><strong>Connect a platform</strong> \u2014 Link Google Ads, Meta Ads, or GA4</li>
                <li><strong>Invite your team</strong> \u2014 Add colleagues to collaborate</li>
                <li><strong>Explore AI insights</strong> \u2014 Ask questions about your data</li>
            </ol>
            {self._onboarding_cta_button("Go to Your Dashboard", f"{self._frontend_url}/saas/dashboard")}
            <p style="color: #6b7280; font-size: 14px;">
                Your 14-day free trial is now active. You have full access to all features.
            </p>
            <p>We're excited to have you on board!</p>
            <p>\u2014 The ClarionLabs.AI Team</p>
        """
        body_html = self._onboarding_email_wrapper("Welcome to ClarionLabs.AI", body)
        return self.send_email(to_email, subject, body_html)

    def send_connect_platforms_email(
        self,
        to_email: str,
        user_name: str,
    ) -> bool:
        """Day 1: Nudge to connect their first ad platform."""
        subject = "Connect Your First Platform in 2 Minutes"
        display_name = user_name or "there"
        body = f"""
            <p>Hi {display_name},</p>
            <p>The fastest way to unlock ClarionLabs.AI is to connect your first advertising platform.
            It takes about 2 minutes.</p>
            <p>We support:</p>
            <ul style="color: #374151; line-height: 2;">
                <li><strong>Google Ads</strong> \u2014 Campaign performance, search terms, conversions</li>
                <li><strong>Meta Ads</strong> \u2014 Facebook & Instagram campaigns, creatives, audiences</li>
                <li><strong>Google Analytics 4</strong> \u2014 Website traffic and conversion data</li>
            </ul>
            <p>Once connected, your data starts syncing automatically \u2014 no manual uploads needed.</p>
            {self._onboarding_cta_button("Connect a Platform", f"{self._frontend_url}/saas/connections")}
            <p>\u2014 The ClarionLabs.AI Team</p>
        """
        body_html = self._onboarding_email_wrapper("Connect Your Data", body)
        return self.send_email(to_email, subject, body_html)

    def send_invite_team_email(
        self,
        to_email: str,
        user_name: str,
        org_name: str,
    ) -> bool:
        """Day 3: Encourage inviting team members."""
        subject = "Your Team is Missing Out"
        display_name = user_name or "there"
        body = f"""
            <p>Hi {display_name},</p>
            <p>ClarionLabs.AI works best as a team tool. Invite your colleagues to
            <strong>{org_name}</strong> so everyone can access the same insights.</p>
            <p>Team members can:</p>
            <ul style="color: #374151; line-height: 2;">
                <li>Ask the AI Analyst questions about your campaigns</li>
                <li>View real-time performance dashboards</li>
                <li>Receive automated alerts and weekly digests</li>
            </ul>
            {self._onboarding_cta_button("Invite Team Members", f"{self._frontend_url}/saas/admin?tab=team")}
            <p style="color: #6b7280; font-size: 14px;">
                You can add up to 10 team members on your current plan.
            </p>
            <p>\u2014 The ClarionLabs.AI Team</p>
        """
        body_html = self._onboarding_email_wrapper("Collaborate With Your Team", body)
        return self.send_email(to_email, subject, body_html)

    def send_first_insights_email(
        self,
        to_email: str,
        user_name: str,
    ) -> bool:
        """Day 5: Notify that first insights are ready (only sent if sync completed)."""
        subject = "Your First Insights Are Ready"
        display_name = user_name or "there"
        body = f"""
            <p>Hi {display_name},</p>
            <p>Great news \u2014 your data has synced and your AI-powered insights are ready!</p>
            <p>Try asking the AI Analyst things like:</p>
            <ul style="color: #374151; line-height: 2;">
                <li>"Which campaigns had the best ROAS this week?"</li>
                <li>"Show me my top converting search terms"</li>
                <li>"How is my spend trending month over month?"</li>
            </ul>
            <p>The more data that flows in, the smarter the insights get.</p>
            {self._onboarding_cta_button("Ask the AI Analyst", f"{self._frontend_url}/saas/analyst")}
            <p>\u2014 The ClarionLabs.AI Team</p>
        """
        body_html = self._onboarding_email_wrapper("Your Insights Are Ready", body)
        return self.send_email(to_email, subject, body_html)

    def send_power_features_email(
        self,
        to_email: str,
        user_name: str,
    ) -> bool:
        """Day 7: Highlight lesser-known features."""
        subject = "5 Things Most Users Miss"
        display_name = user_name or "there"
        body = f"""
            <p>Hi {display_name},</p>
            <p>You've been using ClarionLabs.AI for a week \u2014 here are some features
            you might not have tried yet:</p>
            <ol style="color: #374151; line-height: 2.2;">
                <li><strong>Weekly Digests</strong> \u2014 Automated performance summaries delivered
                    to your inbox every Monday</li>
                <li><strong>Campaign Alerts</strong> \u2014 Get notified when spend or conversions
                    cross your thresholds</li>
                <li><strong>Cross-Platform Analysis</strong> \u2014 Compare Google Ads vs Meta Ads
                    performance side by side</li>
                <li><strong>Natural Language Queries</strong> \u2014 Ask complex questions in plain
                    English and get instant answers</li>
                <li><strong>BAA Compliance</strong> \u2014 HIPAA-compliant data handling with
                    signed Business Associate Agreements</li>
            </ol>
            {self._onboarding_cta_button("Explore Features", f"{self._frontend_url}/saas/dashboard")}
            <p>\u2014 The ClarionLabs.AI Team</p>
        """
        body_html = self._onboarding_email_wrapper("Get More From ClarionLabs.AI", body)
        return self.send_email(to_email, subject, body_html)

    def send_checkin_email(
        self,
        to_email: str,
        user_name: str,
        org_name: str,
    ) -> bool:
        """Day 10: Personal check-in email."""
        subject = "How's It Going? We're Here to Help"
        display_name = user_name or "there"
        body = f"""
            <p>Hi {display_name},</p>
            <p>You've had <strong>{org_name}</strong> on ClarionLabs.AI for 10 days now.
            How's everything going?</p>
            <p>If you have any questions about setup, features, or best practices \u2014 we're
            here to help. Just reply to this email and a real person will get back to you.</p>
            <p>A few things to check on:</p>
            <ul style="color: #374151; line-height: 2;">
                <li>Are all your ad accounts connected and syncing?</li>
                <li>Have you tried the AI Analyst yet?</li>
                <li>Is your team set up with the right access levels?</li>
            </ul>
            {self._onboarding_cta_button("View Your Dashboard", f"{self._frontend_url}/saas/dashboard")}
            <p style="color: #6b7280; font-size: 14px;">
                Your free trial has a few days left. Upgrade anytime to keep your data flowing.
            </p>
            <p>\u2014 The ClarionLabs.AI Team</p>
        """
        body_html = self._onboarding_email_wrapper("Quick Check-In", body)
        return self.send_email(to_email, subject, body_html)


    def send_account_lockout_email(
        self,
        to_email: str,
        user_name: Optional[str] = None,
        ip_address: Optional[str] = None,
        lockout_duration_minutes: int = 1,
        lockout_number: int = 1,
    ) -> bool:
        """
        Send notification that an account has been locked due to failed login attempts.

        Args:
            to_email: User's email address
            user_name: User's display name (optional)
            ip_address: IP address of the failed attempts
            lockout_duration_minutes: How long the account is locked
            lockout_number: Which lockout this is (1st, 2nd, etc.)

        Returns:
            bool: True if sent successfully
        """
        subject = "Security Alert: Your ClarionLabs.AI Account Has Been Locked"
        display_name = user_name or "there"
        ip_info = f" from IP address <strong>{ip_address}</strong>" if ip_address else ""

        body_html = f"""
        <html>
            <head>
                <style>
                    body {{ font-family: Arial, sans-serif; line-height: 1.6; color: #333; }}
                    .container {{ max-width: 600px; margin: 0 auto; padding: 20px; }}
                    .header {{ background: linear-gradient(135deg, #e53e3e 0%, #c53030 100%);
                              color: white; padding: 30px; border-radius: 8px 8px 0 0; text-align: center; }}
                    .content {{ background: #f9fafb; padding: 30px; border-radius: 0 0 8px 8px; }}
                    .alert {{ background: #fed7d7; border-left: 4px solid #e53e3e;
                             padding: 12px; margin: 20px 0; }}
                    .info {{ background: #e2e8f0; border-left: 4px solid #4a5568;
                            padding: 12px; margin: 20px 0; font-size: 14px; }}
                    .warning {{ background: #fef3cd; border-left: 4px solid #ffc107;
                               padding: 12px; margin: 20px 0; font-size: 14px; }}
                </style>
            </head>
            <body>
                <div class="container">
                    <div class="header">
                        <h1 style="margin: 0;">Account Locked</h1>
                    </div>
                    <div class="content">
                        <p>Hi {display_name},</p>

                        <div class="alert">
                            Your ClarionLabs.AI account has been temporarily locked after multiple
                            failed login attempts{ip_info}.
                        </div>

                        <div class="info">
                            <strong>Lockout details:</strong><br>
                            Duration: <strong>{lockout_duration_minutes} minute{"s" if lockout_duration_minutes != 1 else ""}</strong><br>
                            Lockout #{lockout_number} &mdash; repeated lockouts increase the duration.
                        </div>

                        <p>Your account will automatically unlock after the lockout period.
                        If you need immediate access, contact your administrator.</p>

                        <div class="warning">
                            <strong>Wasn't you?</strong><br>
                            If you did not attempt to log in, someone may be trying to access your
                            account. We recommend changing your password as soon as the lockout expires.
                        </div>
                    </div>
                </div>
            </body>
        </html>
        """

        body_text = f"""
Security Alert: Account Locked

Hi {display_name},

Your ClarionLabs.AI account has been temporarily locked after multiple failed login attempts{f" from IP address {ip_address}" if ip_address else ""}.

Lockout details:
- Duration: {lockout_duration_minutes} minute{"s" if lockout_duration_minutes != 1 else ""}
- Lockout #{lockout_number} — repeated lockouts increase the duration.

Your account will automatically unlock after the lockout period.
If you need immediate access, contact your administrator.

If you did not attempt to log in, someone may be trying to access your account.
We recommend changing your password as soon as the lockout expires.

- The ClarionLabs.AI Team
        """

        return self.send_email(to_email, subject, body_html, body_text)


    # =========================================================================
    # GDPR/CCPA DELETION EMAILS
    # =========================================================================

    def send_deletion_requested_email(
        self,
        to_email: str,
        user_name: Optional[str] = None,
        scheduled_date: Optional[str] = None,
    ) -> bool:
        """Send confirmation that account deletion has been requested."""
        subject = "ClarionLabs.AI — Account Deletion Requested"
        display_name = user_name or "there"
        cancel_url = f"{settings.FRONTEND_URL}/auth/cancel-deletion"

        body_html = f"""
        <html>
            <head>
                <style>
                    body {{ font-family: Arial, sans-serif; line-height: 1.6; color: #333; }}
                    .container {{ max-width: 600px; margin: 0 auto; padding: 20px; }}
                    .header {{ background: linear-gradient(135deg, #ef4444 0%, #f59e0b 100%);
                              color: white; padding: 30px; border-radius: 8px 8px 0 0; text-align: center; }}
                    .content {{ background: #f9fafb; padding: 30px; border-radius: 0 0 8px 8px; }}
                    .warning {{ background: #fef3cd; border-left: 4px solid #ffc107;
                               padding: 12px; margin: 20px 0; }}
                    .info {{ background: #d1ecf1; border-left: 4px solid #17a2b8;
                            padding: 12px; margin: 20px 0; font-size: 14px; }}
                </style>
            </head>
            <body>
                <div class="container">
                    <div class="header">
                        <h1 style="margin: 0;">Account Deletion Requested</h1>
                    </div>
                    <div class="content">
                        <p>Hi {display_name},</p>

                        <div class="warning">
                            <strong>Your account is scheduled for deletion on {scheduled_date}.</strong><br>
                            All your data will be permanently removed after this date.
                        </div>

                        <div class="info">
                            <strong>Changed your mind?</strong><br>
                            You can cancel this request at any time before the scheduled date by
                            <a href="{cancel_url}" style="color: #06b6d4;">clicking here</a>
                            or logging in and visiting your account settings.
                        </div>

                        <p>If you did not request this deletion, please contact us immediately at
                        support@clarionlabs.ai</p>

                        <p>&mdash; The ClarionLabs.AI Team</p>
                    </div>
                </div>
            </body>
        </html>
        """

        body_text = f"""
Account Deletion Requested

Hi {display_name},

Your account is scheduled for deletion on {scheduled_date}.
All your data will be permanently removed after this date.

Changed your mind? Cancel at: {cancel_url}

If you did not request this, contact support@clarionlabs.ai immediately.

- The ClarionLabs.AI Team
        """

        return self.send_email(to_email, subject, body_html, body_text)

    def send_deletion_cancelled_email(
        self,
        to_email: str,
        user_name: Optional[str] = None,
    ) -> bool:
        """Send confirmation that account deletion was cancelled."""
        subject = "ClarionLabs.AI — Account Deletion Cancelled"
        display_name = user_name or "there"

        body_html = f"""
        <html>
            <head>
                <style>
                    body {{ font-family: Arial, sans-serif; line-height: 1.6; color: #333; }}
                    .container {{ max-width: 600px; margin: 0 auto; padding: 20px; }}
                    .header {{ background: linear-gradient(135deg, #667eea 0%, #06b6d4 100%);
                              color: white; padding: 30px; border-radius: 8px 8px 0 0; text-align: center; }}
                    .content {{ background: #f9fafb; padding: 30px; border-radius: 0 0 8px 8px; }}
                    .success {{ background: #d4edda; border-left: 4px solid #28a745;
                               padding: 12px; margin: 20px 0; }}
                </style>
            </head>
            <body>
                <div class="container">
                    <div class="header">
                        <h1 style="margin: 0;">Deletion Cancelled</h1>
                    </div>
                    <div class="content">
                        <p>Hi {display_name},</p>

                        <div class="success">
                            Your account deletion has been cancelled. Your account is fully active again.
                        </div>

                        <p>All your data remains intact. You can continue using ClarionLabs.AI as normal.</p>

                        <p>&mdash; The ClarionLabs.AI Team</p>
                    </div>
                </div>
            </body>
        </html>
        """

        body_text = f"""
Account Deletion Cancelled

Hi {display_name},

Your account deletion has been cancelled. Your account is fully active again.
All your data remains intact.

- The ClarionLabs.AI Team
        """

        return self.send_email(to_email, subject, body_html, body_text)

    def send_deletion_reminder_email(
        self,
        to_email: str,
        user_name: Optional[str] = None,
        days_remaining: int = 7,
    ) -> bool:
        """Send reminder that account will be deleted soon."""
        subject = f"ClarionLabs.AI — Account Deletion in {days_remaining} Day{'s' if days_remaining != 1 else ''}"
        display_name = user_name or "there"
        cancel_url = f"{settings.FRONTEND_URL}/auth/cancel-deletion"

        body_html = f"""
        <html>
            <head>
                <style>
                    body {{ font-family: Arial, sans-serif; line-height: 1.6; color: #333; }}
                    .container {{ max-width: 600px; margin: 0 auto; padding: 20px; }}
                    .header {{ background: linear-gradient(135deg, #ef4444 0%, #f59e0b 100%);
                              color: white; padding: 30px; border-radius: 8px 8px 0 0; text-align: center; }}
                    .content {{ background: #f9fafb; padding: 30px; border-radius: 0 0 8px 8px; }}
                    .warning {{ background: #fef3cd; border-left: 4px solid #ffc107;
                               padding: 12px; margin: 20px 0; }}
                </style>
            </head>
            <body>
                <div class="container">
                    <div class="header">
                        <h1 style="margin: 0;">Deletion Reminder</h1>
                    </div>
                    <div class="content">
                        <p>Hi {display_name},</p>

                        <div class="warning">
                            <strong>Your account will be permanently deleted in {days_remaining} day{'s' if days_remaining != 1 else ''}.</strong><br>
                            Once deleted, your data cannot be recovered.
                        </div>

                        <p>If you'd like to keep your account, you can cancel the deletion by
                        <a href="{cancel_url}" style="color: #06b6d4;">clicking here</a>.</p>

                        <p>&mdash; The ClarionLabs.AI Team</p>
                    </div>
                </div>
            </body>
        </html>
        """

        body_text = f"""
Account Deletion Reminder

Hi {display_name},

Your account will be permanently deleted in {days_remaining} day{'s' if days_remaining != 1 else ''}.
Once deleted, your data cannot be recovered.

Cancel at: {cancel_url}

- The ClarionLabs.AI Team
        """

        return self.send_email(to_email, subject, body_html, body_text)


# Singleton instance
email_service = EmailService()
