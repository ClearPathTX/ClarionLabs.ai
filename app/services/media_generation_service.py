"""
Media Generation Service — Central Orchestrator

Ties together prompt enhancement, AI generation, overlay compositing, and media storage.
Both /generate and /chat endpoints call into this service, eliminating duplicated logic.
"""

from typing import Dict, Optional, Tuple
from loguru import logger
from sqlalchemy.orm import Session
import os
import uuid
import base64
import shutil
from datetime import datetime

from app.services.job_status_service import JobStatusService, JobStatus
from app.services.visual_patterns_service import visual_patterns_service
from app.services.media_storage import (
    download_media, save_media_metadata, get_local_media_url,
    ensure_storage_directory, MEDIA_STORAGE_DIR,
)
from app.services.prompt_enhancement import (
    enhance_prompt_with_claude, PLACEMENT_SIZE_MAP,
)
from app.services.ai_model_dispatch import generate_media_with_ai
from app.schemas.media import ColorPalette, TextOverlaySettings, LogoSettings


# ---------------------------------------------------------------------------
# 1. Prompt enhancement pipeline
# ---------------------------------------------------------------------------

def enhance_prompt_pipeline(
    user_prompt: str,
    media_type: str,
    account_id: Optional[str] = None,
    style_preset: Optional[str] = None,
    mood_tone: Optional[str] = None,
    color_palette: Optional[ColorPalette] = None,
    placement: Optional[str] = None,
    image_size: Optional[str] = None,
) -> str:
    """
    Run the full prompt enhancement pipeline:
    visual-pattern injection -> Claude optimisation -> truncation for video.
    """
    # Step 1 — Enhance with learned visual patterns
    try:
        pattern_enhanced_prompt, patterns_used = (
            visual_patterns_service.enhance_prompt_with_patterns(
                user_prompt, account_id=account_id
            )
        )
        logger.info(f"Visual patterns applied: {list(patterns_used.keys())}")
    except Exception as e:
        logger.warning(f"Visual patterns enhancement failed, using original prompt: {e}")
        pattern_enhanced_prompt = user_prompt

    # Step 2 — Resolve effective image size from placement if not explicit
    effective_image_size = image_size or PLACEMENT_SIZE_MAP.get(placement, "1024x1024")

    # Step 3 — Enhance with Claude (overlays are composited separately)
    enhanced_prompt = enhance_prompt_with_claude(
        pattern_enhanced_prompt,
        media_type,
        style_preset,
        mood_tone,
        color_palette,
        None,  # overlay_text — composited separately
        None,  # text_overlay_settings — composited separately
        placement=placement,
        image_size=effective_image_size,
    )

    # Step 4 — Truncate for Runway / video models (1000 char limit)
    if media_type == "video" and len(enhanced_prompt) > 1000:
        enhanced_prompt = enhanced_prompt[:1000]

    return enhanced_prompt


# ---------------------------------------------------------------------------
# 2. Image overlay compositing
# ---------------------------------------------------------------------------

async def apply_image_overlays(
    image_url: str,
    overlay_text: Optional[str],
    cta_text: Optional[str],
    logo_base64: Optional[str],
    text_overlay_settings: Optional[TextOverlaySettings] = None,
    color_palette: Optional[ColorPalette] = None,
    logo_settings: Optional[LogoSettings] = None,
) -> str:
    """
    Apply text + logo overlays onto a generated image via image_compositor.
    Returns a base64 data-URL on success, or the original *image_url* on failure.
    """
    from app.services.image_compositor import image_compositor

    # --- Text overlay defaults ---
    text_position = "bottom"
    text_alignment = "center"
    headline_color = None  # auto-detect from background
    cta_text_color = "#FFFFFF"
    headline_font_size = 100
    cta_font_size = 60
    font_family = "default"
    text_shadow = True
    text_outline = False
    text_outline_color = "#000000"
    cta_bg_color = "#06b6d4"
    cta_padding = 20

    if text_overlay_settings:
        text_position = text_overlay_settings.position
        text_alignment = text_overlay_settings.alignment
        headline_color = text_overlay_settings.headline_color
        cta_text_color = text_overlay_settings.cta_text_color or "#FFFFFF"
        headline_font_size = text_overlay_settings.headline_font_size
        cta_font_size = text_overlay_settings.cta_font_size
        font_family = text_overlay_settings.font_family
        text_shadow = text_overlay_settings.text_shadow
        text_outline = text_overlay_settings.text_outline
        text_outline_color = text_overlay_settings.text_outline_color
        cta_bg_color = text_overlay_settings.cta_bg_color
        cta_padding = text_overlay_settings.cta_padding

    # --- Color palette ---
    primary_color = "#06b6d4"
    accent_color = "#22d3ee"
    if color_palette:
        primary_color = color_palette.primary
        accent_color = color_palette.accent

    # --- Logo defaults ---
    logo_position = "top-right"
    logo_max_height = 120
    if logo_settings:
        logo_position = logo_settings.position
        logo_max_height = logo_settings.max_height

    try:
        composited_image = await image_compositor.composite_image(
            image_url=image_url,
            headline_text=overlay_text,
            cta_text=cta_text,
            logo_base64=logo_base64,
            text_position=text_position,
            text_alignment=text_alignment,
            primary_color=primary_color,
            accent_color=accent_color,
            headline_color=headline_color,
            cta_text_color=cta_text_color,
            headline_font_size=headline_font_size,
            cta_font_size=cta_font_size,
            font_family=font_family,
            text_shadow=text_shadow,
            text_outline=text_outline,
            text_outline_color=text_outline_color,
            cta_bg_color=cta_bg_color,
            cta_padding=cta_padding,
            logo_position=logo_position,
            logo_max_height=logo_max_height,
        )
        return f"data:image/png;base64,{base64.b64encode(composited_image).decode('utf-8')}"

    except Exception as e:
        logger.error(f"Failed to apply image overlays: {e}")
        return image_url


# ---------------------------------------------------------------------------
# 3. Video overlay compositing
# ---------------------------------------------------------------------------

async def apply_video_overlays(
    video_url: str,
    overlay_text: Optional[str],
    cta_text: Optional[str],
    logo_base64: Optional[str],
    text_overlay_settings: Optional[TextOverlaySettings] = None,
    logo_settings: Optional[LogoSettings] = None,
    job_id: Optional[str] = None,
) -> str:
    """
    Apply text + logo overlays onto a video via video_compositor (FFmpeg).
    Returns the composited file path on success, or the original *video_url* on failure.
    """
    from app.services.video_compositor import video_compositor

    if not video_compositor.is_available():
        logger.warning("FFmpeg not available — skipping video overlays")
        return video_url

    if job_id:
        JobStatusService.update_status(
            job_id,
            JobStatus.COMPOSITING,
            current_step="Adding text and logo overlays to video...",
            progress_percent=85,
        )

    # --- Text overlay defaults (video-appropriate sizes) ---
    text_position = "bottom"
    text_alignment = "center"
    headline_color = "#FFFFFF"
    cta_text_color = "#FFFFFF"
    headline_font_size = 48
    cta_font_size = 32
    font_family = "default"
    text_shadow = True
    text_outline = False
    text_outline_color = "#000000"
    cta_bg_color = "#06b6d4"

    if text_overlay_settings:
        text_position = text_overlay_settings.position
        text_alignment = text_overlay_settings.alignment
        headline_color = text_overlay_settings.headline_color or "#FFFFFF"
        cta_text_color = text_overlay_settings.cta_text_color or "#FFFFFF"
        headline_font_size = min(text_overlay_settings.headline_font_size, 72)
        cta_font_size = min(text_overlay_settings.cta_font_size, 48)
        font_family = text_overlay_settings.font_family
        text_shadow = text_overlay_settings.text_shadow
        text_outline = text_overlay_settings.text_outline
        text_outline_color = text_overlay_settings.text_outline_color
        cta_bg_color = text_overlay_settings.cta_bg_color

    # --- Logo defaults (video-appropriate sizes) ---
    logo_position = "top-right"
    logo_max_height = 100
    logo_scale = 0.15
    logo_opacity = 1.0

    if logo_settings:
        logo_position = logo_settings.position
        logo_max_height = min(logo_settings.max_height, 100)
        logo_scale = logo_settings.scale or 0.15
        logo_opacity = logo_settings.opacity or 1.0

    try:
        composited_path = await video_compositor.composite_video(
            video_url=video_url,
            headline_text=overlay_text,
            cta_text=cta_text,
            logo_base64=logo_base64,
            text_position=text_position,
            text_alignment=text_alignment,
            headline_color=headline_color,
            cta_text_color=cta_text_color,
            headline_font_size=headline_font_size,
            cta_font_size=cta_font_size,
            font_family=font_family,
            text_shadow=text_shadow,
            text_outline=text_outline,
            text_outline_color=text_outline_color,
            cta_bg_color=cta_bg_color,
            logo_position=logo_position,
            logo_max_height=logo_max_height,
            logo_scale=logo_scale,
            logo_opacity=logo_opacity,
        )
        if composited_path:
            logger.info(f"Video composited successfully: {composited_path}")
            return composited_path

        logger.error("Video compositing returned None — using original video")
        return video_url

    except Exception as e:
        logger.error(f"Failed to apply video overlays: {e}")
        return video_url


# ---------------------------------------------------------------------------
# 4. Persist generated media to disk + database
# ---------------------------------------------------------------------------

async def save_generated_media(
    db: Session,
    media_id: str,
    media_type: str,
    final_url: str,
    enhanced_prompt: str,
    original_prompt: str,
    original_external_url: str = "",
    style_preset: Optional[str] = None,
    mood_tone: Optional[str] = None,
    video_length: Optional[int] = None,
    placement: Optional[str] = None,
    primary_text: Optional[str] = None,
    source_ad_id: Optional[str] = None,
    organization_id: Optional[str] = None,
) -> Tuple[str, Optional[int]]:
    """
    Save generated media to local disk and record metadata in the database.

    Handles three URL shapes:
      1. Local file path  (e.g. from Veo/FFmpeg temp files)
      2. HTTP(S) URL      (e.g. from Runway / OpenAI)
      3. Base64 data URL  (e.g. overlaid images)

    Returns (response_url, file_size).
    """
    ext = ".mp4" if media_type == "video" else ".png"
    filename = f"{media_id}{ext}"
    dest_path = os.path.join(MEDIA_STORAGE_DIR, filename)

    def _save_metadata(local_path: str, file_size: int, external_url: str = "") -> Tuple[str, int]:
        save_media_metadata(
            db=db,
            media_id=media_id,
            media_type=media_type,
            filename=os.path.basename(local_path),
            local_path=local_path,
            external_url=external_url,
            prompt=enhanced_prompt,
            original_prompt=original_prompt,
            file_size_bytes=file_size,
            style_preset=style_preset,
            mood_tone=mood_tone,
            video_length=video_length,
            placement=placement,
            primary_text=primary_text,
            source_ad_id=source_ad_id,
            organization_id=organization_id,
        )
        return get_local_media_url(media_id), file_size

    try:
        # --- Case 1: Local file (Veo base64-decoded temp or FFmpeg output) ---
        if final_url and os.path.isfile(final_url):
            ensure_storage_directory()
            shutil.copy2(final_url, dest_path)
            try:
                os.remove(final_url)
            except Exception:
                pass  # temp-file cleanup is non-critical
            file_size = os.path.getsize(dest_path)
            return _save_metadata(dest_path, file_size, original_external_url)

        # --- Case 2: HTTP(S) URL ---
        if final_url and final_url.startswith("http"):
            ensure_storage_directory()
            local_path, file_size = await download_media(final_url, media_id, media_type)
            return _save_metadata(local_path, file_size, final_url)

        # --- Case 3: Base64 data URL ---
        if final_url and final_url.startswith("data:"):
            ensure_storage_directory()
            base64_data = final_url.split(",", 1)[1] if "," in final_url else final_url
            image_bytes = base64.b64decode(base64_data)
            with open(dest_path, "wb") as f:
                f.write(image_bytes)
            file_size = len(image_bytes)
            return _save_metadata(dest_path, file_size, original_external_url)

    except Exception as e:
        logger.error(f"Failed to save media to local storage: {e}")

    # Fall back — return whatever URL we have
    return (final_url or "", None)


# ---------------------------------------------------------------------------
# 5. Main orchestration: generate → overlay → save
# ---------------------------------------------------------------------------

async def generate_and_save(
    db: Session,
    media_type: str,
    prompt: str,
    original_prompt: str,
    job_id: str,
    image_size: str = "1024x1024",
    video_length: Optional[int] = None,
    include_audio: bool = False,
    model: Optional[str] = None,
    overlay_text: Optional[str] = None,
    cta_text: Optional[str] = None,
    logo_base64: Optional[str] = None,
    apply_overlays: bool = True,
    text_overlay_settings: Optional[TextOverlaySettings] = None,
    color_palette: Optional[ColorPalette] = None,
    logo_settings: Optional[LogoSettings] = None,
    style_preset: Optional[str] = None,
    mood_tone: Optional[str] = None,
    placement: Optional[str] = None,
    primary_text: Optional[str] = None,
    source_ad_id: Optional[str] = None,
    organization_id: Optional[str] = None,
) -> Dict:
    """
    End-to-end orchestration used by both /generate and /chat endpoints.

    1. Generate media with the appropriate AI provider
    2. Apply image or video overlays (if requested)
    3. Persist to disk + database
    4. Return a response dict ready for the API layer
    """
    media_id = str(uuid.uuid4())

    # --- 1. Generate ---
    try:
        result = await generate_media_with_ai(
            prompt, media_type, video_length, job_id, image_size, include_audio, model,
        )
    except Exception as e:
        JobStatusService.fail_job(job_id, str(e)[:200])
        raise

    final_url = result.get("url", "")
    original_external_url = final_url
    has_overlay_content = overlay_text or cta_text or logo_base64

    # --- 2. Overlays ---
    if apply_overlays and final_url and has_overlay_content:
        if media_type == "image":
            final_url = await apply_image_overlays(
                image_url=final_url,
                overlay_text=overlay_text,
                cta_text=cta_text,
                logo_base64=logo_base64,
                text_overlay_settings=text_overlay_settings,
                color_palette=color_palette,
                logo_settings=logo_settings,
            )
        elif media_type == "video":
            final_url = await apply_video_overlays(
                video_url=final_url,
                overlay_text=overlay_text,
                cta_text=cta_text,
                logo_base64=logo_base64,
                text_overlay_settings=text_overlay_settings,
                logo_settings=logo_settings,
                job_id=job_id,
            )

    # --- 3. Download / persist ---
    JobStatusService.update_status(
        job_id,
        JobStatus.DOWNLOADING,
        current_step="Saving media file...",
        progress_percent=90,
    )

    response_url, file_size = await save_generated_media(
        db=db,
        media_id=media_id,
        media_type=media_type,
        final_url=final_url,
        enhanced_prompt=prompt,
        original_prompt=original_prompt,
        original_external_url=original_external_url,
        style_preset=style_preset,
        mood_tone=mood_tone,
        video_length=video_length if media_type == "video" else None,
        placement=placement,
        primary_text=primary_text,
        source_ad_id=source_ad_id,
        organization_id=organization_id,
    )

    # --- 4. Complete job ---
    JobStatusService.complete_job(
        job_id,
        media_url=response_url,
        file_size_bytes=file_size,
    )

    return {
        "id": media_id,
        "type": media_type,
        "url": response_url,
        "prompt": prompt,
        "status": "complete",
        "created_at": datetime.utcnow().isoformat(),
        "job_id": job_id,
        "placement": placement,
        "primary_text": primary_text,
    }
