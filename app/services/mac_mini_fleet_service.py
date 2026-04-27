"""
Mac Mini SMS Fleet Service

Manages a fleet of Mac mini devices for sending SMS (via paired iPhone Text
Message Forwarding, green bubble) — with automatic iMessage fallback if the
SMS service is unavailable on a given Mac. AppleScript is invoked over SSH.
Implements round-robin rotation to prevent phone number blocking.

Architecture:
- 4 Mac mini devices, each with unique phone number
- Round-robin queue: Device sends → moves to position 4, others move up
- SSH connections for AppleScript execution
- Messages database polling for incoming messages
"""

import asyncio
import logging
import sqlite3
from collections import deque
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Dict, List, Optional, Any

import paramiko
from paramiko.ssh_exception import SSHException, NoValidConnectionsError

from app.core.config import settings
from app.services.message_provider_exceptions import (
    MacMiniFleetError,
    MacMiniSSHError,
    MacMiniScriptError,
    MacMiniDatabaseError,
    MacMiniAllDevicesFailedError,
)

logger = logging.getLogger(__name__)


@dataclass
class MacMiniDevice:
    """Represents a single Mac mini device in the fleet"""

    device_id: int  # 1-4
    hostname: str
    phone_number: str
    state: str  # "CA", "FL", "NY", "IL"
    area_code: str  # "312", "424", "561", "917"
    latitude: float  # Device location for distance calculation
    longitude: float
    ssh_user: str
    ssh_key_path: str
    script_path: str
    db_path: str
    ssh_port: int = 22
    is_healthy: bool = True
    last_health_check: Optional[datetime] = None
    last_used_at: Optional[datetime] = None
    total_messages_sent: int = 0
    failed_attempts: int = 0
    ssh_client: Optional[paramiko.SSHClient] = field(default=None, init=False)


class MacMiniFleetManager:
    """
    Singleton manager for Mac mini SMS/iMessage fleet.

    Handles:
    - Round-robin device rotation
    - SSH connections to Mac minis
    - AppleScript execution for message sending
    - Messages database polling for incoming messages
    - Device health monitoring
    """

    _instance: Optional["MacMiniFleetManager"] = None
    _lock = asyncio.Lock()

    def __init__(self):
        """Initialize the fleet manager with devices from configuration"""
        self._devices: Dict[int, MacMiniDevice] = {}
        self._rotation_queue: deque[MacMiniDevice] = deque()
        self._ssh_connection_pool: Dict[int, paramiko.SSHClient] = {}
        self._queue_lock = asyncio.Lock()
        self._initialized = False

        if not self._initialized:
            self._initialize_devices()
            self._initialized = True

    def _initialize_devices(self) -> None:
        """Initialize devices from configuration (per-device geographic settings)"""
        devices_config = settings.get_mac_mini_devices

        if not devices_config:
            logger.warning("Mac mini fleet disabled: missing device configuration")
            return

        for device_id in range(1, 6):
            config = devices_config.get(device_id)
            if not config:
                logger.warning(f"Device {device_id} not configured, skipping")
                continue

            # Skip devices without a host (not configured)
            if not config.get("host") or not config.get("phone"):
                logger.info(f"Device {device_id} not configured (missing host or phone), skipping")
                continue

            # Validate required fields for configured devices
            required_fields = ["host", "phone", "state", "area_code", "lat", "lon"]
            for field in required_fields:
                if not config.get(field):
                    raise ValueError(
                        f"Device {device_id} missing required field: {field}. "
                        f"Check MAC_MINI_DEVICE_{device_id}_* environment variables"
                    )

            device = MacMiniDevice(
                device_id=device_id,
                hostname=config["host"],
                phone_number=config["phone"],
                state=config["state"],
                area_code=config["area_code"],
                latitude=float(config["lat"]),
                longitude=float(config["lon"]),
                ssh_user=config.get("ssh_user", settings.MAC_MINI_SSH_USER),
                ssh_key_path=settings.MAC_MINI_SSH_KEY_PATH,
                ssh_port=int(config.get("ssh_port", 22)),
                script_path=config.get("script_path", settings.MAC_MINI_SCRIPT_PATH),
                db_path=config.get("db_path", settings.MAC_MINI_DB_PATH),
            )
            self._devices[device_id] = device
            self._rotation_queue.append(device)

            logger.info(
                f"Initialized Device {device_id}: {config['state']} "
                f"({config['phone']}) at {config['host']}"
            )

        if not self._devices:
            raise ValueError(
                "No Mac mini devices configured! Set at least MAC_MINI_DEVICE_1_HOST "
                "and other required Device 1 environment variables."
            )

        logger.info(f"Mac mini fleet initialized with {len(self._devices)} devices")

    @classmethod
    async def get_instance(cls) -> "MacMiniFleetManager":
        """Get the singleton instance of the fleet manager"""
        if cls._instance is None:
            async with cls._lock:
                if cls._instance is None:
                    cls._instance = cls()
        return cls._instance

    def select_device(
        self,
        lead_location: Optional[Any] = None,
        pinned_device_id: Optional[int] = None,
    ) -> Dict[str, Any]:
        """
        Select the best device for sending a message (no SSH, no sending).

        Used by the queue-based architecture where messages are queued with
        status='queued' and the Mac Mini agent picks them up.

        Routing priority:
        1. Conversation pinning (if pinned_device_id provided)
        2. Geographic routing (if lead_location provided)
        3. Round-robin fallback

        Returns:
            Dict with: device_id, from_phone, routing_type, device_state, distance_miles
        """
        if not self._devices:
            raise MacMiniFleetError("No Mac mini devices configured")

        # Sync health status from DB (source of truth updated by health_check_fleet Celery task).
        # The backend and Celery worker run in separate processes with separate in-memory singletons,
        # so we must read the DB to get accurate health state on every selection.
        try:
            from app.db.session import get_unscoped_session
            from app.models.sqlalchemy_models import MacMiniDevice as MacMiniDeviceModel
            _db = get_unscoped_session()
            try:
                db_devices = _db.query(MacMiniDeviceModel).all()
                for db_dev in db_devices:
                    if db_dev.id in self._devices:
                        self._devices[db_dev.id].is_healthy = db_dev.is_healthy and db_dev.is_active
            finally:
                _db.close()
        except Exception as e:
            logger.warning(f"Could not sync device health from DB, using in-memory state: {e}")

        # === CONVERSATION PINNING ===
        if pinned_device_id and pinned_device_id in self._devices:
            pinned = self._devices[pinned_device_id]
            if pinned.is_healthy:
                logger.info(f"Device selection: pinned to device {pinned.device_id}")
                return {
                    "device_id": pinned.device_id,
                    "from_phone": pinned.phone_number,
                    "routing_type": "conversation_pinned",
                    "device_state": pinned.state,
                    "distance_miles": None,
                }
            else:
                logger.warning(f"Pinned device {pinned_device_id} is unhealthy, falling back")

        # === GEOGRAPHIC ROUTING ===
        if lead_location and settings.MAC_MINI_USE_GEOGRAPHIC_ROUTING:
            from app.services.location_service import LocationService

            healthy_devices = [d for d in self._devices.values() if d.is_healthy]
            if healthy_devices:
                closest_device, distance, strategy = LocationService.find_closest_device(
                    lead_location, healthy_devices
                )
                if closest_device:
                    logger.info(
                        f"Device selection: geographic → device {closest_device.device_id} "
                        f"({closest_device.state}, strategy: {strategy})"
                    )
                    return {
                        "device_id": closest_device.device_id,
                        "from_phone": closest_device.phone_number,
                        "routing_type": strategy,
                        "device_state": closest_device.state,
                        "distance_miles": distance,
                    }

        # === ROUND-ROBIN FALLBACK ===
        # Pick first healthy device from rotation queue
        for device in self._rotation_queue:
            if device.is_healthy:
                logger.info(f"Device selection: round-robin → device {device.device_id}")
                return {
                    "device_id": device.device_id,
                    "from_phone": device.phone_number,
                    "routing_type": "round_robin",
                    "device_state": device.state,
                    "distance_miles": None,
                }

        # No healthy devices - pick first device anyway (agent will retry)
        first_device = next(iter(self._devices.values()))
        logger.warning(f"No healthy devices, defaulting to device {first_device.device_id}")
        return {
            "device_id": first_device.device_id,
            "from_phone": first_device.phone_number,
            "routing_type": "fallback_no_healthy",
            "device_state": first_device.state,
            "distance_miles": None,
        }

    async def send_message(
        self,
        to_phone: str,
        content: str,
        media_url: Optional[str] = None,
        lead_location: Optional[Any] = None,  # LeadLocation from location_service
        use_geographic_routing: bool = True,
        max_retries: int = 3,
        pinned_device_id: Optional[int] = None,
    ) -> Dict[str, Any]:
        """
        Send a message via the Mac mini fleet.

        Routing priority:
        0. Conversation pinning (if pinned_device_id provided):
           - Reuse the device that previously messaged this lead
           - Ensures leads always see the same phone number

        1. Geographic routing (if enabled and lead_location provided):
           - Exact state match: use device in same state
           - Closest distance: use geographically closest device
           - Fallback: use round-robin if no location detected

        2. Round-robin rotation (default fallback):
           - Get device from front of queue, use it, move to back
           - If device fails, try next device

        Args:
            to_phone: Recipient phone number
            content: Message content
            media_url: Optional media URL attachment
            lead_location: LeadLocation object with state/coordinates (for geographic routing)
            use_geographic_routing: Enable geographic routing strategy
            max_retries: Number of devices to try before giving up
            pinned_device_id: Device ID from a previous conversation (conversation pinning)

        Returns:
            Dict with keys: device_id, from_phone, message_id, status, routing_type, device_state

        Raises:
            MacMiniAllDevicesFailedError: If all available devices fail
        """
        if not settings.MAC_MINI_ENABLED:
            raise MacMiniFleetError("Mac mini fleet is disabled")

        if not self._devices:
            raise MacMiniFleetError("No Mac mini devices configured")

        # Normalize phone number
        to_phone = self._normalize_phone(to_phone)

        # === CONVERSATION PINNING (highest priority) ===
        if pinned_device_id and pinned_device_id in self._devices:
            pinned_device = self._devices[pinned_device_id]
            if pinned_device.is_healthy:
                try:
                    logger.info(
                        f"Conversation pinning: Device {pinned_device.device_id} "
                        f"({pinned_device.phone_number}) for {to_phone}"
                    )
                    message_id = await self._execute_applescript(
                        pinned_device, to_phone, content
                    )
                    pinned_device.last_used_at = datetime.utcnow()
                    pinned_device.total_messages_sent += 1
                    return {
                        "device_id": pinned_device.device_id,
                        "from_phone": pinned_device.phone_number,
                        "message_id": message_id,
                        "status": "sent",
                        "routing_type": "conversation_pinned",
                        "device_state": pinned_device.state,
                        "distance_miles": None,
                    }
                except (MacMiniSSHError, MacMiniScriptError) as e:
                    logger.warning(
                        f"Pinned device {pinned_device.device_id} failed: {e}, "
                        f"falling back to geographic/round-robin"
                    )
            else:
                logger.warning(
                    f"Pinned device {pinned_device_id} is unhealthy, "
                    f"falling back to geographic/round-robin"
                )

        # === GEOGRAPHIC ROUTING (if enabled) ===
        if use_geographic_routing and lead_location and settings.MAC_MINI_USE_GEOGRAPHIC_ROUTING:
            from app.services.location_service import LocationService

            healthy_devices = [d for d in self._devices.values() if d.is_healthy]
            closest_device, distance, strategy = LocationService.find_closest_device(
                lead_location, healthy_devices
            )

            if closest_device:
                try:
                    logger.info(
                        f"Geographic routing: Device {closest_device.device_id} "
                        f"({closest_device.state}) for lead in {lead_location.state} "
                        f"(strategy: {strategy})"
                    )

                    message_id = await self._execute_applescript(
                        closest_device, to_phone, content
                    )

                    closest_device.last_used_at = datetime.utcnow()
                    closest_device.total_messages_sent += 1

                    return {
                        "device_id": closest_device.device_id,
                        "from_phone": closest_device.phone_number,
                        "message_id": message_id,
                        "status": "sent",
                        "routing_type": strategy,
                        "device_state": closest_device.state,
                        "distance_miles": distance,
                    }

                except (MacMiniSSHError, MacMiniScriptError) as e:
                    logger.warning(
                        f"Geographic device {closest_device.device_id} failed: {e}, "
                        f"falling back to round-robin"
                    )
                    # Fall through to round-robin fallback

        # === FALLBACK: ROUND-ROBIN ROUTING ===
        failed_devices = []
        retries = 0
        max_attempts = min(max_retries, len(self._devices))

        while retries < max_attempts:
            try:
                async with self._queue_lock:
                    if not self._rotation_queue:
                        raise MacMiniFleetError("Rotation queue is empty")

                    device = self._rotation_queue.popleft()

                # Try to send message
                try:
                    logger.info(
                        f"Attempting to send message via device {device.device_id} "
                        f"({device.phone_number}) to {to_phone}"
                    )

                    message_id = await self._execute_applescript(
                        device, to_phone, content
                    )

                    # Update device stats
                    device.last_used_at = datetime.utcnow()
                    device.total_messages_sent += 1

                    # Rotate device to back of queue
                    async with self._queue_lock:
                        self._rotation_queue.append(device)

                    logger.info(
                        f"Message sent successfully via device {device.device_id}: {message_id}"
                    )

                    return {
                        "device_id": device.device_id,
                        "from_phone": device.phone_number,
                        "message_id": message_id,
                        "status": "sent",
                        "routing_type": "round_robin",
                        "device_state": device.state,
                        "distance_miles": None,
                    }

                except (MacMiniSSHError, MacMiniScriptError) as e:
                    # Device failed, log and move to next
                    device.failed_attempts += 1
                    failed_devices.append(f"Device {device.device_id}: {str(e)}")

                    # Return device to back of queue to try later
                    async with self._queue_lock:
                        self._rotation_queue.append(device)

                    logger.warning(
                        f"Device {device.device_id} failed: {e}. "
                        f"Trying next device..."
                    )

                    retries += 1
                    if retries < max_attempts:
                        await asyncio.sleep(1)  # Brief delay before retry

            except Exception as e:
                logger.error(f"Unexpected error in send_message: {e}")
                raise

        # All devices failed
        error_msg = "; ".join(failed_devices)
        logger.error(f"All {max_attempts} devices failed: {error_msg}")
        raise MacMiniAllDevicesFailedError(
            f"Failed to send message via all {max_attempts} devices: {error_msg}"
        )

    async def _execute_applescript(
        self, device: MacMiniDevice, phone: str, message: str
    ) -> str:
        """
        Execute AppleScript on a Mac mini to send a message.

        Args:
            device: Mac mini device to use
            phone: Recipient phone number
            message: Message content

        Returns:
            Message ID/handle from AppleScript

        Raises:
            MacMiniSSHError: If SSH connection fails
            MacMiniScriptError: If AppleScript execution fails
        """
        try:
            ssh_client = await self._get_ssh_connection(device)

            # Escape quotes in message for shell
            escaped_message = message.replace("'", "'\"'\"'")

            # Build osascript command
            cmd = f"osascript '{device.script_path}' '{phone}' '{escaped_message}'"

            logger.debug(f"Executing on {device.hostname}: {cmd}")

            stdin, stdout, stderr = ssh_client.exec_command(cmd, timeout=30)
            exit_code = stdout.channel.recv_exit_status()

            # Read output
            output = stdout.read().decode("utf-8").strip()
            error = stderr.read().decode("utf-8").strip()

            if exit_code != 0:
                raise MacMiniScriptError(
                    f"AppleScript failed on device {device.device_id}: {error}"
                )

            if not output:
                raise MacMiniScriptError(
                    f"No message ID returned from device {device.device_id}"
                )

            logger.debug(f"AppleScript returned: {output}")
            return output

        except (SSHException, NoValidConnectionsError) as e:
            raise MacMiniSSHError(
                f"SSH connection failed to {device.hostname}: {str(e)}"
            )
        except Exception as e:
            if isinstance(e, MacMiniScriptError):
                raise
            raise MacMiniScriptError(
                f"Failed to execute AppleScript on device {device.device_id}: {str(e)}"
            )

    async def read_messages_db(
        self, device: MacMiniDevice, since: datetime
    ) -> List[Dict[str, Any]]:
        """
        Read incoming messages from Mac mini's Messages database.

        Args:
            device: Mac mini device to query
            since: Only return messages after this timestamp

        Returns:
            List of message dicts with keys: rowid, text, phone_number, date, is_from_me

        Raises:
            MacMiniDatabaseError: If database query fails
        """
        try:
            ssh_client = await self._get_ssh_connection(device)

            # Convert datetime to Apple timestamp (nanoseconds since 2001-01-01)
            # macOS 10.13+ stores message.date in nanoseconds
            apple_epoch = datetime(2001, 1, 1)
            since_timestamp = int((since - apple_epoch).total_seconds() * 1_000_000_000)

            # SQL query to get messages sent TO the Mac mini phone number (inbound)
            query = f"""
            SELECT
                message.ROWID,
                message.text,
                message.date,
                handle.id as phone_number,
                message.is_from_me
            FROM message
            JOIN handle ON message.handle_id = handle.ROWID
            WHERE
                message.date > {since_timestamp}
                AND message.is_from_me = 0
                AND handle.id NOT LIKE '%@%'
            ORDER BY message.date DESC
            LIMIT 100;
            """

            # Execute sqlite3 query via SSH
            cmd = f'sqlite3 "{device.db_path}" "{query}"'
            logger.debug(f"Querying messages DB on {device.hostname}")

            stdin, stdout, stderr = ssh_client.exec_command(cmd, timeout=30)
            exit_code = stdout.channel.recv_exit_status()

            if exit_code != 0:
                error = stderr.read().decode("utf-8")
                raise MacMiniDatabaseError(
                    f"Failed to query messages DB on {device.device_id}: {error}"
                )

            # Parse results (pipe-separated)
            messages = []
            output = stdout.read().decode("utf-8").strip()

            if not output:
                return messages

            for line in output.split("\n"):
                if not line.strip():
                    continue

                parts = line.split("|")
                if len(parts) >= 5:
                    try:
                        message_dict = {
                            "rowid": int(parts[0]),
                            "text": parts[1],
                            "date": int(parts[2]),
                            "phone_number": parts[3],
                            "is_from_me": int(parts[4]),
                        }
                        messages.append(message_dict)
                    except (ValueError, IndexError) as e:
                        logger.warning(f"Failed to parse message line: {line}: {e}")
                        continue

            logger.info(f"Found {len(messages)} new messages on device {device.device_id}")
            return messages

        except MacMiniDatabaseError:
            raise
        except (SSHException, NoValidConnectionsError) as e:
            raise MacMiniDatabaseError(
                f"SSH connection failed to {device.hostname} for database query: {str(e)}"
            )
        except Exception as e:
            raise MacMiniDatabaseError(
                f"Failed to read messages DB on device {device.device_id}: {str(e)}"
            )

    async def check_device_health(self, device_id: int) -> bool:
        """
        Check if a device is healthy by testing SSH connection.

        Args:
            device_id: Device ID to check (1-4)

        Returns:
            True if device is healthy, False otherwise
        """
        if device_id not in self._devices:
            logger.warning(f"Device {device_id} not found in fleet")
            return False

        device = self._devices[device_id]

        try:
            ssh_client = await self._get_ssh_connection(device)

            # Simple health check: execute 'echo' command
            stdin, stdout, stderr = ssh_client.exec_command("echo 'health_check'", timeout=5)
            exit_code = stdout.channel.recv_exit_status()

            is_healthy = exit_code == 0
            device.is_healthy = is_healthy
            device.last_health_check = datetime.utcnow()

            logger.debug(f"Device {device_id} health check: {'OK' if is_healthy else 'FAILED'}")
            return is_healthy

        except Exception as e:
            logger.warning(f"Health check failed for device {device_id}: {e}")
            device.is_healthy = False
            device.last_health_check = datetime.utcnow()
            return False

    async def _get_ssh_connection(self, device: MacMiniDevice) -> paramiko.SSHClient:
        """
        Get or create SSH connection to a device.

        Args:
            device: Device to connect to

        Returns:
            Paramiko SSHClient instance

        Raises:
            MacMiniSSHError: If connection fails
        """
        # Return existing connection if available and healthy
        if device.device_id in self._ssh_connection_pool:
            existing_client = self._ssh_connection_pool[device.device_id]
            try:
                # Test connection
                existing_client.exec_command("echo 'test'", timeout=5)
                return existing_client
            except Exception as e:
                logger.warning(
                    f"Existing SSH connection to device {device.device_id} failed: {e}"
                )
                # Connection is dead, remove it
                del self._ssh_connection_pool[device.device_id]

        # Create new connection
        try:
            client = paramiko.SSHClient()
            client.set_missing_host_key_policy(paramiko.AutoAddPolicy())

            logger.debug(
                f"Establishing SSH connection to {device.hostname}:{device.ssh_port} "
                f"as {device.ssh_user} with key {device.ssh_key_path}"
            )

            client.connect(
                hostname=device.hostname,
                port=device.ssh_port,
                username=device.ssh_user,
                key_filename=device.ssh_key_path,
                timeout=settings.MAC_MINI_SSH_TIMEOUT,
                auth_timeout=settings.MAC_MINI_SSH_TIMEOUT,
                banner_timeout=settings.MAC_MINI_SSH_TIMEOUT,
            )

            self._ssh_connection_pool[device.device_id] = client
            logger.info(f"SSH connection established to device {device.device_id}")
            return client

        except (SSHException, NoValidConnectionsError) as e:
            raise MacMiniSSHError(
                f"Failed to establish SSH connection to {device.hostname}: {str(e)}"
            )
        except Exception as e:
            raise MacMiniSSHError(f"SSH connection error to device {device.device_id}: {str(e)}")

    def get_fleet_status(self) -> Dict[str, Any]:
        """
        Get status of all devices in the fleet.

        Returns:
            Dict with fleet status and per-device information
        """
        devices_status = []
        healthy_count = 0

        for device_id in sorted(self._devices.keys()):
            device = self._devices[device_id]
            is_healthy = device.is_healthy

            if is_healthy:
                healthy_count += 1

            devices_status.append(
                {
                    "device_id": device_id,
                    "hostname": device.hostname,
                    "phone_number": device.phone_number,
                    "is_healthy": is_healthy,
                    "last_health_check": device.last_health_check.isoformat()
                    if device.last_health_check
                    else None,
                    "last_used_at": device.last_used_at.isoformat()
                    if device.last_used_at
                    else None,
                    "total_messages_sent": device.total_messages_sent,
                    "failed_attempts": device.failed_attempts,
                }
            )

        # Get rotation order
        rotation_order = [
            d.device_id
            for d in self._rotation_queue
            if d in self._devices.values()
        ]

        return {
            "enabled": settings.MAC_MINI_ENABLED,
            "total_devices": len(self._devices),
            "healthy_devices": healthy_count,
            "rotation_queue": rotation_order,
            "devices": devices_status,
            "timestamp": datetime.utcnow().isoformat(),
        }

    def _normalize_phone(self, phone: str) -> str:
        """
        Normalize phone number to E.164 format.

        Args:
            phone: Phone number in any format

        Returns:
            Phone number in +1XXXXXXXXXX format
        """
        import re

        # Remove non-digit characters except +
        cleaned = re.sub(r"[^\d+]", "", phone)

        # Add country code if missing
        if not cleaned.startswith("+"):
            if len(cleaned) == 10:
                cleaned = "+1" + cleaned
            elif len(cleaned) == 11 and cleaned.startswith("1"):
                cleaned = "+" + cleaned

        return cleaned


def get_mac_mini_fleet_manager() -> MacMiniFleetManager:
    """
    Get the singleton Mac mini fleet manager instance.

    This is a synchronous wrapper that returns the instance.
    Use get_instance() for async context.

    Returns:
        MacMiniFleetManager singleton instance
    """
    if MacMiniFleetManager._instance is None:
        MacMiniFleetManager._instance = MacMiniFleetManager()

    return MacMiniFleetManager._instance
