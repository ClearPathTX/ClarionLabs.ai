"""
Media storage service for saving generated videos and images to local disk.
Handles downloading from external URLs and managing local file storage.
"""

import os
import asyncio
from pathlib import Path
from datetime import datetime
from loguru import logger
import httpx
from sqlalchemy.orm import Session
from app.models.sqlalchemy_models import GeneratedMedia as GeneratedMediaModel


# Storage directory - use environment variable, or detect Docker vs local
def _get_media_storage_dir():
    """Get appropriate storage directory for current environment."""
    # Allow override via environment variable
    if os.getenv("MEDIA_STORAGE_DIR"):
        return os.getenv("MEDIA_STORAGE_DIR")

    # Check if running in Docker (Docker containers have /app as working dir)
    if os.path.exists("/app") and os.getcwd().startswith("/app"):
        return "/app/generated_media"

    # Local development - use project directory
    # Find project root by looking for app/ directory
    current_file = os.path.abspath(__file__)
    project_root = os.path.dirname(os.path.dirname(os.path.dirname(current_file)))
    return os.path.join(project_root, "generated_media")

MEDIA_STORAGE_DIR = _get_media_storage_dir()
MAX_DOWNLOAD_SIZE = 500 * 1024 * 1024  # 500 MB limit


def ensure_storage_directory():
    """Create media storage directory if it doesn't exist."""
    try:
        Path(MEDIA_STORAGE_DIR).mkdir(parents=True, exist_ok=True)
        logger.info(f"Media storage directory ready: {MEDIA_STORAGE_DIR}")
    except PermissionError as e:
        logger.error(f"Permission denied creating storage directory {MEDIA_STORAGE_DIR}: {e}")
        raise Exception(f"Cannot create media storage directory: {MEDIA_STORAGE_DIR}")
    except Exception as e:
        logger.error(f"Failed to create storage directory {MEDIA_STORAGE_DIR}: {e}")
        raise


# Log the storage directory on module load
logger.info(f"Media storage configured: {MEDIA_STORAGE_DIR}")


async def download_media(url: str, media_id: str, media_type: str) -> tuple[str, int]:
    """
    Download media from external URL (Runway ML or DALL-E 3).

    Args:
        url: External URL to download from
        media_id: Unique ID for the media file
        media_type: 'image' or 'video'

    Returns:
        tuple: (local_path, file_size_bytes)

    Raises:
        Exception: If download fails
    """
    ensure_storage_directory()

    # Determine file extension
    if media_type == "video":
        extension = ".mp4"
    elif media_type == "audio":
        extension = ".mp3"
    else:
        extension = ".png"
    filename = f"{media_id}{extension}"
    local_path = os.path.join(MEDIA_STORAGE_DIR, filename)

    try:
        logger.info(f"Downloading {media_type} from {url[:80]}...")

        async with httpx.AsyncClient(timeout=300.0) as client:
            async with client.stream("GET", url) as response:
                response.raise_for_status()

                # Check content length
                content_length = int(response.headers.get("content-length", 0))
                if content_length > MAX_DOWNLOAD_SIZE:
                    raise Exception(
                        f"File too large: {content_length} bytes (max {MAX_DOWNLOAD_SIZE})"
                    )

                # Download and save file
                bytes_downloaded = 0
                with open(local_path, "wb") as f:
                    async for chunk in response.aiter_bytes(chunk_size=8192):
                        if chunk:
                            f.write(chunk)
                            bytes_downloaded += len(chunk)

                            # Safety check during download
                            if bytes_downloaded > MAX_DOWNLOAD_SIZE:
                                os.remove(local_path)
                                raise Exception(f"Download exceeded max size limit")

        file_size = os.path.getsize(local_path)
        logger.info(f"✅ Downloaded {media_type} to {local_path} ({file_size} bytes)")

        return local_path, file_size

    except Exception as e:
        logger.error(f"Failed to download media from {url}: {e}")
        # Clean up partial file if it exists
        if os.path.exists(local_path):
            try:
                os.remove(local_path)
            except:
                pass
        raise


def save_media_metadata(
    db: Session,
    media_id: str,
    media_type: str,
    filename: str,
    local_path: str,
    external_url: str,
    prompt: str,
    original_prompt: str,
    file_size_bytes: int,
    style_preset: str = None,
    mood_tone: str = None,
    video_length: int = None,
    source_ad_id: str = None,
    placement: str = None,
    primary_text: str = None,
    organization_id: str = None,
) -> GeneratedMediaModel:
    """
    Save media metadata to database.

    Args:
        db: Database session
        media_id: UUID for the media
        media_type: 'image' or 'video'
        filename: Local filename
        local_path: Full path on disk
        external_url: Original URL from Runway/OpenAI
        prompt: Enhanced prompt used
        original_prompt: Original user prompt
        file_size_bytes: Size of file
        style_preset: Visual style if specified
        mood_tone: Mood/tone if specified
        video_length: Duration in seconds (for videos)

    Returns:
        GeneratedMediaModel: The created database record
    """
    try:
        kwargs = dict(
            id=media_id,
            media_type=media_type,
            filename=filename,
            local_path=local_path,
            external_url=external_url,
            prompt=prompt,
            original_prompt=original_prompt,
            style_preset=style_preset,
            mood_tone=mood_tone,
            video_length=video_length,
            file_size_bytes=file_size_bytes,
            source_ad_id=source_ad_id,
            placement=placement,
            primary_text=primary_text,
            downloaded_at=datetime.utcnow(),
        )
        if organization_id:
            kwargs["organization_id"] = organization_id

        media_record = GeneratedMediaModel(**kwargs)

        db.add(media_record)
        db.commit()
        db.refresh(media_record)

        logger.info(f"✅ Saved media metadata for {media_id} to database")
        return media_record

    except Exception as e:
        logger.error(f"Failed to save media metadata: {e}")
        db.rollback()
        raise


def get_local_media_url(media_id: str) -> str:
    """
    Get local URL path for serving media file.

    Args:
        media_id: UUID of the media

    Returns:
        str: Relative path for serving via /media/file/{media_id}
    """
    return f"/media/file/{media_id}"


def delete_media_file(local_path: str) -> bool:
    """
    Delete media file from disk.

    Args:
        local_path: Full path to file

    Returns:
        bool: True if deleted successfully
    """
    try:
        if os.path.exists(local_path):
            os.remove(local_path)
            logger.info(f"✅ Deleted media file: {local_path}")
            return True
        else:
            logger.warning(f"File not found: {local_path}")
            return False
    except Exception as e:
        logger.error(f"Failed to delete file {local_path}: {e}")
        return False


async def cleanup_old_media(db: Session, days_old: int = 30):
    """
    Delete media files and records older than specified days.

    Args:
        db: Database session
        days_old: Delete media older than this many days
    """
    from datetime import timedelta

    cutoff_date = datetime.utcnow() - timedelta(days=days_old)
    old_media = db.query(GeneratedMediaModel).filter(
        GeneratedMediaModel.created_at < cutoff_date
    ).all()

    deleted_count = 0
    for media in old_media:
        if delete_media_file(media.local_path):
            db.delete(media)
            deleted_count += 1

    db.commit()
    logger.info(f"Cleanup: Deleted {deleted_count} old media files (older than {days_old} days)")
