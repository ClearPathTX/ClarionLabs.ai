"""
Message Provider Exception Classes

Provides exception handling for Mac mini iMessage fleet.
Includes user-friendly error messages.
"""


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
