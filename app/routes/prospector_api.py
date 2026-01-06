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
from sqlalchemy import func, desc
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.security import get_current_user
from app.db.session import get_app_db
from app.models.sqlalchemy_models import User, ProspectorSearch, Prospect, WebsiteContact, WebsiteAssessment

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
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_app_db)
):
    """List all prospector searches for the current user"""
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
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_app_db)
):
    """Get a specific search with all prospects"""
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
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_app_db)
):
    """Delete a search and all its prospects"""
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
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_app_db)
):
    """Update a prospect's status or notes"""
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
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_app_db)
):
    """Get overall prospector statistics for the current user"""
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
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_app_db)
):
    """Export search results as CSV"""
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
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_app_db)
):
    """Get all prospects without websites across all searches"""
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
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_app_db)
):
    """
    Save selected prospects to CRM as leads.

    This creates new CRM lead records from prospector prospects,
    allowing them to be tracked in the main CRM system.
    """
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
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_app_db)
):
    """
    Toggle the saved/bookmarked status for prospects.

    This allows users to save prospects for later review without
    adding them to the CRM yet.
    """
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
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_app_db)
):
    """Get all saved/bookmarked prospects across all searches"""
    prospects = db.query(Prospect).join(ProspectorSearch).filter(
        ProspectorSearch.user_id == current_user.id,
        Prospect.is_saved == True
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
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_app_db)
):
    """Clear all saved/bookmarked prospects"""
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
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_app_db)
):
    """Get statistics for website leads dashboard"""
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
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_app_db)
):
    """Get website contact form submissions"""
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
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_app_db)
):
    """Get website assessment form submissions"""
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
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_app_db)
):
    """Get a specific website contact submission"""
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
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_app_db)
):
    """Get a specific website assessment submission"""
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
