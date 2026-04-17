"""
SSO/SAML/OIDC Service Layer

Handles enterprise Single Sign-On logic:
- SAML 2.0 (Okta, Azure AD) via python3-saml
- OIDC (Google Workspace) via authlib
- JIT user provisioning on first SSO login
- Email domain → organization resolution
- SAML attribute → role mapping
"""

import ipaddress
import json
import os
import re
import secrets
from datetime import datetime
from typing import Optional, Tuple
from urllib.parse import urlparse

import redis
from loguru import logger
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.encryption import decrypt_token

from app.models.sqlalchemy_models import User, Organization, OrganizationMember

# Redis for SAML request ID replay prevention
REDIS_URL = os.getenv("REDIS_URL", "redis://localhost:6379/0")
SAML_REQUEST_PREFIX = "saml_request:"
SAML_REQUEST_TTL = 600  # 10 minutes
OIDC_STATE_PREFIX = "oidc_state:"
OIDC_STATE_TTL = 600
OIDC_DISCOVERY_PREFIX = "oidc_discovery:"
OIDC_JWKS_PREFIX = "oidc_jwks:"
OIDC_DISCOVERY_TTL = 3600  # 1 hour


_BLOCKED_HOSTS = {"localhost", "127.0.0.1", "::1", "0.0.0.0", "metadata.google.internal", "169.254.169.254"}
_DOMAIN_RE = re.compile(r"^[a-zA-Z0-9]([a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?(\.[a-zA-Z0-9]([a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?)*\.[a-zA-Z]{2,}$")


def _validate_discovery_url(url: str) -> None:
    """Reject non-HTTPS URLs and URLs pointing to internal/private addresses."""
    parsed = urlparse(url)
    if parsed.scheme != "https":
        raise ValueError(f"Discovery URL must use HTTPS, got: {parsed.scheme}")
    hostname = parsed.hostname or ""
    if hostname.lower() in _BLOCKED_HOSTS:
        raise ValueError("Discovery URL must not point to localhost or internal addresses")
    try:
        ip = ipaddress.ip_address(hostname)
    except ValueError:
        return  # hostname is a domain name, not an IP literal — that is fine
    if ip.is_private or ip.is_loopback or ip.is_link_local:
        raise ValueError("Discovery URL must not resolve to a private/loopback address")


def _get_redis_client():
    """Get Redis client with fallback for local development."""
    try:
        client = redis.from_url(REDIS_URL, decode_responses=True)
        client.ping()
        return client
    except Exception:
        logger.warning("Redis unavailable for SSO state management")
        return None


def _fetch_oidc_discovery(discovery_url: str) -> dict:
    """Fetch the OIDC discovery document, with Redis caching."""
    import httpx

    _validate_discovery_url(discovery_url)
    r = _get_redis_client()
    cache_key = f"{OIDC_DISCOVERY_PREFIX}{discovery_url}"
    if r:
        cached = r.get(cache_key)
        if cached:
            try:
                return json.loads(cached)
            except (ValueError, TypeError):
                pass
    discovery = httpx.get(discovery_url, timeout=10).json()
    if r:
        try:
            r.setex(cache_key, OIDC_DISCOVERY_TTL, json.dumps(discovery))
        except Exception as e:
            logger.warning(f"Failed to cache OIDC discovery: {e}")
    return discovery


def _fetch_oidc_jwks(jwks_uri: str) -> dict:
    """Fetch the OIDC JWKS document, with Redis caching."""
    import httpx

    r = _get_redis_client()
    cache_key = f"{OIDC_JWKS_PREFIX}{jwks_uri}"
    if r:
        cached = r.get(cache_key)
        if cached:
            try:
                return json.loads(cached)
            except (ValueError, TypeError):
                pass
    jwks = httpx.get(jwks_uri, timeout=10).json()
    if r:
        try:
            r.setex(cache_key, OIDC_DISCOVERY_TTL, json.dumps(jwks))
        except Exception as e:
            logger.warning(f"Failed to cache OIDC JWKS: {e}")
    return jwks


# =============================================================================
# Organization Domain Resolution
# =============================================================================

def get_org_by_email_domain(db: Session, email: str) -> Optional[Organization]:
    """Find an organization whose sso_config.allowed_domains includes the email's domain."""
    domain = email.rsplit("@", 1)[-1].lower() if "@" in email else None
    if not domain:
        return None

    # On Postgres use a JSONB containment query so the DB filters by domain
    # (works with a GIN index on sso_config). Fallback to in-Python filtering
    # for SQLite test harness which compiles JSONB to TEXT.
    dialect = db.bind.dialect.name if db.bind is not None else ""
    if dialect == "postgresql":
        from sqlalchemy import and_, text
        candidates = db.query(Organization).filter(
            Organization.status == "active",
            Organization.sso_config.isnot(None),
            text("sso_config -> 'allowed_domains' @> :dom").bindparams(dom=json.dumps([domain])),
        ).all()
    else:
        candidates = db.query(Organization).filter(
            Organization.sso_config.isnot(None),
            Organization.status == "active",
        ).all()

    for org in candidates:
        cfg = org.sso_config or {}
        if not cfg.get("enabled"):
            continue
        allowed = [d.lower() for d in cfg.get("allowed_domains", [])]
        if domain in allowed:
            return org

    return None


def get_org_sso_config(db: Session, org_slug: str) -> Tuple[Optional[Organization], Optional[dict]]:
    """Fetch an organization by slug and return its SSO config."""
    org = db.query(Organization).filter(
        Organization.slug == org_slug,
        Organization.status == "active",
    ).first()

    if not org or not org.sso_config:
        return org, None

    cfg = org.sso_config
    if not cfg.get("enabled"):
        return org, None

    return org, cfg


# =============================================================================
# SAML Helpers
# =============================================================================

def build_saml_settings(org: Organization) -> dict:
    """
    Build the python3-saml settings dict from an Organization's sso_config.

    Returns the dict expected by OneLogin_Saml2_Auth.
    """
    cfg = org.sso_config or {}
    saml = cfg.get("saml", {})

    sp_entity_id = getattr(settings, "SSO_SP_ENTITY_ID", "https://app.clarionlabs.ai")
    acs_base = getattr(settings, "SSO_ACS_URL_BASE", "https://api.clarionlabs.ai/sso/saml/acs")

    return {
        "strict": True,
        "debug": False,
        "sp": {
            "entityId": sp_entity_id,
            "assertionConsumerService": {
                "url": f"{acs_base}/{org.slug}",
                "binding": "urn:oasis:names:tc:SAML:2.0:bindings:HTTP-POST",
            },
            "NameIDFormat": "urn:oasis:names:tc:SAML:1.1:nameid-format:emailAddress",
        },
        "idp": {
            "entityId": saml.get("idp_entity_id", ""),
            "singleSignOnService": {
                "url": saml.get("idp_sso_url", ""),
                "binding": "urn:oasis:names:tc:SAML:2.0:bindings:HTTP-Redirect",
            },
            "x509cert": saml.get("idp_certificate", ""),
        },
        "security": {
            "authnRequestsSigned": False,
            "wantAssertionsSigned": True,
            "wantNameIdEncrypted": False,
        },
    }


def build_saml_request_data(request_url: str, post_data: Optional[dict] = None) -> dict:
    """Build the request data dict expected by python3-saml from a FastAPI request."""
    parsed = urlparse(request_url)
    if not parsed.hostname:
        raise ValueError(f"Cannot parse host from request URL: {request_url}")
    return {
        "https": "on" if parsed.scheme == "https" else "off",
        "http_host": parsed.hostname,
        "server_port": str(parsed.port or (443 if parsed.scheme == "https" else 80)),
        "script_name": parsed.path,
        "get_data": dict(),
        "post_data": post_data or dict(),
    }


def store_saml_request_id(org_id: str, request_id: str) -> None:
    """Store SAML AuthnRequest ID in Redis for replay prevention."""
    r = _get_redis_client()
    if r:
        key = f"{SAML_REQUEST_PREFIX}{org_id}:{request_id}"
        r.setex(key, SAML_REQUEST_TTL, "1")


def validate_saml_request_id(org_id: str, request_id: str) -> bool:
    """Check and consume a stored SAML request ID. Returns True if valid."""
    r = _get_redis_client()
    if not r:
        env = os.getenv("ENVIRONMENT", "production")
        if env in ("production", "staging"):
            logger.error("Redis unavailable in production — SAML replay protection DENIED")
            return False
        logger.warning("Redis unavailable in development — skipping SAML request ID validation")
        return True

    key = f"{SAML_REQUEST_PREFIX}{org_id}:{request_id}"
    result = r.delete(key)
    return result > 0


def generate_sp_metadata(org: Organization) -> str:
    """Generate SP metadata XML for the organization."""
    from onelogin.saml2.settings import OneLogin_Saml2_Settings

    saml_settings = build_saml_settings(org)
    osl_settings = OneLogin_Saml2_Settings(saml_settings, sp_validation_only=True)
    metadata = osl_settings.get_sp_metadata()
    errors = osl_settings.validate_metadata(metadata)

    if errors:
        logger.error(f"SP metadata validation errors for org {org.slug}: {errors}")

    return metadata.decode("utf-8") if isinstance(metadata, bytes) else metadata


def build_saml_auth_request(org: Organization, request_url: str) -> Tuple[str, str]:
    """
    Build a SAML AuthnRequest and return (redirect_url, request_id).

    The redirect_url is the IdP SSO URL with the encoded AuthnRequest.
    """
    from onelogin.saml2.auth import OneLogin_Saml2_Auth

    saml_settings = build_saml_settings(org)
    req_data = build_saml_request_data(request_url)
    auth = OneLogin_Saml2_Auth(req_data, saml_settings)

    redirect_url = auth.login(return_to=None)
    request_id = auth.get_last_request_id()

    # Store for replay prevention
    store_saml_request_id(org.id, request_id)

    return redirect_url, request_id


def process_saml_response(
    db: Session,
    org: Organization,
    saml_response: str,
    request_url: str,
) -> User:
    """
    Validate a SAML assertion and return the authenticated user.

    JIT-provisions a new user if one doesn't exist, or links SSO
    identity to an existing user matched by email.

    Raises ValueError on validation failure.
    """
    from onelogin.saml2.auth import OneLogin_Saml2_Auth

    cfg = org.sso_config or {}
    saml_cfg = cfg.get("saml", {})
    saml_settings = build_saml_settings(org)

    req_data = build_saml_request_data(request_url, post_data={"SAMLResponse": saml_response})
    auth = OneLogin_Saml2_Auth(req_data, saml_settings)
    auth.process_response()

    errors = auth.get_errors()
    if errors:
        error_reason = auth.get_last_error_reason()
        logger.error(f"SAML validation failed for org {org.slug}: {errors} — {error_reason}")
        raise ValueError(f"SAML validation failed: {', '.join(errors)}")

    if not auth.is_authenticated():
        raise ValueError("SAML assertion did not authenticate the user")

    # Replay protection: SP-initiated SAML must include InResponseTo and that
    # request ID must match one we issued. Reject IdP-initiated and stripped
    # responses outright.
    response_request_id = auth.get_last_response_in_response_to()
    if not response_request_id:
        logger.warning(f"SAML response missing InResponseTo for org {org.slug}")
        raise ValueError("SAML response missing InResponseTo (IdP-initiated SSO not allowed)")
    if not validate_saml_request_id(str(org.id), response_request_id):
        logger.warning(f"SAML replay detected or unknown request ID for org {org.slug}: {response_request_id}")
        raise ValueError("SAML response failed replay validation")

    # Extract attributes
    name_id = auth.get_nameid()
    attributes = auth.get_attributes()
    attr_map = saml_cfg.get("attribute_mapping", {})

    email = _extract_attribute(attributes, attr_map.get("email"), fallback=name_id)
    first_name = _extract_attribute(attributes, attr_map.get("first_name"), fallback="")
    last_name = _extract_attribute(attributes, attr_map.get("last_name"), fallback="")

    if not email:
        raise ValueError("SAML assertion missing email attribute")

    email = email.lower().strip()

    # Determine role from SAML groups
    role = _resolve_role_from_attributes(attributes, saml_cfg.get("role_mapping", {}))

    # Find or provision user
    user = _find_user_by_email(db, email)

    if user:
        return link_existing_user(db, user, org, "saml", name_id, role)
    else:
        return jit_provision_user(
            db, org, email, first_name, last_name, "saml", name_id, role
        )


def _extract_attribute(attributes: dict, attr_name: Optional[str], fallback: str = "") -> str:
    """Extract a single value from SAML attributes dict."""
    if not attr_name:
        return fallback

    values = attributes.get(attr_name, [])
    if values and isinstance(values, list):
        return values[0]
    elif values and isinstance(values, str):
        return values
    return fallback


def _resolve_role_from_attributes(attributes: dict, role_mapping: dict) -> str:
    """Map SAML group attributes to an organization role."""
    if not role_mapping:
        return "member"

    # Look for group membership in common SAML group attributes
    group_attrs = ["groups", "memberOf", "http://schemas.xmlsoap.org/claims/Group",
                   "http://schemas.microsoft.com/ws/2008/06/identity/claims/groups"]

    user_groups = set()
    for attr in group_attrs:
        vals = attributes.get(attr, [])
        if isinstance(vals, list):
            user_groups.update(v.lower() for v in vals)
        elif isinstance(vals, str):
            user_groups.add(vals.lower())

    admin_groups = {g.lower() for g in role_mapping.get("admin_groups", [])}
    if admin_groups & user_groups:
        return "admin"

    return role_mapping.get("default_role", "member")


# =============================================================================
# OIDC Helpers
# =============================================================================

def _oidc_redirect_uri(org_slug: str) -> str:
    """Compute the OIDC callback URL for an org."""
    base = getattr(
        settings,
        "SSO_OIDC_CALLBACK_BASE",
        "https://api.clarionlabs.ai/sso/oidc/callback",
    ).rstrip("/")
    return f"{base}/{org_slug}"


def store_oidc_state(org_id: str, state: str, nonce: str) -> None:
    """Store OIDC state + nonce in Redis."""
    r = _get_redis_client()
    if r:
        key = f"{OIDC_STATE_PREFIX}{org_id}:{state}"
        r.setex(key, OIDC_STATE_TTL, nonce)


def validate_oidc_state(org_id: str, state: str) -> Optional[str]:
    """Validate and consume OIDC state. Returns nonce if valid."""
    r = _get_redis_client()
    if not r:
        env = os.getenv("ENVIRONMENT", "production")
        if env in ("production", "staging"):
            logger.error("Redis unavailable in production — OIDC state validation DENIED")
            return None
        logger.warning("Redis unavailable in development — skipping OIDC state validation")
        return "fallback"

    key = f"{OIDC_STATE_PREFIX}{org_id}:{state}"
    nonce = r.get(key)
    if nonce:
        r.delete(key)
    return nonce


def build_oidc_auth_url(org: Organization) -> Tuple[str, str, str]:
    """
    Build an OIDC authorization URL.

    Returns (redirect_url, state, nonce).
    """
    from authlib.integrations.requests_client import OAuth2Session

    cfg = org.sso_config or {}
    oidc = cfg.get("oidc", {})

    client_id = oidc.get("client_id", "")
    discovery_url = oidc.get("discovery_url", "")
    scopes = oidc.get("scopes", ["openid", "email", "profile"])

    redirect_uri = _oidc_redirect_uri(org.slug)

    state = secrets.token_urlsafe(32)
    nonce = secrets.token_urlsafe(32)

    discovery = _fetch_oidc_discovery(discovery_url)
    authorization_endpoint = discovery.get("authorization_endpoint", "")

    session = OAuth2Session(client_id=client_id, redirect_uri=redirect_uri, scope=" ".join(scopes))
    url, _ = session.create_authorization_url(
        authorization_endpoint,
        state=state,
        nonce=nonce,
    )

    store_oidc_state(org.id, state, nonce)

    return url, state, nonce


def process_oidc_callback(
    db: Session,
    org: Organization,
    code: str,
    state: str,
) -> User:
    """
    Exchange OIDC authorization code for tokens, validate, and provision user.

    Raises ValueError on validation failure.
    """
    import httpx
    from authlib.jose import jwt as authlib_jwt

    cfg = org.sso_config or {}
    oidc = cfg.get("oidc", {})

    # Validate state
    nonce = validate_oidc_state(org.id, state)
    if not nonce:
        raise ValueError("Invalid or expired OIDC state parameter")

    client_id = oidc.get("client_id", "")
    client_secret_enc = oidc.get("client_secret_encrypted", "")
    discovery_url = oidc.get("discovery_url", "")

    try:
        client_secret = decrypt_token(client_secret_enc)
    except Exception:
        raise ValueError("Failed to decrypt OIDC client secret")

    discovery = _fetch_oidc_discovery(discovery_url)
    token_endpoint = discovery.get("token_endpoint", "")
    jwks_uri = discovery.get("jwks_uri", "")

    redirect_uri = _oidc_redirect_uri(org.slug)

    # Exchange code for tokens
    token_response = httpx.post(
        token_endpoint,
        data={
            "grant_type": "authorization_code",
            "code": code,
            "redirect_uri": redirect_uri,
            "client_id": client_id,
            "client_secret": client_secret,
        },
        timeout=10,
    )

    if token_response.status_code != 200:
        raise ValueError(f"OIDC token exchange failed: {token_response.text}")

    token_data = token_response.json()
    id_token = token_data.get("id_token")
    if not id_token:
        raise ValueError("OIDC response missing id_token")

    # Fetch JWKS (cached) and validate ID token
    jwks = _fetch_oidc_jwks(jwks_uri)
    claims = authlib_jwt.decode(id_token, jwks)
    claims.validate()

    # Validate audience matches our client_id
    token_aud = claims.get("aud")
    if isinstance(token_aud, list):
        if client_id not in token_aud:
            raise ValueError("OIDC ID token audience mismatch")
    elif token_aud != client_id:
        raise ValueError("OIDC ID token audience mismatch")

    # Validate issuer matches discovery document
    expected_issuer = discovery.get("issuer", "")
    if claims.get("iss") != expected_issuer:
        raise ValueError("OIDC ID token issuer mismatch")

    # Validate nonce matches stored nonce (CSRF protection)
    if claims.get("nonce") != nonce:
        raise ValueError("OIDC ID token nonce mismatch")

    email = claims.get("email", "").lower().strip()
    if not email:
        raise ValueError("OIDC ID token missing email claim")

    first_name = claims.get("given_name", "")
    last_name = claims.get("family_name", "")
    sub = claims.get("sub", "")

    # Determine role (OIDC doesn't typically have group claims, use default)
    role_mapping = cfg.get("oidc", {}).get("role_mapping", {})
    role = role_mapping.get("default_role", "member")

    # Find or provision user
    user = _find_user_by_email(db, email)

    if user:
        return link_existing_user(db, user, org, "oidc", sub, role)
    else:
        return jit_provision_user(
            db, org, email, first_name, last_name, "oidc", sub, role
        )


# =============================================================================
# User Provisioning
# =============================================================================

def _find_user_by_email(db: Session, email: str) -> Optional[User]:
    """Find a user by email."""
    from sqlalchemy import func
    return db.query(User).filter(
        func.lower(User.email) == email.strip().lower(),
    ).first()


def jit_provision_user(
    db: Session,
    org: Organization,
    email: str,
    first_name: str,
    last_name: str,
    sso_provider: str,
    sso_subject_id: str,
    role: str = "member",
) -> User:
    """
    Just-In-Time provision a new user from SSO assertion.

    Creates User + OrganizationMember in the same transaction.
    The user is auto-verified (IdP already verified their identity).
    Password is set to a random unusable value.
    """
    from app.core.saas_security import get_password_hash

    # Generate unusable password (user must use SSO to login)
    unusable_password = get_password_hash(secrets.token_urlsafe(64))

    user = User(
        email=email.strip().lower(),
        hashed_password=unusable_password,
        full_name=f"{first_name} {last_name}".strip() or email.split("@")[0],
        first_name=first_name,
        last_name=last_name,
        user_type="saas",
        is_active=True,
        is_email_verified=True,  # IdP already verified identity
        sso_provider=sso_provider,
        sso_subject_id=sso_subject_id,
        sso_linked_at=datetime.utcnow(),
    )

    try:
        db.add(user)
        db.flush()  # Get user.id
    except IntegrityError:
        db.rollback()
        # Concurrent SSO login already created this user — link instead
        logger.info(f"JIT provisioning race resolved — user already exists: {email}")
        existing = _find_user_by_email(db, email)
        if existing:
            return link_existing_user(db, existing, org, sso_provider, sso_subject_id, role)
        raise ValueError("User creation conflict but user not found after rollback")

    # Create organization membership
    member = OrganizationMember(
        organization_id=org.id,
        user_id=user.id,
        role=role,
        status="active",
    )
    db.add(member)

    logger.info(f"JIT provisioned SSO user {user.id} ({sso_provider}) for org {org.slug} with role {role}")

    return user


def link_existing_user(
    db: Session,
    user: User,
    org: Organization,
    sso_provider: str,
    sso_subject_id: str,
    role: str = "member",
) -> User:
    """
    Link an SSO identity to an existing user.

    If the user isn't a member of the org yet, creates the membership.
    Updates SSO fields if not already set.
    """
    # Link SSO identity if not already linked
    if not user.sso_provider:
        user.sso_provider = sso_provider
        user.sso_subject_id = sso_subject_id
        user.sso_linked_at = datetime.utcnow()

    # Ensure user is a member of this org
    existing_member = db.query(OrganizationMember).filter(
        OrganizationMember.user_id == user.id,
        OrganizationMember.organization_id == org.id,
    ).first()

    if not existing_member:
        member = OrganizationMember(
            organization_id=org.id,
            user_id=user.id,
            role=role,
            status="active",
        )
        db.add(member)
        logger.info(f"Added existing user {user.id} to org {org.slug} via SSO")

    # Mark email as verified if not already (IdP vouches for identity)
    if not user.is_email_verified:
        user.is_email_verified = True

    user.last_login = datetime.utcnow()

    return user


# =============================================================================
# SSO Config Validation
# =============================================================================

def validate_sso_config(config: dict) -> list[str]:
    """Validate an SSO config dict. Returns list of error messages (empty = valid)."""
    errors = []

    provider_type = config.get("provider_type")
    if provider_type not in ("saml", "oidc"):
        errors.append("provider_type must be 'saml' or 'oidc'")

    allowed_domains = config.get("allowed_domains", [])
    if not allowed_domains:
        errors.append("At least one allowed email domain is required")
    else:
        for domain in allowed_domains:
            if not _DOMAIN_RE.match(domain):
                errors.append(f"Invalid domain format: '{domain}'. Expected format: example.com")

    if provider_type == "saml":
        saml = config.get("saml", {})
        if not saml.get("idp_entity_id"):
            errors.append("SAML: idp_entity_id is required")
        if not saml.get("idp_sso_url"):
            errors.append("SAML: idp_sso_url is required")
        if not saml.get("idp_certificate"):
            errors.append("SAML: idp_certificate is required")

    elif provider_type == "oidc":
        oidc = config.get("oidc", {})
        if not oidc.get("client_id"):
            errors.append("OIDC: client_id is required")
        if not oidc.get("client_secret_encrypted") and not oidc.get("client_secret"):
            errors.append("OIDC: client_secret is required")
        discovery_url = oidc.get("discovery_url", "")
        if not discovery_url:
            errors.append("OIDC: discovery_url is required")
        else:
            try:
                _validate_discovery_url(discovery_url)
            except ValueError as e:
                errors.append(f"OIDC: {e}")

    return errors


def test_saml_config(org: Organization) -> dict:
    """Test a SAML configuration by attempting to build settings and parse metadata."""
    try:
        saml_settings = build_saml_settings(org)
        from onelogin.saml2.settings import OneLogin_Saml2_Settings
        osl_settings = OneLogin_Saml2_Settings(saml_settings, sp_validation_only=True)
        metadata = osl_settings.get_sp_metadata()
        errors = osl_settings.validate_metadata(metadata)
        if errors:
            return {"success": False, "error": f"Metadata validation errors: {errors}"}
        return {"success": True}
    except Exception as e:
        return {"success": False, "error": str(e)}
