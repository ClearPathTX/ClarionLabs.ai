"""
JWT authentication helper for Locust user classes.

Provides an AuthMixin that handles login and token management.
Token lasts 7 days. Authenticates once and shares the token across
all Locust users to avoid triggering login rate limits.
"""
import logging
import threading

import requests

from .config import LoadTestConfig

logger = logging.getLogger(__name__)

# Shared token cache — one login for all Locust users
_shared_token: str = ""
_token_lock = threading.Lock()


def _fetch_token(host: str) -> str:
    """Login once via requests (outside Locust stats) and return the JWT."""
    url = f"{host}/auth/login"
    resp = requests.post(
        url,
        json={
            "email": LoadTestConfig.TEST_USER_EMAIL,
            "password": LoadTestConfig.TEST_USER_PASSWORD,
        },
        timeout=30,
    )
    if resp.status_code == 200:
        token = resp.json().get("access_token", "")
        logger.info("Shared authentication successful")
        return token
    raise Exception(f"Authentication failed: {resp.status_code} {resp.text}")


class AuthMixin:
    """Mixin for Locust HttpUser classes that need JWT authentication."""

    def authenticate(self):
        """Get the shared JWT token, logging in only once across all users."""
        global _shared_token
        if not _shared_token:
            with _token_lock:
                # Double-check after acquiring lock
                if not _shared_token:
                    _shared_token = _fetch_token(self.host)
        self._token = _shared_token

    def _refresh_token(self):
        """Force a new login if the token was revoked or expired."""
        global _shared_token
        with _token_lock:
            _shared_token = _fetch_token(self.host)
            self._token = _shared_token
            logger.info("Token refreshed after 401")

    @property
    def auth_headers(self) -> dict:
        return {"Authorization": f"Bearer {self._token}"}

    def authed_get(self, path: str, **kwargs):
        """GET with JWT auth header. Retries once on 401."""
        kwargs.setdefault("headers", {}).update(self.auth_headers)
        response = self.client.get(path, **kwargs)
        if response.status_code == 401:
            self._refresh_token()
            kwargs["headers"].update(self.auth_headers)
            response = self.client.get(path, **kwargs)
        return response

    def authed_post(self, path: str, **kwargs):
        """POST with JWT auth header. Retries once on 401."""
        kwargs.setdefault("headers", {}).update(self.auth_headers)
        response = self.client.post(path, **kwargs)
        if response.status_code == 401:
            self._refresh_token()
            kwargs["headers"].update(self.auth_headers)
            response = self.client.post(path, **kwargs)
        return response