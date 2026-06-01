"""CRM List Views — Salesforce-parity saved filter/column configurations.

Endpoints:
  GET    /crm/list-views          — list my views + shared views for this org
  POST   /crm/list-views          — create a new saved view
  PATCH  /crm/list-views/{id}     — update a saved view
  DELETE /crm/list-views/{id}     — delete a saved view
"""

from datetime import datetime
from typing import List, Optional, Dict, Any

from fastapi import APIRouter, Depends, HTTPException, Path
from loguru import logger
from pydantic import BaseModel, Field
from sqlalchemy import or_
from sqlalchemy.orm import Session

from .helpers import get_user_or_api_key, get_org_id_for_user, is_admin_user
from app.db.session import get_db
from app.models.crm_models import CRMListView
from app.models.sqlalchemy_models import User

router = APIRouter(tags=["CRM - List Views"])

# The org's Hotlist system view is a single CRMListView with this view_kind.
# It holds the editable criteria the "Hotlist" pill scopes to. Only admins may
# edit/delete it; the list endpoint falls back to opportunities.HOTLIST_STAGES
# when no Hotlist view exists for the org.
HOTLIST_VIEW_KIND = "hotlist"
HOTLIST_VIEW_NAME = "Hotlist"


# =============================================================================
# SCHEMAS
# =============================================================================

class ListViewCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=255)
    filter_json: Dict[str, Any] = Field(default_factory=dict)
    column_config: Optional[List[str]] = None
    sort_by: Optional[str] = None
    sort_order: Optional[str] = None
    is_default: bool = False
    is_shared: bool = False
    # Clients cannot mint system views (e.g. 'hotlist') via the create endpoint;
    # view_kind is intentionally NOT accepted here — those are seeded server-side.


class ListViewUpdate(BaseModel):
    name: Optional[str] = None
    filter_json: Optional[Dict[str, Any]] = None
    column_config: Optional[List[str]] = None
    sort_by: Optional[str] = None
    sort_order: Optional[str] = None
    is_default: Optional[bool] = None
    is_shared: Optional[bool] = None


class ListViewResponse(BaseModel):
    id: int
    name: str
    filter_json: Dict[str, Any]
    column_config: Optional[List[str]] = None
    sort_by: Optional[str] = None
    sort_order: Optional[str] = None
    is_default: bool = False
    is_shared: bool = False
    # NULL for ordinary user views; 'hotlist' for the org's Hotlist system view.
    view_kind: Optional[str] = None
    user_id: int
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None

    class Config:
        from_attributes = True


# =============================================================================
# CRUD
# =============================================================================

def ensure_hotlist_view(db: Session, org_id: str, user_id: int) -> Optional[CRMListView]:
    """Idempotently ensure the org has a Hotlist system view; return it.

    Seeds one (shared, view_kind='hotlist') with criteria = the canonical
    HOTLIST_STAGES the pill historically used, so behavior is unchanged on
    first seed. Safe to call on every list-views fetch: returns the existing
    row when present and only inserts when missing.
    """
    if not org_id:
        return None
    existing = (
        db.query(CRMListView)
        .filter(
            CRMListView.organization_id == org_id,
            CRMListView.view_kind == HOTLIST_VIEW_KIND,
        )
        .first()
    )
    if existing:
        return existing

    # Lazy import avoids a module-load cycle (opportunities imports CRMListView).
    from app.routes.crm.opportunities import HOTLIST_STAGES

    view = CRMListView(
        organization_id=org_id,
        user_id=user_id,  # nominal owner; edit perms are admin-gated, not owner-gated
        name=HOTLIST_VIEW_NAME,
        filter_json={"stage_names": list(HOTLIST_STAGES), "_v": 1},
        is_shared=True,
        is_default=False,
        view_kind=HOTLIST_VIEW_KIND,
        created_at=datetime.now(),
        updated_at=datetime.now(),
    )
    db.add(view)
    try:
        db.commit()
        db.refresh(view)
        logger.info(f"Seeded Hotlist system view (id={view.id}) for org {org_id}")
        return view
    except Exception as exc:
        # Another request may have raced us to the insert — roll back and
        # re-read rather than surfacing a 500.
        db.rollback()
        logger.warning(f"[hotlist seed] insert raced/failed, re-reading: {exc}")
        return (
            db.query(CRMListView)
            .filter(
                CRMListView.organization_id == org_id,
                CRMListView.view_kind == HOTLIST_VIEW_KIND,
            )
            .first()
        )


@router.get("/list-views", response_model=List[ListViewResponse])
async def get_list_views(
    app_db: Session = Depends(get_db),
    db: Session = Depends(get_db),
    user: Optional[User] = Depends(get_user_or_api_key),
):
    """Return the user's own saved views + any shared views for the org.

    Also lazily seeds the org's Hotlist system view on first access so the
    Leads page always has editable Hotlist criteria to surface.
    """
    org_id = get_org_id_for_user(user, app_db)
    if not user:
        return []

    # Best-effort seed — never let a seeding hiccup break the views list.
    try:
        ensure_hotlist_view(db, org_id, user.id)
    except Exception:
        logger.warning("[hotlist seed] ensure_hotlist_view failed", exc_info=True)
        db.rollback()

    query = db.query(CRMListView)
    if org_id:
        query = query.filter(CRMListView.organization_id == org_id)
    query = query.filter(
        or_(
            CRMListView.user_id == user.id,
            CRMListView.is_shared == True,
        )
    )
    views = query.order_by(CRMListView.is_default.desc(), CRMListView.name).all()
    return [ListViewResponse.model_validate(v) for v in views]


@router.post("/list-views", response_model=ListViewResponse)
async def create_list_view(
    data: ListViewCreate,
    app_db: Session = Depends(get_db),
    db: Session = Depends(get_db),
    user: Optional[User] = Depends(get_user_or_api_key),
):
    """Create a new saved list view."""
    if not user:
        raise HTTPException(status_code=401, detail="Auth required")
    org_id = get_org_id_for_user(user, app_db)
    if not org_id:
        raise HTTPException(status_code=400, detail="No organization")

    if data.is_default:
        db.query(CRMListView).filter(
            CRMListView.organization_id == org_id,
            CRMListView.user_id == user.id,
            CRMListView.is_default == True,
        ).update({"is_default": False})

    view = CRMListView(
        organization_id=org_id,
        user_id=user.id,
        name=data.name,
        filter_json=data.filter_json,
        column_config=data.column_config,
        sort_by=data.sort_by,
        sort_order=data.sort_order,
        is_default=data.is_default,
        is_shared=data.is_shared,
        created_at=datetime.now(),
        updated_at=datetime.now(),
    )
    db.add(view)
    db.commit()
    db.refresh(view)

    logger.info(f"Created CRM list view '{view.name}' (id={view.id}) for user {user.id}")
    return ListViewResponse.model_validate(view)


@router.patch("/list-views/{view_id}", response_model=ListViewResponse)
async def update_list_view(
    view_id: int = Path(...),
    data: ListViewUpdate = None,
    app_db: Session = Depends(get_db),
    db: Session = Depends(get_db),
    user: Optional[User] = Depends(get_user_or_api_key),
):
    """Update a saved list view. Only the owner can update."""
    if not user:
        raise HTTPException(status_code=401, detail="Auth required")

    view = db.query(CRMListView).filter(CRMListView.id == view_id).first()
    if not view:
        raise HTTPException(status_code=404, detail="View not found")
    # The Hotlist system view is org-owned, not user-owned: any org admin may
    # edit it. Ordinary views remain owner-only.
    if view.view_kind == HOTLIST_VIEW_KIND:
        if not is_admin_user(user, app_db):
            raise HTTPException(status_code=403, detail="Only admins can edit the Hotlist criteria")
    elif view.user_id != user.id:
        raise HTTPException(status_code=403, detail="Not your view")

    if data.is_default:
        org_id = get_org_id_for_user(user, app_db)
        db.query(CRMListView).filter(
            CRMListView.organization_id == org_id,
            CRMListView.user_id == user.id,
            CRMListView.is_default == True,
            CRMListView.id != view_id,
        ).update({"is_default": False})

    for field, value in data.model_dump(exclude_unset=True).items():
        setattr(view, field, value)
    view.updated_at = datetime.now()

    db.commit()
    db.refresh(view)
    return ListViewResponse.model_validate(view)


@router.delete("/list-views/{view_id}")
async def delete_list_view(
    view_id: int = Path(...),
    app_db: Session = Depends(get_db),
    db: Session = Depends(get_db),
    user: Optional[User] = Depends(get_user_or_api_key),
):
    """Delete a saved list view. Only the owner can delete."""
    if not user:
        raise HTTPException(status_code=401, detail="Auth required")

    view = db.query(CRMListView).filter(CRMListView.id == view_id).first()
    if not view:
        raise HTTPException(status_code=404, detail="View not found")
    # The Hotlist system view cannot be deleted (the pill would otherwise
    # silently fall back to the hardcoded stages). Admins edit it instead.
    if view.view_kind == HOTLIST_VIEW_KIND:
        raise HTTPException(status_code=400, detail="The Hotlist view cannot be deleted; edit its criteria instead")
    if view.user_id != user.id:
        raise HTTPException(status_code=403, detail="Not your view")

    db.delete(view)
    db.commit()
    return {"message": "View deleted", "id": view_id}
