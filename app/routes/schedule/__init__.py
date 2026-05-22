"""
Schedule module API.

Org admins create shifts (one-off or from recurring templates), publish
them, and either let reps self-claim open slots or assign reps directly.
Reps view a week-grid of their own assigned slots plus any open slots
they're allowed to claim.

RBAC:
  - `schedule.admin` — create/edit/publish/assign/cancel
  - `schedule.view`  — see schedule + claim open slots
"""
from fastapi import APIRouter

from .admin import router as admin_router
from .rep import router as rep_router
from .rotation import router as rotation_router


router = APIRouter(prefix="/schedule", tags=["Schedule"])
router.include_router(admin_router)
router.include_router(rep_router)
router.include_router(rotation_router)
