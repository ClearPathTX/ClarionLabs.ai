"""
Image API Client - Freepik and Unsplash Integration

Search for stock images from Freepik and Unsplash APIs.
Download and store images locally for website assets.
"""
import os
import httpx
import hashlib
from typing import Optional, List
from datetime import datetime
from pathlib import Path
from loguru import logger

from app.core.config import settings


class ImageSearchResult:
    """Represents a single image search result"""
    def __init__(
        self,
        id: str,
        url: str,
        thumbnail_url: str,
        width: int,
        height: int,
        alt_text: Optional[str],
        attribution: Optional[str],
        source: str,  # 'freepik' or 'unsplash'
    ):
        self.id = id
        self.url = url
        self.thumbnail_url = thumbnail_url
        self.width = width
        self.height = height
        self.alt_text = alt_text
        self.attribution = attribution
        self.source = source

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "url": self.url,
            "thumbnail_url": self.thumbnail_url,
            "width": self.width,
            "height": self.height,
            "alt_text": self.alt_text,
            "attribution": self.attribution,
            "source": self.source,
        }


class ImageSearchResponse:
    """Represents paginated search results"""
    def __init__(
        self,
        results: List[ImageSearchResult],
        total: int,
        page: int,
        per_page: int,
    ):
        self.results = results
        self.total = total
        self.page = page
        self.per_page = per_page

    def to_dict(self) -> dict:
        return {
            "results": [r.to_dict() for r in self.results],
            "total": self.total,
            "page": self.page,
            "per_page": self.per_page,
        }


class UnsplashClient:
    """Unsplash API client for searching free stock photos"""

    BASE_URL = "https://api.unsplash.com"

    def __init__(self):
        self.access_key = settings.UNSPLASH_ACCESS_KEY
        if not self.access_key:
            logger.warning("UNSPLASH_ACCESS_KEY not configured")

    async def search(
        self,
        query: str,
        page: int = 1,
        per_page: int = 20,
    ) -> ImageSearchResponse:
        """Search Unsplash for photos"""
        if not self.access_key:
            raise ValueError("Unsplash API key not configured")

        async with httpx.AsyncClient() as client:
            response = await client.get(
                f"{self.BASE_URL}/search/photos",
                params={
                    "query": query,
                    "page": page,
                    "per_page": min(per_page, 30),  # Unsplash max is 30
                },
                headers={
                    "Authorization": f"Client-ID {self.access_key}",
                    "Accept-Version": "v1",
                },
                timeout=30.0,
            )
            response.raise_for_status()
            data = response.json()

        results = []
        for photo in data.get("results", []):
            # Get appropriate image URLs
            urls = photo.get("urls", {})
            user = photo.get("user", {})

            results.append(ImageSearchResult(
                id=photo["id"],
                url=urls.get("regular", urls.get("full", "")),
                thumbnail_url=urls.get("small", urls.get("thumb", "")),
                width=photo.get("width", 0),
                height=photo.get("height", 0),
                alt_text=photo.get("alt_description") or photo.get("description"),
                attribution=f"Photo by {user.get('name', 'Unknown')} on Unsplash",
                source="unsplash",
            ))

        return ImageSearchResponse(
            results=results,
            total=data.get("total", 0),
            page=page,
            per_page=per_page,
        )

    async def download_image(self, photo_id: str) -> tuple[bytes, str]:
        """Download an image and trigger download tracking for Unsplash"""
        if not self.access_key:
            raise ValueError("Unsplash API key not configured")

        async with httpx.AsyncClient() as client:
            # First, get photo details to get download URL
            response = await client.get(
                f"{self.BASE_URL}/photos/{photo_id}",
                headers={
                    "Authorization": f"Client-ID {self.access_key}",
                    "Accept-Version": "v1",
                },
                timeout=30.0,
            )
            response.raise_for_status()
            photo = response.json()

            # Trigger download tracking (required by Unsplash API guidelines)
            download_location = photo.get("links", {}).get("download_location")
            if download_location:
                await client.get(
                    download_location,
                    headers={"Authorization": f"Client-ID {self.access_key}"},
                    timeout=10.0,
                )

            # Download the actual image
            image_url = photo.get("urls", {}).get("regular", photo.get("urls", {}).get("full"))
            if not image_url:
                raise ValueError("No image URL found")

            img_response = await client.get(image_url, timeout=60.0)
            img_response.raise_for_status()

            # Determine file extension
            content_type = img_response.headers.get("content-type", "image/jpeg")
            ext = "jpg" if "jpeg" in content_type else content_type.split("/")[-1]

            return img_response.content, ext


class FreepikClient:
    """Freepik API client for searching stock images"""

    BASE_URL = "https://api.freepik.com/v1"

    def __init__(self):
        self.api_key = settings.FREEPIK_API_KEY
        if not self.api_key:
            logger.warning("FREEPIK_API_KEY not configured")

    async def search(
        self,
        query: str,
        page: int = 1,
        per_page: int = 20,
    ) -> ImageSearchResponse:
        """Search Freepik for images"""
        if not self.api_key:
            raise ValueError("Freepik API key not configured")

        async with httpx.AsyncClient() as client:
            response = await client.get(
                f"{self.BASE_URL}/resources",
                params={
                    "term": query,
                    "page": page,
                    "limit": min(per_page, 100),
                    "filters[content_type][photo]": 1,  # Only photos
                },
                headers={
                    "x-freepik-api-key": self.api_key,
                    "Accept-Language": "en-US",
                },
                timeout=30.0,
            )
            response.raise_for_status()
            data = response.json()

        results = []
        for item in data.get("data", []):
            # Get image URLs from Freepik response
            image = item.get("image", {})

            results.append(ImageSearchResult(
                id=str(item.get("id", "")),
                url=image.get("source", {}).get("url", ""),
                thumbnail_url=image.get("source", {}).get("url", ""),  # Freepik uses same URL
                width=image.get("source", {}).get("width", 0),
                height=image.get("source", {}).get("height", 0),
                alt_text=item.get("title"),
                attribution="Image from Freepik",
                source="freepik",
            ))

        meta = data.get("meta", {})
        return ImageSearchResponse(
            results=results,
            total=meta.get("pagination", {}).get("total", 0),
            page=page,
            per_page=per_page,
        )

    async def download_image(self, resource_id: str) -> tuple[bytes, str]:
        """Download an image from Freepik"""
        if not self.api_key:
            raise ValueError("Freepik API key not configured")

        async with httpx.AsyncClient() as client:
            # Get download URL
            response = await client.get(
                f"{self.BASE_URL}/resources/{resource_id}/download",
                headers={
                    "x-freepik-api-key": self.api_key,
                },
                timeout=30.0,
            )
            response.raise_for_status()
            data = response.json()

            download_url = data.get("data", {}).get("url")
            if not download_url:
                raise ValueError("No download URL returned")

            # Download the image
            img_response = await client.get(download_url, timeout=60.0)
            img_response.raise_for_status()

            content_type = img_response.headers.get("content-type", "image/jpeg")
            ext = "jpg" if "jpeg" in content_type else content_type.split("/")[-1]

            return img_response.content, ext


class ImageApiClient:
    """
    Unified client for searching and downloading images from multiple sources.
    Handles local storage of downloaded images.
    """

    def __init__(self):
        self.unsplash = UnsplashClient()
        self.freepik = FreepikClient()
        self.storage_path = Path(settings.ASSET_STORAGE_PATH)

    async def search(
        self,
        query: str,
        source: str = "unsplash",
        page: int = 1,
        per_page: int = 20,
    ) -> ImageSearchResponse:
        """
        Search for images from specified source.

        Args:
            query: Search term
            source: 'unsplash' or 'freepik'
            page: Page number (1-indexed)
            per_page: Results per page

        Returns:
            ImageSearchResponse with results
        """
        if source == "freepik":
            return await self.freepik.search(query, page, per_page)
        else:
            return await self.unsplash.search(query, page, per_page)

    async def download_and_store(
        self,
        website_id: int,
        image_id: str,
        source: str,
        alt_text: Optional[str] = None,
        attribution: Optional[str] = None,
    ) -> dict:
        """
        Download an image and store it locally.

        Args:
            website_id: Website ID for organizing storage
            image_id: ID from the image source
            source: 'unsplash' or 'freepik'
            alt_text: Alt text for the image
            attribution: Attribution text

        Returns:
            Dict with file info (path, filename, etc.)
        """
        # Download the image
        if source == "freepik":
            image_data, ext = await self.freepik.download_image(image_id)
        else:
            image_data, ext = await self.unsplash.download_image(image_id)

        # Create storage directory for this website
        website_dir = self.storage_path / str(website_id)
        website_dir.mkdir(parents=True, exist_ok=True)

        # Generate unique filename
        content_hash = hashlib.md5(image_data).hexdigest()[:8]
        timestamp = datetime.utcnow().strftime("%Y%m%d%H%M%S")
        filename = f"{source}_{image_id}_{timestamp}_{content_hash}.{ext}"

        # Save the file
        file_path = website_dir / filename
        file_path.write_bytes(image_data)

        logger.info(f"Saved image to {file_path}")

        return {
            "filename": filename,
            "file_path": str(file_path),
            "file_size": len(image_data),
            "mime_type": f"image/{ext}",
            "source": source,
            "source_id": image_id,
            "alt_text": alt_text,
            "attribution": attribution,
        }

    async def download_from_url(
        self,
        website_id: int,
        url: str,
        source: str = "url",
        alt_text: Optional[str] = None,
        attribution: Optional[str] = None,
    ) -> dict:
        """
        Download an image from a direct URL and store it locally.

        Args:
            website_id: Website ID for organizing storage
            url: Direct URL to the image
            source: Source identifier
            alt_text: Alt text for the image
            attribution: Attribution text

        Returns:
            Dict with file info
        """
        async with httpx.AsyncClient() as client:
            response = await client.get(url, timeout=60.0, follow_redirects=True)
            response.raise_for_status()
            image_data = response.content

            content_type = response.headers.get("content-type", "image/jpeg")
            if "jpeg" in content_type or "jpg" in content_type:
                ext = "jpg"
            elif "png" in content_type:
                ext = "png"
            elif "webp" in content_type:
                ext = "webp"
            elif "gif" in content_type:
                ext = "gif"
            else:
                ext = "jpg"

        # Create storage directory
        website_dir = self.storage_path / str(website_id)
        website_dir.mkdir(parents=True, exist_ok=True)

        # Generate filename
        content_hash = hashlib.md5(image_data).hexdigest()[:8]
        timestamp = datetime.utcnow().strftime("%Y%m%d%H%M%S")
        filename = f"{source}_{timestamp}_{content_hash}.{ext}"

        # Save
        file_path = website_dir / filename
        file_path.write_bytes(image_data)

        logger.info(f"Saved image from URL to {file_path}")

        return {
            "filename": filename,
            "file_path": str(file_path),
            "file_size": len(image_data),
            "mime_type": f"image/{ext}",
            "source": source,
            "original_url": url,
            "alt_text": alt_text,
            "attribution": attribution,
        }


# Singleton instance
image_api_client = ImageApiClient()
