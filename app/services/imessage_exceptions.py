"""
iMessage Mac Mini Fleet Exception Classes
Provides user-friendly error messages for self-hosted iMessage issues
"""


class IMessageError(Exception):
    """Base iMessage error with user-friendly messages"""

    def __init__(self, technical_msg: str, user_msg: str):
        self.technical_msg = technical_msg
        self.user_msg = user_msg
        super().__init__(technical_msg)


class IMessagePhoneUnavailableError(IMessageError):
    """No phone available (all at daily limit or unhealthy)"""

    def __init__(self):
        super().__init__(
            "No iMessage phones available with remaining capacity",
            "All phone lines are at their daily limit. Message will be queued for tomorrow."
        )


class IMessageNetworkError(IMessageError):
    """Cannot reach Mac Mini"""

    def __init__(self, hostname: str, error: str):
        super().__init__(
            f"Network error connecting to {hostname}: {error}",
            "Unable to connect to messaging server. Please try again."
        )


class IMessageDeliveryError(IMessageError):
    """Message delivery failed"""

    def __init__(self, phone: str, reason: str):
        super().__init__(
            f"Failed to deliver to {phone}: {reason}",
            "Message could not be delivered. The number may be invalid or not using iMessage."
        )


class IMessageRateLimitError(IMessageError):
    """Phone at daily limit"""

    def __init__(self, phone_id: str, current: int, max_limit: int):
        self.phone_id = phone_id
        self.current = current
        self.max_limit = max_limit
        super().__init__(
            f"Phone {phone_id} at limit: {current}/{max_limit}",
            "This phone has reached its daily message limit."
        )


class IMessageInvalidPhoneError(IMessageError):
    """Invalid phone number format"""

    def __init__(self, phone_number: str):
        super().__init__(
            f"Invalid phone number format: {phone_number}",
            "The phone number format is invalid. Please use E.164 format (e.g., +14155551234)."
        )


class IMessagePhoneUnhealthyError(IMessageError):
    """Mac Mini is unhealthy/offline"""

    def __init__(self, hostname: str, last_error: str = None):
        error_detail = f": {last_error}" if last_error else ""
        super().__init__(
            f"Mac Mini {hostname} is unhealthy{error_detail}",
            "The messaging server is temporarily unavailable. Message has been queued."
        )
