"""
Smart Payer Matching Service for B.E.N.

Uses Stedi's Search Payers API to find the correct trading partner IDs.
This ensures we always use valid, up-to-date payer IDs from Stedi's network.

Features:
- Real-time payer search via Stedi API
- State-based filtering
- Eligibility check support filtering
- Caching to reduce API calls
"""

from typing import List, Dict, Optional, Any, Tuple
from dataclasses import dataclass, field
from loguru import logger
import httpx
import os
import re
from datetime import datetime, timedelta


# Member ID patterns: (regex, payer_name_keyword, confidence_boost)
# Used to identify likely payer from member ID format alone.
MEMBER_ID_PATTERNS: List[Tuple[str, str, int]] = [
    # Medicare MBI: 1 digit, 1 alpha (not S/L/O/I/B/Z), 1 digit, 1 alpha-or-digit, 1 alpha, 1 digit,
    #               1 alpha-or-digit, 1 alpha-or-digit, 2 digits  (e.g. 1EG4-TE5-MK72)
    (r"^[1-9][AC-HJ-NP-RT-Y]\d[AC-HJ-NP-RT-Y0-9][AC-HJ-NP-RT-Y]\d[AC-HJ-NP-RT-Y0-9]{2}\d{2}$", "medicare", 60),
    # UnitedHealthcare: 9-digit all-numeric OR starts with U + alphanumeric.
    # The bare 9-digit pattern is intentionally low-confidence: Ambetter (Centene
    # markets), some Medicaid plans, and a handful of TPAs also issue 9-digit
    # numeric IDs. Keep the suggestion (so member-ID-only flows still surface
    # UHC) but don't let it dominate state/name signals or out-score a
    # normalizer-matched canonical brand (which lands at confidence 90).
    (r"^\d{9}$", "united", 15),
    (r"^U[A-Z0-9]{6,11}$", "united", 50),
    # Aetna: starts with W
    (r"^W[A-Z0-9]{7,11}$", "aetna", 55),
    # Cigna: starts with U (lower priority than UHC)
    (r"^U\d{9}$", "cigna", 35),
    # Anthem Blue Cross CA: A + digit + letter + 9 digits (e.g. A7D987212601)
    (r"^A\d[A-Z]\d{9}$", "anthem blue cross", 65),
    # BCBS/BlueCard: alpha prefix (1-5 chars) + 6-12 digits
    # BlueCard uses 2-4 char alpha prefixes to identify the home plan (e.g. VMY, XEE, VMYH)
    (r"^[A-Z]{1,5}\d{6,12}$", "blue cross", 45),
    # Humana: starts with H
    (r"^H[0-9]{8,10}$", "humana", 50),
    # Medicaid: typically all-numeric, 8-14 digits. Same low-confidence tier
    # as bare 9-digit UHC — the shape is broad (TPAs, Ambetter, ASO trust
    # plans, marketplace carriers all issue IDs in this range), so the boost
    # is just a faint nudge that lets a state-match (+40) or a normalizer-
    # matched canonical brand (90) win cleanly.
    (r"^\d{8,14}$", "medicaid", 15),
]

# BlueCard alpha prefix → BCBS home plan (Stedi trading partner ID, display name, state).
# These 2-4 char prefixes on BCBS member IDs identify which regional plan owns the policy.
# When we can extract this prefix we can route to the right plan without knowing the state.
BCBS_ALPHA_PREFIX_MAP: Dict[str, Dict[str, str]] = {
    # BCBS Federal Employee Program (FEP / "BlueCross BlueShield FEP")
    # FEP enrollment codes are always "R" + 8 digits (OPM standard).
    # No single national Stedi trading partner exists for FEP — route via the
    # BlueCard hub (BCBS Texas = QDTRP); the 271 "Administered By" field
    # identifies the servicing home-plan state.
    "R":   {"name": "BCBS Federal Employee Program (FEP)", "state": None, "stedi_id": "QDTRP"},
    # Florida Blue — route direct to ULXRI (the BCBSF trading partner ID).
    # Without stedi_id, the resolver falls through to the QDTRP BlueCard hub,
    # which returns 271s where payer.name = "BLUE CROSS AND BLUE SHIELD OF TEXAS"
    # (the hub identifies itself, not the home plan). Direct routing yields a
    # cleaner 271 and avoids spurious "administered by BCBS-TX" noise. Confirmed
    # via Robbie Carlisle 2026-05-20 probe — ULXRI accepted the inquiry.
    "VMY": {"name": "Florida Blue (BCBS of Florida)", "state": "FL", "stedi_id": "ULXRI"},
    "XEE": {"name": "Florida Blue (BCBS of Florida)", "state": "FL", "stedi_id": "ULXRI"},
    "YHJ": {"name": "Florida Blue (BCBS of Florida)", "state": "FL", "stedi_id": "ULXRI"},
    "PFP": {"name": "Florida Blue (BCBS of Florida)", "state": "FL", "stedi_id": "ULXRI"},
    "VGR": {"name": "Florida Blue (BCBS of Florida)", "state": "FL", "stedi_id": "ULXRI"},
    "MIF": {"name": "Florida Blue (BCBS of Florida)", "state": "FL", "stedi_id": "ULXRI"},
    # XJJ — Florida Blue BLUEOPTIONS / state-employee (STATE ACCOUNT) plans.
    "XJJ": {"name": "Florida Blue (BCBS of Florida)", "state": "FL", "stedi_id": "ULXRI"},
    # XJB — Florida Blue employer-group prefix (e.g. Jerry Favaza, 2026-02-04
    # leads import). Same routing path as the other XJ-prefixed FL entries.
    "XJB": {"name": "Florida Blue (BCBS of Florida)", "state": "FL", "stedi_id": "ULXRI"},
    # BCBS of Texas
    "ZCO": {"name": "Blue Cross Blue Shield of Texas", "state": "TX"},
    "QMP": {"name": "Blue Cross Blue Shield of Texas", "state": "TX"},
    "INQ": {"name": "Blue Cross Blue Shield of Texas", "state": "TX"},
    "TXX": {"name": "Blue Cross Blue Shield of Texas", "state": "TX"},
    "RXX": {"name": "Blue Cross Blue Shield of Texas", "state": "TX"},
    "BEG": {"name": "Blue Cross Blue Shield of Texas", "state": "TX"},
    "UWS": {"name": "Blue Cross Blue Shield of Texas", "state": "TX"},  # Anthem BCBS CT BlueCard via TX
    "TXA": {"name": "Blue Cross Blue Shield of Texas", "state": "TX"},
    "TXB": {"name": "Blue Cross Blue Shield of Texas", "state": "TX"},
    "TXC": {"name": "Blue Cross Blue Shield of Texas", "state": "TX"},
    "TXD": {"name": "Blue Cross Blue Shield of Texas", "state": "TX"},
    # BCBS of Illinois (also Anthem IL)
    # Direct stedi_id="DTQAZ" so the verification skips the BlueCard hub
    # (QDTRP), which only returns a thin "Active + contact home plan" 271
    # without copays/deductibles/OON. Routing direct yields the full 271.
    "BCX": {"name": "Blue Cross Blue Shield of Illinois", "state": "IL", "stedi_id": "DTQAZ"},
    "VNS": {"name": "Blue Cross Blue Shield of Illinois", "state": "IL", "stedi_id": "DTQAZ"},
    "BCB": {"name": "Blue Cross Blue Shield of Illinois", "state": "IL", "stedi_id": "DTQAZ"},
    "SMW": {"name": "Blue Cross Blue Shield of Illinois", "state": "IL", "stedi_id": "DTQAZ"},
    # BCBS of North Carolina
    "YYY": {"name": "Blue Cross Blue Shield of North Carolina", "state": "NC"},
    "YRA": {"name": "Blue Cross Blue Shield of North Carolina", "state": "NC"},
    "BCA": {"name": "Blue Cross Blue Shield of North Carolina", "state": "NC"},
    "BCN": {"name": "Blue Cross Blue Shield of North Carolina", "state": "NC"},
    # BCBS of Massachusetts
    "XPO": {"name": "Blue Cross Blue Shield of Massachusetts", "state": "MA"},
    "BFZ": {"name": "Blue Cross Blue Shield of Massachusetts", "state": "MA"},
    "XPR": {"name": "Blue Cross Blue Shield of Massachusetts", "state": "MA"},
    # BCBS of Michigan
    "YQD": {"name": "Blue Cross Blue Shield of Michigan", "state": "MI"},
    "PIY": {"name": "Blue Cross Blue Shield of Michigan", "state": "MI"},
    "BCM": {"name": "Blue Cross Blue Shield of Michigan", "state": "MI"},
    # Highmark (PA / WV / DE)
    "PHX": {"name": "Highmark Blue Cross Blue Shield (PA)", "state": "PA"},
    "MNK": {"name": "Highmark Blue Cross Blue Shield (PA)", "state": "PA"},
    "PNG": {"name": "Highmark Blue Cross Blue Shield (PA)", "state": "PA"},
    "BSB": {"name": "Highmark Blue Cross Blue Shield (PA)", "state": "PA"},
    # Highmark Delaware — DDE is the BlueCard prefix for Highmark BCBS of Delaware.
    # Stedi has a dedicated payer for it; route direct instead of via BlueCard hub.
    "DDE": {"name": "Highmark Blue Cross Blue Shield of Delaware", "state": "DE", "stedi_id": "ILQUL"},
    # BCBS of Alabama
    "MBN": {"name": "Blue Cross Blue Shield of Alabama", "state": "AL"},
    "QEA": {"name": "Blue Cross Blue Shield of Alabama", "state": "AL"},
    # BCBS of South Carolina
    "RKF": {"name": "Blue Cross Blue Shield of South Carolina", "state": "SC"},
    "QSC": {"name": "Blue Cross Blue Shield of South Carolina", "state": "SC"},
    # BCBS of Tennessee
    "RDC": {"name": "BlueCross BlueShield of Tennessee", "state": "TN"},
    "BCT": {"name": "BlueCross BlueShield of Tennessee", "state": "TN"},
    "QTN": {"name": "BlueCross BlueShield of Tennessee", "state": "TN"},
    # Anthem BCBS California — direct stedi_id="LAESW" routes around the
    # BCBS-TX BlueCard hub (QDTRP), which otherwise returns the responding
    # plan as "Blue Cross Blue Shield of Texas" with the real home plan
    # buried in administered_by. Confirmed against a live 271 for PWF on
    # 2026-05-21 (Deanna Giron).
    "PFH": {"name": "Anthem Blue Cross of California", "state": "CA"},
    "MBJ": {"name": "Anthem Blue Cross of California", "state": "CA"},
    "BCL": {"name": "Anthem Blue Cross of California", "state": "CA"},
    "PWF": {"name": "Anthem Blue Cross of California", "state": "CA", "stedi_id": "LAESW"},
    # Blue Shield of California (distinct from Anthem Blue Cross of CA — they
    # are two separate payers serving the same state). Stedi ID="TAUOB".
    # VBG confirmed against a live 271 on 2026-05-21 (Esther Vargas, employer
    # group W0128567 "COMMUNITY HUMAN SERVICES" — a CA-based nonprofit).
    # The public BlueCard directory reported VBG as Anthem BCBS Maine, but
    # Stedi's 271 returned BSCA's CMS ID 100935 with a CA employer group —
    # the empirical 271 wins over scraped directory data.
    "VBG": {"name": "Blue Shield of California", "state": "CA", "stedi_id": "TAUOB"},
    # Anthem BCBS Georgia
    "KNS": {"name": "Anthem Blue Cross Blue Shield of Georgia", "state": "GA"},
    "BCG": {"name": "Anthem Blue Cross Blue Shield of Georgia", "state": "GA"},
    # Anthem BCBS Virginia
    "RWJ": {"name": "Anthem Blue Cross Blue Shield of Virginia", "state": "VA"},
    "BCV": {"name": "Anthem Blue Cross Blue Shield of Virginia", "state": "VA"},
    # Anthem BCBS Indiana
    "INB": {"name": "Anthem Blue Cross Blue Shield of Indiana", "state": "IN"},
    "QBE": {"name": "Anthem Blue Cross Blue Shield of Indiana", "state": "IN"},
    # Anthem BCBS Kentucky
    "KYB": {"name": "Anthem Blue Cross Blue Shield of Kentucky", "state": "KY"},
    "KNT": {"name": "Anthem Blue Cross Blue Shield of Kentucky", "state": "KY"},
    # Anthem BCBS Colorado
    "COB": {"name": "Anthem Blue Cross Blue Shield of Colorado", "state": "CO"},
    "QBH": {"name": "Anthem Blue Cross Blue Shield of Colorado", "state": "CO"},
    # Anthem BCBS Missouri
    "MOB": {"name": "Anthem Blue Cross Blue Shield of Missouri", "state": "MO"},
    # Anthem BCBS Nevada
    "NVB": {"name": "Anthem Blue Cross Blue Shield of Nevada", "state": "NV"},
    # Anthem BCBS Ohio
    "OHB": {"name": "Anthem Blue Cross Blue Shield of Ohio", "state": "OH"},
    # Anthem BCBS Wisconsin
    "WIB": {"name": "Anthem Blue Cross Blue Shield of Wisconsin", "state": "WI"},
    # Anthem BCBS Connecticut (Anthem submits BlueCard via TX routing — "Administered By" shows CT)
    "CTB": {"name": "Blue Cross Blue Shield of Texas", "state": "TX"},
    # BCBS of Kansas City
    "SKP": {"name": "Blue Cross Blue Shield of Kansas City", "state": "MO"},
    # Regence (OR/WA/ID/UT)
    "ZKK": {"name": "Regence BlueCross BlueShield", "state": "OR"},
    "ZWP": {"name": "Regence BlueCross BlueShield", "state": "WA"},
    # BCBS of Louisiana
    "LBS": {"name": "Blue Cross Blue Shield of Louisiana", "state": "LA"},
    # Capital BlueCross (PA)
    "CBP": {"name": "Capital BlueCross (Pennsylvania)", "state": "PA"},
    # Independence Blue Cross (PA)
    "IBC": {"name": "Independence Blue Cross (Pennsylvania)", "state": "PA"},
    # Horizon BCBS New Jersey
    "HMN": {"name": "Horizon Blue Cross Blue Shield of New Jersey", "state": "NJ"},
    "XLP": {"name": "Horizon Blue Cross Blue Shield of New Jersey", "state": "NJ"},
    "NJB": {"name": "Horizon Blue Cross Blue Shield of New Jersey", "state": "NJ"},
    # Empire BlueCross BlueShield (NY)
    "EMP": {"name": "Empire BlueCross BlueShield (New York)", "state": "NY"},
    "NYB": {"name": "Empire BlueCross BlueShield (New York)", "state": "NY"},
    "ZGT": {"name": "Empire BlueCross BlueShield (New York)", "state": "NY"},
    # Excellus BCBS (NY - upstate)
    "EXC": {"name": "Excellus BlueCross BlueShield (New York)", "state": "NY"},
    # BCBS of Minnesota
    "MPA": {"name": "Blue Cross Blue Shield of Minnesota", "state": "MN"},
    "MNB": {"name": "Blue Cross Blue Shield of Minnesota", "state": "MN"},
    # Premera BCBS (WA/AK)
    "PNW": {"name": "Premera Blue Cross (Washington)", "state": "WA"},
    "WAB": {"name": "Premera Blue Cross (Washington)", "state": "WA"},
    # BCBS of Arizona
    "AZB": {"name": "Blue Cross Blue Shield of Arizona", "state": "AZ"},
    "PHO": {"name": "Blue Cross Blue Shield of Arizona", "state": "AZ"},
    # CareFirst BCBS (MD/DC/Northern VA)
    "CFB": {"name": "CareFirst BlueCross BlueShield (Maryland/DC)", "state": "MD"},
    "DCB": {"name": "CareFirst BlueCross BlueShield (Maryland/DC)", "state": "DC"},
    # Wellmark BCBS (Iowa/South Dakota)
    "IAW": {"name": "Wellmark Blue Cross Blue Shield (Iowa)", "state": "IA"},
    "IAB": {"name": "Wellmark Blue Cross Blue Shield (Iowa)", "state": "IA"},
    "IWM": {"name": "Wellmark Blue Cross Blue Shield (Iowa)", "state": "IA"},
    "SDW": {"name": "Wellmark Blue Cross Blue Shield (South Dakota)", "state": "SD"},
    # BCBS of Montana
    "MTB": {"name": "Blue Cross Blue Shield of Montana", "state": "MT"},
    # BCBS of Wyoming
    "WYB": {"name": "Blue Cross Blue Shield of Wyoming", "state": "WY"},
    # BCBS of North Dakota
    "NDB": {"name": "Blue Cross Blue Shield of North Dakota", "state": "ND", "stedi_id": "AWBDZ"},
    "YQJ": {"name": "Blue Cross Blue Shield of North Dakota", "state": "ND", "stedi_id": "AWBDZ"},
    # BCBS of Nebraska
    "NEB": {"name": "Blue Cross Blue Shield of Nebraska", "state": "NE"},
    # BCBS of Oklahoma
    "OKB": {"name": "Blue Cross Blue Shield of Oklahoma", "state": "OK"},
    # BCBS of Mississippi
    "MSB": {"name": "Blue Cross Blue Shield of Mississippi", "state": "MS"},
    # BCBS of Arkansas (Arkansas Blue Cross)
    "ARB": {"name": "Arkansas Blue Cross and Blue Shield", "state": "AR"},
    "ARK": {"name": "Arkansas Blue Cross and Blue Shield", "state": "AR"},
    # BCBS of Rhode Island
    "RIB": {"name": "Blue Cross Blue Shield of Rhode Island", "state": "RI"},
    # BCBS of Vermont
    "VTB": {"name": "Blue Cross Blue Shield of Vermont", "state": "VT"},
    # HMSA (Hawaii)
    "HSA": {"name": "HMSA (Hawaii Medical Service Association)", "state": "HI"},
    "HHI": {"name": "HMSA (Hawaii Medical Service Association)", "state": "HI"},
    # BCBS of New Mexico
    "NMB": {"name": "Blue Cross Blue Shield of New Mexico", "state": "NM"},
    # BCBS of Kansas
    "KSB": {"name": "Blue Cross Blue Shield of Kansas", "state": "KS"},
}


@dataclass
class PayerInfo:
    """Payer information from Stedi."""
    id: str  # Stedi trading partner ID (e.g., "QDTRP")
    name: str  # Display name (e.g., "Blue Cross Blue Shield of Texas")
    aliases: List[str] = field(default_factory=list)  # Alternative names/IDs
    states: List[str] = field(default_factory=list)  # Operating states
    supports_eligibility: bool = True
    primary_payer_id: str = ""  # Primary EDI payer ID (e.g., "G84980")
    confidence_score: int = 0  # 0-100: how confident we are this is the right payer


class StediPayerCache:
    """Simple cache for Stedi payer search results."""

    def __init__(self, ttl_minutes: int = 60):
        self.ttl = timedelta(minutes=ttl_minutes)
        self._cache: Dict[str, tuple[datetime, Any]] = {}

    def get(self, key: str) -> Optional[Any]:
        if key in self._cache:
            timestamp, value = self._cache[key]
            if datetime.now() - timestamp < self.ttl:
                return value
            del self._cache[key]
        return None

    def set(self, key: str, value: Any):
        self._cache[key] = (datetime.now(), value)

    def clear(self):
        self._cache.clear()


class SmartPayerService:
    """
    Smart payer matching service using Stedi's Search Payers API.

    Provides real-time payer search with the correct Stedi trading partner IDs.
    """

    STEDI_API_BASE = "https://healthcare.us.stedi.com/2024-04-01"

    def __init__(self):
        self.api_key = os.getenv("STEDI_API_KEY", "")
        self.cache = StediPayerCache(ttl_minutes=60)

        if not self.api_key:
            logger.warning("STEDI_API_KEY not set - payer search will fail")

    def _get_headers(self) -> Dict[str, str]:
        return {
            "Authorization": f"Key {self.api_key}",
            "Content-Type": "application/json",
        }

    def extract_bcbs_alpha_prefix(self, member_id: str) -> str:
        """
        Extract the BlueCard alpha prefix from a BCBS member ID.

        BCBS member IDs start with 2-5 alpha characters that identify the home plan.
        e.g. 'VMYH75857160'  -> 'VMY' (first 3 chars is the standard BlueCard prefix)
             'XEE12345678'   -> 'XEE'
             'UWSNE5903385'  -> 'UWS' (5-char prefix, truncated to 3 for map lookup)

        Special case: a single 'R' followed by 8 digits is the FEP (Federal Employee
        Program) format — returned as 'R' so the caller can route it to FEP.
        """
        member_id_clean = member_id.strip().upper()
        # FEP: R + 8 digits (per OPM enrollment code standard)
        if re.match(r'^R\d{8}$', member_id_clean):
            return "R"
        match = re.match(r'^([A-Z]{2,5})\d', member_id_clean)
        if match:
            prefix = match.group(1)
            return prefix[:3]  # Standard BlueCard prefix is 3 chars
        return ""

    def lookup_bcbs_by_prefix(self, member_id: str, db: Optional[Any] = None) -> Optional[Dict[str, str]]:
        """
        Look up BCBS home plan from member ID alpha prefix.

        Resolution order:
          1. Static BCBS_ALPHA_PREFIX_MAP (curated, in-code).
          2. Learned mappings table (`bcbs_prefix_mappings`) populated from prior
             271 responses where `administered_by_name` identified the real home
             plan. Only consulted when `db` is provided.
          3. BlueCard hub fallback (QDTRP). The 271's `administered_by_name` will
             identify the real plan — record_learned_mapping() persists it so the
             next check for the same prefix routes direct.

        Returns dict with 'name', 'state', 'stedi_id' if known, else the QDTRP
        fallback. Never returns None for a valid BCBS-shaped member ID.
        """
        prefix = self.extract_bcbs_alpha_prefix(member_id)
        if not prefix:
            return None

        # 1. Static map (fast, no API or DB hit)
        if prefix in BCBS_ALPHA_PREFIX_MAP:
            logger.info(f"BCBS alpha prefix '{prefix}' matched (static): {BCBS_ALPHA_PREFIX_MAP[prefix]['name']}")
            return BCBS_ALPHA_PREFIX_MAP[prefix]

        # 2. Learned mappings from prior 271s
        if db is not None:
            try:
                from sqlalchemy import text as _sa_text
                row = db.execute(
                    _sa_text(
                        "SELECT home_plan_name, home_plan_state, stedi_payer_id "
                        "FROM bcbs_prefix_mappings WHERE prefix = :prefix"
                    ),
                    {"prefix": prefix},
                ).first()
                if row and row[2]:  # stedi_payer_id must be present to route direct
                    logger.info(
                        f"BCBS alpha prefix '{prefix}' matched (learned): {row[0]} "
                        f"→ {row[2]}"
                    )
                    return {"name": row[0], "state": row[1], "stedi_id": row[2]}
            except Exception as e:
                logger.warning(f"Learned-mappings lookup failed for prefix '{prefix}': {e}")

        # 3. Stedi payer search — ask Stedi if any payer record advertises this
        # alpha prefix via its aliases. Cheaper than a full 270 round-trip, and
        # often returns a usable home-plan stedi_id when the prefix is documented
        # in Stedi's directory but missing from our static map.
        try:
            search_results = self.search_payers(prefix, limit=10)
            # Prefer results whose aliases contain the prefix (high-confidence match)
            for payer in search_results:
                aliases_upper = [str(a).strip().upper() for a in (payer.aliases or [])]
                if prefix in aliases_upper:
                    logger.info(
                        f"BCBS alpha prefix '{prefix}' matched via Stedi search aliases: "
                        f"{payer.name} ({payer.id})"
                    )
                    state = payer.states[0] if payer.states else None
                    return {"name": payer.name, "state": state, "stedi_id": payer.id}
        except Exception as e:
            logger.warning(f"Stedi payer search fallback failed for prefix '{prefix}': {e}")

        # 4. Last resort: BCBS-TX BlueCard hub. The 271's `administered_by_name`
        # will identify the real home plan; record_learned_mapping() should be
        # called by the caller after the response to cache the discovery so the
        # next check for the same prefix routes direct.
        logger.info(
            f"BCBS alpha prefix '{prefix}' not in static, learned map, or Stedi search "
            f"— routing via BlueCard (BCBS Texas). 'Administered By' in 271 response "
            f"will identify the actual home plan."
        )
        return {"name": "Blue Cross Blue Shield of Texas", "state": "TX", "stedi_id": "QDTRP"}

    def record_learned_mapping(
        self,
        db: Any,
        member_id: str,
        home_plan_name: str,
        home_plan_state: Optional[str] = None,
        stedi_payer_id: Optional[str] = None,
    ) -> None:
        """
        Cache a learned prefix → home plan mapping from a 271 response.

        Called after a BlueCard hub query (QDTRP) returns `administered_by_name`
        identifying the real home plan. Subsequent lookups for the same prefix
        will then route direct via lookup_bcbs_by_prefix's learned-map branch.

        Idempotent: ON CONFLICT updates last_seen_at + seen_count.
        """
        prefix = self.extract_bcbs_alpha_prefix(member_id)
        if not prefix:
            return
        # Don't cache static entries — the in-code map is authoritative for those.
        if prefix in BCBS_ALPHA_PREFIX_MAP:
            return
        if not home_plan_name:
            return
        try:
            from sqlalchemy import text as _sa_text
            db.execute(
                _sa_text(
                    """
                    INSERT INTO bcbs_prefix_mappings
                        (prefix, home_plan_name, home_plan_state, stedi_payer_id, source, first_seen_at, last_seen_at, seen_count)
                    VALUES
                        (:prefix, :name, :state, :stedi_id, 'learned', NOW(), NOW(), 1)
                    ON CONFLICT (prefix) DO UPDATE SET
                        home_plan_name = EXCLUDED.home_plan_name,
                        home_plan_state = COALESCE(EXCLUDED.home_plan_state, bcbs_prefix_mappings.home_plan_state),
                        stedi_payer_id = COALESCE(EXCLUDED.stedi_payer_id, bcbs_prefix_mappings.stedi_payer_id),
                        last_seen_at = NOW(),
                        seen_count = bcbs_prefix_mappings.seen_count + 1
                    """
                ),
                {
                    "prefix": prefix,
                    "name": home_plan_name,
                    "state": home_plan_state,
                    "stedi_id": stedi_payer_id,
                },
            )
            db.commit()
            logger.info(
                f"Recorded learned BCBS prefix mapping: {prefix} → {home_plan_name} "
                f"(stedi_id={stedi_payer_id or 'none'})"
            )
        except Exception as e:
            logger.warning(f"Failed to record learned BCBS prefix mapping '{prefix}': {e}")
            try:
                db.rollback()
            except Exception:
                pass

    async def search_payers_async(
        self,
        query: str,
        state: Optional[str] = None,
        limit: int = 20,
    ) -> List[PayerInfo]:
        """
        Search for payers via Stedi API (async version).

        Args:
            query: Search term (e.g., "Blue Shield", "Aetna")
            state: Two-letter state code to filter by
            limit: Maximum results (10-100)

        Returns:
            List of PayerInfo with valid Stedi trading partner IDs
        """
        cache_key = f"{query.lower()}:{state or 'all'}:{limit}"
        cached = self.cache.get(cache_key)
        if cached:
            logger.debug(f"Cache hit for payer search: {query}")
            return cached

        params = {
            "query": query,
            "pageSize": max(10, min(limit, 100)),  # Stedi requires pageSize >= 10
            "eligibilityCheck": "SUPPORTED",  # Only return payers that support eligibility
        }

        if state:
            params["operatingStates"] = state.upper()

        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                response = await client.get(
                    f"{self.STEDI_API_BASE}/payers/search",
                    headers=self._get_headers(),
                    params=params,
                )

                if response.status_code != 200:
                    logger.error(f"Stedi payer search failed: {response.status_code} - {response.text}")
                    return self._get_fallback_payers(query, state)

                data = response.json()
                payers = self._parse_payer_response(data)

                self.cache.set(cache_key, payers)
                logger.info(f"Stedi payer search: '{query}' returned {len(payers)} results")
                return payers

        except Exception as e:
            logger.error(f"Stedi payer search error: {e}")
            return self._get_fallback_payers(query, state)

    def _score_payers(
        self,
        payers: List[PayerInfo],
        state: Optional[str],
        member_id: Optional[str],
    ) -> List[PayerInfo]:
        """
        Score and sort payers by confidence. Higher score = better match.

        Scoring:
          +40       payer operates in the patient's state
          +25       payer is the only state-specific result (unambiguous)
          +15..+65  member ID matches payer's known pattern (boost varies per
                    pattern — distinctive prefixes like W/H/A get high boosts;
                    ambiguous shapes like bare 9-digit numeric get low)
        """
        if not state and not member_id:
            return payers

        state_upper = state.upper() if state else None

        # Pre-compute member ID pattern match once
        member_id_boosts: Dict[str, int] = {}
        if member_id:
            member_id_clean = member_id.strip().upper()
            for pattern, keyword, boost in MEMBER_ID_PATTERNS:
                if re.match(pattern, member_id_clean, re.IGNORECASE):
                    for payer in payers:
                        if keyword in payer.name.lower() or any(keyword in a.lower() for a in payer.aliases):
                            member_id_boosts[payer.id] = max(member_id_boosts.get(payer.id, 0), boost)

        # Count how many state-specific payers exist (for "only one" bonus)
        state_specific_count = sum(1 for p in payers if state_upper and state_upper in p.states) if state_upper else 0

        scored = []
        for payer in payers:
            score = 0
            if state_upper and state_upper in payer.states:
                score += 40
                if state_specific_count == 1:
                    score += 25  # Unambiguous state match
            if payer.id in member_id_boosts:
                score += member_id_boosts[payer.id]
            payer.confidence_score = score
            scored.append(payer)

        scored.sort(key=lambda p: p.confidence_score, reverse=True)

        # If member ID was provided and only 1 result came back, it's unambiguous — boost to auto-select
        if member_id and len(scored) == 1:
            scored[0].confidence_score = max(scored[0].confidence_score, 70)

        return scored

    def suggest_payers_for_member_id(
        self,
        member_id: str,
        state: Optional[str] = None,
    ) -> List[PayerInfo]:
        """
        Suggest payers based on member ID pattern alone.

        For BCBS member IDs, uses the BlueCard alpha prefix to identify the specific
        home plan — no state needed. Falls back to generic keyword search.
        """
        member_id_clean = member_id.strip().upper()
        matched_keywords: List[str] = []

        for pattern, keyword, _boost in MEMBER_ID_PATTERNS:
            if re.match(pattern, member_id_clean, re.IGNORECASE):
                if keyword not in matched_keywords:
                    matched_keywords.append(keyword)

        if not matched_keywords:
            return []

        results: Dict[str, PayerInfo] = {}

        # For BCBS: try alpha prefix lookup first — this gives us the specific state plan
        # without needing the patient's state (e.g. VMY → Florida Blue)
        if "blue cross" in matched_keywords:
            prefix_info = self.lookup_bcbs_by_prefix(member_id_clean)
            if prefix_info:
                # We know the exact home plan — search for it by name
                plan_payers = self.search_payers(
                    prefix_info["name"],
                    state=prefix_info.get("state"),
                    limit=5,
                )
                for p in plan_payers:
                    if p.id not in results:
                        results[p.id] = p
                # Also search by state to catch any Stedi ID variations
                if prefix_info.get("state") and not plan_payers:
                    state_payers = self.search_payers("blue cross", state=prefix_info["state"], limit=5)
                    for p in state_payers:
                        if p.id not in results:
                            results[p.id] = p
            else:
                # Prefix not in local map — search Stedi with the raw prefix
                # (e.g. "VMY blue cross") and hope Stedi knows it
                prefix = self.extract_bcbs_alpha_prefix(member_id_clean)
                if prefix:
                    prefix_payers = self.search_payers(f"{prefix} blue cross", limit=5)
                    for p in prefix_payers:
                        if "blue" in p.name.lower() and p.id not in results:
                            results[p.id] = p
                # Always include generic blue cross results as fallback
                generic_payers = self.search_payers("blue cross", state=state, limit=10)
                for p in generic_payers:
                    if p.id not in results:
                        results[p.id] = p
            matched_keywords = [k for k in matched_keywords if k != "blue cross"]

        # Handle remaining non-BCBS keywords normally
        for keyword in matched_keywords:
            payers = self.search_payers(keyword, state=state, limit=10)
            for p in payers:
                if p.id not in results:
                    results[p.id] = p

        return self._score_payers(list(results.values()), state, member_id)

    def search_payers(
        self,
        query: str,
        state: Optional[str] = None,
        member_id: Optional[str] = None,
        limit: int = 20,
    ) -> List[PayerInfo]:
        """
        Search for payers via Stedi API (sync version).

        Results are scored and sorted by confidence when state or member_id provided:
          - State-specific payers ranked above national ones
          - Member ID pattern matches ranked highest

        Returns:
            List of PayerInfo sorted by confidence_score descending
        """
        cache_key = f"{query.lower()}:{state or 'all'}:{limit}"
        cached = self.cache.get(cache_key)
        if cached:
            logger.debug(f"Cache hit for payer search: {query}")
            payers = cached
        else:
            params = {
                "query": query,
                "pageSize": max(10, min(limit, 100)),  # Stedi requires pageSize >= 10
                "eligibilityCheck": "SUPPORTED",
            }

            if state:
                params["operatingStates"] = state.upper()

            try:
                with httpx.Client(timeout=10.0) as client:
                    response = client.get(
                        f"{self.STEDI_API_BASE}/payers/search",
                        headers=self._get_headers(),
                        params=params,
                    )

                    if response.status_code != 200:
                        logger.error(f"Stedi payer search failed: {response.status_code} - {response.text}")
                        payers = self._get_fallback_payers(query, state)
                    else:
                        data = response.json()
                        payers = self._parse_payer_response(data)
                        self.cache.set(cache_key, payers)
                        logger.info(f"Stedi payer search: '{query}' returned {len(payers)} results")

            except Exception as e:
                logger.error(f"Stedi payer search error: {e}")
                payers = self._get_fallback_payers(query, state)

        return self._score_payers(payers, state, member_id)

    def _parse_payer_response(self, data: Dict) -> List[PayerInfo]:
        """Parse Stedi API response into PayerInfo objects."""
        payers = []

        items = data.get("items", [])
        for item in items:
            # Payer data is nested under "payer" key
            payer_data = item.get("payer", {})
            if not payer_data:
                continue

            # Check if eligibility is supported
            transaction_support = payer_data.get("transactionSupport", {})
            eligibility_status = transaction_support.get("eligibilityCheck", "")
            if eligibility_status != "SUPPORTED":
                continue

            payer = PayerInfo(
                id=payer_data.get("stediId", ""),  # This is the Stedi trading partner ID
                name=payer_data.get("displayName", ""),
                aliases=payer_data.get("aliases", []),
                states=payer_data.get("operatingStates", []),
                supports_eligibility=True,
                primary_payer_id=payer_data.get("primaryPayerId", ""),
            )
            payers.append(payer)

        return payers

    def _get_fallback_payers(self, query: str, state: Optional[str] = None) -> List[PayerInfo]:
        """
        Return common payers as fallback when API fails.
        These are hardcoded with known Stedi IDs from their documentation.
        """
        fallback_payers = [
            # Major national payers — verified Stedi trading partner IDs
            PayerInfo(id="HPQRS", name="Aetna", states=[], supports_eligibility=True),
            PayerInfo(id="HGJLR", name="Cigna", states=[], supports_eligibility=True),
            PayerInfo(id="KMQTZ", name="UnitedHealthcare", states=[], supports_eligibility=True),
            PayerInfo(id="UYORK", name="Humana", states=[], supports_eligibility=True),
            PayerInfo(id="UWTOI", name="UMR (UnitedHealthcare)", states=[], supports_eligibility=True),
            PayerInfo(id="PHRMB", name="Health Net", states=[], supports_eligibility=True),
            # BCBS by state — verified Stedi trading partner IDs
            PayerInfo(id="QDTRP", name="Blue Cross Blue Shield of Texas", states=["TX"], supports_eligibility=True),
            PayerInfo(id="DTQAZ", name="Blue Cross Blue Shield of Illinois", states=["IL"], supports_eligibility=True),
            PayerInfo(id="UPICO", name="Blue Cross Blue Shield of North Carolina", states=["NC"], supports_eligibility=True),
            PayerInfo(id="ULXRI", name="Florida Blue (Blue Cross Blue Shield of Florida)", states=["FL"], supports_eligibility=True),
            PayerInfo(id="TAUOB", name="Blue Shield of California", states=["CA"], supports_eligibility=True),
            PayerInfo(id="LAESW", name="Anthem Blue Cross of California", states=["CA"], supports_eligibility=True),
            PayerInfo(id="EWDCI", name="Blue Cross Blue Shield of Massachusetts", states=["MA"], supports_eligibility=True),
            PayerInfo(id="VDCLI", name="Blue Cross Blue Shield of Georgia", states=["GA"], supports_eligibility=True),
            PayerInfo(id="SPWHX", name="Blue Cross Blue Shield of Michigan", states=["MI"], supports_eligibility=True),
            PayerInfo(id="DCIYM", name="Blue Cross Blue Shield of Alabama", states=["AL"], supports_eligibility=True),
            PayerInfo(id="NYNYD", name="Blue Cross Blue Shield of South Carolina", states=["SC"], supports_eligibility=True),
            PayerInfo(id="AGBDX", name="Blue Cross Blue Shield of Mississippi", states=["MS"], supports_eligibility=True),
            PayerInfo(id="SRICT", name="Highmark Blue Cross Blue Shield", states=["PA"], supports_eligibility=True),
            PayerInfo(id="DACBS", name="Independence Blue Cross", states=["PA"], supports_eligibility=True),
            PayerInfo(id="OUVRH", name="CareFirst BlueCross BlueShield", states=["MD", "DC"], supports_eligibility=True),
            PayerInfo(id="OLQXL", name="Empire BlueCross BlueShield", states=["NY"], supports_eligibility=True),
            PayerInfo(id="PYJGI", name="Wellmark Blue Cross Blue Shield", states=["IA", "SD"], supports_eligibility=True),
            PayerInfo(id="HAOYV", name="Blue Cross of Idaho", states=["ID"], supports_eligibility=True),
            PayerInfo(id="LSJBA", name="Regence BlueCross BlueShield", states=["OR", "WA"], supports_eligibility=True),
            PayerInfo(id="BSNZF", name="Premera Blue Cross", states=["WA", "AK"], supports_eligibility=True),
        ]

        query_lower = query.lower()
        filtered = [p for p in fallback_payers if query_lower in p.name.lower()]

        if state:
            state_upper = state.upper()
            # Prioritize state-specific payers
            filtered.sort(key=lambda p: 0 if state_upper in p.states else 1)

        # Never return unrelated payers when no name matches — caller must handle empty list
        return filtered

    def get_all_payers(self, limit: int = 50) -> List[PayerInfo]:
        """
        Get common payers for initial dropdown.
        Searches for common payer names to populate dropdown.
        """
        cache_key = f"all_payers:{limit}"
        cached = self.cache.get(cache_key)
        if cached:
            return cached

        # Search for common payers
        common_searches = ["blue cross", "aetna", "cigna", "united", "humana", "kaiser", "anthem"]
        all_payers: Dict[str, PayerInfo] = {}

        for search in common_searches:
            try:
                payers = self.search_payers(search, limit=10)
                for payer in payers:
                    if payer.id not in all_payers:
                        all_payers[payer.id] = payer
            except Exception as e:
                logger.error(f"Error fetching payers for '{search}': {e}")

        result = sorted(all_payers.values(), key=lambda p: p.name)[:limit]
        self.cache.set(cache_key, result)
        return result

    def get_payer_by_id(self, payer_id: str) -> Optional[PayerInfo]:
        """Get a specific payer by Stedi ID."""
        try:
            payers = self.search_payers(payer_id, limit=1)
            if payers and payers[0].id == payer_id:
                return payers[0]
        except Exception:
            pass
        return None

    def get_payers_for_state(self, state: str, limit: int = 30) -> List[PayerInfo]:
        """Get payers operating in a specific state."""
        return self.search_payers("", state=state, limit=limit)

    def clear_cache(self):
        """Clear the payer cache."""
        self.cache.clear()


# Singleton instance
_smart_payer_service: Optional[SmartPayerService] = None


def get_smart_payer_service() -> SmartPayerService:
    """Get the singleton smart payer service."""
    global _smart_payer_service
    if _smart_payer_service is None:
        _smart_payer_service = SmartPayerService()
    return _smart_payer_service
