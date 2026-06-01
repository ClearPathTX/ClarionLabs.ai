"""
B.E.N. Eligibility API - Core eligibility checking endpoints

Contains endpoints for:
- POST /eligibility/check - Perform eligibility check
- GET /eligibility/checks - List eligibility checks
- GET /eligibility/checks/{check_id} - Get specific check
- GET /eligibility/checks/{check_id}/history - Get check history
- Batch eligibility endpoints
- Insurance discovery endpoints
- Code reference endpoints
- Caching/refresh endpoints
"""
import re
import uuid
from datetime import datetime, date, timedelta
from typing import Any, Dict, List, Literal, Optional

from fastapi import APIRouter, HTTPException, Depends, Query, Request
from loguru import logger
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.core.security import require_rep_admin
from app.core.capability_gate import require_capability
from app.services.audit_service import log_audit, get_client_ip, ACTION_CREATE, ACTION_VIEW, ACTION_DELETE
from app.models.sqlalchemy_models import (
    BenPatient,
    BenInsurancePolicy,
    BenEligibilityCheck,
    BenBenefit,
    BenCheckHistory,
    User,
    CRMEnhancement,
)
from app.models.ben_schemas import (
    EligibilityCheckRequest,
    EligibilityCheckResponse,
    EligibilityCheckListItem,
    EligibilityCheckListResponse,
    CheckHistoryItem,
    BatchEligibilityRequest,
    BatchEligibilityResponse,
    BatchStatusResponse,
    InsuranceDiscoveryRequest,
    InsuranceDiscoveryResponse,
    DiscoveredCoverage,
    CodeReferenceResponse,
    DiagnosisCodeInfo,
    ProcedureCodeInfo,
    ServiceTypeCodeInfo,
    SmartVerifyRequest,
    SmartVerifyResponse,
    BenefitDetail,
)
from app.services.stedi_service import stedi_service, aaa_user_message
from app.services.smart_payer_service import get_smart_payer_service
from app.services.insurance_normalizer import normalize_insurance
from app.routes.ben.helpers import build_check_response
from app.core.tenant import TenantContext, get_tenant_context, org_query, apply_org_filter
from app.core.pii_encryption import compute_pii_hash
from app.core.pii_masking import mask_name, mask_member_id

router = APIRouter(tags=["B.E.N. - Eligibility"])


# Behavioral-health service type codes — when any of these is in the request and
# the payer returns Inactive, we retry with STC 30 only to distinguish a genuine
# inactive policy from a BH carve-out (active general coverage, BH outsourced).
_BH_STCS = frozenset({"MH", "A4", "A6", "AJ", "AI", "AK", "BH", "BJ", "A8", "82", "83", "BB"})

# FEP (Federal Employee Program) enrollment code pattern — always "R" + 8 digits
# per OPM standard. FEP enrollment codes are family-wide; all members share the
# same code. When queried without a dependent block, carriers return the primary
# policyholder, so dependents on the plan appear to return someone else's data.
_FEP_MEMBER_ID_RE = re.compile(r"^R\d{8}$", re.IGNORECASE)


def _normalize_name_for_match(s: Optional[str]) -> str:
    """Normalize a name for comparison: uppercase, strip non-alpha, strip common suffixes."""
    if not s:
        return ""
    cleaned = re.sub(r"[^A-Za-z ]", "", s).upper().strip()
    # Drop trailing suffixes that shouldn't affect identity match
    for suffix in (" JR", " SR", " II", " III", " IV"):
        if cleaned.endswith(suffix):
            cleaned = cleaned[: -len(suffix)].strip()
    return cleaned


# AAA codes that indicate the *direct* payer route is unviable for this provider
# (NPI not credentialed/enrolled with this regional Blues plan, payer doesn't
# accept this transaction) — but the BCBS-TX BlueCard hub (QDTRP) can answer on
# the home plan's behalf. The payer's support team flagged that certain BCBS
# plans require the provider NPI to be credentialed before returning benefits;
# the hub is our universal credentialing workaround. 52 = provider not enrolled
# on the date of service, same enrollment-gap shape as 50/51. Used by
# _maybe_bluecard_hub_retry below.
_AAA_CODES_RETRY_VIA_HUB = frozenset({"43", "50", "51", "52"})

# Phase c (2026-05-29): member/subscriber-not-found AAA codes. When a route we
# chose OURSELVES from the BCBS alpha prefix (route_was_prefix_resolved) returns
# one of these, it's a strong signal the prefix mapping pointed at the wrong home
# plan — the member genuinely isn't with that plan. Retry via the QDTRP BlueCard
# hub (which routes correctly through BlueExchange regardless of home plan); on
# success the downstream learning corrects/demotes the bad mapping. NOT triggered
# for user-picked payers (there a not-found is a data-entry issue, not a misroute).
# See docs/session-notes/2026-05-29-ben-bcbs-routing-strategy.md.
_AAA_MEMBER_NOT_FOUND_CODES = frozenset({"67", "72", "75", "79"})


def _is_routing_dead_end(parsed: dict, response_payload: Optional[dict]) -> bool:
    """True when a 271 carried NO coverage determination at all — no AAA error, no
    active/inactive flag, no plan identity, and zero benefit lines.

    This is the shape of a direct route to a plan that doesn't own the member.
    Deliberately excludes the ASO thin-Active pattern (is_active is True there), so
    a self-insured trust plan never looks like a routing dead-end. Used only for
    prefix-resolved routes to decide whether to fall back to the BlueCard hub.
    """
    if parsed.get("is_active") is not None:
        return False
    if parsed.get("plan_name") or parsed.get("group_number_from_response"):
        return False
    benefits = (response_payload or {}).get("benefitsInformation") or []
    return len(benefits) == 0


async def _maybe_bluecard_hub_retry(
    *,
    parsed: dict,
    response_payload: dict,
    request_payload: dict,
    check_label: str,
    payer_id: str,
    member_id: Optional[str],
    first_name: str,
    last_name: str,
    date_of_birth,
    gender: Optional[str],
    service_type_codes: Optional[List[str]],
    date_of_service=None,
    subscriber_first_name: Optional[str] = None,
    subscriber_last_name: Optional[str] = None,
    subscriber_dob=None,
    subscriber_relationship: Optional[str] = None,
    provider_name: Optional[str] = None,
    provider_npi: Optional[str] = None,
    provider_taxonomy: Optional[str] = None,
    policy_context: Optional[Dict[str, Any]] = None,
    route_was_prefix_resolved: bool = False,
):
    """
    Retry a failed/empty direct BCBS route via the BCBS-TX BlueCard hub (QDTRP),
    which routes through the BCBS Association's BlueExchange network and can answer
    on any home plan's behalf.

    Fires in two cases (both require a non-QDTRP direct route + a member_id):

      1. PROVIDER can't query that payer directly — AAA code in
         `_AAA_CODES_RETRY_VIA_HUB` (43/50/51/52). Facility not enrolled with that
         regional Blues plan; the hub is the universal credentialing fallback.

      2. WRONG-ROUTE self-heal (phase c) — only when the route we chose came from
         the BCBS alpha prefix (`route_was_prefix_resolved`) AND the response is
         either a member/subscriber-not-found AAA (`_AAA_MEMBER_NOT_FOUND_CODES`)
         or a routing dead-end (`_is_routing_dead_end`: no AAA, no coverage verdict,
         no plan, no benefits). Both mean the prefix mapping pointed at a plan that
         doesn't own this member. The hub answers correctly, and the downstream
         administered_by learning then DEMOTES/CORRECTS the bad mapping so the next
         check for that prefix routes right. NOT triggered for user-picked payers —
         there a not-found is a data-entry problem, and re-routing would mask it.

    Returns (parsed, response_payload, request_payload) — unchanged if no trigger
    matched or the hub retry didn't return usable data.
    """
    if not member_id:
        return parsed, response_payload, request_payload
    # Don't retry the hub against itself.
    if (payer_id or "").upper() == "QDTRP":
        return parsed, response_payload, request_payload

    error_code = parsed.get("payer_error_code")
    provider_retry = error_code in _AAA_CODES_RETRY_VIA_HUB
    # Wrong-route self-heal: only for routes WE picked from the alpha prefix.
    misroute_retry = route_was_prefix_resolved and (
        error_code in _AAA_MEMBER_NOT_FOUND_CODES
        or _is_routing_dead_end(parsed, response_payload)
    )
    if not (provider_retry or misroute_retry):
        return parsed, response_payload, request_payload

    reason = (
        f"AAA code {error_code} (provider cannot query payer)" if provider_retry
        else f"prefix-resolved route looks wrong "
             f"(AAA={error_code or 'none'}, dead_end={_is_routing_dead_end(parsed, response_payload)})"
    )
    logger.info(
        f"{check_label} direct payer {payer_id} — {reason}. "
        f"Retrying via QDTRP BlueCard hub."
    )
    try:
        hub_req, hub_resp = await stedi_service.check_eligibility(
            payer_id="QDTRP",
            member_id=member_id,
            first_name=first_name,
            last_name=last_name,
            date_of_birth=date_of_birth,
            gender=gender,
            service_type_codes=service_type_codes or ["30"],
            date_of_service=date_of_service,
            subscriber_first_name=subscriber_first_name,
            subscriber_last_name=subscriber_last_name,
            subscriber_dob=subscriber_dob,
            subscriber_relationship=subscriber_relationship,
            provider_name=provider_name,
            provider_npi=provider_npi,
            provider_taxonomy=provider_taxonomy,
        )
        if not hub_resp:
            logger.info(f"{check_label} hub retry returned empty payload — keeping direct response.")
            return parsed, response_payload, request_payload

        hub_parsed = stedi_service.parse_response(
            hub_resp,
            policy_context=policy_context,
            requested_service_type_codes=service_type_codes or ["30"],
            member_id=member_id,
        )

        # Accept the hub response if it cleared the AAA AND returned actual coverage
        # data (plan_status, benefits, or an active flag). Otherwise the direct
        # response is no worse than what we'd replace it with.
        hub_aaa = hub_parsed.get("payer_error_code")
        hub_has_data = (
            hub_parsed.get("is_active") is not None
            or hub_parsed.get("plan_name")
            or hub_parsed.get("group_number_from_response")
            or len(hub_resp.get("benefitsInformation", []) or []) > 0
        )
        if hub_aaa is None and hub_has_data:
            logger.info(
                f"{check_label} hub retry succeeded — replacing direct response. "
                f"administered_by={hub_parsed.get('administered_by_name')!r}"
            )
            return hub_parsed, hub_resp, hub_req

        logger.info(
            f"{check_label} hub retry didn't yield usable data "
            f"(hub_aaa={hub_aaa}, has_data={hub_has_data}) — keeping direct response."
        )
    except Exception as e:
        logger.warning(f"{check_label} hub retry failed: {e}")

    return parsed, response_payload, request_payload


async def _maybe_fep_dependent_retry(
    *,
    parsed: dict,
    response_payload: dict,
    request_payload: dict,
    check_label: str,
    payer_id: str,
    member_id: Optional[str],
    first_name: str,
    last_name: str,
    date_of_birth,
    gender: Optional[str],
    service_type_codes: Optional[List[str]],
    date_of_service=None,
    provider_name: Optional[str] = None,
    provider_npi: Optional[str] = None,
    provider_taxonomy: Optional[str] = None,
    policy_context: Optional[Dict[str, Any]] = None,
):
    """
    FEP enrollment codes are family-wide, so a 'self' query returns the primary
    policyholder regardless of which family member was requested. If the 271
    subscriber name doesn't match the requested patient, retry with the 271's
    subscriber echoed back as the subscriber and the original patient moved to
    the dependent slot. Returns (parsed, response_payload, request_payload) —
    unchanged if not an FEP mismatch or retry didn't improve the match.
    """
    if not member_id or not _FEP_MEMBER_ID_RE.match(member_id.strip()):
        return parsed, response_payload, request_payload

    response_subscriber = parsed.get("subscriber_name") or ""
    requested = _normalize_name_for_match(f"{first_name} {last_name}")
    got = _normalize_name_for_match(response_subscriber)
    if not requested or not got:
        return parsed, response_payload, request_payload

    # Compare last names primarily; a family typically shares a last name, so
    # a last-name match with first-name mismatch is the classic FEP signature
    # (primary policyholder returned instead of the requested dependent).
    requested_last = _normalize_name_for_match(last_name)
    got_parts = got.split()
    got_last = got_parts[-1] if got_parts else ""
    # If first + last match, no retry needed — we got the right person.
    if requested == got or (requested_last == got_last and requested.split()[0] == got_parts[0]):
        return parsed, response_payload, request_payload

    subscriber_first = got_parts[0] if got_parts else ""
    subscriber_last = " ".join(got_parts[1:]) if len(got_parts) > 1 else got_last
    subscriber_dob_echo = parsed.get("subscriber_dob_from_response")
    if not (subscriber_first and subscriber_last):
        return parsed, response_payload, request_payload

    logger.info(
        f"{check_label} FEP mismatch — requested '{mask_name(f'{first_name} {last_name}')}' "
        f"but 271 subscriber is '{mask_name(response_subscriber)}'. Retrying with patient "
        f"as dependent and 271 subscriber as subscriber."
    )
    try:
        fep_req, fep_resp = await stedi_service.check_eligibility(
            payer_id=payer_id,
            member_id=member_id,
            first_name=first_name,
            last_name=last_name,
            date_of_birth=date_of_birth,
            gender=gender,
            service_type_codes=service_type_codes or ["30"],
            date_of_service=date_of_service,
            subscriber_first_name=subscriber_first,
            subscriber_last_name=subscriber_last,
            subscriber_dob=subscriber_dob_echo,
            subscriber_relationship="other",  # any non-self triggers the dependent block
            provider_name=provider_name,
            provider_npi=provider_npi,
            provider_taxonomy=provider_taxonomy,
        )
        # Pass the same STC list we sent on the wire (line 154) so the matcher's
        # STC overlap pre-filter aligns with the actual request.
        fep_parsed = stedi_service.parse_response(
            fep_resp,
            policy_context=policy_context,
            requested_service_type_codes=service_type_codes or ["30"],
            member_id=member_id,
        )
        fep_subscriber = _normalize_name_for_match(fep_parsed.get("subscriber_name") or "")
        fep_dependent = _normalize_name_for_match(fep_parsed.get("dependent_name") or "")
        # Retry is useful if we now have a dependent block matching the patient,
        # OR the response still contains plan info (accept partial improvements).
        if fep_dependent == requested or fep_parsed.get("is_active") is not None:
            logger.info(
                f"{check_label} FEP dependent retry returned "
                f"subscriber='{mask_name(fep_parsed.get('subscriber_name') or '')}' "
                f"dependent='{mask_name(fep_parsed.get('dependent_name') or '')}' "
                f"is_active={fep_parsed.get('is_active')}"
            )
            return fep_parsed, fep_resp, fep_req
    except Exception as fe:
        logger.warning(f"{check_label} FEP dependent retry failed: {fe}")
    return parsed, response_payload, request_payload


async def _maybe_bh_carveout_retry(
    *,
    parsed: dict,
    response_payload: dict,
    request_payload: dict,
    service_codes_used: Optional[List[str]],
    check_label: str,
    payer_id: str,
    member_id: Optional[str],
    first_name: str,
    last_name: str,
    date_of_birth,
    gender: Optional[str],
    subscriber_first_name: Optional[str] = None,
    subscriber_last_name: Optional[str] = None,
    subscriber_dob=None,
    subscriber_relationship: Optional[str] = "self",
    date_of_service=None,
    provider_name: Optional[str] = None,
    provider_npi: Optional[str] = None,
    provider_taxonomy: Optional[str] = None,
    policy_context: Optional[Dict[str, Any]] = None,
):
    """
    If the first check returned Inactive and we asked about BH codes, retry with
    STC 30 only. If that comes back Active, the policy has a BH carve-out —
    surface it as 'Active (General)' with a note explaining BH needs separate
    verification. Returns (parsed, response_payload, request_payload) —
    unchanged if no retry happened or retry didn't flip the verdict.
    """
    requested_codes = set(service_codes_used or [])
    if not (
        parsed.get("is_active") is False
        and requested_codes & _BH_STCS
        and requested_codes != {"30"}
    ):
        return parsed, response_payload, request_payload

    logger.info(
        f"{check_label} returned Inactive for BH codes {sorted(requested_codes)}; "
        f"retrying with STC 30 only to test for BH carve-out"
    )
    try:
        fallback_req, fallback_resp = await stedi_service.check_eligibility(
            payer_id=payer_id,
            member_id=member_id,
            first_name=first_name,
            last_name=last_name,
            date_of_birth=date_of_birth,
            gender=gender,
            service_type_codes=["30"],
            date_of_service=date_of_service,
            subscriber_first_name=subscriber_first_name,
            subscriber_last_name=subscriber_last_name,
            subscriber_dob=subscriber_dob,
            subscriber_relationship=subscriber_relationship or "self",
            provider_name=provider_name,
            provider_npi=provider_npi,
            provider_taxonomy=provider_taxonomy,
        )
        # The carve-out fallback always asks Stedi for STC ['30'] (line 232) — pass
        # the same to the matcher so its STC pre-filter matches what went on the wire.
        fallback_parsed = stedi_service.parse_response(
            fallback_resp,
            policy_context=policy_context,
            requested_service_type_codes=["30"],
            member_id=member_id,
        )
        if fallback_parsed.get("is_active") is True:
            logger.info(
                f"{check_label} BH carve-out confirmed: STC 30 returned Active. "
                f"Overriding coverage_status to 'Active (General)'"
            )
            fallback_parsed["coverage_status"] = "Active (General)"
            bh_note = (
                "BH-specific benefits returned Inactive by payer, but general "
                "health coverage (STC 30) is Active. Verify behavioral health "
                "benefits directly with the payer — this may indicate a BH carve-out."
            )
            fallback_parsed["bh_benefits_note"] = bh_note
            existing_notes = fallback_parsed.get("payer_notes") or ""
            fallback_parsed["payer_notes"] = (
                f"{bh_note}\n\n{existing_notes}" if existing_notes else bh_note
            )
            return fallback_parsed, fallback_resp, fallback_req
        logger.info(
            f"{check_label} BH carve-out retry also returned Inactive — "
            f"coverage is genuinely inactive"
        )
    except Exception as fe:
        logger.warning(f"{check_label} BH carve-out retry failed: {fe}")
    return parsed, response_payload, request_payload


# =============================================================================
# ELIGIBILITY CHECK ENDPOINTS
# =============================================================================

@router.post("/eligibility/check", response_model=EligibilityCheckResponse)
async def check_eligibility(
    request: EligibilityCheckRequest,
    http_request: Request,
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(require_capability("ben.vob.run")),
):
    """
    Perform an insurance eligibility check via Stedi.

    This endpoint:
    1. Looks up patient and policy info
    2. Calls Stedi API for 270/271 eligibility check (using user's facility NPI if configured)
    3. Parses response and extracts benefits
    4. Stores results in database
    5. Returns structured eligibility data

    If the user has configured their facility settings (NPI, name, taxonomy),
    those will be used in the eligibility request for accurate network status.
    """
    # Get patient
    patient = db.query(BenPatient).filter(BenPatient.id == request.patient_id, BenPatient.organization_id == ctx.org_id).first()
    if not patient:
        raise HTTPException(status_code=404, detail=f"Patient {request.patient_id} not found")

    # Get policy
    policy = db.query(BenInsurancePolicy).filter(BenInsurancePolicy.id == request.policy_id, BenInsurancePolicy.organization_id == ctx.org_id).first()
    if not policy:
        raise HTTPException(status_code=404, detail=f"Policy {request.policy_id} not found")

    # Verify policy belongs to patient
    if policy.patient_id != patient.id:
        raise HTTPException(status_code=400, detail="Policy does not belong to this patient")

    # Get user's facility info if available (before creating check record)
    provider_name = None
    provider_npi = None
    provider_taxonomy = None
    facility_service_codes = None
    if ctx.user:
        provider_name = ctx.user.facility_name
        provider_npi = ctx.user.facility_npi
        provider_taxonomy = ctx.user.facility_taxonomy
        facility_service_codes = ctx.user.facility_service_codes

    # Determine which service type codes to use:
    # 1. Use request.service_type_codes if explicitly provided
    # 2. Otherwise use user's configured facility_service_codes
    # 3. Fall back to Stedi's default behavioral health codes
    service_codes_to_use = request.service_type_codes
    if not service_codes_to_use and facility_service_codes:
        service_codes_to_use = facility_service_codes
        logger.info(f"Using facility's configured service codes: {service_codes_to_use}")

    # Create eligibility check record (include provider info used)
    check_id = str(uuid.uuid4())
    db_check = BenEligibilityCheck(
        id=check_id,
        patient_id=patient.id,
        policy_id=policy.id,
        service_type_codes=service_codes_to_use,
        date_of_service=request.date_of_service,
        status="pending",
        # Track which facility NPI was used for network determination
        provider_npi_used=provider_npi,
        provider_name_used=provider_name,
        provider_taxonomy_used=provider_taxonomy,
        organization_id=ctx.org_id,
        requested_by=str(ctx.user.id) if ctx.user else None,
    )
    db.add(db_check)
    db.commit()

    logger.info(f"Starting eligibility check: {check_id} org={ctx.org_id} user={ctx.user.id if ctx.user else 'NONE'} for patient {patient.id}, payer {policy.payer_name}, provider_npi={provider_npi or 'NOT SET'}")

    try:
        # Resolve payer ID. The BCBS member-ID alpha prefix is the most reliable
        # signal for routing — a Florida Blue policy must always go to ULXRI,
        # never to whatever stored payer_id a previous (mis-routed) verification
        # latched onto. We run the BCBS prefix lookup FIRST when the member ID
        # carries a recognizable alpha prefix; if it produces a hard hit with a
        # known stedi_id, that wins regardless of what's stored on the policy.
        resolved_payer_id: Optional[str] = None
        prefix_resolved_payer_id: Optional[str] = None
        prefix_resolved_name: Optional[str] = None

        norm = normalize_insurance(policy.payer_name or "", state_hint=patient.state) if policy.payer_name else None

        payer_is_bcbs = bool(
            (norm and norm.canonical_name and any(
                kw in norm.canonical_name.lower()
                for kw in ("blue cross", "blue shield", "bcbs", "anthem")
            )) or (
                policy.payer_name
                and any(kw in policy.payer_name.lower() for kw in ("blue cross", "blue shield", "bcbs", "anthem"))
            )
        )

        if payer_is_bcbs and policy.member_id:
            try:
                smart = get_smart_payer_service()
                prefix_3 = smart.extract_bcbs_alpha_prefix(policy.member_id)
                # lookup_bcbs_by_prefix cascades: prefix table (canonical seed +
                # learned/observed) → in-code seed → Stedi alias search → unknown.
                # Only a KNOWN home plan (home_plan_known=True) is authoritative and
                # overrides the stored payer_id. An unknown prefix returns
                # home_plan_known=False (routes via QDTRP but claims no home plan);
                # the stored payer_id / normalizer wins, and the post-271
                # administered_by learning below identifies the real plan.
                prefix_info = smart.lookup_bcbs_by_prefix(policy.member_id, db=db)
                home_plan_known = bool(prefix_info and prefix_info.get("home_plan_known"))
                if home_plan_known and prefix_info.get("stedi_id"):
                    prefix_resolved_payer_id = prefix_info["stedi_id"]
                    prefix_resolved_name = prefix_info.get("name")
                    logger.info(
                        f"BCBS prefix '{prefix_3}' is authoritative → routing to "
                        f"{prefix_resolved_payer_id} ({prefix_resolved_name}) — "
                        f"overrides stored policy.payer_id={policy.payer_id!r}"
                    )
                elif home_plan_known and prefix_info.get("name"):
                    # Static-map hit without hardcoded ID; search Stedi for that
                    # specific plan name (constrained by state).
                    plan_results = smart.search_payers(
                        prefix_info["name"],
                        state=prefix_info.get("state"),
                        limit=3,
                    )
                    if plan_results:
                        prefix_resolved_payer_id = plan_results[0].id
                        prefix_resolved_name = plan_results[0].name
                        logger.info(
                            f"BCBS prefix '{prefix_3}' → {prefix_resolved_payer_id} "
                            f"({plan_results[0].name}) via prefix→search "
                            f"(prefix-suggested {prefix_info['name']})"
                        )
            except Exception as pe:
                logger.warning(f"BCBS prefix lookup failed for '{mask_member_id(policy.member_id)}': {pe}")

        # Pick the winning resolution: prefix (authoritative for known BCBS) > stored payer_id > normalizer > search
        if prefix_resolved_payer_id:
            resolved_payer_id = prefix_resolved_payer_id
        elif policy.payer_id:
            resolved_payer_id = policy.payer_id
        elif norm and norm.stedi_payer_id:
            resolved_payer_id = norm.stedi_payer_id
            logger.info(f"Resolved payer '{policy.payer_name}' → {resolved_payer_id} via normalizer")
        elif norm and norm.search_query:
            # Live Stedi payer search as last resort.
            try:
                smart = get_smart_payer_service()
                state_for_search = norm.state_hint or patient.state
                payer_results = smart.search_payers(
                    norm.search_query,
                    state=state_for_search,
                    limit=5,
                )
                if payer_results:
                    resolved_payer_id = payer_results[0].id
                    logger.info(
                        f"Resolved payer '{policy.payer_name}' → {resolved_payer_id} "
                        f"({payer_results[0].name}) via Stedi search state={state_for_search}"
                    )
            except Exception as pe:
                logger.warning(f"Payer search failed for '{policy.payer_name}': {pe}")

        if not resolved_payer_id:
            raise HTTPException(status_code=422, detail=f"Could not resolve a valid Stedi payer ID for '{policy.payer_name}'. Please select the payer using the payer search.")

        # Persist the prefix-authoritative payer_id back onto the policy so the
        # stored value matches the routing we just used. Without this, a future
        # check would still see a stale payer_id and would only get re-corrected
        # by hitting the prefix lookup again.
        if prefix_resolved_payer_id and policy.payer_id != prefix_resolved_payer_id:
            logger.info(
                f"Updating policy {policy.id} payer_id: {policy.payer_id!r} → "
                f"{prefix_resolved_payer_id!r} (BCBS prefix authoritative)"
            )
            policy.payer_id = prefix_resolved_payer_id

        # Call Stedi API with user's facility info
        request_payload, response_payload = await stedi_service.check_eligibility(
            payer_id=resolved_payer_id,
            member_id=policy.member_id,
            first_name=patient.first_name,
            last_name=patient.last_name,
            date_of_birth=patient.date_of_birth,
            gender=patient.gender,
            service_type_codes=service_codes_to_use,
            date_of_service=request.date_of_service,
            subscriber_first_name=policy.subscriber_first_name,
            subscriber_last_name=policy.subscriber_last_name,
            subscriber_dob=policy.subscriber_dob,
            subscriber_relationship=policy.subscriber_relationship,
            # User's facility info for accurate network status
            provider_name=provider_name,
            provider_npi=provider_npi,
            provider_taxonomy=provider_taxonomy,
        )

        # Empty response_payload short-circuit. When the Stedi call effectively
        # failed but didn't raise (e.g. clearinghouse returned no body), we used to
        # silently store status='success' with coverage_status='Unknown' and the
        # check would render as a pseudo-NEEDS-FOLLOW-UP. Mark as error instead so
        # the dashboard surfaces it correctly.
        if not response_payload:
            logger.warning(f"Check {check_id}: Stedi returned empty response_payload — marking status=error")
            db_check.request_payload = request_payload
            db_check.response_payload = response_payload or {}
            db_check.status = "error"
            db_check.coverage_status = None
            db_check.is_active = None
            db_check.response_received_at = datetime.utcnow()
            db.commit()
            db.refresh(db_check)
            return build_check_response(db_check, db)

        # Policy context for the planStatus matcher (ClickUp 86e12jq67). Lets the
        # parser resolve the honest status of the *entered* plan when the 271 returns
        # multiple planStatus entries (member has employer-switching history, etc.).
        policy_context = {
            "group_number": policy.group_number,
            "plan_name": policy.plan_name,
            "payer_name": policy.payer_name,
        }

        # Parse response. requested_service_type_codes lets the matcher filter out
        # plan entries whose STCs are clearly unrelated to what we asked for.
        # member_id lets the parser resolve BCBS BlueCard home plans from the alpha
        # prefix (the 271's payer.name is the routing partner, not the home plan).
        parsed = stedi_service.parse_response(
            response_payload,
            policy_context=policy_context,
            requested_service_type_codes=service_codes_to_use,
            member_id=policy.member_id,
        )

        # BlueCard hub fallback retry — when a direct BCBS route fails with an
        # AAA code that says this provider can't query that payer (50/51/43),
        # retry via QDTRP. Runs before FEP/BH retries so they see the hub data.
        parsed, response_payload, request_payload = await _maybe_bluecard_hub_retry(
            parsed=parsed,
            response_payload=response_payload,
            request_payload=request_payload,
            check_label=f"Check {check_id}",
            payer_id=resolved_payer_id,
            member_id=policy.member_id,
            first_name=patient.first_name,
            last_name=patient.last_name,
            date_of_birth=patient.date_of_birth,
            gender=patient.gender,
            service_type_codes=service_codes_to_use,
            date_of_service=request.date_of_service,
            subscriber_first_name=policy.subscriber_first_name,
            subscriber_last_name=policy.subscriber_last_name,
            subscriber_dob=policy.subscriber_dob,
            subscriber_relationship=policy.subscriber_relationship,
            provider_name=provider_name,
            provider_npi=provider_npi,
            provider_taxonomy=provider_taxonomy,
            policy_context=policy_context,
            # Phase c: enable wrong-route self-heal only when WE chose this route
            # from the BCBS alpha prefix. A member-not-found / dead-end response on
            # a prefix-resolved route means the mapping was wrong → hub fallback +
            # downstream administered_by learning corrects it. For a user-picked
            # payer (prefix_resolved_payer_id is None) a not-found is a data issue,
            # so we leave it surfaced rather than silently re-route.
            route_was_prefix_resolved=bool(prefix_resolved_payer_id),
        )
        # When the hub retry replaced our route, treat downstream BlueCard-hub
        # learning + administered_by overwrite as if we routed via QDTRP from
        # the start.
        if response_payload is not None and (response_payload.get("tradingPartnerServiceId") or "").upper() == "QDTRP":
            resolved_payer_id = "QDTRP"
            # Phase c — un-latch a stale wrong direct route. We persisted
            # prefix_resolved_payer_id onto policy.payer_id BEFORE the Stedi call
            # (above). If the hub is what actually answered, that stored direct ID
            # was wrong for this member. Crucially, the disagreeing 271 just demoted
            # the prefix mapping to learned/seen=1 (untrusted), so the NEXT check's
            # prefix lookup returns home_plan_known=False → prefix_resolved_payer_id
            # is None → the resolver would fall back to the STALE policy.payer_id and
            # re-attempt the same failing direct route, AND phase c wouldn't fire
            # (route_was_prefix_resolved=False then). Overwrite the stored id with
            # QDTRP so repeat checks on this policy hit the always-answering hub and
            # keep corroborating the real home plan; once it re-corroborates
            # (seen>=2) the prefix override at the top routes direct again.
            if (
                prefix_resolved_payer_id
                and prefix_resolved_payer_id != "QDTRP"
                and policy.payer_id != "QDTRP"
            ):
                logger.info(
                    f"Check {check_id}: hub answered after direct route "
                    f"{prefix_resolved_payer_id} failed — persisting policy.payer_id="
                    f"QDTRP until the prefix re-corroborates the home plan."
                )
                policy.payer_id = "QDTRP"

        # FEP family enrollment retry — may replace `parsed` with the right
        # patient's data before we evaluate BH carve-out.
        parsed, response_payload, request_payload = await _maybe_fep_dependent_retry(
            parsed=parsed,
            response_payload=response_payload,
            request_payload=request_payload,
            check_label=f"Check {check_id}",
            payer_id=resolved_payer_id,
            member_id=policy.member_id,
            first_name=patient.first_name,
            last_name=patient.last_name,
            date_of_birth=patient.date_of_birth,
            gender=patient.gender,
            service_type_codes=service_codes_to_use,
            date_of_service=request.date_of_service,
            provider_name=provider_name,
            provider_npi=provider_npi,
            provider_taxonomy=provider_taxonomy,
            policy_context=policy_context,
        )

        parsed, response_payload, request_payload = await _maybe_bh_carveout_retry(
            parsed=parsed,
            response_payload=response_payload,
            request_payload=request_payload,
            service_codes_used=service_codes_to_use,
            check_label=f"Check {check_id}",
            payer_id=resolved_payer_id,
            member_id=policy.member_id,
            first_name=patient.first_name,
            last_name=patient.last_name,
            date_of_birth=patient.date_of_birth,
            gender=patient.gender,
            subscriber_first_name=policy.subscriber_first_name,
            subscriber_last_name=policy.subscriber_last_name,
            subscriber_dob=policy.subscriber_dob,
            subscriber_relationship=policy.subscriber_relationship,
            date_of_service=request.date_of_service,
            provider_name=provider_name,
            provider_npi=provider_npi,
            provider_taxonomy=provider_taxonomy,
            policy_context=policy_context,
        )

        # Extract benefits
        benefits = stedi_service.extract_benefits(response_payload)

        # Build summary JSON
        summary_json = stedi_service.build_summary_json(parsed)

        # Update check record
        db_check.request_payload = request_payload
        db_check.response_payload = response_payload
        db_check.status = "success" if parsed.get("status") == "success" else "error"
        db_check.response_received_at = datetime.utcnow()

        # Set Stedi IDs
        db_check.stedi_eligibility_search_id = parsed.get("stedi_eligibility_search_id")
        db_check.stedi_trace_id = parsed.get("stedi_trace_id")

        # Set summary fields
        db_check.is_active = parsed.get("is_active")
        db_check.coverage_status = parsed.get("coverage_status")
        db_check.matched_plan_status = parsed.get("matched_plan_status")
        db_check.matched_plan_details = parsed.get("matched_plan_details")
        db_check.other_active_plans = parsed.get("other_active_plans")
        db_check.is_aso = parsed.get("is_aso")
        db_check.payer_error_code = parsed.get("payer_error_code")
        db_check.payer_error_description = parsed.get("payer_error_description")
        db_check.payer_error_resolution = parsed.get("payer_error_resolution")
        db_check.payer_error_location = parsed.get("payer_error_location")
        db_check.plan_name = parsed.get("plan_name")
        db_check.plan_type = parsed.get("plan_type")
        db_check.plan_begin_date = parsed.get("plan_begin_date")
        db_check.plan_end_date = parsed.get("plan_end_date")

        # Subscriber info from response
        db_check.subscriber_name = parsed.get("subscriber_name")
        db_check.subscriber_member_id = parsed.get("subscriber_member_id")
        db_check.subscriber_group_number = parsed.get("subscriber_group_number")
        db_check.subscriber_address = parsed.get("subscriber_address")
        db_check.subscriber_dob_from_response = parsed.get("subscriber_dob_from_response")
        db_check.subscriber_gender_from_response = parsed.get("subscriber_gender_from_response")

        # Dependent info
        db_check.dependent_name = parsed.get("dependent_name")
        db_check.dependent_relationship = parsed.get("dependent_relationship")
        db_check.dependent_dob_from_response = parsed.get("dependent_dob_from_response")
        db_check.dependent_address = parsed.get("dependent_address")

        # Payer info from response
        db_check.payer_name_from_response = parsed.get("payer_name_from_response")
        db_check.payer_id_from_response = parsed.get("payer_id_from_response")
        db_check.payer_contact_info = parsed.get("payer_contact_info")

        # BlueCard administered-by correction + learning. When ANY Blues plan routes
        # the inquiry via BlueCard (not just QDTRP), the 271 returns:
        #   payer.name          = responding Blues partner (BCBS-TX, BCBS-IL, etc.)
        #   administered_by     = real home plan that owns the policy (Florida Blue,
        #                         Anthem CA, etc.)
        # Prefer administered_by as the authoritative payer whenever it differs from
        # the responder's name, regardless of which trading-partner ID we hit. Persist
        # the prefix → home-plan mapping so the NEXT check for the same prefix routes
        # direct to the home plan instead of through whichever BlueCard partner
        # answered this time.
        administered_by_from_stedi = parsed.get("administered_by_name")
        payer_name_from_stedi_raw = parsed.get("payer_name_from_response")
        if (
            administered_by_from_stedi
            and administered_by_from_stedi.strip().lower() != (payer_name_from_stedi_raw or "").strip().lower()
        ):
            admin_norm = normalize_insurance(administered_by_from_stedi)
            authoritative_payer_name = admin_norm.canonical_name or administered_by_from_stedi
            logger.info(
                f"BlueCard administered-by correction: 271 responder='{payer_name_from_stedi_raw}' "
                f"(routed via {resolved_payer_id}) but administered_by='{administered_by_from_stedi}'. "
                f"Treating '{authoritative_payer_name}' as authoritative payer for policy {policy.id}."
            )
            parsed["payer_name_from_response"] = authoritative_payer_name
            try:
                smart_learn = get_smart_payer_service()
                # Resolve a real Stedi trading-partner ID for the learned mapping so
                # the NEXT check for this prefix can route DIRECT to the home plan
                # (skipping the thin BlueCard hub). Prefer the normalizer's mapping;
                # fall back to a Stedi name search when the normalizer doesn't know
                # this regional Blues plan. Without a stedi_id the learned row still
                # corrects the displayed payer, but can't unlock direct routing.
                learned_stedi_id = admin_norm.stedi_payer_id
                if not learned_stedi_id:
                    try:
                        search_results = smart_learn.search_payers(
                            authoritative_payer_name,
                            state=admin_norm.state_hint,
                            limit=3,
                        )
                        if search_results:
                            learned_stedi_id = search_results[0].id
                    except Exception:
                        pass
                smart_learn.record_learned_mapping(
                    db=db,
                    member_id=policy.member_id or "",
                    home_plan_name=authoritative_payer_name,
                    home_plan_state=admin_norm.state_hint,
                    stedi_payer_id=learned_stedi_id,
                )
            except Exception as learn_err:
                logger.warning(f"Failed to persist learned BCBS mapping: {learn_err}")

        # If Stedi returned a payer name that differs from what was stored on the policy,
        # update the policy — Stedi's 271 response is authoritative for *generic*
        # entries (e.g. corrects "Blue Cross Blue Shield" generic → "Florida Blue
        # (BCBS of Florida)"). Skip the overwrite when the stored payer_name is
        # already a canonical brand the normalizer recognizes — otherwise we'd
        # downgrade "Ambetter" → "Centene Corporation" or "BCBS of Illinois" →
        # whatever Stedi's raw displayName is, losing brand identity the user
        # explicitly selected.
        #
        # EXCEPTION: when the parser resolved the home plan via the BCBS member-ID
        # alpha prefix (`payer_name_resolved_from_prefix=True`), the new name is
        # deterministic and overrides even a "canonical" stored value — a canonical
        # but wrong BCBS plan (e.g. user selected "BCBS of Texas" on a Florida Blue
        # XJJ card) is still wrong.
        payer_name_from_stedi = parsed.get("payer_name_from_response")
        prefix_resolved = parsed.get("payer_name_resolved_from_prefix") is True
        if payer_name_from_stedi and payer_name_from_stedi != policy.payer_name:
            current_norm = normalize_insurance(policy.payer_name or "")
            current_is_canonical = (
                current_norm.canonical_name is not None
                and current_norm.stedi_payer_id is not None
                and (policy.payer_name or "").strip().lower() == (current_norm.canonical_name or "").lower()
            )
            if current_is_canonical and not prefix_resolved:
                logger.info(
                    f"Keeping canonical payer_name on policy {policy.id}: '{policy.payer_name}' "
                    f"(Stedi 271 returned '{payer_name_from_stedi}' — not overwriting)"
                )
            else:
                reason = "prefix-resolved override" if prefix_resolved else "generic→canonical"
                logger.info(
                    f"Updating policy {policy.id} payer_name: '{policy.payer_name}' → "
                    f"'{payer_name_from_stedi}' ({reason})"
                )
                policy.payer_name = payer_name_from_stedi

        # Additional plan details
        db_check.plan_number = parsed.get("plan_number")
        db_check.group_number_from_response = parsed.get("group_number_from_response")
        db_check.group_name = parsed.get("group_name")
        db_check.plan_description = parsed.get("plan_description")
        db_check.plan_network_id = parsed.get("plan_network_id")
        db_check.plan_network_description = parsed.get("plan_network_description")
        db_check.eligibility_begin_date = parsed.get("eligibility_begin_date")
        db_check.eligibility_end_date = parsed.get("eligibility_end_date")

        db_check.ind_deductible_total = parsed.get("ind_deductible_total")
        db_check.ind_deductible_met = parsed.get("ind_deductible_met")
        db_check.ind_deductible_remaining = parsed.get("ind_deductible_remaining")
        db_check.fam_deductible_total = parsed.get("fam_deductible_total")
        db_check.fam_deductible_met = parsed.get("fam_deductible_met")
        db_check.fam_deductible_remaining = parsed.get("fam_deductible_remaining")

        db_check.ind_oop_max = parsed.get("ind_oop_max")
        db_check.ind_oop_met = parsed.get("ind_oop_met")
        db_check.ind_oop_remaining = parsed.get("ind_oop_remaining")
        db_check.fam_oop_max = parsed.get("fam_oop_max")
        db_check.fam_oop_met = parsed.get("fam_oop_met")
        db_check.fam_oop_remaining = parsed.get("fam_oop_remaining")

        db_check.copay_amount = parsed.get("copay_amount")
        db_check.coinsurance_percent = parsed.get("coinsurance_percent")

        db_check.mh_copay = parsed.get("mh_copay")
        db_check.mh_coinsurance_percent = parsed.get("mh_coinsurance_percent")
        db_check.mh_inpatient_days_allowed = parsed.get("mh_inpatient_days_allowed")
        db_check.mh_inpatient_days_used = parsed.get("mh_inpatient_days_used")
        db_check.mh_inpatient_days_remaining = parsed.get("mh_inpatient_days_remaining")
        db_check.mh_outpatient_visits_allowed = parsed.get("mh_outpatient_visits_allowed")
        db_check.mh_outpatient_visits_used = parsed.get("mh_outpatient_visits_used")
        db_check.mh_outpatient_visits_remaining = parsed.get("mh_outpatient_visits_remaining")

        db_check.sa_copay = parsed.get("sa_copay")
        db_check.sa_coinsurance_percent = parsed.get("sa_coinsurance_percent")
        db_check.sa_inpatient_days_allowed = parsed.get("sa_inpatient_days_allowed")
        db_check.sa_inpatient_days_used = parsed.get("sa_inpatient_days_used")
        db_check.sa_inpatient_days_remaining = parsed.get("sa_inpatient_days_remaining")
        db_check.sa_detox_days_allowed = parsed.get("sa_detox_days_allowed")
        db_check.sa_detox_days_used = parsed.get("sa_detox_days_used")
        db_check.sa_detox_days_remaining = parsed.get("sa_detox_days_remaining")

        # Out-of-network deductibles
        db_check.ind_deductible_oon_total = parsed.get("ind_deductible_oon_total")
        db_check.ind_deductible_oon_met = parsed.get("ind_deductible_oon_met")
        db_check.ind_deductible_oon_remaining = parsed.get("ind_deductible_oon_remaining")
        db_check.fam_deductible_oon_total = parsed.get("fam_deductible_oon_total")
        db_check.fam_deductible_oon_met = parsed.get("fam_deductible_oon_met")
        db_check.fam_deductible_oon_remaining = parsed.get("fam_deductible_oon_remaining")

        # Out-of-network OOP
        db_check.ind_oop_oon_max = parsed.get("ind_oop_oon_max")
        db_check.ind_oop_oon_met = parsed.get("ind_oop_oon_met")
        db_check.ind_oop_oon_remaining = parsed.get("ind_oop_oon_remaining")
        db_check.fam_oop_oon_max = parsed.get("fam_oop_oon_max")
        db_check.fam_oop_oon_met = parsed.get("fam_oop_oon_met")
        db_check.fam_oop_oon_remaining = parsed.get("fam_oop_oon_remaining")

        # Out-of-network copay/coinsurance
        db_check.copay_oon_amount = parsed.get("copay_oon_amount")
        db_check.coinsurance_oon_percent = parsed.get("coinsurance_oon_percent")
        db_check.mh_copay_oon = parsed.get("mh_copay_oon")
        db_check.mh_coinsurance_oon_percent = parsed.get("mh_coinsurance_oon_percent")
        db_check.sa_copay_oon = parsed.get("sa_copay_oon")
        db_check.sa_coinsurance_oon_percent = parsed.get("sa_coinsurance_oon_percent")

        # OON day/visit limits
        db_check.mh_inpatient_days_oon_allowed = parsed.get("mh_inpatient_days_oon_allowed")
        db_check.mh_inpatient_days_oon_remaining = parsed.get("mh_inpatient_days_oon_remaining")
        db_check.mh_outpatient_visits_oon_allowed = parsed.get("mh_outpatient_visits_oon_allowed")
        db_check.mh_outpatient_visits_oon_remaining = parsed.get("mh_outpatient_visits_oon_remaining")
        db_check.sa_inpatient_days_oon_allowed = parsed.get("sa_inpatient_days_oon_allowed")
        db_check.sa_inpatient_days_oon_remaining = parsed.get("sa_inpatient_days_oon_remaining")
        db_check.sa_detox_days_oon_allowed = parsed.get("sa_detox_days_oon_allowed")
        db_check.sa_detox_days_oon_remaining = parsed.get("sa_detox_days_oon_remaining")

        # Hospital/facility copays
        db_check.hospital_inpatient_copay = parsed.get("hospital_inpatient_copay")
        db_check.hospital_inpatient_coinsurance = parsed.get("hospital_inpatient_coinsurance")
        db_check.hospital_outpatient_copay = parsed.get("hospital_outpatient_copay")
        db_check.hospital_outpatient_coinsurance = parsed.get("hospital_outpatient_coinsurance")
        db_check.urgent_care_copay = parsed.get("urgent_care_copay")
        db_check.er_copay = parsed.get("er_copay")

        # Pharmacy benefits
        db_check.pharmacy_deductible = parsed.get("pharmacy_deductible")
        db_check.pharmacy_deductible_remaining = parsed.get("pharmacy_deductible_remaining")
        db_check.rx_generic_copay = parsed.get("rx_generic_copay")
        db_check.rx_brand_copay = parsed.get("rx_brand_copay")
        db_check.rx_specialty_copay = parsed.get("rx_specialty_copay")
        db_check.rx_mail_order_copay = parsed.get("rx_mail_order_copay")
        db_check.pbm_name = parsed.get("pbm_name")
        db_check.pbm_phone = parsed.get("pbm_phone")
        db_check.pbm_member_id = parsed.get("pbm_member_id")
        db_check.drug_formulary_number = parsed.get("drug_formulary_number")

        # Administered by
        db_check.administered_by_name = parsed.get("administered_by_name")
        db_check.administered_by_id = parsed.get("administered_by_id")

        # Carve-outs
        db_check.mh_carveout_name = parsed.get("mh_carveout_name")
        db_check.mh_carveout_phone = parsed.get("mh_carveout_phone")
        db_check.mh_carveout_member_id = parsed.get("mh_carveout_member_id")
        db_check.sa_carveout_name = parsed.get("sa_carveout_name")
        db_check.sa_carveout_phone = parsed.get("sa_carveout_phone")
        db_check.sa_carveout_member_id = parsed.get("sa_carveout_member_id")

        # Lifetime/annual limits
        db_check.lifetime_max = parsed.get("lifetime_max")
        db_check.lifetime_remaining = parsed.get("lifetime_remaining")
        db_check.annual_benefit_max = parsed.get("annual_benefit_max")
        db_check.annual_benefit_remaining = parsed.get("annual_benefit_remaining")

        # Residential/PHP/IOP
        db_check.residential_days_allowed = parsed.get("residential_days_allowed")
        db_check.residential_days_used = parsed.get("residential_days_used")
        db_check.residential_days_remaining = parsed.get("residential_days_remaining")
        db_check.residential_copay = parsed.get("residential_copay")
        db_check.residential_coinsurance = parsed.get("residential_coinsurance")
        db_check.php_days_allowed = parsed.get("php_days_allowed")
        db_check.php_days_remaining = parsed.get("php_days_remaining")
        db_check.php_copay = parsed.get("php_copay")
        db_check.iop_days_allowed = parsed.get("iop_days_allowed")
        db_check.iop_days_remaining = parsed.get("iop_days_remaining")
        db_check.iop_copay = parsed.get("iop_copay")

        # Medicare/Medicaid
        db_check.medicare_part = parsed.get("medicare_part")
        db_check.medicare_mbi = parsed.get("medicare_mbi")
        db_check.medicaid_recipient_id = parsed.get("medicaid_recipient_id")
        db_check.is_medicare = parsed.get("is_medicare")
        db_check.is_medicaid = parsed.get("is_medicaid")
        db_check.is_managed_care = parsed.get("is_managed_care")

        # COB
        db_check.cob_indicator = parsed.get("cob_indicator")
        db_check.other_insurance_info = parsed.get("other_insurance_info")

        db_check.prior_auth_required = parsed.get("prior_auth_required")
        db_check.prior_auth_phone = parsed.get("prior_auth_phone")
        db_check.referral_required = parsed.get("referral_required")

        db_check.payer_notes = parsed.get("payer_notes")
        db_check.provider_affiliation_status = parsed.get("provider_affiliation_status")
        db_check.plan_is_hmo_like = parsed.get("plan_is_hmo_like")
        db_check.non_affiliated_remap_applied = parsed.get("non_affiliated_remap_applied")
        db_check.summary_json = summary_json

        # Store normalized benefits
        for benefit_data in benefits:
            db_benefit = BenBenefit(
                id=benefit_data["id"],
                check_id=check_id,
                organization_id=ctx.org_id,
                code=benefit_data.get("code"),
                name=benefit_data.get("name"),
                service_type_codes=benefit_data.get("service_type_codes"),
                service_types=benefit_data.get("service_types"),
                coverage_level_code=benefit_data.get("coverage_level_code"),
                coverage_level=benefit_data.get("coverage_level"),
                in_plan_network_indicator=benefit_data.get("in_plan_network_indicator"),
                is_in_network=benefit_data.get("is_in_network"),
                benefit_amount=benefit_data.get("benefit_amount"),
                benefit_percent=benefit_data.get("benefit_percent"),
                benefit_quantity=benefit_data.get("benefit_quantity"),
                benefit_quantity_qualifier=benefit_data.get("benefit_quantity_qualifier"),
                benefit_quantity_qualifier_name=benefit_data.get("benefit_quantity_qualifier_name"),
                time_qualifier_code=benefit_data.get("time_qualifier_code"),
                time_qualifier=benefit_data.get("time_qualifier"),
                auth_or_cert_indicator=benefit_data.get("auth_or_cert_indicator"),
                additional_info=benefit_data.get("additional_info"),
                related_entities=benefit_data.get("related_entities"),
                raw_benefit=benefit_data.get("raw_benefit"),
                # Additional benefit details
                plan_coverage=benefit_data.get("plan_coverage"),
                insurance_type_code=benefit_data.get("insurance_type_code"),
                insurance_type=benefit_data.get("insurance_type"),
                description=benefit_data.get("description"),
                message_text=benefit_data.get("message_text"),
                benefits_date_info=benefit_data.get("benefits_date_info"),
                # Place of service
                place_of_service=benefit_data.get("place_of_service"),
                place_of_service_code=benefit_data.get("place_of_service_code"),
                # Enhanced entity info
                entity_identifier=benefit_data.get("entity_identifier"),
                entity_name=benefit_data.get("entity_name"),
                entity_member_id=benefit_data.get("entity_member_id"),
                entity_phone=benefit_data.get("entity_phone"),
                entity_fax=benefit_data.get("entity_fax"),
                entity_url=benefit_data.get("entity_url"),
                entity_contact_name=benefit_data.get("entity_contact_name"),
                entity_address=benefit_data.get("entity_address"),
                entity_npi=benefit_data.get("entity_npi"),
                entity_taxonomy=benefit_data.get("entity_taxonomy"),
            )
            db.add(db_benefit)

        # Add history entry
        db_history = BenCheckHistory(
            id=str(uuid.uuid4()),
            check_id=check_id,
            action="created",
            performed_by=str(ctx.user.id) if ctx.user else None,
            details={"service_type_codes": request.service_type_codes},
            organization_id=ctx.org_id,
        )
        db.add(db_history)

        log_audit(db, ctx.org_id, ctx.user.id if ctx.user else None, ACTION_CREATE,
                  "BenEligibilityCheck", resource_id=check_id,
                  ip_address=get_client_ip(http_request))

        db.commit()
        db.refresh(db_check)

        logger.info(f"Eligibility check complete: {check_id}, active={db_check.is_active}")

        # ====================================================================
        # CRM SYNC: Update CRM lead if patient has a linked lead_id
        # ====================================================================
        if patient.lead_id:
            try:
                crm_lead = db.query(CRMEnhancement).filter(
                    CRMEnhancement.lead_id == patient.lead_id
                ).first()

                if crm_lead:
                    # Update VOB fields
                    crm_lead.vob_verified = db_check.is_active or False
                    crm_lead.vob_status = db_check.coverage_status or "checked"
                    crm_lead.vob_checked_at = datetime.utcnow()

                    # Link to B.E.N. records
                    crm_lead.ben_patient_id = patient.id
                    crm_lead.ben_eligibility_check_id = check_id
                    crm_lead.ben_payer_name = policy.payer_name
                    crm_lead.ben_plan_name = db_check.plan_name
                    crm_lead.ben_coverage_status = db_check.coverage_status
                    crm_lead.ben_is_active = db_check.is_active

                    # Sync financial details
                    crm_lead.ben_deductible_remaining = db_check.ind_deductible_remaining
                    crm_lead.ben_oop_remaining = db_check.ind_oop_remaining
                    crm_lead.ben_copay_amount = db_check.copay_amount
                    crm_lead.ben_coinsurance_percent = db_check.coinsurance_percent
                    crm_lead.ben_prior_auth_required = db_check.prior_auth_required
                    crm_lead.ben_last_sync_at = datetime.utcnow()

                    db.commit()
                    logger.info(f"CRM lead {patient.lead_id} synced with B.E.N. check {check_id}, vob_verified={crm_lead.vob_verified}")
                else:
                    logger.warning(f"CRM lead {patient.lead_id} not found for B.E.N. patient {patient.id}")

            except Exception as sync_error:
                # Don't fail the whole check if CRM sync fails
                logger.error(f"Failed to sync VOB to CRM lead {patient.lead_id}: {sync_error}")

    except Exception as e:
        logger.error(f"Eligibility check failed: {e}")

        # Update check with error
        db_check.status = "error"
        db_check.error_message = str(e)[:500]
        db_check.response_received_at = datetime.utcnow()
        db.commit()

        raise HTTPException(
            status_code=500,
            detail=f"Eligibility check failed: {str(e)}"
        )

    # Build response
    return build_check_response(db_check, db)


@router.get("/eligibility/checks", response_model=EligibilityCheckListResponse)
async def list_eligibility_checks(
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context),
    patient_id: Optional[str] = Query(None),
    status: Optional[str] = Query(None, description="pending, success, error"),
    coverage_status: Optional[str] = Query(None, description="active, inactive"),
    is_aso: Optional[bool] = Query(None, description="Filter by ASO/self-insured trust plan flag"),
    payer_name: Optional[str] = Query(None, description="Filter by insurance company name (partial match)"),
    facility_name: Optional[str] = Query(None, description="Filter by facility name (partial match)"),
    plan_type: Optional[str] = Query(None, description="Filter by plan type: PPO, HMO, etc."),
    verified_by: Optional[str] = Query(None, description="Filter by user ID who ran the check"),
    date_from: Optional[date] = Query(None, description="Filter by date range start"),
    date_to: Optional[date] = Query(None, description="Filter by date range end"),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
):
    """
    List eligibility checks with advanced filtering.
    """
    query = db.query(BenEligibilityCheck)
    query = apply_org_filter(query, BenEligibilityCheck, ctx.org_id)

    if patient_id:
        query = query.filter(BenEligibilityCheck.patient_id == patient_id)

    if status:
        query = query.filter(BenEligibilityCheck.status == status)

    # Coverage status filter (active/inactive)
    if coverage_status:
        if coverage_status.lower() == 'active':
            query = query.filter(BenEligibilityCheck.is_active == True)
        elif coverage_status.lower() == 'inactive':
            query = query.filter(BenEligibilityCheck.is_active == False)

    # ASO filter — true/false explicit, null left alone
    if is_aso is not None:
        query = query.filter(BenEligibilityCheck.is_aso == is_aso)

    # Payer name filter (partial match)
    if payer_name:
        query = query.join(BenInsurancePolicy).filter(
            BenInsurancePolicy.payer_name.ilike(f"%{payer_name}%")
        )

    # Facility name filter
    if facility_name:
        query = query.filter(
            BenEligibilityCheck.provider_name_used.ilike(f"%{facility_name}%")
        )

    # Plan type filter
    if plan_type:
        query = query.filter(BenEligibilityCheck.plan_type == plan_type)

    # User filter
    if verified_by:
        query = query.filter(BenEligibilityCheck.requested_by == verified_by)

    # Date range filters
    if date_from:
        query = query.filter(BenEligibilityCheck.created_at >= datetime.combine(date_from, datetime.min.time()))
    if date_to:
        query = query.filter(BenEligibilityCheck.created_at <= datetime.combine(date_to, datetime.max.time()))

    total = query.count()

    checks = query.order_by(BenEligibilityCheck.created_at.desc()).offset(
        (page - 1) * page_size
    ).limit(page_size).all()

    # Pre-fetch users for efficient lookup
    user_ids = [c.requested_by for c in checks if c.requested_by]
    users_map = {}
    if user_ids:
        users = db.query(User).filter(User.id.in_([int(uid) for uid in user_ids if uid and uid.isdigit()])).all()
        users_map = {str(u.id): u.full_name or u.email for u in users}

    # Build list items with patient/payer info
    items = []
    for check in checks:
        try:
            patient = check.patient
            policy = check.policy
            if patient is None or policy is None:
                logger.warning(
                    f"Check {check.id} has missing related record "
                    f"(patient={patient is not None}, policy={policy is not None}); "
                    f"org={check.organization_id}. Returning placeholder row."
                )
                items.append(EligibilityCheckListItem(
                    id=check.id,
                    patient_id=check.patient_id,
                    policy_id=check.policy_id,
                    patient_name="(unavailable)",
                    payer_name=check.payer_name_from_response or "(unavailable)",
                    member_id=None,
                    status=check.status,
                    is_active=check.is_active,
                    coverage_status=check.coverage_status,
                    is_aso=check.is_aso,
                    created_at=check.created_at,
                    plan_type=check.plan_type,
                    facility_name=check.provider_name_used,
                    verified_by_id=check.requested_by,
                    verified_by_name=users_map.get(check.requested_by) if check.requested_by else None,
                    patient_state=None,
                    policy_ranking=check.policy_ranking,
                ))
                continue

            items.append(EligibilityCheckListItem(
                id=check.id,
                patient_id=check.patient_id,
                policy_id=check.policy_id,
                patient_name=f"{patient.last_name}, {patient.first_name}",
                payer_name=policy.payer_name,
                member_id=policy.member_id,
                status=check.status,
                is_active=check.is_active,
                coverage_status=check.coverage_status,
                is_aso=check.is_aso,
                created_at=check.created_at,
                # New fields
                plan_type=check.plan_type or policy.plan_type,
                facility_name=check.provider_name_used,
                verified_by_id=check.requested_by,
                verified_by_name=users_map.get(check.requested_by) if check.requested_by else None,
                patient_state=patient.state,
                policy_ranking=check.policy_ranking,
            ))
        except Exception as row_err:
            # Don't let a single bad row (PII decryption failure, etc.) break the entire list
            logger.error(f"Failed to serialize check {check.id}: {row_err}")
            continue

    return EligibilityCheckListResponse(
        checks=items,
        total=total,
        page=page,
        page_size=page_size,
    )


@router.get("/eligibility/checks/{check_id}", response_model=EligibilityCheckResponse)
async def get_eligibility_check(
    check_id: str,
    http_request: Request,
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context),
):
    """
    Get a specific eligibility check with full details.
    """
    try:
        uuid.UUID(check_id)
    except ValueError:
        raise HTTPException(status_code=404, detail=f"Eligibility check {check_id} not found")

    check = db.query(BenEligibilityCheck).filter(BenEligibilityCheck.id == check_id, BenEligibilityCheck.organization_id == ctx.org_id).first()
    if not check:
        raise HTTPException(status_code=404, detail=f"Eligibility check {check_id} not found")

    # Add view history
    db_history = BenCheckHistory(
        id=str(uuid.uuid4()),
        check_id=check_id,
        action="viewed",
        organization_id=ctx.org_id,
    )
    db.add(db_history)
    log_audit(db, ctx.org_id, ctx.user.id if ctx.user else None, ACTION_VIEW,
              "BenEligibilityCheck", resource_id=check_id,
              ip_address=get_client_ip(http_request))
    db.commit()

    return build_check_response(check, db)


@router.get("/eligibility/checks/{check_id}/history", response_model=List[CheckHistoryItem])
async def get_check_history(
    check_id: str,
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context),
):
    """
    Get history/audit log for an eligibility check.
    """
    try:
        uuid.UUID(check_id)
    except ValueError:
        raise HTTPException(status_code=404, detail=f"Eligibility check {check_id} not found")

    check = db.query(BenEligibilityCheck).filter(BenEligibilityCheck.id == check_id, BenEligibilityCheck.organization_id == ctx.org_id).first()
    if not check:
        raise HTTPException(status_code=404, detail=f"Eligibility check {check_id} not found")

    history = db.query(BenCheckHistory).filter(
        BenCheckHistory.check_id == check_id
    ).order_by(BenCheckHistory.created_at.desc()).all()

    return [CheckHistoryItem.model_validate(h) for h in history]


# Allowed values for policy_ranking. NULL/None = unranked.
PolicyRanking = Literal["tier_1", "tier_2", "tier_3", "tier_4", "tier_5"]


class PolicyRankingUpdate(BaseModel):
    policy_ranking: Optional[PolicyRanking] = None


@router.patch("/eligibility/checks/{check_id}/ranking")
async def set_policy_ranking(
    check_id: str,
    update: PolicyRankingUpdate,
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context),
    _: User = Depends(require_rep_admin),
):
    """
    Set the internal placement-friendliness ranking on a verification.

    rep_admin role only. Pass policy_ranking=null to clear (mark unranked).
    Logs a `policy_ranking_changed` BenCheckHistory entry on every change.
    """
    try:
        uuid.UUID(check_id)
    except ValueError:
        raise HTTPException(status_code=404, detail=f"Eligibility check {check_id} not found")

    check = db.query(BenEligibilityCheck).filter(
        BenEligibilityCheck.id == check_id,
        BenEligibilityCheck.organization_id == ctx.org_id,
    ).first()
    if not check:
        raise HTTPException(status_code=404, detail=f"Eligibility check {check_id} not found")

    old_value = check.policy_ranking
    new_value = update.policy_ranking

    if old_value == new_value:
        return {"id": check.id, "policy_ranking": new_value}

    check.policy_ranking = new_value
    check.last_activity_at = datetime.utcnow()

    db.add(BenCheckHistory(
        id=str(uuid.uuid4()),
        check_id=check_id,
        action="policy_ranking_changed",
        performed_by=str(ctx.user.id) if ctx.user else None,
        details={"from": old_value, "to": new_value},
        organization_id=ctx.org_id,
    ))
    db.commit()

    logger.info(
        f"policy_ranking changed on check {check_id}: {old_value!r} -> {new_value!r} "
        f"by user {ctx.user.id if ctx.user else 'unknown'}"
    )
    return {"id": check.id, "policy_ranking": new_value}


@router.delete("/eligibility/checks/{check_id}", status_code=204)
async def delete_eligibility_check(
    check_id: str,
    request: Request,
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context),
):
    """
    Delete an eligibility check and all associated benefits, notes, and history.
    """
    try:
        uuid.UUID(check_id)
    except ValueError:
        raise HTTPException(status_code=404, detail=f"Eligibility check {check_id} not found")

    check = db.query(BenEligibilityCheck).filter(
        BenEligibilityCheck.id == check_id,
        BenEligibilityCheck.organization_id == ctx.org_id,
    ).first()
    if not check:
        raise HTTPException(status_code=404, detail=f"Eligibility check {check_id} not found")

    db.delete(check)
    log_audit(db, ctx.org_id, ctx.user.id if ctx.user else None, ACTION_DELETE,
              "BenEligibilityCheck", resource_id=check_id,
              ip_address=get_client_ip(request))
    db.commit()
    logger.info(f"Deleted eligibility check: {check_id}")


# =============================================================================
# BATCH ELIGIBILITY ENDPOINTS
# =============================================================================

@router.post("/eligibility/batch", response_model=BatchEligibilityResponse)
async def submit_batch_eligibility(
    request: BatchEligibilityRequest,
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(require_capability("ben.vob.run")),
):
    """
    Submit a batch of eligibility checks for async processing.

    Supports up to 10,000 checks per batch. Results are processed asynchronously
    and can be retrieved via GET /ben/eligibility/batch/{batch_id}.

    Use cases:
    - Morning census check for all current patients
    - Periodic eligibility refresh for patient population
    - Pre-admission batch verification
    """
    # Get user's facility info
    provider_name = ctx.user.facility_name if ctx.user else None
    provider_npi = ctx.user.facility_npi if ctx.user else None
    provider_taxonomy = ctx.user.facility_taxonomy if ctx.user else None

    # Build batch checks
    batch_checks = []
    for item in request.checks:
        # Get patient and policy
        patient = db.query(BenPatient).filter(BenPatient.id == item.patient_id).first()
        policy = db.query(BenInsurancePolicy).filter(BenInsurancePolicy.id == item.policy_id).first()

        if not patient or not policy:
            continue  # Skip invalid entries

        check = stedi_service.build_batch_check(
            payer_id=policy.payer_id or policy.payer_name.upper().replace(" ", "_"),
            member_id=policy.member_id,
            first_name=patient.first_name,
            last_name=patient.last_name,
            date_of_birth=patient.date_of_birth,
            gender=patient.gender,
            service_type_codes=item.service_type_codes,
            date_of_service=item.date_of_service,
            subscriber_first_name=policy.subscriber_first_name,
            subscriber_last_name=policy.subscriber_last_name,
            subscriber_dob=policy.subscriber_dob,
            subscriber_relationship=policy.subscriber_relationship or "self",
            provider_name=provider_name,
            provider_npi=provider_npi,
            provider_taxonomy=provider_taxonomy,
            diagnosis_codes=item.diagnosis_codes,
            procedure_codes=item.procedure_codes,
            trace_number=item.trace_number or item.patient_id[:8],
        )
        batch_checks.append(check)

    if not batch_checks:
        raise HTTPException(status_code=400, detail="No valid checks in batch")

    try:
        result = await stedi_service.submit_batch_eligibility(
            checks=batch_checks,
            batch_name=request.batch_name,
            max_retry_hours=request.max_retry_hours,
        )

        return BatchEligibilityResponse(
            batch_id=result.get("batchId", ""),
            submitted_at=datetime.utcnow(),
            check_count=len(batch_checks),
            status="pending",
        )

    except Exception as e:
        logger.error(f"Batch submission failed: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/eligibility/batch/{batch_id}", response_model=BatchStatusResponse)
async def get_batch_status(
    batch_id: str,
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context),
):
    """
    Get the status and results of a batch eligibility check.
    """
    try:
        result = await stedi_service.get_batch_status(batch_id)

        return BatchStatusResponse(
            batch_id=batch_id,
            status=result.get("status", "unknown"),
            submitted_at=datetime.fromisoformat(result.get("submittedAt", datetime.utcnow().isoformat()).replace("Z", "+00:00")),
            completed_at=datetime.fromisoformat(result["completedAt"].replace("Z", "+00:00")) if result.get("completedAt") else None,
            total_checks=result.get("totalChecks", 0),
            completed_checks=result.get("completedChecks", 0),
            failed_checks=result.get("failedChecks", 0),
            results=result.get("results"),
        )

    except Exception as e:
        logger.error(f"Failed to get batch status: {e}")
        raise HTTPException(status_code=500, detail=str(e))


# =============================================================================
# INSURANCE DISCOVERY ENDPOINTS
# =============================================================================

@router.post("/insurance/discover", response_model=InsuranceDiscoveryResponse)
async def discover_insurance(
    request: InsuranceDiscoveryRequest,
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context),
):
    """
    Discover a patient's insurance coverage without their member ID.

    This is useful when:
    - Patient doesn't have their insurance card
    - Verifying coverage exists before intake
    - Finding all active coverages for a patient
    """
    # Get patient info
    patient_name = None
    if request.patient_id:
        patient = db.query(BenPatient).filter(BenPatient.id == request.patient_id, BenPatient.organization_id == ctx.org_id).first()
        if not patient:
            raise HTTPException(status_code=404, detail=f"Patient {request.patient_id} not found")

        first_name = patient.first_name
        last_name = patient.last_name
        date_of_birth = patient.date_of_birth
        gender = patient.gender
        ssn_last_four = patient.ssn_last_four
        patient_name = f"{patient.last_name}, {patient.first_name}"
        address = {
            "line1": patient.address_line1,
            "city": patient.city,
            "state": patient.state,
            "zip": patient.zip_code,
        } if patient.address_line1 else None
    else:
        first_name = request.first_name
        last_name = request.last_name
        date_of_birth = request.date_of_birth
        gender = request.gender
        ssn_last_four = request.ssn_last_four
        patient_name = f"{last_name}, {first_name}"
        address = {
            "line1": request.address_line1,
            "city": request.city,
            "state": request.state,
            "zip": request.zip_code,
        } if request.address_line1 else None

    # Get facility info
    provider_name = ctx.user.facility_name if ctx.user else None
    provider_npi = ctx.user.facility_npi if ctx.user else None

    try:
        result = await stedi_service.discover_insurance(
            first_name=first_name,
            last_name=last_name,
            date_of_birth=date_of_birth,
            gender=gender,
            ssn_last_four=ssn_last_four,
            address=address,
            provider_name=provider_name,
            provider_npi=provider_npi,
        )

        # Parse coverages
        coverages = stedi_service.parse_discovery_response(result)

        return InsuranceDiscoveryResponse(
            patient_id=request.patient_id,
            patient_name=patient_name,
            coverages=[DiscoveredCoverage(**c) for c in coverages],
            discovery_date=datetime.utcnow(),
            status="success",
        )

    except Exception as e:
        logger.error(f"Insurance discovery failed: {e}")
        return InsuranceDiscoveryResponse(
            patient_id=request.patient_id,
            patient_name=patient_name,
            coverages=[],
            discovery_date=datetime.utcnow(),
            status="error",
            error_message=str(e),
        )


# =============================================================================
# SMART VERIFY ENDPOINT
# =============================================================================

DEFAULT_BH_SERVICE_CODES = ["30", "MH", "A4", "A5", "A7", "A8", "AI", "AJ", "AK", "47", "48", "BH"]


@router.post("/smart-verify", response_model=SmartVerifyResponse)
async def smart_verify(
    request: SmartVerifyRequest,
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(require_capability("ben.vob.run")),
):
    """
    Universal one-call insurance verification.

    Given first name, last name, DOB, and member ID the system:
    1. Identifies the payer automatically (BCBS alpha prefix → member ID patterns → discovery fallback)
    2. Runs the 270/271 eligibility check
    3. Returns full VOB data

    No manual payer selection needed. If patient_id is provided the check is saved to DB.
    """
    payer_service = get_smart_payer_service()

    # -------------------------------------------------------------------------
    # Step 1: Identify the payer
    # Priority: explicit payer_stedi_id → alpha prefix → member ID patterns → discovery
    # -------------------------------------------------------------------------
    identified_payer_id = None
    identified_payer_name = None
    identification_method = "unknown"
    confidence = 0

    member_id_clean = request.member_id.strip().upper()

    # Short-circuit: caller already knows the exact payer — skip all identification
    if request.payer_stedi_id:
        identified_payer_id = request.payer_stedi_id
        identified_payer_name = request.payer_name or request.payer_stedi_id
        identification_method = "provided"
        confidence = 100
        logger.info(f"Smart verify: payer Stedi ID provided by caller → {identified_payer_name}")
    elif request.payer_name:
        # Caller knows the payer name but not the Stedi ID — try the normalizer
        # first because Stedi's payer search can mis-rank multi-state brands
        # (e.g. payer_name="Ambetter" + state="FL" returns Florida Blue at the
        # top, not Centene Medical / IMJGY). normalize_insurance has the
        # hardcoded canonical Stedi IDs for these brands and is authoritative.
        norm = normalize_insurance(request.payer_name, state_hint=request.state)
        if norm.stedi_payer_id:
            identified_payer_id = norm.stedi_payer_id
            identified_payer_name = norm.canonical_name or request.payer_name
            identification_method = "provided"
            confidence = 95
            logger.info(f"Smart verify: payer name resolved via normalizer → {identified_payer_name} ({identified_payer_id})")
        else:
            name_results = payer_service.search_payers(
                request.payer_name, state=request.state, limit=3
            )
            if name_results:
                identified_payer_id = name_results[0].id
                identified_payer_name = name_results[0].name
                identification_method = "provided"
                confidence = 95
                logger.info(f"Smart verify: payer name resolved to Stedi ID → {identified_payer_name} ({identified_payer_id})")

    # Try BCBS alpha prefix — uses member ID prefix, no state needed
    if not identified_payer_id:
        prefix_info = payer_service.lookup_bcbs_by_prefix(member_id_clean)
        if prefix_info:
            # If lookup already resolved to a known Stedi ID (e.g. BlueCard fallback), use it directly
            # to avoid a payer search that fails when state filters over-restrict results.
            if prefix_info.get("stedi_id"):
                identified_payer_id = prefix_info["stedi_id"]
                identified_payer_name = prefix_info["name"]
                identification_method = "alpha_prefix"
                confidence = 85
                logger.info(f"Smart verify: BCBS alpha prefix direct ID → {identified_payer_name} ({identified_payer_id})")
            else:
                plan_payers = payer_service.search_payers(
                    prefix_info["name"],
                    state=prefix_info.get("state"),
                    limit=3,
                )
                if plan_payers:
                    identified_payer_id = plan_payers[0].id
                    identified_payer_name = plan_payers[0].name
                    identification_method = "alpha_prefix"
                    confidence = 85
                    logger.info(f"Smart verify: BCBS alpha prefix match → {identified_payer_name}")

    # Try member ID pattern matching (UHC, Aetna, Cigna, Medicare, Humana, generic BCBS)
    # Pass state as a scoring hint if available — not required
    if not identified_payer_id:
        suggestions = payer_service.suggest_payers_for_member_id(
            member_id_clean, state=request.state
        )
        if suggestions and suggestions[0].confidence_score >= 40:
            identified_payer_id = suggestions[0].id
            identified_payer_name = suggestions[0].name
            identification_method = "member_id_pattern"
            confidence = suggestions[0].confidence_score
            logger.info(f"Smart verify: member ID pattern match → {identified_payer_name} (score {confidence})")

    # -------------------------------------------------------------------------
    # Step 2: If payer still unknown, fall back to Stedi insurance discovery
    # -------------------------------------------------------------------------
    discovered_coverages = None
    if not identified_payer_id:
        logger.info("Smart verify: payer not identified from member ID — trying insurance discovery")
        try:
            provider_npi = request.provider_npi or (ctx.user.facility_npi if ctx.user else None)
            provider_name = request.provider_name or (ctx.user.facility_name if ctx.user else None)
            discovery_result = await stedi_service.discover_insurance(
                first_name=request.first_name,
                last_name=request.last_name,
                date_of_birth=request.date_of_birth,
                gender=request.gender,
                provider_npi=provider_npi,
                provider_name=provider_name,
            )
            coverages = stedi_service.parse_discovery_response(discovery_result)
            if coverages:
                discovered_coverages = coverages
                active = next((c for c in coverages if c.get("is_active")), coverages[0])
                identified_payer_id = active.get("payer_id")
                identified_payer_name = active.get("payer_name")
                # Use discovered member_id if we didn't have one
                if active.get("member_id"):
                    member_id_clean = active["member_id"].strip().upper()
                identification_method = "discovery"
                confidence = 70
                logger.info(f"Smart verify: discovery found payer → {identified_payer_name}")
        except Exception as e:
            logger.warning(f"Smart verify: insurance discovery failed: {e}")

    if not identified_payer_id:
        return SmartVerifyResponse(
            status="not_found",
            identification_method=identification_method,
            confidence=0,
            error_message="Could not identify payer from member ID. Please select manually.",
            discovered_coverages=discovered_coverages,
        )

    # -------------------------------------------------------------------------
    # Step 3: Run the eligibility check
    # -------------------------------------------------------------------------
    provider_npi = request.provider_npi or (ctx.user.facility_npi if ctx.user else None)
    provider_name = request.provider_name or (ctx.user.facility_name if ctx.user else None)
    provider_taxonomy = ctx.user.facility_taxonomy if ctx.user else None
    service_codes = (ctx.user.facility_service_codes if ctx.user and ctx.user.facility_service_codes
                     else DEFAULT_BH_SERVICE_CODES)

    try:
        request_payload, response_payload = await stedi_service.check_eligibility(
            payer_id=identified_payer_id,
            member_id=member_id_clean,
            first_name=request.first_name,
            last_name=request.last_name,
            date_of_birth=request.date_of_birth,
            gender=request.gender,
            service_type_codes=service_codes,
            subscriber_relationship=request.subscriber_relationship or "self",
            provider_name=provider_name,
            provider_npi=provider_npi,
            provider_taxonomy=provider_taxonomy,
        )
    except Exception as e:
        logger.error(f"Smart verify: eligibility check failed for payer {identified_payer_id}: {e}")
        return SmartVerifyResponse(
            status="payer_identified",
            identification_method=identification_method,
            payer_name=identified_payer_name,
            payer_stedi_id=identified_payer_id,
            confidence=confidence,
            error_message=f"Payer identified but eligibility check failed: {e}",
            discovered_coverages=discovered_coverages,
        )

    # Empty response from Stedi — bail out with a clear error rather than a fake
    # "success" that renders as Unknown on the dashboard.
    if not response_payload:
        logger.warning(f"Smart verify: Stedi returned empty response_payload for payer {identified_payer_id}")
        return SmartVerifyResponse(
            status="payer_identified",
            identification_method=identification_method,
            payer_name=identified_payer_name,
            payer_stedi_id=identified_payer_id,
            confidence=confidence,
            error_message="Eligibility check returned no data from the payer. Please retry.",
            discovered_coverages=discovered_coverages,
        )

    try:
        parsed = stedi_service.parse_response(response_payload, member_id=member_id_clean)
    except Exception as e:
        logger.error(f"Smart verify: parse_response failed for payer {identified_payer_id}: {e}")
        raise HTTPException(status_code=500, detail=f"Eligibility check succeeded but response parsing failed: {e}")

    # FEP family enrollment retry first — then BH carve-out.
    parsed, response_payload, request_payload = await _maybe_fep_dependent_retry(
        parsed=parsed,
        response_payload=response_payload,
        request_payload=request_payload,
        check_label=f"Smart verify (payer={identified_payer_id})",
        payer_id=identified_payer_id,
        member_id=member_id_clean,
        first_name=request.first_name,
        last_name=request.last_name,
        date_of_birth=request.date_of_birth,
        gender=request.gender,
        service_type_codes=service_codes,
        provider_name=provider_name,
        provider_npi=provider_npi,
        provider_taxonomy=provider_taxonomy,
    )

    parsed, response_payload, request_payload = await _maybe_bh_carveout_retry(
        parsed=parsed,
        response_payload=response_payload,
        request_payload=request_payload,
        service_codes_used=service_codes,
        check_label=f"Smart verify (payer={identified_payer_id})",
        payer_id=identified_payer_id,
        member_id=member_id_clean,
        first_name=request.first_name,
        last_name=request.last_name,
        date_of_birth=request.date_of_birth,
        gender=request.gender,
        subscriber_relationship=request.subscriber_relationship or "self",
        provider_name=provider_name,
        provider_npi=provider_npi,
        provider_taxonomy=provider_taxonomy,
    )

    # Use Stedi's 271 payer name only if it's more descriptive than the Stedi ID
    payer_name_from_271 = parsed.get("payer_name_from_response")
    if payer_name_from_271 and payer_name_from_271 != identified_payer_id:
        verified_payer_name = payer_name_from_271
    else:
        verified_payer_name = identified_payer_name

    # -------------------------------------------------------------------------
    # Step 4: Persist the check. If patient_id wasn't supplied (or didn't
    # resolve), auto-create a stub so quick-checks aren't a black hole.
    # Repeated checks for the same name+DOB+org match the existing patient
    # via the PII hash columns rather than proliferating duplicate stubs.
    # -------------------------------------------------------------------------
    saved_check_id = None
    try:
        patient = None
        if request.patient_id:
            patient = db.query(BenPatient).filter(
                BenPatient.id == request.patient_id,
                BenPatient.organization_id == ctx.org_id,
            ).first()

        if not patient:
            first_name_clean = request.first_name.strip()
            last_name_clean = request.last_name.strip()
            fn_hash = compute_pii_hash(first_name_clean, "name")
            ln_hash = compute_pii_hash(last_name_clean, "name")
            dob_hash = compute_pii_hash(str(request.date_of_birth), "default")
            patient = db.query(BenPatient).filter(
                BenPatient.first_name_hash == fn_hash,
                BenPatient.last_name_hash == ln_hash,
                BenPatient.dob_hash == dob_hash,
                BenPatient.organization_id == ctx.org_id,
            ).first()
            if not patient:
                patient = BenPatient(
                    id=str(uuid.uuid4()),
                    organization_id=ctx.org_id,
                    first_name=first_name_clean.title(),
                    last_name=last_name_clean.title(),
                    date_of_birth=request.date_of_birth,
                    gender=request.gender,
                    first_name_hash=fn_hash,
                    last_name_hash=ln_hash,
                    dob_hash=dob_hash,
                )
                db.add(patient)
                db.flush()
                logger.info(
                    f"Smart verify: auto-created patient {patient.id} "
                    "(no patient_id supplied)"
                )

        if patient:
            # Find or create a policy for this member_id + payer
            policy = None
            if request.policy_id:
                policy = db.query(BenInsurancePolicy).filter(
                    BenInsurancePolicy.id == request.policy_id,
                    BenInsurancePolicy.organization_id == ctx.org_id,
                ).first()

            if not policy:
                # `patient.id` is already org-scoped from the lookup above,
                # so transitively the policy join is too — but we add the
                # explicit `organization_id` filter to match every other
                # policy/patient/check query in this file. Defense-in-depth
                # against a future bug that miswrites `policy.organization_id`.
                policy = db.query(BenInsurancePolicy).filter(
                    BenInsurancePolicy.patient_id == patient.id,
                    BenInsurancePolicy.member_id == member_id_clean,
                    BenInsurancePolicy.organization_id == ctx.org_id,
                ).first()

            if not policy:
                policy = BenInsurancePolicy(
                    patient_id=patient.id,
                    payer_id=identified_payer_id,
                    payer_name=verified_payer_name,
                    member_id=member_id_clean,
                    subscriber_relationship=request.subscriber_relationship or "Self",
                    is_primary=True,
                    organization_id=ctx.org_id,
                )
                db.add(policy)
                db.flush()
            elif policy.payer_name != verified_payer_name:
                policy.payer_name = verified_payer_name

            saved_check_id = str(uuid.uuid4())
            db_check = BenEligibilityCheck(
                id=saved_check_id,
                patient_id=patient.id,
                policy_id=policy.id,
                service_type_codes=service_codes,
                status="success" if parsed.get("status") == "success" else "error",
                response_received_at=datetime.utcnow(),
                provider_npi_used=provider_npi,
                provider_name_used=provider_name,
                provider_taxonomy_used=provider_taxonomy,
                organization_id=ctx.org_id,
                requested_by=str(ctx.user.id) if ctx.user else None,
                is_active=parsed.get("is_active"),
                coverage_status=parsed.get("coverage_status"),
                is_aso=parsed.get("is_aso"),
                payer_error_code=parsed.get("payer_error_code"),
                payer_error_description=parsed.get("payer_error_description"),
                payer_error_resolution=parsed.get("payer_error_resolution"),
                payer_error_location=parsed.get("payer_error_location"),
                plan_name=parsed.get("plan_name"),
                plan_type=parsed.get("plan_type"),
                plan_begin_date=parsed.get("plan_begin_date"),
                plan_end_date=parsed.get("plan_end_date"),
                subscriber_name=parsed.get("subscriber_name"),
                subscriber_member_id=parsed.get("subscriber_member_id"),
                subscriber_group_number=parsed.get("subscriber_group_number"),
                group_number_from_response=parsed.get("group_number_from_response"),
                group_name=parsed.get("group_name"),
                payer_name_from_response=verified_payer_name,
                payer_id_from_response=parsed.get("payer_id_from_response"),
                payer_contact_info=parsed.get("payer_contact_info"),
                ind_deductible_total=parsed.get("ind_deductible_total"),
                ind_deductible_met=parsed.get("ind_deductible_met"),
                ind_deductible_remaining=parsed.get("ind_deductible_remaining"),
                fam_deductible_total=parsed.get("fam_deductible_total"),
                fam_deductible_met=parsed.get("fam_deductible_met"),
                fam_deductible_remaining=parsed.get("fam_deductible_remaining"),
                ind_oop_max=parsed.get("ind_oop_max"),
                ind_oop_met=parsed.get("ind_oop_met"),
                ind_oop_remaining=parsed.get("ind_oop_remaining"),
                fam_oop_max=parsed.get("fam_oop_max"),
                fam_oop_met=parsed.get("fam_oop_met"),
                fam_oop_remaining=parsed.get("fam_oop_remaining"),
                copay_amount=parsed.get("copay_amount"),
                coinsurance_percent=parsed.get("coinsurance_percent"),
                mh_copay=parsed.get("mh_copay"),
                mh_coinsurance_percent=parsed.get("mh_coinsurance_percent"),
                mh_inpatient_days_remaining=parsed.get("mh_inpatient_days_remaining"),
                mh_outpatient_visits_remaining=parsed.get("mh_outpatient_visits_remaining"),
                sa_copay=parsed.get("sa_copay"),
                sa_coinsurance_percent=parsed.get("sa_coinsurance_percent"),
                sa_inpatient_days_remaining=parsed.get("sa_inpatient_days_remaining"),
                sa_detox_days_remaining=parsed.get("sa_detox_days_remaining"),
                # Out-of-network summary fields
                ind_deductible_oon_total=parsed.get("ind_deductible_oon_total"),
                ind_deductible_oon_remaining=parsed.get("ind_deductible_oon_remaining"),
                ind_oop_oon_max=parsed.get("ind_oop_oon_max"),
                ind_oop_oon_remaining=parsed.get("ind_oop_oon_remaining"),
                copay_oon_amount=parsed.get("copay_oon_amount"),
                coinsurance_oon_percent=parsed.get("coinsurance_oon_percent"),
                mh_copay_oon=parsed.get("mh_copay_oon"),
                mh_coinsurance_oon_percent=parsed.get("mh_coinsurance_oon_percent"),
                sa_copay_oon=parsed.get("sa_copay_oon"),
                sa_coinsurance_oon_percent=parsed.get("sa_coinsurance_oon_percent"),
                prior_auth_required=parsed.get("prior_auth_required"),
                response_payload=response_payload,
            )
            db.add(db_check)
            db.flush()  # flush so saved_check_id is usable as FK below

            # Persist per-benefit detail rows so In-Network and Out-of-Network
            # tabs render data after Smart Verify (was previously only saved
            # by the explicit /eligibility/check path).
            try:
                for benefit_data in stedi_service.extract_benefits(response_payload):
                    db.add(BenBenefit(
                        id=benefit_data.get("id") or str(uuid.uuid4()),
                        check_id=saved_check_id,
                        organization_id=ctx.org_id,
                        code=benefit_data.get("code"),
                        name=benefit_data.get("name"),
                        service_type_codes=benefit_data.get("service_type_codes"),
                        service_types=benefit_data.get("service_types"),
                        coverage_level_code=benefit_data.get("coverage_level_code"),
                        coverage_level=benefit_data.get("coverage_level"),
                        in_plan_network_indicator=benefit_data.get("in_plan_network_indicator"),
                        is_in_network=benefit_data.get("is_in_network"),
                        benefit_amount=benefit_data.get("benefit_amount"),
                        benefit_percent=benefit_data.get("benefit_percent"),
                        benefit_quantity=benefit_data.get("benefit_quantity"),
                        benefit_quantity_qualifier=benefit_data.get("benefit_quantity_qualifier"),
                        benefit_quantity_qualifier_name=benefit_data.get("benefit_quantity_qualifier_name"),
                        time_qualifier_code=benefit_data.get("time_qualifier_code"),
                        time_qualifier=benefit_data.get("time_qualifier"),
                        auth_or_cert_indicator=benefit_data.get("auth_or_cert_indicator"),
                        additional_info=benefit_data.get("additional_info"),
                        related_entities=benefit_data.get("related_entities"),
                        raw_benefit=benefit_data.get("raw_benefit"),
                        plan_coverage=benefit_data.get("plan_coverage"),
                        insurance_type_code=benefit_data.get("insurance_type_code"),
                        insurance_type=benefit_data.get("insurance_type"),
                        description=benefit_data.get("description"),
                        message_text=benefit_data.get("message_text"),
                        benefits_date_info=benefit_data.get("benefits_date_info"),
                        place_of_service=benefit_data.get("place_of_service"),
                        place_of_service_code=benefit_data.get("place_of_service_code"),
                    ))
            except Exception as benefit_err:
                logger.warning(f"Smart verify: benefit extraction failed (check still saved): {benefit_err}")

            db.commit()
            logger.info(f"Smart verify: saved check {saved_check_id} for patient {patient.id}")
    except Exception as e:
        logger.error(f"Smart verify: DB save failed (check still succeeded): {e}")
        db.rollback()

    # Build payer_phone from contact info
    payer_contact = parsed.get("payer_contact_info") or {}
    payer_phone = payer_contact.get("phone") if isinstance(payer_contact, dict) else None

    # Build per-benefit detail rows so In-Network/Out-of-Network tabs render in the UI
    response_benefits = []
    try:
        for bd in stedi_service.extract_benefits(response_payload):
            response_benefits.append(BenefitDetail(
                id=bd.get("id") or str(uuid.uuid4()),
                code=bd.get("code"),
                name=bd.get("name"),
                service_type_codes=bd.get("service_type_codes"),
                service_types=bd.get("service_types"),
                coverage_level=bd.get("coverage_level"),
                is_in_network=bd.get("is_in_network"),
                benefit_amount=bd.get("benefit_amount"),
                benefit_percent=bd.get("benefit_percent"),
                benefit_quantity=bd.get("benefit_quantity"),
                benefit_quantity_qualifier=bd.get("benefit_quantity_qualifier"),
                time_qualifier=bd.get("time_qualifier"),
                auth_or_cert_indicator=bd.get("auth_or_cert_indicator"),
                additional_info=bd.get("additional_info"),
                plan_coverage=bd.get("plan_coverage"),
                insurance_type=bd.get("insurance_type"),
                description=bd.get("description"),
                message_text=bd.get("message_text"),
                benefits_date_info=bd.get("benefits_date_info"),
            ))
    except Exception as be:
        logger.warning(f"Smart verify: building response benefits failed: {be}")

    # AAA payer rejection — route to the existing red "Verification Failed" UI
    # branch with an actionable message instead of misleadingly showing "Coverage
    # Verified — Inactive" in the green panel. The check has already been saved
    # above with payer_error_* fields populated.
    if parsed.get("coverage_status") == "Payer Rejected":
        message = aaa_user_message(
            parsed.get("payer_error_code"), parsed.get("payer_error_description")
        ) or "The payer rejected the lookup. Verify entered details and re-run."
        return SmartVerifyResponse(
            status="payer_identified",
            identification_method=identification_method,
            payer_name=verified_payer_name,
            payer_stedi_id=identified_payer_id,
            confidence=confidence,
            check_id=saved_check_id,
            error_message=f"Payer rejected the lookup ({parsed.get('payer_error_code')}): {message}",
        )

    return SmartVerifyResponse(
        status="verified",
        identification_method=identification_method,
        payer_name=verified_payer_name,
        payer_stedi_id=identified_payer_id,
        confidence=confidence,
        check_id=saved_check_id,
        is_active=parsed.get("is_active"),
        coverage_status=parsed.get("coverage_status"),
        is_aso=parsed.get("is_aso"),
        plan_name=parsed.get("plan_name"),
        plan_type=parsed.get("plan_type"),
        plan_begin_date=parsed.get("plan_begin_date"),
        plan_end_date=parsed.get("plan_end_date"),
        group_number=parsed.get("group_number_from_response"),
        group_name=parsed.get("group_name"),
        subscriber_name=parsed.get("subscriber_name"),
        subscriber_member_id=parsed.get("subscriber_member_id"),
        ind_deductible_total=parsed.get("ind_deductible_total"),
        ind_deductible_met=parsed.get("ind_deductible_met"),
        ind_deductible_remaining=parsed.get("ind_deductible_remaining"),
        ind_oop_max=parsed.get("ind_oop_max"),
        ind_oop_met=parsed.get("ind_oop_met"),
        ind_oop_remaining=parsed.get("ind_oop_remaining"),
        copay_amount=parsed.get("copay_amount"),
        coinsurance_percent=parsed.get("coinsurance_percent"),
        mh_copay=parsed.get("mh_copay"),
        mh_coinsurance_percent=parsed.get("mh_coinsurance_percent"),
        mh_inpatient_days_remaining=parsed.get("mh_inpatient_days_remaining"),
        mh_outpatient_visits_remaining=parsed.get("mh_outpatient_visits_remaining"),
        sa_copay=parsed.get("sa_copay"),
        sa_coinsurance_percent=parsed.get("sa_coinsurance_percent"),
        sa_inpatient_days_remaining=parsed.get("sa_inpatient_days_remaining"),
        sa_detox_days_remaining=parsed.get("sa_detox_days_remaining"),
        # OON summary
        ind_deductible_oon_total=parsed.get("ind_deductible_oon_total"),
        ind_deductible_oon_remaining=parsed.get("ind_deductible_oon_remaining"),
        ind_oop_oon_max=parsed.get("ind_oop_oon_max"),
        ind_oop_oon_remaining=parsed.get("ind_oop_oon_remaining"),
        copay_oon_amount=parsed.get("copay_oon_amount"),
        coinsurance_oon_percent=parsed.get("coinsurance_oon_percent"),
        mh_copay_oon=parsed.get("mh_copay_oon"),
        mh_coinsurance_oon_percent=parsed.get("mh_coinsurance_oon_percent"),
        sa_copay_oon=parsed.get("sa_copay_oon"),
        sa_coinsurance_oon_percent=parsed.get("sa_coinsurance_oon_percent"),
        benefits=response_benefits,
        payer_phone=payer_phone,
        prior_auth_required=parsed.get("prior_auth_required"),
    )


# =============================================================================
# CODE REFERENCE ENDPOINTS
# =============================================================================

@router.get("/codes", response_model=CodeReferenceResponse)
async def get_code_references():
    """
    Get reference data for diagnosis codes, procedure codes, and service type codes.

    Returns common codes used in behavioral health eligibility checks.
    """
    diagnosis_codes = [
        DiagnosisCodeInfo(code=code, description=desc)
        for code, desc in stedi_service.get_common_diagnosis_codes().items()
    ]

    procedure_codes = [
        ProcedureCodeInfo(code=code, description=desc)
        for code, desc in stedi_service.get_common_procedure_codes().items()
    ]

    service_type_codes = [
        ServiceTypeCodeInfo(code=code, description=desc)
        for code, desc in stedi_service.get_service_type_codes().items()
    ]

    return CodeReferenceResponse(
        diagnosis_codes=diagnosis_codes,
        procedure_codes=procedure_codes,
        service_type_codes=service_type_codes,
    )


@router.get("/codes/diagnosis")
async def get_diagnosis_codes():
    """Get common ICD-10 diagnosis codes for behavioral health."""
    return stedi_service.get_common_diagnosis_codes()


@router.get("/codes/procedure")
async def get_procedure_codes():
    """Get common CPT/HCPCS procedure codes for behavioral health."""
    return stedi_service.get_common_procedure_codes()


@router.get("/codes/service-type")
async def get_service_type_codes():
    """Get all supported service type codes."""
    return stedi_service.get_service_type_codes()


# =============================================================================
# ELIGIBILITY CACHING/REFRESH ENDPOINTS
# =============================================================================

@router.get("/eligibility/cache/{patient_id}")
async def get_cached_eligibility(
    patient_id: str,
    max_age_hours: int = Query(24, ge=1, le=168, description="Maximum age of cached result in hours"),
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context),
):
    """
    Get the most recent eligibility check for a patient if within cache age.

    Returns the latest eligibility check if it's newer than max_age_hours,
    otherwise returns null with a flag indicating a refresh is needed.
    """
    patient = db.query(BenPatient).filter(BenPatient.id == patient_id, BenPatient.organization_id == ctx.org_id).first()
    if not patient:
        raise HTTPException(status_code=404, detail=f"Patient {patient_id} not found")

    # Get most recent successful check
    cutoff = datetime.utcnow() - timedelta(hours=max_age_hours)

    latest_check = db.query(BenEligibilityCheck).filter(
        BenEligibilityCheck.patient_id == patient_id,
        BenEligibilityCheck.organization_id == ctx.org_id,
        BenEligibilityCheck.status == "success",
        BenEligibilityCheck.created_at >= cutoff,
    ).order_by(BenEligibilityCheck.created_at.desc()).first()

    if latest_check:
        return {
            "cached": True,
            "needs_refresh": False,
            "cache_age_hours": (datetime.utcnow() - latest_check.created_at).total_seconds() / 3600,
            "check": build_check_response(latest_check, db),
        }
    else:
        # Get last check regardless of age
        last_check = db.query(BenEligibilityCheck).filter(
            BenEligibilityCheck.patient_id == patient_id,
            BenEligibilityCheck.organization_id == ctx.org_id,
            BenEligibilityCheck.status == "success",
        ).order_by(BenEligibilityCheck.created_at.desc()).first()

        return {
            "cached": False,
            "needs_refresh": True,
            "cache_age_hours": (datetime.utcnow() - last_check.created_at).total_seconds() / 3600 if last_check else None,
            "last_check_date": last_check.created_at if last_check else None,
            "check": None,
        }


@router.post("/eligibility/refresh/{patient_id}")
async def refresh_eligibility(
    patient_id: str,
    http_request: Request,
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(require_capability("ben.vob.run")),
):
    """
    Refresh eligibility for a patient using their primary policy.

    This is a convenience endpoint that:
    1. Finds the patient's primary policy
    2. Performs a new eligibility check
    3. Returns the updated result
    """
    patient = db.query(BenPatient).filter(BenPatient.id == patient_id, BenPatient.organization_id == ctx.org_id).first()
    if not patient:
        raise HTTPException(status_code=404, detail=f"Patient {patient_id} not found")

    # Get primary policy
    policy = db.query(BenInsurancePolicy).filter(
        BenInsurancePolicy.patient_id == patient_id,
        BenInsurancePolicy.organization_id == ctx.org_id,
        BenInsurancePolicy.is_primary == True,
    ).first()

    if not policy:
        # Fall back to any policy
        policy = db.query(BenInsurancePolicy).filter(
            BenInsurancePolicy.patient_id == patient_id,
            BenInsurancePolicy.organization_id == ctx.org_id,
        ).first()

    if not policy:
        raise HTTPException(status_code=404, detail="No insurance policy found for patient")

    # Create eligibility request
    request = EligibilityCheckRequest(
        patient_id=patient_id,
        policy_id=str(policy.id),
    )

    # Perform check (reuse existing endpoint logic)
    return await check_eligibility(request, http_request, db, ctx)
