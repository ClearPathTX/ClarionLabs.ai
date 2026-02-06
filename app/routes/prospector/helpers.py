"""
Prospector API - Helper Functions and Constants

Shared utilities for Google Places API integration and grid search.
"""
import math
from typing import List, Optional, Tuple

import httpx
from fastapi import HTTPException

from app.core.config import settings
from app.models.sqlalchemy_models import Prospect


# =============================================================================
# CONSTANTS
# =============================================================================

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

# Available colors for folders
FOLDER_COLORS = ["gray", "red", "orange", "yellow", "green", "cyan", "blue", "purple", "pink"]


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


def prospect_to_dict(prospect: Prospect) -> dict:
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
