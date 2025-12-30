"""
Payer-Specific Rules Service for B.E.N.

Enhanced parsing rules and payer-specific logic for behavioral health insurance verification.
Different payers have different response formats, carve-out arrangements, and benefit structures.

This service:
1. Identifies payer-specific quirks and handles them
2. Applies enhanced parsing for known behavioral health payers
3. Provides payer-specific recommendations and alerts
4. Maps carve-out relationships (e.g., Optum manages BCBS mental health)
"""

from typing import Dict, Any, Optional, List, Tuple
from loguru import logger


class PayerRulesService:
    """
    Service for applying payer-specific parsing rules and enhancements.

    Known behavioral health payer patterns:
    - Aetna: Often uses Optum for MH/SA carve-out
    - UHC/Optum: Primary behavioral health administrator
    - BCBS: Varies by state, often has Magellan or Beacon carve-outs
    - Cigna: Uses Evernorth for behavioral health
    - Humana: Often has separate MH benefits
    - Medicaid: State-specific MCOs with varying benefits
    - Medicare: Part A/B distinctions for MH vs SA
    """

    # Payer ID patterns and their behavioral health configurations
    PAYER_CONFIGS = {
        # Aetna
        "AETNA": {
            "name": "Aetna",
            "mh_carveout_likely": True,
            "common_carveouts": ["Optum", "Beacon"],
            "auth_phone_default": "1-800-424-4042",
            "special_notes": [
                "Aetna often requires prior auth for residential (30+ days)",
                "EAP benefits may be separate - check for EAP visits first",
            ],
            "service_code_mappings": {
                "MH": "A4",  # Aetna may use A4 for psychiatric
            },
            "benefit_parsing_hints": {
                "look_for_eap": True,
                "residential_code": "BH",  # Residential Psychiatric Treatment
                "detox_code": "BJ",  # Residential SA Treatment
            },
        },

        # UnitedHealthcare / Optum
        "OPTUM": {
            "name": "Optum / UnitedHealthcare",
            "mh_carveout_likely": False,  # They ARE the carve-out
            "auth_phone_default": "1-800-788-4005",
            "special_notes": [
                "Optum handles MH/SA for many other payers",
                "Level of care assessments often required",
                "Concurrent review every 7-14 days for residential",
            ],
            "benefit_parsing_hints": {
                "check_loca": True,  # Level of Care Assessment
                "concurrent_review_days": 7,
            },
        },

        "UHC": {
            "name": "UnitedHealthcare",
            "parent": "OPTUM",
            "mh_carveout_likely": True,
            "common_carveouts": ["Optum"],
            "auth_phone_default": "1-800-999-0011",
            "special_notes": [
                "MH benefits typically managed by Optum",
                "Check for both medical and behavioral networks",
            ],
        },

        # Blue Cross Blue Shield (varies by state)
        "BCBS": {
            "name": "Blue Cross Blue Shield",
            "mh_carveout_likely": True,
            "common_carveouts": ["Magellan", "Beacon", "Optum", "Carelon"],
            "auth_phone_default": None,  # Varies by state
            "special_notes": [
                "BCBS benefits vary significantly by state",
                "Always verify network status with provider NPI",
                "Federal Employee Plan (FEP) has different rules",
            ],
            "state_specific_carveouts": {
                "TX": "Magellan",
                "FL": "Beacon",
                "CA": "Optum",
                "NY": "Beacon",
            },
        },

        # Cigna / Evernorth
        "CIGNA": {
            "name": "Cigna",
            "mh_carveout_likely": True,
            "common_carveouts": ["Evernorth", "Cigna Behavioral"],
            "auth_phone_default": "1-800-274-4672",
            "special_notes": [
                "Cigna uses Evernorth for behavioral health",
                "Telehealth MH visits often have different copay",
                "Check for Cigna Behavioral-specific benefits",
            ],
            "benefit_parsing_hints": {
                "telehealth_separate": True,
            },
        },

        # Humana
        "HUMANA": {
            "name": "Humana",
            "mh_carveout_likely": True,
            "common_carveouts": ["Humana Behavioral Health"],
            "auth_phone_default": "1-800-448-6262",
            "special_notes": [
                "Medicare Advantage plans have different MH rules",
                "Commercial and Medicare often mixed in responses",
            ],
            "benefit_parsing_hints": {
                "check_medicare_type": True,
            },
        },

        # Medicare
        "MEDICARE": {
            "name": "Medicare",
            "mh_carveout_likely": False,
            "auth_phone_default": None,
            "special_notes": [
                "Part A covers inpatient psychiatric (190 lifetime days)",
                "Part B covers outpatient MH services (80% after deductible)",
                "Medicare Advantage (Part C) has varying MH benefits",
                "No prior auth for traditional Medicare, but MAPs may require",
            ],
            "benefit_parsing_hints": {
                "lifetime_psych_days": 190,
                "part_a_covers": ["inpatient_psych", "residential_if_hospital"],
                "part_b_covers": ["outpatient_mh", "php", "iop"],
            },
        },

        # Medicaid (general - states vary)
        "MEDICAID": {
            "name": "Medicaid",
            "mh_carveout_likely": True,  # Often managed by MCOs
            "common_carveouts": ["Varies by state MCO"],
            "auth_phone_default": None,
            "special_notes": [
                "Benefits vary significantly by state",
                "Most states use managed care organizations (MCOs)",
                "IMD exclusion may affect residential coverage",
                "EPSDT for under-21 provides enhanced coverage",
            ],
            "benefit_parsing_hints": {
                "check_imd_exclusion": True,  # Institutions for Mental Disease
                "epsdt_under_21": True,
            },
        },

        # Magellan (often a carve-out administrator)
        "MAGELLAN": {
            "name": "Magellan Health",
            "mh_carveout_likely": False,  # They ARE the carve-out
            "auth_phone_default": "1-800-788-4005",
            "special_notes": [
                "Magellan administers MH/SA for many employers and payers",
                "Clinical calls often required for authorization",
                "Peer-to-peer reviews common for denials",
            ],
        },

        # Beacon / Carelon
        "BEACON": {
            "name": "Beacon Health Options / Carelon",
            "mh_carveout_likely": False,  # They ARE the carve-out
            "auth_phone_default": "1-800-274-6289",
            "special_notes": [
                "Now part of Elevance Health (Anthem/BCBS)",
                "Common carve-out for BCBS plans",
                "Level of care criteria-based authorization",
            ],
        },

        # Tricare
        "TRICARE": {
            "name": "Tricare",
            "mh_carveout_likely": True,
            "common_carveouts": ["Health Net Federal"],
            "auth_phone_default": "1-844-872-4681",
            "special_notes": [
                "Active duty vs dependent coverage differences",
                "ECHO program for autism services",
                "Limited network for residential treatment",
                "East/West region contract differences",
            ],
            "benefit_parsing_hints": {
                "check_sponsor_status": True,
            },
        },
    }

    # Common benefit code interpretations for behavioral health
    BENEFIT_CODE_INTERPRETATIONS = {
        # Coverage status codes
        "1": "Active Coverage",
        "2": "Active - Full Risk Capitation",
        "3": "Active - Services Capitated",
        "4": "Active - Services Capitated to Primary Care Physician",
        "5": "Active - Pending Investigation",
        "6": "Inactive",
        "7": "Inactive - Pending Eligibility Update",
        "8": "Inactive - Pending Investigation",

        # Benefit type codes most relevant to behavioral health
        "C": "Deductible",
        "A": "Co-Insurance",
        "B": "Co-Payment",
        "CB": "Coverage Basis (days/visits)",
        "F": "Limitations",
        "G": "Out of Pocket (Stop Loss)",
        "I": "Non-Covered",
        "Y": "Covered Service",
        "N": "Not Covered Service",
        "W": "Other Source of Data",

        # Time qualifiers
        "23": "Calendar Year",
        "24": "Year to Date",
        "25": "Contract Year",
        "26": "Episode",
        "27": "Visit",
        "29": "Lifetime",
        "32": "Day",
        "33": "Admit",
        "34": "Week",
    }

    # Service type codes relevant to behavioral health treatment
    BEHAVIORAL_HEALTH_SERVICE_CODES = {
        "MH": ("Mental Health", "General mental health services"),
        "A4": ("Psychiatric", "Psychiatric services"),
        "A5": ("Psychiatric - Inpatient", "Inpatient psychiatric care"),
        "A6": ("Psychotherapy", "Psychotherapy services"),
        "A7": ("Psychiatric - Outpatient", "Outpatient psychiatric care"),
        "A8": ("Psychiatric - Partial Hospitalization", "PHP for psychiatric"),
        "AI": ("Substance Abuse - Facility", "Inpatient/residential SA"),
        "AJ": ("Substance Abuse - Outpatient", "Outpatient SA treatment"),
        "AK": ("Substance Abuse", "General substance abuse services"),
        "82": ("Partial Hospitalization (Psychiatric)", "PHP psychiatric"),
        "83": ("Partial Hospitalization (Substance Abuse)", "PHP substance abuse"),
        "BH": ("Residential Psychiatric Treatment", "Residential MH"),
        "BJ": ("Residential Substance Abuse Treatment", "Residential SA"),
    }

    def __init__(self):
        self.logger = logger

    def identify_payer(self, payer_id: str, payer_name: Optional[str] = None) -> Dict[str, Any]:
        """
        Identify payer and return configuration.

        Args:
            payer_id: Stedi payer ID
            payer_name: Optional payer name for fuzzy matching

        Returns:
            Payer configuration dict or generic config
        """
        # Normalize payer ID
        payer_id_upper = payer_id.upper()

        # Direct match
        if payer_id_upper in self.PAYER_CONFIGS:
            config = self.PAYER_CONFIGS[payer_id_upper].copy()
            config["matched_by"] = "payer_id"
            return config

        # Check for partial matches
        for key, config in self.PAYER_CONFIGS.items():
            if key in payer_id_upper:
                result = config.copy()
                result["matched_by"] = "partial_match"
                return result

        # Fuzzy match on name if provided
        if payer_name:
            payer_name_upper = payer_name.upper()
            for key, config in self.PAYER_CONFIGS.items():
                if key in payer_name_upper or config.get("name", "").upper() in payer_name_upper:
                    result = config.copy()
                    result["matched_by"] = "name_match"
                    return result

        # Return generic config
        return {
            "name": payer_name or payer_id,
            "mh_carveout_likely": True,  # Assume carve-out is possible
            "special_notes": [
                "Payer not in known database - verify carve-out status",
                "Contact payer directly for behavioral health benefits",
            ],
            "matched_by": "generic",
        }

    def enhance_parsed_response(
        self,
        parsed_data: Dict[str, Any],
        payer_id: str,
        payer_name: Optional[str] = None,
        raw_response: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """
        Apply payer-specific enhancements to parsed eligibility data.

        Args:
            parsed_data: Already-parsed eligibility data
            payer_id: Stedi payer ID
            payer_name: Optional payer name
            raw_response: Optional raw 271 response for deep parsing

        Returns:
            Enhanced parsed data with payer-specific additions
        """
        enhanced = parsed_data.copy()

        # Get payer config
        payer_config = self.identify_payer(payer_id, payer_name)

        # Add payer-specific notes
        enhanced["payer_specific_notes"] = payer_config.get("special_notes", [])
        enhanced["carveout_likely"] = payer_config.get("mh_carveout_likely", False)
        enhanced["common_carveouts"] = payer_config.get("common_carveouts", [])

        # Add default auth phone if not in response
        if not enhanced.get("prior_auth_phone") and payer_config.get("auth_phone_default"):
            enhanced["prior_auth_phone_suggested"] = payer_config.get("auth_phone_default")

        # Apply payer-specific parsing hints
        hints = payer_config.get("benefit_parsing_hints", {})

        # Check for EAP if applicable
        if hints.get("look_for_eap") and raw_response:
            eap_benefits = self._extract_eap_benefits(raw_response)
            if eap_benefits:
                enhanced["eap_benefits"] = eap_benefits

        # Medicare-specific enhancements
        if payer_id.upper() in ["MEDICARE", "CMS"]:
            enhanced = self._enhance_medicare(enhanced, raw_response)

        # Medicaid-specific enhancements
        if payer_id.upper() == "MEDICAID" or "MEDICAID" in (payer_name or "").upper():
            enhanced = self._enhance_medicaid(enhanced, raw_response)

        # Detect carve-out from response
        carveout_info = self._detect_carveout(raw_response or {})
        if carveout_info:
            enhanced["detected_carveout"] = carveout_info

        # Add warnings and recommendations
        enhanced["warnings"] = self._generate_warnings(enhanced, payer_config)
        enhanced["recommendations"] = self._generate_recommendations(enhanced, payer_config)

        return enhanced

    def _extract_eap_benefits(self, raw_response: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        """Extract Employee Assistance Program benefits from response."""
        benefits = raw_response.get("benefitsInformation", [])

        for benefit in benefits:
            service_types = benefit.get("serviceTypes", [])
            if any("EAP" in str(st).upper() or "EMPLOYEE ASSIST" in str(st).upper() for st in service_types):
                return {
                    "visits_allowed": benefit.get("benefitQuantity"),
                    "benefit_amount": benefit.get("benefitAmount"),
                    "additional_info": benefit.get("additionalInformation", []),
                }
        return None

    def _enhance_medicare(self, parsed: Dict[str, Any], raw_response: Optional[Dict]) -> Dict[str, Any]:
        """Apply Medicare-specific enhancements."""
        # Check if Medicare Part A or B
        if raw_response:
            benefits = raw_response.get("benefitsInformation", [])
            for benefit in benefits:
                plan_coverage = benefit.get("planCoverage", "")
                if "PART A" in plan_coverage.upper():
                    parsed["medicare_part"] = "A"
                elif "PART B" in plan_coverage.upper():
                    parsed["medicare_part"] = "B"
                elif "ADVANTAGE" in plan_coverage.upper() or "PART C" in plan_coverage.upper():
                    parsed["medicare_part"] = "C"

        # Medicare-specific notes
        if parsed.get("medicare_part") == "A":
            parsed.setdefault("payer_specific_notes", []).append(
                "Medicare Part A: 190 lifetime psychiatric inpatient days"
            )
        elif parsed.get("medicare_part") == "B":
            parsed.setdefault("payer_specific_notes", []).append(
                "Medicare Part B: 80% coverage for outpatient MH after deductible"
            )

        return parsed

    def _enhance_medicaid(self, parsed: Dict[str, Any], raw_response: Optional[Dict]) -> Dict[str, Any]:
        """Apply Medicaid-specific enhancements."""
        parsed.setdefault("payer_specific_notes", []).extend([
            "Medicaid benefits vary by state - verify with state Medicaid office",
            "IMD exclusion may affect residential coverage for ages 21-64",
        ])
        return parsed

    def _detect_carveout(self, raw_response: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        """Detect carve-out administrator from response."""
        benefits = raw_response.get("benefitsInformation", [])

        carveout_keywords = ["MAGELLAN", "BEACON", "OPTUM", "EVERNORTH", "CARELON", "CIGNA BEHAV"]

        for benefit in benefits:
            # Check related entities for carve-out indicators
            related_entities = benefit.get("relatedEntities", [])
            for entity in related_entities:
                entity_name = entity.get("organizationName", "").upper()
                for keyword in carveout_keywords:
                    if keyword in entity_name:
                        return {
                            "name": entity.get("organizationName"),
                            "phone": entity.get("communicationsNumber"),
                            "entity_type": entity.get("entityType"),
                        }

            # Check additional info for carve-out mentions
            additional_info = benefit.get("additionalInformation", [])
            for info in additional_info:
                info_upper = str(info).upper()
                for keyword in carveout_keywords:
                    if keyword in info_upper:
                        return {
                            "name": keyword.title(),
                            "source": "additional_info",
                            "raw_text": info,
                        }

        return None

    def _generate_warnings(self, parsed: Dict[str, Any], payer_config: Dict[str, Any]) -> List[str]:
        """Generate warnings based on parsed data and payer config."""
        warnings = []

        # Coverage warnings
        if not parsed.get("is_active"):
            warnings.append("COVERAGE NOT ACTIVE - Verify with payer before admission")

        # Carve-out warning
        if payer_config.get("mh_carveout_likely") and not parsed.get("detected_carveout"):
            warnings.append("Payer likely uses MH/SA carve-out - verify with payer")

        # Prior auth warning
        if parsed.get("prior_auth_required"):
            warnings.append("PRIOR AUTHORIZATION REQUIRED for admission")

        # Low remaining benefits
        if parsed.get("mh_inpatient_days_remaining") is not None:
            if parsed["mh_inpatient_days_remaining"] < 10:
                warnings.append(f"LOW MH INPATIENT DAYS: Only {parsed['mh_inpatient_days_remaining']} remaining")

        if parsed.get("sa_inpatient_days_remaining") is not None:
            if parsed["sa_inpatient_days_remaining"] < 10:
                warnings.append(f"LOW SA INPATIENT DAYS: Only {parsed['sa_inpatient_days_remaining']} remaining")

        # High deductible warning
        if parsed.get("ind_deductible_remaining") and parsed["ind_deductible_remaining"] > 2000:
            warnings.append(f"HIGH DEDUCTIBLE REMAINING: ${parsed['ind_deductible_remaining']:,.2f}")

        return warnings

    def _generate_recommendations(self, parsed: Dict[str, Any], payer_config: Dict[str, Any]) -> List[str]:
        """Generate recommendations based on parsed data."""
        recommendations = []

        # Carve-out recommendation
        if parsed.get("carveout_likely") and parsed.get("common_carveouts"):
            carveouts = ", ".join(parsed["common_carveouts"][:3])
            recommendations.append(f"Verify behavioral health administrator (common: {carveouts})")

        # Prior auth recommendation
        if parsed.get("prior_auth_required"):
            phone = parsed.get("prior_auth_phone") or parsed.get("prior_auth_phone_suggested")
            if phone:
                recommendations.append(f"Call prior auth: {phone}")
            else:
                recommendations.append("Obtain prior authorization before admission")

        # Network verification
        recommendations.append("Verify in-network status with your facility NPI")

        # EAP recommendation
        if parsed.get("eap_benefits"):
            recommendations.append("EAP benefits detected - may cover initial sessions")

        return recommendations

    def get_service_code_description(self, code: str) -> Tuple[str, str]:
        """Get human-readable description for a service type code."""
        if code in self.BEHAVIORAL_HEALTH_SERVICE_CODES:
            return self.BEHAVIORAL_HEALTH_SERVICE_CODES[code]
        return (code, "Unknown service type")

    def get_benefit_code_description(self, code: str) -> str:
        """Get human-readable description for a benefit code."""
        return self.BENEFIT_CODE_INTERPRETATIONS.get(code, f"Unknown code: {code}")


# Singleton instance
payer_rules_service = PayerRulesService()
