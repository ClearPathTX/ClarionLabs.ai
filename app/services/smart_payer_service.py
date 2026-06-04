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
    # BCBS/BlueCard: 3-char alpha prefix (first char always a letter, positions
    # 2-3 may be letters OR digits — e.g. VMY, XEE, P2A, H9B, B2X) + numeric body.
    # The leading-alphanumeric form is required so alphanumeric prefixes aren't
    # silently dropped (a bare `[A-Z]{1,5}` prefix never matches "P2A123456").
    (r"^[A-Z][A-Z0-9]{0,4}\d{6,12}$", "blue cross", 45),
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
    # NOTE (2026-05-29): XEE, YHJ, PFP, VGR, MIF were REMOVED here. They had been
    # attached to Florida Blue's hard-coded ULXRI alongside the probe-confirmed VMY,
    # but only VMY was ever verified. The curated reference CSV identifies the other
    # five as five DIFFERENT home plans in five different states (XEE→Blue Shield CA,
    # YHJ→Anthem OH, PFP→Premera, VGR→Anthem CT, MIF→Anthem OH). Hard-routing them to
    # ULXRI sent those members to Florida Blue's EDI endpoint → rejection / foreign /
    # thin 271 → wrong-or-missing INN/OON benefits (the reported bug). With these gone,
    # an unknown prefix returns home_plan_known=False and routes via the QDTRP BlueCard
    # hub, which answers correctly and lets the post-271 administered_by learning
    # capture the real home plan. See docs/session-notes/2026-05-29-ben-bcbs-routing-strategy.md.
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
    # NOTE (2026-05-29): VNS REMOVED. It was hard-routed to BCBS-IL (DTQAZ) but was
    # never probe-confirmed (flagged "[verify VNS]" twice), the reference CSV says
    # Massachusetts, and a direct BCBS prefix lookup could not find it at all. With
    # the home plan genuinely unknown, routing direct to IL risked misrouting; it now
    # falls through to the QDTRP BlueCard hub, which answers correctly and lets the
    # post-271 administered_by learning capture the real home plan.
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
    # NOTE (2026-05-29): NDB REMOVED. It was hard-routed to BCBS North Dakota (AWBDZ),
    # but both the reference CSV and a direct BCBS prefix lookup identify NDB as
    # Anthem Blue Cross and Blue Shield of Wisconsin — a different plan in a different
    # state. AWBDZ (North Dakota) was the wrong trading partner. We have no
    # probe-confirmed Stedi ID for Anthem WI, so rather than swap in an unverified ID,
    # NDB now falls through to the QDTRP BlueCard hub and self-heals via administered_by
    # learning. YQJ remains ND (not flagged as a conflict).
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


# Runtime trust thresholds for table-backed prefix mappings.
#
# Trust tiers (highest authority first):
#   - IMMUTABLE  ('manual'/'seed') — hand-verified in-code map. Always trusted for
#     routing; NEVER overwritten by observation learning.
#   - REFERENCE  ('reference')     — the curated BlueCard CSV (~18.8k rows). A
#     best-effort BASE: trusted for routing on its import confidence alone, but
#     CORRECTABLE by live 271 evidence when the response disagrees (the "patch
#     errors as they occur" model — see record_learned_mapping).
#   - OBSERVED   ('learned')       — learned from live 271 administered_by reads.
#     Trusted for routing only above BOTH a confidence floor and a corroboration
#     (seen_count) floor — a single 271 is not enough to route direct on.
# See docs/session-notes/2026-05-29-ben-bcbs-routing-strategy.md.
_OBSERVED_CONFIDENCE_MIN = 50
# Require 2 corroborating 271s before routing on an observed mapping: enough to
# guard against a one-off bad read, while still converging to direct routing fast
# (the thin BlueCard-hub response is the benefits gap we're trying to close).
_OBSERVED_SEEN_MIN = 2
# Reference rows import at this confidence; trusted for routing at/above it even at
# seen_count=1 (the CSV is the curated base we route on until proven wrong by a 271).
_REFERENCE_CONFIDENCE_MIN = 90
# Hand-verified sources that observation learning must NEVER auto-overwrite.
_IMMUTABLE_SOURCES = ("manual", "seed")


def _normalized_plan_key(name: Optional[str]) -> str:
    """Best-effort canonical key for comparing two home-plan names.

    Prefers the insurance normalizer's canonical name; falls back to a cheap
    lowercase/connector-stripped form ("Blue Cross AND Blue Shield" == "Blue Cross
    Blue Shield"). Returns "" for falsy input. Imported lazily to avoid any import
    cycle with the normalizer.
    """
    if not name:
        return ""
    canon = None
    try:
        from app.services.insurance_normalizer import normalize_insurance
        canon = normalize_insurance(name).canonical_name
    except Exception:
        canon = None
    base = (canon or name).lower()
    base = re.sub(r"\s+(and|&)\s+", " ", base)
    return re.sub(r"\s+", " ", base).strip()


def _plan_identity_matches(
    existing_name: Optional[str],
    existing_stedi: Optional[str],
    new_name: Optional[str],
    new_stedi: Optional[str],
) -> bool:
    """True if two (name, stedi_id) home-plan identities refer to the same plan.

    A matching non-empty Stedi trading-partner ID is decisive; otherwise compare
    normalized canonical plan names. Used by record_learned_mapping to tell a
    corroborating 271 (bump seen_count) from a disagreeing one (correct the row).
    """
    if existing_stedi and new_stedi and existing_stedi == new_stedi:
        return True
    ek, nk = _normalized_plan_key(existing_name), _normalized_plan_key(new_name)
    return bool(ek and nk and ek == nk)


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
        # Short-TTL cache for table-backed prefix resolutions. Only positive
        # (home_plan_known) results are cached, so a prefix that gets learned
        # resolves on the very next call instead of waiting out the TTL.
        self._prefix_cache = StediPayerCache(ttl_minutes=10)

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

        The BlueCard alpha prefix is the first THREE characters of the member ID.
        Per the BCBS Association spec the first character is always a letter; the
        2nd and 3rd may be letters OR digits, so the prefix can be alphanumeric.
        e.g. 'VMYH75857160'  -> 'VMY' (first 3 chars is the standard BlueCard prefix)
             'XEE12345678'   -> 'XEE'
             'UWSNE5903385'  -> 'UWS'
             'P2A12345678'   -> 'P2A' (alphanumeric prefix — must NOT be dropped)
             'H9B12345678'   -> 'H9B'

        Special case: a single 'R' followed by 8 digits is the FEP (Federal Employee
        Program) format — returned as 'R' so the caller can route it to FEP.

        Returns "" when the ID doesn't look like a BCBS member ID (no leading
        letter, or no digits anywhere in the body).
        """
        member_id_clean = member_id.strip().upper()
        # FEP: R + 8 digits (per OPM enrollment code standard)
        if re.match(r'^R\d{8}$', member_id_clean):
            return "R"
        # First char must be a letter; next two may be alphanumeric. Require at
        # least one digit somewhere so plain words don't masquerade as prefixes.
        if re.match(r'^[A-Z][A-Z0-9]{2}', member_id_clean) and any(
            ch.isdigit() for ch in member_id_clean
        ):
            return member_id_clean[:3]
        return ""

    def lookup_bcbs_by_prefix(self, member_id: str, db: Optional[Any] = None) -> Optional[Dict[str, Any]]:
        """
        Resolve a BCBS home plan from the member-ID alpha prefix.

        Resolution order:
          1. Table-backed lookup (`bcbs_prefix_mappings`) — the refreshable source
             of truth. Canonical rows (source 'manual'/'seed') always win; observed/
             learned rows win only above the confidence + corroboration thresholds.
             Only consulted when `db` is provided.
          2. In-code BCBS_ALPHA_PREFIX_MAP — bootstrap seed, always available even
             if the table hasn't been seeded in this environment.
          3. Stedi payer search by alias — when Stedi's directory documents the
             prefix we don't have catalogued.
          4. Unknown prefix → route via the BlueCard hub (QDTRP) to GET an answer,
             but DO NOT claim a home plan. Returns ``home_plan_known=False`` with
             ``name=None`` so the display layer never shows a wrong-but-confident
             label. The post-271 `administered_by` / `benefitsRelatedEntities`
             learning identifies and persists the real home plan for next time.

        Returns a dict ``{name, state, stedi_id, home_plan_known}`` for any
        extractable BCBS prefix, else None. ``home_plan_known`` is the contract
        callers must check before treating ``name`` as the home-plan identity.
        """
        prefix = self.extract_bcbs_alpha_prefix(member_id)
        if not prefix:
            return None

        cached = self._prefix_cache.get(prefix)
        if cached is not None:
            return cached

        # 1. Table-backed lookup (canonical seed + learned/observed). Authoritative
        #    and refreshable; the in-code map below is only a bootstrap fallback.
        if db is not None:
            resolved = self._lookup_prefix_in_table(db, prefix)
            if resolved:
                self._prefix_cache.set(prefix, resolved)
                return resolved

        # 2. In-code static map (bootstrap seed; survives an unseeded table).
        if prefix in BCBS_ALPHA_PREFIX_MAP:
            entry = BCBS_ALPHA_PREFIX_MAP[prefix]
            logger.info(f"BCBS alpha prefix '{prefix}' matched (static seed): {entry['name']}")
            result = {**entry, "home_plan_known": True}
            self._prefix_cache.set(prefix, result)
            return result

        # 3. Stedi payer search — ask Stedi if any payer record advertises this
        # alpha prefix via its aliases. Cheaper than a full 270 round-trip, and
        # often returns a usable home-plan stedi_id when the prefix is documented
        # in Stedi's directory but missing from our seed.
        try:
            search_results = self.search_payers(prefix, limit=10)
            for payer in search_results:
                aliases_upper = [str(a).strip().upper() for a in (payer.aliases or [])]
                if prefix in aliases_upper:
                    logger.info(
                        f"BCBS alpha prefix '{prefix}' matched via Stedi search aliases: "
                        f"{payer.name} ({payer.id})"
                    )
                    state = payer.states[0] if payer.states else None
                    result = {"name": payer.name, "state": state, "stedi_id": payer.id, "home_plan_known": True}
                    self._prefix_cache.set(prefix, result)
                    return result
        except Exception as e:
            logger.warning(f"Stedi payer search fallback failed for prefix '{prefix}': {e}")

        # 4. Unknown prefix. Route via the BCBS-TX BlueCard hub to get an answer,
        # but DO NOT label the home plan — a wrong-but-confident name is more
        # damaging than "home plan unknown". record_learned_mapping() persists the
        # real home plan from the 271's administered_by once we see it.
        logger.info(
            f"BCBS alpha prefix '{prefix}' not in table, seed, or Stedi search — "
            f"routing via BlueCard hub (QDTRP) with home plan UNKNOWN. The 271's "
            f"'Administered By' will identify the real home plan."
        )
        # Not cached: the next check should re-resolve once learning records it.
        return {"name": None, "state": None, "stedi_id": "QDTRP", "home_plan_known": False}

    def _lookup_prefix_in_table(self, db: Any, prefix: str) -> Optional[Dict[str, Any]]:
        """Resolve a prefix from `bcbs_prefix_mappings`, applying trust gating.

        Canonical rows (source in _CANONICAL_SOURCES) are always trusted. Observed/
        learned rows are trusted only when confidence ≥ _OBSERVED_CONFIDENCE_MIN AND
        seen_count ≥ _OBSERVED_SEEN_MIN. Returns None on a miss, an untrusted row, or
        any error (caller falls through to the in-code seed).
        """
        try:
            from sqlalchemy import text as _sa_text
            row = db.execute(
                _sa_text(
                    "SELECT home_plan_name, home_plan_state, stedi_payer_id, "
                    "source, confidence, seen_count "
                    "FROM bcbs_prefix_mappings WHERE prefix = :prefix"
                ),
                {"prefix": prefix},
            ).first()
        except Exception as e:
            # Most likely the `confidence` column predates migration 218 in this
            # environment, or the table is absent. Degrade to the in-code seed.
            logger.debug(f"Table prefix lookup unavailable for '{prefix}': {e}")
            return None

        if not row or not row[0]:
            return None
        name, state, stedi_id, source, confidence, seen_count = row
        src = (source or "").lower()
        conf = confidence or 0
        is_immutable = src in _IMMUTABLE_SOURCES
        # Reference (curated CSV base) is trusted on its import confidence alone.
        is_reference_trusted = src == "reference" and conf >= _REFERENCE_CONFIDENCE_MIN
        # Learned/observed rows need both a confidence floor and corroboration.
        meets_observed_bar = (
            conf >= _OBSERVED_CONFIDENCE_MIN and (seen_count or 0) >= _OBSERVED_SEEN_MIN
        )
        if not (is_immutable or is_reference_trusted or meets_observed_bar):
            return None
        logger.info(
            f"BCBS alpha prefix '{prefix}' matched (table, source={src}): {name} → "
            f"{stedi_id or 'no stedi_id'}"
        )
        return {"name": name, "state": state, "stedi_id": stedi_id, "home_plan_known": True}

    def record_learned_mapping(
        self,
        db: Any,
        member_id: str,
        home_plan_name: str,
        home_plan_state: Optional[str] = None,
        stedi_payer_id: Optional[str] = None,
    ) -> None:
        """
        Record a home-plan mapping learned from a live 271 (administered_by read).

        Implements the "patch errors as they occur" self-heal (see
        docs/session-notes/2026-05-29-ben-bcbs-routing-strategy.md). Trust rules:
          - 'manual'/'seed' (hand-verified) rows are never touched.
          - When the 271 AGREES with the stored plan, bump seen_count
            (corroboration) — this is how a 'learned' row crosses _OBSERVED_SEEN_MIN
            and becomes trusted for direct routing.
          - When the 271 DISAGREES, the stored plan ('reference' CSV row or a prior
            'learned' row) was wrong for this prefix → replace it with the observed
            plan as a fresh 'learned' row (confidence 50, seen_count 1). Routing
            STOPS using the wrong plan immediately (seen_count 1 < the observed bar
            → falls through to the BlueCard hub), and the corrected plan must be
            re-corroborated by a 2nd 271 before we route direct to it again.
            (Demote-fast / promote-slow — see the convergence model in the note.)

        Transaction safety: the write runs inside a SAVEPOINT (db.begin_nested) so a
        learning failure rolls back ONLY this write, never the caller's pending
        transaction (e.g. the route's uncommitted policy.payer_id). The learning
        becomes durable when the caller next commits — all three callers
        (check_eligibility, smart_verify, crm run-vob-check) commit after the
        run_bcbs_routing pipeline returns. This helper no longer force-commits the
        shared session.
        """
        prefix = self.extract_bcbs_alpha_prefix(member_id)
        if not prefix:
            return
        # In-code map is authoritative for its prefixes — never shadow it in the table.
        if prefix in BCBS_ALPHA_PREFIX_MAP:
            return
        if not home_plan_name:
            return
        try:
            from sqlalchemy import text as _sa_text
            row = db.execute(
                _sa_text(
                    "SELECT source, home_plan_name, stedi_payer_id, confidence, seen_count "
                    "FROM bcbs_prefix_mappings WHERE prefix = :prefix"
                ),
                {"prefix": prefix},
            ).first()

            if row is None:
                # First observation of an unseen prefix → fresh learned row.
                with db.begin_nested():
                    db.execute(
                        _sa_text(
                            """
                            INSERT INTO bcbs_prefix_mappings
                                (prefix, home_plan_name, home_plan_state, stedi_payer_id,
                                 source, confidence, first_seen_at, last_seen_at, seen_count)
                            VALUES
                                (:prefix, :name, :state, :stedi_id, 'learned', :conf, NOW(), NOW(), 1)
                            ON CONFLICT (prefix) DO NOTHING
                            """
                        ),
                        {"prefix": prefix, "name": home_plan_name, "state": home_plan_state,
                         "stedi_id": stedi_payer_id, "conf": _OBSERVED_CONFIDENCE_MIN},
                    )
                logger.info(f"Learned new BCBS prefix mapping: {prefix} → {home_plan_name} (seen=1)")
                return

            source = (row[0] or "").lower()
            if source in _IMMUTABLE_SOURCES:
                return  # hand-verified; never auto-overwrite

            existing_name, existing_stedi = row[1], row[2]
            agrees = _plan_identity_matches(
                existing_name, existing_stedi, home_plan_name, stedi_payer_id
            )

            if agrees:
                # Corroboration — bump seen_count, backfill a stedi_id/state if the
                # stored row lacked one. Source/confidence preserved: a confirmed
                # 'reference' row stays reference@90; a 'learned' row climbs toward
                # the trust bar.
                with db.begin_nested():
                    db.execute(
                        _sa_text(
                            """
                            UPDATE bcbs_prefix_mappings
                            SET seen_count = seen_count + 1,
                                stedi_payer_id = COALESCE(stedi_payer_id, :stedi_id),
                                home_plan_state = COALESCE(home_plan_state, :state),
                                last_seen_at = NOW()
                            WHERE prefix = :prefix
                            """
                        ),
                        {"prefix": prefix, "stedi_id": stedi_payer_id, "state": home_plan_state},
                    )
                logger.info(
                    f"Corroborated BCBS prefix mapping: {prefix} → {existing_name} "
                    f"(source={source})"
                )
                return

            # Disagreement — the stored plan is wrong for this prefix. Replace it with
            # the observed plan as a fresh learned row (not yet trusted for direct
            # routing until re-corroborated), which immediately stops the wrong route.
            with db.begin_nested():
                db.execute(
                    _sa_text(
                        """
                        UPDATE bcbs_prefix_mappings
                        SET home_plan_name = :name,
                            home_plan_state = COALESCE(:state, home_plan_state),
                            stedi_payer_id = :stedi_id,
                            source = 'learned',
                            confidence = :conf,
                            seen_count = 1,
                            last_seen_at = NOW()
                        WHERE prefix = :prefix
                        """
                    ),
                    {"prefix": prefix, "name": home_plan_name, "state": home_plan_state,
                     "stedi_id": stedi_payer_id, "conf": _OBSERVED_CONFIDENCE_MIN},
                )
            logger.info(
                f"Corrected BCBS prefix mapping from live 271: {prefix} "
                f"'{existing_name}' (was source={source}) → '{home_plan_name}' "
                f"(now learned, seen=1, needs re-corroboration to route direct)"
            )
        except Exception as e:
            # The SAVEPOINT already rolled back the failed write; nothing else of
            # ours is pending. Do NOT db.rollback() here — that would discard the
            # caller's uncommitted transaction (e.g. the route's policy.payer_id).
            logger.warning(f"Failed to record learned BCBS prefix mapping '{prefix}': {e}")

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
            if prefix_info and prefix_info.get("home_plan_known") and prefix_info.get("name"):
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


def seed_canonical_prefixes(db: Any) -> Dict[str, int]:
    """Load the curated in-code BCBS_ALPHA_PREFIX_MAP into bcbs_prefix_mappings.

    Writes canonical rows (source='manual', confidence=100). Idempotent —
    ON CONFLICT (prefix) DO NOTHING — so it never clobbers observation-learned
    rows (and record_learned_mapping never writes a static prefix, so canonical
    and learned prefixes never collide). The caller owns the transaction.

    Returns {'inserted': n, 'total': m}. Shared by scripts/seed_bcbs_prefixes.py
    (deploy) and the quarterly refresh task (self-heal).
    """
    from sqlalchemy import text as _sa_text

    inserted = 0
    for prefix, entry in BCBS_ALPHA_PREFIX_MAP.items():
        result = db.execute(
            _sa_text(
                """
                INSERT INTO bcbs_prefix_mappings
                    (prefix, home_plan_name, home_plan_state, stedi_payer_id,
                     source, confidence, first_seen_at, last_seen_at, seen_count)
                VALUES
                    (:prefix, :name, :state, :stedi_id, 'manual', 100, NOW(), NOW(), 1)
                ON CONFLICT (prefix) DO NOTHING
                """
            ),
            {
                "prefix": prefix,
                "name": entry["name"],
                "state": entry.get("state"),
                "stedi_id": entry.get("stedi_id"),
            },
        )
        if getattr(result, "rowcount", 0):
            inserted += 1
    return {"inserted": inserted, "total": len(BCBS_ALPHA_PREFIX_MAP)}
