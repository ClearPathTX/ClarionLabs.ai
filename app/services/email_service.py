"""Email service for sending notifications"""
import smtplib
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from typing import List, Optional
from loguru import logger

from app.core.config import settings


class EmailService:
    """Service for sending emails via SMTP"""

    def __init__(self):
        self.smtp_host = settings.SMTP_HOST
        self.smtp_port = settings.SMTP_PORT
        self.smtp_user = settings.SMTP_USER
        self.smtp_password = settings.SMTP_PASSWORD
        self.from_email = settings.FROM_EMAIL
        self.from_name = settings.FROM_NAME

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
        try:
            msg = MIMEMultipart('alternative')
            msg['Subject'] = subject
            msg['From'] = f"{self.from_name} <{self.from_email}>"
            msg['To'] = to_email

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
        """
        Send weekly performance digest email

        Args:
            to_email: Recipient email
            user_name: User's full name
            summary_data: Dictionary containing weekly summary metrics

        Returns:
            bool: True if sent successfully
        """
        subject = "Your Weekly Campaign Performance Digest"

        body_html = f"""
        <html>
            <head>
                <style>
                    body {{ font-family: Arial, sans-serif; line-height: 1.6; color: #333; }}
                    .container {{ max-width: 600px; margin: 0 auto; padding: 20px; }}
                    .header {{ background: linear-gradient(135deg, #667eea 0%, #06b6d4 100%);
                              color: white; padding: 20px; border-radius: 8px 8px 0 0; }}
                    .content {{ background: #f9fafb; padding: 20px; }}
                    .metric-card {{ background: white; border-radius: 8px; padding: 15px; margin: 10px 0;
                                   box-shadow: 0 1px 3px rgba(0,0,0,0.1); }}
                    .metric-value {{ font-size: 28px; font-weight: bold; color: #667eea; }}
                    .metric-label {{ font-size: 14px; color: #666; text-transform: uppercase; }}
                    .footer {{ margin-top: 20px; padding: 20px; background: #1e293b; color: #94a3b8;
                              border-radius: 0 0 8px 8px; font-size: 12px; text-align: center; }}
                </style>
            </head>
            <body>
                <div class="container">
                    <div class="header">
                        <h1 style="margin: 0;">Weekly Performance Digest</h1>
                        <p style="margin: 5px 0 0 0; opacity: 0.9;">Your campaign summary for the past 7 days</p>
                    </div>
                    <div class="content">
                        <p>Hi {user_name},</p>
                        <p>Here's your weekly campaign performance summary:</p>

                        <div class="metric-card">
                            <div class="metric-label">Total Spend</div>
                            <div class="metric-value">${summary_data.get('total_spend', 0):,.2f}</div>
                        </div>

                        <div class="metric-card">
                            <div class="metric-label">Total Conversions</div>
                            <div class="metric-value">{summary_data.get('total_conversions', 0):,.0f}</div>
                        </div>

                        <div class="metric-card">
                            <div class="metric-label">Average ROAS</div>
                            <div class="metric-value">{summary_data.get('avg_roas', 0):.2f}x</div>
                        </div>

                        <div class="metric-card">
                            <div class="metric-label">Total Clicks</div>
                            <div class="metric-value">{summary_data.get('total_clicks', 0):,}</div>
                        </div>

                        <p style="margin-top: 20px;">
                            <a href="https://your-app-domain.com/analytics"
                               style="background: #667eea; color: white; padding: 12px 24px;
                                      text-decoration: none; border-radius: 6px; display: inline-block;">
                                View Full Analytics
                            </a>
                        </p>
                    </div>
                    <div class="footer">
                        <p>You're receiving this weekly digest because you have it enabled in your preferences.</p>
                        <p>Manage your notification settings in your account.</p>
                    </div>
                </div>
            </body>
        </html>
        """

        body_text = f"""
Weekly Performance Digest

Hi {user_name},

Here's your weekly campaign performance summary:

Total Spend: ${summary_data.get('total_spend', 0):,.2f}
Total Conversions: {summary_data.get('total_conversions', 0):,.0f}
Average ROAS: {summary_data.get('avg_roas', 0):.2f}x
Total Clicks: {summary_data.get('total_clicks', 0):,}

View full analytics at: https://your-app-domain.com/analytics

You're receiving this weekly digest because you have it enabled in your preferences.
        """

        return self.send_email(to_email, subject, body_html, body_text)

    def send_verification_email(
        self,
        to_email: str,
        verification_token: str
    ) -> bool:
        """
        Send email verification link

        Args:
            to_email: Email to verify
            verification_token: Verification token

        Returns:
            bool: True if sent successfully
        """
        verification_url = f"https://your-app-domain.com/verify-email?token={verification_token}"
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
                        <p>Thank you for adding this email address to your ClearPath account!</p>
                        <p>Please click the button below to verify your email address:</p>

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


# Singleton instance
email_service = EmailService()
