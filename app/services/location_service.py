"""
Location detection and geographic routing for Mac mini fleet.

Detects lead location from phone number, address, or form data,
then routes messages through the geographically closest Mac mini device.
"""
import logging
import re
from typing import Optional, List
from dataclasses import dataclass
from datetime import datetime

logger = logging.getLogger(__name__)


@dataclass
class LeadLocation:
    """Detected location of a lead"""
    state: Optional[str]  # "CA", "FL", "NY", "IL"
    city: Optional[str] = None
    area_code: Optional[str] = None  # "312", "424", "561", "917"
    latitude: Optional[float] = None
    longitude: Optional[float] = None
    confidence: float = 0.0  # 0.0-1.0
    source: str = ""  # "phone_number", "address", "form_responses"


class LocationService:
    """
    Detect lead location from multiple sources and find
    the geographically closest Mac mini device.
    """

    # Area code to state mapping (US)
    AREA_CODE_TO_STATE = {
        # California
        "212": "NY", "347": "NY", "646": "NY", "718": "NY", "917": "NY", "929": "NY",
        # New York
        "415": "CA", "510": "CA", "650": "CA", "707": "CA", "909": "CA", "424": "CA",
        "818": "CA", "408": "CA", "559": "CA", "661": "CA", "760": "CA", "831": "CA",
        # Florida
        "305": "FL", "407": "FL", "561": "FL", "813": "FL", "954": "FL", "239": "FL",
        "352": "FL", "386": "FL", "727": "FL", "772": "FL", "863": "FL",
        # Illinois
        "312": "IL", "773": "IL", "630": "IL", "815": "IL", "217": "IL", "331": "IL",
        "224": "IL", "779": "IL", "847": "IL", "708": "IL",
    }

    # State center coordinates (for distance calculation)
    STATE_COORDINATES = {
        "CA": (34.0522, -118.2437),  # Los Angeles
        "FL": (26.7153, -80.0534),   # West Palm Beach
        "NY": (40.7128, -74.0060),   # New York City
        "IL": (41.8781, -87.6298),   # Chicago
    }

    @staticmethod
    def extract_state_from_phone(phone_number: str) -> Optional[str]:
        """
        Extract state from phone number's area code.

        Args:
            phone_number: Phone in format +1XXXXXXXXXX or (XXX) XXX-XXXX or XXX-XXX-XXXX

        Returns:
            State code (e.g., "CA") or None
        """
        # Extract digits only
        digits = re.sub(r'[^\d]', '', phone_number)

        if len(digits) < 3:
            from app.core.pii_masking import mask_phone
            logger.warning(f"Phone number too short: {mask_phone(phone_number)}")
            return None

        # Area code is first 3 digits (or digits[1:4] if includes +1)
        if digits.startswith('1'):
            area_code = digits[1:4]
        else:
            area_code = digits[0:3]

        state = LocationService.AREA_CODE_TO_STATE.get(area_code)

        if state:
            logger.debug(f"Extracted state {state} from area code {area_code}")
        else:
            logger.debug(f"Unknown area code {area_code}")

        return state

    @staticmethod
    def extract_state_from_address(address: str) -> Optional[str]:
        """
        Extract state from address string.

        Args:
            address: Address string (e.g., "123 Main St, San Francisco, CA 94110")

        Returns:
            State code (e.g., "CA") or None
        """
        if not address:
            return None

        # Look for 2-letter state abbreviation at end
        state_match = re.search(r'\b([A-Z]{2})\b\s*(\d{5})?$', address.strip())
        if state_match:
            state = state_match.group(1)
            logger.debug(f"Extracted state {state} from address: {address}")
            return state

        logger.debug(f"Could not extract state from address: {address}")
        return None

    @staticmethod
    def detect_lead_location(
        lead_phone: Optional[str] = None,
        lead_address: Optional[str] = None,
        form_responses: Optional[dict] = None,
        lead_city: Optional[str] = None,
    ) -> Optional[LeadLocation]:
        """
        Detect lead location from multiple sources in priority order.

        Priority:
        1. Phone number (area code) - 95% confidence
        2. Street address - 85% confidence
        3. Form responses (state field) - 80% confidence
        4. None if cannot detect

        Args:
            lead_phone: Lead's phone number
            lead_address: Lead's street address
            form_responses: Form submission data (may contain state)
            lead_city: Lead's city

        Returns:
            LeadLocation with state and confidence, or None
        """
        detected_state = None
        source = None
        area_code = None
        confidence = 0.0

        # 1. Try phone number (highest confidence)
        if lead_phone:
            detected_state = LocationService.extract_state_from_phone(lead_phone)
            if detected_state:
                digits = re.sub(r'[^\d]', '', lead_phone)
                if digits.startswith('1'):
                    area_code = digits[1:4]
                else:
                    area_code = digits[0:3]
                source = "phone_number"
                confidence = 0.95

        # 2. Try address (medium-high confidence)
        if not detected_state and lead_address:
            detected_state = LocationService.extract_state_from_address(lead_address)
            if detected_state:
                source = "address"
                confidence = 0.85

        # 3. Try form responses (medium confidence)
        if not detected_state and form_responses:
            for key in ["state", "State", "address", "Address", "location", "Location"]:
                if key in form_responses:
                    value = form_responses[key]
                    if isinstance(value, str):
                        detected_state = LocationService.extract_state_from_address(value)
                        if detected_state:
                            source = "form_responses"
                            confidence = 0.80
                            logger.debug(f"Extracted state {detected_state} from form field {key}")
                            break

        # Return result
        if detected_state:
            coords = LocationService.STATE_COORDINATES.get(detected_state)
            return LeadLocation(
                state=detected_state,
                area_code=area_code,
                latitude=coords[0] if coords else None,
                longitude=coords[1] if coords else None,
                city=lead_city,
                confidence=confidence,
                source=source,
            )

        logger.debug("Could not detect lead location from any source")
        return None

    @staticmethod
    def calculate_distance(
        lat1: float, lon1: float,
        lat2: float, lon2: float
    ) -> float:
        """
        Calculate distance between two coordinates using Haversine formula.

        Args:
            lat1, lon1: Lead coordinates
            lat2, lon2: Device coordinates

        Returns:
            Distance in miles
        """
        from math import radians, sin, cos, sqrt, atan2

        R = 3959  # Earth radius in miles

        lat1_rad = radians(lat1)
        lon1_rad = radians(lon1)
        lat2_rad = radians(lat2)
        lon2_rad = radians(lon2)

        dlat = lat2_rad - lat1_rad
        dlon = lon2_rad - lon1_rad

        a = sin(dlat / 2) ** 2 + cos(lat1_rad) * cos(lat2_rad) * sin(dlon / 2) ** 2
        c = 2 * atan2(sqrt(a), sqrt(1 - a))

        distance = R * c
        return distance

    @staticmethod
    def find_closest_device(
        lead_location: LeadLocation,
        available_devices: List,  # List[MacMiniDevice]
    ):
        """
        Find the geographically closest device to the lead.

        Strategy (in order):
        1. Exact state match (e.g., CA lead → CA device)
        2. Closest device by distance
        3. First available device (fallback)

        Args:
            lead_location: Detected lead location
            available_devices: List of healthy Mac mini devices

        Returns:
            (closest_device, distance_miles, strategy_used) or (None, None, None)
        """
        if not available_devices:
            logger.warning("No available devices for geographic routing")
            return None, None, None

        # Strategy 1: Exact state match (highest priority)
        if lead_location.state:
            for device in available_devices:
                if device.state == lead_location.state:
                    logger.info(
                        f"Geographic routing: Found exact state match - "
                        f"Device {device.device_id} ({device.state}) for lead in {lead_location.state}"
                    )
                    return device, 0.0, "exact_state_match"

        # Strategy 2: Closest by coordinates
        if lead_location.latitude and lead_location.longitude:
            closest_device = None
            closest_distance = float('inf')

            for device in available_devices:
                if device.latitude and device.longitude:
                    distance = LocationService.calculate_distance(
                        lead_location.latitude,
                        lead_location.longitude,
                        device.latitude,
                        device.longitude,
                    )
                    logger.debug(
                        f"Distance from lead to Device {device.device_id} "
                        f"({device.state}): {distance:.1f} miles"
                    )

                    if distance < closest_distance:
                        closest_distance = distance
                        closest_device = device

            if closest_device:
                logger.info(
                    f"Geographic routing: Found closest device - "
                    f"Device {closest_device.device_id} ({closest_device.state}) "
                    f"at {closest_distance:.1f} miles"
                )
                return closest_device, closest_distance, "closest_distance"

        # Strategy 3: Fallback to first available
        logger.warning(
            f"Geographic routing: Using fallback - "
            f"no exact state match or coordinates, using first available device"
        )
        return available_devices[0], None, "fallback"
