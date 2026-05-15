"""
Meta Campaign Builder API

Endpoints for creating Meta (Facebook/Instagram) ad campaigns, ad sets,
instant forms, and ads via the Meta Marketing API. All objects are created
in PAUSED status.

Uses the organization's OAuth token from OrganizationOAuthConnection.
"""

from fastapi import APIRouter, HTTPException, status, Depends, Query
from pydantic import BaseModel, Field
from typing import List, Optional, Dict, Any
from loguru import logger
import asyncio
import httpx
import os

from sqlalchemy.orm import Session
from app.db.session import get_db
from app.core.saas_security import get_current_saas_user
from app.core.security import get_current_user
from app.models.sqlalchemy_models import (
    User, OrganizationOAuthConnection, OrganizationMetaAdsAccount,
    OrganizationMetaPage, OrganizationMember,
)
from app.services.oauth_token_service import get_valid_token, TokenRefreshError
from app.services.media_storage import MEDIA_STORAGE_DIR
from app.services.ad_copy_generation import (
    generate_copy_variations,
    check_compliance,
    get_available_angles,
    CopyIntakeData,
    GenerateCopyResponse,
    ComplianceCheckResponse,
)

router = APIRouter(prefix="/meta-builder", tags=["Meta Campaign Builder"])

META_GRAPH_API_BASE = "https://graph.facebook.com/v21.0"

# Rate limit: minimum delay between Meta API calls (seconds)
META_API_DELAY = 0.5


# =============================================================================
# Helpers
# =============================================================================

def _get_user_org_id(user_id: int, db: Session) -> Optional[str]:
    """Get the organization ID for a user."""
    member = db.query(OrganizationMember).filter(
        OrganizationMember.user_id == user_id
    ).first()
    return member.organization_id if member else None


async def _get_org_meta_token(user_id: int, db: Session, ad_account_id_override: Optional[str] = None) -> tuple:
    """
    Get a valid Meta access token and ad account ID for the user's org.

    Args:
        user_id: Current user's ID.
        db: Database session.
        ad_account_id_override: If provided, use this ad account instead of the
            default one from the OAuth connection. Must belong to the user's org.

    Returns:
        (access_token, ad_account_id, org_id)
    """
    org_id = _get_user_org_id(user_id, db)
    if not org_id:
        raise HTTPException(status_code=404, detail="No organization found for user.")

    # Demo orgs must never reach Meta. Without this guard the function would
    # fall through to the env-level META_ACCESS_TOKEN fallback since demo
    # connections have placeholder tokens.
    from app.services.demo_service import is_demo_org
    if is_demo_org(org_id):
        raise HTTPException(
            status_code=403,
            detail="Meta campaign builder is not available in demo mode.",
        )

    # Resolve which ad account to use
    if ad_account_id_override:
        raw_id = ad_account_id_override.replace("act_", "")
        org_account = db.query(OrganizationMetaAdsAccount).filter(
            OrganizationMetaAdsAccount.organization_id == org_id,
            OrganizationMetaAdsAccount.account_id.in_([raw_id, f"act_{raw_id}"]),
            OrganizationMetaAdsAccount.is_active == True,
        ).first()
        if not org_account:
            raise HTTPException(status_code=403, detail="Selected ad account does not belong to your organization.")

    connection = db.query(OrganizationOAuthConnection).filter(
        OrganizationOAuthConnection.organization_id == org_id,
        OrganizationOAuthConnection.service == "meta_ads",
        OrganizationOAuthConnection.is_connected == True,
    ).first()

    if not connection or not connection.access_token_encrypted:
        # Fallback: use system META_ACCESS_TOKEN for local dev / internal orgs
        fallback_token = os.getenv("META_ACCESS_TOKEN")
        if fallback_token:
            if ad_account_id_override:
                ad_account_id = ad_account_id_override
            else:
                org_account = db.query(OrganizationMetaAdsAccount).filter(
                    OrganizationMetaAdsAccount.organization_id == org_id,
                    OrganizationMetaAdsAccount.is_active == True,
                ).first()
                ad_account_id = org_account.account_id if org_account else os.getenv("META_AD_ACCOUNT_ID", "")
            if ad_account_id:
                if not ad_account_id.startswith("act_"):
                    ad_account_id = f"act_{ad_account_id}"
                logger.info(f"No org OAuth connection — using system META_ACCESS_TOKEN for org {org_id}, account {ad_account_id}")
                return fallback_token, ad_account_id, org_id
        raise HTTPException(status_code=404, detail="No Meta Ads connection found. Please connect your Meta Ads account.")

    if not ad_account_id_override and not connection.account_id:
        raise HTTPException(status_code=400, detail="No ad account selected. Please select an ad account first.")

    try:
        access_token = await get_valid_token(connection, db)
    except TokenRefreshError as e:
        if e.requires_reauth:
            raise HTTPException(status_code=401, detail=f"Meta Ads token expired. Please reconnect. ({e.message})")
        raise HTTPException(status_code=502, detail=f"Failed to refresh Meta token: {e.message}")

    ad_account_id = ad_account_id_override or connection.account_id
    if not ad_account_id.startswith("act_"):
        ad_account_id = f"act_{ad_account_id}"

    return access_token, ad_account_id, org_id


async def _get_page_token(db: Session, org_id: str, page_id: str) -> str:
    """Get the page access token for a specific page."""
    from app.services.demo_service import is_demo_org
    if is_demo_org(org_id):
        raise HTTPException(
            status_code=403,
            detail="Meta page tokens are not available in demo mode.",
        )

    page = db.query(OrganizationMetaPage).filter(
        OrganizationMetaPage.organization_id == org_id,
        OrganizationMetaPage.page_id == page_id,
        OrganizationMetaPage.is_active == True,
    ).first()

    if not page:
        # Fallback: use system META_ACCESS_TOKEN for local dev
        fallback_token = os.getenv("META_ACCESS_TOKEN")
        if fallback_token:
            logger.info(f"No org page token for {page_id} — using system META_ACCESS_TOKEN")
            return fallback_token
        raise HTTPException(status_code=404, detail=f"Page {page_id} not found or not connected.")

    token = page.get_page_access_token()
    if not token:
        # Fallback: use system token
        fallback_token = os.getenv("META_ACCESS_TOKEN")
        if fallback_token:
            logger.info(f"No page access token for {page_id} — using system META_ACCESS_TOKEN")
            return fallback_token
        raise HTTPException(status_code=401, detail=f"No access token for page {page_id}. Please reconnect.")

    return token


async def meta_graph_api(
    method: str,
    path: str,
    token: str,
    params: Optional[Dict] = None,
    json_body: Optional[Dict] = None,
) -> Dict:
    """
    Call Meta Graph API with error handling.

    Args:
        method: HTTP method (GET, POST)
        path: API path (e.g., '/me' or '/{ad_account_id}/campaigns')
        token: Access token
        params: Query parameters
        json_body: JSON body for POST requests

    Returns:
        Parsed JSON response

    Raises:
        HTTPException with Meta error details
    """
    url = f"{META_GRAPH_API_BASE}{path}"

    # Always include access_token
    if params is None:
        params = {}
    params["access_token"] = token

    async with httpx.AsyncClient(timeout=30.0) as client:
        if method.upper() == "GET":
            response = await client.get(url, params=params)
        elif method.upper() == "POST":
            if json_body:
                # For POST with JSON body, put token in params and body as form data
                # Meta Marketing API often expects form-encoded data for mutations
                post_data = {**json_body, "access_token": token}
                response = await client.post(url, data=post_data)
            else:
                response = await client.post(url, params=params)
        else:
            raise ValueError(f"Unsupported HTTP method: {method}")

    data = response.json()

    if "error" in data:
        error = data["error"]
        code = error.get("code", 0)
        message = error.get("message", "Unknown Meta API error")
        error_type = error.get("type", "")

        # Use Meta's user-facing message when available, fall back to mapped messages
        user_msg = error.get("error_user_msg") or error.get("error_user_title")
        error_map = {
            190: "Invalid or expired token. Please reconnect your Meta account.",
            2635: "Creative rejected by Meta. Check ad content guidelines.",
            1487749: "Special ad category mismatch. Check campaign settings.",
        }

        if user_msg:
            detail = f"Meta: {user_msg}"
        else:
            detail = error_map.get(code, f"Meta API error ({code}): {message}")
        logger.error(f"Meta API error: code={code} type={error_type} message={message} path={path}")

        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST if code in (100, 2635, 1487749) else status.HTTP_502_BAD_GATEWAY,
            detail=detail,
        )

    # Rate limit delay
    await asyncio.sleep(META_API_DELAY)

    return data


# =============================================================================
# Request / Response Models
# =============================================================================

class AccountInfoResponse(BaseModel):
    ad_account_id: str
    account_name: Optional[str] = None
    pages: List[Dict[str, str]] = []


class VerifyResponse(BaseModel):
    user: Dict[str, Any]
    ad_account: Dict[str, Any]
    page: Optional[Dict[str, Any]] = None
    status: str = "verified"


class CreateCampaignRequest(BaseModel):
    name: str = Field(..., description="Campaign name")
    objective: str = Field("OUTCOME_LEADS", description="Campaign objective")
    special_ad_categories: List[str] = Field(default_factory=list, description="Special ad categories")
    buying_type: str = Field("AUCTION", description="Buying type")
    ad_account_id: Optional[str] = Field(None, description="Override which ad account to use")


class CreateAdSetRequest(BaseModel):
    name: str = Field(..., description="Ad set name")
    campaign_id: str = Field(..., description="Campaign ID from create-campaign step")
    daily_budget: int = Field(..., description="Daily budget in cents (e.g., 30000 = $300)")
    optimization_goal: str = Field("LEAD_GENERATION", description="Optimization goal")
    bid_strategy: str = Field("LOWEST_COST_WITHOUT_CAP", description="Bid strategy")
    destination_type: str = Field("ON_AD", description="Destination type for lead ads")
    page_id: Optional[str] = Field(None, description="Page ID for promoted object")
    targeting: Dict = Field(..., description="Targeting spec (geo, age, gender, placements)")
    start_time: Optional[str] = Field(None, description="Start time in ISO 8601")
    ad_account_id: Optional[str] = Field(None, description="Override which ad account to use")


class CreateFormRequest(BaseModel):
    name: str = Field(..., description="Form name")
    page_id: str = Field(..., description="Facebook Page ID")
    headline: str = Field(..., description="Form headline text")
    questions: List[Dict] = Field(..., description="Array of question objects")
    privacy_policy_url: str = Field(..., description="Privacy policy URL")
    thank_you_page: Optional[Dict] = Field(None, description="Thank-you page config")
    follow_up_url: Optional[str] = Field(None, description="Follow-up action URL")


class CarouselCard(BaseModel):
    image_hash: str = Field(..., description="Image hash for this card")
    name: Optional[str] = Field(None, description="Headline for this carousel card")
    description: Optional[str] = Field(None, description="Description for this card")
    link: Optional[str] = Field(None, description="Link URL for this card (defaults to ad link_url)")


class CreateAdRequest(BaseModel):
    name: str = Field(..., description="Ad name")
    adset_id: str = Field(..., description="Ad set ID")
    page_id: str = Field(..., description="Facebook Page ID")
    primary_text: str = Field(..., description="Primary text / body copy")
    headline: str = Field(..., description="Ad headline")
    description: Optional[str] = Field(None, description="Link description")
    link_url: str = Field(..., description="Destination URL")
    cta_type: str = Field("LEARN_MORE", description="CTA type (LEARN_MORE, CALL_NOW, SIGN_UP, etc.)")
    lead_gen_form_id: Optional[str] = Field(None, description="Instant form ID for lead ads")
    image_hash: Optional[str] = Field(None, description="Image hash for single-image ads")
    carousel_cards: Optional[List[CarouselCard]] = Field(None, description="Carousel cards (2-10). If provided, creates a carousel ad instead of single-image.")
    ad_account_id: Optional[str] = Field(None, description="Override which ad account to use")


class UploadImageRequest(BaseModel):
    image_url: str = Field(..., description="URL of the image to upload (local media URL or external)")
    ad_account_id: Optional[str] = Field(None, description="Override which ad account to use")


class CreatedObjectResponse(BaseModel):
    id: str
    name: Optional[str] = None


# =============================================================================
# Endpoints
# =============================================================================

class MetaAdAccountItem(BaseModel):
    ad_account_id: str
    account_name: Optional[str] = None


@router.get("/accounts", response_model=List[MetaAdAccountItem])
async def list_accounts(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """List all active Meta ad accounts for the current organization."""
    org_id = _get_user_org_id(current_user.id, db)
    if not org_id:
        raise HTTPException(status_code=404, detail="No organization found.")

    accounts = db.query(OrganizationMetaAdsAccount).filter(
        OrganizationMetaAdsAccount.organization_id == org_id,
        OrganizationMetaAdsAccount.is_active == True,
    ).order_by(OrganizationMetaAdsAccount.account_name).all()

    results = []
    for acct in accounts:
        aid = acct.account_id
        if not aid.startswith("act_"):
            aid = f"act_{aid}"
        results.append(MetaAdAccountItem(ad_account_id=aid, account_name=acct.account_name))

    return results


@router.get("/account-info", response_model=AccountInfoResponse)
async def get_account_info(
    ad_account_id: Optional[str] = Query(None, description="Override which ad account to use"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Get connected Meta ad account and pages for the current organization."""
    org_id = _get_user_org_id(current_user.id, db)
    if not org_id:
        raise HTTPException(status_code=404, detail="No organization found.")

    # Get ad account — use override if provided, otherwise first active
    if ad_account_id:
        raw_id = ad_account_id.replace("act_", "")
        account = db.query(OrganizationMetaAdsAccount).filter(
            OrganizationMetaAdsAccount.organization_id == org_id,
            OrganizationMetaAdsAccount.account_id.in_([raw_id, f"act_{raw_id}"]),
            OrganizationMetaAdsAccount.is_active == True,
        ).first()
    else:
        account = db.query(OrganizationMetaAdsAccount).filter(
            OrganizationMetaAdsAccount.organization_id == org_id,
            OrganizationMetaAdsAccount.is_active == True,
        ).first()

    resolved_id = ""
    account_name = None
    if account:
        resolved_id = account.account_id
        if not resolved_id.startswith("act_"):
            resolved_id = f"act_{resolved_id}"
        account_name = account.account_name

    # Get pages
    pages = db.query(OrganizationMetaPage).filter(
        OrganizationMetaPage.organization_id == org_id,
        OrganizationMetaPage.is_active == True,
    ).all()

    page_list = [{"page_id": p.page_id, "page_name": p.page_name or p.page_id} for p in pages]

    return AccountInfoResponse(
        ad_account_id=resolved_id,
        account_name=account_name,
        pages=page_list,
    )


@router.post("/verify", response_model=VerifyResponse)
async def verify_credentials(
    page_id: Optional[str] = None,
    ad_account_id: Optional[str] = Query(None, description="Override which ad account to verify"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """
    Verify Meta credentials before creating objects.

    Step 1 from the campaign builder workflow:
    - GET /me — confirm token resolves
    - GET /{ad_account_id} — confirm account is active
    - GET /{page_id} — confirm page access (if page_id provided)
    """
    access_token, ad_account_id, org_id = await _get_org_meta_token(current_user.id, db, ad_account_id)

    # 1. Verify token
    user_data = await meta_graph_api("GET", "/me", access_token)
    logger.info(f"Meta token verified for user: {user_data.get('name', user_data.get('id'))}")

    # 2. Verify ad account (try with special_ad_categories, fall back without)
    try:
        account_data = await meta_graph_api(
            "GET",
            f"/{ad_account_id}",
            access_token,
            params={"fields": "name,account_status,currency,timezone_name,special_ad_categories"},
        )
    except HTTPException:
        # Some accounts/tokens don't have access to special_ad_categories
        account_data = await meta_graph_api(
            "GET",
            f"/{ad_account_id}",
            access_token,
            params={"fields": "name,account_status,currency,timezone_name"},
        )

    account_status = account_data.get("account_status")
    if account_status != 1:
        raise HTTPException(
            status_code=400,
            detail=f"Ad account is not active (status={account_status}). Status 1=Active, 2=Disabled, 3=Unsettled.",
        )

    logger.info(f"Ad account verified: {account_data.get('name')} (status={account_status})")

    # 3. Verify page (optional)
    page_data = None
    if page_id:
        page_data = await meta_graph_api(
            "GET", f"/{page_id}", access_token, params={"fields": "name,category"}
        )
        logger.info(f"Page verified: {page_data.get('name')}")

    return VerifyResponse(
        user=user_data,
        ad_account=account_data,
        page=page_data,
        status="verified",
    )


@router.get("/geo-search")
async def geo_search(
    q: str = Query(..., description="Search term (e.g., 'Iowa', 'Omaha')"),
    location_type: str = Query("region", description="Location type: region, city, country, zip"),
    ad_account_id: Optional[str] = Query(None, description="Override which ad account to use"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Search Meta's geo-targeting database for regions, cities, etc."""
    access_token, _, _ = await _get_org_meta_token(current_user.id, db, ad_account_id)

    data = await meta_graph_api(
        "GET",
        "/search",
        access_token,
        params={
            "type": "adgeolocation",
            "location_types": f'["{location_type}"]',
            "q": q,
        },
    )

    results = data.get("data", [])
    return [
        {
            "key": r.get("key"),
            "name": r.get("name"),
            "type": r.get("type"),
            "country_code": r.get("country_code"),
            "country_name": r.get("country_name"),
            "region": r.get("region"),
            "supports_city": r.get("supports_city"),
            "supports_region": r.get("supports_region"),
        }
        for r in results
    ]


@router.post("/campaign", response_model=CreatedObjectResponse)
async def create_campaign(
    request: CreateCampaignRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Create a Meta ad campaign (always PAUSED)."""
    access_token, ad_account_id, _ = await _get_org_meta_token(current_user.id, db, request.ad_account_id)

    import json as _json
    data = await meta_graph_api(
        "POST",
        f"/{ad_account_id}/campaigns",
        access_token,
        json_body={
            "name": request.name,
            "objective": request.objective,
            "status": "PAUSED",
            "special_ad_categories": _json.dumps(request.special_ad_categories),
            "buying_type": request.buying_type,
            "is_adset_budget_sharing_enabled": "false",
        },
    )

    campaign_id = data.get("id")
    if not campaign_id:
        raise HTTPException(status_code=500, detail="Campaign created but no ID returned.")

    logger.info(f"Campaign created: {campaign_id} name={request.name}")
    return CreatedObjectResponse(id=campaign_id, name=request.name)


@router.post("/adset", response_model=CreatedObjectResponse)
async def create_adset(
    request: CreateAdSetRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Create a Meta ad set (always PAUSED)."""
    access_token, ad_account_id, _ = await _get_org_meta_token(current_user.id, db, request.ad_account_id)

    import json as _json
    body: Dict[str, Any] = {
        "name": request.name,
        "campaign_id": request.campaign_id,
        "status": "PAUSED",
        "daily_budget": str(request.daily_budget),
        "billing_event": "IMPRESSIONS",
        "optimization_goal": request.optimization_goal,
        "bid_strategy": request.bid_strategy,
        "targeting": _json.dumps(request.targeting),
    }
    if request.page_id:
        body["destination_type"] = request.destination_type
        body["promoted_object"] = _json.dumps({"page_id": request.page_id})

    if request.start_time:
        body["start_time"] = request.start_time

    data = await meta_graph_api("POST", f"/{ad_account_id}/adsets", access_token, json_body=body)

    adset_id = data.get("id")
    if not adset_id:
        raise HTTPException(status_code=500, detail="Ad set created but no ID returned.")

    logger.info(f"Ad set created: {adset_id} name={request.name}")
    return CreatedObjectResponse(id=adset_id, name=request.name)


@router.post("/form", response_model=CreatedObjectResponse)
async def create_instant_form(
    request: CreateFormRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Create a Meta instant form (lead gen form) on a Facebook Page."""
    _, _, org_id = await _get_org_meta_token(current_user.id, db)
    page_token = await _get_page_token(db, org_id, request.page_id)

    import json

    body: Dict[str, Any] = {
        "name": request.name,
        "locale": "en_US",
        "questions": json.dumps(request.questions),
        "privacy_policy": json.dumps({"url": request.privacy_policy_url, "link_text": "Privacy Policy"}),
        "question_page_custom_headline": request.headline,
    }

    if request.thank_you_page:
        body["thank_you_page"] = json.dumps(request.thank_you_page)

    if request.follow_up_url:
        body["follow_up_action_url"] = request.follow_up_url

    data = await meta_graph_api("POST", f"/{request.page_id}/leadgen_forms", page_token, json_body=body)

    form_id = data.get("id")
    if not form_id:
        raise HTTPException(status_code=500, detail="Form created but no ID returned.")

    logger.info(f"Instant form created: {form_id} name={request.name}")
    return CreatedObjectResponse(id=form_id, name=request.name)


@router.post("/ad", response_model=CreatedObjectResponse)
async def create_ad(
    request: CreateAdRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Create a Meta ad with creative (always PAUSED). Supports single-image and carousel formats."""
    access_token, ad_account_id, _ = await _get_org_meta_token(current_user.id, db, request.ad_account_id)

    import json

    # Build link_data
    link_data: Dict[str, Any] = {
        "message": request.primary_text,
        "name": request.headline,
        "link": request.link_url,
        "call_to_action": {
            "type": request.cta_type,
        },
    }

    if request.description:
        link_data["description"] = request.description

    if request.lead_gen_form_id:
        link_data["call_to_action"]["value"] = {"lead_gen_form_id": request.lead_gen_form_id}

    # Carousel format: multiple image cards
    if request.carousel_cards and len(request.carousel_cards) >= 2:
        child_attachments = []
        for card in request.carousel_cards:
            attachment: Dict[str, Any] = {
                "image_hash": card.image_hash,
                "link": card.link or request.link_url,
            }
            if card.name:
                attachment["name"] = card.name
            if card.description:
                attachment["description"] = card.description
            # Each card in a lead-gen carousel needs the form CTA too
            if request.lead_gen_form_id:
                attachment["call_to_action"] = {
                    "type": request.cta_type,
                    "value": {"lead_gen_form_id": request.lead_gen_form_id},
                }
            child_attachments.append(attachment)
        link_data["child_attachments"] = child_attachments
        link_data["multi_share_optimized"] = True
    elif request.image_hash:
        # Single-image format
        link_data["image_hash"] = request.image_hash

    creative = {
        "object_story_spec": {
            "page_id": request.page_id,
            "link_data": link_data,
        },
        "degrees_of_freedom_spec": {
            "creative_features_spec": {
                "standard_enhancements": {"enroll_status": "OPT_OUT"}
            }
        },
    }

    body = {
        "name": request.name,
        "adset_id": request.adset_id,
        "status": "PAUSED",
        "creative": json.dumps(creative),
    }

    data = await meta_graph_api("POST", f"/{ad_account_id}/ads", access_token, json_body=body)

    ad_id = data.get("id")
    if not ad_id:
        raise HTTPException(status_code=500, detail="Ad created but no ID returned.")

    logger.info(f"Ad created: {ad_id} name={request.name}")
    return CreatedObjectResponse(id=ad_id, name=request.name)


@router.post("/upload-image")
async def upload_image(
    request: UploadImageRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """
    Upload an image to Meta Ads and return the image_hash.

    Accepts a URL to a locally stored image (from our media storage)
    or an external URL. Downloads the image and uploads it to Meta.
    """
    access_token, ad_account_id, _ = await _get_org_meta_token(current_user.id, db, request.ad_account_id)

    image_url = request.image_url
    image_bytes = None

    # If it's a local media file path, read directly
    if image_url.startswith("/media/file/"):
        media_id = image_url.split("/")[-1]
        # Try common extensions
        for ext in [".png", ".jpg", ".jpeg", ".webp"]:
            local_path = os.path.join(MEDIA_STORAGE_DIR, f"{media_id}{ext}")
            if os.path.exists(local_path):
                with open(local_path, "rb") as f:
                    image_bytes = f.read()
                break

        if not image_bytes:
            raise HTTPException(status_code=404, detail=f"Local media file not found: {media_id}")
    else:
        # Download from URL
        async with httpx.AsyncClient(timeout=30.0) as client:
            resp = await client.get(image_url)
            if resp.status_code != 200:
                raise HTTPException(status_code=400, detail=f"Failed to download image from URL: {resp.status_code}")
            image_bytes = resp.content

    # Upload to Meta via multipart form
    url = f"{META_GRAPH_API_BASE}/{ad_account_id}/adimages"

    async with httpx.AsyncClient(timeout=60.0) as client:
        files = {"filename": ("ad_image.png", image_bytes, "image/png")}
        data_params = {"access_token": access_token}
        response = await client.post(url, data=data_params, files=files)

    result = response.json()

    if "error" in result:
        error = result["error"]
        raise HTTPException(status_code=400, detail=f"Meta image upload failed: {error.get('message', 'Unknown error')}")

    # Extract image_hash from response
    # Response format: {"images": {"ad_image.png": {"hash": "abc123", ...}}}
    images = result.get("images", {})
    if images:
        first_image = next(iter(images.values()))
        image_hash = first_image.get("hash")
        if image_hash:
            logger.info(f"Image uploaded to Meta: hash={image_hash}")
            return {"image_hash": image_hash, "status": "uploaded"}

    raise HTTPException(status_code=500, detail="Image uploaded but no hash returned.")


# =============================================================================
# List Existing Campaigns
# =============================================================================

@router.get("/campaigns")
async def list_campaigns(
    include_archived: bool = Query(False, description="Include archived campaigns"),
    ad_account_id: Optional[str] = Query(None, description="Override which ad account to use"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """List existing campaigns in the ad account so users can add ads to them."""
    access_token, ad_account_id, _ = await _get_org_meta_token(current_user.id, db, ad_account_id)

    fields = "id,name,objective,status,effective_status,special_ad_categories,daily_budget,lifetime_budget,created_time"

    data = await meta_graph_api(
        "GET",
        f"/{ad_account_id}/campaigns",
        access_token,
        params={"fields": fields, "limit": "100"},
    )

    campaigns = data.get("data", [])

    if not include_archived:
        campaigns = [c for c in campaigns if c.get("status") in ("ACTIVE", "PAUSED")]

    return campaigns


@router.get("/campaigns/{campaign_id}/adsets")
async def list_campaign_adsets(
    campaign_id: str,
    ad_account_id: Optional[str] = Query(None, description="Override which ad account to use"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """List ad sets under an existing campaign."""
    access_token, _, _ = await _get_org_meta_token(current_user.id, db, ad_account_id)

    data = await meta_graph_api(
        "GET",
        f"/{campaign_id}/adsets",
        access_token,
        params={"fields": "id,name,status,daily_budget,optimization_goal", "limit": "100"},
    )

    return data.get("data", [])


# =============================================================================
# AI Copy Generation & Compliance
# =============================================================================

class GenerateCopyRequest(BaseModel):
    facility_name: str = Field(..., description="Facility or brand name")
    facility_description: str = Field("", description="One-line facility description")
    offer_angle: str = Field(..., description="What the reader should do")
    target_audience: str = Field("general", description="Who the ad is for")
    landing_page_url: str = Field("", description="Landing page URL")
    substance_focus: str = Field("general", description="Substance or condition focus")
    tone_guardrails: str = Field("", description="Anything to avoid")
    cta_type: str = Field("LEARN_MORE", description="CTA type")
    selected_angles: List[str] = Field(default_factory=list, description="Specific angles to use")


class CheckComplianceRequest(BaseModel):
    primary_text: str = Field(..., description="Primary text to check")
    headline: str = Field(..., description="Headline to check")
    description: str = Field("", description="Description to check")


@router.post("/generate-copy", response_model=GenerateCopyResponse)
async def generate_copy_endpoint(
    request: GenerateCopyRequest,
    current_user: User = Depends(get_current_user),
):
    """
    Generate 5 ad copy variations + 3 image concepts using AI.

    Uses the hook -> click -> trust framework with 10 proven rehab ad angles.
    Each variation uses a different angle and is self-checked for Meta compliance.
    """
    intake = CopyIntakeData(
        facility_name=request.facility_name,
        facility_description=request.facility_description,
        offer_angle=request.offer_angle,
        target_audience=request.target_audience,
        landing_page_url=request.landing_page_url,
        substance_focus=request.substance_focus,
        tone_guardrails=request.tone_guardrails,
        cta_type=request.cta_type,
        selected_angles=request.selected_angles,
    )

    try:
        result = await generate_copy_variations(intake)
        logger.info(f"Generated {len(result.variations)} copy variations for {request.facility_name}")
        return result
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e))
    except Exception as e:
        logger.error(f"Copy generation failed: {e}")
        raise HTTPException(status_code=500, detail="Failed to generate ad copy. Please try again.")


@router.post("/check-compliance", response_model=ComplianceCheckResponse)
async def check_compliance_endpoint(
    request: CheckComplianceRequest,
    current_user: User = Depends(get_current_user),
):
    """
    Check ad copy against Meta's compliance rules for rehab advertising.

    Returns compliance status, specific issues found, and suggested rewrites.
    """
    try:
        result = await check_compliance(
            primary_text=request.primary_text,
            headline=request.headline,
            description=request.description,
        )
        return result
    except Exception as e:
        logger.error(f"Compliance check failed: {e}")
        raise HTTPException(status_code=500, detail="Compliance check failed. Please try again.")


@router.get("/angles")
async def get_angles(
    current_user: User = Depends(get_current_user),
):
    """Get all available ad copy angles with descriptions."""
    return get_available_angles()
