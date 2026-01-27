"""
Lead Prospector API - Find businesses without websites using Google Places API

Enhanced with:
- Grid search: Divide large areas into smaller zones for more comprehensive coverage
- Keyword variations: Search with multiple related terms
- Merge & dedupe: Combine results and remove duplicates by place_id
"""
import asyncio
import csv
import io
import math
from datetime import datetime
from typing import List, Optional, Set, Dict, Any, Tuple

import httpx
from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import StreamingResponse
from loguru import logger
from pydantic import BaseModel, Field
from sqlalchemy import func, desc, or_
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.security import get_current_user, get_current_organization, OrganizationContext
from app.db.session import get_app_db, set_rls_context
from app.models.sqlalchemy_models import User, ProspectorSearch, Prospect, WebsiteContact, WebsiteAssessment, ProspectorCustomColumn, ProspectorCustomColumnValue, ProspectorFolder, ProspectorFolderAssignment

router = APIRouter(prefix="/prospector", tags=["Lead Prospector"])

# Common keyword variations for business types
KEYWORD_VARIATIONS = {
    "dentist": ["dentist", "dental office", "dental clinic", "dental care", "family dentist"],
    "chiropractor": ["chiropractor", "chiropractic", "spine clinic", "back pain specialist"],
    "lawyer": ["lawyer", "attorney", "law firm", "legal services", "law office"],
    "plumber": ["plumber", "plumbing", "plumbing services", "pipe repair"],
    "electrician": ["electrician", "electrical contractor", "electrical services"],
    "restaurant": ["restaurant", "dining", "eatery", "cafe", "bistro"],
    "salon": ["salon", "hair salon", "beauty salon", "barbershop", "hair stylist"],
    "gym": ["gym", "fitness center", "fitness gym", "health club", "workout"],
    "mechanic": ["mechanic", "auto repair", "car repair", "automotive service"],
    "accountant": ["accountant", "accounting", "CPA", "tax services", "bookkeeper"],
    "realtor": ["realtor", "real estate agent", "real estate", "property agent"],
    "contractor": ["contractor", "general contractor", "construction", "home improvement"],
    "landscaper": ["landscaper", "landscaping", "lawn care", "yard service"],
    "veterinarian": ["veterinarian", "vet", "animal hospital", "pet clinic"],
    "therapist": ["therapist", "counselor", "mental health", "psychologist"],
}

# Google Places API endpoints
PLACES_NEARBY_URL = "https://maps.googleapis.com/maps/api/place/nearbysearch/json"
PLACES_DETAILS_URL = "https://maps.googleapis.com/maps/api/place/details/json"
GEOCODE_URL = "https://maps.googleapis.com/maps/api/geocode/json"


# =============================================================================
# PYDANTIC MODELS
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
# HELPER FUNCTIONS
# =============================================================================

def generate_grid_points(center_lat: float, center_lng: float, radius_km: float, cell_size_km: float) -> List[Tuple[float, float]]:
    """
    Generate a grid of points covering a circular area.
    Returns list of (lat, lng) tuples for each grid cell center.
    """
    # Earth's radius in km
    EARTH_RADIUS = 6371

    # Convert km to degrees (approximate)
    lat_degree_km = 111.0  # 1 degree latitude ≈ 111 km
    lng_degree_km = 111.0 * math.cos(math.radians(center_lat))  # varies by latitude

    # Calculate grid dimensions
    lat_range = radius_km / lat_degree_km
    lng_range = radius_km / lng_degree_km

    # Calculate number of cells needed
    lat_step = cell_size_km / lat_degree_km
    lng_step = cell_size_km / lng_degree_km

    grid_points = []

    # Generate grid points
    lat = center_lat - lat_range
    while lat <= center_lat + lat_range:
        lng = center_lng - lng_range
        while lng <= center_lng + lng_range:
            # Check if point is within the circular radius
            dist_lat = (lat - center_lat) * lat_degree_km
            dist_lng = (lng - center_lng) * lng_degree_km
            distance = math.sqrt(dist_lat**2 + dist_lng**2)

            if distance <= radius_km:
                grid_points.append((lat, lng))

            lng += lng_step
        lat += lat_step

    # Always include center point
    if (center_lat, center_lng) not in grid_points:
        grid_points.insert(0, (center_lat, center_lng))

    return grid_points


def get_keyword_variations(business_type: str, custom_keywords: Optional[List[str]] = None) -> List[str]:
    """
    Get keyword variations for a business type.
    Returns list of keywords to search.
    """
    if custom_keywords:
        return custom_keywords

    if not business_type:
        return ["business"]

    # Normalize business type
    normalized = business_type.lower().strip()

    # Check for exact match in variations
    if normalized in KEYWORD_VARIATIONS:
        return KEYWORD_VARIATIONS[normalized]

    # Check for partial match
    for key, variations in KEYWORD_VARIATIONS.items():
        if key in normalized or normalized in key:
            return variations

    # Default: return the original plus a generic variation
    return [business_type, f"{business_type} services", f"{business_type} near me"]


async def geocode_location(location: str) -> Tuple[float, float]:
    """Convert location string to lat/lng coordinates"""
    # Check if already coordinates
    if "," in location:
        try:
            parts = location.split(",")
            lat = float(parts[0].strip())
            lng = float(parts[1].strip())
            if -90 <= lat <= 90 and -180 <= lng <= 180:
                return lat, lng
        except ValueError:
            pass

    # Geocode the location
    async with httpx.AsyncClient() as client:
        response = await client.get(
            GEOCODE_URL,
            params={
                "address": location,
                "key": settings.GOOGLE_PLACES_API_KEY
            }
        )
        data = response.json()

        if data["status"] != "OK" or not data.get("results"):
            raise HTTPException(
                status_code=400,
                detail=f"Could not geocode location: {location}"
            )

        geometry = data["results"][0]["geometry"]["location"]
        return geometry["lat"], geometry["lng"]


async def search_nearby_places(
    lat: float,
    lng: float,
    radius_meters: int,
    keyword: str,
    page_token: Optional[str] = None
) -> dict:
    """Search for nearby places using Google Places API"""
    params = {
        "location": f"{lat},{lng}",
        "radius": radius_meters,
        "keyword": keyword,
        "key": settings.GOOGLE_PLACES_API_KEY
    }

    if page_token:
        params["pagetoken"] = page_token

    async with httpx.AsyncClient() as client:
        response = await client.get(PLACES_NEARBY_URL, params=params)
        return response.json()


async def get_place_details(place_id: str) -> dict:
    """Get detailed information about a place"""
    fields = "name,formatted_address,formatted_phone_number,website,rating,user_ratings_total,business_status,geometry,types"

    async with httpx.AsyncClient() as client:
        response = await client.get(
            PLACES_DETAILS_URL,
            params={
                "place_id": place_id,
                "fields": fields,
                "key": settings.GOOGLE_PLACES_API_KEY
            }
        )
        return response.json()


# =============================================================================
# API ENDPOINTS
# =============================================================================

@router.post("/search", response_model=SearchResponse)
async def run_prospector_search(
    request: SearchRequest,
    org: OrganizationContext = Depends(get_current_organization),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_app_db)
):
    """
    Run a lead prospector search to find businesses without websites.

    This endpoint:
    1. Geocodes the location to coordinates
    2. Searches Google Places for businesses matching the criteria
    3. Gets details for each place to check for website
    4. Saves results to database
    5. Returns businesses sorted by has_website (no website first)
    """
    set_rls_context(db, org.organization_id, org.is_platform_superadmin)
    if not settings.GOOGLE_PLACES_API_KEY:
        raise HTTPException(
            status_code=500,
            detail="Google Places API key not configured"
        )

    business_type_display = request.business_type or "all businesses"
    logger.info(f"Starting prospector search: {request.location} - {business_type_display}")

    # Geocode location
    try:
        lat, lng = await geocode_location(request.location)
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Geocoding error: {e}")
        raise HTTPException(status_code=400, detail=f"Could not geocode location: {request.location}")

    radius_meters = int(request.radius_km * 1000)

    # Build search keyword - if no business_type, use "business" as a general term
    if request.business_type:
        search_keyword = request.business_type
        if request.keyword:
            search_keyword = f"{request.business_type} {request.keyword}"
    else:
        # General search - use keyword if provided, otherwise search for "business"
        search_keyword = request.keyword if request.keyword else "business"

    # Create search record
    search_record = ProspectorSearch(
        user_id=current_user.id,
        search_name=request.search_name,
        location=request.location,
        latitude=lat,
        longitude=lng,
        radius_meters=radius_meters,
        business_type=request.business_type or "all",
        keyword=request.keyword,
        total_found=0,
        no_website_count=0
    )
    db.add(search_record)
    db.commit()
    db.refresh(search_record)

    # Collect all places (with pagination)
    all_places = []
    page_token = None
    pages_fetched = 0
    max_pages = 3  # Google returns up to 60 results (20 per page)

    while pages_fetched < max_pages:
        try:
            # Need to wait 2 seconds before using next_page_token
            if page_token:
                import asyncio
                await asyncio.sleep(2)

            result = await search_nearby_places(lat, lng, radius_meters, search_keyword, page_token)

            if result["status"] not in ["OK", "ZERO_RESULTS"]:
                logger.warning(f"Places API error: {result.get('status')} - {result.get('error_message', '')}")
                break

            places = result.get("results", [])
            all_places.extend(places)

            page_token = result.get("next_page_token")
            pages_fetched += 1

            if not page_token or len(all_places) >= request.max_results:
                break

        except Exception as e:
            logger.error(f"Error fetching places: {e}")
            break

    logger.info(f"Found {len(all_places)} places in search")

    # Get details for each place and save to database
    prospects = []
    no_website_count = 0

    for place in all_places[:request.max_results]:
        try:
            place_id = place["place_id"]

            # Check if already exists in this search
            existing = db.query(Prospect).filter(
                Prospect.search_id == search_record.id,
                Prospect.place_id == place_id
            ).first()

            if existing:
                continue

            # Get place details
            details_result = await get_place_details(place_id)

            if details_result["status"] != "OK":
                continue

            details = details_result["result"]
            website = details.get("website")
            has_website = bool(website)

            if not has_website:
                no_website_count += 1

            # Get coordinates from details or original result
            geometry = details.get("geometry", {}).get("location", {})
            place_lat = geometry.get("lat") or place.get("geometry", {}).get("location", {}).get("lat")
            place_lng = geometry.get("lng") or place.get("geometry", {}).get("location", {}).get("lng")

            # Create prospect record
            prospect = Prospect(
                search_id=search_record.id,
                place_id=place_id,
                name=details.get("name", place.get("name", "Unknown")),
                formatted_address=details.get("formatted_address"),
                phone=details.get("formatted_phone_number"),
                website=website,
                has_website=has_website,
                latitude=place_lat,
                longitude=place_lng,
                business_status=details.get("business_status"),
                rating=details.get("rating"),
                user_ratings_total=details.get("user_ratings_total"),
                types=details.get("types"),
                lead_status="new"
            )
            db.add(prospect)
            prospects.append(prospect)

        except Exception as e:
            logger.error(f"Error processing place {place.get('name', 'unknown')}: {e}")
            continue

    # Update search record with counts
    search_record.total_found = len(prospects)
    search_record.no_website_count = no_website_count
    db.commit()

    # Refresh all prospects to get IDs
    for prospect in prospects:
        db.refresh(prospect)

    # Sort: no website first, then by rating
    prospects.sort(key=lambda p: (p.has_website, -(p.rating or 0)))

    logger.info(f"Search complete: {len(prospects)} total, {no_website_count} without websites")

    return SearchResponse(
        id=search_record.id,
        search_name=search_record.search_name,
        location=search_record.location,
        latitude=search_record.latitude,
        longitude=search_record.longitude,
        radius_meters=search_record.radius_meters,
        business_type=search_record.business_type,
        keyword=search_record.keyword,
        total_found=search_record.total_found,
        no_website_count=search_record.no_website_count,
        created_at=search_record.created_at,
        prospects=[ProspectResponse(
            id=p.id,
            place_id=p.place_id,
            name=p.name,
            formatted_address=p.formatted_address,
            phone=p.phone,
            website=p.website,
            has_website=p.has_website,
            latitude=p.latitude,
            longitude=p.longitude,
            business_status=p.business_status,
            rating=p.rating,
            user_ratings_total=p.user_ratings_total,
            types=p.types,
            lead_status=p.lead_status,
            notes=p.notes,
            is_saved=p.is_saved or False,
            saved_at=p.saved_at,
            created_at=p.created_at
        ) for p in prospects]
    )


@router.get("/searches", response_model=List[SearchSummary])
async def list_searches(
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    org: OrganizationContext = Depends(get_current_organization),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_app_db)
):
    """List all prospector searches for the current user"""
    set_rls_context(db, org.organization_id, org.is_platform_superadmin)
    searches = db.query(ProspectorSearch).filter(
        ProspectorSearch.user_id == current_user.id
    ).order_by(desc(ProspectorSearch.created_at)).offset(offset).limit(limit).all()

    return [SearchSummary(
        id=s.id,
        search_name=s.search_name,
        location=s.location,
        business_type=s.business_type,
        total_found=s.total_found,
        no_website_count=s.no_website_count,
        created_at=s.created_at
    ) for s in searches]


@router.get("/searches/{search_id}", response_model=SearchResponse)
async def get_search(
    search_id: int,
    filter_no_website: bool = Query(default=False, description="Only return prospects without websites"),
    org: OrganizationContext = Depends(get_current_organization),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_app_db)
):
    """Get a specific search with all prospects"""
    set_rls_context(db, org.organization_id, org.is_platform_superadmin)
    search = db.query(ProspectorSearch).filter(
        ProspectorSearch.id == search_id,
        ProspectorSearch.user_id == current_user.id
    ).first()

    if not search:
        raise HTTPException(status_code=404, detail="Search not found")

    # Get prospects
    query = db.query(Prospect).filter(Prospect.search_id == search_id)

    if filter_no_website:
        query = query.filter(Prospect.has_website == False)

    prospects = query.order_by(Prospect.has_website, desc(Prospect.rating)).all()

    return SearchResponse(
        id=search.id,
        search_name=search.search_name,
        location=search.location,
        latitude=search.latitude,
        longitude=search.longitude,
        radius_meters=search.radius_meters,
        business_type=search.business_type,
        keyword=search.keyword,
        total_found=search.total_found,
        no_website_count=search.no_website_count,
        created_at=search.created_at,
        prospects=[ProspectResponse(
            id=p.id,
            place_id=p.place_id,
            name=p.name,
            formatted_address=p.formatted_address,
            phone=p.phone,
            website=p.website,
            has_website=p.has_website,
            latitude=p.latitude,
            longitude=p.longitude,
            business_status=p.business_status,
            rating=p.rating,
            user_ratings_total=p.user_ratings_total,
            types=p.types,
            lead_status=p.lead_status,
            notes=p.notes,
            is_saved=p.is_saved or False,
            saved_at=p.saved_at,
            created_at=p.created_at
        ) for p in prospects]
    )


@router.delete("/searches/{search_id}")
async def delete_search(
    search_id: int,
    org: OrganizationContext = Depends(get_current_organization),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_app_db)
):
    """Delete a search and all its prospects"""
    set_rls_context(db, org.organization_id, org.is_platform_superadmin)
    search = db.query(ProspectorSearch).filter(
        ProspectorSearch.id == search_id,
        ProspectorSearch.user_id == current_user.id
    ).first()

    if not search:
        raise HTTPException(status_code=404, detail="Search not found")

    db.delete(search)
    db.commit()

    return {"message": "Search deleted successfully"}


@router.patch("/prospects/{prospect_id}", response_model=ProspectResponse)
async def update_prospect(
    prospect_id: int,
    request: UpdateProspectRequest,
    org: OrganizationContext = Depends(get_current_organization),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_app_db)
):
    """Update a prospect's status or notes"""
    set_rls_context(db, org.organization_id, org.is_platform_superadmin)
    # Get prospect and verify ownership
    prospect = db.query(Prospect).join(ProspectorSearch).filter(
        Prospect.id == prospect_id,
        ProspectorSearch.user_id == current_user.id
    ).first()

    if not prospect:
        raise HTTPException(status_code=404, detail="Prospect not found")

    # Update fields
    if request.lead_status is not None:
        valid_statuses = ["new", "contacted", "qualified", "converted", "not_interested"]
        if request.lead_status not in valid_statuses:
            raise HTTPException(
                status_code=400,
                detail=f"Invalid status. Must be one of: {', '.join(valid_statuses)}"
            )
        prospect.lead_status = request.lead_status

        # Set timestamps
        if request.lead_status == "contacted" and not prospect.contacted_at:
            prospect.contacted_at = datetime.utcnow()
        elif request.lead_status == "converted" and not prospect.converted_at:
            prospect.converted_at = datetime.utcnow()

    if request.notes is not None:
        prospect.notes = request.notes

    prospect.updated_at = datetime.utcnow()
    db.commit()
    db.refresh(prospect)

    return ProspectResponse(
        id=prospect.id,
        place_id=prospect.place_id,
        name=prospect.name,
        formatted_address=prospect.formatted_address,
        phone=prospect.phone,
        website=prospect.website,
        has_website=prospect.has_website,
        latitude=prospect.latitude,
        longitude=prospect.longitude,
        business_status=prospect.business_status,
        rating=prospect.rating,
        user_ratings_total=prospect.user_ratings_total,
        types=prospect.types,
        lead_status=prospect.lead_status,
        notes=prospect.notes,
        is_saved=prospect.is_saved or False,
        saved_at=prospect.saved_at,
        created_at=prospect.created_at
    )


@router.get("/stats", response_model=ProspectorStats)
async def get_stats(
    org: OrganizationContext = Depends(get_current_organization),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_app_db)
):
    """Get overall prospector statistics for the current user"""
    set_rls_context(db, org.organization_id, org.is_platform_superadmin)
    # Total searches
    total_searches = db.query(func.count(ProspectorSearch.id)).filter(
        ProspectorSearch.user_id == current_user.id
    ).scalar() or 0

    # Total prospects
    total_prospects = db.query(func.count(Prospect.id)).join(ProspectorSearch).filter(
        ProspectorSearch.user_id == current_user.id
    ).scalar() or 0

    # No website prospects
    no_website_prospects = db.query(func.count(Prospect.id)).join(ProspectorSearch).filter(
        ProspectorSearch.user_id == current_user.id,
        Prospect.has_website == False
    ).scalar() or 0

    # Converted prospects
    converted_prospects = db.query(func.count(Prospect.id)).join(ProspectorSearch).filter(
        ProspectorSearch.user_id == current_user.id,
        Prospect.lead_status == "converted"
    ).scalar() or 0

    # Contacted prospects
    contacted_prospects = db.query(func.count(Prospect.id)).join(ProspectorSearch).filter(
        ProspectorSearch.user_id == current_user.id,
        Prospect.lead_status.in_(["contacted", "qualified", "converted"])
    ).scalar() or 0

    return ProspectorStats(
        total_searches=total_searches,
        total_prospects=total_prospects,
        no_website_prospects=no_website_prospects,
        converted_prospects=converted_prospects,
        contacted_prospects=contacted_prospects
    )


@router.get("/searches/{search_id}/export")
async def export_search_csv(
    search_id: int,
    filter_no_website: bool = Query(default=True, description="Only export prospects without websites"),
    org: OrganizationContext = Depends(get_current_organization),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_app_db)
):
    """Export search results as CSV"""
    set_rls_context(db, org.organization_id, org.is_platform_superadmin)
    # Verify ownership
    search = db.query(ProspectorSearch).filter(
        ProspectorSearch.id == search_id,
        ProspectorSearch.user_id == current_user.id
    ).first()

    if not search:
        raise HTTPException(status_code=404, detail="Search not found")

    # Get prospects
    query = db.query(Prospect).filter(Prospect.search_id == search_id)

    if filter_no_website:
        query = query.filter(Prospect.has_website == False)

    prospects = query.order_by(Prospect.has_website, desc(Prospect.rating)).all()

    # Create CSV
    output = io.StringIO()
    writer = csv.writer(output)

    # Header
    writer.writerow([
        "Business Name",
        "Address",
        "Phone",
        "Has Website",
        "Website",
        "Rating",
        "Reviews",
        "Business Status",
        "Lead Status",
        "Notes",
        "Google Place ID"
    ])

    # Data rows
    for p in prospects:
        writer.writerow([
            p.name,
            p.formatted_address or "",
            p.phone or "",
            "Yes" if p.has_website else "No",
            p.website or "",
            p.rating or "",
            p.user_ratings_total or "",
            p.business_status or "",
            p.lead_status,
            p.notes or "",
            p.place_id
        ])

    output.seek(0)

    # Generate filename
    safe_location = "".join(c if c.isalnum() else "_" for c in search.location)[:30]
    safe_type = "".join(c if c.isalnum() else "_" for c in search.business_type)[:20]
    filename = f"prospects_{safe_location}_{safe_type}_{search.created_at.strftime('%Y%m%d')}.csv"

    return StreamingResponse(
        iter([output.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": f"attachment; filename={filename}"}
    )


@router.get("/all-prospects", response_model=List[ProspectResponse])
async def get_all_no_website_prospects(
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    lead_status: Optional[str] = Query(default=None, description="Filter by lead status"),
    org: OrganizationContext = Depends(get_current_organization),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_app_db)
):
    """Get all prospects without websites across all searches"""
    set_rls_context(db, org.organization_id, org.is_platform_superadmin)
    query = db.query(Prospect).join(ProspectorSearch).filter(
        ProspectorSearch.user_id == current_user.id,
        Prospect.has_website == False
    )

    if lead_status:
        query = query.filter(Prospect.lead_status == lead_status)

    prospects = query.order_by(desc(Prospect.created_at)).offset(offset).limit(limit).all()

    return [ProspectResponse(
        id=p.id,
        place_id=p.place_id,
        name=p.name,
        formatted_address=p.formatted_address,
        phone=p.phone,
        website=p.website,
        has_website=p.has_website,
        latitude=p.latitude,
        longitude=p.longitude,
        business_status=p.business_status,
        rating=p.rating,
        user_ratings_total=p.user_ratings_total,
        types=p.types,
        lead_status=p.lead_status,
        notes=p.notes,
        is_saved=p.is_saved or False,
        saved_at=p.saved_at,
        created_at=p.created_at
    ) for p in prospects]


# =============================================================================
# ENHANCED SEARCH ENDPOINT
# =============================================================================

@router.post("/enhanced-search", response_model=EnhancedSearchResponse)
async def run_enhanced_prospector_search(
    request: EnhancedSearchRequest,
    org: OrganizationContext = Depends(get_current_organization),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_app_db)
):
    """
    Run an enhanced lead prospector search with grid coverage and keyword variations.

    This endpoint:
    1. Geocodes the location to coordinates
    2. Generates a grid of search points for comprehensive coverage
    3. Searches each grid cell with multiple keyword variations
    4. Merges results and removes duplicates by place_id
    5. Gets details for each unique place
    6. Saves deduplicated results to database
    7. Returns businesses sorted by has_website (no website first)

    This can find 3-10x more businesses than a standard search!
    """
    set_rls_context(db, org.organization_id, org.is_platform_superadmin)
    if not settings.GOOGLE_PLACES_API_KEY:
        raise HTTPException(
            status_code=500,
            detail="Google Places API key not configured"
        )

    business_type_display = request.business_type or "all businesses"
    logger.info(f"Starting ENHANCED prospector search: {request.location} - {business_type_display}")

    # Geocode location
    try:
        center_lat, center_lng = await geocode_location(request.location)
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Geocoding error: {e}")
        raise HTTPException(status_code=400, detail=f"Could not geocode location: {request.location}")

    radius_meters = int(request.radius_km * 1000)

    # Generate grid points
    if request.use_grid_search:
        grid_points = generate_grid_points(center_lat, center_lng, request.radius_km, request.grid_cell_km)
        cell_radius_meters = int(request.grid_cell_km * 1000 * 0.75)  # Overlap cells slightly
    else:
        grid_points = [(center_lat, center_lng)]
        cell_radius_meters = radius_meters

    # Get keyword variations
    if request.use_keyword_variations:
        keywords = get_keyword_variations(request.business_type, request.custom_keywords)
    else:
        keywords = [request.business_type or request.keyword or "business"]

    logger.info(f"Enhanced search: {len(grid_points)} grid cells × {len(keywords)} keywords = {len(grid_points) * len(keywords)} searches")

    # Create search record
    search_record = ProspectorSearch(
        user_id=current_user.id,
        search_name=request.search_name or f"Enhanced: {business_type_display} in {request.location}",
        location=request.location,
        latitude=center_lat,
        longitude=center_lng,
        radius_meters=radius_meters,
        business_type=request.business_type or "all",
        keyword=", ".join(keywords[:3]),  # Store first 3 keywords
        total_found=0,
        no_website_count=0
    )
    db.add(search_record)
    db.commit()
    db.refresh(search_record)

    # Collect all unique places (deduplication by place_id)
    seen_place_ids: Set[str] = set()
    all_places: Dict[str, dict] = {}  # place_id -> place data
    api_calls_made = 0
    duplicates_found = 0

    # Search each grid cell with each keyword
    for grid_idx, (lat, lng) in enumerate(grid_points):
        for kw_idx, keyword in enumerate(keywords):
            try:
                # Search this cell with this keyword
                page_token = None
                pages_fetched = 0
                max_pages = 2  # Limit pages per cell to manage API costs

                while pages_fetched < max_pages:
                    if page_token:
                        await asyncio.sleep(2)  # Required delay for pagination

                    result = await search_nearby_places(lat, lng, cell_radius_meters, keyword, page_token)
                    api_calls_made += 1

                    if result["status"] not in ["OK", "ZERO_RESULTS"]:
                        logger.warning(f"Places API error at grid ({lat:.4f}, {lng:.4f}): {result.get('status')}")
                        break

                    places = result.get("results", [])

                    for place in places:
                        place_id = place["place_id"]
                        if place_id in seen_place_ids:
                            duplicates_found += 1
                        else:
                            seen_place_ids.add(place_id)
                            all_places[place_id] = place

                    page_token = result.get("next_page_token")
                    pages_fetched += 1

                    if not page_token:
                        break

                # Small delay between searches to avoid rate limits
                await asyncio.sleep(0.1)

            except Exception as e:
                logger.error(f"Error searching grid cell ({lat:.4f}, {lng:.4f}) with keyword '{keyword}': {e}")
                continue

        # Log progress every 5 grid cells
        if (grid_idx + 1) % 5 == 0:
            logger.info(f"Progress: {grid_idx + 1}/{len(grid_points)} grid cells, {len(all_places)} unique places found")

    logger.info(f"Grid search complete: {len(all_places)} unique places, {duplicates_found} duplicates removed")

    # Get details for each unique place and save to database
    prospects = []
    no_website_count = 0

    for place_id, place in all_places.items():
        try:
            # Check if already exists in this search (shouldn't happen but safety check)
            existing = db.query(Prospect).filter(
                Prospect.search_id == search_record.id,
                Prospect.place_id == place_id
            ).first()

            if existing:
                continue

            # Get place details
            details_result = await get_place_details(place_id)
            api_calls_made += 1

            if details_result["status"] != "OK":
                continue

            details = details_result["result"]
            website = details.get("website")
            has_website = bool(website)

            if not has_website:
                no_website_count += 1

            # Get coordinates
            geometry = details.get("geometry", {}).get("location", {})
            place_lat = geometry.get("lat") or place.get("geometry", {}).get("location", {}).get("lat")
            place_lng = geometry.get("lng") or place.get("geometry", {}).get("location", {}).get("lng")

            # Create prospect record
            prospect = Prospect(
                search_id=search_record.id,
                place_id=place_id,
                name=details.get("name", place.get("name", "Unknown")),
                formatted_address=details.get("formatted_address"),
                phone=details.get("formatted_phone_number"),
                website=website,
                has_website=has_website,
                latitude=place_lat,
                longitude=place_lng,
                business_status=details.get("business_status"),
                rating=details.get("rating"),
                user_ratings_total=details.get("user_ratings_total"),
                types=details.get("types"),
                lead_status="new"
            )
            db.add(prospect)
            prospects.append(prospect)

            # Small delay to avoid rate limits
            if len(prospects) % 10 == 0:
                await asyncio.sleep(0.2)

        except Exception as e:
            logger.error(f"Error processing place {place.get('name', 'unknown')}: {e}")
            continue

    # Update search record with counts
    search_record.total_found = len(prospects)
    search_record.no_website_count = no_website_count
    db.commit()

    # Refresh all prospects to get IDs
    for prospect in prospects:
        db.refresh(prospect)

    # Sort: no website first, then by rating
    prospects.sort(key=lambda p: (p.has_website, -(p.rating or 0)))

    logger.info(f"Enhanced search complete: {len(prospects)} total, {no_website_count} without websites, {api_calls_made} API calls")

    return EnhancedSearchResponse(
        id=search_record.id,
        search_name=search_record.search_name,
        location=search_record.location,
        latitude=search_record.latitude,
        longitude=search_record.longitude,
        radius_meters=search_record.radius_meters,
        business_type=search_record.business_type,
        keyword=search_record.keyword,
        total_found=search_record.total_found,
        no_website_count=search_record.no_website_count,
        created_at=search_record.created_at,
        grid_cells_searched=len(grid_points),
        keywords_searched=keywords,
        duplicates_removed=duplicates_found,
        api_calls_made=api_calls_made,
        prospects=[ProspectResponse(
            id=p.id,
            place_id=p.place_id,
            name=p.name,
            formatted_address=p.formatted_address,
            phone=p.phone,
            website=p.website,
            has_website=p.has_website,
            latitude=p.latitude,
            longitude=p.longitude,
            business_status=p.business_status,
            rating=p.rating,
            user_ratings_total=p.user_ratings_total,
            types=p.types,
            lead_status=p.lead_status,
            notes=p.notes,
            is_saved=p.is_saved or False,
            saved_at=p.saved_at,
            created_at=p.created_at
        ) for p in prospects]
    )


@router.get("/keyword-variations/{business_type}")
async def get_available_keyword_variations(
    business_type: str,
    current_user: User = Depends(get_current_user)
):
    """Get available keyword variations for a business type"""
    variations = get_keyword_variations(business_type)
    return {
        "business_type": business_type,
        "variations": variations,
        "supported_types": list(KEYWORD_VARIATIONS.keys())
    }


# =============================================================================
# SAVE TO CRM ENDPOINT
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


@router.post("/save-to-crm", response_model=SaveToCRMResponse)
async def save_prospects_to_crm(
    request: SaveToCRMRequest,
    org: OrganizationContext = Depends(get_current_organization),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_app_db)
):
    """
    Save selected prospects to CRM as leads.

    This creates new CRM lead records from prospector prospects,
    allowing them to be tracked in the main CRM system.
    """
    set_rls_context(db, org.organization_id, org.is_platform_superadmin)
    from app.models.sqlalchemy_models import CRMEnhancement
    import uuid

    if not request.prospect_ids:
        raise HTTPException(status_code=400, detail="No prospect IDs provided")

    # Get prospects that belong to the current user
    prospects = db.query(Prospect).join(ProspectorSearch).filter(
        Prospect.id.in_(request.prospect_ids),
        ProspectorSearch.user_id == current_user.id
    ).all()

    if not prospects:
        raise HTTPException(status_code=404, detail="No valid prospects found")

    saved_leads = []
    skipped_count = 0

    for prospect in prospects:
        # Check if this prospect was already saved to CRM (by checking notes or a marker)
        # We'll use the place_id to prevent duplicates
        existing = db.query(CRMEnhancement).filter(
            CRMEnhancement.lead_id == f"PROSP-{prospect.place_id[:20]}"
        ).first()

        if existing:
            skipped_count += 1
            continue

        # Generate a unique lead ID
        lead_id = f"PROSP-{prospect.place_id[:20]}"

        # Create CRM lead record
        crm_lead = CRMEnhancement(
            lead_id=lead_id,
            gclid=None,  # No GCLID for prospector leads
            campaign_id=None,
            campaign_name=prospect.name,  # Use business name as campaign for easy identification
            ad_group_id=None,
            ad_group_name=prospect.formatted_address,  # Use address as ad_group for visibility
            status="new",
            lead_created_at=datetime.utcnow(),
            vob_verified=False,
            admitted=False,
            rate=None,
            vob_status=None,
            lead_source="prospector"  # Mark as from prospector
        )

        db.add(crm_lead)
        db.flush()  # Get the ID

        # Update the prospect to mark it as saved to CRM
        prospect.lead_status = "contacted"
        if prospect.notes:
            prospect.notes = f"{prospect.notes}\n[Saved to CRM: {crm_lead.id}]"
        else:
            prospect.notes = f"[Saved to CRM: {crm_lead.id}]"

        saved_leads.append(SavedLeadResponse(
            id=crm_lead.id,
            lead_id=lead_id,
            business_name=prospect.name,
            phone=prospect.phone,
            address=prospect.formatted_address,
            lead_source="prospector",
            status="new",
            prospect_id=prospect.id
        ))

    db.commit()

    return SaveToCRMResponse(
        success=True,
        saved_count=len(saved_leads),
        skipped_count=skipped_count,
        message=f"Successfully saved {len(saved_leads)} leads to CRM" +
                (f" ({skipped_count} already existed)" if skipped_count > 0 else ""),
        saved_leads=saved_leads
    )


# =============================================================================
# SAVED LEADS ENDPOINTS (Bookmark/Save for Later)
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


@router.post("/toggle-saved", response_model=ToggleSavedResponse)
async def toggle_saved_prospects(
    request: ToggleSavedRequest,
    org: OrganizationContext = Depends(get_current_organization),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_app_db)
):
    """
    Toggle the saved/bookmarked status for prospects.

    This allows users to save prospects for later review without
    adding them to the CRM yet.
    """
    set_rls_context(db, org.organization_id, org.is_platform_superadmin)
    if not request.prospect_ids:
        raise HTTPException(status_code=400, detail="No prospect IDs provided")

    # Get prospects that belong to the current user
    prospects = db.query(Prospect).join(ProspectorSearch).filter(
        Prospect.id.in_(request.prospect_ids),
        ProspectorSearch.user_id == current_user.id
    ).all()

    if not prospects:
        raise HTTPException(status_code=404, detail="No valid prospects found")

    updated_count = 0
    for prospect in prospects:
        prospect.is_saved = request.is_saved
        prospect.saved_at = datetime.utcnow() if request.is_saved else None
        prospect.updated_at = datetime.utcnow()
        updated_count += 1

    db.commit()

    action = "saved" if request.is_saved else "unsaved"
    return ToggleSavedResponse(
        success=True,
        updated_count=updated_count,
        message=f"Successfully {action} {updated_count} prospects"
    )


@router.get("/saved-prospects", response_model=List[ProspectResponse])
async def get_saved_prospects(
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    org: OrganizationContext = Depends(get_current_organization),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_app_db)
):
    """Get all saved/bookmarked prospects across all searches, including website imports"""
    set_rls_context(db, org.organization_id, org.is_platform_superadmin)
    # Use outerjoin to include prospects with NULL search_id (website imports)
    prospects = db.query(Prospect).outerjoin(ProspectorSearch).filter(
        Prospect.is_saved == True,
        or_(
            ProspectorSearch.user_id == current_user.id,  # Prospects from user's searches
            Prospect.user_id == current_user.id  # Direct ownership (website imports)
        )
    ).order_by(desc(Prospect.saved_at)).offset(offset).limit(limit).all()

    return [ProspectResponse(
        id=p.id,
        place_id=p.place_id,
        name=p.name,
        formatted_address=p.formatted_address,
        phone=p.phone,
        website=p.website,
        has_website=p.has_website,
        latitude=p.latitude,
        longitude=p.longitude,
        business_status=p.business_status,
        rating=p.rating,
        user_ratings_total=p.user_ratings_total,
        types=p.types,
        lead_status=p.lead_status,
        notes=p.notes,
        is_saved=p.is_saved or False,
        saved_at=p.saved_at,
        created_at=p.created_at
    ) for p in prospects]


@router.delete("/saved-prospects/clear")
async def clear_saved_prospects(
    org: OrganizationContext = Depends(get_current_organization),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_app_db)
):
    """Clear all saved/bookmarked prospects"""
    set_rls_context(db, org.organization_id, org.is_platform_superadmin)
    result = db.query(Prospect).join(ProspectorSearch).filter(
        ProspectorSearch.user_id == current_user.id,
        Prospect.is_saved == True
    ).update({
        Prospect.is_saved: False,
        Prospect.saved_at: None,
        Prospect.updated_at: datetime.utcnow()
    }, synchronize_session=False)

    db.commit()

    return {"message": f"Cleared {result} saved prospects", "cleared_count": result}


# =============================================================================
# WEBSITE LEADS DASHBOARD - Contact & Assessment Submissions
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


@router.get("/website-leads/stats", response_model=WebsiteLeadsStats)
async def get_website_leads_stats(
    org: OrganizationContext = Depends(get_current_organization),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_app_db)
):
    """Get statistics for website leads dashboard"""
    set_rls_context(db, org.organization_id, org.is_platform_superadmin)
    from datetime import timedelta

    now = datetime.utcnow()
    today_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    week_start = today_start - timedelta(days=today_start.weekday())

    # Total counts
    total_contacts = db.query(func.count(WebsiteContact.id)).scalar() or 0
    total_assessments = db.query(func.count(WebsiteAssessment.id)).scalar() or 0

    # Today counts
    contacts_today = db.query(func.count(WebsiteContact.id)).filter(
        WebsiteContact.created_at >= today_start
    ).scalar() or 0
    assessments_today = db.query(func.count(WebsiteAssessment.id)).filter(
        WebsiteAssessment.created_at >= today_start
    ).scalar() or 0

    # This week counts
    contacts_this_week = db.query(func.count(WebsiteContact.id)).filter(
        WebsiteContact.created_at >= week_start
    ).scalar() or 0
    assessments_this_week = db.query(func.count(WebsiteAssessment.id)).filter(
        WebsiteAssessment.created_at >= week_start
    ).scalar() or 0

    # Service type breakdown for assessments
    service_breakdown = db.query(
        WebsiteAssessment.service_type,
        func.count(WebsiteAssessment.id)
    ).group_by(WebsiteAssessment.service_type).all()

    return WebsiteLeadsStats(
        total_contacts=total_contacts,
        total_assessments=total_assessments,
        contacts_today=contacts_today,
        assessments_today=assessments_today,
        contacts_this_week=contacts_this_week,
        assessments_this_week=assessments_this_week,
        service_type_breakdown={s[0]: s[1] for s in service_breakdown}
    )


@router.get("/website-leads/contacts", response_model=List[WebsiteContactResponse])
async def get_website_contacts(
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    search: Optional[str] = Query(default=None, description="Search by name or email"),
    org: OrganizationContext = Depends(get_current_organization),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_app_db)
):
    """Get website contact form submissions"""
    set_rls_context(db, org.organization_id, org.is_platform_superadmin)
    query = db.query(WebsiteContact)

    if search:
        search_term = f"%{search}%"
        query = query.filter(
            (WebsiteContact.name.ilike(search_term)) |
            (WebsiteContact.email.ilike(search_term))
        )

    contacts = query.order_by(desc(WebsiteContact.created_at)).offset(offset).limit(limit).all()

    return [WebsiteContactResponse(
        id=c.id,
        name=c.name,
        email=c.email,
        phone=c.phone,
        message=c.message,
        created_at=c.created_at
    ) for c in contacts]


@router.get("/website-leads/assessments", response_model=List[WebsiteAssessmentResponse])
async def get_website_assessments(
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    service_type: Optional[str] = Query(default=None, description="Filter by service type"),
    search: Optional[str] = Query(default=None, description="Search by name or email"),
    org: OrganizationContext = Depends(get_current_organization),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_app_db)
):
    """Get website assessment form submissions"""
    set_rls_context(db, org.organization_id, org.is_platform_superadmin)
    query = db.query(WebsiteAssessment)

    if service_type:
        query = query.filter(WebsiteAssessment.service_type == service_type)

    if search:
        search_term = f"%{search}%"
        query = query.filter(
            (WebsiteAssessment.contact_name.ilike(search_term)) |
            (WebsiteAssessment.contact_email.ilike(search_term))
        )

    assessments = query.order_by(desc(WebsiteAssessment.created_at)).offset(offset).limit(limit).all()

    return [WebsiteAssessmentResponse(
        id=a.id,
        service_type=a.service_type,
        answers=a.answers,
        contact_name=a.contact_name,
        contact_email=a.contact_email,
        contact_phone=a.contact_phone,
        contact_company=a.contact_company,
        notes=a.notes,
        created_at=a.created_at
    ) for a in assessments]


@router.get("/website-leads/contacts/{contact_id}", response_model=WebsiteContactResponse)
async def get_website_contact(
    contact_id: int,
    org: OrganizationContext = Depends(get_current_organization),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_app_db)
):
    """Get a specific website contact submission"""
    set_rls_context(db, org.organization_id, org.is_platform_superadmin)
    contact = db.query(WebsiteContact).filter(WebsiteContact.id == contact_id).first()
    if not contact:
        raise HTTPException(status_code=404, detail="Contact not found")

    return WebsiteContactResponse(
        id=contact.id,
        name=contact.name,
        email=contact.email,
        phone=contact.phone,
        message=contact.message,
        created_at=contact.created_at
    )


@router.get("/website-leads/assessments/{assessment_id}", response_model=WebsiteAssessmentResponse)
async def get_website_assessment(
    assessment_id: int,
    org: OrganizationContext = Depends(get_current_organization),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_app_db)
):
    """Get a specific website assessment submission"""
    set_rls_context(db, org.organization_id, org.is_platform_superadmin)
    assessment = db.query(WebsiteAssessment).filter(WebsiteAssessment.id == assessment_id).first()
    if not assessment:
        raise HTTPException(status_code=404, detail="Assessment not found")

    return WebsiteAssessmentResponse(
        id=assessment.id,
        service_type=assessment.service_type,
        answers=assessment.answers,
        contact_name=assessment.contact_name,
        contact_email=assessment.contact_email,
        contact_phone=assessment.contact_phone,
        contact_company=assessment.contact_company,
        notes=assessment.notes,
        created_at=assessment.created_at
    )


# =============================================================================
# IMPORT WEBSITE LEADS TO MY LEADS
# =============================================================================

class ImportWebsiteLeadRequest(BaseModel):
    contact_id: Optional[int] = None
    assessment_id: Optional[int] = None

class ImportWebsiteLeadResponse(BaseModel):
    success: bool
    message: str
    prospect_id: Optional[int] = None


@router.post("/website-leads/import", response_model=ImportWebsiteLeadResponse)
async def import_website_lead(
    data: ImportWebsiteLeadRequest,
    org: OrganizationContext = Depends(get_current_organization),
    db: Session = Depends(get_app_db),
    current_user: User = Depends(get_current_user)
):
    """
    Import a website contact or assessment into My Leads as a Prospect.
    Creates a new Prospect entry marked as saved.
    """
    set_rls_context(db, org.organization_id, org.is_platform_superadmin)
    if not data.contact_id and not data.assessment_id:
        raise HTTPException(status_code=400, detail="Must provide either contact_id or assessment_id")

    name = None
    phone = None
    address = None
    notes = None
    lead_source = "website"

    if data.contact_id:
        contact = db.query(WebsiteContact).filter(WebsiteContact.id == data.contact_id).first()
        if not contact:
            raise HTTPException(status_code=404, detail="Contact not found")
        name = contact.name
        phone = contact.phone
        notes = f"Email: {contact.email}\n"
        if contact.message:
            notes += f"Message: {contact.message}"
        lead_source = "website_contact"

    elif data.assessment_id:
        assessment = db.query(WebsiteAssessment).filter(WebsiteAssessment.id == data.assessment_id).first()
        if not assessment:
            raise HTTPException(status_code=404, detail="Assessment not found")
        name = assessment.contact_name
        phone = assessment.contact_phone
        address = assessment.contact_company
        notes = f"Email: {assessment.contact_email}\nService Type: {assessment.service_type}"
        if assessment.notes:
            notes += f"\nNotes: {assessment.notes}"
        lead_source = f"website_assessment_{assessment.service_type}"

    # Check if already imported (by name and phone combination)
    existing = None
    if name and phone:
        existing = db.query(Prospect).filter(
            Prospect.name == name,
            Prospect.phone == phone,
            Prospect.is_saved == True
        ).first()

    if existing:
        return ImportWebsiteLeadResponse(
            success=False,
            message=f"This lead was already imported (ID: {existing.id})",
            prospect_id=existing.id
        )

    # Create a new prospect - using a placeholder place_id since this isn't from Google
    import uuid
    place_id = f"WEBSITE-{uuid.uuid4().hex[:12].upper()}"

    prospect = Prospect(
        place_id=place_id,
        name=name or "Unknown",
        formatted_address=address,
        phone=phone,
        website=None,
        has_website=False,
        latitude=None,
        longitude=None,
        business_status="OPERATIONAL",
        rating=None,
        user_ratings_total=None,
        types=["website_lead"],
        lead_status="new",
        notes=notes,
        is_saved=True,
        saved_at=datetime.utcnow(),
        search_id=None,  # Not associated with a search
        user_id=current_user.id  # Direct user ownership for website imports
    )

    db.add(prospect)
    db.commit()
    db.refresh(prospect)

    logger.info(f"User {current_user.id} imported website lead as prospect: {prospect.id} ({name})")

    return ImportWebsiteLeadResponse(
        success=True,
        message=f"Successfully imported '{name}' to My Leads",
        prospect_id=prospect.id
    )


# =============================================================================
# CREATE CUSTOM LEAD - Manually Add Leads to My Leads
# =============================================================================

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


@router.post("/leads/create", response_model=CreateCustomLeadResponse)
async def create_custom_lead(
    data: CreateCustomLeadRequest,
    org: OrganizationContext = Depends(get_current_organization),
    db: Session = Depends(get_app_db),
    current_user: User = Depends(get_current_user)
):
    """
    Create a custom lead manually. This allows users to add leads
    that don't come from Google Places or website forms.
    """
    set_rls_context(db, org.organization_id, org.is_platform_superadmin)
    import uuid
    place_id = f"CUSTOM-{uuid.uuid4().hex[:12].upper()}"

    # Build notes with email if provided
    notes = data.notes or ""
    if data.email:
        if notes:
            notes = f"Email: {data.email}\n{notes}"
        else:
            notes = f"Email: {data.email}"

    prospect = Prospect(
        place_id=place_id,
        name=data.name,
        formatted_address=data.address,
        phone=data.phone,
        website=data.website,
        has_website=bool(data.website),
        latitude=None,
        longitude=None,
        business_status="OPERATIONAL",
        rating=None,
        user_ratings_total=None,
        types=["custom_lead"],
        lead_status=data.lead_status or "new",
        notes=notes,
        is_saved=True,
        saved_at=datetime.utcnow(),
        search_id=None,
        user_id=current_user.id
    )

    db.add(prospect)
    db.commit()
    db.refresh(prospect)

    logger.info(f"User {current_user.id} created custom lead: {prospect.id} ({data.name})")

    return CreateCustomLeadResponse(
        success=True,
        message=f"Successfully created lead '{data.name}'",
        prospect_id=prospect.id
    )


# =============================================================================
# ENHANCED MY LEADS API - Server-Side Pagination, Filtering, Bulk Actions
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


@router.post("/my-leads", response_model=MyLeadsResponse)
async def get_my_leads_paginated(
    request: MyLeadsRequest,
    org: OrganizationContext = Depends(get_current_organization),
    db: Session = Depends(get_app_db),
    current_user: User = Depends(get_current_user)
):
    """
    Get saved leads with server-side pagination, filtering, and sorting.
    This is the enhanced replacement for get_saved_prospects.
    """
    set_rls_context(db, org.organization_id, org.is_platform_superadmin)
    from sqlalchemy import asc, case, nullslast

    # Base query for saved prospects belonging to this user
    query = db.query(Prospect).outerjoin(ProspectorSearch).filter(
        Prospect.is_saved == True,
        or_(
            ProspectorSearch.user_id == current_user.id,
            Prospect.user_id == current_user.id
        )
    )

    # Apply folder filter if specified
    if request.folder_id:
        query = query.join(
            ProspectorFolderAssignment,
            ProspectorFolderAssignment.prospect_id == Prospect.id
        ).filter(ProspectorFolderAssignment.folder_id == request.folder_id)

    # Apply search filter
    if request.search:
        search_term = f"%{request.search}%"
        query = query.filter(
            or_(
                Prospect.name.ilike(search_term),
                Prospect.phone.ilike(search_term),
                Prospect.formatted_address.ilike(search_term),
                Prospect.notes.ilike(search_term)
            )
        )

    # Apply status filter
    if request.status_filter and request.status_filter != 'all':
        query = query.filter(Prospect.lead_status == request.status_filter)

    # Apply website filter
    if request.website_filter:
        if request.website_filter == 'has_website':
            query = query.filter(Prospect.has_website == True)
        elif request.website_filter == 'no_website':
            query = query.filter(Prospect.has_website == False)

    # Apply rating filter
    if request.rating_filter:
        if request.rating_filter == 'rated':
            query = query.filter(Prospect.rating.isnot(None))
        elif request.rating_filter == 'unrated':
            query = query.filter(Prospect.rating.is_(None))
        elif request.rating_filter == '4+':
            query = query.filter(Prospect.rating >= 4.0)
        elif request.rating_filter == '3+':
            query = query.filter(Prospect.rating >= 3.0)

    # Get total count before pagination
    total_count = query.count()

    # Apply sorting
    sort_column = {
        'name': Prospect.name,
        'rating': Prospect.rating,
        'lead_status': Prospect.lead_status,
        'saved_at': Prospect.saved_at,
        'date': Prospect.saved_at,
    }.get(request.sort_field, Prospect.saved_at)

    if request.sort_order == 'asc':
        query = query.order_by(nullslast(asc(sort_column)))
    else:
        query = query.order_by(nullslast(desc(sort_column)))

    # Apply pagination
    offset = (request.page - 1) * request.page_size
    prospects = query.offset(offset).limit(request.page_size).all()

    total_pages = max(1, (total_count + request.page_size - 1) // request.page_size)

    return MyLeadsResponse(
        prospects=[ProspectResponse(
            id=p.id,
            place_id=p.place_id,
            name=p.name,
            formatted_address=p.formatted_address,
            phone=p.phone,
            website=p.website,
            has_website=p.has_website,
            latitude=p.latitude,
            longitude=p.longitude,
            business_status=p.business_status,
            rating=p.rating,
            user_ratings_total=p.user_ratings_total,
            types=p.types,
            lead_status=p.lead_status,
            notes=p.notes,
            is_saved=p.is_saved or False,
            saved_at=p.saved_at,
            created_at=p.created_at
        ) for p in prospects],
        total_count=total_count,
        page=request.page,
        page_size=request.page_size,
        total_pages=total_pages,
        has_next=request.page < total_pages,
        has_prev=request.page > 1
    )


# =============================================================================
# BULK ACTIONS API
# =============================================================================

class BulkStatusUpdateRequest(BaseModel):
    """Request for bulk status update"""
    prospect_ids: List[int]
    new_status: str = Field(..., description="new, contacted, qualified, converted, not_interested")


class BulkStatusUpdateResponse(BaseModel):
    success: bool
    updated_count: int
    message: str


@router.post("/leads/bulk-status", response_model=BulkStatusUpdateResponse)
async def bulk_update_status(
    request: BulkStatusUpdateRequest,
    org: OrganizationContext = Depends(get_current_organization),
    db: Session = Depends(get_app_db),
    current_user: User = Depends(get_current_user)
):
    """Bulk update lead status for multiple prospects"""
    set_rls_context(db, org.organization_id, org.is_platform_superadmin)
    valid_statuses = ['new', 'contacted', 'qualified', 'converted', 'not_interested']
    if request.new_status not in valid_statuses:
        raise HTTPException(status_code=400, detail=f"Invalid status. Must be one of: {valid_statuses}")

    # Update prospects that belong to this user
    updated = db.query(Prospect).outerjoin(ProspectorSearch).filter(
        Prospect.id.in_(request.prospect_ids),
        Prospect.is_saved == True,
        or_(
            ProspectorSearch.user_id == current_user.id,
            Prospect.user_id == current_user.id
        )
    ).update({
        Prospect.lead_status: request.new_status,
        Prospect.updated_at: datetime.utcnow()
    }, synchronize_session=False)

    db.commit()

    logger.info(f"User {current_user.id} bulk updated {updated} prospects to status '{request.new_status}'")

    return BulkStatusUpdateResponse(
        success=True,
        updated_count=updated,
        message=f"Updated {updated} leads to '{request.new_status}'"
    )


class BulkDeleteRequest(BaseModel):
    """Request for bulk delete (unsave) leads"""
    prospect_ids: List[int]


class BulkDeleteResponse(BaseModel):
    success: bool
    deleted_count: int
    message: str


@router.post("/leads/bulk-delete", response_model=BulkDeleteResponse)
async def bulk_delete_leads(
    request: BulkDeleteRequest,
    org: OrganizationContext = Depends(get_current_organization),
    db: Session = Depends(get_app_db),
    current_user: User = Depends(get_current_user)
):
    """Bulk delete (unsave) leads. For custom/website leads, this actually deletes them."""
    set_rls_context(db, org.organization_id, org.is_platform_superadmin)

    # Find prospects to delete
    prospects = db.query(Prospect).outerjoin(ProspectorSearch).filter(
        Prospect.id.in_(request.prospect_ids),
        Prospect.is_saved == True,
        or_(
            ProspectorSearch.user_id == current_user.id,
            Prospect.user_id == current_user.id
        )
    ).all()

    deleted_count = 0
    unsaved_count = 0

    for prospect in prospects:
        # Custom leads (no search_id) should be fully deleted
        if prospect.search_id is None:
            # Remove folder assignments first
            db.query(ProspectorFolderAssignment).filter(
                ProspectorFolderAssignment.prospect_id == prospect.id
            ).delete(synchronize_session=False)
            # Remove custom column values
            db.query(ProspectorCustomColumnValue).filter(
                ProspectorCustomColumnValue.prospect_id == prospect.id
            ).delete(synchronize_session=False)
            db.delete(prospect)
            deleted_count += 1
        else:
            # Search-originated prospects just get unsaved
            prospect.is_saved = False
            prospect.saved_at = None
            prospect.updated_at = datetime.utcnow()
            unsaved_count += 1

    db.commit()

    total = deleted_count + unsaved_count
    logger.info(f"User {current_user.id} bulk deleted {deleted_count} and unsaved {unsaved_count} prospects")

    return BulkDeleteResponse(
        success=True,
        deleted_count=total,
        message=f"Removed {total} leads ({deleted_count} deleted, {unsaved_count} unsaved)"
    )


class BulkExportRequest(BaseModel):
    """Request for bulk export"""
    prospect_ids: Optional[List[int]] = None  # If None, export all
    include_columns: Optional[List[str]] = None  # Custom columns to include


@router.post("/leads/bulk-export")
async def bulk_export_leads(
    request: BulkExportRequest,
    org: OrganizationContext = Depends(get_current_organization),
    db: Session = Depends(get_app_db),
    current_user: User = Depends(get_current_user)
):
    """Export leads to CSV"""
    set_rls_context(db, org.organization_id, org.is_platform_superadmin)

    # Build query
    query = db.query(Prospect).outerjoin(ProspectorSearch).filter(
        Prospect.is_saved == True,
        or_(
            ProspectorSearch.user_id == current_user.id,
            Prospect.user_id == current_user.id
        )
    )

    # Filter by IDs if specified
    if request.prospect_ids:
        query = query.filter(Prospect.id.in_(request.prospect_ids))

    prospects = query.all()

    # Get custom columns and values
    custom_columns = db.query(ProspectorCustomColumn).filter(
        ProspectorCustomColumn.user_id == current_user.id
    ).order_by(ProspectorCustomColumn.column_order).all()

    column_ids = [c.id for c in custom_columns]
    custom_values = {}
    if column_ids:
        values = db.query(ProspectorCustomColumnValue).filter(
            ProspectorCustomColumnValue.column_id.in_(column_ids)
        ).all()
        for v in values:
            if v.prospect_id not in custom_values:
                custom_values[v.prospect_id] = {}
            custom_values[v.prospect_id][v.column_id] = v.value or ""

    # Build CSV
    output = io.StringIO()

    # Headers
    headers = ['Name', 'Phone', 'Email', 'Address', 'Website', 'Rating', 'Status', 'Notes', 'Saved Date']
    for col in custom_columns:
        headers.append(col.name)

    writer = csv.writer(output)
    writer.writerow(headers)

    # Data rows
    for p in prospects:
        # Extract email from notes if present
        email = ""
        if p.notes and "Email:" in p.notes:
            email_line = [line for line in p.notes.split('\n') if line.startswith('Email:')]
            if email_line:
                email = email_line[0].replace('Email:', '').strip()

        row = [
            p.name or "",
            p.phone or "",
            email,
            p.formatted_address or "",
            p.website or "",
            str(p.rating) if p.rating else "",
            p.lead_status or "new",
            p.notes or "",
            p.saved_at.strftime('%Y-%m-%d %H:%M') if p.saved_at else ""
        ]

        # Add custom column values
        prospect_custom = custom_values.get(p.id, {})
        for col in custom_columns:
            row.append(prospect_custom.get(col.id, ""))

        writer.writerow(row)

    output.seek(0)

    filename = f"leads_export_{datetime.utcnow().strftime('%Y%m%d_%H%M%S')}.csv"

    return StreamingResponse(
        iter([output.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": f"attachment; filename={filename}"}
    )


# =============================================================================
# DEDUPLICATION API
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


@router.post("/leads/check-duplicates", response_model=DuplicateCheckResponse)
async def check_duplicates(
    request: DuplicateCheckRequest,
    org: OrganizationContext = Depends(get_current_organization),
    db: Session = Depends(get_app_db),
    current_user: User = Depends(get_current_user)
):
    """Check if a lead might be a duplicate based on phone, email, or name"""
    set_rls_context(db, org.organization_id, org.is_platform_superadmin)

    duplicates: List[DuplicateMatch] = []

    # Get all saved prospects for this user
    prospects = db.query(Prospect).outerjoin(ProspectorSearch).filter(
        Prospect.is_saved == True,
        or_(
            ProspectorSearch.user_id == current_user.id,
            Prospect.user_id == current_user.id
        )
    ).all()

    for p in prospects:
        match_reasons = []
        confidence = "low"

        # Check phone match (high confidence)
        if request.phone and p.phone:
            # Normalize phone numbers for comparison
            req_phone = ''.join(filter(str.isdigit, request.phone))
            p_phone = ''.join(filter(str.isdigit, p.phone))
            if req_phone and p_phone and (req_phone == p_phone or req_phone in p_phone or p_phone in req_phone):
                match_reasons.append("phone")
                confidence = "high"

        # Check email match (high confidence)
        if request.email and p.notes:
            req_email = request.email.lower().strip()
            if req_email in p.notes.lower():
                match_reasons.append("email")
                confidence = "high"

        # Check name match (medium confidence)
        if request.name and p.name:
            req_name = request.name.lower().strip()
            p_name = p.name.lower().strip()
            # Exact match
            if req_name == p_name:
                match_reasons.append("exact name")
                if confidence == "low":
                    confidence = "medium"
            # Partial match
            elif req_name in p_name or p_name in req_name:
                match_reasons.append("similar name")

        if match_reasons:
            # Extract email from notes
            email = None
            if p.notes and "Email:" in p.notes:
                email_lines = [line for line in p.notes.split('\n') if line.startswith('Email:')]
                if email_lines:
                    email = email_lines[0].replace('Email:', '').strip()

            duplicates.append(DuplicateMatch(
                id=p.id,
                name=p.name,
                phone=p.phone,
                email=email,
                match_reason=", ".join(match_reasons),
                confidence=confidence
            ))

    # Sort by confidence
    confidence_order = {"high": 0, "medium": 1, "low": 2}
    duplicates.sort(key=lambda x: confidence_order.get(x.confidence, 3))

    return DuplicateCheckResponse(
        has_duplicates=len(duplicates) > 0,
        duplicates=duplicates[:10],  # Limit to top 10
        message=f"Found {len(duplicates)} potential duplicate(s)" if duplicates else "No duplicates found"
    )


# =============================================================================
# CUSTOM COLUMNS API - Per-User Custom Fields for My Leads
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


@router.get("/custom-columns", response_model=CustomColumnsWithValuesResponse)
async def get_custom_columns(
    org: OrganizationContext = Depends(get_current_organization),
    db: Session = Depends(get_app_db),
    current_user: User = Depends(get_current_user)
):
    """Get all custom columns and their values for the current user"""
    set_rls_context(db, org.organization_id, org.is_platform_superadmin)
    columns = db.query(ProspectorCustomColumn).filter(
        ProspectorCustomColumn.user_id == current_user.id
    ).order_by(ProspectorCustomColumn.column_order, ProspectorCustomColumn.id).all()

    # Get all values for this user's columns
    column_ids = [c.id for c in columns]
    values_query = db.query(ProspectorCustomColumnValue).filter(
        ProspectorCustomColumnValue.column_id.in_(column_ids)
    ).all() if column_ids else []

    # Build values dict: { prospectId: { columnId: value } }
    values_dict: Dict[str, Dict[str, str]] = {}
    for v in values_query:
        prospect_key = str(v.prospect_id)
        if prospect_key not in values_dict:
            values_dict[prospect_key] = {}
        values_dict[prospect_key][str(v.column_id)] = v.value or ""

    return CustomColumnsWithValuesResponse(
        columns=[
            CustomColumnResponse(
                id=c.id,
                name=c.name,
                column_order=c.column_order,
                created_at=c.created_at
            ) for c in columns
        ],
        values=values_dict
    )


@router.post("/custom-columns", response_model=CustomColumnResponse)
async def create_custom_column(
    data: CustomColumnCreate,
    org: OrganizationContext = Depends(get_current_organization),
    db: Session = Depends(get_app_db),
    current_user: User = Depends(get_current_user)
):
    """Create a new custom column for the current user"""
    set_rls_context(db, org.organization_id, org.is_platform_superadmin)
    # Check for duplicate name
    existing = db.query(ProspectorCustomColumn).filter(
        ProspectorCustomColumn.user_id == current_user.id,
        ProspectorCustomColumn.name == data.name
    ).first()
    if existing:
        raise HTTPException(status_code=400, detail="Column with this name already exists")

    # Get max order
    max_order = db.query(func.max(ProspectorCustomColumn.column_order)).filter(
        ProspectorCustomColumn.user_id == current_user.id
    ).scalar() or 0

    column = ProspectorCustomColumn(
        user_id=current_user.id,
        name=data.name,
        column_order=max_order + 1
    )
    db.add(column)
    db.commit()
    db.refresh(column)

    logger.info(f"User {current_user.id} created custom column: {data.name}")

    return CustomColumnResponse(
        id=column.id,
        name=column.name,
        column_order=column.column_order,
        created_at=column.created_at
    )


@router.delete("/custom-columns/{column_id}")
async def delete_custom_column(
    column_id: int,
    org: OrganizationContext = Depends(get_current_organization),
    db: Session = Depends(get_app_db),
    current_user: User = Depends(get_current_user)
):
    """Delete a custom column (and all its values)"""
    set_rls_context(db, org.organization_id, org.is_platform_superadmin)
    column = db.query(ProspectorCustomColumn).filter(
        ProspectorCustomColumn.id == column_id,
        ProspectorCustomColumn.user_id == current_user.id
    ).first()
    if not column:
        raise HTTPException(status_code=404, detail="Column not found")

    column_name = column.name
    db.delete(column)
    db.commit()

    logger.info(f"User {current_user.id} deleted custom column: {column_name}")

    return {"success": True, "message": f"Column '{column_name}' deleted"}


@router.put("/custom-columns/{column_id}/value", response_model=CustomColumnValueResponse)
async def update_custom_column_value(
    column_id: int,
    data: CustomColumnValueUpdate,
    org: OrganizationContext = Depends(get_current_organization),
    db: Session = Depends(get_app_db),
    current_user: User = Depends(get_current_user)
):
    """Update a value in a custom column for a specific prospect"""
    set_rls_context(db, org.organization_id, org.is_platform_superadmin)
    # Verify column belongs to user
    column = db.query(ProspectorCustomColumn).filter(
        ProspectorCustomColumn.id == column_id,
        ProspectorCustomColumn.user_id == current_user.id
    ).first()
    if not column:
        raise HTTPException(status_code=404, detail="Column not found")

    # Verify prospect exists
    prospect = db.query(Prospect).filter(Prospect.id == data.prospect_id).first()
    if not prospect:
        raise HTTPException(status_code=404, detail="Prospect not found")

    # Upsert the value
    existing = db.query(ProspectorCustomColumnValue).filter(
        ProspectorCustomColumnValue.column_id == column_id,
        ProspectorCustomColumnValue.prospect_id == data.prospect_id
    ).first()

    if existing:
        existing.value = data.value
        db.commit()
        db.refresh(existing)
    else:
        existing = ProspectorCustomColumnValue(
            column_id=column_id,
            prospect_id=data.prospect_id,
            value=data.value
        )
        db.add(existing)
        db.commit()
        db.refresh(existing)

    return CustomColumnValueResponse(
        column_id=existing.column_id,
        prospect_id=existing.prospect_id,
        value=existing.value or ""
    )


# =============================================================================
# FOLDERS - Per-User Lead Organization
# =============================================================================

# Pydantic models for folders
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


# Available colors for folders
FOLDER_COLORS = ["gray", "red", "orange", "yellow", "green", "cyan", "blue", "purple", "pink"]


@router.get("/folders", response_model=FoldersListResponse)
async def get_folders(
    org: OrganizationContext = Depends(get_current_organization),
    db: Session = Depends(get_app_db),
    current_user: User = Depends(get_current_user)
):
    """Get all folders for the current user with prospect counts"""
    set_rls_context(db, org.organization_id, org.is_platform_superadmin)
    folders = db.query(ProspectorFolder).filter(
        ProspectorFolder.user_id == current_user.id
    ).order_by(ProspectorFolder.folder_order, ProspectorFolder.name).all()

    result = []
    for folder in folders:
        prospect_count = db.query(ProspectorFolderAssignment).filter(
            ProspectorFolderAssignment.folder_id == folder.id
        ).count()

        result.append(FolderResponse(
            id=folder.id,
            name=folder.name,
            color=folder.color or "gray",
            folder_order=folder.folder_order or 0,
            prospect_count=prospect_count,
            created_at=folder.created_at
        ))

    return FoldersListResponse(folders=result)


@router.get("/folders/{folder_id}", response_model=FolderWithProspectsResponse)
async def get_folder(
    folder_id: int,
    org: OrganizationContext = Depends(get_current_organization),
    db: Session = Depends(get_app_db),
    current_user: User = Depends(get_current_user)
):
    """Get a specific folder with its prospect IDs"""
    set_rls_context(db, org.organization_id, org.is_platform_superadmin)
    folder = db.query(ProspectorFolder).filter(
        ProspectorFolder.id == folder_id,
        ProspectorFolder.user_id == current_user.id
    ).first()

    if not folder:
        raise HTTPException(status_code=404, detail="Folder not found")

    # Get prospect IDs in this folder
    assignments = db.query(ProspectorFolderAssignment.prospect_id).filter(
        ProspectorFolderAssignment.folder_id == folder_id
    ).all()

    prospect_ids = [a.prospect_id for a in assignments]

    return FolderWithProspectsResponse(
        id=folder.id,
        name=folder.name,
        color=folder.color or "gray",
        folder_order=folder.folder_order or 0,
        created_at=folder.created_at,
        prospect_ids=prospect_ids
    )


@router.post("/folders", response_model=FolderResponse)
async def create_folder(
    data: FolderCreate,
    org: OrganizationContext = Depends(get_current_organization),
    db: Session = Depends(get_app_db),
    current_user: User = Depends(get_current_user)
):
    """Create a new folder"""
    set_rls_context(db, org.organization_id, org.is_platform_superadmin)
    # Check for duplicate name
    existing = db.query(ProspectorFolder).filter(
        ProspectorFolder.user_id == current_user.id,
        ProspectorFolder.name == data.name
    ).first()

    if existing:
        raise HTTPException(status_code=400, detail="Folder with this name already exists")

    # Get max order for new folder
    max_order = db.query(func.max(ProspectorFolder.folder_order)).filter(
        ProspectorFolder.user_id == current_user.id
    ).scalar() or 0

    folder = ProspectorFolder(
        user_id=current_user.id,
        name=data.name,
        color=data.color if data.color in FOLDER_COLORS else "gray",
        folder_order=max_order + 1
    )
    db.add(folder)
    db.commit()
    db.refresh(folder)

    logger.info(f"User {current_user.id} created folder: {folder.name}")

    return FolderResponse(
        id=folder.id,
        name=folder.name,
        color=folder.color,
        folder_order=folder.folder_order,
        prospect_count=0,
        created_at=folder.created_at
    )


@router.put("/folders/{folder_id}", response_model=FolderResponse)
async def update_folder(
    folder_id: int,
    data: FolderUpdate,
    org: OrganizationContext = Depends(get_current_organization),
    db: Session = Depends(get_app_db),
    current_user: User = Depends(get_current_user)
):
    """Update a folder's name or color"""
    set_rls_context(db, org.organization_id, org.is_platform_superadmin)
    folder = db.query(ProspectorFolder).filter(
        ProspectorFolder.id == folder_id,
        ProspectorFolder.user_id == current_user.id
    ).first()

    if not folder:
        raise HTTPException(status_code=404, detail="Folder not found")

    if data.name is not None:
        # Check for duplicate name
        existing = db.query(ProspectorFolder).filter(
            ProspectorFolder.user_id == current_user.id,
            ProspectorFolder.name == data.name,
            ProspectorFolder.id != folder_id
        ).first()

        if existing:
            raise HTTPException(status_code=400, detail="Folder with this name already exists")

        folder.name = data.name

    if data.color is not None and data.color in FOLDER_COLORS:
        folder.color = data.color

    db.commit()
    db.refresh(folder)

    prospect_count = db.query(ProspectorFolderAssignment).filter(
        ProspectorFolderAssignment.folder_id == folder.id
    ).count()

    return FolderResponse(
        id=folder.id,
        name=folder.name,
        color=folder.color,
        folder_order=folder.folder_order,
        prospect_count=prospect_count,
        created_at=folder.created_at
    )


@router.delete("/folders/{folder_id}")
async def delete_folder(
    folder_id: int,
    org: OrganizationContext = Depends(get_current_organization),
    db: Session = Depends(get_app_db),
    current_user: User = Depends(get_current_user)
):
    """Delete a folder (assignments are automatically deleted via cascade)"""
    set_rls_context(db, org.organization_id, org.is_platform_superadmin)
    folder = db.query(ProspectorFolder).filter(
        ProspectorFolder.id == folder_id,
        ProspectorFolder.user_id == current_user.id
    ).first()

    if not folder:
        raise HTTPException(status_code=404, detail="Folder not found")

    folder_name = folder.name
    db.delete(folder)
    db.commit()

    logger.info(f"User {current_user.id} deleted folder: {folder_name}")

    return {"success": True, "message": f"Folder '{folder_name}' deleted"}


@router.post("/folders/assign")
async def assign_to_folder(
    data: AssignToFolderRequest,
    org: OrganizationContext = Depends(get_current_organization),
    db: Session = Depends(get_app_db),
    current_user: User = Depends(get_current_user)
):
    """Assign prospects to a folder"""
    set_rls_context(db, org.organization_id, org.is_platform_superadmin)
    # Verify folder belongs to user
    folder = db.query(ProspectorFolder).filter(
        ProspectorFolder.id == data.folder_id,
        ProspectorFolder.user_id == current_user.id
    ).first()

    if not folder:
        raise HTTPException(status_code=404, detail="Folder not found")

    added_count = 0
    skipped_count = 0

    for prospect_id in data.prospect_ids:
        # Check if prospect exists
        prospect = db.query(Prospect).filter(Prospect.id == prospect_id).first()
        if not prospect:
            skipped_count += 1
            continue

        # Check if already assigned
        existing = db.query(ProspectorFolderAssignment).filter(
            ProspectorFolderAssignment.folder_id == data.folder_id,
            ProspectorFolderAssignment.prospect_id == prospect_id
        ).first()

        if existing:
            skipped_count += 1
            continue

        assignment = ProspectorFolderAssignment(
            folder_id=data.folder_id,
            prospect_id=prospect_id
        )
        db.add(assignment)
        added_count += 1

    db.commit()

    logger.info(f"User {current_user.id} assigned {added_count} prospects to folder '{folder.name}'")

    return {
        "success": True,
        "added_count": added_count,
        "skipped_count": skipped_count,
        "message": f"Added {added_count} leads to '{folder.name}'"
    }


@router.post("/folders/remove")
async def remove_from_folder(
    data: RemoveFromFolderRequest,
    org: OrganizationContext = Depends(get_current_organization),
    db: Session = Depends(get_app_db),
    current_user: User = Depends(get_current_user)
):
    """Remove prospects from a folder"""
    set_rls_context(db, org.organization_id, org.is_platform_superadmin)
    # Verify folder belongs to user
    folder = db.query(ProspectorFolder).filter(
        ProspectorFolder.id == data.folder_id,
        ProspectorFolder.user_id == current_user.id
    ).first()

    if not folder:
        raise HTTPException(status_code=404, detail="Folder not found")

    removed_count = db.query(ProspectorFolderAssignment).filter(
        ProspectorFolderAssignment.folder_id == data.folder_id,
        ProspectorFolderAssignment.prospect_id.in_(data.prospect_ids)
    ).delete(synchronize_session=False)

    db.commit()

    logger.info(f"User {current_user.id} removed {removed_count} prospects from folder '{folder.name}'")

    return {
        "success": True,
        "removed_count": removed_count,
        "message": f"Removed {removed_count} leads from '{folder.name}'"
    }


@router.get("/folders/{folder_id}/prospects")
async def get_folder_prospects(
    folder_id: int,
    limit: int = Query(100, ge=1, le=500),
    offset: int = Query(0, ge=0),
    org: OrganizationContext = Depends(get_current_organization),
    db: Session = Depends(get_app_db),
    current_user: User = Depends(get_current_user)
):
    """Get all prospects in a folder"""
    set_rls_context(db, org.organization_id, org.is_platform_superadmin)
    # Verify folder belongs to user
    folder = db.query(ProspectorFolder).filter(
        ProspectorFolder.id == folder_id,
        ProspectorFolder.user_id == current_user.id
    ).first()

    if not folder:
        raise HTTPException(status_code=404, detail="Folder not found")

    # Get prospects in this folder
    prospects = db.query(Prospect).join(
        ProspectorFolderAssignment,
        ProspectorFolderAssignment.prospect_id == Prospect.id
    ).filter(
        ProspectorFolderAssignment.folder_id == folder_id
    ).offset(offset).limit(limit).all()

    return [_prospect_to_dict(p) for p in prospects]


def _prospect_to_dict(prospect: Prospect) -> dict:
    """Convert prospect to dict for API response"""
    return {
        "id": prospect.id,
        "place_id": prospect.place_id,
        "name": prospect.name,
        "formatted_address": prospect.formatted_address,
        "phone": prospect.phone,
        "website": prospect.website,
        "has_website": prospect.has_website,
        "latitude": prospect.latitude,
        "longitude": prospect.longitude,
        "business_status": prospect.business_status,
        "rating": prospect.rating,
        "user_ratings_total": prospect.user_ratings_total,
        "types": prospect.types,
        "lead_status": prospect.lead_status,
        "notes": prospect.notes,
        "is_saved": prospect.is_saved,
        "saved_at": prospect.saved_at.isoformat() if prospect.saved_at else None,
        "created_at": prospect.created_at.isoformat() if prospect.created_at else None,
    }
