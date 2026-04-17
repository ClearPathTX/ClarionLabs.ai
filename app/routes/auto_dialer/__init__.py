"""
Auto-Dialer API - Power Dialer Module

Features:
- Rep session management (/my/* endpoints)
- Twilio webhooks for call handling
- Admin dashboard for session monitoring
- Facility and rep assignment management
- Lead queue management
- Google Sheets import
"""
from fastapi import APIRouter

from .webhooks import router as webhooks_router
from .reps import router as reps_router
from .facilities import router as facilities_router
from .admin import router as admin_router
from .my import router as my_router
from .reports import router as reports_router
from .twilio_token import router as twilio_token_router

# Create main router with prefix
router = APIRouter(prefix="/auto-dialer", tags=["Auto-Dialer"])

# Include all sub-routers
router.include_router(webhooks_router)
router.include_router(reps_router)
router.include_router(facilities_router)
router.include_router(admin_router)
router.include_router(my_router)
router.include_router(reports_router)
router.include_router(twilio_token_router)
