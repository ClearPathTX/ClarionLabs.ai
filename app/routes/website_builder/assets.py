"""
Website Builder Assets API - Image search and asset management

Endpoints for searching images from external sources (Unsplash, Freepik)
and managing website assets (upload, download, serve).
"""
import html
import os
import uuid
from typing import List

from fastapi import APIRouter, Depends, HTTPException, Query, UploadFile, File
from fastapi.responses import FileResponse
from loguru import logger
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.security import get_current_clearpath_employee
from app.db.session import get_db
from app.models.sqlalchemy_models import User, Website, WebsiteAsset
from app.integrations.image_api_client import image_api_client
from app.core.tenant import TenantContext, get_tenant_context, org_query, apply_org_filter

from .schemas import AddImageAssetRequest, AssetResponse

router = APIRouter(tags=["Website Builder - Assets"])


# =============================================================================
# IMAGE SEARCH ENDPOINTS
# =============================================================================

@router.get("/images/search")
async def search_images(
    query: str = Query(..., min_length=1, max_length=255),
    source: str = Query(default="unsplash", description="Image source: unsplash or freepik"),
    page: int = Query(default=1, ge=1),
    per_page: int = Query(default=20, ge=1, le=50),
    current_user: User = Depends(get_current_clearpath_employee)
):
    """
    Search for images from Unsplash or Freepik.

    Returns thumbnails and full URLs for use in the website builder.
    """
    try:
        result = await image_api_client.search(
            query=query,
            source=source,
            page=page,
            per_page=per_page
        )
        return result.to_dict()
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        logger.error(f"Image search error: {e}")
        raise HTTPException(status_code=500, detail="Image search failed")


# =============================================================================
# ASSET MANAGEMENT ENDPOINTS
# =============================================================================

@router.post("/{website_id}/assets/from-url", response_model=AssetResponse)
async def add_image_asset_from_url(
    website_id: int,
    request: AddImageAssetRequest,
    current_user: User = Depends(get_current_clearpath_employee),
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context)
):
    """
    Download an image from a URL and add it as a website asset.

    Use this to add images from Unsplash/Freepik or any direct URL.
    The image will be downloaded and stored locally.
    """
    website = db.query(Website).filter(
        Website.id == website_id,
        Website.user_id == current_user.id
    ).first()

    if not website:
        raise HTTPException(status_code=404, detail="Website not found")

    try:
        # Download and store the image
        if request.source in ["unsplash", "freepik"] and request.source_id:
            # Download from API (triggers proper attribution tracking)
            file_info = await image_api_client.download_and_store(
                website_id=website_id,
                image_id=request.source_id,
                source=request.source,
                alt_text=request.alt_text,
                attribution=request.attribution
            )
        else:
            # Download from direct URL
            file_info = await image_api_client.download_from_url(
                website_id=website_id,
                url=request.url,
                source=request.source,
                alt_text=request.alt_text,
                attribution=request.attribution
            )

        # Create asset record
        asset = WebsiteAsset(
            website_id=website_id,
            filename=file_info["filename"],
            file_path=file_info["file_path"],
            file_size=file_info.get("file_size"),
            mime_type=file_info.get("mime_type"),
            source=file_info.get("source", request.source),
            original_url=request.url,
            attribution=file_info.get("attribution", request.attribution),
            alt_text=file_info.get("alt_text", request.alt_text)
        )
        db.add(asset)
        db.commit()
        db.refresh(asset)

        logger.info(f"Asset added to website {website_id}: {asset.filename}")

        return AssetResponse(
            id=asset.id,
            website_id=asset.website_id,
            filename=asset.filename,
            file_path=asset.file_path,
            file_size=asset.file_size,
            mime_type=asset.mime_type,
            source=asset.source,
            original_url=asset.original_url,
            attribution=asset.attribution,
            alt_text=asset.alt_text,
            width=asset.width,
            height=asset.height,
            created_at=asset.created_at
        )

    except Exception as e:
        logger.error(f"Failed to add image asset: {e}")
        raise HTTPException(status_code=500, detail=f"Failed to download image: {str(e)}")


@router.post("/{website_id}/assets/upload")
async def upload_image_asset(
    website_id: int,
    file: UploadFile = File(...),
    current_user: User = Depends(get_current_clearpath_employee),
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context)
):
    """
    Upload an image file from the user's computer.

    Accepts: PNG, JPG, GIF, WebP (max 10MB)
    Returns: Asset info with file_url for immediate use
    """
    website = db.query(Website).filter(
        Website.id == website_id,
        Website.user_id == current_user.id
    ).first()

    if not website:
        raise HTTPException(status_code=404, detail="Website not found")

    # Validate file type
    allowed_types = ["image/png", "image/jpeg", "image/gif", "image/webp"]
    if file.content_type not in allowed_types:
        raise HTTPException(
            status_code=400,
            detail=f"Invalid file type. Allowed: {', '.join(allowed_types)}"
        )

    # Read file content
    content = await file.read()

    # Validate file size (10MB max)
    if len(content) > 10 * 1024 * 1024:
        raise HTTPException(status_code=400, detail="File too large. Maximum size is 10MB")

    # Vuln-8: Validate magic bytes — reject spoofed content-type
    _IMAGE_SIGNATURES = (
        b'\x89PNG\r\n\x1a\n',          # PNG
        b'\xff\xd8\xff',                # JPEG
        b'GIF87a', b'GIF89a',           # GIF
        b'RIFF',                        # WebP (RIFF....WEBP)
    )
    if not any(content.startswith(sig) for sig in _IMAGE_SIGNATURES):
        raise HTTPException(
            status_code=400,
            detail="Invalid image content. File does not match a supported image format."
        )
    # Extra check for WebP: RIFF header must contain WEBP at bytes 8-12
    if content.startswith(b'RIFF') and content[8:12] != b'WEBP':
        raise HTTPException(
            status_code=400,
            detail="Invalid image content. File does not match a supported image format."
        )

    try:
        # Vuln-7: Derive extension from validated content-type, never from user filename
        ext_map = {
            "image/png": ".png",
            "image/jpeg": ".jpg",
            "image/gif": ".gif",
            "image/webp": ".webp"
        }
        file_ext = ext_map.get(file.content_type, ".png")

        unique_filename = f"{uuid.uuid4().hex}{file_ext}"

        # Create storage directory for this website
        storage_dir = os.path.join(settings.ASSET_STORAGE_PATH, str(website_id))
        os.makedirs(storage_dir, exist_ok=True)

        # Save file
        file_path = os.path.join(storage_dir, unique_filename)
        with open(file_path, "wb") as f:
            f.write(content)

        # Get image dimensions (optional)
        width, height = None, None
        try:
            from PIL import Image
            img = Image.open(file_path)
            width, height = img.size
        except Exception:
            pass  # PIL not required, dimensions are optional

        # Create asset record
        asset = WebsiteAsset(
            website_id=website_id,
            filename=unique_filename,
            file_path=file_path,
            file_size=len(content),
            mime_type=file.content_type,
            source="upload",
            original_url=None,
            attribution=None,
            alt_text=html.escape(file.filename) if file.filename else None,
            width=width,
            height=height
        )
        db.add(asset)
        db.commit()
        db.refresh(asset)

        logger.info(f"Image uploaded to website {website_id}: {unique_filename}")

        # Return asset with file_url for immediate use in frontend
        # Note: file_path intentionally excluded to avoid leaking server paths (Vuln-9)
        return {
            "id": asset.id,
            "website_id": asset.website_id,
            "filename": asset.filename,
            "file_size": asset.file_size,
            "mime_type": asset.mime_type,
            "source": asset.source,
            "original_url": asset.original_url,
            "attribution": asset.attribution,
            "alt_text": asset.alt_text,
            "width": asset.width,
            "height": asset.height,
            "created_at": asset.created_at,
            "file_url": f"/websites/{website_id}/assets/{asset.id}/file"
        }

    except Exception as e:
        logger.error(f"Failed to upload image: {e}")
        raise HTTPException(status_code=500, detail=f"Failed to upload image: {str(e)}")


@router.get("/{website_id}/assets/{asset_id}/file")
async def serve_asset_file(
    website_id: int,
    asset_id: int,
    db: Session = Depends(get_db)
):
    """
    Serve an uploaded asset file.

    No auth required - assets are public once uploaded.
    """
    asset = db.query(WebsiteAsset).filter(
        WebsiteAsset.id == asset_id,
        WebsiteAsset.website_id == website_id
    ).first()

    if not asset:
        raise HTTPException(status_code=404, detail="Asset not found")

    if not asset.file_path or not os.path.exists(asset.file_path):
        raise HTTPException(status_code=404, detail="Asset file not found on disk")

    # Don't set filename parameter - it adds Content-Disposition: attachment
    # which prevents the image from displaying inline in <img> tags
    return FileResponse(
        path=asset.file_path,
        media_type=asset.mime_type or "image/png",
    )


@router.get("/{website_id}/assets", response_model=List[AssetResponse])
async def list_assets(
    website_id: int,
    current_user: User = Depends(get_current_clearpath_employee),
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context)
):
    """List all assets for a website"""
    website = db.query(Website).filter(
        Website.id == website_id,
        Website.user_id == current_user.id
    ).first()

    if not website:
        raise HTTPException(status_code=404, detail="Website not found")

    return [
        AssetResponse(
            id=a.id,
            website_id=a.website_id,
            filename=a.filename,
            file_path=a.file_path,
            file_size=a.file_size,
            mime_type=a.mime_type,
            source=a.source,
            original_url=a.original_url,
            attribution=a.attribution,
            alt_text=a.alt_text,
            width=a.width,
            height=a.height,
            created_at=a.created_at
        )
        for a in website.assets
    ]


@router.delete("/{website_id}/assets/{asset_id}")
async def delete_asset(
    website_id: int,
    asset_id: int,
    current_user: User = Depends(get_current_clearpath_employee),
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context)
):
    """Delete an asset from a website"""
    website = db.query(Website).filter(
        Website.id == website_id,
        Website.user_id == current_user.id
    ).first()

    if not website:
        raise HTTPException(status_code=404, detail="Website not found")

    asset = db.query(WebsiteAsset).filter(
        WebsiteAsset.id == asset_id,
        WebsiteAsset.website_id == website_id
    ).first()

    if not asset:
        raise HTTPException(status_code=404, detail="Asset not found")

    # Delete the file from storage
    try:
        file_path = asset.file_path
        if file_path and os.path.exists(file_path):
            os.remove(file_path)
            logger.info(f"Deleted asset file: {file_path}")
    except Exception as e:
        logger.warning(f"Failed to delete asset file: {e}")

    db.delete(asset)
    db.commit()

    return {"message": "Asset deleted successfully"}
