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
from .vob_records import router as vob_records_router
from .analytics import router as analytics_router
from .exports import router as exports_router
from .notes import router as notes_router
from .tasks import router as tasks_router
from .contacts import router as contacts_router
from .list_views import router as list_views_router
from .custom_fields import router as custom_fields_router
from .duplicates import router as duplicates_router
from .timeline import router as timeline_router
from .audit_history import router as audit_history_router
from .picklists import router as picklists_router
from .import_wizard import router as import_wizard_router
from .files import router as files_router
from .workflows import router as workflows_router
from .ctm_lead_sync import router as ctm_lead_sync_router
from .team_groups import router as team_groups_router
from .pre_screen import router as pre_screen_router
from .opportunities import router as opportunities_router
from .prospects import router as prospects_router
from .followers import router as followers_router
from .lead_messenger import router as lead_messenger_router
from .my_facilities import router as my_facilities_router

# Create main router with prefix
router = APIRouter(prefix="/crm", tags=["CRM"])

# Include all sub-routers
router.include_router(leads_router)
router.include_router(calls_router)
router.include_router(vob_router)
router.include_router(vob_records_router)
router.include_router(analytics_router)
router.include_router(exports_router)
router.include_router(notes_router)
router.include_router(tasks_router)
router.include_router(contacts_router)
router.include_router(list_views_router)
router.include_router(custom_fields_router)
router.include_router(duplicates_router)
router.include_router(timeline_router)
router.include_router(audit_history_router)
router.include_router(picklists_router)
router.include_router(import_wizard_router)
router.include_router(files_router)
router.include_router(workflows_router)
router.include_router(ctm_lead_sync_router)
router.include_router(team_groups_router)
router.include_router(pre_screen_router)
router.include_router(prospects_router)
router.include_router(opportunities_router)
router.include_router(followers_router)
router.include_router(lead_messenger_router)
router.include_router(my_facilities_router)
