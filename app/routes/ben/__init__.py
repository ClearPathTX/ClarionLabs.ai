"""
B.E.N. (Benefits Eligibility Navigator) API - Modular Router Aggregation

This package provides a modular structure for the B.E.N. API:
- payers.py: Payer search and management
- patients.py: Patient and policy CRUD
- eligibility.py: Core eligibility checking
- exports.py: VOB export (JSON, CSV, PDF)
- team.py: Team collaboration and notes
- analytics.py: Dashboard and analytics
- widget.py: Widget and admin endpoints
- helpers.py: Shared helper functions
"""
from fastapi import APIRouter

from app.routes.ben.payers import router as payers_router
from app.routes.ben.patients import router as patients_router
from app.routes.ben.eligibility import router as eligibility_router
from app.routes.ben.exports import router as exports_router
from app.routes.ben.team import router as team_router
from app.routes.ben.analytics import router as analytics_router
from app.routes.ben.widget import router as widget_router
from app.routes.ben.imports import router as imports_router

# Create main router with /ben prefix
router = APIRouter(prefix="/ben", tags=["B.E.N. Insurance Verification"])

# Include all sub-routers
router.include_router(payers_router)
router.include_router(patients_router)
router.include_router(eligibility_router)
router.include_router(exports_router)
router.include_router(team_router)
router.include_router(analytics_router)
router.include_router(widget_router)
router.include_router(imports_router)

# Export for easy import
__all__ = ["router"]
