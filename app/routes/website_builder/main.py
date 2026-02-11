"""
Website Builder Main API - Website, Page, and Section CRUD

Core endpoints for managing websites, pages, and sections.
"""
import uuid
from datetime import datetime
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from loguru import logger
from sqlalchemy import desc
from sqlalchemy.orm import Session

from app.core.security import get_current_clearpath_employee
from app.db.session import get_db
from app.models.sqlalchemy_models import User, Website, WebsitePage, WebsiteAsset, WebsiteDeployment
from app.core.tenant import TenantContext, get_tenant_context, org_query, apply_org_filter

from .schemas import (
    CreateWebsiteRequest,
    UpdateWebsiteRequest,
    CreatePageRequest,
    UpdatePageRequest,
    SectionConfig,
    WebsiteResponse,
    WebsiteSummary,
    PageResponse,
    AssetResponse,
    DeploymentResponse,
    TemplateResponse,
    SectionTypeResponse,
    SectionCategoryResponse,
)
from .templates import TEMPLATES, SECTION_TYPES, SECTION_CATEGORIES

router = APIRouter(tags=["Website Builder"])


# =============================================================================
# HELPER FUNCTIONS
# =============================================================================

def generate_section_id(section_type: str) -> str:
    """Generate a unique ID for a section"""
    return f"{section_type}-{uuid.uuid4().hex[:8]}"


def create_pages_from_template(website: Website, template: dict, db: Session) -> List[WebsitePage]:
    """Create pages from a template definition"""
    pages = []
    for idx, page_def in enumerate(template.get("pages", [])):
        page = WebsitePage(
            website_id=website.id,
            name=page_def["name"],
            path=page_def["path"],
            order=idx,
            sections=page_def.get("sections", []),
            seo_meta={},
            show_in_nav=True
        )
        db.add(page)
        pages.append(page)
    return pages


# =============================================================================
# TEMPLATE & SECTION METADATA ENDPOINTS
# =============================================================================

@router.get("/templates", response_model=List[TemplateResponse])
async def list_templates(
    current_user: User = Depends(get_current_clearpath_employee)
):
    """List available website templates"""
    return [
        TemplateResponse(
            id=t["id"],
            name=t["name"],
            description=t["description"],
            page_count=len(t.get("pages", [])),
            theme_config=t.get("theme_config", {})
        )
        for t in TEMPLATES.values()
    ]


@router.get("/section-types", response_model=List[SectionTypeResponse])
async def list_section_types(
    current_user: User = Depends(get_current_clearpath_employee)
):
    """List available section types for building pages"""
    return [SectionTypeResponse(**s) for s in SECTION_TYPES]


@router.get("/section-categories", response_model=List[SectionCategoryResponse])
async def list_section_categories(
    current_user: User = Depends(get_current_clearpath_employee)
):
    """List section categories for organizing the section toolbox"""
    return [SectionCategoryResponse(**c) for c in SECTION_CATEGORIES]


# =============================================================================
# WEBSITE ENDPOINTS
# =============================================================================

@router.post("/", response_model=WebsiteResponse)
async def create_website(
    request: CreateWebsiteRequest,
    current_user: User = Depends(get_current_clearpath_employee),
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context)
):
    """
    Create a new website project.

    Use template_id to start from a template, or 'blank' for empty canvas.
    """
    logger.info(f"Creating website '{request.name}' for user {current_user.id}")

    # Get template
    template = TEMPLATES.get(request.template_id or "blank", TEMPLATES["blank"])

    # Create website record
    website = Website(
        user_id=current_user.id,
        organization_id=ctx.org_id,
        name=request.name,
        description=request.description,
        template_id=request.template_id or "blank",
        theme_config=template.get("theme_config", {}),
        status="draft"
    )
    db.add(website)
    db.commit()
    db.refresh(website)

    # Create pages from template
    pages = create_pages_from_template(website, template, db)
    db.commit()

    # Refresh pages to get IDs
    for page in pages:
        db.refresh(page)

    logger.info(f"Website created: ID={website.id}, {len(pages)} pages")

    return WebsiteResponse(
        id=website.id,
        user_id=website.user_id,
        name=website.name,
        description=website.description,
        template_id=website.template_id,
        theme_config=website.theme_config,
        domain=website.domain,
        status=website.status,
        created_at=website.created_at,
        updated_at=website.updated_at,
        pages=[PageResponse(
            id=p.id,
            website_id=p.website_id,
            name=p.name,
            path=p.path,
            order=p.order,
            sections=p.sections or [],
            seo_meta=p.seo_meta,
            show_in_nav=p.show_in_nav,
            created_at=p.created_at,
            updated_at=p.updated_at
        ) for p in pages],
        assets=[],
        deployments=[]
    )


@router.get("/", response_model=List[WebsiteSummary])
async def list_websites(
    status: Optional[str] = Query(None, description="Filter by status: draft, published, archived"),
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    current_user: User = Depends(get_current_clearpath_employee),
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context)
):
    """List all websites for the current user"""
    query = db.query(Website).filter(Website.user_id == current_user.id)
    query = apply_org_filter(query, Website, ctx.org_id)

    if status:
        query = query.filter(Website.status == status)

    websites = query.order_by(desc(Website.updated_at)).offset(offset).limit(limit).all()

    results = []
    for w in websites:
        page_count = db.query(WebsitePage).filter(WebsitePage.website_id == w.id).count()
        latest_deployment = db.query(WebsiteDeployment).filter(
            WebsiteDeployment.website_id == w.id,
            WebsiteDeployment.status == "live"
        ).order_by(desc(WebsiteDeployment.deployed_at)).first()

        results.append(WebsiteSummary(
            id=w.id,
            name=w.name,
            description=w.description,
            template_id=w.template_id,
            status=w.status,
            page_count=page_count,
            created_at=w.created_at,
            updated_at=w.updated_at,
            latest_deployment_url=latest_deployment.production_url if latest_deployment else None
        ))

    return results


@router.get("/{website_id}", response_model=WebsiteResponse)
async def get_website(
    website_id: int,
    current_user: User = Depends(get_current_clearpath_employee),
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context)
):
    """Get a website with all its pages, assets, and deployments"""
    get_q = db.query(Website).filter(
        Website.id == website_id,
        Website.user_id == current_user.id
    )
    get_q = apply_org_filter(get_q, Website, ctx.org_id)
    website = get_q.first()

    if not website:
        raise HTTPException(status_code=404, detail="Website not found")

    return WebsiteResponse(
        id=website.id,
        user_id=website.user_id,
        name=website.name,
        description=website.description,
        template_id=website.template_id,
        theme_config=website.theme_config,
        domain=website.domain,
        status=website.status,
        created_at=website.created_at,
        updated_at=website.updated_at,
        pages=[PageResponse(
            id=p.id,
            website_id=p.website_id,
            name=p.name,
            path=p.path,
            order=p.order,
            sections=p.sections or [],
            seo_meta=p.seo_meta,
            show_in_nav=p.show_in_nav,
            created_at=p.created_at,
            updated_at=p.updated_at
        ) for p in website.pages],
        assets=[AssetResponse(
            id=a.id,
            website_id=a.website_id,
            filename=a.filename,
            file_path=a.file_path,
            file_size=a.file_size,
            mime_type=a.mime_type,
            source=a.source,
            original_url=a.original_url,
            attribution=a.attribution,
            alt_text=a.alt_text,
            width=a.width,
            height=a.height,
            created_at=a.created_at
        ) for a in website.assets],
        deployments=[DeploymentResponse(
            id=d.id,
            website_id=d.website_id,
            github_repo=d.github_repo,
            github_url=d.github_url,
            vercel_project_id=d.vercel_project_id,
            preview_url=d.preview_url,
            production_url=d.production_url,
            status=d.status,
            error_message=d.error_message,
            created_at=d.created_at,
            deployed_at=d.deployed_at
        ) for d in website.deployments]
    )


@router.put("/{website_id}", response_model=WebsiteResponse)
async def update_website(
    website_id: int,
    request: UpdateWebsiteRequest,
    current_user: User = Depends(get_current_clearpath_employee),
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context)
):
    """Update a website's settings"""
    update_q = db.query(Website).filter(
        Website.id == website_id,
        Website.user_id == current_user.id
    )
    update_q = apply_org_filter(update_q, Website, ctx.org_id)
    website = update_q.first()

    if not website:
        raise HTTPException(status_code=404, detail="Website not found")

    if request.name is not None:
        website.name = request.name
    if request.description is not None:
        website.description = request.description
    if request.theme_config is not None:
        website.theme_config = request.theme_config.dict()
    if request.status is not None:
        if request.status not in ["draft", "published", "archived"]:
            raise HTTPException(status_code=400, detail="Invalid status")
        website.status = request.status

    website.updated_at = datetime.utcnow()
    db.commit()
    db.refresh(website)

    return await get_website(website_id, current_user, db)


@router.delete("/{website_id}")
async def delete_website(
    website_id: int,
    current_user: User = Depends(get_current_clearpath_employee),
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context)
):
    """Delete a website and all its pages, assets, and deployments"""
    del_q = db.query(Website).filter(
        Website.id == website_id,
        Website.user_id == current_user.id
    )
    del_q = apply_org_filter(del_q, Website, ctx.org_id)
    website = del_q.first()

    if not website:
        raise HTTPException(status_code=404, detail="Website not found")

    db.delete(website)
    db.commit()

    logger.info(f"Website deleted: ID={website_id}")

    return {"message": "Website deleted successfully"}


# =============================================================================
# PAGE ENDPOINTS
# =============================================================================

@router.post("/{website_id}/pages", response_model=PageResponse)
async def create_page(
    website_id: int,
    request: CreatePageRequest,
    current_user: User = Depends(get_current_clearpath_employee),
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context)
):
    """Add a new page to a website"""
    website = db.query(Website).filter(
        Website.id == website_id,
        Website.user_id == current_user.id
    ).first()

    if not website:
        raise HTTPException(status_code=404, detail="Website not found")

    # Check for duplicate path
    existing = db.query(WebsitePage).filter(
        WebsitePage.website_id == website_id,
        WebsitePage.path == request.path
    ).first()

    if existing:
        raise HTTPException(status_code=400, detail=f"Page with path '{request.path}' already exists")

    # Get next order
    max_order = db.query(WebsitePage).filter(
        WebsitePage.website_id == website_id
    ).count()

    # Generate IDs for sections if not provided
    sections = []
    for section in request.sections:
        section_dict = section.dict()
        if not section_dict.get("id"):
            section_dict["id"] = generate_section_id(section_dict["type"])
        sections.append(section_dict)

    page = WebsitePage(
        website_id=website_id,
        name=request.name,
        path=request.path,
        order=max_order,
        sections=sections,
        seo_meta=request.seo_meta.dict() if request.seo_meta else {},
        show_in_nav=request.show_in_nav
    )
    db.add(page)
    db.commit()
    db.refresh(page)

    # Update website timestamp
    website.updated_at = datetime.utcnow()
    db.commit()

    return PageResponse(
        id=page.id,
        website_id=page.website_id,
        name=page.name,
        path=page.path,
        order=page.order,
        sections=page.sections or [],
        seo_meta=page.seo_meta,
        show_in_nav=page.show_in_nav,
        created_at=page.created_at,
        updated_at=page.updated_at
    )


@router.put("/{website_id}/pages/{page_id}", response_model=PageResponse)
async def update_page(
    website_id: int,
    page_id: int,
    request: UpdatePageRequest,
    current_user: User = Depends(get_current_clearpath_employee),
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context)
):
    """Update a page's content and settings"""
    website = db.query(Website).filter(
        Website.id == website_id,
        Website.user_id == current_user.id
    ).first()

    if not website:
        raise HTTPException(status_code=404, detail="Website not found")

    page = db.query(WebsitePage).filter(
        WebsitePage.id == page_id,
        WebsitePage.website_id == website_id
    ).first()

    if not page:
        raise HTTPException(status_code=404, detail="Page not found")

    if request.name is not None:
        page.name = request.name
    if request.path is not None:
        # Check for duplicate path
        existing = db.query(WebsitePage).filter(
            WebsitePage.website_id == website_id,
            WebsitePage.path == request.path,
            WebsitePage.id != page_id
        ).first()
        if existing:
            raise HTTPException(status_code=400, detail=f"Page with path '{request.path}' already exists")
        page.path = request.path
    if request.sections is not None:
        sections = []
        for section in request.sections:
            section_dict = section.dict()
            if not section_dict.get("id"):
                section_dict["id"] = generate_section_id(section_dict["type"])
            sections.append(section_dict)
        page.sections = sections
    if request.seo_meta is not None:
        page.seo_meta = request.seo_meta.dict()
    if request.show_in_nav is not None:
        page.show_in_nav = request.show_in_nav
    if request.order is not None:
        page.order = request.order

    page.updated_at = datetime.utcnow()
    website.updated_at = datetime.utcnow()
    db.flush()
    db.commit()
    db.refresh(page)

    return PageResponse(
        id=page.id,
        website_id=page.website_id,
        name=page.name,
        path=page.path,
        order=page.order,
        sections=page.sections or [],
        seo_meta=page.seo_meta,
        show_in_nav=page.show_in_nav,
        created_at=page.created_at,
        updated_at=page.updated_at
    )


@router.delete("/{website_id}/pages/{page_id}")
async def delete_page(
    website_id: int,
    page_id: int,
    current_user: User = Depends(get_current_clearpath_employee),
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context)
):
    """Delete a page from a website"""
    website = db.query(Website).filter(
        Website.id == website_id,
        Website.user_id == current_user.id
    ).first()

    if not website:
        raise HTTPException(status_code=404, detail="Website not found")

    page = db.query(WebsitePage).filter(
        WebsitePage.id == page_id,
        WebsitePage.website_id == website_id
    ).first()

    if not page:
        raise HTTPException(status_code=404, detail="Page not found")

    db.delete(page)
    website.updated_at = datetime.utcnow()
    db.commit()

    return {"message": "Page deleted successfully"}


@router.post("/{website_id}/pages/reorder")
async def reorder_pages(
    website_id: int,
    page_ids: List[int],
    current_user: User = Depends(get_current_clearpath_employee),
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context)
):
    """Reorder pages by providing ordered list of page IDs"""
    website = db.query(Website).filter(
        Website.id == website_id,
        Website.user_id == current_user.id
    ).first()

    if not website:
        raise HTTPException(status_code=404, detail="Website not found")

    for idx, page_id in enumerate(page_ids):
        page = db.query(WebsitePage).filter(
            WebsitePage.id == page_id,
            WebsitePage.website_id == website_id
        ).first()
        if page:
            page.order = idx

    website.updated_at = datetime.utcnow()
    db.commit()

    return {"message": "Pages reordered successfully"}


# =============================================================================
# SECTION HELPERS
# =============================================================================

@router.post("/{website_id}/pages/{page_id}/sections")
async def add_section(
    website_id: int,
    page_id: int,
    section: SectionConfig,
    position: Optional[int] = Query(None, description="Position to insert at (default: end)"),
    current_user: User = Depends(get_current_clearpath_employee),
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context)
):
    """Add a section to a page"""
    website = db.query(Website).filter(
        Website.id == website_id,
        Website.user_id == current_user.id
    ).first()

    if not website:
        raise HTTPException(status_code=404, detail="Website not found")

    page = db.query(WebsitePage).filter(
        WebsitePage.id == page_id,
        WebsitePage.website_id == website_id
    ).first()

    if not page:
        raise HTTPException(status_code=404, detail="Page not found")

    section_dict = section.dict()
    if not section_dict.get("id"):
        section_dict["id"] = generate_section_id(section_dict["type"])

    sections = page.sections or []
    if position is not None and 0 <= position < len(sections):
        sections.insert(position, section_dict)
    else:
        sections.append(section_dict)

    page.sections = sections
    page.updated_at = datetime.utcnow()
    website.updated_at = datetime.utcnow()
    db.commit()

    return {"message": "Section added", "section_id": section_dict["id"]}


@router.delete("/{website_id}/pages/{page_id}/sections/{section_id}")
async def remove_section(
    website_id: int,
    page_id: int,
    section_id: str,
    current_user: User = Depends(get_current_clearpath_employee),
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context)
):
    """Remove a section from a page"""
    website = db.query(Website).filter(
        Website.id == website_id,
        Website.user_id == current_user.id
    ).first()

    if not website:
        raise HTTPException(status_code=404, detail="Website not found")

    page = db.query(WebsitePage).filter(
        WebsitePage.id == page_id,
        WebsitePage.website_id == website_id
    ).first()

    if not page:
        raise HTTPException(status_code=404, detail="Page not found")

    sections = page.sections or []
    page.sections = [s for s in sections if s.get("id") != section_id]
    page.updated_at = datetime.utcnow()
    website.updated_at = datetime.utcnow()
    db.commit()

    return {"message": "Section removed"}


# =============================================================================
# STATS
# =============================================================================

@router.get("/stats/summary")
async def get_website_stats(
    current_user: User = Depends(get_current_clearpath_employee),
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context)
):
    """Get summary statistics for the user's websites"""
    stats_q = db.query(Website).filter(Website.user_id == current_user.id)
    stats_q = apply_org_filter(stats_q, Website, ctx.org_id)
    total_websites = stats_q.count()
    draft_websites = db.query(Website).filter(
        Website.user_id == current_user.id,
        Website.status == "draft"
    ).count()
    published_websites = db.query(Website).filter(
        Website.user_id == current_user.id,
        Website.status == "published"
    ).count()

    # Count total pages across all websites
    total_pages = db.query(WebsitePage).join(Website).filter(
        Website.user_id == current_user.id
    ).count()

    # Count total assets
    total_assets = db.query(WebsiteAsset).join(Website).filter(
        Website.user_id == current_user.id
    ).count()

    # Count successful deployments
    total_deployments = db.query(WebsiteDeployment).join(Website).filter(
        Website.user_id == current_user.id,
        WebsiteDeployment.status == "live"
    ).count()

    return {
        "total_websites": total_websites,
        "draft_websites": draft_websites,
        "published_websites": published_websites,
        "total_pages": total_pages,
        "total_assets": total_assets,
        "total_deployments": total_deployments
    }
