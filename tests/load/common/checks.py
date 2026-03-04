"""
Response validation helpers for load test scenarios.

Provides consistent failure reporting through Locust's catch_response pattern.
"""


def check_no_5xx(response):
    """Flag any 5xx as a failure (for the zero-5xx acceptance criterion)."""
    if 500 <= response.status_code < 600:
        response.failure(f"Server error: {response.status_code}")
        return False
    return True


def check_response(user, response):
    """Handle 401 with token refresh and flag all 4xx/5xx errors.

    Use inside a ``catch_response=True`` block on an AuthMixin-based user.
    On 401 the shared token is refreshed so the *next* request succeeds;
    the current request is still recorded as a failure for visibility.
    """
    if response.status_code == 401:
        user._refresh_token()
        response.failure("401 Unauthorized (token refreshed)")
        return False
    if response.status_code >= 400:
        response.failure(f"HTTP {response.status_code}")
        return False
    return True


def validate_response(response, expected_status=200, required_fields=None):
    """
    Validate response status and optionally check for required JSON fields.
    Use inside a `with self.client.get(..., catch_response=True) as response:` block.
    """
    if response.status_code != expected_status:
        response.failure(f"Expected {expected_status}, got {response.status_code}")
        return False

    if required_fields and response.status_code == 200:
        try:
            data = response.json()
            for field in required_fields:
                if field not in data:
                    response.failure(f"Missing field: {field}")
                    return False
        except Exception as e:
            response.failure(f"Invalid JSON: {e}")
            return False

    return True