"""
Website Builder API Module

Aggregates all website builder routes into a single router.
The module is split into focused files:
- schemas.py: Pydantic request/response models
- templates.py: Template configurations and section types
- main.py: Website and page CRUD, section helpers, stats
- assets.py: Image search and asset management
- codegen.py: Code generation and preview
- deploy.py: GitHub/Vercel deployment
"""
from fastapi import APIRouter

from .main import router as main_router
from .assets import router as assets_router
from .codegen import router as codegen_router
from .deploy import router as deploy_router

# Create the main router with the /websites prefix
router = APIRouter(prefix="/websites", tags=["Website Builder"])

# Include all sub-routers
router.include_router(main_router)
router.include_router(assets_router)
router.include_router(codegen_router)
router.include_router(deploy_router)

# Export for use in main app
__all__ = ["router"]
