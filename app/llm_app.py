"""
LLM Worker — Minimal FastAPI app for long-running AI endpoints.

Runs on port 8001, separate from the main API worker (port 8000).
Nginx routes /llm and /meta-analyst traffic here so LLM calls
(30+ seconds) don't block fast API endpoints.

This app intentionally does NOT include:
- StickySessionMiddleware (dialer doesn't run here)
- Auto-dialer, CRM, analytics, WebSocket routes
- Any non-LLM route
"""

import os
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from loguru import logger

from app.core.config import settings
from app.middleware.activity_tracking import ActivityTrackingMiddleware
from app.middleware.auth_state import AuthStateMiddleware
from app.routes import llm_api, meta_analyst_api

app = FastAPI(
    title="ClarionLabs LLM Worker",
    description="Isolated worker for long-running AI/LLM endpoints",
    version="0.1.0",
    redirect_slashes=False,
)

# CORS — same config as main app
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.get_allowed_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Middleware stack (same as main app minus StickySession)
app.add_middleware(ActivityTrackingMiddleware)
app.add_middleware(AuthStateMiddleware)

# LLM routes only
app.include_router(llm_api.router)
app.include_router(meta_analyst_api.router)


@app.exception_handler(RequestValidationError)
async def validation_exception_handler(request: Request, exc: RequestValidationError):
    logger.error(f"[LLM Worker] Validation error: {request.url} — {exc.errors()}")
    return JSONResponse(status_code=422, content={"detail": exc.errors()})


@app.get("/llm-worker/health")
async def llm_health():
    """Health check for LLM worker process."""
    return {"status": "ok", "worker": "llm", "port": 8001}
