"""
S3 service for Meta Ads media assets (images, videos, thumbnails).
Handles fetching ad creatives from the clarion-meta-ads-media S3 bucket.
"""

import os
import boto3
from botocore.config import Config
from botocore.exceptions import ClientError
from loguru import logger
from typing import Optional, List, Dict
from datetime import datetime, timedelta
from functools import lru_cache
import time

# S3 Configuration
# In ECS: credentials come from IAM task role (clearpath-ecs-task-role)
# Locally: credentials come from AWS_ACCESS_KEY_ID / AWS_SECRET_ACCESS_KEY env vars
AWS_REGION = os.getenv("AWS_REGION", "us-east-1")
S3_META_ADS_BUCKET = os.getenv("S3_META_ADS_BUCKET", "clarion-meta-ads-media")

# Local kill switch. The cloned local DB references Meta media that doesn't
# exist in the local S3 bucket, so every presign does a doomed head_object
# round-trip. Dozens of those, run serially, block the single-worker local
# uvicorn and make the Meta dashboard hang ("stuck loading"). Set
# META_MEDIA_DISABLED=1 in local .env to skip S3 entirely (thumbnails just
# render as empty). NEVER set in prod — there the bucket has the media.
META_MEDIA_DISABLED = os.getenv("META_MEDIA_DISABLED", "0") == "1"

# Presigned URL expiration (1 hour)
PRESIGNED_URL_EXPIRY = 3600

# In-memory cache for S3 URLs (expires after 50 minutes to be safe before 1hr expiry)
# worker-safe: per-worker fragmentation = N× pre-signed URL generations per
# asset per 50-min window. Minor cost. Move to Redis in Phase 3 for cost
# reduction at higher worker counts.
_url_cache: Dict[str, tuple] = {}  # key -> (url, expiry_timestamp)
URL_CACHE_TTL = 3000  # 50 minutes in seconds


def get_s3_client():
    """Get boto3 S3 client using default credential chain (IAM task role in ECS, env vars locally)."""
    return boto3.client(
        's3',
        region_name=AWS_REGION,
        config=Config(signature_version='s3v4')
    )


def get_image_url(account_id: str, image_hash: str, extension: str = "jpg") -> Optional[str]:
    """
    Generate presigned URL for an ad image.

    S3 path: images/{account_id}/{image_hash}.{jpg|png|gif}
    """
    key = f"images/{account_id}/{image_hash}.{extension}"
    return _get_presigned_url(key)


def get_video_url(account_id: str, video_id: str) -> Optional[str]:
    """
    Generate presigned URL for an ad video.

    S3 path: videos/{account_id}/{video_id}.mp4
    """
    key = f"videos/{account_id}/{video_id}.mp4"
    return _get_presigned_url(key)


def get_thumbnail_url(account_id: str, video_id: str) -> Optional[str]:
    """
    Generate presigned URL for a video thumbnail.

    S3 path: thumbnails/{account_id}/{video_id}_thumb.jpg
    """
    key = f"thumbnails/{account_id}/{video_id}_thumb.jpg"
    return _get_presigned_url(key)


def _get_presigned_url(key: str) -> Optional[str]:
    """
    Generate a presigned URL for an S3 object.

    Args:
        key: S3 object key

    Returns:
        Presigned URL or None if object doesn't exist
    """
    # Local kill switch: skip the doomed S3 round-trip entirely (see
    # META_MEDIA_DISABLED note at module top).
    if META_MEDIA_DISABLED:
        return None
    try:
        client = get_s3_client()

        # Check if object exists first
        client.head_object(Bucket=S3_META_ADS_BUCKET, Key=key)

        # Generate presigned URL
        url = client.generate_presigned_url(
            'get_object',
            Params={'Bucket': S3_META_ADS_BUCKET, 'Key': key},
            ExpiresIn=PRESIGNED_URL_EXPIRY
        )
        return url

    except ClientError as e:
        error_code = e.response.get('Error', {}).get('Code', '')
        if error_code == '404':
            logger.debug(f"S3 object not found: {key}")
        else:
            logger.error(f"Error accessing S3 object {key}: {e}")
        return None
    except Exception as e:
        logger.error(f"Unexpected error getting S3 URL for {key}: {e}")
        return None


def get_sms_media_url(s3_key: str) -> Optional[str]:
    """
    Generate a presigned URL for an SMS media S3 key.

    Skips the head_object existence check for speed — the key was
    written by our own upload endpoints so it should always exist.
    """
    try:
        client = get_s3_client()
        url = client.generate_presigned_url(
            'get_object',
            Params={'Bucket': S3_META_ADS_BUCKET, 'Key': s3_key},
            ExpiresIn=PRESIGNED_URL_EXPIRY,
        )
        return url
    except Exception as e:
        logger.error(f"Error generating presigned URL for {s3_key}: {e}")
        return None


def resolve_media_url(media_url: Optional[str]) -> Optional[str]:
    """
    Resolve a media_url value from the database.

    If it starts with 's3:' it's an S3 key — generate a fresh presigned URL.
    Otherwise return as-is (legacy presigned URL or external URL).
    """
    if not media_url:
        return None
    if media_url.startswith("s3:"):
        return get_sms_media_url(media_url[3:])
    return media_url


def list_account_media(account_id: str, media_type: str = "images") -> List[Dict]:
    """
    List all media files for an account.

    Args:
        account_id: Meta ad account ID
        media_type: 'images', 'videos', or 'thumbnails'

    Returns:
        List of dicts with key, size, last_modified
    """
    try:
        client = get_s3_client()
        prefix = f"{media_type}/{account_id}/"

        response = client.list_objects_v2(
            Bucket=S3_META_ADS_BUCKET,
            Prefix=prefix
        )

        files = []
        for obj in response.get('Contents', []):
            files.append({
                'key': obj['Key'],
                'size': obj['Size'],
                'last_modified': obj['LastModified'].isoformat(),
                'filename': obj['Key'].split('/')[-1]
            })

        return files

    except Exception as e:
        logger.error(f"Error listing S3 objects for account {account_id}: {e}")
        return []


def get_ad_media_urls(account_id: str, creative_id: str = None, image_hash: str = None, video_id: str = None) -> Dict[str, Optional[str]]:
    """
    Get all available media URLs for an ad.

    Args:
        account_id: Meta ad account ID
        creative_id: Optional creative ID
        image_hash: Optional image hash for static images
        video_id: Optional video ID for video ads

    Returns:
        Dict with thumbnail_url, preview_url, video_url
    """
    result = {
        'thumbnail_url': None,
        'preview_url': None,
        'video_url': None,
        'media_type': None
    }

    # Try to get image
    if image_hash:
        for ext in ['jpg', 'png', 'gif']:
            url = get_image_url(account_id, image_hash, ext)
            if url:
                result['preview_url'] = url
                result['thumbnail_url'] = url  # Use same for thumbnail
                result['media_type'] = 'image'
                break

    # Try to get video
    if video_id:
        video_url = get_video_url(account_id, video_id)
        if video_url:
            result['video_url'] = video_url
            result['media_type'] = 'video'

        thumb_url = get_thumbnail_url(account_id, video_id)
        if thumb_url:
            result['thumbnail_url'] = thumb_url
            result['preview_url'] = thumb_url

    return result


def check_bucket_access() -> Dict[str, bool]:
    """
    Test S3 bucket connectivity and permissions.

    Returns:
        Dict with status info
    """
    result = {
        'connected': False,
        'can_list': False,
        'can_read': False,
        'bucket': S3_META_ADS_BUCKET,
        'region': AWS_REGION,
        'error': None
    }

    try:
        client = get_s3_client()

        # Test list permission
        response = client.list_objects_v2(
            Bucket=S3_META_ADS_BUCKET,
            MaxKeys=1
        )
        result['connected'] = True
        result['can_list'] = True

        # If there's an object, test read permission
        if response.get('Contents'):
            key = response['Contents'][0]['Key']
            client.head_object(Bucket=S3_META_ADS_BUCKET, Key=key)
            result['can_read'] = True
        else:
            result['can_read'] = True  # Empty bucket but accessible

        logger.info(f"S3 bucket access verified: {S3_META_ADS_BUCKET}")

    except ClientError as e:
        result['error'] = str(e)
        logger.error(f"S3 bucket access failed: {e}")
    except Exception as e:
        result['error'] = str(e)
        logger.error(f"Unexpected error checking S3 access: {e}")

    return result


# =============================================================================
# CACHED URL FUNCTIONS (Performance Optimization)
# =============================================================================

def _get_cached_url(cache_key: str) -> Optional[str]:
    """Get URL from cache if not expired."""
    if cache_key in _url_cache:
        url, expiry = _url_cache[cache_key]
        if time.time() < expiry:
            return url
        # Expired, remove from cache
        del _url_cache[cache_key]
    return None


# Sized to hold a full Meta dashboard's image/thumbnail set (creative grids +
# top-ads panels can reference well over 100 distinct assets across one page
# load). At 100 the LRU evicted entries before reuse, so negative results never
# stuck and missing images re-hit S3 every request. Each entry is a small
# (str, float) tuple — a few thousand is negligible memory.
MAX_CACHE_SIZE = 2000

def _set_cached_url(cache_key: str, url: str) -> None:
    """Store URL in cache with TTL. Auto-prunes expired entries when cache exceeds MAX_CACHE_SIZE."""
    if len(_url_cache) >= MAX_CACHE_SIZE:
        now = time.time()
        expired_keys = [k for k, (_, expiry) in _url_cache.items() if now >= expiry]
        for k in expired_keys:
            del _url_cache[k]
        if len(_url_cache) >= MAX_CACHE_SIZE:
            oldest_key = min(_url_cache, key=lambda k: _url_cache[k][1])
            del _url_cache[oldest_key]
    _url_cache[cache_key] = (url, time.time() + URL_CACHE_TTL)


def get_image_url_cached(account_id: str, image_hash: str) -> Optional[str]:
    """
    Get presigned URL for an image with caching.
    Tries jpg, png, gif extensions and caches the result.

    This eliminates repeated S3 API calls for the same image.
    """
    cache_key = f"img:{account_id}:{image_hash}"

    # Check cache first. A cached value of "" is a NEGATIVE result (object
    # known-missing) — must short-circuit to None, NOT fall through. The old
    # `if cached:` guard treated "" as a miss, so every missing image re-ran
    # three head_object calls against S3 on every request. On the single-worker
    # local server that flood wedged the whole API (Meta dashboard "stuck
    # loading"). `is not None` correctly separates miss (None) from hit ("" or url).
    cached = _get_cached_url(cache_key)
    if cached is not None:
        return cached if cached != "" else None

    # Try different extensions
    for ext in ['jpg', 'png', 'gif']:
        url = get_image_url(account_id, image_hash, ext)
        if url:
            _set_cached_url(cache_key, url)
            return url

    # Cache negative result to avoid repeated lookups
    _set_cached_url(cache_key, "")
    return None


def get_thumbnail_url_cached(account_id: str, video_id: str) -> Optional[str]:
    """
    Get presigned URL for a video thumbnail with caching.
    """
    cache_key = f"thumb:{account_id}:{video_id}"

    # Check cache first
    cached = _get_cached_url(cache_key)
    if cached:
        return cached if cached != "" else None

    url = get_thumbnail_url(account_id, video_id)
    if url:
        _set_cached_url(cache_key, url)
        return url

    # Cache negative result
    _set_cached_url(cache_key, "")
    return None


def get_creative_thumbnail_url_cached(s3_path: str) -> Optional[str]:
    """
    Presign a creative-thumbnail S3 path with caching.

    Unlike `get_image_url_cached` / `get_thumbnail_url_cached`, this helper
    takes the literal S3 key the Pipeline wrote into
    `meta_ads_creatives.thumbnail_s3_path` rather than reconstructing one
    from account_id + asset id. The Pipeline owns the path format
    (typically `creative-thumbnails/{account_id}/{creative_id}.jpg`); we
    just presign whatever's there.

    Returns None if the object is missing or the path is empty.
    """
    if not s3_path:
        return None
    cache_key = f"creative-thumb:{s3_path}"
    cached = _get_cached_url(cache_key)
    if cached is not None:
        return cached if cached != "" else None
    url = _get_presigned_url(s3_path)
    _set_cached_url(cache_key, url or "")
    return url


def get_video_url_cached(account_id: str, video_id: str) -> Optional[str]:
    """
    Get presigned URL for a video with caching.
    """
    cache_key = f"video:{account_id}:{video_id}"

    # Check cache first
    cached = _get_cached_url(cache_key)
    if cached:
        return cached if cached != "" else None

    url = get_video_url(account_id, video_id)
    if url:
        _set_cached_url(cache_key, url)
        return url

    # Cache negative result
    _set_cached_url(cache_key, "")
    return None


def clear_url_cache() -> int:
    """Clear the URL cache. Returns number of entries cleared."""
    count = len(_url_cache)
    _url_cache.clear()
    return count


# =============================================================================
# BASE64 FUNCTIONS FOR CLAUDE VISION
# =============================================================================

def get_image_base64(s3_path: str) -> Optional[str]:
    """
    Retrieve image from S3 and return as base64 for Claude Vision.

    Args:
        s3_path: Full S3 key (e.g., "images/123456/abc123.jpg")

    Returns:
        Base64 encoded image string or None if error
    """
    import base64

    try:
        client = get_s3_client()
        response = client.get_object(
            Bucket=S3_META_ADS_BUCKET,
            Key=s3_path
        )
        image_bytes = response['Body'].read()
        return base64.b64encode(image_bytes).decode('utf-8')

    except ClientError as e:
        error_code = e.response.get('Error', {}).get('Code', '')
        if error_code == '404':
            logger.debug(f"S3 object not found for base64: {s3_path}")
        else:
            logger.error(f"Error retrieving image from S3: {e}")
        return None
    except Exception as e:
        logger.error(f"Unexpected error getting base64 for {s3_path}: {e}")
        return None


def get_image_with_metadata(s3_path: str) -> Optional[tuple]:
    """
    Get image as base64 with content type and size for Claude Vision.

    Args:
        s3_path: Full S3 key (e.g., "images/123456/abc123.jpg")

    Returns:
        Tuple of (base64_data, content_type, size_bytes) or None if error
    """
    import base64

    try:
        client = get_s3_client()
        response = client.get_object(
            Bucket=S3_META_ADS_BUCKET,
            Key=s3_path
        )
        image_bytes = response['Body'].read()
        content_type = response.get('ContentType', 'image/jpeg')
        size = len(image_bytes)
        base64_data = base64.b64encode(image_bytes).decode('utf-8')

        return (base64_data, content_type, size)

    except ClientError as e:
        error_code = e.response.get('Error', {}).get('Code', '')
        if error_code == '404':
            logger.debug(f"S3 object not found for metadata: {s3_path}")
        else:
            logger.error(f"Error retrieving image metadata from S3: {e}")
        return None
    except Exception as e:
        logger.error(f"Unexpected error getting image metadata for {s3_path}: {e}")
        return None


def get_image_base64_by_hash(account_id: str, image_hash: str) -> Optional[tuple]:
    """
    Get image as base64 by account ID and image hash.
    Tries jpg, png, gif extensions.

    Args:
        account_id: Meta ad account ID
        image_hash: Image hash from creative

    Returns:
        Tuple of (base64_data, content_type, size_bytes) or None if not found
    """
    for ext in ['jpg', 'png', 'gif']:
        s3_path = f"images/{account_id}/{image_hash}.{ext}"
        result = get_image_with_metadata(s3_path)
        if result:
            return result

    logger.debug(f"No image found for account {account_id}, hash {image_hash}")
    return None
