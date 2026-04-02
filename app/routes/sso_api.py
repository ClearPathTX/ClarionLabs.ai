"""
SSO/SAML/OIDC Authentication Routes

Enterprise Single Sign-On endpoints for SAML 2.0 and OpenID Connect.

Public endpoints:
  GET  /sso/check-domain       — Check if email domain has SSO configured
  GET  /sso/saml/login/{slug}  — Initiate SAML login (redirect to IdP)
  POST /sso/saml/acs/{slug}    — SAML Assertion Consumer Service callback
  GET  /sso/saml/metadata/{slug} — SP metadata XML
  GET  /sso/oidc/login/{slug}  — Initiate OIDC login (redirect to provider)
  GET  /sso/oidc/callback/{slug} — OIDC authorization code callback

Admin endpoints (require admin role):
  GET    /sso/admin/config     — Get SSO configuration
  PUT    /sso/admin/config     — Update SSO configuration
  POST   /sso/admin/test       — Test SSO configuration
  DELETE /sso/admin/config     — Disable SSO
"""

from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Form
from fastapi.responses import RedirectResponse, Response
from loguru import logger
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.encryption import encrypt_token
from app.core.saas_security import create_saas_access_token, create_saas_refresh_token
from app.core.tenant import TenantContext
from app.core.feature_gate import require_admin_role
from app.db.session import get_db
from app.models.sqlalchemy_models import Organization
from app.services.audit_service import log_audit, get_client_ip, ACTION_CREATE, ACTION_UPDATE, ACTION_DELETE
from app.services import sso_service

router = APIRouter(prefix="/sso", tags=["SSO Authentication"])


# =============================================================================
# Pydantic Schemas
# =============================================================================

class SSODomainCheckResponse(BaseModel):
    sso_enabled: bool
    provider_type: Optional[str] = None
    org_slug: Optional[str] = None


class SSOConfigUpdate(BaseModel):
    enabled: bool = True
    enforce_sso: bool = False
    provider_type: str = Field(..., pattern="^(saml|oidc)$")
    allowed_domains: list[str] = Field(..., min_length=1)
    saml: Optional[dict] = None
    oidc: Optional[dict] = None


class SSOConfigResponse(BaseModel):
    enabled: bool = False
    enforce_sso: bool = False
    provider_type: Optional[str] = None
    allowed_domains: list[str] = []
    saml: Optional[dict] = None
    oidc: Optional[dict] = None
    sp_metadata_url: Optional[str] = None


class SSOTestResponse(BaseModel):
    success: bool
    error: Optional[str] = None


# =============================================================================
# Public Endpoints
# =============================================================================

@router.get("/check-domain", response_model=SSODomainCheckResponse)
async def check_sso_domain(
    email: str = Query(..., description="Email address to check for SSO"),
    db: Session = Depends(get_db),
):
    """Check if an email domain has SSO configured for any organization."""
    org = sso_service.get_org_by_email_domain(db, email)

    if not org:
        return SSODomainCheckResponse(sso_enabled=False)

    cfg = org.sso_config or {}
    return SSODomainCheckResponse(
        sso_enabled=True,
        provider_type=cfg.get("provider_type"),
        org_slug=org.slug,
    )


# =============================================================================
# SAML Endpoints
# =============================================================================

@router.get("/saml/login/{org_slug}")
async def saml_login(
    org_slug: str,
    request: Request,
    db: Session = Depends(get_db),
):
    """Initiate SAML login by redirecting to the IdP."""
    org, cfg = sso_service.get_org_sso_config(db, org_slug)

    if not org:
        raise HTTPException(status_code=404, detail="Organization not found")
    if not cfg or cfg.get("provider_type") != "saml":
        raise HTTPException(status_code=400, detail="SAML SSO not configured for this organization")

    try:
        redirect_url, request_id = sso_service.build_saml_auth_request(org, str(request.url))
        logger.info(f"SAML login initiated for org {org_slug}, request_id={request_id}")
        return RedirectResponse(url=redirect_url, status_code=302)
    except Exception as e:
        logger.error(f"SAML login failed for org {org_slug}: {e}")
        raise HTTPException(status_code=500, detail="Failed to initiate SAML login")


@router.post("/saml/acs/{org_slug}")
async def saml_acs(
    org_slug: str,
    request: Request,
    db: Session = Depends(get_db),
):
    """
    SAML Assertion Consumer Service (ACS) callback.

    Receives the SAML Response from the IdP via form POST,
    validates the assertion, provisions/links user, and redirects
    to the frontend with JWT tokens.
    """
    org, cfg = sso_service.get_org_sso_config(db, org_slug)

    if not org:
        raise HTTPException(status_code=404, detail="Organization not found")
    if not cfg or cfg.get("provider_type") != "saml":
        raise HTTPException(status_code=400, detail="SAML SSO not configured")

    # Parse form data (SAML Response comes as form POST)
    form_data = await request.form()
    saml_response = form_data.get("SAMLResponse")

    if not saml_response:
        raise HTTPException(status_code=400, detail="Missing SAMLResponse in form data")

    try:
        user = sso_service.process_saml_response(
            db=db,
            org=org,
            saml_response=saml_response,
            request_url=str(request.url),
        )

        # Update last_login
        from datetime import datetime
        user.last_login = datetime.utcnow()

        # Generate JWT tokens (same as password login flow)
        access_token = create_saas_access_token(user.id, user.email)
        refresh_token = create_saas_refresh_token(
            db=db,
            user_id=user.id,
            user_agent=request.headers.get("user-agent"),
            ip_address=get_client_ip(request),
        )

        db.commit()

        # Audit log
        log_audit(
            db=db,
            org_id=org.id,
            user_id=user.id,
            action="sso_login",
            resource_type="user",
            resource_id=str(user.id),
            ip_address=get_client_ip(request),
            changes={"provider": "saml", "org_slug": org_slug},
        )
        db.commit()

        logger.info(f"SAML SSO login successful for user {user.id} in org {org_slug}")

        # Redirect to frontend callback with tokens in URL fragment
        frontend_url = settings.FRONTEND_URL.rstrip("/")
        redirect_url = (
            f"{frontend_url}/sso/callback"
            f"#token={access_token}&refresh={refresh_token}&user_id={user.id}"
        )
        return RedirectResponse(url=redirect_url, status_code=302)

    except ValueError as e:
        logger.warning(f"SAML assertion validation failed for org {org_slug}: {e}")
        frontend_url = settings.FRONTEND_URL.rstrip("/")
        return RedirectResponse(
            url=f"{frontend_url}/login?sso_error=SSO+authentication+failed.+Please+try+again+or+contact+your+administrator.", status_code=302
        )
    except Exception as e:
        logger.error(f"SAML ACS processing error for org {org_slug}: {e}")
        frontend_url = settings.FRONTEND_URL.rstrip("/")
        return RedirectResponse(
            url=f"{frontend_url}/login?sso_error=SSO+authentication+failed.+Please+try+again+or+contact+your+administrator.", status_code=302
        )


@router.get("/saml/metadata/{org_slug}")
async def saml_metadata(
    org_slug: str,
    db: Session = Depends(get_db),
):
    """Return SP metadata XML for the organization's SAML configuration."""
    org, cfg = sso_service.get_org_sso_config(db, org_slug)

    if not org:
        raise HTTPException(status_code=404, detail="Organization not found")
    if not cfg or cfg.get("provider_type") != "saml":
        raise HTTPException(status_code=400, detail="SAML SSO not configured")

    try:
        metadata_xml = sso_service.generate_sp_metadata(org)
        return Response(content=metadata_xml, media_type="application/xml")
    except Exception as e:
        logger.error(f"SP metadata generation failed for org {org_slug}: {e}")
        raise HTTPException(status_code=500, detail="Failed to generate SP metadata")


# =============================================================================
# OIDC Endpoints
# =============================================================================

@router.get("/oidc/login/{org_slug}")
async def oidc_login(
    org_slug: str,
    request: Request,
    db: Session = Depends(get_db),
):
    """Initiate OIDC login by redirecting to the provider."""
    org, cfg = sso_service.get_org_sso_config(db, org_slug)

    if not org:
        raise HTTPException(status_code=404, detail="Organization not found")
    if not cfg or cfg.get("provider_type") != "oidc":
        raise HTTPException(status_code=400, detail="OIDC SSO not configured for this organization")

    try:
        redirect_url, state, nonce = sso_service.build_oidc_auth_url(org)
        logger.info(f"OIDC login initiated for org {org_slug}")
        return RedirectResponse(url=redirect_url, status_code=302)
    except Exception as e:
        logger.error(f"OIDC login failed for org {org_slug}: {e}")
        raise HTTPException(status_code=500, detail="Failed to initiate OIDC login")


@router.get("/oidc/callback/{org_slug}")
async def oidc_callback(
    org_slug: str,
    code: str = Query(...),
    state: str = Query(...),
    request: Request = None,
    db: Session = Depends(get_db),
):
    """OIDC authorization code callback."""
    org, cfg = sso_service.get_org_sso_config(db, org_slug)

    if not org:
        raise HTTPException(status_code=404, detail="Organization not found")
    if not cfg or cfg.get("provider_type") != "oidc":
        raise HTTPException(status_code=400, detail="OIDC SSO not configured")

    try:
        user = sso_service.process_oidc_callback(
            db=db, org=org, code=code, state=state
        )

        # Generate JWT tokens
        access_token = create_saas_access_token(user.id, user.email)
        refresh_token = create_saas_refresh_token(
            db=db,
            user_id=user.id,
            user_agent=request.headers.get("user-agent") if request else None,
            ip_address=get_client_ip(request) if request else None,
        )

        db.commit()

        # Audit log
        log_audit(
            db=db,
            org_id=org.id,
            user_id=user.id,
            action="sso_login",
            resource_type="user",
            resource_id=str(user.id),
            ip_address=get_client_ip(request) if request else None,
            changes={"provider": "oidc", "org_slug": org_slug},
        )
        db.commit()

        logger.info(f"OIDC SSO login successful for user {user.id} in org {org_slug}")

        frontend_url = settings.FRONTEND_URL.rstrip("/")
        redirect_url = (
            f"{frontend_url}/sso/callback"
            f"#token={access_token}&refresh={refresh_token}&user_id={user.id}"
        )
        return RedirectResponse(url=redirect_url, status_code=302)

    except ValueError as e:
        logger.warning(f"OIDC callback validation failed for org {org_slug}: {e}")
        frontend_url = settings.FRONTEND_URL.rstrip("/")
        return RedirectResponse(
            url=f"{frontend_url}/login?sso_error=SSO+authentication+failed.+Please+try+again+or+contact+your+administrator.", status_code=302
        )
    except Exception as e:
        logger.error(f"OIDC callback error for org {org_slug}: {e}")
        frontend_url = settings.FRONTEND_URL.rstrip("/")
        return RedirectResponse(
            url=f"{frontend_url}/login?sso_error=SSO+authentication+failed.+Please+try+again+or+contact+your+administrator.", status_code=302
        )


# =============================================================================
# Admin Endpoints (require admin/owner role)
# =============================================================================

@router.get("/admin/config", response_model=SSOConfigResponse)
async def get_sso_config(
    ctx: TenantContext = Depends(require_admin_role),
    db: Session = Depends(get_db),
):
    """Get the current SSO configuration for the organization."""
    org = ctx.organization
    cfg = org.sso_config or {}

    response = SSOConfigResponse(
        enabled=cfg.get("enabled", False),
        enforce_sso=cfg.get("enforce_sso", False),
        provider_type=cfg.get("provider_type"),
        allowed_domains=cfg.get("allowed_domains", []),
    )

    # Include provider-specific config (mask secrets)
    if cfg.get("provider_type") == "saml":
        saml = cfg.get("saml", {})
        response.saml = {
            "idp_entity_id": saml.get("idp_entity_id", ""),
            "idp_sso_url": saml.get("idp_sso_url", ""),
            "idp_certificate": "***" if saml.get("idp_certificate") else "",
            "idp_metadata_url": saml.get("idp_metadata_url", ""),
            "attribute_mapping": saml.get("attribute_mapping", {}),
            "role_mapping": saml.get("role_mapping", {}),
        }
        response.sp_metadata_url = f"{settings.SSO_ACS_URL_BASE.replace('/saml/acs', '/saml/metadata')}/{org.slug}"

    elif cfg.get("provider_type") == "oidc":
        oidc = cfg.get("oidc", {})
        response.oidc = {
            "client_id": oidc.get("client_id", ""),
            "client_secret_encrypted": "***" if oidc.get("client_secret_encrypted") else "",
            "discovery_url": oidc.get("discovery_url", ""),
            "scopes": oidc.get("scopes", ["openid", "email", "profile"]),
        }

    return response


@router.put("/admin/config", response_model=SSOConfigResponse)
async def update_sso_config(
    config: SSOConfigUpdate,
    request: Request,
    ctx: TenantContext = Depends(require_admin_role),
    db: Session = Depends(get_db),
):
    """Update SSO configuration for the organization."""
    org = ctx.organization

    # Validate config
    config_dict = config.model_dump(exclude_none=True)
    errors = sso_service.validate_sso_config(config_dict)
    if errors:
        raise HTTPException(status_code=422, detail={"errors": errors})

    # Encrypt OIDC client secret if provided in plaintext
    if config.oidc and config.oidc.get("client_secret"):
        config_dict["oidc"]["client_secret_encrypted"] = encrypt_token(
            config.oidc["client_secret"]
        )
        config_dict["oidc"].pop("client_secret", None)

    org.sso_config = config_dict
    db.commit()

    log_audit(
        db=db,
        org_id=org.id,
        user_id=ctx.user.id,
        action=ACTION_UPDATE,
        resource_type="sso_config",
        ip_address=get_client_ip(request),
        changes={"provider_type": config.provider_type, "enforce_sso": config.enforce_sso},
    )
    db.commit()

    logger.info(f"SSO config updated for org {org.slug} by user {ctx.user.id}")

    # Return the updated config via the GET endpoint logic
    return await get_sso_config(ctx=ctx, db=db)


@router.post("/admin/test", response_model=SSOTestResponse)
async def test_sso_config(
    ctx: TenantContext = Depends(require_admin_role),
    db: Session = Depends(get_db),
):
    """Test the current SSO configuration."""
    org = ctx.organization

    if not org.sso_config or not org.sso_config.get("enabled"):
        return SSOTestResponse(success=False, error="SSO is not configured or not enabled")

    provider_type = org.sso_config.get("provider_type")

    if provider_type == "saml":
        result = sso_service.test_saml_config(org)
        return SSOTestResponse(**result)
    elif provider_type == "oidc":
        # For OIDC, validate that we can fetch the discovery document
        try:
            import httpx
            discovery_url = org.sso_config.get("oidc", {}).get("discovery_url", "")
            sso_service._validate_discovery_url(discovery_url)
            resp = httpx.get(discovery_url, timeout=10)
            if resp.status_code == 200:
                doc = resp.json()
                if "authorization_endpoint" in doc and "token_endpoint" in doc:
                    return SSOTestResponse(success=True)
                return SSOTestResponse(success=False, error="Discovery document missing required endpoints")
            return SSOTestResponse(success=False, error=f"Discovery fetch returned HTTP {resp.status_code}")
        except Exception as e:
            return SSOTestResponse(success=False, error=str(e))

    return SSOTestResponse(success=False, error=f"Unknown provider type: {provider_type}")


@router.delete("/admin/config")
async def delete_sso_config(
    request: Request,
    ctx: TenantContext = Depends(require_admin_role),
    db: Session = Depends(get_db),
):
    """Disable and remove SSO configuration for the organization."""
    org = ctx.organization

    if not org.sso_config:
        raise HTTPException(status_code=404, detail="No SSO configuration found")

    org.sso_config = None
    db.commit()

    log_audit(
        db=db,
        org_id=org.id,
        user_id=ctx.user.id,
        action=ACTION_DELETE,
        resource_type="sso_config",
        ip_address=get_client_ip(request),
    )
    db.commit()

    logger.info(f"SSO config deleted for org {org.slug} by user {ctx.user.id}")

    return {"status": "ok", "message": "SSO configuration removed"}