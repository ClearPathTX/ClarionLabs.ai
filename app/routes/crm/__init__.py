"""
CRM API - Lead and Call Management Module

Features:
- Lead CRUD with full Salesforce parity
- Call tracking and analytics
- B.E.N./VOB integration for eligibility checks
- Campaign performance analytics
- Geographic and conversion analytics
"""
from fastapi import APIRouter

from .leads import router as leads_router
from .calls import router as calls_router
from .vob import router as vob_router
from .analytics import router as analytics_router
from .notes import router as notes_router
from .tasks import router as tasks_router
from .sms import router as sms_router
from .exports import router as exports_router

# Create main router with prefix
router = APIRouter(prefix="/crm", tags=["CRM"])

# Include all sub-routers
router.include_router(leads_router)
router.include_router(calls_router)
router.include_router(vob_router)
router.include_router(analytics_router)
router.include_router(notes_router)
router.include_router(tasks_router)
router.include_router(sms_router)
router.include_router(exports_router)
