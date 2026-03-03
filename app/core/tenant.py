"""
Multi-Tenant Context Module

Provides tenant isolation via FastAPI dependency injection.
All tenant-scoped routes should use get_tenant_context() or get_org_id()
to ensure data is filtered by organization.
"""
from dataclasses import dataclass
from typing import Optional

from fastapi import Depends, Header, HTTPException
from sqlalchemy.orm import Session, Query

from app.core.security import get_current_user
from app.db.session import get_db, _current_org_id, activate_rls
from app.models.sqlalchemy_models import User, Organization, OrganizationMember


@dataclass
class TenantContext:
    """
    Resolved tenant context for the current request.

    org_id is always the user's organization ID. Use is_platform_admin
    to check if the user has cross-tenant privileges.
    """
    organization: Organization
    membership: OrganizationMember
    user: User
    org_id: str
    is_platform_admin: bool


async def get_tenant_context(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    x_organization_id: Optional[str] = Header(None),
) -> TenantContext:
    """
    Resolve tenant context from the authenticated user.

    - Single membership: auto-selects that org
    - Multiple memberships: requires X-Organization-Id header
    - No membership: raises 403
    """
    memberships = (
        db.query(OrganizationMember)
        .filter(
            OrganizationMember.user_id == current_user.id,
            OrganizationMember.status == 'active',
        )
        .all()
    )

    if not memberships:
        raise HTTPException(
            status_code=403,
            detail="User is not a member of any organization",
        )

    if x_organization_id:
        membership = next(
            (m for m in memberships if m.organization_id == x_organization_id),
            None,
        )
        if not membership:
            raise HTTPException(
                status_code=403,
                detail=f"User is not a member of organization {x_organization_id}",
            )
    elif len(memberships) == 1:
        membership = memberships[0]
    else:
        raise HTTPException(
            status_code=400,
            detail="User belongs to multiple organizations. Provide X-Organization-Id header.",
        )

    org = db.query(Organization).filter(Organization.id == membership.organization_id).first()
    if not org or org.status != 'active':
        raise HTTPException(
            status_code=403,
            detail="Organization is not active",
        )

    is_platform_admin = (
        org.industry == 'platform_provider'
        and membership.role in ('admin', 'owner')
    )

    # Always use the real org_id for query filtering.
    # is_platform_admin flag is available for routes that need cross-tenant access.
    effective_org_id = org.id

    # Activate RLS on the request's db session (SET ROLE app_user + org_id)
    # Also set context var for Celery workers using get_org_scoped_session()
    _current_org_id.set(effective_org_id)
    activate_rls(db, effective_org_id)

    return TenantContext(
        organization=org,
        membership=membership,
        user=current_user,
        org_id=effective_org_id,
        is_platform_admin=is_platform_admin,
    )


async def get_org_id(
    ctx: TenantContext = Depends(get_tenant_context),
) -> str:
    """Shorthand dependency that returns just the org_id string."""
    return ctx.org_id


def apply_org_filter(query: Query, model, org_id: Optional[str]) -> Query:
    """
    Apply organization filter to an existing SQLAlchemy query.

    When org_id is None (platform admin), the query is returned unfiltered
    so the caller sees data across all tenants.

    Usage:
        query = db.query(Lead).filter(Lead.status == 'new')
        query = apply_org_filter(query, Lead, ctx.org_id)
    """
    if org_id is None:
        return query  # Platform admin — no filter
    return query.filter(model.organization_id == org_id)


def org_query(db: Session, model, org_id: Optional[str]) -> Query:
    """
    Create a new query pre-filtered by organization_id.

    When org_id is None (platform admin), returns an unfiltered query
    so the caller sees data across all tenants.

    Usage:
        leads = org_query(db, Lead, ctx.org_id).filter(Lead.status == 'new').all()
    """
    if org_id is None:
        return db.query(model)  # Platform admin — no filter
    return db.query(model).filter(model.organization_id == org_id)
