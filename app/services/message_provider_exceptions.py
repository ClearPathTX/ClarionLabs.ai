"""
Message Provider Exception Classes

Provides exception handling for both SendBlue (SMS) and Mac mini (iMessage) providers.
Includes user-friendly error messages.
"""


# =============================================================================
# SENDBLUE EXCEPTIONS (kept for backward compatibility)
# =============================================================================

class SendBlueError(Exception):
    """Base SendBlue error with user-friendly messages"""

    def __init__(self, technical_msg: str, user_msg: str):
        self.technical_msg = technical_msg
        self.user_msg = user_msg
        super().__init__(technical_msg)


class SendBlueAPIKeyError(SendBlueError):
    """Invalid or missing API key"""

    def __init__(self):
        super().__init__(
            "SENDBLUE_API_KEY or SENDBLUE_SECRET_KEY not configured",
            "SendBlue connection failed. Please check API key configuration in settings."
        )


class SendBlueRateLimitError(SendBlueError):
    """Rate limit exceeded"""

    def __init__(self, retry_after: int = 60):
        self.retry_after = retry_after
        super().__init__(
            "SendBlue API rate limit exceeded",
            f"Too many messages sent. Please try again in {retry_after} seconds."
        )


class SendBlueTimeoutError(SendBlueError):
    """Request timeout"""

    def __init__(self, timeout_seconds: int = 30):
        super().__init__(
            f"SendBlue request timeout after {timeout_seconds}s",
            "SendBlue is taking too long to respond. Please try again."
        )


class SendBlueDeliveryError(SendBlueError):
    """Message delivery failed"""

    def __init__(self, phone_number: str, error_code: str = None):
        error_msg = f" (code: {error_code})" if error_code else ""
        super().__init__(
            f"Failed to deliver message to {phone_number}{error_msg}",
            f"Unable to send message. The phone number may be invalid or unreachable."
        )


class SendBlueInvalidPhoneError(SendBlueError):
    """Invalid phone number format"""

    def __init__(self, phone_number: str):
        super().__init__(
            f"Invalid phone number format: {phone_number}",
            "The phone number format is invalid. Please use E.164 format (e.g., +14155551234)."
        )


class SendBlueNetworkError(SendBlueError):
    """Network connection issue"""

    def __init__(self, original_error: str):
        super().__init__(
            f"Network error connecting to SendBlue: {original_error}",
            "Unable to connect to SendBlue. Please check your internet connection and try again."
        )


# =============================================================================
# MAC MINI FLEET EXCEPTIONS
# =============================================================================

class MacMiniFleetError(Exception):
    """Base Mac mini fleet error"""

    def __init__(self, technical_msg: str, user_msg: str = None):
        self.technical_msg = technical_msg
        self.user_msg = user_msg or technical_msg
        super().__init__(technical_msg)


class MacMiniSSHError(MacMiniFleetError):
    """SSH connection error"""

    def __init__(self, technical_msg: str):
        super().__init__(
            technical_msg,
            "Failed to connect to Mac mini device. Please check SSH configuration and device availability."
        )


class MacMiniScriptError(MacMiniFleetError):
    """AppleScript execution error"""

    def __init__(self, technical_msg: str):
        super().__init__(
            technical_msg,
            "Failed to send message via Mac mini. Please check device configuration and iMessage setup."
        )


class MacMiniDatabaseError(MacMiniFleetError):
    """Messages database query error"""

    def __init__(self, technical_msg: str):
        super().__init__(
            technical_msg,
            "Failed to read messages from Mac mini. Please check database permissions and path configuration."
        )


class MacMiniAllDevicesFailedError(MacMiniFleetError):
    """All devices in fleet failed"""

    def __init__(self, technical_msg: str):
        super().__init__(
            technical_msg,
            "All Mac mini devices failed to send message. Please check device status and configuration."
        )


class MacMiniDeviceHealthCheckFailedError(MacMiniFleetError):
    """Device health check failed"""

    def __init__(self, device_id: int, technical_msg: str):
        super().__init__(
            f"Health check failed for device {device_id}: {technical_msg}",
            f"Mac mini device {device_id} is not responding. Please check its status."
        )
