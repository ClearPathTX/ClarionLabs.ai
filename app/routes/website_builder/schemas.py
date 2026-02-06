"""
Website Builder Pydantic Schemas

All request/response models for the Website Builder API.
"""
from datetime import datetime
from typing import List, Optional, Dict, Any

from pydantic import BaseModel, Field


# =============================================================================
# CORE SCHEMAS
# =============================================================================

class SectionConfig(BaseModel):
    """Configuration for a page section"""
    type: str
    id: str
    content: Dict[str, Any] = {}
    settings: Dict[str, Any] = {}


class SeoMeta(BaseModel):
    """SEO metadata for a page"""
    title: Optional[str] = None
    description: Optional[str] = None
    og_image: Optional[str] = None


class ThemeConfig(BaseModel):
    """Theme configuration for a website"""
    primaryColor: str = "#84cc16"
    secondaryColor: str = "#f59e0b"
    fontFamily: str = "Inter"
    borderRadius: str = "12px"
    daisyTheme: str = "light"  # DaisyUI theme name

    class Config:
        extra = "allow"  # Allow additional fields for future extensibility


# =============================================================================
# REQUEST SCHEMAS
# =============================================================================

class CreateWebsiteRequest(BaseModel):
    """Request to create a new website"""
    name: str = Field(..., min_length=1, max_length=255)
    description: Optional[str] = None
    template_id: Optional[str] = Field(default="blank", description="Template to use: blank, marketing, business, portfolio, restaurant, coming-soon")


class UpdateWebsiteRequest(BaseModel):
    """Request to update a website"""
    name: Optional[str] = Field(None, min_length=1, max_length=255)
    description: Optional[str] = None
    theme_config: Optional[ThemeConfig] = None
    status: Optional[str] = Field(None, description="draft, published, archived")


class CreatePageRequest(BaseModel):
    """Request to create a new page"""
    name: str = Field(..., min_length=1, max_length=255)
    path: str = Field(..., min_length=1, max_length=255)
    sections: List[SectionConfig] = []
    seo_meta: Optional[SeoMeta] = None
    show_in_nav: bool = True


class UpdatePageRequest(BaseModel):
    """Request to update a page"""
    name: Optional[str] = Field(None, min_length=1, max_length=255)
    path: Optional[str] = Field(None, min_length=1, max_length=255)
    sections: Optional[List[SectionConfig]] = None
    seo_meta: Optional[SeoMeta] = None
    show_in_nav: Optional[bool] = None
    order: Optional[int] = None


class ImageSearchRequest(BaseModel):
    """Request to search for images"""
    query: str = Field(..., min_length=1, max_length=255)
    source: str = Field(default="unsplash", description="Image source: unsplash or freepik")
    page: int = Field(default=1, ge=1)
    per_page: int = Field(default=20, ge=1, le=50)


class AddImageAssetRequest(BaseModel):
    """Request to add an image as a website asset"""
    url: str = Field(..., description="URL of the image to download")
    source: str = Field(default="url", description="Image source identifier")
    source_id: Optional[str] = Field(None, description="ID from the source (unsplash/freepik)")
    alt_text: Optional[str] = None
    attribution: Optional[str] = None


class GeneratePreviewRequest(BaseModel):
    """Request to generate preview HTML for a section"""
    section_type: str
    content: Dict[str, Any]


class GenerateCodeRequest(BaseModel):
    """Request to generate code for website/page"""
    format: str = Field(default="nextjs", description="Output format: nextjs, html")


class DeployRequest(BaseModel):
    """Request to deploy a website"""
    repo_name: Optional[str] = Field(None, description="Custom repo name (defaults to website name)")
    private: bool = Field(default=True, description="Make the repo private")


# =============================================================================
# RESPONSE SCHEMAS
# =============================================================================

class PageResponse(BaseModel):
    """Response model for a page"""
    id: int
    website_id: int
    name: str
    path: str
    order: int
    sections: List[Dict[str, Any]]
    seo_meta: Optional[Dict[str, Any]]
    show_in_nav: bool
    created_at: datetime
    updated_at: Optional[datetime]

    class Config:
        from_attributes = True


class AssetResponse(BaseModel):
    """Response model for an asset"""
    id: int
    website_id: int
    filename: str
    file_path: str
    file_size: Optional[int]
    mime_type: Optional[str]
    source: str
    original_url: Optional[str]
    attribution: Optional[str]
    alt_text: Optional[str]
    width: Optional[int]
    height: Optional[int]
    created_at: datetime

    class Config:
        from_attributes = True


class DeploymentResponse(BaseModel):
    """Response model for a deployment"""
    id: int
    website_id: int
    github_repo: Optional[str]
    github_url: Optional[str] = None
    vercel_project_id: Optional[str]
    preview_url: Optional[str]
    production_url: Optional[str]
    status: str
    error_message: Optional[str] = None
    build_logs: Optional[str] = None
    created_at: datetime
    deployed_at: Optional[datetime]

    class Config:
        from_attributes = True


class WebsiteResponse(BaseModel):
    """Response model for a website"""
    id: int
    user_id: int
    name: str
    description: Optional[str]
    template_id: Optional[str]
    theme_config: Optional[Dict[str, Any]]
    domain: Optional[str]
    status: str
    created_at: datetime
    updated_at: Optional[datetime]
    pages: List[PageResponse] = []
    assets: List[AssetResponse] = []
    deployments: List[DeploymentResponse] = []

    class Config:
        from_attributes = True


class WebsiteSummary(BaseModel):
    """Summary of a website (without full details)"""
    id: int
    name: str
    description: Optional[str]
    template_id: Optional[str]
    status: str
    page_count: int
    created_at: datetime
    updated_at: Optional[datetime]
    latest_deployment_url: Optional[str]

    class Config:
        from_attributes = True


class TemplateResponse(BaseModel):
    """Response model for a template"""
    id: str
    name: str
    description: str
    page_count: int
    theme_config: Dict[str, Any]


class SectionTypeResponse(BaseModel):
    """Response model for a section type"""
    type: str
    name: str
    description: str
    category: Optional[str] = None


class SectionCategoryResponse(BaseModel):
    """Response model for a section category"""
    id: str
    name: str
    order: int
