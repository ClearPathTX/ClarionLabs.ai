"""
Stedi API Service for B.E.N. (Benefits Eligibility Navigator)

Handles 270/271 eligibility checks via Stedi's Healthcare API.
Includes response parsing and benefit extraction.

Features:
- Real-time eligibility checks
- Batch eligibility checks (up to 10,000)
- Insurance discovery (find coverage without member ID)
- ICD-10 diagnosis code support
- CPT/HCPCS procedure code support
- CMS X-Forwarded-For header compliance (required Nov 2025)
- Retry logic with maxRetryHours
"""

import os
import httpx
import uuid
import asyncio
from datetime import datetime, date
from typing import Optional, Dict, Any, List, Tuple
from loguru import logger
from rapidfuzz import fuzz

from app.services.insurance_normalizer import normalize_insurance


# Fuzzy match threshold (0-100, rapidfuzz partial_ratio) for plan_name → planDetails
# matching. 75 is loose enough to catch "Oregon Educators Dental" vs "KNW OREGON
# EDUCATORS BENEFIT BOARD DENTAL 8+ORTHO-" but tight enough to avoid crossing between
# unrelated plan brands.
_PLAN_NAME_MATCH_THRESHOLD = 75

# A plan_name with fewer than this many distinct tokens is treated as "trivial"
# (too generic to fuzzy-match on — e.g. users often enter just the payer name
# "Kaiser Permanente" as the plan name, and matching that against planDetails
# picks whichever entry has the most payer-name overlap, not the right plan).
_PLAN_NAME_MIN_TOKENS = 2

# X12 271 EB01 statusCode buckets used by the matcher.
#   "1"  Active
#   "5"  Active – Pending Investigation (do NOT treat as inactive)
#   "6"  Inactive
#   "7"  Inactive – Pending Eligibility Update
#   "8"  Inactive – Pending Investigation
#   "V"  Non-Covered
_ACTIVE_STATUS_CODE = "1"
_INACTIVE_LIKE_STATUS_CODES = frozenset({"6", "7", "8", "V"})

# Umbrella STC — when present (in either the request or an entry), the entry is kept
# regardless of other STC overlap. STC 30 = "Health Benefit Plan Coverage".
_UMBRELLA_STC = "30"

# AAA error codes Stedi/payers return when a 270 lookup is rejected. Mapped to a
# short, action-oriented message the agent sees in the UI banner. Codes not in
# this map fall back to the raw description from the AAA entry.
#
# Each message follows the same structure:
#   1. Plain-English statement of what was wrong (no EDI jargon)
#   2. Specific field(s) to verify against the patient's insurance card
#   3. What to try if the field already looks correct
#
# Maintenance: when adding codes, prefer specificity over generality so the rep
# knows exactly which input to fix. Vague "verify everything" messages waste time.
_AAA_CODE_USER_MESSAGE: Dict[str, str] = {
    # --- System / payer-side issues (rep should retry or escalate, not edit) ---
    "04": "The payer reports an authorization or access restriction. Contact the payer's provider services line.",
    "41": "The provider's account isn't authorized to query this payer. Check enrollment status with the payer.",
    "42": "The payer's system is temporarily unavailable. Wait a few minutes and re-run.",
    "80": "The payer didn't respond in time. Re-run the verification.",
    "T4": "The payer name on the 271 came back missing. Re-run; if it persists, the payer routing may be misconfigured.",

    # --- Provider-side issues (NPI / enrollment) ---
    "43": "The facility's NPI was rejected. Verify the NPI in Settings → Facility, and confirm the facility is enrolled with this payer.",
    "44": "Too many lookups for this provider with this payer today. Wait a few minutes or contact the payer.",
    "47": "The provider's taxonomy code was rejected. Check the facility's taxonomy in Settings (e.g. 261QR0405X for SUD facilities).",
    "48": "The provider's specialty was rejected by the payer. Verify the taxonomy code in Settings → Facility.",
    "49": "This is an HMO that requires the member's PCP to query benefits. Have the patient's PCP run the verification, or contact the payer directly.",
    "50": "The provider isn't eligible to query eligibility for this payer (typically a credentialing or facility-type issue). Contact the payer's provider services.",
    "51": "The provider isn't on file with this payer. Confirm the NPI is enrolled, or use a different facility.",
    "52": "The provider wasn't enrolled with this payer on the date of service. Verify enrollment dates.",
    "76": "The payer has a duplicate record for this NPI. Contact the payer's provider services to resolve.",
    "97": "The facility's address on file with the payer is missing or invalid. Update with the payer.",

    # --- Patient-side issues (rep should re-check what they entered) ---
    "57": "The date of service entered is invalid. Verify the date of service field.",
    "58": "The patient's date of birth is missing or in the wrong format. Re-enter the DOB.",
    "60": "The patient's DOB falls after the date of service entered. Verify DOB and date of service.",
    "61": "The payer has this patient marked as deceased before the date of service. Verify the patient's identity with the cardholder, or contact the payer.",
    "62": "The date of service is too far in the past for the payer to verify. Re-run with today's date.",
    "63": "The date of service is too far in the future. Re-run with today's date or a near-term DOS.",
    "64": "The dependent ID is missing. If the patient is NOT the subscriber, enter the subscriber's info and select the correct relationship.",
    "65": "The patient name was rejected by the payer's name-format check. Re-enter exactly as it appears on the insurance card — including spaces, hyphens, apostrophes, and suffixes (Jr., III, etc.).",
    "66": "The payer flagged this record as confidentiality-restricted (e.g. minor on a parent's plan). Contact the payer directly.",
    "67": "The payer couldn't find this patient. Double-check the spelling of the name and the DOB against the insurance card.",
    "68": "The payer found multiple matches for this patient. Add the subscriber's information if the patient is a dependent, or contact the payer.",
    "69": "The gender entered doesn't match what the payer has on file. Verify the gender field — or it may be a name/DOB mismatch the payer is flagging this way.",
    "71": "The patient's date of birth doesn't match the payer's records. Verify the DOB exactly as it appears on the insurance card.",
    "72": "The member ID was rejected by the payer. Re-check the member ID against the insurance card — watch for typos, missing/extra digits, and confusing characters (0/O, 1/l/I).",
    "73": "The patient name doesn't match the payer's records. Re-enter exactly as it appears on the insurance card — apostrophes, hyphens, spaces, and suffixes all matter. If the card has a middle initial, try including it in the first-name field.",
    "75": "The payer couldn't locate this member. Verify name, DOB, AND member ID against the insurance card. If all three look right, try Insurance Discovery to confirm coverage exists.",
    "77": "The payer recognizes the subscriber but not this patient. If the patient is a dependent, make sure the dependent's name and DOB are entered correctly and the relationship is set (spouse/child).",
    "78": "The payer found this person but they aren't currently enrolled in the plan you queried. Coverage may have ended. Verify with the patient or run Insurance Discovery.",
    "79": "The payer couldn't identify this patient at all. Verify all three: full name spelling, date of birth, AND member ID against the insurance card. A single wrong character is enough to trigger this.",
}


# Field names that carry PHI in 270/271 payloads. Used by `_redact_payload_for_log`
# so DEBUG-level logs that include the full request/response don't ship subscriber
# names, DOBs, member IDs, or addresses to CloudWatch — which is not necessarily a
# HIPAA-scoped data store. Add to this set if Stedi adds new identifying fields.
#
# Note: bare "name" intentionally is NOT here. The 270/271 spec uses `firstName`
# / `lastName` / `middleName` for personal names; bare `name` is reserved for
# organizational entities (`payer.name`, `provider.name`,
# `tradingPartnerServiceId.name`) which are non-PHI and useful in debug logs.
_PHI_KEYS = frozenset({
    "firstName", "lastName", "middleName",
    "dateOfBirth", "dob",
    "memberId", "subscriberMemberId",
    "address", "address1", "address2",
    "phone", "phoneNumber", "email",
    "ssn", "socialSecurityNumber",
    "subscriberTraceNumbers",
    "referenceIdentification",  # individual trace IDs include member identifiers
})

# Container keys whose nested `name` field IS a personal name and should be
# redacted (e.g. `subscriber.name`, `dependent.name`, `patient.name`). When
# walking the payload we also redact any `name` directly under one of these.
_NAME_PHI_PARENTS = frozenset({"subscriber", "dependent", "dependents", "patient", "member"})


def _redact_payload_for_log(payload: Any, _parent_key: Optional[str] = None) -> Any:
    """Return a copy of `payload` with PHI-bearing keys masked as "***".

    Walks dicts/lists recursively. Non-PHI structural fields (controlNumber,
    tradingPartnerServiceId, payer.name, provider.name, planStatus,
    benefitsInformation, etc.) are preserved so the log line stays useful for
    debugging. PHI keys in `_PHI_KEYS` are always masked; bare `name` is masked
    only when it sits directly under a person-bearing parent
    (`subscriber.name`, `dependent.name`, …).
    """
    if isinstance(payload, dict):
        out = {}
        for k, v in payload.items():
            if k in _PHI_KEYS:
                out[k] = "***"
            elif k == "name" and _parent_key in _NAME_PHI_PARENTS:
                out[k] = "***"
            else:
                out[k] = _redact_payload_for_log(v, _parent_key=k)
        return out
    if isinstance(payload, list):
        return [_redact_payload_for_log(item, _parent_key=_parent_key) for item in payload]
    return payload


def _is_trivial_plan_name(plan_name: Optional[str], payer_name: Optional[str]) -> bool:
    """True if plan_name is too generic to reliably fuzzy-match on."""
    if not plan_name or not plan_name.strip():
        return True
    normalized = plan_name.strip().lower()
    if payer_name and normalized == payer_name.strip().lower():
        return True
    tokens = [t for t in normalized.split() if t]
    return len(tokens) < _PLAN_NAME_MIN_TOKENS


def _plan_status_label(entry: Dict[str, Any]) -> str:
    """Map a planStatus[] entry's statusCode to Active/Inactive/raw-status label."""
    code = entry.get("statusCode")
    if code == "1":
        return "Active"
    if code == "6":
        return "Inactive"
    return entry.get("status") or "Unknown"


def _serialize_other_plan(entry: Dict[str, Any]) -> Dict[str, Any]:
    """Shape a planStatus entry for the 'other_active_plans' JSONB column / API response."""
    return {
        "plan_details": entry.get("planDetails"),
        "status": entry.get("status") or _plan_status_label(entry),
        "status_code": entry.get("statusCode"),
        "service_type_codes": entry.get("serviceTypeCodes") or [],
    }


def _is_ditto_entry(entry: Dict[str, Any]) -> bool:
    """True if `entry` is a Stedi-quirk per-STC secondary representation of another plan.

    Marker: planDetails is null/empty/whitespace AND serviceTypeCodes is non-empty.
    A fully-empty entry (no planDetails, no STCs) is malformed and should NOT be
    treated as a ditto — keep it for visibility.
    """
    pd = (entry.get("planDetails") or "").strip()
    stcs = entry.get("serviceTypeCodes") or []
    return not pd and bool(stcs)


def _entry_matches_requested_stcs(
    entry_stcs: Optional[List[str]], requested_stcs: Optional[List[str]]
) -> bool:
    """True if a planStatus entry should be considered for the requested STCs.

    Conservative: when in doubt (no STCs declared on either side, or umbrella
    STC '30' present on either side), keep the entry. Only filter out entries
    whose STCs are *known* and *completely disjoint* from the request.
    """
    if not requested_stcs:
        return True  # back-compat: caller didn't supply STCs
    if _UMBRELLA_STC in requested_stcs:
        return True  # request is umbrella-broad
    if not entry_stcs:
        return True  # entry didn't declare STCs — keep conservatively
    entry_set = set(entry_stcs)
    if _UMBRELLA_STC in entry_set:
        return True  # entry is umbrella-broad
    return bool(entry_set & set(requested_stcs))


# AAA error locations on a Stedi 271 response, in priority order. Top-level errors
# are usually system-level (provider not on file, payer down) and outweigh subscriber-
# level rejections. Subscriber/payer locations are inside the loop blocks.
_AAA_LOCATIONS: List[Tuple[str, Tuple[str, ...]]] = [
    ("top", ("errors",)),
    ("subscriber", ("subscriber", "aaaErrors")),
    ("payer", ("payer", "aaaErrors")),
]


def _extract_aaa_error(response: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Walk a 271 looking for an AAA-class error from the payer/clearinghouse.

    Returns the first AAA-class entry as a dict with keys
        ``code``, ``description``, ``possible_resolutions``, ``followup_action``,
        ``location``  (one of "top", "subscriber", "payer")
    or ``None`` if no AAA error is present.

    AAA-class is identified by ``field == "AAA"`` per Stedi's response schema.
    Non-AAA entries in `errors[]` (validation hints, structural notes) are ignored —
    they aren't payer rejections.
    """
    if not isinstance(response, dict):
        return None
    for location, path in _AAA_LOCATIONS:
        node: Any = response
        for key in path:
            if not isinstance(node, dict):
                node = None
                break
            node = node.get(key)
        if not isinstance(node, list):
            continue
        for entry in node:
            if not isinstance(entry, dict):
                continue
            if entry.get("field") != "AAA":
                continue
            code = entry.get("code")
            if not code:
                continue
            return {
                "code": code,
                "description": entry.get("description"),
                "possible_resolutions": entry.get("possibleResolutions"),
                "followup_action": entry.get("followupAction"),
                "location": location,
            }
    return None


def aaa_user_message(code: Optional[str], fallback_description: Optional[str] = None) -> Optional[str]:
    """Map an AAA code to a short agent-facing message, falling back to the raw description."""
    if code and code in _AAA_CODE_USER_MESSAGE:
        return _AAA_CODE_USER_MESSAGE[code]
    return fallback_description


def match_entered_plan(
    plan_status_entries: Optional[List[Dict[str, Any]]],
    policy_context: Optional[Dict[str, Any]] = None,
    requested_service_type_codes: Optional[List[str]] = None,
) -> Tuple[Optional[Dict[str, Any]], List[Dict[str, Any]], str]:
    """
    Match the entered policy against the returned planStatus[] from a Stedi 271.

    Returns (matched_entry, other_active_entries, matched_plan_status). The matcher
    resolves a single plan's honest status when Stedi returns multiple plans for
    the same member (common for members with employer-switching history or
    separate medical/dental/vision).

    policy_context keys consumed: group_number, plan_name, payer_name.
    requested_service_type_codes: the STCs we asked Stedi for; when supplied, used
    to filter out clearly-unrelated planStatus entries (e.g. dental-only when the
    request was for behavioral health). Pass None to skip the STC filter (back-compat).

    matched_plan_status is one of: "Active", "Inactive", "Mixed", "Unknown".

    Tiers (first match wins):
      1. No entries → Unknown.
      2. Single entry → use it.
      3. All entries same statusCode → consensus.
      4. Mixed statusCodes:
         pre. STC filter — drop entries whose serviceTypeCodes are completely
              disjoint from `requested_service_type_codes` (caller-supplied; off
              by default). The unfiltered list is preserved for `other_active`.
         a. group_number substring appears in any entry's planDetails → that entry.
         b. Non-trivial plan_name fuzzy-matches an entry's planDetails above threshold.
         d. Lone-Active fallback — when (1) exactly one non-ditto entry has
            statusCode=1, (2) all other non-ditto entries have an inactive-like
            statusCode (6/7/8/V; NOT 5 which is Active-Pending), (3) policy_context
            has no group_number AND a trivial plan_name, (4) at least one inactive
            entry has non-empty planDetails distinct from the Active's planDetails
            → use the lone Active. Trade-off: if the agent entered a stale card
            for one of the terminated plans, this misclassifies as Active.
         c. Otherwise Mixed. other_active_entries = all Active entries from the
            unfiltered list.
    """
    entries = plan_status_entries or []
    policy_context = policy_context or {}

    # Tier 1: no entries
    if not entries:
        return None, [], "Unknown"

    # Tier 2: single entry — no matching needed
    if len(entries) == 1:
        return entries[0], [], _plan_status_label(entries[0])

    # Tier 3: homogeneous — all entries agree
    codes = {e.get("statusCode") for e in entries}
    if len(codes) == 1:
        return None, [], _plan_status_label(entries[0])

    # Tier 4: mixed — try to disambiguate via the entered policy
    group_number = (policy_context.get("group_number") or "").strip()
    plan_name = (policy_context.get("plan_name") or "").strip()
    payer_name = (policy_context.get("payer_name") or "").strip()

    requested_stcs = list(requested_service_type_codes or [])

    # 4-pre: STC overlap pre-filter. The unfiltered `entries` list is preserved
    # for `other_active` surfacing so agents can still see the dental/vision
    # coverage even when it's not the focus of this verification.
    disambig = [
        e for e in entries
        if _entry_matches_requested_stcs(e.get("serviceTypeCodes"), requested_stcs)
    ]
    if not disambig:
        # STC filter eliminated everything — fall back to the full list rather
        # than paint ourselves into a Mixed corner.
        disambig = entries

    matched: Optional[Dict[str, Any]] = None

    # 4a — group_number substring (case-insensitive)
    if group_number:
        gn_lower = group_number.lower()
        for entry in disambig:
            plan_details = (entry.get("planDetails") or "").lower()
            if gn_lower in plan_details:
                matched = entry
                break

    # 4b — fuzzy plan_name against planDetails
    if matched is None and not _is_trivial_plan_name(plan_name, payer_name):
        best_score = 0
        best_entry: Optional[Dict[str, Any]] = None
        for entry in disambig:
            plan_details = entry.get("planDetails") or ""
            if not plan_details:
                continue
            score = fuzz.partial_ratio(plan_name.lower(), plan_details.lower())
            if score > best_score:
                best_score = score
                best_entry = entry
        if best_entry is not None and best_score >= _PLAN_NAME_MATCH_THRESHOLD:
            matched = best_entry

    if matched is not None:
        other_active = [
            e for e in entries
            if e.get("statusCode") == _ACTIVE_STATUS_CODE and e is not matched
        ]
        return matched, other_active, _plan_status_label(matched)

    # 4d — Lone-Active fallback for weak-context cases (Medicaid, BCBS Silver shape).
    non_ditto = [e for e in disambig if not _is_ditto_entry(e)]
    non_ditto_actives = [
        e for e in non_ditto if e.get("statusCode") == _ACTIVE_STATUS_CODE
    ]
    non_ditto_inactives = [
        e for e in non_ditto if e.get("statusCode") in _INACTIVE_LIKE_STATUS_CODES
    ]
    policy_is_thin = (not group_number) and _is_trivial_plan_name(plan_name, payer_name)
    shape_is_lone_active = (
        len(non_ditto_actives) == 1
        and len(non_ditto_inactives) >= 1
        and len(non_ditto_actives) + len(non_ditto_inactives) == len(non_ditto)
    )
    if policy_is_thin and shape_is_lone_active:
        active = non_ditto_actives[0]
        active_pd = (active.get("planDetails") or "").strip().lower()
        # Guard G1: at least one Inactive must have distinct, non-empty planDetails.
        # Without this, we'd "match" against noise (e.g. all entries are blank).
        has_distinct_inactive = any(
            (e.get("planDetails") or "").strip()
            and (e.get("planDetails") or "").strip().lower() != active_pd
            for e in non_ditto_inactives
        )
        if has_distinct_inactive:
            logger.info(
                "plan-matcher: lone-active fallback fired "
                f"actives=1 inactives={len(non_ditto_inactives)} "
                f"ditto_stripped={len(disambig) - len(non_ditto)} "
                f"stc_filter_applied={bool(requested_stcs)}"
            )
            other_active = [
                e for e in entries
                if e.get("statusCode") == _ACTIVE_STATUS_CODE and e is not active
            ]
            return active, other_active, _plan_status_label(active)

    # 4c — no match, surface all actives (from the unfiltered list) for agent follow-up
    active_entries = [e for e in entries if e.get("statusCode") == _ACTIVE_STATUS_CODE]
    return None, active_entries, "Mixed"


class StediService:
    """
    Service for interacting with Stedi's Healthcare Eligibility API.

    Handles:
    - Building 270 eligibility requests
    - Calling Stedi API
    - Parsing 271 responses
    - Extracting summary fields and benefits
    """

    # API Endpoints
    BASE_URL = "https://healthcare.us.stedi.com/2024-04-01/change/medicalnetwork/eligibility/v3"
    BATCH_URL = "https://healthcare.us.stedi.com/2024-04-01/change/medicalnetwork/eligibility/v3/batch"
    BATCH_STATUS_URL = "https://healthcare.us.stedi.com/2024-04-01/change/medicalnetwork/eligibility/v3/batch/{batch_id}"
    INSURANCE_DISCOVERY_URL = "https://healthcare.us.stedi.com/2024-04-01/insurance-discovery/check/v1"

    # Service Type Code mappings - comprehensive list for behavioral health
    SERVICE_TYPE_CODES = {
        "30": "Health Benefit Plan Coverage",
        "MH": "Mental Health",
        "A4": "Psychiatric",
        "A5": "Psychiatric - Inpatient",
        "A6": "Psychotherapy",
        "A7": "Psychiatric - Outpatient",
        "A8": "Psychiatric - Partial Hospitalization",
        "AI": "Substance Abuse - Facility",
        "AJ": "Substance Abuse - Outpatient",
        "AK": "Substance Abuse",
        "47": "Hospital - Inpatient",
        "48": "Hospital - Outpatient",
        "50": "Hospital - Outpatient Physician Services",
        "51": "Hospital - Emergency Accident",
        "52": "Hospital - Emergency Medical",
        "53": "Hospital - Ambulatory Surgical",
        "54": "Long Term Care",
        "55": "Major Medical",
        "56": "Medically Related Transportation",
        "73": "Diagnostic Medical",
        "76": "Dialysis",
        "82": "Partial Hospitalization (Psychiatric)",
        "83": "Partial Hospitalization (Substance Abuse)",
        "84": "Rehabilitation",
        "85": "Rehabilitation - Inpatient",
        "86": "Rehabilitation - Outpatient",
        "88": "Pharmacy",
        "89": "Free Standing Prescription Drug",
        "90": "Mail Order Prescription Drug",
        "91": "Brand Name Prescription Drug",
        "92": "Generic Prescription Drug",
        "98": "Professional (Physician) Visit - Office",
        "99": "Professional (Physician) Visit - Home",
        "AL": "Vision (Optometry)",
        "BB": "Partial Hospitalization (Psychiatric)",
        "BC": "Day Care (Psychiatric)",
        "BD": "Cognitive Therapy",
        "BE": "Social Work",
        "BG": "Family Counseling",
        "BH": "Residential Psychiatric Treatment",
        "BJ": "Residential Substance Abuse Treatment",
        "UC": "Urgent Care",
    }

    # Default STCs for behavioral health facilities - comprehensive request
    DEFAULT_BEHAVIORAL_HEALTH_STCS = [
        "30",  # Health Benefit Plan Coverage (general)
        "MH",  # Mental Health
        "A4",  # Psychiatric
        "A5",  # Psychiatric - Inpatient
        "A7",  # Psychiatric - Outpatient
        "A8",  # Psychiatric - Partial Hospitalization
        "AI",  # Substance Abuse - Facility
        "AJ",  # Substance Abuse - Outpatient
        "AK",  # Substance Abuse
        "47",  # Hospital - Inpatient
        "48",  # Hospital - Outpatient
        "82",  # Partial Hospitalization (Psychiatric)
        "83",  # Partial Hospitalization (Substance Abuse)
        "84",  # Rehabilitation
        "BH",  # Residential Psychiatric Treatment
        "BJ",  # Residential Substance Abuse Treatment
        "88",  # Pharmacy
    ]

    # Benefit type code mappings - comprehensive list
    BENEFIT_CODES = {
        "1": "Active Coverage",
        "2": "Active - Full Risk Capitation",
        "3": "Active - Services Capitated",
        "4": "Active - Services Capitated to Primary Care Provider",
        "5": "Active - Pending Investigation",
        "6": "Inactive",
        "7": "Inactive - Pending Eligibility Update",
        "8": "Inactive - Pending Investigation",
        "A": "Co-Insurance",
        "B": "Co-Payment",
        "C": "Deductible",
        "D": "Benefit Description",
        "E": "Exclusions",
        "F": "Limitations",
        "G": "Out of Pocket (Stop Loss)",
        "H": "Unlimited",
        "I": "Non-Covered",
        "J": "Cost Containment",
        "K": "Reserve",
        "L": "Primary Care Provider",
        "M": "Pre-existing Condition",
        "MC": "Managed Care Coordinator",
        "N": "Services Restricted to Following Provider",
        "O": "Not Deemed a Medical Necessity",
        "P": "Benefit Disclaimer",
        "Q": "Second Surgical Opinion Required",
        "R": "Other or Additional Payor",
        "S": "Prior Year(s) History",
        "T": "Card(s) Reported Lost/Stolen",
        "U": "Contact Following Entity for Eligibility or Benefit Info",
        "V": "Cannot Process",
        "W": "Other Source of Data",
        "X": "Health Care Facility",
        "Y": "Spend Down",
        "CB": "Coverage Basis",
    }

    # Coverage level mappings
    COVERAGE_LEVELS = {
        "IND": "Individual",
        "FAM": "Family",
        "EMP": "Employee Only",
        "ESP": "Employee and Spouse",
        "ECH": "Employee and Children",
    }

    # Time qualifier mappings
    TIME_QUALIFIERS = {
        "6": "Hour",
        "7": "Day",
        "13": "24 Hours",
        "21": "Years",
        "22": "Service Year",
        "23": "Calendar Year",
        "24": "Year to Date",
        "25": "Contract",
        "26": "Episode",
        "27": "Visit",
        "28": "Outlier",
        "29": "Remaining",
        "30": "Exceeded",
        "31": "Not Exceeded",
        "32": "Lifetime",
        "33": "Lifetime Remaining",
        "34": "Month",
        "35": "Week",
        "36": "Admission",
    }

    # Quantity qualifier mappings
    QUANTITY_QUALIFIERS = {
        "99": "Quantity Used",
        "CA": "Covered - Actual",
        "CE": "Covered - Estimated",
        "DA": "Days",
        "DY": "Days",
        "FL": "Units",
        "HS": "Hours",
        "LA": "Life-time Reserve - Actual",
        "LE": "Life-time Reserve - Estimated",
        "MN": "Month",
        "P6": "Number of Services or Procedures",
        "QA": "Quantity Approved",
        "S7": "Age, High Value",
        "S8": "Age, Low Value",
        "VS": "Visits",
        "YY": "Years",
    }

    # Common ICD-10 codes for behavioral health
    COMMON_DIAGNOSIS_CODES = {
        "F10": "Alcohol related disorders",
        "F11": "Opioid related disorders",
        "F12": "Cannabis related disorders",
        "F13": "Sedative/hypnotic related disorders",
        "F14": "Cocaine related disorders",
        "F15": "Stimulant related disorders",
        "F19": "Other psychoactive substance disorders",
        "F20": "Schizophrenia",
        "F31": "Bipolar disorder",
        "F32": "Major depressive disorder, single episode",
        "F33": "Major depressive disorder, recurrent",
        "F40": "Phobic anxiety disorders",
        "F41": "Other anxiety disorders",
        "F42": "Obsessive-compulsive disorder",
        "F43": "Reaction to severe stress/adjustment disorders",
        "F50": "Eating disorders",
        "F60": "Specific personality disorders",
        "F90": "Attention-deficit hyperactivity disorders",
    }

    # Common CPT/HCPCS codes for behavioral health and substance abuse treatment
    COMMON_PROCEDURE_CODES = {
        # === RESIDENTIAL TREATMENT (Per Diem) ===
        "H0018": "Behavioral health short-term residential, per diem (<30 days)",
        "H0019": "Behavioral health long-term residential, per diem (30+ days)",
        "H2036": "Alcohol/drug treatment program, per diem",
        "S9976": "Room and board, residential treatment, per diem",

        # === DETOX SERVICES ===
        "H0010": "Alcohol/drug detoxification services, per diem",
        "H0011": "Alcohol/drug detoxification services, per hour",
        "H0014": "Alcohol/drug ambulatory detox, per hour",

        # === PHP / DAY TREATMENT ===
        "H2012": "Behavioral health day treatment, per hour",
        "S9480": "Intensive outpatient psychiatric services, per diem",
        "H0035": "Partial hospitalization, per diem",

        # === IOP (INTENSIVE OUTPATIENT) ===
        "H0015": "Alcohol/drug intensive outpatient, per hour",
        "H2035": "Alcohol/drug treatment program, per hour",

        # === MAT (MEDICATION-ASSISTED TREATMENT) ===
        "H0020": "Alcohol/drug methadone administration/service",
        "H0033": "Oral medication administration, per 15 minutes",
        "J0592": "Buprenorphine/naloxone (Suboxone), up to 3mg",
        "J2315": "Naltrexone (Vivitrol), injection",
        "J0570": "Buprenorphine implant (Probuphine), 74.2mg",

        # === ASSESSMENTS & SCREENING ===
        "H0001": "Alcohol/drug assessment",
        "H0002": "Alcohol/drug screening, brief intervention",
        "H0047": "Alcohol/drug screening (e.g., urinalysis)",
        "H0048": "Alcohol/drug testing, collection and handling",
        "90791": "Psychiatric diagnostic evaluation",
        "90792": "Psychiatric diagnostic evaluation with medical services",
        "96150": "Health behavior assessment",

        # === INDIVIDUAL THERAPY ===
        "90832": "Psychotherapy, 30 minutes",
        "90834": "Psychotherapy, 45 minutes",
        "90837": "Psychotherapy, 60 minutes",
        "90839": "Psychotherapy for crisis, first 60 minutes",
        "96152": "Health behavior intervention, individual",
        "H0004": "Behavioral health counseling and therapy, per 15 minutes",

        # === GROUP THERAPY ===
        "90853": "Group psychotherapy",
        "H0005": "Alcohol/drug services, group counseling",

        # === FAMILY THERAPY ===
        "90846": "Family psychotherapy without patient",
        "90847": "Family psychotherapy with patient",
        "T1006": "Alcohol/drug family services, per 15 minutes",

        # === CRISIS & CASE MANAGEMENT ===
        "H2011": "Crisis intervention service, per 15 minutes",
        "H0006": "Alcohol/drug case management, per 15 minutes",
        "T1016": "Case management, per 15 minutes",

        # === PEER SUPPORT & SKILLS TRAINING ===
        "H0038": "Peer support services, per 15 minutes",
        "T1012": "Alcohol/drug peer services, per 15 minutes",
        "H2014": "Skills training and development, per 15 minutes",

        # === MEDICAL/OFFICE VISITS ===
        "99213": "Office/outpatient visit, established patient, low complexity",
        "99214": "Office/outpatient visit, established patient, moderate complexity",
        "99215": "Office/outpatient visit, established patient, high complexity",
        "99221": "Initial hospital care, low complexity",
        "99222": "Initial hospital care, moderate complexity",
        "99223": "Initial hospital care, high complexity",
    }

    def __init__(self):
        self.api_key = os.getenv("STEDI_API_KEY")
        if not self.api_key:
            logger.warning("STEDI_API_KEY not configured")

        # Default provider/facility info - used for network status determination
        # Users can override via facility settings in their profile
        self.default_provider_name = os.getenv("DEFAULT_FACILITY_NAME", "ClearPath Treatment Center")
        self.default_provider_npi = os.getenv("DEFAULT_FACILITY_NPI", "1234567893")
        self.default_provider_taxonomy = os.getenv("DEFAULT_FACILITY_TAXONOMY", "324500000X")
        self.default_provider_ein = os.getenv("DEFAULT_FACILITY_EIN")

        # CMS compliance - X-Forwarded-For header (required Nov 2025)
        self.cms_forwarded_for = os.getenv("CMS_FORWARDED_FOR_IP")

    def _get_headers(self, include_cms_header: bool = True) -> Dict[str, str]:
        """
        Get request headers for Stedi API.

        Args:
            include_cms_header: Include X-Forwarded-For for CMS compliance (required Nov 2025)

        Returns:
            Dict of headers
        """
        headers = {
            "Authorization": f"Key {self.api_key}",
            "Content-Type": "application/json",
        }

        # CMS requires X-Forwarded-For header starting Nov 8, 2025
        if include_cms_header and self.cms_forwarded_for:
            headers["X-Forwarded-For"] = self.cms_forwarded_for

        return headers

    def _format_date(self, d: date) -> str:
        """Format date as YYYYMMDD for Stedi"""
        return d.strftime("%Y%m%d")

    def _generate_control_number(self) -> str:
        """Generate unique control number for request tracking"""
        return str(uuid.uuid4())[:9].replace("-", "")

    def build_eligibility_request(
        self,
        payer_id: str,
        member_id: Optional[str],
        first_name: str,
        last_name: str,
        date_of_birth: date,
        gender: Optional[str] = None,
        service_type_codes: Optional[List[str]] = None,
        date_of_service: Optional[date] = None,
        # Subscriber info (if patient is dependent)
        subscriber_first_name: Optional[str] = None,
        subscriber_last_name: Optional[str] = None,
        subscriber_dob: Optional[date] = None,
        subscriber_relationship: str = "self",
        # Provider/Facility info (from user's settings)
        provider_name: Optional[str] = None,
        provider_npi: Optional[str] = None,
        provider_taxonomy: Optional[str] = None,
        # New: Diagnosis and procedure codes
        diagnosis_codes: Optional[List[str]] = None,
        procedure_codes: Optional[List[str]] = None,
        # New: Custom trace number for tracking
        trace_number: Optional[str] = None,
        # Group/employer number (separate from individual member ID)
        group_number: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        Build a Stedi eligibility request payload.

        Args:
            payer_id: Stedi payer ID (e.g., "AETNA", "BCBS")
            member_id: Insurance member ID
            first_name: Patient first name
            last_name: Patient last name
            date_of_birth: Patient DOB
            gender: M, F, or U
            service_type_codes: List of STCs to check (default: behavioral health codes)
            date_of_service: Proposed treatment date
            subscriber_*: Subscriber info if patient is a dependent
            subscriber_relationship: self, spouse, child, other
            provider_name: Facility name (from user settings)
            provider_npi: Facility NPI (from user settings)
            provider_taxonomy: Provider taxonomy code (from user settings)
            diagnosis_codes: List of ICD-10 diagnosis codes (e.g., ["F33.1", "F41.1"])
            procedure_codes: List of CPT/HCPCS procedure codes (e.g., ["90837", "H0015"])
            trace_number: Custom trace number for tracking (up to 50 chars)

        Returns:
            Dict ready to send to Stedi API
        """
        # Default STCs for behavioral health - use comprehensive list
        if not service_type_codes:
            service_type_codes = self.DEFAULT_BEHAVIORAL_HEALTH_STCS

        # Strip leading/trailing whitespace from names. Stedi rejects names that
        # don't match `^[A-Za-z0-9- ]+$` — a stray leading space (common when a
        # name is copy-pasted or imported from CSV/Salesforce with surrounding
        # whitespace) makes the entire 270 fail validation. Recent prod
        # examples: " SHARI", " SHEEHAN-CARTER".
        first_name = (first_name or "").strip()
        last_name = (last_name or "").strip()
        if not first_name or not last_name:
            raise ValueError(
                "first_name and last_name are required and cannot be empty after stripping whitespace"
            )
        if subscriber_first_name:
            subscriber_first_name = subscriber_first_name.strip()
        if subscriber_last_name:
            subscriber_last_name = subscriber_last_name.strip()

        # Use provided provider info or fall back to defaults
        facility_name = provider_name or self.default_provider_name
        facility_npi = provider_npi or self.default_provider_npi

        # Build provider section
        # providerCode is a role code (BI=Billing, AT=Attending) — NOT the NUCC taxonomy.
        # Taxonomy codes (e.g. 324500000X) are irrelevant to 270 eligibility requests.
        provider_info = {
            "organizationName": facility_name,
            "npi": facility_npi,
            "providerCode": "BI",  # Billing provider — standard for facility eligibility checks
        }

        # Build subscriber — only include memberId if we actually have one.
        # When only a group number is available, payers can look up the subscriber
        # by lastName + DOB + groupNumber and return the real member ID in the 271.
        subscriber: Dict[str, Any] = {
            "firstName": first_name.upper(),
            "lastName": last_name.upper(),
            "dateOfBirth": self._format_date(date_of_birth),
        }
        if member_id:
            subscriber["memberId"] = member_id
        if group_number:
            subscriber["groupNumber"] = group_number

        # Build request
        request = {
            "controlNumber": self._generate_control_number(),
            "tradingPartnerServiceId": payer_id,
            "provider": provider_info,
            "subscriber": subscriber,
        }

        # Add custom trace number if provided (for tracking)
        if trace_number:
            request["traceNumber"] = trace_number[:50]  # Max 50 chars

        # Add gender if provided
        if gender:
            request["subscriber"]["gender"] = gender.upper()

        # If patient is a dependent, add dependent info and use subscriber info.
        # Refuse to silently fall back to a "self" 270 when the caller signaled
        # a dependent relationship but didn't supply subscriber names — that
        # fallback is the root cause of "wrong last name on the policy" bugs:
        # payers (Aetna especially) validate the member ID, ignore the name
        # mismatch, and return the primary policyholder's record.
        # Normalize once: the form historically writes "Self"/"Spouse"/"Child"/
        # "Other" with leading caps, while the validation here checks against
        # canonical lowercase. Without this fold, a patient-is-subscriber check
        # ("Self") was wrongly classified as dependent and the agent saw a
        # confusing "subscriber_first/last_name required" error.
        normalized_relationship = (subscriber_relationship or "self").strip().lower()
        if normalized_relationship and normalized_relationship != "self":
            if not subscriber_first_name or not subscriber_last_name:
                raise ValueError(
                    "subscriber_first_name and subscriber_last_name are required "
                    f"when subscriber_relationship is '{subscriber_relationship}'. "
                    "Without them the request would be sent as 'self' and the payer "
                    "would return the primary policyholder's data, not the patient's."
                )
        if normalized_relationship != "self" and subscriber_first_name and subscriber_last_name:
            # Move patient to dependents. Stedi's real-time 270 schema rejects
            # singular `dependent` — the request must use a `dependents` array
            # ("unknown field `dependent`, expected one of … `dependents`").
            dependent_entry: Dict[str, Any] = {
                "firstName": first_name.upper(),
                "lastName": last_name.upper(),
                "dateOfBirth": self._format_date(date_of_birth),
            }
            if gender:
                dependent_entry["gender"] = gender.upper()
            request["dependents"] = [dependent_entry]

            # Update subscriber with actual subscriber info
            request["subscriber"]["firstName"] = subscriber_first_name.upper()
            request["subscriber"]["lastName"] = subscriber_last_name.upper()
            if subscriber_dob:
                request["subscriber"]["dateOfBirth"] = self._format_date(subscriber_dob)

        # Add encounter info
        encounter = {
            "serviceTypeCodes": service_type_codes,
        }

        if date_of_service:
            encounter["beginningDateOfService"] = self._format_date(date_of_service)
            encounter["endDateOfService"] = self._format_date(date_of_service)

        # Add diagnosis codes (ICD-10)
        if diagnosis_codes:
            encounter["diagnosisCodes"] = [
                {"code": code, "qualifier": "ABK"}  # ABK = ICD-10-CM
                for code in diagnosis_codes
            ]

        # Add procedure codes (CPT/HCPCS)
        if procedure_codes:
            encounter["procedureCodes"] = [
                {"code": code, "qualifier": "HC"}  # HC = HCPCS
                for code in procedure_codes
            ]

        request["encounter"] = encounter

        return request

    async def check_eligibility(
        self,
        payer_id: str,
        member_id: Optional[str],
        first_name: str,
        last_name: str,
        date_of_birth: date,
        gender: Optional[str] = None,
        service_type_codes: Optional[List[str]] = None,
        date_of_service: Optional[date] = None,
        subscriber_first_name: Optional[str] = None,
        subscriber_last_name: Optional[str] = None,
        subscriber_dob: Optional[date] = None,
        subscriber_relationship: str = "self",
        # Provider/Facility info (from user's settings)
        provider_name: Optional[str] = None,
        provider_npi: Optional[str] = None,
        provider_taxonomy: Optional[str] = None,
        # New: Diagnosis and procedure codes
        diagnosis_codes: Optional[List[str]] = None,
        procedure_codes: Optional[List[str]] = None,
        # New: Retry and tracking options
        max_retries: int = 3,
        retry_delay: float = 1.0,
        trace_number: Optional[str] = None,
        # Group/employer number (separate from individual member ID)
        group_number: Optional[str] = None,
    ) -> Tuple[Dict[str, Any], Dict[str, Any]]:
        """
        Perform an eligibility check via Stedi API with retry logic.

        Args:
            payer_id: Stedi payer ID
            member_id: Insurance member ID
            first_name: Patient first name
            last_name: Patient last name
            date_of_birth: Patient DOB
            gender: M, F, or U
            service_type_codes: Service type codes to check
            date_of_service: Proposed treatment date
            subscriber_*: Subscriber info if patient is dependent
            provider_name: User's facility name (for accurate network status)
            provider_npi: User's facility NPI (for accurate network status)
            provider_taxonomy: User's facility taxonomy code
            diagnosis_codes: ICD-10 diagnosis codes
            procedure_codes: CPT/HCPCS procedure codes
            max_retries: Maximum retry attempts (default 3)
            retry_delay: Delay between retries in seconds (default 1.0)
            trace_number: Custom trace number for tracking

        Returns:
            Tuple of (request_payload, response_payload)

        Raises:
            Exception on API errors after all retries
        """
        if not self.api_key:
            raise Exception("STEDI_API_KEY not configured")

        # Build request with all parameters
        request_payload = self.build_eligibility_request(
            payer_id=payer_id,
            member_id=member_id,
            first_name=first_name,
            last_name=last_name,
            date_of_birth=date_of_birth,
            gender=gender,
            service_type_codes=service_type_codes,
            date_of_service=date_of_service,
            subscriber_first_name=subscriber_first_name,
            subscriber_last_name=subscriber_last_name,
            subscriber_dob=subscriber_dob,
            subscriber_relationship=subscriber_relationship,
            provider_name=provider_name,
            provider_npi=provider_npi,
            provider_taxonomy=provider_taxonomy,
            diagnosis_codes=diagnosis_codes,
            procedure_codes=procedure_codes,
            trace_number=trace_number,
            group_number=group_number,
        )

        from app.core.pii_masking import mask_member_id
        logger.info(f"Stedi eligibility check: payer={payer_id}, member={mask_member_id(member_id) if member_id else '(group lookup)'}")
        logger.debug(f"Request payload: {_redact_payload_for_log(request_payload)}")

        last_error = None
        for attempt in range(max_retries):
            try:
                async with httpx.AsyncClient(timeout=30.0) as client:
                    response = await client.post(
                        self.BASE_URL,
                        headers=self._get_headers(),
                        json=request_payload,
                    )

                    response_payload = response.json()

                    logger.info(f"Stedi response status: {response.status_code} (attempt {attempt + 1})")
                    logger.debug(f"Response payload: {_redact_payload_for_log(response_payload)}")

                    # Check for errors
                    if response.status_code != 200:
                        error_msg = response_payload.get("message", "Unknown error")
                        # Don't retry on client errors (4xx)
                        if 400 <= response.status_code < 500:
                            raise Exception(f"Stedi API error: {error_msg}")
                        # Retry on server errors (5xx)
                        raise Exception(f"Stedi API error (retryable): {error_msg}")

                    # Check for response-level errors
                    if response_payload.get("status") == "ERROR":
                        errors = response_payload.get("errors", [])
                        if errors:
                            error_desc = errors[0].get("description", "Unknown error")
                            raise Exception(f"Eligibility check failed: {error_desc}")

                    return request_payload, response_payload

            except httpx.TimeoutException as e:
                last_error = e
                logger.warning(f"Stedi API timeout (attempt {attempt + 1}/{max_retries})")
                if attempt < max_retries - 1:
                    await asyncio.sleep(retry_delay * (attempt + 1))  # Exponential backoff
            except httpx.RequestError as e:
                last_error = e
                logger.warning(f"Stedi API request error (attempt {attempt + 1}/{max_retries}): {e}")
                if attempt < max_retries - 1:
                    await asyncio.sleep(retry_delay * (attempt + 1))
            except Exception as e:
                # Don't retry on non-retryable errors
                if "retryable" not in str(e).lower():
                    raise
                last_error = e
                logger.warning(f"Stedi API error (attempt {attempt + 1}/{max_retries}): {e}")
                if attempt < max_retries - 1:
                    await asyncio.sleep(retry_delay * (attempt + 1))

        raise Exception(f"Eligibility check failed after {max_retries} attempts: {last_error}")

    def parse_response(
        self,
        response: Dict[str, Any],
        policy_context: Optional[Dict[str, Any]] = None,
        requested_service_type_codes: Optional[List[str]] = None,
        member_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        Parse Stedi 271 response into structured data.

        Extracts:
        - Coverage status (active/inactive/payer-rejected)
        - Plan info
        - Deductibles (individual/family, in-network/out-of-network)
        - Out-of-pocket maximums
        - Copays and coinsurance
        - Mental health specific benefits
        - Substance abuse specific benefits
        - Prior authorization requirements
        - Subscriber/dependent info
        - Payer contact info
        - Carve-out and PBM info
        - Medicare/Medicaid identifiers
        - Payer AAA rejections (top-level errors[], subscriber.aaaErrors[],
          payer.aaaErrors[]) → ``coverage_status='Payer Rejected'`` + ``payer_error_*``
          fields. When an AAA error is present the matcher path is skipped.

        When ``policy_context`` is provided (keys: group_number, plan_name, payer_name),
        the parser uses ``match_entered_plan`` to resolve the honest status of the
        *entered* plan against a 271 that may contain multiple planStatus entries
        (ClickUp 86e12jq67). Omit policy_context to keep the legacy "any Active wins"
        behavior for call paths that don't have a BenInsurancePolicy in scope.

        ``requested_service_type_codes`` is the STC list we sent on the wire. When
        supplied alongside policy_context, the matcher uses it to filter out clearly
        unrelated planStatus entries (e.g. dental-only when the request was for
        behavioral health). Pass None to skip the STC filter.

        ``member_id`` enables BCBS home-plan resolution via member-ID alpha prefix.
        BlueCard 271s return the routing payer (e.g. "BCBSF") rather than the
        patient's home plan. When a BCBS prefix is recognized, the resolved home
        plan name overrides ``payer_name_from_response`` and the raw 271 payer name
        is demoted to ``administered_by_name`` (if it differs and that field is
        empty). Pass None for non-BCBS payers or call sites that don't have the
        member ID handy. See ClickUp 86e1g2x35 for the data-driven replacement.

        Returns:
            Dict with parsed summary fields (includes ``matched_plan_status``,
            ``matched_plan_details``, ``other_active_plans`` when policy_context
            is supplied; ``payer_error_*`` when AAA error present).
        """
        parsed = {
            "status": "success",
            "is_active": None,
            "coverage_status": "Unknown",
            "matched_plan_status": None,
            "matched_plan_details": None,
            "other_active_plans": None,
            "payer_error_code": None,
            "payer_error_description": None,
            "payer_error_resolution": None,
            "payer_error_location": None,
            "plan_name": None,
            "plan_type": None,
            "plan_begin_date": None,
            "plan_end_date": None,

            # Subscriber info from response
            "subscriber_name": None,
            "subscriber_member_id": None,
            "subscriber_group_number": None,
            "subscriber_address": None,
            "subscriber_dob_from_response": None,
            "subscriber_gender_from_response": None,
            "subscriber_phone": None,
            "subscriber_email": None,

            # Dependent info
            "dependent_name": None,
            "dependent_relationship": None,
            "dependent_dob_from_response": None,
            "dependent_address": None,

            # Payer info from response
            "payer_name_from_response": None,
            "payer_id_from_response": None,
            "payer_contact_info": None,
            # True when payer_name_from_response was overridden by the BCBS
            # member-ID alpha-prefix resolver. Tells the route layer to overwrite
            # policy.payer_name even past the "already canonical" guard.
            "payer_name_resolved_from_prefix": False,

            # ASO (self-insured trust) detection. See _detect_aso_thin_pattern.
            "is_aso": None,

            # Additional plan details
            "plan_number": None,
            "group_number_from_response": None,
            "group_name": None,
            "plan_description": None,
            "plan_network_id": None,
            "plan_network_description": None,
            "eligibility_begin_date": None,
            "eligibility_end_date": None,

            # Deductibles (in-network)
            "ind_deductible_total": None,
            "ind_deductible_met": None,
            "ind_deductible_remaining": None,
            "fam_deductible_total": None,
            "fam_deductible_met": None,
            "fam_deductible_remaining": None,

            # Deductibles (out-of-network)
            "ind_deductible_oon_total": None,
            "ind_deductible_oon_met": None,
            "ind_deductible_oon_remaining": None,
            "fam_deductible_oon_total": None,
            "fam_deductible_oon_met": None,
            "fam_deductible_oon_remaining": None,

            # Out-of-pocket (in-network)
            "ind_oop_max": None,
            "ind_oop_met": None,
            "ind_oop_remaining": None,
            "fam_oop_max": None,
            "fam_oop_met": None,
            "fam_oop_remaining": None,

            # Out-of-pocket (out-of-network)
            "ind_oop_oon_max": None,
            "ind_oop_oon_met": None,
            "ind_oop_oon_remaining": None,
            "fam_oop_oon_max": None,
            "fam_oop_oon_met": None,
            "fam_oop_oon_remaining": None,

            # Copay/coinsurance (in-network)
            "copay_amount": None,
            "coinsurance_percent": None,

            # Copay/coinsurance (out-of-network)
            "copay_oon_amount": None,
            "coinsurance_oon_percent": None,

            # Mental health (in-network)
            "mh_copay": None,
            "mh_coinsurance_percent": None,
            "mh_inpatient_days_allowed": None,
            "mh_inpatient_days_used": None,
            "mh_inpatient_days_remaining": None,
            "mh_outpatient_visits_allowed": None,
            "mh_outpatient_visits_used": None,
            "mh_outpatient_visits_remaining": None,

            # Mental health (out-of-network)
            "mh_copay_oon": None,
            "mh_coinsurance_oon_percent": None,
            "mh_inpatient_days_oon_allowed": None,
            "mh_inpatient_days_oon_remaining": None,
            "mh_outpatient_visits_oon_allowed": None,
            "mh_outpatient_visits_oon_remaining": None,

            # Substance abuse (in-network)
            "sa_copay": None,
            "sa_coinsurance_percent": None,
            "sa_inpatient_days_allowed": None,
            "sa_inpatient_days_used": None,
            "sa_inpatient_days_remaining": None,
            "sa_detox_days_allowed": None,
            "sa_detox_days_used": None,
            "sa_detox_days_remaining": None,

            # Substance abuse (out-of-network)
            "sa_copay_oon": None,
            "sa_coinsurance_oon_percent": None,
            "sa_inpatient_days_oon_allowed": None,
            "sa_inpatient_days_oon_remaining": None,
            "sa_detox_days_oon_allowed": None,
            "sa_detox_days_oon_remaining": None,

            # Hospital/facility
            "hospital_inpatient_copay": None,
            "hospital_inpatient_coinsurance": None,
            "hospital_outpatient_copay": None,
            "hospital_outpatient_coinsurance": None,
            "urgent_care_copay": None,
            "er_copay": None,

            # Pharmacy
            "pharmacy_deductible": None,
            "pharmacy_deductible_remaining": None,
            "rx_generic_copay": None,
            "rx_brand_copay": None,
            "rx_specialty_copay": None,
            "rx_mail_order_copay": None,
            "pbm_name": None,
            "pbm_phone": None,
            "pbm_member_id": None,
            "drug_formulary_number": None,

            # Administered by (BlueCard / delegated plan administrator)
            "administered_by_name": None,
            "administered_by_id": None,

            # Carve-outs
            "mh_carveout_name": None,
            "mh_carveout_phone": None,
            "mh_carveout_member_id": None,
            "sa_carveout_name": None,
            "sa_carveout_phone": None,
            "sa_carveout_member_id": None,

            # Lifetime/annual limits
            "lifetime_max": None,
            "lifetime_remaining": None,
            "annual_benefit_max": None,
            "annual_benefit_remaining": None,

            # Residential/PHP/IOP
            "residential_days_allowed": None,
            "residential_days_used": None,
            "residential_days_remaining": None,
            "residential_copay": None,
            "residential_coinsurance": None,
            "php_days_allowed": None,
            "php_days_remaining": None,
            "php_copay": None,
            "iop_days_allowed": None,
            "iop_days_remaining": None,
            "iop_copay": None,

            # Medicare/Medicaid
            "medicare_part": None,
            "medicare_mbi": None,
            "medicaid_recipient_id": None,
            "is_medicare": False,
            "is_medicaid": False,
            "is_managed_care": False,

            # COB
            "cob_indicator": None,
            "other_insurance_info": None,

            # Authorization
            "prior_auth_required": None,
            "prior_auth_phone": None,
            "referral_required": None,

            # Payer notes
            "payer_notes": None,
            "bh_benefits_note": None,

            # Provider-affiliation status (HMO/EPO plans use net="N" as an
            # affiliation flag, not a tier flag; see _hmo_affiliation_remap docs)
            "provider_affiliation_status": None,  # "affiliated" | "non_affiliated" | None
            "plan_is_hmo_like": False,  # HM/HN/EP — no real OON tier exists
            "non_affiliated_remap_applied": False,  # True when HMO net="N" was remapped to INN

            # Stedi IDs
            "stedi_eligibility_search_id": response.get("eligibilitySearchId"),
            "stedi_trace_id": response.get("meta", {}).get("outboundTraceId"),
        }

        # Check for errors
        if response.get("status") == "ERROR":
            parsed["status"] = "error"
            errors = response.get("errors", [])
            if errors:
                parsed["error_message"] = errors[0].get("description", "Unknown error")
            return parsed

        # AAA payer rejection — short-circuits the matcher path. The 271 may contain
        # subscriber/payer blocks but the planStatus/benefits will be empty because
        # the payer couldn't locate the member (or the provider, or the plan).
        # The agent needs to know the lookup was rejected, not see a generic
        # NEEDS FOLLOW-UP. status stays 'success' (the HTTP/Stedi call did succeed).
        aaa = _extract_aaa_error(response)
        if aaa:
            parsed["coverage_status"] = "Payer Rejected"
            parsed["is_active"] = None
            parsed["payer_error_code"] = aaa.get("code")
            parsed["payer_error_description"] = aaa.get("description")
            parsed["payer_error_resolution"] = aaa.get("possible_resolutions")
            parsed["payer_error_location"] = aaa.get("location")
            # Continue parsing the rest of the response so subscriber/payer info still
            # surfaces — but don't try to resolve plan status (no usable data).

        # =================================================================
        # SUBSCRIBER INFO
        # =================================================================
        subscriber = response.get("subscriber", {})
        if subscriber:
            first = subscriber.get("firstName", "")
            last = subscriber.get("lastName", "")
            if first or last:
                parsed["subscriber_name"] = f"{first} {last}".strip()
            parsed["subscriber_member_id"] = subscriber.get("memberId")
            parsed["subscriber_group_number"] = subscriber.get("groupNumber")
            parsed["subscriber_gender_from_response"] = subscriber.get("gender")

            # Parse DOB
            dob = subscriber.get("dateOfBirth")
            if dob:
                try:
                    parsed["subscriber_dob_from_response"] = datetime.strptime(dob, "%Y%m%d").date()
                except:
                    pass

            # Address
            addr = subscriber.get("address", {})
            if addr:
                parsed["subscriber_address"] = {
                    "line1": addr.get("address1"),
                    "line2": addr.get("address2"),
                    "city": addr.get("city"),
                    "state": addr.get("state"),
                    "zip": addr.get("postalCode"),
                }

            # Subscriber contact info (phone, email)
            sub_contact_raw = subscriber.get("contactInformation", [])
            sub_contacts = []
            if isinstance(sub_contact_raw, list):
                sub_contacts = sub_contact_raw
            elif isinstance(sub_contact_raw, dict):
                sub_contacts = sub_contact_raw.get("contacts", [])

            for c in sub_contacts:
                if isinstance(c, dict):
                    if c.get("communicationMode") == "Telephone":
                        parsed["subscriber_phone"] = c.get("communicationNumber")
                    elif c.get("communicationMode") == "Email":
                        parsed["subscriber_email"] = c.get("communicationNumber")

        # =================================================================
        # DEPENDENT INFO
        # =================================================================
        # Stedi's real-time 271 returns dependents as an array (`response.dependents`)
        # matching the 270 request shape. Fall back to legacy singular `dependent`
        # for batch/historical payloads that may still use the older shape. Take the
        # first entry — multi-dependent inquiries are out of scope for our flow.
        dependents_list = response.get("dependents") or []
        if dependents_list and isinstance(dependents_list, list):
            dependent = dependents_list[0] if isinstance(dependents_list[0], dict) else {}
        else:
            dependent = response.get("dependent", {}) or {}
        if dependent:
            first = dependent.get("firstName", "")
            last = dependent.get("lastName", "")
            if first or last:
                parsed["dependent_name"] = f"{first} {last}".strip()
            # Stedi's 271 uses `relationToSubscriber` (no "ship"); some older payloads
            # may use `relationshipToSubscriber`. Accept both.
            parsed["dependent_relationship"] = (
                dependent.get("relationToSubscriber")
                or dependent.get("relationshipToSubscriber")
            )

            dob = dependent.get("dateOfBirth")
            if dob:
                try:
                    parsed["dependent_dob_from_response"] = datetime.strptime(dob, "%Y%m%d").date()
                except:
                    pass

            # Address. When the patient is a dependent (e.g. minor child on a
            # parent's policy), Stedi returns the patient's address here rather
            # than under `subscriber.address`. Mirror the subscriber shape so
            # the VOB UI can render it the same way.
            dep_addr = dependent.get("address", {})
            if dep_addr:
                parsed["dependent_address"] = {
                    "line1": dep_addr.get("address1"),
                    "line2": dep_addr.get("address2"),
                    "city": dep_addr.get("city"),
                    "state": dep_addr.get("state"),
                    "zip": dep_addr.get("postalCode"),
                }

        # =================================================================
        # PAYER INFO
        # =================================================================
        payer = response.get("payer", {})
        if payer:
            raw_payer_name = payer.get("name")
            normalized_271_name: Optional[str] = None
            if raw_payer_name:
                normalized = normalize_insurance(raw_payer_name)
                normalized_271_name = normalized.canonical_name or raw_payer_name
                parsed["payer_name_from_response"] = normalized_271_name
            else:
                parsed["payer_name_from_response"] = raw_payer_name
            parsed["payer_id_from_response"] = payer.get("payerId")

            # BCBS home-plan resolution via member-ID alpha prefix.
            # The 271 payer.name is the BlueCard routing partner ("BCBSF" for any
            # member whose request landed at Florida Blue's hub), not the patient's
            # home plan. The alpha prefix on the member ID is the deterministic
            # identifier: XJJ/VMY/etc. → Florida Blue; ZCO/QMP/etc. → BCBS-TX.
            # When the prefix is recognized, override payer_name_from_response
            # with the home plan and demote the 271 payer.name to administered_by_name.
            # See ClickUp 86e1g2x35 for the data-driven replacement of the static dict.
            if member_id:
                try:
                    from app.services.smart_payer_service import get_smart_payer_service
                    smart = get_smart_payer_service()
                    prefix_info = smart.lookup_bcbs_by_prefix(member_id)
                    prefix_3 = smart.extract_bcbs_alpha_prefix(member_id)
                    # Only override when the home plan is KNOWN. An unknown prefix
                    # returns home_plan_known=False / name=None — we must NOT label
                    # it (a wrong-but-confident home plan is the exact landmine we're
                    # working around). The post-271 administered_by learning in the
                    # route layer identifies and persists the real home plan instead.
                    home_plan_known = bool(
                        prefix_info and prefix_info.get("home_plan_known") and prefix_info.get("name")
                    )
                    if home_plan_known:
                        home_plan_name = prefix_info["name"]
                        # Demote the raw 271 name into administered_by_name when it's
                        # genuinely a different label and that slot isn't already used.
                        if (
                            normalized_271_name
                            and normalized_271_name.strip().lower() != home_plan_name.strip().lower()
                            and not parsed.get("administered_by_name")
                        ):
                            parsed["administered_by_name"] = normalized_271_name
                            parsed["administered_by_id"] = payer.get("payerId")
                        parsed["payer_name_from_response"] = home_plan_name
                        # Sentinel — tells the route layer that the home-plan name
                        # came from the deterministic alpha-prefix map, so it should
                        # overwrite policy.payer_name even when the stored value
                        # looks "canonical" (a canonically spelled wrong BCBS plan
                        # is still wrong).
                        parsed["payer_name_resolved_from_prefix"] = True
                        logger.info(
                            f"Resolved BCBS home plan via member-ID prefix '{prefix_3}' → '{home_plan_name}' "
                            f"(271 payer.name was '{normalized_271_name}')"
                        )
                except Exception as e:
                    # Resolution is best-effort — don't fail the whole parse on a
                    # prefix-lookup hiccup. Fall through to the raw 271 name.
                    logger.warning(f"BCBS prefix resolution skipped in parse_response: {e}")

            # Contact info - can be array or dict with 'contacts' key
            contact_info_raw = payer.get("contactInformation", [])
            contacts = []
            if isinstance(contact_info_raw, list):
                contacts = contact_info_raw
            elif isinstance(contact_info_raw, dict):
                contacts = contact_info_raw.get("contacts", [])

            if contacts:
                contact_info = {}
                for c in contacts:
                    if isinstance(c, dict):
                        if c.get("communicationMode") == "Telephone":
                            contact_info["phone"] = c.get("communicationNumber")
                        elif c.get("communicationMode") == "Facsimile":
                            contact_info["fax"] = c.get("communicationNumber")
                        elif c.get("communicationMode") == "Email":
                            contact_info["email"] = c.get("communicationNumber")
                        elif c.get("communicationMode") == "URL":
                            contact_info["url"] = c.get("communicationNumber")
                if contact_info:
                    parsed["payer_contact_info"] = contact_info

        # Extract plan info from planStatus or subscriber. Skip the matcher entirely
        # when the payer already rejected the lookup (AAA error) — there's nothing
        # to disambiguate and "Payer Rejected" must not be overwritten.
        plan_status = response.get("planStatus", [])
        if plan_status and not aaa:
            if policy_context is not None:
                # New matcher path: resolve the *entered* plan's status, and surface
                # any other active plans for agent follow-up. See ClickUp 86e12jq67.
                matched_entry, other_active, matched_status = match_entered_plan(
                    plan_status,
                    policy_context,
                    requested_service_type_codes=requested_service_type_codes,
                )
                parsed["matched_plan_status"] = matched_status
                parsed["matched_plan_details"] = (
                    matched_entry.get("planDetails") if matched_entry else None
                )
                parsed["other_active_plans"] = [
                    _serialize_other_plan(e) for e in other_active
                ] or None

                if matched_status == "Active":
                    parsed["is_active"] = True
                    parsed["coverage_status"] = "Active"
                elif matched_status == "Inactive":
                    parsed["is_active"] = False
                    parsed["coverage_status"] = "Inactive"
                elif matched_status == "Mixed":
                    parsed["is_active"] = False
                    parsed["coverage_status"] = "Mixed — please verify manually"
                else:  # Unknown / anything unexpected
                    parsed["is_active"] = None
                    parsed["coverage_status"] = "Unknown"

                # Still capture plan_name from the matched (or first) entry for the
                # downstream summary fields.
                plan_name_source = matched_entry or plan_status[0]
                if not parsed["plan_name"]:
                    parsed["plan_name"] = plan_name_source.get("planCoverage")
            else:
                # Legacy path — no policy context supplied, preserve pre-fix behavior
                # (any Active entry wins). Used by call sites we haven't updated yet.
                for ps in plan_status:
                    status_code = ps.get("statusCode")
                    if status_code == "1":  # Active — takes priority
                        parsed["is_active"] = True
                        parsed["coverage_status"] = "Active"
                    elif status_code == "6":  # Inactive — only set if active hasn't been confirmed
                        if parsed["is_active"] is not True:
                            parsed["is_active"] = False
                            parsed["coverage_status"] = "Inactive"

                    # Get plan name
                    if not parsed["plan_name"]:
                        parsed["plan_name"] = ps.get("planCoverage")

        # Extract from planInformation
        plan_info = response.get("planInformation", {})
        if plan_info:
            if not parsed["plan_name"]:
                parsed["plan_name"] = plan_info.get("planCoverage")
            parsed["plan_number"] = plan_info.get("planNumber")
            parsed["group_number_from_response"] = plan_info.get("groupNumber") or parsed.get("subscriber_group_number")
            parsed["group_name"] = plan_info.get("groupDescription")
            parsed["plan_description"] = plan_info.get("planDescription")
            parsed["plan_network_id"] = plan_info.get("planNetworkId")
            parsed["plan_network_description"] = plan_info.get("planNetworkIdDescription")

            # Check for Medicare/Medicaid and extract plan type
            insurance_type = plan_info.get("insuranceTypeCode", "")
            if insurance_type in ["MA", "MB", "MC", "MD"]:
                parsed["is_medicare"] = True
                parsed["medicare_part"] = insurance_type
            elif insurance_type == "MC":
                parsed["is_medicaid"] = True
            elif insurance_type == "HM":
                parsed["is_managed_care"] = True

            # Map insurance type code to plan type (PPO, HMO, etc.)
            plan_type_mapping = {
                "HM": "HMO",      # Health Maintenance Organization
                "PP": "PPO",      # Preferred Provider Organization
                "PR": "PPO",      # Preferred Provider Organization (alternate code)
                "EP": "EPO",      # Exclusive Provider Organization
                "PS": "POS",      # Point of Service
                "IN": "Indemnity", # Indemnity
                "HN": "HMO",      # HMO Medicare Risk
                "TV": "Traditional", # Traditional
                "VA": "Veterans",  # Veterans Affairs
                "CH": "CHAMPUS",  # CHAMPUS/TRICARE
                "CI": "Commercial", # Commercial Insurance
                "DS": "Disability", # Disability
                "OF": "Other Federal", # Other Federal Program
                "WC": "Workers Comp", # Workers' Compensation
            }
            if insurance_type and not parsed.get("plan_type"):
                parsed["plan_type"] = plan_type_mapping.get(insurance_type)

        # Extract dates from planDateInformation
        plan_dates = response.get("planDateInformation", {})
        if plan_dates:
            if plan_dates.get("planBegin"):
                try:
                    parsed["plan_begin_date"] = datetime.strptime(
                        plan_dates["planBegin"], "%Y%m%d"
                    ).date()
                except:
                    pass
            if plan_dates.get("planEnd"):
                try:
                    parsed["plan_end_date"] = datetime.strptime(
                        plan_dates["planEnd"], "%Y%m%d"
                    ).date()
                except:
                    pass
            if plan_dates.get("eligibilityBegin"):
                try:
                    parsed["eligibility_begin_date"] = datetime.strptime(
                        plan_dates["eligibilityBegin"], "%Y%m%d"
                    ).date()
                except:
                    pass
            if plan_dates.get("eligibilityEnd"):
                try:
                    parsed["eligibility_end_date"] = datetime.strptime(
                        plan_dates["eligibilityEnd"], "%Y%m%d"
                    ).date()
                except:
                    pass

        # Process benefitsInformation array
        benefits = response.get("benefitsInformation", [])
        payer_notes_list = []

        # ---------------------------------------------------------------
        # HMO/EPO non-affiliated remap (ClickUp: BCBS-TX MyBlue Health probe)
        # ---------------------------------------------------------------
        # When the patient's plan is an HMO (HM/HN) or EPO (EP), there is no
        # structured out-of-network tier — non-emergency OON care is simply not
        # covered. If the payer returns financials tagged inPlanNetworkIndicator
        # ="N" *along with* a "BENEFITS RETURNED BASED ON NON-AFFILIATED PROVIDER
        # STATUS." (or similar) note, the "N" is the payer's way of flagging
        # provider-affiliation status, not a benefit tier. The dollar values are
        # the plan's only set of values — which IS the in-network tier.
        #
        # Gate: BOTH signals required (HMO-like insurance code AND explicit
        # non-affiliated text). Without both, we leave behavior unchanged.
        HMO_LIKE_INSURANCE_CODES = {"HM", "HN", "EP"}
        NON_AFFILIATED_PHRASES = (
            "NON-AFFILIATED PROVIDER",
            "NON AFFILIATED PROVIDER",
            "OUT-OF-AREA PROVIDER",
            "OUT OF AREA PROVIDER",
            "NOT CONTRACTED",
            "NON-PARTICIPATING PROVIDER",
            "NON PARTICIPATING PROVIDER",
        )

        plan_is_hmo_like = any(
            b.get("insuranceTypeCode") in HMO_LIKE_INSURANCE_CODES
            for b in benefits
        )
        non_affiliated_text_found = False
        for b in benefits:
            for ai in (b.get("additionalInformation") or []):
                desc = (ai.get("description") or "").upper()
                if any(p in desc for p in NON_AFFILIATED_PHRASES):
                    non_affiliated_text_found = True
                    break
            if non_affiliated_text_found:
                break

        parsed["plan_is_hmo_like"] = plan_is_hmo_like
        # Surface the non_affiliated status for ALL plan types (HMO/EPO/PPO/POS)
        # so the UI banner can render with appropriate copy. The data REMAP (N→INN)
        # remains gated on HMO/EPO only — PPO/POS legitimately have an OON tier
        # so we don't know whether non-affiliated PPO values are INN or OON.
        if non_affiliated_text_found:
            parsed["provider_affiliation_status"] = "non_affiliated"
        elif plan_is_hmo_like:
            # HMO with no non-affiliated text → provider is affiliated. For PPO
            # we can't infer "affiliated" from absence (most PPO 271s never
            # mention affiliation), so leave it None.
            parsed["provider_affiliation_status"] = "affiliated"

        remap_n_to_inn = plan_is_hmo_like and non_affiliated_text_found
        parsed["non_affiliated_remap_applied"] = remap_n_to_inn
        if remap_n_to_inn:
            logger.info(
                "HMO/EPO non-affiliated remap applied — routing net='N' financials "
                "to in-network columns (plan has no real OON tier)"
            )
        elif non_affiliated_text_found:
            logger.info(
                "Non-HMO non-affiliated provider detected (plan_type=%s) — "
                "banner will render, but values stay in OON columns",
                parsed.get("plan_type"),
            )

        # Pre-scan for explicit OON entries so the net="W" mirror logic knows
        # when to defer. See _process_benefit's code-"C"/"G" branches.
        # When the HMO non-affiliated remap is active, every "N" becomes INN
        # so there are no "explicit OON" entries to defer to — skip the W mirror
        # gating entirely (it doesn't apply).
        has_explicit_oon_deductible = (not remap_n_to_inn) and any(
            b.get("code") == "C" and b.get("inPlanNetworkIndicatorCode") == "N"
            for b in benefits
        )
        has_explicit_oon_oop = (not remap_n_to_inn) and any(
            b.get("code") == "G" and b.get("inPlanNetworkIndicatorCode") == "N"
            for b in benefits
        )
        has_explicit_oon_limits = (not remap_n_to_inn) and any(
            b.get("code") == "F" and b.get("inPlanNetworkIndicatorCode") == "N"
            for b in benefits
        )

        for benefit in benefits:
            self._process_benefit(
                benefit, parsed, payer_notes_list,
                has_explicit_oon_deductible=has_explicit_oon_deductible,
                has_explicit_oon_oop=has_explicit_oon_oop,
                has_explicit_oon_limits=has_explicit_oon_limits,
                remap_n_to_inn=remap_n_to_inn,
            )

        # Combine payer notes
        if payer_notes_list:
            parsed["payer_notes"] = "\n".join(payer_notes_list)

        # General-tier fallback for HMO/EPO non-affiliated plans:
        # BCBS-TX and similar payers often return copay/coinsurance only with
        # service-type-specific scopes (STC 51 emergency-accident, 52 emergency-
        # medical, UC urgent-care) — no STC 30 "general" entry. For HMO/EPO
        # plans where the remap is active, those values ARE the plan's only
        # tier and effectively describe the patient's out-of-pocket exposure.
        # Promote the first emergency/urgent-care percentage and copay into
        # the general copay_amount/coinsurance_percent columns so the UI's
        # "Your Coverage" summary doesn't show dashes.
        if remap_n_to_inn:
            if parsed["coinsurance_percent"] is None:
                for b in benefits:
                    if b.get("code") != "A":
                        continue
                    stcs_b = b.get("serviceTypeCodes") or []
                    if any(s in stcs_b for s in ("51", "52", "UC")):
                        pct_raw = b.get("benefitPercent")
                        if pct_raw is None:
                            continue
                        try:
                            pct_val = float(pct_raw)
                            pct_int = int(pct_val * 100) if pct_val <= 1 else int(pct_val)
                            parsed["coinsurance_percent"] = pct_int
                            break
                        except (TypeError, ValueError):
                            continue
            if parsed["copay_amount"] is None:
                for b in benefits:
                    if b.get("code") != "B":
                        continue
                    stcs_b = b.get("serviceTypeCodes") or []
                    if any(s in stcs_b for s in ("51", "52", "UC")):
                        amt_raw = b.get("benefitAmount")
                        if amt_raw is None:
                            continue
                        try:
                            parsed["copay_amount"] = float(amt_raw)
                            break
                        except (TypeError, ValueError):
                            continue

        # Detect single-service-type rejection (e.g. Anthem CA / CareFirst)
        # These payers require one service type per transaction; BH-specific codes are
        # rejected but general (30) benefits are still returned.
        if parsed["payer_notes"] and "RESUBMIT WITH ONE SERVICE TYPE" in parsed["payer_notes"]:
            parsed["bh_benefits_note"] = (
                "This payer returned general health benefits only. "
                "BH-specific deductibles/copays may differ — verify mental health benefits separately."
            )
            logger.info("Detected single-service-type payer — BH benefits not returned in this response")

        # Fallback: if prior auth is required but no dedicated phone was found,
        # use the payer's main contact phone
        if parsed["prior_auth_required"] and not parsed["prior_auth_phone"]:
            payer_contact = parsed.get("payer_contact_info") or {}
            if isinstance(payer_contact, dict) and payer_contact.get("phone"):
                parsed["prior_auth_phone"] = payer_contact["phone"]

        # Fallback: some payers (e.g. BlueCard) put insuranceTypeCode and planCoverage
        # only on benefitsInformation entries, not on planInformation.
        # Scan the first few benefits to fill in any still-missing top-level fields.
        plan_type_mapping = {
            "HM": "HMO", "PP": "PPO", "PR": "PPO", "EP": "EPO",
            "PS": "POS", "IN": "Indemnity", "HN": "HMO", "TV": "Traditional",
            "VA": "Veterans", "CH": "CHAMPUS", "CI": "Commercial",
            "DS": "Disability", "OF": "Other Federal", "WC": "Workers Comp",
        }
        for benefit in benefits[:5]:
            if not parsed["plan_type"]:
                ins_code = benefit.get("insuranceTypeCode")
                ins_type = benefit.get("insuranceType", "")
                if ins_code and ins_code in plan_type_mapping:
                    parsed["plan_type"] = plan_type_mapping[ins_code]
                elif "PPO" in ins_type.upper():
                    parsed["plan_type"] = "PPO"
                elif "HMO" in ins_type.upper():
                    parsed["plan_type"] = "HMO"
                elif "EPO" in ins_type.upper():
                    parsed["plan_type"] = "EPO"
            if not parsed["plan_name"]:
                plan_coverage = benefit.get("planCoverage")
                if plan_coverage:
                    parsed["plan_name"] = plan_coverage
            if parsed["plan_type"] and parsed["plan_name"]:
                break

        # Last resort: many BlueCard/BCBS 271s never declare a network plan type
        # (PPO/HMO/EPO) — they only carry an insurance *class* like "Commercial"
        # (insuranceTypeCode C1). Fall back to that class label so the UI shows a
        # meaningful plan type instead of a bare "-". Mirrors VerifyTx, which
        # surfaces "Commercial" for these responses. A real network type, when the
        # payer declares one, always wins (this only runs when plan_type is empty).
        if not parsed["plan_type"]:
            for benefit in benefits[:5]:
                ins_type_label = (benefit.get("insuranceType") or "").strip()
                if ins_type_label:
                    parsed["plan_type"] = ins_type_label.title()
                    break

        parsed["is_aso"] = self._detect_aso_thin_pattern(parsed, response)

        return parsed

    @staticmethod
    def _detect_aso_thin_pattern(parsed: Dict[str, Any], response: Dict[str, Any]) -> bool:
        """ASO (self-insured trust) plans: the carrier (BCBS, Aetna, etc.) admins
        the network and confirms eligibility, but the trust's SPD owns benefit
        terms — so the 271 comes back Active with a group/plan name and an
        EB*U "Contact Following Entity" pointing to customer service, but no
        copay/deductible/coinsurance fields populated.

        EDI cleverness won't surface those benefits (per-STC retries return the
        same thin response — see scripts/bcbs_il_stc_probe.py). The UI needs to
        render a dedicated banner instead of an empty benefits panel.

        Conservative detection — all must hold:
          - is_active is True (carrier confirmed eligibility)
          - group_number present (subscriber.groupNumber or planInformation)
          - no cost data populated on any standard benefit field
          - at least one benefitsInformation entry with code "U" (Contact
            Following Entity for Eligibility or Benefit Info)

        NOT asserted on a BlueCard-hub (QDTRP) response: that 271 is thin because
        of inter-plan ROUTING, not a self-insured SPD — the member's home plan may
        return full PPO benefits on a direct 271. ASO-thin and hub-thin are
        indistinguishable here, so we defer the call until the prefix converges to
        a direct home-plan route (the response-as-truth / self-heal path).
        """
        if (response.get("tradingPartnerServiceId") or "").upper() == "QDTRP":
            return False

        if parsed.get("is_active") is not True:
            return False

        group_number = parsed.get("subscriber_group_number") or parsed.get("group_number_from_response")
        if not group_number:
            return False

        # If any cost-bearing field is populated, the carrier did surface
        # benefits — this is not an ASO thin-Active case.
        cost_fields = (
            "copay_amount", "coinsurance_percent",
            "copay_oon_amount", "coinsurance_oon_percent",
            "ind_deductible_total", "ind_deductible_remaining",
            "fam_deductible_total", "fam_deductible_remaining",
            "ind_deductible_oon_total", "fam_deductible_oon_total",
            "ind_oop_max", "ind_oop_remaining",
            "fam_oop_max", "fam_oop_remaining",
            "mh_copay", "mh_coinsurance_percent",
            "sa_copay", "sa_coinsurance_percent",
        )
        if any(parsed.get(f) is not None for f in cost_fields):
            return False

        benefits_info = response.get("benefitsInformation", []) or []
        has_contact_following_entity = any(
            isinstance(b, dict) and b.get("code") == "U"
            for b in benefits_info
        )
        if not has_contact_following_entity:
            return False

        return True

    def _process_benefit(
        self,
        benefit: Dict[str, Any],
        parsed: Dict[str, Any],
        payer_notes: List[str],
        has_explicit_oon_deductible: bool = True,
        has_explicit_oon_oop: bool = True,
        has_explicit_oon_limits: bool = True,
        remap_n_to_inn: bool = False,
    ):
        """Process a single benefit entry and update parsed dict.

        has_explicit_oon_deductible / has_explicit_oon_oop / has_explicit_oon_limits:
        whether the response contains any net="N" code-C / code-G / code-F entries.
        When False, the corresponding "W" entries are mirrored into the OON summary
        columns (Aetna POS II pattern — "W" means "applies to both networks").
        Defaults to True (safe — skip mirror) for back-compat with callers that
        don't pre-scan the response.

        remap_n_to_inn: when True, treat ``inPlanNetworkIndicatorCode="N"`` as
        in-network. Set by the caller after the HMO/EPO non-affiliated-provider
        detection — for those plans, "N" is a provider-affiliation flag rather
        than a benefit-tier flag, and the dollar values are the plan's only
        (i.e. in-network) tier.
        """
        code = benefit.get("code")
        name = benefit.get("name", "")

        # Get service types this benefit applies to
        stcs = benefit.get("serviceTypeCodes", [])
        is_mh = "MH" in stcs or "A4" in stcs or "A6" in stcs
        is_sa = "AI" in stcs or "AJ" in stcs or "AK" in stcs
        is_general = "30" in stcs or not stcs  # Empty often means general
        is_hospital_inpatient = "47" in stcs
        is_hospital_outpatient = "48" in stcs
        is_pharmacy = "88" in stcs
        is_urgent_care = "UC" in stcs
        # STC 51 = "Hospital - Emergency Accident", 52 = "Hospital - Emergency Medical",
        # ER = "Emergency Services", 86 = "Emergency Room". All four are emergency-tier.
        is_emergency = "ER" in stcs or "86" in stcs or "51" in stcs or "52" in stcs
        # Residential and PHP — note these STCs are NOT included in is_mh/is_sa above
        is_residential = "BH" in stcs or "BJ" in stcs
        is_php = any(s in stcs for s in ["A8", "82", "83", "BB"])

        # Get coverage level
        coverage_level = benefit.get("coverageLevelCode", "")
        is_individual = coverage_level in ["IND", ""]
        is_family = coverage_level == "FAM"

        # Get network status
        network = benefit.get("inPlanNetworkIndicatorCode", "")
        is_in_network = network in ["Y", "W", ""]  # Y=Yes, W=Not applicable, empty=assume in-network
        is_out_of_network = network == "N"
        # HMO/EPO non-affiliated remap: when the plan has no real OON tier,
        # treat the "N" tag as a provider-affiliation flag and route the values
        # to the in-network columns. (See pre-scan block in parse_response.)
        if remap_n_to_inn and is_out_of_network:
            is_in_network = True
            is_out_of_network = False
        # "W" (EDI "Not Applicable") is commonly used by POS-style payers (Aetna POS II etc.)
        # to signal "value applies to both INN and OON." Used in code-C/G branches below to
        # mirror the INN value into OON columns when the response has no explicit net="N"
        # counterpart (ClickUp 86e12qtd8).
        is_network_agnostic = network == "W"

        # Get time qualifier
        time_code = benefit.get("timeQualifierCode", "")
        is_remaining = time_code == "29"
        is_calendar_year = time_code == "23"
        is_year_to_date = time_code == "24"  # Amount used/met so far this year
        is_lifetime = time_code == "32"

        # Get values
        amount = benefit.get("benefitAmount")
        if amount:
            try:
                amount = float(amount)
            except:
                amount = None

        percent = benefit.get("benefitPercent")
        if percent:
            try:
                percent = int(float(percent) * 100) if float(percent) <= 1 else int(float(percent))
            except:
                percent = None

        quantity = benefit.get("benefitQuantity")
        if quantity:
            try:
                quantity = int(quantity)
            except:
                quantity = None

        # Related entities — fetched once, used in auth check and carve-out extraction
        related_entities = benefit.get("benefitsRelatedEntities", [])

        # Check authorization requirement
        auth_indicator = benefit.get("authOrCertIndicator", "")
        if auth_indicator == "Y":
            if is_mh or is_sa or is_residential or is_php:
                parsed["prior_auth_required"] = True
            elif is_general and parsed["prior_auth_required"] is None:
                parsed["prior_auth_required"] = True
            # Extract prior auth phone from related entities on this benefit
            if not parsed["prior_auth_phone"]:
                for entity in related_entities:
                    contact_raw = entity.get("contactInformation", [])
                    contacts = contact_raw if isinstance(contact_raw, list) else contact_raw.get("contacts", [])
                    for c in contacts:
                        if isinstance(c, dict) and c.get("communicationMode") == "Telephone":
                            parsed["prior_auth_phone"] = c.get("communicationNumber")
                            break
                    if parsed["prior_auth_phone"]:
                        break

        # =================================================================
        # EXTRACT CARVE-OUT / PBM INFO FROM benefitsRelatedEntities
        # =================================================================
        for entity in related_entities:
            entity_id = entity.get("entityIdentifier", "")
            entity_name = entity.get("entityName")
            entity_member_id = entity.get("entityIdentificationValue")

            # Get phone from contact info
            entity_phone = None
            contact_info_raw = entity.get("contactInformation", [])
            contacts = []
            if isinstance(contact_info_raw, list):
                contacts = contact_info_raw
            elif isinstance(contact_info_raw, dict):
                contacts = contact_info_raw.get("contacts", [])
            for c in contacts:
                if c.get("communicationMode") == "Telephone":
                    entity_phone = c.get("communicationNumber")
                    break

            # BlueCard home plan / delegated plan administrator. Per the payer's
            # support guidance, a successful BCBS 271 carries the patient's actual
            # home plan in benefitsRelatedEntities — use it to confirm the real
            # payer (the top-level payer.name is only the BlueCard routing partner).
            # "PR" = Payer, "Party Performing Verification" = the administering plan.
            # NOT "IL" (Insured/Subscriber) — that's the patient, not a plan, and
            # capturing it would mislabel administered_by with a person's name.
            if entity_id in ["Party Performing Verification", "PR"]:
                if entity_name and not parsed["administered_by_name"]:
                    parsed["administered_by_name"] = entity_name
                # Capture the home plan's payer/CMS ID even when the name was
                # already resolved (e.g. via the member-ID prefix) so the route
                # layer can resolve a real Stedi trading-partner ID for learning.
                if entity_member_id and not parsed.get("administered_by_id"):
                    parsed["administered_by_id"] = entity_member_id

            # Pharmacy Benefit Manager
            elif entity_id in ["PBM", "P3"]:
                if not parsed["pbm_name"]:
                    parsed["pbm_name"] = entity_name
                    parsed["pbm_phone"] = entity_phone
                    parsed["pbm_member_id"] = entity_member_id

            # Mental Health carve-out
            elif entity_id in ["MH", "BH"] or (is_mh and entity_name):
                if not parsed["mh_carveout_name"]:
                    parsed["mh_carveout_name"] = entity_name
                    parsed["mh_carveout_phone"] = entity_phone
                    parsed["mh_carveout_member_id"] = entity_member_id

            # Substance Abuse carve-out
            elif entity_id in ["SA", "SU"] or (is_sa and entity_name):
                if not parsed["sa_carveout_name"]:
                    parsed["sa_carveout_name"] = entity_name
                    parsed["sa_carveout_phone"] = entity_phone
                    parsed["sa_carveout_member_id"] = entity_member_id

        # =================================================================
        # EXTRACT MEDICARE/MEDICAID IDs FROM benefitsAdditionalInformation
        # =================================================================
        add_info = benefit.get("benefitsAdditionalInformation", {})
        if add_info:
            if add_info.get("hicNumber"):
                parsed["medicare_mbi"] = add_info["hicNumber"]
                parsed["is_medicare"] = True
            if add_info.get("medicaidRecipientIdNumber"):
                parsed["medicaid_recipient_id"] = add_info["medicaidRecipientIdNumber"]
                parsed["is_medicaid"] = True
            if add_info.get("drugFormularyNumber"):
                parsed["drug_formulary_number"] = add_info["drugFormularyNumber"]

        # Process by benefit type code
        # If the new matcher already resolved a verdict at the planStatus level,
        # don't let per-benefit code 1/6 entries override it. This prevents a single
        # "Active Coverage" benefit line from flipping a Mixed/Inactive check back
        # to Active (ClickUp 86e12jq67).
        matcher_ran = parsed.get("matched_plan_status") is not None

        if code == "1":  # Active coverage
            if not parsed["is_active"] and not matcher_ran:
                parsed["is_active"] = True
                parsed["coverage_status"] = "Active"
            # Get plan name from planCoverage field (preferred) or benefit name
            plan_coverage = benefit.get("planCoverage")
            if plan_coverage and not parsed["plan_name"]:
                parsed["plan_name"] = plan_coverage
            elif not parsed["plan_name"] and name and name != "Active Coverage":
                parsed["plan_name"] = name

        elif code == "6":  # Inactive — only mark inactive if active coverage hasn't already been confirmed
            if parsed["is_active"] is not True and not matcher_ran:
                parsed["is_active"] = False
                parsed["coverage_status"] = "Inactive"

        elif code == "C":  # Deductible
            if is_pharmacy and is_in_network and amount:
                if is_remaining:
                    parsed["pharmacy_deductible_remaining"] = amount
                elif not parsed["pharmacy_deductible"]:
                    parsed["pharmacy_deductible"] = amount
            elif is_in_network:
                if is_individual:
                    if is_remaining:
                        parsed["ind_deductible_remaining"] = amount
                    elif is_year_to_date and not parsed["ind_deductible_met"]:
                        parsed["ind_deductible_met"] = amount
                    elif is_calendar_year:
                        parsed["ind_deductible_total"] = amount
                    elif not parsed["ind_deductible_total"]:
                        parsed["ind_deductible_total"] = amount
                elif is_family:
                    if is_remaining:
                        parsed["fam_deductible_remaining"] = amount
                    elif is_year_to_date and not parsed["fam_deductible_met"]:
                        parsed["fam_deductible_met"] = amount
                    elif is_calendar_year:
                        parsed["fam_deductible_total"] = amount
                    elif not parsed["fam_deductible_total"]:
                        parsed["fam_deductible_total"] = amount
            elif is_out_of_network:
                if is_individual:
                    if is_remaining:
                        parsed["ind_deductible_oon_remaining"] = amount
                    elif is_year_to_date and not parsed["ind_deductible_oon_met"]:
                        parsed["ind_deductible_oon_met"] = amount
                    elif is_calendar_year:
                        parsed["ind_deductible_oon_total"] = amount
                    elif not parsed["ind_deductible_oon_total"]:
                        parsed["ind_deductible_oon_total"] = amount
                elif is_family:
                    if is_remaining:
                        parsed["fam_deductible_oon_remaining"] = amount
                    elif is_year_to_date and not parsed["fam_deductible_oon_met"]:
                        parsed["fam_deductible_oon_met"] = amount
                    elif is_calendar_year:
                        parsed["fam_deductible_oon_total"] = amount
                    elif not parsed["fam_deductible_oon_total"]:
                        parsed["fam_deductible_oon_total"] = amount

            # net="W" mirror: Aetna POS II and similar use "W" for deductibles that
            # apply to both networks. INN already populated above; also mirror to OON
            # columns (ClickUp 86e12qtd8). Skipped entirely if the response contains
            # explicit net="N" code-C entries — those represent a plan with
            # differentiated OON deductible, and we let them win.
            if is_network_agnostic and not is_pharmacy and not has_explicit_oon_deductible:
                if is_individual:
                    if is_remaining and not parsed["ind_deductible_oon_remaining"]:
                        parsed["ind_deductible_oon_remaining"] = amount
                    elif is_year_to_date and not parsed["ind_deductible_oon_met"]:
                        parsed["ind_deductible_oon_met"] = amount
                    elif is_calendar_year and not parsed["ind_deductible_oon_total"]:
                        parsed["ind_deductible_oon_total"] = amount
                    elif amount and not parsed["ind_deductible_oon_total"]:
                        parsed["ind_deductible_oon_total"] = amount
                elif is_family:
                    if is_remaining and not parsed["fam_deductible_oon_remaining"]:
                        parsed["fam_deductible_oon_remaining"] = amount
                    elif is_year_to_date and not parsed["fam_deductible_oon_met"]:
                        parsed["fam_deductible_oon_met"] = amount
                    elif is_calendar_year and not parsed["fam_deductible_oon_total"]:
                        parsed["fam_deductible_oon_total"] = amount
                    elif amount and not parsed["fam_deductible_oon_total"]:
                        parsed["fam_deductible_oon_total"] = amount

        elif code == "G":  # Out of Pocket (Stop Loss)
            if is_lifetime and amount:
                if is_remaining:
                    parsed["lifetime_remaining"] = amount
                else:
                    parsed["lifetime_max"] = amount
            elif is_in_network:
                if is_individual:
                    if is_remaining:
                        parsed["ind_oop_remaining"] = amount
                    elif is_year_to_date and not parsed["ind_oop_met"]:
                        parsed["ind_oop_met"] = amount
                    elif is_calendar_year:
                        parsed["ind_oop_max"] = amount
                    elif not parsed["ind_oop_max"]:
                        parsed["ind_oop_max"] = amount
                elif is_family:
                    if is_remaining:
                        parsed["fam_oop_remaining"] = amount
                    elif is_year_to_date and not parsed["fam_oop_met"]:
                        parsed["fam_oop_met"] = amount
                    elif is_calendar_year:
                        parsed["fam_oop_max"] = amount
                    elif not parsed["fam_oop_max"]:
                        parsed["fam_oop_max"] = amount
            elif is_out_of_network:
                if is_individual:
                    if is_remaining:
                        parsed["ind_oop_oon_remaining"] = amount
                    elif is_year_to_date and not parsed["ind_oop_oon_met"]:
                        parsed["ind_oop_oon_met"] = amount
                    elif is_calendar_year:
                        parsed["ind_oop_oon_max"] = amount
                    elif not parsed["ind_oop_oon_max"]:
                        parsed["ind_oop_oon_max"] = amount
                elif is_family:
                    if is_remaining:
                        parsed["fam_oop_oon_remaining"] = amount
                    elif is_year_to_date and not parsed["fam_oop_oon_met"]:
                        parsed["fam_oop_oon_met"] = amount
                    elif is_calendar_year:
                        parsed["fam_oop_oon_max"] = amount
                    elif not parsed["fam_oop_oon_max"]:
                        parsed["fam_oop_oon_max"] = amount

            # net="W" mirror for OOP max — same rationale as deductible above.
            # Skipped for lifetime max (handled at the top of this branch with no
            # network scoping) and when the response has explicit net="N" entries.
            if is_network_agnostic and not is_lifetime and not has_explicit_oon_oop:
                if is_individual:
                    if is_remaining and not parsed["ind_oop_oon_remaining"]:
                        parsed["ind_oop_oon_remaining"] = amount
                    elif is_year_to_date and not parsed["ind_oop_oon_met"]:
                        parsed["ind_oop_oon_met"] = amount
                    elif is_calendar_year and not parsed["ind_oop_oon_max"]:
                        parsed["ind_oop_oon_max"] = amount
                    elif amount and not parsed["ind_oop_oon_max"]:
                        parsed["ind_oop_oon_max"] = amount
                elif is_family:
                    if is_remaining and not parsed["fam_oop_oon_remaining"]:
                        parsed["fam_oop_oon_remaining"] = amount
                    elif is_year_to_date and not parsed["fam_oop_oon_met"]:
                        parsed["fam_oop_oon_met"] = amount
                    elif is_calendar_year and not parsed["fam_oop_oon_max"]:
                        parsed["fam_oop_oon_max"] = amount
                    elif amount and not parsed["fam_oop_oon_max"]:
                        parsed["fam_oop_oon_max"] = amount

        elif code == "B":  # Co-Payment
            if amount:
                if is_in_network:
                    if is_residential:
                        if not parsed["residential_copay"]:
                            parsed["residential_copay"] = amount
                    elif is_php:
                        if not parsed["php_copay"]:
                            parsed["php_copay"] = amount
                    elif is_mh:
                        if not parsed["mh_copay"]:
                            parsed["mh_copay"] = amount
                    elif is_sa:
                        if not parsed["sa_copay"]:
                            parsed["sa_copay"] = amount
                    elif is_hospital_inpatient:
                        if not parsed["hospital_inpatient_copay"]:
                            parsed["hospital_inpatient_copay"] = amount
                    elif is_hospital_outpatient:
                        if not parsed["hospital_outpatient_copay"]:
                            parsed["hospital_outpatient_copay"] = amount
                    elif is_urgent_care:
                        if not parsed["urgent_care_copay"]:
                            parsed["urgent_care_copay"] = amount
                    elif is_emergency:
                        if not parsed["er_copay"]:
                            parsed["er_copay"] = amount
                    elif is_pharmacy:
                        # Try to determine generic/brand/specialty from name
                        name_lower = name.lower() if name else ""
                        if "generic" in name_lower:
                            if not parsed["rx_generic_copay"]:
                                parsed["rx_generic_copay"] = amount
                        elif "brand" in name_lower or "formulary" in name_lower:
                            if not parsed["rx_brand_copay"]:
                                parsed["rx_brand_copay"] = amount
                        elif "specialty" in name_lower or "non-formulary" in name_lower:
                            if not parsed["rx_specialty_copay"]:
                                parsed["rx_specialty_copay"] = amount
                        elif "mail" in name_lower:
                            if not parsed["rx_mail_order_copay"]:
                                parsed["rx_mail_order_copay"] = amount
                    elif is_general and not parsed["copay_amount"]:
                        parsed["copay_amount"] = amount
                elif is_out_of_network:
                    if is_mh:
                        if not parsed["mh_copay_oon"]:
                            parsed["mh_copay_oon"] = amount
                    elif is_sa:
                        if not parsed["sa_copay_oon"]:
                            parsed["sa_copay_oon"] = amount
                    elif is_general and not parsed["copay_oon_amount"]:
                        parsed["copay_oon_amount"] = amount

        elif code == "A":  # Co-Insurance
            if percent:
                if is_in_network:
                    if is_residential:
                        if not parsed["residential_coinsurance"]:
                            parsed["residential_coinsurance"] = percent
                    elif is_php:
                        pass  # No DB column for PHP coinsurance currently
                    elif is_mh:
                        if not parsed["mh_coinsurance_percent"]:
                            parsed["mh_coinsurance_percent"] = percent
                    elif is_sa:
                        if not parsed["sa_coinsurance_percent"]:
                            parsed["sa_coinsurance_percent"] = percent
                    elif is_hospital_inpatient:
                        if not parsed["hospital_inpatient_coinsurance"]:
                            parsed["hospital_inpatient_coinsurance"] = percent
                    elif is_hospital_outpatient:
                        if not parsed["hospital_outpatient_coinsurance"]:
                            parsed["hospital_outpatient_coinsurance"] = percent
                    elif is_general and not parsed["coinsurance_percent"]:
                        parsed["coinsurance_percent"] = percent
                elif is_out_of_network:
                    if is_mh:
                        if not parsed["mh_coinsurance_oon_percent"]:
                            parsed["mh_coinsurance_oon_percent"] = percent
                    elif is_sa:
                        if not parsed["sa_coinsurance_oon_percent"]:
                            parsed["sa_coinsurance_oon_percent"] = percent
                    elif is_general and not parsed["coinsurance_oon_percent"]:
                        parsed["coinsurance_oon_percent"] = percent

        elif code == "F":  # Limitations (days/visits or dollar amounts)
            qualifier = benefit.get("quantityQualifier", "")
            if amount and is_general:
                # Dollar-based annual benefit max
                if is_remaining and not parsed["annual_benefit_remaining"]:
                    parsed["annual_benefit_remaining"] = amount
                elif (is_calendar_year or not is_remaining) and not parsed["annual_benefit_max"]:
                    parsed["annual_benefit_max"] = amount
            if quantity:
                if is_residential:
                    if qualifier in ["DY", "DA"]:
                        if is_remaining:
                            parsed["residential_days_remaining"] = quantity
                        elif is_year_to_date and not parsed["residential_days_used"]:
                            parsed["residential_days_used"] = quantity
                        elif not parsed["residential_days_allowed"]:
                            parsed["residential_days_allowed"] = quantity
                elif is_php:
                    if qualifier in ["DY", "DA", "VS"]:
                        if is_remaining and not parsed["php_days_remaining"]:
                            parsed["php_days_remaining"] = quantity
                        elif not is_remaining and not is_year_to_date and not parsed["php_days_allowed"]:
                            parsed["php_days_allowed"] = quantity
                elif is_in_network:
                    if is_mh:
                        if qualifier in ["DY", "DA"]:  # Days
                            if is_remaining:
                                parsed["mh_inpatient_days_remaining"] = quantity
                            elif is_year_to_date and not parsed["mh_inpatient_days_used"]:
                                parsed["mh_inpatient_days_used"] = quantity
                            else:
                                parsed["mh_inpatient_days_allowed"] = quantity
                        elif qualifier == "VS":  # Visits
                            if is_remaining:
                                parsed["mh_outpatient_visits_remaining"] = quantity
                            elif is_year_to_date and not parsed["mh_outpatient_visits_used"]:
                                parsed["mh_outpatient_visits_used"] = quantity
                            else:
                                parsed["mh_outpatient_visits_allowed"] = quantity
                    elif is_sa:
                        if qualifier in ["DY", "DA"]:
                            if is_remaining:
                                parsed["sa_inpatient_days_remaining"] = quantity
                            elif is_year_to_date and not parsed["sa_inpatient_days_used"]:
                                parsed["sa_inpatient_days_used"] = quantity
                            else:
                                parsed["sa_inpatient_days_allowed"] = quantity
                elif is_out_of_network:
                    if is_mh:
                        if qualifier in ["DY", "DA"]:
                            if is_remaining:
                                parsed["mh_inpatient_days_oon_remaining"] = quantity
                            else:
                                parsed["mh_inpatient_days_oon_allowed"] = quantity
                        elif qualifier == "VS":
                            if is_remaining:
                                parsed["mh_outpatient_visits_oon_remaining"] = quantity
                            else:
                                parsed["mh_outpatient_visits_oon_allowed"] = quantity
                    elif is_sa:
                        if qualifier in ["DY", "DA"]:
                            if is_remaining:
                                parsed["sa_inpatient_days_oon_remaining"] = quantity
                            else:
                                parsed["sa_inpatient_days_oon_allowed"] = quantity

            # net="W" mirror for MH/SA day/visit limits — same rationale as the
            # deductible and OOP blocks above. Only applies when quantity is set
            # (this is the days/visits path, not the dollar-based annual max path
            # which is already non-network-scoped).
            if is_network_agnostic and quantity and not has_explicit_oon_limits:
                if is_mh:
                    if qualifier in ["DY", "DA"]:
                        if is_remaining and not parsed["mh_inpatient_days_oon_remaining"]:
                            parsed["mh_inpatient_days_oon_remaining"] = quantity
                        elif not parsed["mh_inpatient_days_oon_allowed"]:
                            parsed["mh_inpatient_days_oon_allowed"] = quantity
                    elif qualifier == "VS":
                        if is_remaining and not parsed["mh_outpatient_visits_oon_remaining"]:
                            parsed["mh_outpatient_visits_oon_remaining"] = quantity
                        elif not parsed["mh_outpatient_visits_oon_allowed"]:
                            parsed["mh_outpatient_visits_oon_allowed"] = quantity
                elif is_sa:
                    if qualifier in ["DY", "DA"]:
                        if is_remaining and not parsed["sa_inpatient_days_oon_remaining"]:
                            parsed["sa_inpatient_days_oon_remaining"] = quantity
                        elif not parsed["sa_inpatient_days_oon_allowed"]:
                            parsed["sa_inpatient_days_oon_allowed"] = quantity

        elif code == "L":  # Primary Care Provider — referral required
            parsed["referral_required"] = True

        elif code == "R":  # Other or Additional Payor — Coordination of Benefits
            parsed["cob_indicator"] = "Y"
            if not parsed["other_insurance_info"] and related_entities:
                e = related_entities[0]
                parsed["other_insurance_info"] = {
                    "name": e.get("entityName"),
                    "member_id": e.get("entityIdentificationValue"),
                }

        # Collect additional info as payer notes
        additional = benefit.get("additionalInformation", [])
        if additional:
            for info in additional:
                if isinstance(info, str) and info.strip():
                    payer_notes.append(info.strip())
                elif isinstance(info, dict):
                    desc = info.get("description", "")
                    if desc:
                        payer_notes.append(desc)

    def _extract_additional_info(self, additional_info: Optional[List]) -> Optional[List[str]]:
        """Convert additionalInformation array to list of strings."""
        if not additional_info:
            return None

        result = []
        for item in additional_info:
            if isinstance(item, str):
                result.append(item)
            elif isinstance(item, dict) and item.get("description"):
                result.append(item["description"])

        return result if result else None

    def extract_benefits(self, response: Dict[str, Any]) -> List[Dict[str, Any]]:
        """
        Extract normalized benefit entries from response.

        Returns list of benefit dicts for ben_benefits table.
        """
        benefits = []
        raw_benefits = response.get("benefitsInformation", [])

        # HMO/EPO non-affiliated remap (matches parse_response logic). When the
        # plan has no real OON tier (HM/HN/EP) AND the payer flagged the
        # transaction "non-affiliated provider", treat net="N" as in-network at
        # the per-benefit row level too, so the UI tabs split correctly.
        HMO_LIKE_INSURANCE_CODES = {"HM", "HN", "EP"}
        NON_AFFILIATED_PHRASES = (
            "NON-AFFILIATED PROVIDER", "NON AFFILIATED PROVIDER",
            "OUT-OF-AREA PROVIDER", "OUT OF AREA PROVIDER",
            "NOT CONTRACTED",
            "NON-PARTICIPATING PROVIDER", "NON PARTICIPATING PROVIDER",
        )
        _plan_is_hmo_like = any(
            b.get("insuranceTypeCode") in HMO_LIKE_INSURANCE_CODES
            for b in raw_benefits
        )
        _non_affiliated = False
        if _plan_is_hmo_like:
            for b in raw_benefits:
                for ai in (b.get("additionalInformation") or []):
                    if any(p in (ai.get("description") or "").upper()
                           for p in NON_AFFILIATED_PHRASES):
                        _non_affiliated = True
                        break
                if _non_affiliated:
                    break
        _remap_n_to_inn = _plan_is_hmo_like and _non_affiliated

        for benefit in raw_benefits:
            # Extract first related entity info if available
            related_entities = benefit.get("benefitsRelatedEntities", [])
            entity_info = related_entities[0] if related_entities else {}
            entity_phone = None
            entity_fax = None
            entity_url = None
            entity_contact_name = None
            entity_address = None
            entity_npi = None
            entity_taxonomy = None

            if entity_info:
                # Extract contact info
                contact_info_raw = entity_info.get("contactInformation", {})
                contacts = []
                if isinstance(contact_info_raw, list):
                    contacts = contact_info_raw
                elif isinstance(contact_info_raw, dict):
                    contacts = contact_info_raw.get("contacts", [])
                    entity_contact_name = contact_info_raw.get("name")

                for c in contacts:
                    if isinstance(c, dict):
                        if c.get("communicationMode") == "Telephone":
                            entity_phone = c.get("communicationNumber")
                        elif c.get("communicationMode") == "Facsimile":
                            entity_fax = c.get("communicationNumber")
                        elif c.get("communicationMode") == "URL":
                            entity_url = c.get("communicationNumber")

                # Extract address
                entity_address = entity_info.get("address")

                # Extract NPI (when entityIdentification is "XX")
                if entity_info.get("entityIdentification") == "XX":
                    entity_npi = entity_info.get("entityIdentificationValue")

                # Extract taxonomy from providerInformation
                provider_info = entity_info.get("providerInformation", {})
                if provider_info:
                    entity_taxonomy = provider_info.get("referenceIdentification")

            # Extract place of service from eligibilityAdditionalInformation
            eligibility_add_info = benefit.get("eligibilityAdditionalInformation", {})
            place_of_service = eligibility_add_info.get("industry") if eligibility_add_info else None
            place_of_service_code = eligibility_add_info.get("industryCode") if eligibility_add_info else None

            entry = {
                "id": str(uuid.uuid4()),
                "code": benefit.get("code"),
                "name": benefit.get("name"),
                "service_type_codes": benefit.get("serviceTypeCodes"),
                "service_types": benefit.get("serviceTypes"),
                "coverage_level_code": benefit.get("coverageLevelCode"),
                "coverage_level": self.COVERAGE_LEVELS.get(
                    benefit.get("coverageLevelCode", ""),
                    benefit.get("coverageLevel")
                ),
                "in_plan_network_indicator": benefit.get("inPlanNetworkIndicatorCode"),
                "is_in_network": (
                    benefit.get("inPlanNetworkIndicatorCode") in ["Y", "W", None, ""]
                    or (_remap_n_to_inn and benefit.get("inPlanNetworkIndicatorCode") == "N")
                ),
                "benefit_amount": None,
                "benefit_percent": None,
                "benefit_quantity": None,
                "benefit_quantity_qualifier": benefit.get("quantityQualifierCode"),
                "benefit_quantity_qualifier_name": self.QUANTITY_QUALIFIERS.get(
                    benefit.get("quantityQualifierCode", ""),
                    benefit.get("quantityQualifier")
                ),
                "time_qualifier_code": benefit.get("timeQualifierCode"),
                "time_qualifier": self.TIME_QUALIFIERS.get(
                    benefit.get("timeQualifierCode", ""),
                    benefit.get("timeQualifier")
                ),
                "auth_or_cert_indicator": benefit.get("authOrCertIndicator"),
                "additional_info": self._extract_additional_info(benefit.get("additionalInformation")),
                "related_entities": benefit.get("benefitsRelatedEntities"),
                "raw_benefit": benefit,

                # Additional fields
                "plan_coverage": benefit.get("planCoverage"),
                "insurance_type_code": benefit.get("insuranceTypeCode"),
                "insurance_type": benefit.get("insuranceType"),
                "description": benefit.get("description"),
                "message_text": benefit.get("message"),
                "benefits_date_info": benefit.get("benefitsDateInformation"),

                # Place of service (from eligibilityAdditionalInformation)
                "place_of_service": place_of_service,
                "place_of_service_code": place_of_service_code,

                # Entity info (from first related entity)
                "entity_identifier": entity_info.get("entityIdentifier") if entity_info else None,
                "entity_name": entity_info.get("entityName") if entity_info else None,
                "entity_member_id": entity_info.get("entityIdentificationValue") if entity_info else None,
                "entity_phone": entity_phone,
                "entity_fax": entity_fax,
                "entity_url": entity_url,
                "entity_contact_name": entity_contact_name,
                "entity_address": entity_address,
                "entity_npi": entity_npi,
                "entity_taxonomy": entity_taxonomy,
            }

            # Parse numeric values
            if benefit.get("benefitAmount"):
                try:
                    entry["benefit_amount"] = float(benefit["benefitAmount"])
                except:
                    pass

            if benefit.get("benefitPercent"):
                try:
                    val = float(benefit["benefitPercent"])
                    entry["benefit_percent"] = val * 100 if val <= 1 else val
                except:
                    pass

            if benefit.get("benefitQuantity"):
                try:
                    entry["benefit_quantity"] = int(benefit["benefitQuantity"])
                except:
                    pass

            benefits.append(entry)

        return benefits

    def build_summary_json(self, parsed: Dict[str, Any]) -> Dict[str, Any]:
        """
        Build a UI-friendly summary JSON from parsed data.

        This is stored in summary_json for quick frontend rendering.
        """
        summary = {
            "status": {
                "is_active": parsed.get("is_active"),
                "status_text": parsed.get("coverage_status", "Unknown"),
                "plan_name": parsed.get("plan_name"),
                "plan_type": parsed.get("plan_type"),
            },
            "dates": {
                "plan_begin": str(parsed["plan_begin_date"]) if parsed.get("plan_begin_date") else None,
                "plan_end": str(parsed["plan_end_date"]) if parsed.get("plan_end_date") else None,
            },
            "financial": {
                "individual": {
                    "deductible": {
                        "total": parsed.get("ind_deductible_total"),
                        "remaining": parsed.get("ind_deductible_remaining"),
                    },
                    "out_of_pocket": {
                        "max": parsed.get("ind_oop_max"),
                        "remaining": parsed.get("ind_oop_remaining"),
                    },
                },
                "family": {
                    "deductible": {
                        "total": parsed.get("fam_deductible_total"),
                        "remaining": parsed.get("fam_deductible_remaining"),
                    },
                    "out_of_pocket": {
                        "max": parsed.get("fam_oop_max"),
                        "remaining": parsed.get("fam_oop_remaining"),
                    },
                },
                "copay": parsed.get("copay_amount"),
                "coinsurance_percent": parsed.get("coinsurance_percent"),
            },
            "mental_health": {
                "copay": parsed.get("mh_copay"),
                "coinsurance_percent": parsed.get("mh_coinsurance_percent"),
                "inpatient_days": {
                    "allowed": parsed.get("mh_inpatient_days_allowed"),
                    "used": parsed.get("mh_inpatient_days_used"),
                    "remaining": parsed.get("mh_inpatient_days_remaining"),
                },
                "outpatient_visits": {
                    "allowed": parsed.get("mh_outpatient_visits_allowed"),
                    "used": parsed.get("mh_outpatient_visits_used"),
                    "remaining": parsed.get("mh_outpatient_visits_remaining"),
                },
            },
            "substance_abuse": {
                "copay": parsed.get("sa_copay"),
                "coinsurance_percent": parsed.get("sa_coinsurance_percent"),
                "inpatient_days": {
                    "allowed": parsed.get("sa_inpatient_days_allowed"),
                    "used": parsed.get("sa_inpatient_days_used"),
                    "remaining": parsed.get("sa_inpatient_days_remaining"),
                },
                "detox_days": {
                    "allowed": parsed.get("sa_detox_days_allowed"),
                    "used": parsed.get("sa_detox_days_used"),
                    "remaining": parsed.get("sa_detox_days_remaining"),
                },
            },
            "authorization": {
                "prior_auth_required": parsed.get("prior_auth_required"),
                "prior_auth_phone": parsed.get("prior_auth_phone"),
                "referral_required": parsed.get("referral_required"),
            },
        }

        return summary


    # =========================================================================
    # BATCH ELIGIBILITY METHODS
    # =========================================================================

    async def submit_batch_eligibility(
        self,
        checks: List[Dict[str, Any]],
        batch_name: Optional[str] = None,
        max_retry_hours: int = 8,
    ) -> Dict[str, Any]:
        """
        Submit a batch of eligibility checks for async processing.

        Args:
            checks: List of eligibility check requests (up to 10,000)
            batch_name: Optional name for the batch (for organization in portal)
            max_retry_hours: Hours to retry failed payer connections (8-24, default 8)

        Returns:
            Dict with batchId and submittedAt

        Raises:
            Exception on API errors
        """
        if not self.api_key:
            raise Exception("STEDI_API_KEY not configured")

        if len(checks) > 10000:
            raise Exception("Batch size exceeds maximum of 10,000 checks")

        if len(checks) == 0:
            raise Exception("Batch must contain at least one check")

        # Validate retry hours
        max_retry_hours = max(8, min(24, max_retry_hours))

        payload = {
            "eligibilityChecks": checks,
            "maxRetryHours": max_retry_hours,
        }

        if batch_name:
            payload["batchName"] = batch_name

        logger.info(f"Submitting batch eligibility: {len(checks)} checks")

        async with httpx.AsyncClient(timeout=60.0) as client:
            response = await client.post(
                self.BATCH_URL,
                headers=self._get_headers(),
                json=payload,
            )

            response_data = response.json()

            if response.status_code != 200:
                error_msg = response_data.get("message", "Unknown error")
                logger.error(f"Batch submission error: {error_msg}")
                raise Exception(f"Batch submission failed: {error_msg}")

            logger.info(f"Batch submitted: {response_data.get('batchId')}")
            return response_data

    async def get_batch_status(self, batch_id: str) -> Dict[str, Any]:
        """
        Get the status and results of a batch eligibility check.

        Args:
            batch_id: The batch ID returned from submit_batch_eligibility

        Returns:
            Dict with batch status and results

        Raises:
            Exception on API errors
        """
        if not self.api_key:
            raise Exception("STEDI_API_KEY not configured")

        url = self.BATCH_STATUS_URL.format(batch_id=batch_id)

        async with httpx.AsyncClient(timeout=30.0) as client:
            response = await client.get(
                url,
                headers=self._get_headers(),
            )

            response_data = response.json()

            if response.status_code != 200:
                error_msg = response_data.get("message", "Unknown error")
                logger.error(f"Batch status error: {error_msg}")
                raise Exception(f"Failed to get batch status: {error_msg}")

            return response_data

    async def poll_batch_until_complete(
        self,
        batch_id: str,
        poll_interval: float = 30.0,
        max_wait_minutes: int = 60,
    ) -> Dict[str, Any]:
        """
        Poll a batch until it's complete or times out.

        Args:
            batch_id: The batch ID to poll
            poll_interval: Seconds between polls (default 30)
            max_wait_minutes: Maximum minutes to wait (default 60)

        Returns:
            Final batch status with results

        Raises:
            Exception on timeout or API errors
        """
        import time
        start_time = time.time()
        max_wait_seconds = max_wait_minutes * 60

        while True:
            elapsed = time.time() - start_time
            if elapsed > max_wait_seconds:
                raise Exception(f"Batch polling timed out after {max_wait_minutes} minutes")

            status = await self.get_batch_status(batch_id)

            batch_status = status.get("status", "").lower()
            if batch_status in ["completed", "complete", "done"]:
                logger.info(f"Batch {batch_id} completed")
                return status
            elif batch_status in ["failed", "error"]:
                raise Exception(f"Batch {batch_id} failed: {status.get('error', 'Unknown error')}")

            logger.info(f"Batch {batch_id} status: {batch_status}, waiting {poll_interval}s...")
            await asyncio.sleep(poll_interval)

    def build_batch_check(
        self,
        payer_id: str,
        member_id: str,
        first_name: str,
        last_name: str,
        date_of_birth: date,
        gender: Optional[str] = None,
        service_type_codes: Optional[List[str]] = None,
        date_of_service: Optional[date] = None,
        subscriber_first_name: Optional[str] = None,
        subscriber_last_name: Optional[str] = None,
        subscriber_dob: Optional[date] = None,
        subscriber_relationship: str = "self",
        provider_name: Optional[str] = None,
        provider_npi: Optional[str] = None,
        provider_taxonomy: Optional[str] = None,
        diagnosis_codes: Optional[List[str]] = None,
        procedure_codes: Optional[List[str]] = None,
        trace_number: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        Build a single check for batch submission.
        Uses the same format as build_eligibility_request.
        """
        return self.build_eligibility_request(
            payer_id=payer_id,
            member_id=member_id,
            first_name=first_name,
            last_name=last_name,
            date_of_birth=date_of_birth,
            gender=gender,
            service_type_codes=service_type_codes,
            date_of_service=date_of_service,
            subscriber_first_name=subscriber_first_name,
            subscriber_last_name=subscriber_last_name,
            subscriber_dob=subscriber_dob,
            subscriber_relationship=subscriber_relationship,
            provider_name=provider_name,
            provider_npi=provider_npi,
            provider_taxonomy=provider_taxonomy,
            diagnosis_codes=diagnosis_codes,
            procedure_codes=procedure_codes,
            trace_number=trace_number,
        )

    # =========================================================================
    # INSURANCE DISCOVERY METHODS
    # =========================================================================

    async def discover_insurance(
        self,
        first_name: str,
        last_name: str,
        date_of_birth: date,
        gender: Optional[str] = None,
        ssn_last_four: Optional[str] = None,
        address: Optional[Dict[str, str]] = None,
        provider_name: Optional[str] = None,
        provider_npi: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        Discover a patient's insurance coverage without knowing their member ID.

        This is useful when a patient doesn't have their insurance card or
        you need to verify coverage exists before getting the member ID.

        Args:
            first_name: Patient first name
            last_name: Patient last name
            date_of_birth: Patient DOB
            gender: M, F, or U
            ssn_last_four: Last 4 digits of SSN (helps with matching)
            address: Patient address dict with line1, city, state, zip
            provider_name: Facility name
            provider_npi: Facility NPI

        Returns:
            Dict with discovered coverage information

        Raises:
            Exception on API errors
        """
        if not self.api_key:
            raise Exception("STEDI_API_KEY not configured")

        # Use defaults if not provided
        facility_name = provider_name or self.default_provider_name
        facility_npi = provider_npi or self.default_provider_npi

        # Build request — discovery API does not use X12 controlNumber
        request = {
            "provider": {
                "organizationName": facility_name,
                "npi": facility_npi,
            },
            "subscriber": {
                "firstName": first_name.upper(),
                "lastName": last_name.upper(),
                "dateOfBirth": self._format_date(date_of_birth),
            },
        }

        if gender:
            request["subscriber"]["gender"] = gender.upper()

        if ssn_last_four:
            request["subscriber"]["ssn"] = ssn_last_four

        if address:
            request["subscriber"]["address"] = {
                "address1": address.get("line1", ""),
                "city": address.get("city", ""),
                "state": address.get("state", ""),
                "postalCode": address.get("zip", ""),
            }

        from app.core.pii_masking import mask_name, mask_dob
        logger.info(f"Insurance discovery: {mask_name(first_name)} {mask_name(last_name)}, DOB: {mask_dob(date_of_birth)}")

        async with httpx.AsyncClient(timeout=httpx.Timeout(connect=10, read=60, write=10, pool=10)) as client:
            response = await client.post(
                self.INSURANCE_DISCOVERY_URL,
                headers=self._get_headers(),
                json=request,
            )

            response_data = response.json()

            if response.status_code not in (200, 202):
                errors = response_data.get("errors") or []
                error_msg = response_data.get("message") or (errors[0].get("description") if errors else None) or "Unknown error"
                logger.error(f"Insurance discovery error ({response.status_code}): {error_msg}")
                raise Exception(f"Insurance discovery failed: {error_msg}")

            # 200 can still contain X12 rejection errors (e.g. NPI enrollment)
            errors = response_data.get("errors") or []
            if errors and not response_data.get("items") and not response_data.get("coverages"):
                error_msg = errors[0].get("possibleResolutions") or errors[0].get("description") or "Unknown error"
                logger.error(f"Insurance discovery rejected: {error_msg}")
                raise Exception(f"Insurance discovery rejected: {error_msg}")

            # Handle async PENDING response — poll until complete (max 90s)
            if response_data.get("status") == "PENDING":
                discovery_id = response_data.get("discoveryId")
                if not discovery_id:
                    raise Exception("Insurance discovery returned PENDING without discoveryId")
                logger.info(f"Insurance discovery pending, polling discoveryId={discovery_id}")
                import asyncio
                poll_url = f"{self.INSURANCE_DISCOVERY_URL}/{discovery_id}"
                for _ in range(3):  # 3 x 10s = 30s max
                    await asyncio.sleep(10)
                    poll_resp = await client.get(poll_url, headers=self._get_headers())
                    response_data = poll_resp.json()
                    if response_data.get("status") != "PENDING":
                        break
                else:
                    raise Exception("Insurance discovery timed out")

            logger.info(f"Insurance discovery complete: found {len(response_data.get('coverages', []))} coverages")
            return response_data

    def parse_discovery_response(self, response: Dict[str, Any]) -> List[Dict[str, Any]]:
        """
        Parse insurance discovery response into a list of coverage options.

        Args:
            response: Raw Stedi insurance discovery response

        Returns:
            List of coverage dicts with payer, member_id, plan info
        """
        coverages = []

        # New API returns "items"; old API returned "coverages" — handle both
        raw_items = response.get("items") or response.get("coverages") or []
        for coverage in raw_items:
            parsed = {
                "payer_id": coverage.get("payerId") or coverage.get("payer_id"),
                "payer_name": coverage.get("payerName") or coverage.get("payer_name"),
                "member_id": coverage.get("memberId") or coverage.get("member_id"),
                "group_number": coverage.get("groupNumber") or coverage.get("group_number"),
                "plan_name": coverage.get("planName") or coverage.get("plan_name"),
                "plan_type": coverage.get("planType") or coverage.get("plan_type"),
                "coverage_type": coverage.get("coverageType") or coverage.get("coverage_type"),
                "is_active": coverage.get("active", coverage.get("status") == "active"),
                "effective_date": coverage.get("coverageStartDate") or coverage.get("effectiveDate"),
                "termination_date": coverage.get("coverageEndDate") or coverage.get("terminationDate"),
                "subscriber_relationship": coverage.get("memberRelationship") or coverage.get("subscriberRelationship"),
                "raw_coverage": coverage,
            }
            coverages.append(parsed)

        return coverages

    # =========================================================================
    # UTILITY METHODS
    # =========================================================================

    def get_common_diagnosis_codes(self) -> Dict[str, str]:
        """Get common ICD-10 diagnosis codes for behavioral health."""
        return self.COMMON_DIAGNOSIS_CODES.copy()

    def get_common_procedure_codes(self) -> Dict[str, str]:
        """Get common CPT/HCPCS procedure codes for behavioral health."""
        return self.COMMON_PROCEDURE_CODES.copy()

    def get_service_type_codes(self) -> Dict[str, str]:
        """Get all supported service type codes."""
        return self.SERVICE_TYPE_CODES.copy()


# Singleton instance
stedi_service = StediService()
