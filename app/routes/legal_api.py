"""
Legal Documents API

Provides endpoints to serve Terms of Service and Privacy Policy.
"""

import os
from datetime import datetime

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

router = APIRouter(prefix="/legal", tags=["Legal"])

# Path to legal documents
LEGAL_DOCS_DIR = os.path.join(
    os.path.dirname(os.path.dirname(os.path.dirname(__file__))),
    "docs", "legal"
)


class LegalDocumentResponse(BaseModel):
    """Legal document response"""
    title: str
    content: str
    last_updated: str
    version: str


@router.get("/terms-of-service", response_model=LegalDocumentResponse)
async def get_terms_of_service():
    """
    Get the Terms of Service document.

    Returns the current Terms of Service in markdown format.
    """
    tos_path = os.path.join(LEGAL_DOCS_DIR, "TERMS_OF_SERVICE.md")

    if not os.path.exists(tos_path):
        raise HTTPException(status_code=404, detail="Terms of Service not found")

    with open(tos_path, "r") as f:
        content = f.read()

    return LegalDocumentResponse(
        title="Terms of Service",
        content=content,
        last_updated="2026-02-02",
        version="1.0"
    )


@router.get("/privacy-policy", response_model=LegalDocumentResponse)
async def get_privacy_policy():
    """
    Get the Privacy Policy document.

    Returns the current Privacy Policy in markdown format.
    """
    policy_path = os.path.join(LEGAL_DOCS_DIR, "PRIVACY_POLICY.md")

    if not os.path.exists(policy_path):
        raise HTTPException(status_code=404, detail="Privacy Policy not found")

    with open(policy_path, "r") as f:
        content = f.read()

    return LegalDocumentResponse(
        title="Privacy Policy",
        content=content,
        last_updated="2026-02-02",
        version="1.0"
    )


@router.get("/acceptance-required")
async def check_acceptance_required():
    """
    Check if the user needs to accept updated legal documents.

    Returns the latest versions and whether acceptance is required.
    """
    return {
        "terms_of_service": {
            "version": "1.0",
            "last_updated": "2026-02-02",
            "url": "/api/v1/legal/terms-of-service"
        },
        "privacy_policy": {
            "version": "1.0",
            "last_updated": "2026-02-02",
            "url": "/api/v1/legal/privacy-policy"
        }
    }
