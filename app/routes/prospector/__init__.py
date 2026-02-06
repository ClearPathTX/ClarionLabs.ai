"""
Prospector API - Lead Prospector Module

Find businesses without websites using Google Places API.
Features:
- Basic and enhanced grid search
- Keyword variations for comprehensive coverage
- My Leads with pagination, filtering, and sorting
- Custom columns and folders for organization
- Website leads dashboard and imports
- CRM integration
"""
from fastapi import APIRouter

from .search import router as search_router
from .leads import router as leads_router
from .website_leads import router as website_leads_router
from .columns import router as columns_router
from .folders import router as folders_router

# Create main router with prefix
router = APIRouter(prefix="/prospector", tags=["Lead Prospector"])

# Include all sub-routers
router.include_router(search_router)
router.include_router(leads_router)
router.include_router(website_leads_router)
router.include_router(columns_router)
router.include_router(folders_router)
