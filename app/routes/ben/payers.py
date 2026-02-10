"""
B.E.N. Payer API - Payer search and management endpoints

Smart payer search and legacy database-backed payer endpoints.
"""
from typing import Optional

from fastapi import APIRouter, HTTPException, Depends, Query
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.models.sqlalchemy_models import BenPayer
from app.models.ben_schemas import PayerResponse, PayerListResponse
from app.services.smart_payer_service import get_smart_payer_service
from app.core.tenant import TenantContext, get_tenant_context, org_query, apply_org_filter

router = APIRouter(tags=["B.E.N. - Payers"])


# =============================================================================
# SMART PAYER SEARCH ENDPOINTS
# =============================================================================

@router.get("/payers/search")
async def search_payers(
    q: str = Query(..., min_length=1, description="Search query (e.g., 'Blue Shield', 'Aetna')"),
    state: Optional[str] = Query(None, max_length=2, description="Patient state (2-letter code)"),
    member_id: Optional[str] = Query(None, description="Member ID (helps identify payer)"),
    limit: int = Query(10, ge=1, le=50, description="Max results"),
):
    """
    Smart payer search - type 'Blue Shield' and get the right payer.

    Returns payers matching the search, prioritized by:
    - Exact name/alias match
    - State-specific payers (if state provided)
    - Member ID pattern match (if member_id provided)
    """
    service = get_smart_payer_service()
    payers = service.search_payers(q, state=state, member_id=member_id, limit=limit)

    return {
        "payers": [
            {
                "id": p.id,
                "name": p.name,
                "states": p.states,
                "aliases": p.aliases[:3],  # First 3 aliases for display
            }
            for p in payers
        ],
        "total": len(payers),
        "query": q,
        "state_filter": state,
    }


@router.get("/payers/for-state/{state}")
async def get_payers_for_state(
    state: str,
):
    """
    Get all payers that operate in a specific state.

    Useful for populating payer dropdown based on patient's state.
    """
    if len(state) != 2:
        raise HTTPException(status_code=400, detail="State must be 2-letter code")

    service = get_smart_payer_service()
    payers = service.get_payers_for_state(state)

    return {
        "payers": [
            {
                "id": p.id,
                "name": p.name,
                "is_state_specific": state.upper() in p.states,
            }
            for p in payers
        ],
        "total": len(payers),
        "state": state.upper(),
    }


@router.get("/payers/suggest-by-member-id")
async def suggest_payers_by_member_id(
    member_id: str = Query(..., min_length=3, description="Member ID to analyze"),
):
    """
    Suggest payers based on member ID pattern.

    Some payers have distinctive member ID formats:
    - Aetna: Often starts with 'W'
    - UHC: Often starts with 'U' or 9 digits
    - Medicare MBI: Specific format
    """
    service = get_smart_payer_service()
    payers = service.suggest_payers_for_member_id(member_id)

    return {
        "payers": [
            {
                "id": p.id,
                "name": p.name,
            }
            for p in payers
        ],
        "total": len(payers),
        "member_id": member_id,
        "note": "These payers have member ID patterns matching your input" if payers else "No pattern match found - please select payer manually",
    }


@router.get("/payers/all")
async def get_all_smart_payers():
    """
    Get all payers from the smart payer database.

    Use this instead of /payers for the complete payer list with search capabilities.
    """
    service = get_smart_payer_service()
    payers = service.get_all_payers()

    return {
        "payers": [
            {
                "id": p.id,
                "name": p.name,
                "states": p.states,
            }
            for p in payers
        ],
        "total": len(payers),
    }


# =============================================================================
# LEGACY PAYER ENDPOINTS (Database-backed)
# =============================================================================

@router.get("/payers", response_model=PayerListResponse)
async def list_payers(
    db: Session = Depends(get_db),
    eligibility_only: bool = Query(True, description="Only show payers that support eligibility checks"),
):
    """
    Get list of supported insurance payers from database.

    NOTE: Prefer /payers/search or /payers/all for smart matching.
    """
    query = db.query(BenPayer)
    if eligibility_only:
        query = query.filter(BenPayer.eligibility_supported == True)

    payers = query.order_by(BenPayer.name).all()

    return PayerListResponse(
        payers=[PayerResponse.model_validate(p) for p in payers],
        total=len(payers),
    )


@router.get("/payers/{payer_id}", response_model=PayerResponse)
async def get_payer(
    payer_id: str,
    db: Session = Depends(get_db),
):
    """
    Get a specific payer by ID.
    """
    payer = db.query(BenPayer).filter(BenPayer.id == payer_id).first()
    if not payer:
        raise HTTPException(status_code=404, detail=f"Payer {payer_id} not found")

    return PayerResponse.model_validate(payer)
