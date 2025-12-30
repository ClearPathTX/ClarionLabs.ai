"""
Fireflies Integration Exception Classes
Provides user-friendly error messages for Fireflies API issues
"""


class FirefliesError(Exception):
    """Base Fireflies error with user-friendly messages"""

    def __init__(self, technical_msg: str, user_msg: str):
        self.technical_msg = technical_msg
        self.user_msg = user_msg
        super().__init__(technical_msg)


class FirefliesAPIKeyError(FirefliesError):
    """Invalid or missing API key"""

    def __init__(self):
        super().__init__(
            "FIREFLIES_API_KEY invalid or not set",
            "Fireflies connection failed. Please check API key configuration in settings."
        )


class FirefliesRateLimitError(FirefliesError):
    """Rate limit exceeded"""

    def __init__(self, retry_after: int = 60):
        self.retry_after = retry_after
        super().__init__(
            f"Fireflies API rate limit exceeded",
            f"Too many requests to Fireflies. Please try again in {retry_after} seconds."
        )


class FirefliesTimeoutError(FirefliesError):
    """Request timeout"""

    def __init__(self, timeout_seconds: int = 30):
        super().__init__(
            f"Fireflies request timeout after {timeout_seconds}s",
            "Fireflies is taking too long to respond. Please try again in a moment."
        )


class FirefliesTranscriptNotFoundError(FirefliesError):
    """Transcript not found"""

    def __init__(self, transcript_id: str):
        super().__init__(
            f"Transcript {transcript_id} not found",
            f"Meeting transcript not found. It may have been deleted or is not accessible with your API key."
        )


class FirefliesNoActionItemsError(FirefliesError):
    """No action items in transcript"""

    def __init__(self, transcript_id: str):
        super().__init__(
            f"No action items found in transcript {transcript_id}",
            "This meeting has no action items to import."
        )


class FirefliesNetworkError(FirefliesError):
    """Network connection issue"""

    def __init__(self, original_error: str):
        super().__init__(
            f"Network error connecting to Fireflies: {original_error}",
            "Unable to connect to Fireflies. Please check your internet connection and try again."
        )
