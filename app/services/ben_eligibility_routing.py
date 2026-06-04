"""
B.E.N. BCBS eligibility routing pipeline (shared).

The "routing brain" that turns a raw 270/271 round-trip into a correct, rich
result for BlueCard members: hub fallback / wrong-route self-heal, administered_by
promotion + prefix-map learning, the in-request thin→direct upgrade, and the
FEP / BH-carve-out retries. Plus `_ensure_ben_payer`, the FK guard that stops a
freshly-routed home plan from silently rolling back a save.

Extracted from `app/routes/ben/eligibility.py` so the THREE entry points that run
a check — `POST /ben/eligibility/check`, `POST /ben/smart-verify`, and the CRM's
`POST /crm/leads/{id}/run-vob-check` — share one pipeline and can't drift apart.
`run_bcbs_routing()` is the single orchestrator all three call; the individual
helpers stay public (and are re-exported by eligibility.py) so existing unit tests
keep targeting them directly.
"""
import re
from dataclasses import dataclass
from typing import Any, Dict, List, Optional

from loguru import logger
from sqlalchemy.orm import Session

from app.services.stedi_service import stedi_service
from app.services.smart_payer_service import get_smart_payer_service
from app.services.insurance_normalizer import normalize_insurance
from app.models.sqlalchemy_models import BenPayer
from app.core.pii_masking import mask_name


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


def _ensure_ben_payer(db: Session, payer_id: Optional[str], name: Optional[str]) -> None:
    """Guarantee a ``ben_payers`` row exists for ``payer_id`` before it's used as a
    policy FK, so a freshly-seen home plan can't silently roll back the save.

    ``ben_payers`` mirrors the Stedi directory (synced separately); in prod every
    real trading-partner id is present. But the thin→direct upgrade can route to a
    home plan whose id isn't in the directory of a given environment yet (e.g. a
    fresh/local DB) — and the policy's ``payer_id`` FK would then violate and,
    because the save is wrapped in a best-effort ``try/except``, drop the ENTIRE
    verification record. Insert a minimal stub idempotently; the directory sync
    later upserts the full record. No-op when the row already exists.
    """
    if not payer_id:
        return
    try:
        if not db.query(BenPayer.id).filter(BenPayer.id == payer_id).first():
            db.add(BenPayer(id=payer_id, name=(name or payer_id)[:255], eligibility_supported=True))
            db.flush()
            logger.info(
                f"Auto-added ben_payers stub for '{payer_id}' ({name}) — not in the "
                f"directory for this environment; persisting so the policy FK holds."
            )
    except Exception as e:
        logger.warning(f"_ensure_ben_payer({payer_id}) failed: {e}")


def _promote_and_learn_administered_by(
    db: Session,
    parsed: dict,
    *,
    member_id: str,
    routed_payer_id: Optional[str],
    label: str,
) -> Optional[str]:
    """Promote BlueCard `administered_by` to the authoritative payer + self-heal the map.

    When ANY Blues plan routes the inquiry via BlueCard (not just QDTRP), the 271
    returns:
      payer.name      = responding Blues partner (BCBS-TX, BCBS-IL, etc.)
      administered_by = real home plan that owns the policy (Florida Blue, BCBS IL…)
    Prefer administered_by as the authoritative payer whenever it differs from the
    responder's name, and persist the prefix → home-plan mapping so the NEXT check
    for the same prefix routes direct to the home plan instead of through whichever
    BlueCard partner answered this time.

    Shared by `check_eligibility` and `smart_verify`. Mutates `parsed` in place
    (overwrites `payer_name_from_response` with the authoritative name). Owns its
    own error handling — learning failures never break the check. Returns the
    resolved direct home-plan Stedi trading-partner ID (so the caller can fire an
    in-request direct upgrade), or None when there's nothing to promote.
    """
    administered_by_from_stedi = parsed.get("administered_by_name")
    payer_name_from_stedi_raw = parsed.get("payer_name_from_response")
    if not (
        administered_by_from_stedi
        and administered_by_from_stedi.strip().lower()
        != (payer_name_from_stedi_raw or "").strip().lower()
    ):
        return None

    admin_norm = normalize_insurance(administered_by_from_stedi)
    authoritative_payer_name = admin_norm.canonical_name or administered_by_from_stedi

    # Only promote/learn when administered_by resolves to a SPECIFIC home plan.
    # If it collapses to the bare generic "Blue Cross Blue Shield" we have NOT
    # identified the real home plan — promoting it would regress a specific
    # responder name (e.g. "Blue Cross Blue Shield of Texas") to generic and
    # pollute the prefix map with a non-actionable row (generic name + the
    # QDTRP hub id). Keep the responder name as-is and learn nothing. (The
    # normalizer's BlueCross/BlueShield fold means real regional plans like
    # "BlueCross BlueShield of South Carolina" resolve to a specific canonical
    # + direct id here, so this guard only catches genuinely-unknown plans.)
    if authoritative_payer_name.strip().lower() in ("blue cross blue shield", "bcbs"):
        logger.info(
            f"BlueCard administered-by '{administered_by_from_stedi}' only resolved to "
            f"generic '{authoritative_payer_name}' for {label}; keeping responder "
            f"'{payer_name_from_stedi_raw}' and not learning a mapping."
        )
        return None

    logger.info(
        f"BlueCard administered-by correction: 271 responder='{payer_name_from_stedi_raw}' "
        f"(routed via {routed_payer_id}) but administered_by='{administered_by_from_stedi}'. "
        f"Treating '{authoritative_payer_name}' as authoritative payer for {label}."
    )
    parsed["payer_name_from_response"] = authoritative_payer_name

    smart_learn = get_smart_payer_service()
    # Resolve a real Stedi trading-partner ID for the home plan so the NEXT check
    # for this prefix can route DIRECT (and so THIS check can upgrade in-request).
    # Prefer the normalizer's mapping; fall back to a Stedi name search when the
    # normalizer doesn't know this regional Blues plan. Without a stedi_id the
    # learned row still corrects the displayed payer, but can't unlock direct routing.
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
    try:
        smart_learn.record_learned_mapping(
            db=db,
            member_id=member_id or "",
            home_plan_name=authoritative_payer_name,
            home_plan_state=admin_norm.state_hint,
            stedi_payer_id=learned_stedi_id,
        )
    except Exception as learn_err:
        logger.warning(f"Failed to persist learned BCBS mapping: {learn_err}")
    return learned_stedi_id


async def _maybe_thin_to_direct_upgrade(
    *,
    parsed: dict,
    response_payload: dict,
    request_payload: dict,
    check_label: str,
    direct_payer_id: Optional[str],
    routed_payer_id: Optional[str],
    member_id: Optional[str],
    first_name: str,
    last_name: str,
    date_of_birth,
    gender: Optional[str],
    service_type_codes: Optional[List[str]],
    subscriber_relationship: Optional[str] = None,
    provider_name: Optional[str] = None,
    provider_npi: Optional[str] = None,
    provider_taxonomy: Optional[str] = None,
    policy_context: Optional[Dict[str, Any]] = None,
):
    """In-request thin→direct upgrade.

    When a BlueCard-hub (QDTRP) 271 has revealed the member's real home plan
    (administered_by → a direct Stedi ID), fire ONE more 270 directly to that home
    plan so this single verification ends on the rich, direct 271 instead of the
    thin hub response — no manual re-run / cross-patient convergence needed.

    Fires only on a hub-answered response when we hold a usable direct home-plan ID
    (≠ the hub) and a member_id. Fires at most once. Falls back to the hub response
    if the direct 270 errors, returns empty, or bounces (provider-not-enrolled /
    member-not-found / dead-end) — so it's never worse than the hub answer. Runs
    BEFORE the FEP/BH-carve-out retries so those evaluate the direct response.

    Returns (parsed, response_payload, request_payload, upgraded: bool).
    """
    direct = (direct_payer_id or "").upper()
    if not direct or direct == "QDTRP" or not member_id:
        return parsed, response_payload, request_payload, False

    # Only when the BlueCard hub actually answered (any hub route).
    answered_via_hub = (
        (response_payload.get("tradingPartnerServiceId") or "").upper() == "QDTRP"
        or (routed_payer_id or "").upper() == "QDTRP"
    )
    if not answered_via_hub:
        return parsed, response_payload, request_payload, False

    logger.info(
        f"{check_label}: BlueCard hub answered; firing a direct 270 to home plan "
        f"{direct_payer_id} for the full (non-hub) 271."
    )
    try:
        d_req, d_resp = await stedi_service.check_eligibility(
            payer_id=direct_payer_id,
            member_id=member_id,
            first_name=first_name,
            last_name=last_name,
            date_of_birth=date_of_birth,
            gender=gender,
            service_type_codes=service_type_codes,
            subscriber_relationship=subscriber_relationship or "self",
            provider_name=provider_name,
            provider_npi=provider_npi,
            provider_taxonomy=provider_taxonomy,
        )
    except Exception as e:
        logger.warning(f"{check_label}: direct upgrade 270 failed ({e}); keeping hub response.")
        return parsed, response_payload, request_payload, False

    if not d_resp:
        logger.info(f"{check_label}: direct upgrade returned empty; keeping hub response.")
        return parsed, response_payload, request_payload, False

    try:
        d_parsed = stedi_service.parse_response(
            d_resp,
            policy_context=policy_context,
            requested_service_type_codes=service_type_codes,
            member_id=member_id,
        )
    except Exception as e:
        logger.warning(f"{check_label}: direct upgrade parse failed ({e}); keeping hub response.")
        return parsed, response_payload, request_payload, False

    # If the home plan won't answer for this provider/member, keep the hub answer.
    d_err = (d_parsed.get("payer_error_code") or "").strip()
    if (
        d_err in _AAA_MEMBER_NOT_FOUND_CODES
        or d_err in {"43", "50", "51", "52"}
        or _is_routing_dead_end(d_parsed, d_resp)
    ):
        logger.info(
            f"{check_label}: direct route to {direct_payer_id} not usable "
            f"(err={d_err or 'dead-end'}); keeping hub response."
        )
        return parsed, response_payload, request_payload, False

    logger.info(f"{check_label}: upgraded to direct home-plan 271 from {direct_payer_id}.")
    return d_parsed, d_resp, d_req, True


@dataclass
class BcbsRoutingResult:
    """Outcome of `run_bcbs_routing`. `parsed`/`response_payload`/`request_payload`
    are the FINAL (possibly hub-retried, upgraded, FEP/BH-corrected) values to
    persist. `resolved_payer_id` is the route actually used after hub-latch /
    upgrade. `hub_answered` is True when the QDTRP hub answered — the caller that
    owns a policy uses it to decide whether to latch `policy.payer_id` to QDTRP."""
    parsed: dict
    response_payload: Optional[dict]
    request_payload: Optional[dict]
    resolved_payer_id: Optional[str]
    home_plan_direct_id: Optional[str]
    upgraded: bool
    hub_answered: bool


async def run_bcbs_routing(
    *,
    db: Session,
    parsed: dict,
    response_payload: Optional[dict],
    request_payload: Optional[dict],
    check_label: str,
    routed_payer_id: Optional[str],
    member_id: Optional[str],
    first_name: str,
    last_name: str,
    date_of_birth,
    gender: Optional[str],
    service_type_codes: Optional[List[str]],
    route_was_prefix_resolved: bool = False,
    learn_label: Optional[str] = None,
    subscriber_first_name: Optional[str] = None,
    subscriber_last_name: Optional[str] = None,
    subscriber_dob=None,
    subscriber_relationship: Optional[str] = None,
    provider_name: Optional[str] = None,
    provider_npi: Optional[str] = None,
    provider_taxonomy: Optional[str] = None,
    policy_context: Optional[Dict[str, Any]] = None,
    date_of_service=None,
) -> BcbsRoutingResult:
    """Run the full BCBS routing pipeline on a parsed 271 and return the corrected
    result. The single orchestrator shared by check_eligibility, smart_verify, and
    the CRM run-vob-check route.

    Sequence (order matters — see the individual helpers):
      1. BlueCard hub fallback / wrong-route self-heal
      2. (if the hub answered) latch the route to QDTRP for downstream learning
      3. promote administered_by → authoritative payer + learn the prefix mapping
      4. in-request thin→direct upgrade (carry the promoted name forward)
      5. FEP family-enrollment dependent retry
      6. BH carve-out retry

    Mutates `parsed` in place where the helpers do; also returns it for clarity.
    """
    resolved_payer_id = routed_payer_id

    # 1. BlueCard hub fallback / wrong-route self-heal
    parsed, response_payload, request_payload = await _maybe_bluecard_hub_retry(
        parsed=parsed,
        response_payload=response_payload,
        request_payload=request_payload,
        check_label=check_label,
        payer_id=resolved_payer_id,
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
        policy_context=policy_context,
        route_was_prefix_resolved=route_was_prefix_resolved,
    )
    # 2. If the hub answered (either we routed there or the retry replaced our
    #    route), downstream learning treats it as a QDTRP route.
    hub_answered = bool(
        response_payload is not None
        and (response_payload.get("tradingPartnerServiceId") or "").upper() == "QDTRP"
    )
    if hub_answered:
        resolved_payer_id = "QDTRP"

    # 3. Resolve the member's true home plan from administered_by, learn it for
    #    future checks. Runs before the upgrade so the upgrade has a target.
    home_plan_direct_id = _promote_and_learn_administered_by(
        db,
        parsed,
        member_id=member_id or "",
        routed_payer_id=resolved_payer_id,
        label=learn_label or check_label,
    )
    promoted_payer_name = parsed.get("payer_name_from_response")

    # 4. In-request thin→direct upgrade so this verification ends on the rich 271.
    parsed, response_payload, request_payload, upgraded = await _maybe_thin_to_direct_upgrade(
        parsed=parsed,
        response_payload=response_payload,
        request_payload=request_payload,
        check_label=check_label,
        direct_payer_id=home_plan_direct_id,
        routed_payer_id=resolved_payer_id,
        member_id=member_id,
        first_name=first_name,
        last_name=last_name,
        date_of_birth=date_of_birth,
        gender=gender,
        service_type_codes=service_type_codes,
        subscriber_relationship=subscriber_relationship,
        provider_name=provider_name,
        provider_npi=provider_npi,
        provider_taxonomy=provider_taxonomy,
        policy_context=policy_context,
    )
    if upgraded:
        resolved_payer_id = home_plan_direct_id
        # We upgraded TO the resolved home plan, so the promotion's canonical name
        # is authoritative. The direct 271 may name the payer with a less-specific
        # abbreviation (e.g. "BLUECROSS BLUESHIELD OF SC", which normalizes to the
        # bare generic) — carry the promoted home-plan name forward so the upgrade
        # never regresses the displayed payer.
        if promoted_payer_name:
            parsed["payer_name_from_response"] = promoted_payer_name

    # 5. FEP family enrollment retry — may replace `parsed` with the right
    #    patient's data before we evaluate BH carve-out.
    parsed, response_payload, request_payload = await _maybe_fep_dependent_retry(
        parsed=parsed,
        response_payload=response_payload,
        request_payload=request_payload,
        check_label=check_label,
        payer_id=resolved_payer_id,
        member_id=member_id,
        first_name=first_name,
        last_name=last_name,
        date_of_birth=date_of_birth,
        gender=gender,
        service_type_codes=service_type_codes,
        date_of_service=date_of_service,
        provider_name=provider_name,
        provider_npi=provider_npi,
        provider_taxonomy=provider_taxonomy,
        policy_context=policy_context,
    )

    # 6. BH carve-out retry.
    parsed, response_payload, request_payload = await _maybe_bh_carveout_retry(
        parsed=parsed,
        response_payload=response_payload,
        request_payload=request_payload,
        service_codes_used=service_type_codes,
        check_label=check_label,
        payer_id=resolved_payer_id,
        member_id=member_id,
        first_name=first_name,
        last_name=last_name,
        date_of_birth=date_of_birth,
        gender=gender,
        subscriber_first_name=subscriber_first_name,
        subscriber_last_name=subscriber_last_name,
        subscriber_dob=subscriber_dob,
        subscriber_relationship=subscriber_relationship,
        date_of_service=date_of_service,
        provider_name=provider_name,
        provider_npi=provider_npi,
        provider_taxonomy=provider_taxonomy,
        policy_context=policy_context,
    )

    return BcbsRoutingResult(
        parsed=parsed,
        response_payload=response_payload,
        request_payload=request_payload,
        resolved_payer_id=resolved_payer_id,
        home_plan_direct_id=home_plan_direct_id,
        upgraded=upgraded,
        hub_answered=hub_answered,
    )
