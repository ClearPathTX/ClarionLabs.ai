"""
OAuth Token Refresh Service

Handles token refresh for external service integrations:
- Meta (Facebook) Ads: Long-lived token exchange (60 days)
- Salesforce: Refresh token grant (access tokens expire in ~2 hours)
- Google Ads / GA4: Google OAuth2 refresh token grant (~1 hour access tokens)

This service:
1. Checks if tokens are expired or about to expire
2. Refreshes tokens proactively before expiration
3. Updates the database with new tokens (encrypted)
4. Handles errors (revoked tokens, invalid refresh tokens)
"""

from datetime import datetime, timedelta
from typing import Optional, Tuple

import httpx
from loguru import logger
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.encryption import encrypt_token, decrypt_token, is_encrypted
from app.models.sqlalchemy_models import OrganizationOAuthConnection


# Buffer time before token expiration to trigger refresh (in seconds)
TOKEN_REFRESH_BUFFER_SECONDS = 300  # 5 minutes before expiration

# Meta token refresh threshold (refresh when less than 7 days remain)
META_TOKEN_REFRESH_THRESHOLD_DAYS = 7


class TokenRefreshError(Exception):
    """Raised when token refresh fails"""

    def __init__(self, message: str, requires_reauth: bool = False):
        self.message = message
        self.requires_reauth = requires_reauth
        super().__init__(message)


async def refresh_meta_token(connection: OrganizationOAuthConnection, db: Session) -> str:
    """
    Refresh a Meta (Facebook) long-lived access token.

    Meta tokens obtained via OAuth are long-lived (60 days).
    We can exchange them for new long-lived tokens before expiration.
    System User tokens never expire and don't need refresh.

    Args:
        connection: The OAuth connection record
        db: Database session

    Returns:
        The new (or existing if valid) access token

    Raises:
        TokenRefreshError: If refresh fails
    """
    # Demo connections have placeholder tokens — any refresh attempt would explode
    # against Meta's API. Return empty string; demo routes serve data from the DB
    # and check is_demo separately before using a token.
    from app.services.demo_service import is_demo_org
    if is_demo_org(connection.organization_id):
        logger.debug(f"Skipping Meta token refresh for demo connection {connection.id}")
        return ""

    # Get current token (decrypt if encrypted)
    current_token = connection.access_token_encrypted
    if is_encrypted(current_token):
        current_token = decrypt_token(current_token)

    # Check if token has expiration (System User tokens don't)
    if connection.token_expires_at is None:
        logger.debug(f"Meta connection {connection.id} has no expiration (System User token)")
        return current_token

    # Check if refresh is needed
    now = datetime.utcnow()
    threshold = now + timedelta(days=META_TOKEN_REFRESH_THRESHOLD_DAYS)

    if connection.token_expires_at > threshold:
        logger.debug(f"Meta token still valid until {connection.token_expires_at}")
        return current_token

    logger.info(f"Refreshing Meta token for connection {connection.id} (expires {connection.token_expires_at})")

    # Exchange for new long-lived token
    try:
        async with httpx.AsyncClient(timeout=30.0) as client:
            response = await client.get(
                "https://graph.facebook.com/v18.0/oauth/access_token",
                params={
                    "grant_type": "fb_exchange_token",
                    "client_id": settings.META_APP_ID,
                    "client_secret": settings.META_APP_SECRET,
                    "fb_exchange_token": current_token
                }
            )

            if response.status_code != 200:
                error_data = response.json().get("error", {})
                error_message = error_data.get("message", "Token exchange failed")
                error_code = error_data.get("code", 0)

                # Check if token is revoked or invalid
                if error_code in [190, 102]:  # Invalid/expired token
                    logger.warning(f"Meta token is invalid/revoked for connection {connection.id}")
                    connection.is_healthy = False
                    connection.error_message = "Token expired or revoked. Please reconnect."
                    db.commit()
                    raise TokenRefreshError(error_message, requires_reauth=True)

                logger.error(f"Meta token refresh failed: {error_message}")
                raise TokenRefreshError(error_message)

            data = response.json()
            new_token = data.get("access_token")
            expires_in = data.get("expires_in", 5184000)  # Default 60 days

            if not new_token:
                raise TokenRefreshError("No access token in response")

            # Update connection with new token
            connection.access_token_encrypted = encrypt_token(new_token)
            connection.token_expires_at = now + timedelta(seconds=expires_in)
            connection.last_refresh_at = now
            connection.is_healthy = True
            connection.error_message = None
            connection.updated_at = now
            db.commit()

            logger.info(f"Meta token refreshed for connection {connection.id}, expires in {expires_in}s")

            # Refresh page tokens for any connected pages
            await _refresh_meta_page_tokens(connection.id, new_token, db)

            return new_token

    except TokenRefreshError:
        raise
    except Exception as e:
        logger.error(f"Meta token refresh error: {e}")
        raise TokenRefreshError(f"Network error: {e}")


async def _refresh_meta_page_tokens(
    connection_id: str, user_token: str, db: Session
) -> None:
    """Refresh page access tokens for all pages linked to a Meta OAuth connection.

    Page tokens derived from long-lived user tokens are also long-lived.
    When we refresh the user token, we re-fetch /me/accounts to get updated
    page tokens and store them on OrganizationMetaPage records.
    """
    from app.models.sqlalchemy_models import OrganizationMetaPage

    pages = (
        db.query(OrganizationMetaPage)
        .filter(
            OrganizationMetaPage.oauth_connection_id == connection_id,
            OrganizationMetaPage.is_active.is_(True),
        )
        .all()
    )

    if not pages:
        return

    try:
        async with httpx.AsyncClient(timeout=30.0) as client:
            response = await client.get(
                "https://graph.facebook.com/v21.0/me/accounts",
                params={
                    "access_token": user_token,
                    "fields": "id,name,access_token",
                    "limit": 200,
                },
            )

            if response.status_code != 200:
                logger.warning(f"Failed to refresh page tokens for connection {connection_id}: {response.text}")
                return

            data = response.json()
            page_map = {p["id"]: p for p in data.get("data", [])}

            updated = 0
            for page_record in pages:
                page_data = page_map.get(page_record.page_id)
                if page_data and page_data.get("access_token"):
                    page_record.set_page_access_token(page_data["access_token"])
                    if page_data.get("name"):
                        page_record.page_name = page_data["name"]
                    updated += 1

            if updated:
                db.commit()
                logger.info(f"Refreshed {updated} page tokens for connection {connection_id}")

    except Exception as e:
        logger.error(f"Error refreshing page tokens for connection {connection_id}: {e}")


async def refresh_salesforce_token(connection: OrganizationOAuthConnection, db: Session) -> str:
    """
    Refresh a Salesforce access token using the refresh token.

    Salesforce access tokens expire in ~2 hours.
    Refresh tokens don't expire if the Connected App is configured correctly.

    Args:
        connection: The OAuth connection record
        db: Database session

    Returns:
        The new access token

    Raises:
        TokenRefreshError: If refresh fails
    """
    from app.services.demo_service import is_demo_org
    if is_demo_org(connection.organization_id):
        logger.debug(f"Skipping Salesforce token refresh for demo connection {connection.id}")
        return ""

    # Get refresh token (decrypt if encrypted)
    refresh_token = connection.refresh_token_encrypted
    if not refresh_token:
        logger.warning(f"Salesforce connection {connection.id} has no refresh token")
        raise TokenRefreshError("No refresh token available", requires_reauth=True)

    if is_encrypted(refresh_token):
        refresh_token = decrypt_token(refresh_token)

    logger.info(f"Refreshing Salesforce token for connection {connection.id}")

    try:
        async with httpx.AsyncClient(timeout=30.0) as client:
            response = await client.post(
                "https://login.salesforce.com/services/oauth2/token",
                data={
                    "grant_type": "refresh_token",
                    "client_id": settings.SALESFORCE_CLIENT_ID,
                    "client_secret": settings.SALESFORCE_CLIENT_SECRET,
                    "refresh_token": refresh_token
                },
                headers={"Content-Type": "application/x-www-form-urlencoded"}
            )

            if response.status_code != 200:
                error_data = response.json()
                error_message = error_data.get("error_description", error_data.get("error", "Token refresh failed"))

                # Check for revoked/invalid refresh token
                if "invalid_grant" in str(error_data.get("error", "")):
                    logger.warning(f"Salesforce refresh token is invalid for connection {connection.id}")
                    connection.is_healthy = False
                    connection.error_message = "Refresh token expired or revoked. Please reconnect."
                    db.commit()
                    raise TokenRefreshError(error_message, requires_reauth=True)

                logger.error(f"Salesforce token refresh failed: {error_message}")
                raise TokenRefreshError(error_message)

            data = response.json()
            new_access_token = data.get("access_token")
            new_refresh_token = data.get("refresh_token")  # Salesforce may issue new refresh token
            instance_url = data.get("instance_url")

            if not new_access_token:
                raise TokenRefreshError("No access token in response")

            now = datetime.utcnow()

            # Update connection with new tokens
            connection.access_token_encrypted = encrypt_token(new_access_token)

            # Update refresh token if a new one was issued
            if new_refresh_token:
                connection.refresh_token_encrypted = encrypt_token(new_refresh_token)

            # Update instance URL if changed
            if instance_url:
                connection.account_id = instance_url

            connection.last_refresh_at = now
            connection.is_healthy = True
            connection.error_message = None
            connection.updated_at = now
            db.commit()

            logger.info(f"Salesforce token refreshed for connection {connection.id}")
            return new_access_token

    except TokenRefreshError:
        raise
    except Exception as e:
        logger.error(f"Salesforce token refresh error: {e}")
        raise TokenRefreshError(f"Network error: {e}")


async def refresh_google_token(connection: OrganizationOAuthConnection, db: Session) -> str:
    """
    Refresh a Google OAuth2 access token using the refresh token.

    Works for both Google Ads and GA4 (same Google OAuth2 infrastructure).
    Access tokens expire in ~1 hour. Refresh tokens are long-lived.

    Args:
        connection: The OAuth connection record
        db: Database session

    Returns:
        The new access token

    Raises:
        TokenRefreshError: If refresh fails
    """
    from app.services.demo_service import is_demo_org
    if is_demo_org(connection.organization_id):
        logger.debug(f"Skipping Google token refresh for demo connection {connection.id} (service={connection.service})")
        return ""

    refresh_token = connection.refresh_token_encrypted
    if not refresh_token:
        logger.warning(f"Google connection {connection.id} has no refresh token")
        raise TokenRefreshError("No refresh token available", requires_reauth=True)

    if is_encrypted(refresh_token):
        refresh_token = decrypt_token(refresh_token)

    logger.info(f"Refreshing Google token for connection {connection.id} (service={connection.service})")

    try:
        async with httpx.AsyncClient(timeout=30.0) as client:
            response = await client.post(
                "https://oauth2.googleapis.com/token",
                data={
                    "grant_type": "refresh_token",
                    "client_id": settings.GOOGLE_SAAS_CLIENT_ID,
                    "client_secret": settings.GOOGLE_SAAS_CLIENT_SECRET,
                    "refresh_token": refresh_token,
                },
                headers={"Content-Type": "application/x-www-form-urlencoded"},
            )

            if response.status_code != 200:
                error_data = response.json()
                error_desc = error_data.get("error_description", error_data.get("error", "Token refresh failed"))

                if error_data.get("error") == "invalid_grant":
                    logger.warning(f"Google refresh token is invalid for connection {connection.id}")
                    connection.is_healthy = False
                    connection.error_message = "Refresh token expired or revoked. Please reconnect."
                    db.commit()
                    raise TokenRefreshError(error_desc, requires_reauth=True)

                logger.error(f"Google token refresh failed: {error_desc}")
                raise TokenRefreshError(error_desc)

            data = response.json()
            new_access_token = data.get("access_token")
            expires_in = data.get("expires_in", 3600)

            if not new_access_token:
                raise TokenRefreshError("No access token in response")

            now = datetime.utcnow()

            connection.access_token_encrypted = encrypt_token(new_access_token)
            connection.token_expires_at = now + timedelta(seconds=expires_in)
            connection.last_refresh_at = now
            connection.is_healthy = True
            connection.error_message = None
            connection.updated_at = now
            db.commit()

            logger.info(f"Google token refreshed for connection {connection.id}, expires in {expires_in}s")
            return new_access_token

    except TokenRefreshError:
        raise
    except Exception as e:
        logger.error(f"Google token refresh error: {e}")
        raise TokenRefreshError(f"Network error: {e}")


async def get_valid_token(
    connection: OrganizationOAuthConnection,
    db: Session,
    force_refresh: bool = False
) -> str:
    """
    Get a valid access token for a connection, refreshing if necessary.

    This is the main entry point for routes that need to make API calls.

    Args:
        connection: The OAuth connection record
        db: Database session
        force_refresh: Force a token refresh even if not expired

    Returns:
        A valid access token (decrypted)

    Raises:
        TokenRefreshError: If token is invalid and cannot be refreshed
    """
    from app.services.demo_service import is_demo_org
    if is_demo_org(connection.organization_id):
        # Demo connections have placeholder tokens; never attempt to refresh
        # against the real provider. Callers that need a working token must
        # check is_demo separately and serve seeded data from the DB.
        logger.debug(
            f"Skipping token dispatch for demo connection {connection.id} (service={connection.service})"
        )
        return ""

    service = connection.service

    if service == "meta_ads":
        return await _get_valid_meta_token(connection, db, force_refresh)
    elif service == "salesforce":
        return await _get_valid_salesforce_token(connection, db, force_refresh)
    elif service in ("google_ads", "ga4"):
        return await _get_valid_google_token(connection, db, force_refresh)
    else:
        # For services without refresh logic (CTM uses API keys)
        token = connection.access_token_encrypted
        if is_encrypted(token):
            return decrypt_token(token)
        return token


async def _get_valid_meta_token(
    connection: OrganizationOAuthConnection,
    db: Session,
    force_refresh: bool = False
) -> str:
    """Get valid Meta token, refreshing if needed."""
    now = datetime.utcnow()

    # System User tokens don't expire
    if connection.token_expires_at is None and not force_refresh:
        token = connection.access_token_encrypted
        if is_encrypted(token):
            return decrypt_token(token)
        return token

    # Check if refresh is needed
    needs_refresh = force_refresh
    if connection.token_expires_at:
        threshold = now + timedelta(days=META_TOKEN_REFRESH_THRESHOLD_DAYS)
        needs_refresh = needs_refresh or (connection.token_expires_at <= threshold)

    if needs_refresh:
        return await refresh_meta_token(connection, db)

    # Return current token
    token = connection.access_token_encrypted
    if is_encrypted(token):
        return decrypt_token(token)
    return token


async def _get_valid_salesforce_token(
    connection: OrganizationOAuthConnection,
    db: Session,
    force_refresh: bool = False
) -> str:
    """
    Get valid Salesforce token, refreshing if needed.

    Salesforce access tokens expire in ~2 hours, but we don't always know the exact expiration.
    We refresh proactively if the last refresh was more than 1.5 hours ago.
    """
    now = datetime.utcnow()

    # Check if we should refresh based on last refresh time
    needs_refresh = force_refresh
    if connection.last_refresh_at:
        # Refresh if last refresh was more than 90 minutes ago
        refresh_threshold = connection.last_refresh_at + timedelta(minutes=90)
        needs_refresh = needs_refresh or (now >= refresh_threshold)
    else:
        # No last refresh recorded, refresh now
        needs_refresh = True

    if needs_refresh:
        return await refresh_salesforce_token(connection, db)

    # Return current token
    token = connection.access_token_encrypted
    if is_encrypted(token):
        return decrypt_token(token)
    return token


async def _get_valid_google_token(
    connection: OrganizationOAuthConnection,
    db: Session,
    force_refresh: bool = False
) -> str:
    """Get valid Google (Ads or GA4) token, refreshing if needed.

    Google access tokens expire in ~1 hour. We refresh proactively
    if last refresh was more than 50 minutes ago.
    """
    now = datetime.utcnow()

    needs_refresh = force_refresh
    if connection.token_expires_at:
        buffer = timedelta(seconds=TOKEN_REFRESH_BUFFER_SECONDS)
        needs_refresh = needs_refresh or (connection.token_expires_at <= now + buffer)
    elif connection.last_refresh_at:
        # No explicit expiry stored — refresh if last refresh was >50 min ago
        refresh_threshold = connection.last_refresh_at + timedelta(minutes=50)
        needs_refresh = needs_refresh or (now >= refresh_threshold)
    else:
        needs_refresh = True

    if needs_refresh:
        return await refresh_google_token(connection, db)

    token = connection.access_token_encrypted
    if is_encrypted(token):
        return decrypt_token(token)
    return token


async def validate_and_refresh_connection(
    connection: OrganizationOAuthConnection,
    db: Session
) -> Tuple[bool, Optional[str]]:
    """
    Validate a connection and refresh tokens if needed.

    Used for health checks and connection status endpoints.

    Args:
        connection: The OAuth connection record
        db: Database session

    Returns:
        Tuple of (is_valid, error_message)
    """
    try:
        await get_valid_token(connection, db)
        return (True, None)
    except TokenRefreshError as e:
        return (False, e.message)
    except Exception as e:
        return (False, str(e))


def mark_connection_unhealthy(
    connection: OrganizationOAuthConnection,
    db: Session,
    error_message: str,
    requires_reauth: bool = False
):
    """
    Mark a connection as unhealthy after an API error.

    Args:
        connection: The OAuth connection record
        db: Database session
        error_message: Description of the error
        requires_reauth: If True, user needs to re-authenticate
    """
    connection.is_healthy = False
    connection.error_message = error_message
    connection.updated_at = datetime.utcnow()

    if requires_reauth:
        connection.is_connected = False

    db.commit()
    logger.warning(f"Connection {connection.id} marked unhealthy: {error_message}")
