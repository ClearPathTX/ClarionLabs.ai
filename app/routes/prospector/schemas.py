"""
Prospector API - Pydantic Schemas

All request/response models for the Lead Prospector API.
"""
from datetime import datetime
from typing import List, Optional, Dict, Any

from pydantic import BaseModel, Field


# =============================================================================
# SEARCH MODELS
# =============================================================================

class SearchRequest(BaseModel):
    """Request model for prospector search"""
    location: str = Field(..., description="City name, address, or 'lat,lng' coordinates")
    business_type: Optional[str] = Field(default=None, description="Type of business (e.g., 'chiropractor', 'dentist'). Leave empty for all businesses.")
    radius_km: float = Field(default=10, ge=1, le=50, description="Search radius in kilometers")
    keyword: Optional[str] = Field(default=None, description="Additional keyword filter")
    search_name: Optional[str] = Field(default=None, description="Optional name for this search")
    max_results: int = Field(default=60, ge=10, le=100, description="Maximum results to fetch")


class EnhancedSearchRequest(BaseModel):
    """Request model for enhanced prospector search with grid and keyword variations"""
    location: str = Field(..., description="City name, address, or 'lat,lng' coordinates")
    business_type: Optional[str] = Field(default=None, description="Type of business (e.g., 'chiropractor', 'dentist')")
    radius_km: float = Field(default=10, ge=1, le=100, description="Search radius in kilometers (larger areas supported)")
    keyword: Optional[str] = Field(default=None, description="Additional keyword filter")
    search_name: Optional[str] = Field(default=None, description="Optional name for this search")

    # Enhanced options
    use_grid_search: bool = Field(default=True, description="Divide area into grid for more comprehensive coverage")
    grid_cell_km: float = Field(default=5, ge=2, le=20, description="Size of each grid cell in km (smaller = more thorough)")
    use_keyword_variations: bool = Field(default=True, description="Search with multiple related keywords")
    custom_keywords: Optional[List[str]] = Field(default=None, description="Custom list of keywords to search")


class ProspectResponse(BaseModel):
    """Response model for a single prospect"""
    id: int
    place_id: str
    name: str
    formatted_address: Optional[str]
    phone: Optional[str]
    website: Optional[str]
    has_website: bool
    latitude: Optional[float]
    longitude: Optional[float]
    business_status: Optional[str]
    rating: Optional[float]
    user_ratings_total: Optional[int]
    types: Optional[List[str]]
    lead_status: str
    notes: Optional[str]
    is_saved: bool = False
    saved_at: Optional[datetime] = None
    created_at: datetime

    class Config:
        from_attributes = True


class SearchResponse(BaseModel):
    """Response model for a search session"""
    id: int
    search_name: Optional[str]
    location: str
    latitude: Optional[float]
    longitude: Optional[float]
    radius_meters: int
    business_type: str
    keyword: Optional[str]
    total_found: int
    no_website_count: int
    created_at: datetime
    prospects: List[ProspectResponse] = []

    class Config:
        from_attributes = True


class SearchSummary(BaseModel):
    """Summary of a search (without full prospect list)"""
    id: int
    search_name: Optional[str]
    location: str
    business_type: str
    total_found: int
    no_website_count: int
    created_at: datetime

    class Config:
        from_attributes = True


class UpdateProspectRequest(BaseModel):
    """Request model for updating a prospect"""
    lead_status: Optional[str] = Field(None, description="new, contacted, qualified, converted, not_interested")
    notes: Optional[str] = None


class ProspectorStats(BaseModel):
    """Overall prospector statistics"""
    total_searches: int
    total_prospects: int
    no_website_prospects: int
    converted_prospects: int
    contacted_prospects: int


class EnhancedSearchResponse(BaseModel):
    """Response model for enhanced search with metadata"""
    id: int
    search_name: Optional[str]
    location: str
    latitude: Optional[float]
    longitude: Optional[float]
    radius_meters: int
    business_type: str
    keyword: Optional[str]
    total_found: int
    no_website_count: int
    created_at: datetime
    prospects: List[ProspectResponse] = []

    # Enhanced search metadata
    grid_cells_searched: int = 0
    keywords_searched: List[str] = []
    duplicates_removed: int = 0
    api_calls_made: int = 0

    class Config:
        from_attributes = True


class EnhancedSearchProgress(BaseModel):
    """Progress update for enhanced search"""
    status: str
    grid_cells_total: int
    grid_cells_completed: int
    keywords_total: int
    keywords_completed: int
    prospects_found: int
    duplicates_removed: int


# =============================================================================
# CRM INTEGRATION MODELS
# =============================================================================

class SaveToCRMRequest(BaseModel):
    """Request model for saving prospects to CRM"""
    prospect_ids: List[int] = Field(..., description="List of prospect IDs to save to CRM")


class SavedLeadResponse(BaseModel):
    """Response for a saved CRM lead"""
    id: int
    lead_id: str
    business_name: str
    phone: Optional[str]
    address: Optional[str]
    lead_source: str
    status: str
    prospect_id: int


class SaveToCRMResponse(BaseModel):
    """Response for save to CRM operation"""
    success: bool
    saved_count: int
    skipped_count: int
    message: str
    saved_leads: List[SavedLeadResponse]


# =============================================================================
# SAVED LEADS / BOOKMARK MODELS
# =============================================================================

class ToggleSavedRequest(BaseModel):
    """Request model for toggling saved status"""
    prospect_ids: List[int] = Field(..., description="List of prospect IDs to toggle saved status")
    is_saved: bool = Field(..., description="True to save, False to unsave")


class ToggleSavedResponse(BaseModel):
    """Response for toggle saved operation"""
    success: bool
    updated_count: int
    message: str


# =============================================================================
# WEBSITE LEADS MODELS
# =============================================================================

class WebsiteContactResponse(BaseModel):
    """Response model for website contact submissions"""
    id: int
    name: str
    email: str
    phone: Optional[str]
    message: Optional[str]
    created_at: datetime

    class Config:
        from_attributes = True


class WebsiteAssessmentResponse(BaseModel):
    """Response model for website assessment submissions"""
    id: int
    service_type: str
    answers: Dict[str, Any]
    contact_name: str
    contact_email: str
    contact_phone: Optional[str]
    contact_company: Optional[str]
    notes: Optional[str]
    created_at: datetime

    class Config:
        from_attributes = True


class WebsiteLeadsStats(BaseModel):
    """Statistics for website leads dashboard"""
    total_contacts: int
    total_assessments: int
    contacts_today: int
    assessments_today: int
    contacts_this_week: int
    assessments_this_week: int
    service_type_breakdown: Dict[str, int]


class ImportWebsiteLeadRequest(BaseModel):
    contact_id: Optional[int] = None
    assessment_id: Optional[int] = None


class ImportWebsiteLeadResponse(BaseModel):
    success: bool
    message: str
    prospect_id: Optional[int] = None


class CreateCustomLeadRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=500)
    phone: Optional[str] = Field(None, max_length=50)
    email: Optional[str] = Field(None, max_length=255)
    company: Optional[str] = Field(None, max_length=500)
    address: Optional[str] = Field(None, max_length=1000)
    website: Optional[str] = Field(None, max_length=1000)
    notes: Optional[str] = None
    lead_status: Optional[str] = Field(default='new')


class CreateCustomLeadResponse(BaseModel):
    success: bool
    message: str
    prospect_id: Optional[int] = None


# =============================================================================
# MY LEADS PAGINATED MODELS
# =============================================================================

class MyLeadsRequest(BaseModel):
    """Request model for fetching My Leads with server-side pagination and filtering"""
    page: int = Field(default=1, ge=1)
    page_size: int = Field(default=50, ge=10, le=200)
    search: Optional[str] = Field(default=None, description="Search by name, phone, email, address")
    status_filter: Optional[str] = Field(default=None, description="Filter by lead status")
    website_filter: Optional[str] = Field(default=None, description="all, has_website, no_website")
    rating_filter: Optional[str] = Field(default=None, description="all, rated, unrated, 4+, 3+")
    folder_id: Optional[int] = Field(default=None, description="Filter by folder ID")
    sort_field: str = Field(default="saved_at", description="name, rating, lead_status, saved_at")
    sort_order: str = Field(default="desc", description="asc or desc")


class MyLeadsResponse(BaseModel):
    """Response model with pagination info"""
    prospects: List[ProspectResponse]
    total_count: int
    page: int
    page_size: int
    total_pages: int
    has_next: bool
    has_prev: bool


# =============================================================================
# BULK ACTION MODELS
# =============================================================================

class BulkStatusUpdateRequest(BaseModel):
    """Request for bulk status update"""
    prospect_ids: List[int]
    new_status: str = Field(..., description="new, contacted, qualified, converted, not_interested")


class BulkStatusUpdateResponse(BaseModel):
    success: bool
    updated_count: int
    message: str


class BulkDeleteRequest(BaseModel):
    """Request for bulk delete (unsave) leads"""
    prospect_ids: List[int]


class BulkDeleteResponse(BaseModel):
    success: bool
    deleted_count: int
    message: str


class BulkExportRequest(BaseModel):
    """Request for bulk export"""
    prospect_ids: Optional[List[int]] = None  # If None, export all
    include_columns: Optional[List[str]] = None  # Custom columns to include


# =============================================================================
# DEDUPLICATION MODELS
# =============================================================================

class DuplicateCheckRequest(BaseModel):
    """Request for checking duplicates"""
    name: Optional[str] = None
    phone: Optional[str] = None
    email: Optional[str] = None


class DuplicateMatch(BaseModel):
    id: int
    name: str
    phone: Optional[str]
    email: Optional[str]
    match_reason: str
    confidence: str  # high, medium, low


class DuplicateCheckResponse(BaseModel):
    has_duplicates: bool
    duplicates: List[DuplicateMatch]
    message: str


# =============================================================================
# CUSTOM COLUMN MODELS
# =============================================================================

class CustomColumnCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=100)


class CustomColumnResponse(BaseModel):
    id: int
    name: str
    column_order: int
    created_at: datetime


class CustomColumnValueUpdate(BaseModel):
    prospect_id: int
    value: str


class CustomColumnValueResponse(BaseModel):
    column_id: int
    prospect_id: int
    value: str


class CustomColumnsWithValuesResponse(BaseModel):
    columns: List[CustomColumnResponse]
    values: Dict[str, Dict[str, str]]  # { prospectId: { columnId: value } }


# =============================================================================
# FOLDER MODELS
# =============================================================================

class FolderCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=100)
    color: str = Field(default="gray")


class FolderUpdate(BaseModel):
    name: Optional[str] = Field(None, min_length=1, max_length=100)
    color: Optional[str] = None


class FolderResponse(BaseModel):
    id: int
    name: str
    color: str
    folder_order: int
    prospect_count: int
    created_at: datetime


class FolderWithProspectsResponse(BaseModel):
    id: int
    name: str
    color: str
    folder_order: int
    created_at: datetime
    prospect_ids: List[int]


class FoldersListResponse(BaseModel):
    folders: List[FolderResponse]


class AssignToFolderRequest(BaseModel):
    prospect_ids: List[int]
    folder_id: int


class RemoveFromFolderRequest(BaseModel):
    prospect_ids: List[int]
    folder_id: int
