"""
Media Generator API Routes

Thin route handlers that delegate to the service layer:
- app.services.prompt_enhancement      — prompt building / Claude optimisation
- app.services.ai_model_dispatch       — OpenAI / Freepik / Veo dispatch
- app.services.media_generation_service — orchestration (enhance → generate → overlay → save)
"""

from fastapi import APIRouter, HTTPException, status, Depends, Request
from fastapi.responses import FileResponse
from loguru import logger
import os
import uuid
import base64
import json
import re
from datetime import datetime
from typing import Optional

from app.schemas.media import (
    GenerateMediaRequest, GeneratedMediaResponse, MediaChatRequest, MediaChatResponse,
    ChatMessage, VideoEditRequest, UpscaleRequest, RelightRequest, StyleTransferRequest,
    MusicRequest, SoundEffectRequest, GenerateLikeRequest, GenerateBlendRequest,
    MontageRequest, MontageChatRequest, MontageChatMessage, TextSlide,
)
from app.services.media_generation_service import (
    enhance_prompt_pipeline, generate_and_save, save_generated_media,
    apply_image_overlays,
)
from app.services.ai_model_dispatch import generate_media_with_ai
from app.services.prompt_enhancement import (
    build_creative_assistant_prompt, enhance_prompt_with_claude, PLACEMENT_SIZE_MAP,
)
from app.services.media_storage import (
    download_media, save_media_metadata, get_local_media_url,
    delete_media_file, ensure_storage_directory, MEDIA_STORAGE_DIR,
)
from app.services.job_status_service import JobStatusService, JobStatus
from app.services.visual_patterns_service import visual_patterns_service
from app.services.freepik_ai_service import freepik_ai_service
from app.services.google_veo_service import google_veo_service
from app.services.s3_meta_media import get_image_url_cached, get_thumbnail_url_cached
from app.services.rate_limit_service import rate_limit, RateLimitConfig
from app.db.session import SessionLocal, get_db
from app.core.security import get_current_user
from app.core.config import settings
from app.models.sqlalchemy_models import User
from app.core.tenant import TenantContext, get_tenant_context
from sqlalchemy.orm import Session
from sqlalchemy import text as sa_text
import anthropic
import openai
import asyncio

router = APIRouter(prefix="/media", tags=["Media Generator"])

# Initialize clients
anthropic_client = anthropic.Anthropic(api_key=os.getenv("ANTHROPIC_API_KEY"))


# =========================================================================
# POST /generate — Main media generation endpoint
# =========================================================================

@router.post("/generate", response_model=GeneratedMediaResponse)
async def generate_media(
    request: GenerateMediaRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context),
    _rate_limit: None = Depends(rate_limit(*RateLimitConfig.IMAGE_GENERATION)),
):
    """
    Generate an image or video using AI.

    Uses Claude to optimize the prompt, then GPT Image / Veo / Freepik to generate.
    Optionally applies text and logo overlays via image/video compositing.
    """
    job_id = str(uuid.uuid4())
    JobStatusService.create_job(job_id, request.media_type, request.prompt)
    logger.info(f"Media generation: job={job_id}, type={request.media_type}, placement={request.placement}")

    # --- Input validation (HTTP-level) ---
    if request.media_type not in ("image", "video"):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="media_type must be 'image' or 'video'")

    VALID_PLACEMENTS = {"feed", "stories_reels", "right_column", "carousel"}
    if request.placement and request.placement not in VALID_PLACEMENTS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"placement must be one of: {', '.join(sorted(VALID_PLACEMENTS))}",
        )

    if request.media_type == "video" and request.placement == "right_column":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Video is not supported for right_column placement (desktop sidebar). Use feed, stories_reels, or carousel instead.",
        )

    if request.media_type == "video" and request.video_length and request.video_length not in [5, 10, 15, 20]:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="video_length must be 5, 10, 15, or 20 seconds")

    # --- Prompt enhancement ---
    JobStatusService.update_status(job_id, JobStatus.OPTIMIZING_PROMPT, current_step="Optimizing prompt with AI...", progress_percent=5)

    effective_image_size = request.image_size or PLACEMENT_SIZE_MAP.get(request.placement, "1024x1024")

    enhanced_prompt = await asyncio.to_thread(
        enhance_prompt_pipeline,
        request.prompt,
        request.media_type,
        account_id=request.account_id,
        style_preset=request.style_preset,
        mood_tone=request.mood_tone,
        color_palette=request.color_palette,
        placement=request.placement,
        image_size=effective_image_size,
    )

    # --- Generate, overlay, save ---
    try:
        result = await generate_and_save(
            db=db,
            media_type=request.media_type,
            prompt=enhanced_prompt,
            original_prompt=request.prompt,
            job_id=job_id,
            image_size=effective_image_size,
            video_length=request.video_length,
            include_audio=request.include_audio or False,
            model=request.model,
            overlay_text=request.overlay_text,
            cta_text=request.cta_text,
            logo_base64=request.logo_base64,
            apply_overlays=request.apply_overlays,
            text_overlay_settings=request.text_overlay_settings,
            color_palette=request.color_palette,
            logo_settings=request.logo_settings,
            style_preset=request.style_preset,
            mood_tone=request.mood_tone,
            placement=request.placement,
            primary_text=request.primary_text,
            source_ad_id=request.source_ad_id,
            organization_id=ctx.org_id,
        )
    except openai.BadRequestError as e:
        error_msg = f"Invalid request: {str(e)}"
        JobStatusService.fail_job(job_id, error_msg[:200])
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=error_msg)
    except openai.RateLimitError as e:
        error_msg = "Rate limit exceeded. Please wait a moment and try again."
        JobStatusService.fail_job(job_id, error_msg)
        raise HTTPException(status_code=status.HTTP_429_TOO_MANY_REQUESTS, detail=error_msg)
    except openai.AuthenticationError as e:
        error_msg = "API authentication failed. Please contact support."
        JobStatusService.fail_job(job_id, error_msg)
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=error_msg)
    except HTTPException:
        raise
    except Exception as e:
        error_msg = str(e)[:200] if str(e) else "Unknown generation error"
        JobStatusService.fail_job(job_id, error_msg)
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=f"Generation failed: {error_msg}")

    return GeneratedMediaResponse(**result)


# =========================================================================
# POST /chat — Creative assistant chat
# =========================================================================

@router.post("/chat", response_model=MediaChatResponse)
async def chat_with_assistant(
    request: MediaChatRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context),
    _rate_limit: None = Depends(rate_limit(*RateLimitConfig.AI_GENERATION)),
):
    """
    Chat with the creative assistant for guided media generation.
    Uses AI-learned visual patterns from top-performing ads.
    """
    logger.info(f"Media chat request: {request.message[:50]}...")

    system_prompt = build_creative_assistant_prompt(request.account_id)

    # Add logo context
    user_message = request.message
    if request.logo_base64:
        user_message = f"{request.message}\n\n[User has provided a logo to include in the ad]"

    messages = [{"role": msg.role, "content": msg.content} for msg in request.conversation_history]
    messages.append({"role": "user", "content": user_message})

    try:
        response = anthropic_client.messages.create(
            model=settings.ANTHROPIC_MODEL,
            max_tokens=2048,
            system=system_prompt,
            messages=messages,
        )
        assistant_message = response.content[0].text

        generated_media = None
        suggested_settings = None

        # Parse JSON generation block from Claude's response
        if "```json" in assistant_message:
            json_match = re.search(r'```json\s*(.*?)\s*```', assistant_message, re.DOTALL)
            if json_match:
                try:
                    generation_request = json.loads(json_match.group(1))

                    if generation_request.get("generate"):
                        media_type = generation_request.get("media_type", "image")
                        base_prompt = generation_request.get("sora_prompt", request.message)
                        video_length = generation_request.get("video_length", 15)
                        image_size = generation_request.get("image_size", "1024x1024")
                        placement = generation_request.get("placement")

                        # Create a job for tracking
                        job_id = str(uuid.uuid4())
                        JobStatusService.create_job(job_id, media_type, base_prompt[:100])

                        # Enhance prompt via the pipeline
                        enhanced_prompt = await asyncio.to_thread(
                            enhance_prompt_pipeline,
                            base_prompt,
                            media_type,
                            account_id=request.account_id,
                            style_preset=generation_request.get("style_preset"),
                            mood_tone=generation_request.get("mood_tone"),
                            placement=placement,
                            image_size=image_size,
                        )

                        # Generate, overlay (logo from chat request), and save
                        result = await generate_and_save(
                            db=db,
                            media_type=media_type,
                            prompt=enhanced_prompt,
                            original_prompt=base_prompt,
                            job_id=job_id,
                            image_size=image_size,
                            video_length=video_length if media_type == "video" else None,
                            include_audio=False,
                            overlay_text=generation_request.get("overlay_text"),
                            cta_text=generation_request.get("cta_text"),
                            logo_base64=request.logo_base64,
                            apply_overlays=bool(request.logo_base64 or generation_request.get("overlay_text") or generation_request.get("cta_text")),
                            style_preset=generation_request.get("style_preset"),
                            mood_tone=generation_request.get("mood_tone"),
                            placement=placement,
                            primary_text=generation_request.get("primary_text"),
                            organization_id=ctx.org_id,
                        )

                        generated_media = GeneratedMediaResponse(**result)

                        suggested_settings = {
                            "media_type": media_type,
                            "video_length": video_length,
                            "overlay_text": generation_request.get("overlay_text"),
                            "cta_text": generation_request.get("cta_text"),
                            "primary_text": generation_request.get("primary_text"),
                            "style_preset": generation_request.get("style_preset"),
                            "mood_tone": generation_request.get("mood_tone"),
                            "image_size": generation_request.get("image_size"),
                            "placement": placement,
                        }

                        # Clean the JSON block from the message
                        assistant_message = re.sub(r'```json\s*.*?\s*```', '', assistant_message, flags=re.DOTALL).strip()

                except json.JSONDecodeError:
                    logger.warning("Failed to parse generation JSON from Claude response")

        return MediaChatResponse(
            message=assistant_message,
            generated_media=generated_media,
            suggested_settings=suggested_settings,
        )

    except anthropic.APIError as e:
        logger.error(f"Anthropic API error: {e}")
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Failed to get response from AI assistant")


# =========================================================================
# GET /status/{generation_id} — Job status polling
# =========================================================================

@router.get("/status/{generation_id}")
async def get_generation_status(generation_id: str, current_user: User = Depends(get_current_user)):
    """Get the status of an async generation request."""
    job_status = JobStatusService.get_status(generation_id)
    if not job_status:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Job {generation_id} not found or expired")

    return {
        "id": generation_id,
        "status": job_status.get("status", "unknown"),
        "current_step": job_status.get("current_step"),
        "progress_percent": job_status.get("progress_percent", 0),
        "media_type": job_status.get("media_type"),
        "prompt": job_status.get("prompt"),
        "media_url": job_status.get("media_url"),
        "file_size_bytes": job_status.get("file_size_bytes"),
        "error_message": job_status.get("error_message"),
        "created_at": job_status.get("created_at"),
        "updated_at": job_status.get("updated_at"),
        "elapsed_seconds": job_status.get("elapsed_seconds"),
    }


# =========================================================================
# GET /history — Media generation history
# =========================================================================

@router.get("/history")
async def get_media_history(
    limit: int = 20,
    offset: int = 0,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context),
):
    """Get user's media generation history."""
    try:
        from app.models.sqlalchemy_models import GeneratedMedia as GeneratedMediaModel

        media_list = (
            db.query(GeneratedMediaModel)
            .filter(GeneratedMediaModel.organization_id == ctx.org_id)
            .order_by(GeneratedMediaModel.created_at.desc())
            .offset(offset)
            .limit(limit)
            .all()
        )

        return [
            {
                "id": m.id,
                "media_type": m.media_type,
                "filename": m.filename,
                "url": f"/media/file/{m.id}",
                "external_url": m.external_url,
                "prompt": m.prompt,
                "style_preset": m.style_preset,
                "mood_tone": m.mood_tone,
                "file_size_bytes": m.file_size_bytes,
                "placement": m.placement,
                "primary_text": m.primary_text,
                "created_at": m.created_at.isoformat() if m.created_at else None,
                "downloaded_at": m.downloaded_at.isoformat() if m.downloaded_at else None,
            }
            for m in media_list
        ]
    except Exception as e:
        logger.error(f"Error fetching media history: {e}")
        return []


# =========================================================================
# GET /file/{media_id} — Serve media file
# =========================================================================

@router.get("/file/{media_id}")
async def serve_media(
    media_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context),
):
    """Serve locally stored media file."""
    from app.models.sqlalchemy_models import GeneratedMedia as GeneratedMediaModel

    media = db.query(GeneratedMediaModel).filter(
        GeneratedMediaModel.id == media_id,
        GeneratedMediaModel.organization_id == ctx.org_id,
    ).first()

    if not media:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Media {media_id} not found")

    if not os.path.exists(media.local_path):
        logger.error(f"Media file not found on disk: {media.local_path}")
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Media file not found on disk")

    content_type_map = {"video": "video/mp4", "audio": "audio/mpeg"}
    content_type = content_type_map.get(media.media_type, "image/png")

    return FileResponse(path=media.local_path, media_type=content_type, filename=media.filename)


# =========================================================================
# DELETE /{media_id} — Delete media
# =========================================================================

@router.delete("/{media_id}")
async def delete_media(
    media_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context),
):
    """Delete generated media file and database record."""
    from app.models.sqlalchemy_models import GeneratedMedia as GeneratedMediaModel

    media = db.query(GeneratedMediaModel).filter(
        GeneratedMediaModel.id == media_id,
        GeneratedMediaModel.organization_id == ctx.org_id,
    ).first()

    if not media:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Media {media_id} not found")

    file_deleted = delete_media_file(media.local_path)
    db.delete(media)
    db.commit()
    logger.info(f"Deleted media {media_id} (file_deleted={file_deleted})")

    return {"status": "deleted", "id": media_id, "file_deleted": file_deleted}


# =========================================================================
# POST /edit-video — Trim / add logo to existing video
# =========================================================================

@router.post("/edit-video")
async def edit_video(
    request: VideoEditRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context),
    _rate_limit: None = Depends(rate_limit(*RateLimitConfig.VIDEO_GENERATION)),
):
    """Edit a video with trimming and logo overlay."""
    from app.services.video_compositor import video_compositor
    import shutil

    if not video_compositor.is_available():
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="FFmpeg not available for video editing")

    logger.info(f"Video edit request: media_id={request.media_id}, trim={request.trim_start}-{request.trim_end}")

    try:
        video_path = request.media_url

        # Resolve /media/file/<id> to local path
        if video_path.startswith("/media/file/"):
            file_media_id = video_path.split("/")[-1]
            from app.models.sqlalchemy_models import GeneratedMedia as GeneratedMediaModel
            media = db.query(GeneratedMediaModel).filter(
                GeneratedMediaModel.id == file_media_id,
                GeneratedMediaModel.organization_id == ctx.org_id,
            ).first()
            if media:
                video_path = media.local_path

        if not os.path.exists(video_path):
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Video file not found")

        current_path = video_path
        edited_path = None

        # Step 1: Trim
        if request.trim_start is not None or request.trim_end is not None:
            trimmed_path = await video_compositor.trim_video(
                video_path=current_path,
                start_seconds=request.trim_start or 0,
                end_seconds=request.trim_end,
            )
            if trimmed_path:
                current_path = trimmed_path
                edited_path = trimmed_path

        # Step 2: Logo
        if request.logo_base64:
            logo_path = await video_compositor.add_logo_only(
                video_path=current_path,
                logo_base64=request.logo_base64,
                logo_position=request.logo_position or "bottom-right",
                logo_scale=request.logo_scale or 0.15,
                logo_opacity=request.logo_opacity or 1.0,
            )
            if logo_path:
                if edited_path and edited_path != video_path and os.path.exists(edited_path):
                    try:
                        os.remove(edited_path)
                    except Exception:
                        pass
                current_path = logo_path
                edited_path = logo_path

        if not edited_path:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="No edits were applied")

        # Move to permanent storage
        ensure_storage_directory()
        new_media_id = str(uuid.uuid4())
        final_path = os.path.join(MEDIA_STORAGE_DIR, f"{new_media_id}.mp4")
        shutil.move(edited_path, final_path)
        file_size = os.path.getsize(final_path)

        try:
            from app.models.sqlalchemy_models import GeneratedMedia as GeneratedMediaModel
            media_record = GeneratedMediaModel(
                id=new_media_id,
                organization_id=ctx.org_id,
                media_type="video",
                filename=os.path.basename(final_path),
                local_path=final_path,
                external_url="",
                prompt=f"Edited from {request.media_id}",
                original_prompt="",
                file_size_bytes=file_size,
            )
            db.add(media_record)
            db.commit()
        except Exception as e:
            logger.warning(f"Failed to save edited media to database: {e}")

        return {"id": new_media_id, "url": get_local_media_url(new_media_id), "status": "complete", "message": "Video edited successfully"}

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Video editing failed: {e}")
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=f"Video editing failed: {str(e)}")


# =========================================================================
# GET /capabilities — Available AI models and tools
# =========================================================================

@router.get("/capabilities")
async def get_capabilities(current_user: User = Depends(get_current_user)):
    """Return all available AI models, editing tools, and audio tools."""
    caps = freepik_ai_service.get_capabilities()
    caps["image_models"]["gpt-image"] = {
        "label": "GPT Image 1.5",
        "description": "OpenAI's latest -- fast, high-quality, excellent prompt following",
        "speed": "fast",
        "quality": "high",
        "available": True,
        "default": True,
    }
    caps["video_models"]["veo"] = {
        "label": "Google Veo 3",
        "description": "Google's best -- video + synchronized audio, lip-syncing",
        "speed": "medium",
        "quality": "highest",
        "available": google_veo_service.is_available(),
        "default": True,
    }
    return caps


# =========================================================================
# Freepik AI editing endpoints
# =========================================================================

@router.post("/edit/upscale")
async def upscale_image(
    request: UpscaleRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context),
    _rate_limit: None = Depends(rate_limit(*RateLimitConfig.IMAGE_GENERATION)),
):
    """Upscale an image 2x-16x using Freepik AI Upscaler."""
    if not freepik_ai_service.is_available():
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="Freepik API not configured")

    image_url = _resolve_media_url(request.image_url, db)
    job_id = str(uuid.uuid4())
    JobStatusService.create_job(job_id, "image", f"Upscale {request.scale_factor}")

    try:
        result = await freepik_ai_service.upscale_image(image_url, request.scale_factor, job_id)
        media_id = str(uuid.uuid4())
        local_path, file_size = await download_media(result["url"], media_id, "image")
        save_media_metadata(
            db=db, media_id=media_id, media_type="image", filename=os.path.basename(local_path),
            local_path=local_path, external_url=result["url"],
            prompt=f"Upscaled {request.scale_factor}", original_prompt="", file_size_bytes=file_size,
            organization_id=ctx.org_id,
        )
        JobStatusService.complete_job(job_id, media_url=get_local_media_url(media_id), file_size_bytes=file_size)
        return {"id": media_id, "url": get_local_media_url(media_id), "status": "complete", "tool": "upscale", "job_id": job_id}
    except Exception as e:
        JobStatusService.fail_job(job_id, str(e)[:200])
        logger.error(f"Upscale failed: {e}")
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(e))


@router.post("/edit/relight")
async def relight_image(
    request: RelightRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context),
    _rate_limit: None = Depends(rate_limit(*RateLimitConfig.IMAGE_GENERATION)),
):
    """Change the lighting of an image using a text prompt."""
    if not freepik_ai_service.is_available():
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="Freepik API not configured")

    image_url = _resolve_media_url(request.image_url, db)
    job_id = str(uuid.uuid4())
    JobStatusService.create_job(job_id, "image", f"Relight: {request.prompt[:50]}")

    try:
        result = await freepik_ai_service.relight_image(image_url, request.prompt, job_id)
        media_id = str(uuid.uuid4())
        local_path, file_size = await download_media(result["url"], media_id, "image")
        save_media_metadata(
            db=db, media_id=media_id, media_type="image", filename=os.path.basename(local_path),
            local_path=local_path, external_url=result["url"],
            prompt=f"Relight: {request.prompt}", original_prompt="", file_size_bytes=file_size,
            organization_id=ctx.org_id,
        )
        JobStatusService.complete_job(job_id, media_url=get_local_media_url(media_id), file_size_bytes=file_size)
        return {"id": media_id, "url": get_local_media_url(media_id), "status": "complete", "tool": "relight", "job_id": job_id}
    except Exception as e:
        JobStatusService.fail_job(job_id, str(e)[:200])
        logger.error(f"Relight failed: {e}")
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(e))


@router.post("/edit/style-transfer")
async def style_transfer(
    request: StyleTransferRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context),
    _rate_limit: None = Depends(rate_limit(*RateLimitConfig.IMAGE_GENERATION)),
):
    """Apply the visual style of one image onto another."""
    if not freepik_ai_service.is_available():
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="Freepik API not configured")

    image_url = _resolve_media_url(request.image_url, db)
    ref_url = _resolve_media_url(request.reference_image_url, db)
    job_id = str(uuid.uuid4())
    JobStatusService.create_job(job_id, "image", "Style transfer")

    try:
        result = await freepik_ai_service.style_transfer(image_url, ref_url, job_id)
        media_id = str(uuid.uuid4())
        local_path, file_size = await download_media(result["url"], media_id, "image")
        save_media_metadata(
            db=db, media_id=media_id, media_type="image", filename=os.path.basename(local_path),
            local_path=local_path, external_url=result["url"],
            prompt="Style transfer", original_prompt="", file_size_bytes=file_size,
            organization_id=ctx.org_id,
        )
        JobStatusService.complete_job(job_id, media_url=get_local_media_url(media_id), file_size_bytes=file_size)
        return {"id": media_id, "url": get_local_media_url(media_id), "status": "complete", "tool": "style-transfer", "job_id": job_id}
    except Exception as e:
        JobStatusService.fail_job(job_id, str(e)[:200])
        logger.error(f"Style transfer failed: {e}")
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(e))


# =========================================================================
# Audio generation endpoints
# =========================================================================

@router.post("/audio/music")
async def generate_music(
    request: MusicRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context),
    _rate_limit: None = Depends(rate_limit(*RateLimitConfig.AI_GENERATION)),
):
    """Generate background music from a text description."""
    if not freepik_ai_service.is_available():
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="Freepik API not configured")

    job_id = str(uuid.uuid4())
    JobStatusService.create_job(job_id, "audio", request.prompt[:100])

    try:
        result = await freepik_ai_service.generate_music(request.prompt, request.duration_seconds, job_id)
        media_id = str(uuid.uuid4())
        local_path, file_size = await download_media(result["url"], media_id, "audio")
        save_media_metadata(
            db=db, media_id=media_id, media_type="audio", filename=os.path.basename(local_path),
            local_path=local_path, external_url=result["url"],
            prompt=f"Music: {request.prompt}", original_prompt=request.prompt, file_size_bytes=file_size,
            organization_id=ctx.org_id,
        )
        JobStatusService.complete_job(job_id, media_url=get_local_media_url(media_id), file_size_bytes=file_size)
        return {"id": media_id, "url": get_local_media_url(media_id), "status": "complete", "tool": "music", "duration_seconds": request.duration_seconds, "job_id": job_id}
    except Exception as e:
        JobStatusService.fail_job(job_id, str(e)[:200])
        logger.error(f"Music generation failed: {e}")
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(e))


@router.post("/audio/sound-effect")
async def generate_sound_effect(
    request: SoundEffectRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context),
    _rate_limit: None = Depends(rate_limit(*RateLimitConfig.AI_GENERATION)),
):
    """Generate a sound effect from a text description."""
    if not freepik_ai_service.is_available():
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="Freepik API not configured")

    job_id = str(uuid.uuid4())
    JobStatusService.create_job(job_id, "audio", request.text[:100])

    try:
        result = await freepik_ai_service.generate_sound_effect(request.text, request.duration_seconds, job_id)
        media_id = str(uuid.uuid4())
        local_path, file_size = await download_media(result["url"], media_id, "audio")
        save_media_metadata(
            db=db, media_id=media_id, media_type="audio", filename=os.path.basename(local_path),
            local_path=local_path, external_url=result["url"],
            prompt=f"SFX: {request.text}", original_prompt=request.text, file_size_bytes=file_size,
            organization_id=ctx.org_id,
        )
        JobStatusService.complete_job(job_id, media_url=get_local_media_url(media_id), file_size_bytes=file_size)
        return {"id": media_id, "url": get_local_media_url(media_id), "status": "complete", "tool": "sound-effect", "job_id": job_id}
    except Exception as e:
        JobStatusService.fail_job(job_id, str(e)[:200])
        logger.error(f"Sound effect generation failed: {e}")
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(e))


# =========================================================================
# Helper: resolve /media/file/<id> to HTTP URL for Freepik
# =========================================================================

def _resolve_media_url(url: str, db: Session) -> str:
    """
    If url is a local /media/file/<id> path, resolve to the file's
    external_url (Freepik needs an HTTP URL).
    """
    if not url.startswith("/media/file/"):
        return url

    media_id = url.split("/")[-1]
    from app.models.sqlalchemy_models import GeneratedMedia as GeneratedMediaModel
    media = db.query(GeneratedMediaModel).filter(GeneratedMediaModel.id == media_id).first()

    if not media:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Media {media_id} not found")

    if media.external_url and media.external_url.startswith("http"):
        return media.external_url

    raise HTTPException(
        status_code=status.HTTP_400_BAD_REQUEST,
        detail="This image is stored locally and has no public URL. Please use an image URL that starts with http:// or https://",
    )


# =========================================================================
# GET /top-performers/{account_id} — Best-graded creatives
# =========================================================================

@router.get("/top-performers/{account_id}")
async def get_top_performers(
    account_id: str,
    min_grade: str = "B",
    limit: int = 20,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """
    Return top-graded ad creatives with S3 image URLs and performance metrics.
    Used by the Media Generator's "Generate More Like This" feature.
    """
    grade_order = {"A": 1, "B": 2, "C": 3, "D": 4, "F": 5}
    if min_grade not in grade_order:
        raise HTTPException(status_code=400, detail=f"Invalid min_grade: {min_grade}")

    query = sa_text("""
        SELECT DISTINCT ON (a.image_hash)
            g.ad_id,
            g.account_id,
            g.overall_grade,
            g.overall_score,
            g.visual_score,
            g.performance_score,
            g.current_cpl,
            g.current_ctr,
            g.current_spend,
            g.current_leads,
            g.current_impressions,
            g.headline_score,
            g.body_score,
            a.image_hash,
            a.video_id,
            a.media_type,
            a.name AS ad_name,
            c.headline,
            c.body,
            c.cta_type,
            f.mood,
            f.has_faces,
            f.image_quality,
            f.has_people,
            f.text_amount,
            f.has_logo,
            f.dominant_colors,
            f.main_subject
        FROM ad_grades g
        JOIN meta_ads_ads a ON g.ad_id = a.ad_id AND g.account_id = a.account_id
        LEFT JOIN meta_ads_creatives c ON a.creative_id = c.creative_id AND a.account_id = c.account_id
        LEFT JOIN ml_image_features f ON a.image_hash = f.image_hash AND a.account_id = f.account_id
        WHERE g.account_id = :account_id
          AND g.overall_grade <= :min_grade
          AND a.image_hash IS NOT NULL
          AND g.grade_date = (SELECT MAX(grade_date) FROM ad_grades WHERE account_id = :account_id)
        ORDER BY a.image_hash, g.overall_score DESC
        LIMIT :limit
    """)

    try:
        rows = db.execute(query, {"account_id": account_id, "min_grade": min_grade, "limit": limit}).fetchall()
    except Exception as e:
        logger.error(f"Top performers query failed: {e}")
        raise HTTPException(status_code=500, detail="Failed to load top performers")

    performers = []
    for row in rows:
        image_hash = row[13]
        video_id = row[14]

        image_url = None
        if image_hash:
            image_url = get_image_url_cached(account_id, image_hash)
        elif video_id:
            image_url = get_thumbnail_url_cached(account_id, video_id)

        if not image_url:
            continue

        dominant_colors = row[26]
        if isinstance(dominant_colors, str):
            try:
                dominant_colors = json.loads(dominant_colors)
            except Exception:
                dominant_colors = None

        performers.append({
            "ad_id": row[0],
            "account_id": row[1],
            "grade": row[2],
            "score": round(float(row[3]), 1) if row[3] else None,
            "visual_score": round(float(row[4]), 1) if row[4] else None,
            "performance_score": round(float(row[5]), 1) if row[5] else None,
            "cpl": round(float(row[6]), 2) if row[6] else None,
            "ctr": round(float(row[7]) * 100, 2) if row[7] else None,
            "spend": round(float(row[8]), 2) if row[8] else None,
            "leads": int(row[9]) if row[9] else 0,
            "impressions": int(row[10]) if row[10] else 0,
            "headline_score": round(float(row[11]), 1) if row[11] else None,
            "body_score": round(float(row[12]), 1) if row[12] else None,
            "image_hash": image_hash,
            "image_url": image_url,
            "media_type": row[15] or "image",
            "ad_name": row[16],
            "headline": row[17],
            "body": row[18],
            "cta_type": row[19],
            "visual_features": {
                "mood": row[20],
                "has_faces": row[21],
                "image_quality": row[22],
                "has_people": row[23],
                "text_amount": row[24],
                "has_logo": row[25],
                "dominant_colors": dominant_colors,
                "main_subject": row[27],
            },
        })

    performers.sort(key=lambda p: p["score"] or 0, reverse=True)
    return {"performers": performers, "count": len(performers), "account_id": account_id}


# =========================================================================
# POST /generate-like — Generate inspired by a top-performing ad
# =========================================================================

@router.post("/generate-like")
async def generate_like(
    request: GenerateLikeRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context),
    _rate_limit: None = Depends(rate_limit(*RateLimitConfig.IMAGE_GENERATION)),
):
    """
    Generate a new creative inspired by a top-performing ad.

    Modes:
      - 'inspired': Builds a rich prompt from the winner's visual features + copy.
      - 'style_transfer': Generates a new image then applies the winner's visual style.
    """
    # --- Fetch source ad data ---
    source_query = sa_text("""
        SELECT
            a.image_hash, a.video_id, a.media_type, a.name,
            c.headline, c.body, c.cta_type,
            g.overall_grade, g.overall_score, g.current_cpl, g.current_ctr,
            f.mood, f.has_faces, f.image_quality, f.has_people,
            f.main_subject, f.scene_type, f.dominant_colors, f.text_amount
        FROM meta_ads_ads a
        LEFT JOIN meta_ads_creatives c ON a.creative_id = c.creative_id AND a.account_id = c.account_id
        LEFT JOIN ad_grades g ON a.ad_id = g.ad_id AND a.account_id = g.account_id
            AND g.grade_date = (SELECT MAX(grade_date) FROM ad_grades WHERE account_id = :account_id)
        LEFT JOIN ml_image_features f ON a.image_hash = f.image_hash AND a.account_id = f.account_id
        WHERE a.ad_id = :ad_id AND a.account_id = :account_id
        LIMIT 1
    """)

    row = db.execute(source_query, {"ad_id": request.ad_id, "account_id": request.account_id}).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail=f"Ad {request.ad_id} not found in account {request.account_id}")

    source_image_hash = row[0]
    source_headline = row[4] or ""
    source_grade = row[7] or "?"
    source_mood = row[11] or "warm"
    source_has_faces = row[12]
    source_quality = row[13] or "professional"
    source_has_people = row[14]
    source_subject = row[15] or ""
    source_scene = row[16] or ""

    source_image_url = get_image_url_cached(request.account_id, source_image_hash) if source_image_hash else None

    # --- Build generation prompt ---
    if request.prompt:
        base_prompt = request.prompt
    else:
        parts = [f"A {source_quality} quality {source_subject}" if source_subject else f"A {source_quality} quality marketing image"]
        if source_scene:
            parts.append(f"in a {source_scene} setting")
        if source_mood:
            parts.append(f"with a {source_mood} mood")
        if source_has_faces or source_has_people:
            parts.append("featuring a relatable person")
        if source_headline:
            parts.append(f'for an ad about "{source_headline}"')
        base_prompt = ", ".join(parts) + ". Behavioral health facility marketing creative."

    # Enhance with account-level winning patterns
    enhanced_prompt, recs = visual_patterns_service.enhance_prompt_with_patterns(base_prompt, request.account_id)

    # Further enhance with Claude
    job_id = str(uuid.uuid4())
    JobStatusService.create_job(job_id, request.media_type, f"Generating like {source_grade}-grade ad")

    try:
        enhanced_prompt = await asyncio.to_thread(
            enhance_prompt_with_claude,
            enhanced_prompt,
            request.media_type,
            style_preset=recs.get("style_preset", "cinematic"),
            mood_tone=recs.get("mood_tone", "hopeful"),
        )
    except Exception as e:
        logger.warning(f"Claude prompt enhancement failed, using base: {e}")

    if len(enhanced_prompt) > 1000:
        enhanced_prompt = enhanced_prompt[:1000]

    # --- Generate ---
    try:
        result = await generate_media_with_ai(enhanced_prompt, request.media_type, job_id=job_id, image_size="1024x1024", model=request.model)
    except Exception as e:
        JobStatusService.fail_job(job_id, str(e)[:200])
        raise HTTPException(status_code=500, detail=f"Generation failed: {str(e)}")

    media_url = result.get("url", "")
    media_id = str(uuid.uuid4())

    # --- Style transfer mode ---
    if request.mode == "style_transfer" and source_image_url and media_url:
        if not freepik_ai_service.is_available():
            logger.warning("Freepik unavailable for style transfer, returning base generation")
        elif media_url.startswith("data:"):
            logger.warning("Style transfer requires HTTP URL, skipping (base64 source)")
        else:
            try:
                JobStatusService.update_status(job_id, JobStatus.GENERATING, current_step="Applying winner's visual style...", progress_percent=80)
                gen_path, gen_size = await download_media(media_url, media_id, request.media_type)
                save_media_metadata(
                    db=db, media_id=media_id, media_type=request.media_type,
                    filename=os.path.basename(gen_path), local_path=gen_path,
                    external_url=media_url if media_url.startswith("http") else None,
                    prompt=enhanced_prompt, original_prompt=request.prompt or base_prompt,
                    file_size_bytes=gen_size, source_ad_id=request.ad_id,
                    organization_id=ctx.org_id,
                )
                st_result = await freepik_ai_service.style_transfer(
                    media_url if media_url.startswith("http") else source_image_url,
                    source_image_url, job_id=job_id,
                )
                styled_id = str(uuid.uuid4())
                styled_path, styled_size = await download_media(st_result["url"], styled_id, "image")
                save_media_metadata(
                    db=db, media_id=styled_id, media_type="image",
                    filename=os.path.basename(styled_path), local_path=styled_path,
                    external_url=st_result["url"],
                    prompt=f"Style transfer from {source_grade}-grade ad {request.ad_id}",
                    original_prompt=request.prompt or base_prompt,
                    file_size_bytes=styled_size, source_ad_id=request.ad_id,
                    organization_id=ctx.org_id,
                )
                final_url = get_local_media_url(styled_id)
                JobStatusService.complete_job(job_id, media_url=final_url, file_size_bytes=styled_size)
                return {
                    "id": styled_id, "url": final_url, "prompt": enhanced_prompt,
                    "source_ad_id": request.ad_id, "source_grade": source_grade,
                    "mode": "style_transfer", "status": "complete", "job_id": job_id,
                }
            except Exception as e:
                logger.error(f"Style transfer failed, returning base generation: {e}")

    # --- Standard inspired mode (or style transfer fallback) ---
    if media_url.startswith("data:"):
        try:
            b64_data = media_url.split(",", 1)[1]
            raw_bytes = base64.b64decode(b64_data)
            ensure_storage_directory()
            ext = ".png" if request.media_type == "image" else ".mp4"
            filename = f"{media_id}{ext}"
            local_path = os.path.join(MEDIA_STORAGE_DIR, filename)
            with open(local_path, "wb") as f:
                f.write(raw_bytes)
            file_size = len(raw_bytes)
        except Exception as e:
            logger.error(f"Failed to save base64 media: {e}")
            JobStatusService.fail_job(job_id, str(e)[:200])
            raise HTTPException(status_code=500, detail="Failed to save generated media")
    else:
        local_path, file_size = await download_media(media_url, media_id, request.media_type)
        filename = os.path.basename(local_path)

    save_media_metadata(
        db=db, media_id=media_id, media_type=request.media_type,
        filename=filename, local_path=local_path,
        external_url=media_url if media_url.startswith("http") else None,
        prompt=enhanced_prompt, original_prompt=request.prompt or base_prompt,
        file_size_bytes=file_size, source_ad_id=request.ad_id,
        organization_id=ctx.org_id,
    )

    final_url = get_local_media_url(media_id)
    JobStatusService.complete_job(job_id, media_url=final_url, file_size_bytes=file_size)

    return {
        "id": media_id, "url": final_url, "prompt": enhanced_prompt,
        "source_ad_id": request.ad_id, "source_grade": source_grade,
        "mode": request.mode, "status": "complete", "job_id": job_id,
    }


# =========================================================================
# GET /inspiration-lineage/{media_id}
# =========================================================================

@router.get("/inspiration-lineage/{media_id}")
async def get_inspiration_lineage(
    media_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context),
):
    """Get the source ad metadata for a generated creative."""
    from app.models.sqlalchemy_models import GeneratedMedia as GeneratedMediaModel

    media = db.query(GeneratedMediaModel).filter(
        GeneratedMediaModel.id == media_id,
        GeneratedMediaModel.organization_id == ctx.org_id,
    ).first()
    if not media:
        raise HTTPException(status_code=404, detail="Media not found")
    if not media.source_ad_id:
        return {"has_source": False}

    source = db.execute(
        sa_text("""
            SELECT g.overall_grade, g.overall_score, g.visual_score, g.performance_score,
                   g.current_cpl, g.current_ctr, g.current_leads,
                   f.mood, f.has_faces, f.image_quality, f.main_subject
            FROM ad_grades g
            LEFT JOIN ml_image_features f ON g.image_hash = f.image_hash AND g.account_id = f.account_id
            WHERE g.ad_id = :ad_id
            ORDER BY g.grade_date DESC LIMIT 1
        """),
        {"ad_id": media.source_ad_id},
    ).first()

    if not source:
        return {"has_source": True, "source_ad_id": media.source_ad_id, "source_available": False}

    return {
        "has_source": True,
        "source_ad_id": media.source_ad_id,
        "source_available": True,
        "grade": source.overall_grade,
        "score": source.overall_score,
        "visual_score": source.visual_score,
        "performance_score": source.performance_score,
        "cpl": source.current_cpl,
        "ctr": source.current_ctr,
        "leads": source.current_leads,
        "mood": source.mood,
        "has_faces": source.has_faces,
        "image_quality": source.image_quality,
        "main_subject": source.main_subject,
    }


# =========================================================================
# POST /generate-blend — Blend traits from 2-3 top performers
# =========================================================================

@router.post("/generate-blend")
async def generate_blend(
    request: GenerateBlendRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context),
    _rate_limit: None = Depends(rate_limit(*RateLimitConfig.IMAGE_GENERATION)),
):
    """Blend visual traits from 2-3 top-performing ads into a new creative."""
    job_id = str(uuid.uuid4())
    media_id = str(uuid.uuid4())

    JobStatusService.create_job(job_id, request.media_type, f"Blend {len(request.ad_ids)} ads")

    # Fetch source ads' visual features and copy
    sources = []
    for ad_id in request.ad_ids:
        row = db.execute(sa_text("""
            SELECT a.ad_id, a.image_hash, a.media_type,
                   c.headline, c.body, c.cta_type,
                   g.overall_grade, g.overall_score, g.current_cpl,
                   f.mood, f.has_faces, f.has_people, f.image_quality,
                   f.main_subject, f.scene_type, f.dominant_colors, f.color_temperature
            FROM meta_ads_ads a
            LEFT JOIN meta_ads_creatives c ON a.creative_id = c.creative_id
            LEFT JOIN ad_grades g ON a.ad_id = g.ad_id
                AND g.grade_date = (SELECT MAX(grade_date) FROM ad_grades WHERE ad_id = a.ad_id)
            LEFT JOIN ml_image_features f ON a.image_hash = f.image_hash AND a.account_id = f.account_id
            WHERE a.ad_id = :ad_id AND a.account_id = :account_id
            LIMIT 1
        """), {"ad_id": ad_id, "account_id": request.account_id}).first()
        if row:
            sources.append(row)

    if len(sources) < 2:
        JobStatusService.fail_job(job_id, "Could not find enough source ads")
        raise HTTPException(status_code=404, detail="Could not find enough source ads to blend")

    # --- Blend logic ---
    moods = [s.mood for s in sources if s.mood]
    blended_mood = max(set(moods), key=moods.count) if moods else "hopeful"
    subjects = list({s.main_subject for s in sources if s.main_subject})
    has_faces = any(s.has_faces for s in sources)
    has_people = any(s.has_people for s in sources)

    quality_rank = {"professional": 4, "high": 3, "medium": 2, "low": 1}
    best_quality = max(
        (s.image_quality for s in sources if s.image_quality),
        key=lambda q: quality_rank.get(q, 0), default="professional",
    )
    best_source = max(sources, key=lambda s: s.overall_score or 0)
    blended_headline = best_source.headline
    ctas = [s.cta_type for s in sources if s.cta_type]
    blended_cta = max(set(ctas), key=ctas.count) if ctas else None

    # Build blended prompt
    if request.prompt:
        base_prompt = request.prompt
    else:
        parts = [f"A {best_quality} quality"]
        if subjects:
            parts.append(" and ".join(subjects[:3]))
        parts.append(f"with a {blended_mood} mood")
        if has_faces or has_people:
            parts.append("featuring a relatable person")
        if blended_headline:
            parts.append(f'for an ad about "{blended_headline}"')
        base_prompt = ", ".join(parts) + ". Behavioral health facility marketing creative."

    # Enhance with account-level patterns then Claude
    enhanced_prompt, recs = visual_patterns_service.enhance_prompt_with_patterns(base_prompt, request.account_id)
    enhanced_prompt = await asyncio.to_thread(
        enhance_prompt_with_claude,
        enhanced_prompt, request.media_type,
        style_preset=recs.get("style_preset", "cinematic"), mood_tone=blended_mood,
    )

    if len(enhanced_prompt) > 1000:
        enhanced_prompt = enhanced_prompt[:997] + "..."

    JobStatusService.update_status(
        job_id, JobStatus.GENERATING,
        current_step=f"Generating blended creative from {len(sources)} top ads...", progress_percent=50,
    )

    # Generate
    try:
        result = await generate_media_with_ai(enhanced_prompt, request.media_type, job_id=job_id, model=request.model)
        media_url = result.get("url") or result.get("image_url") or result.get("video_url", "")
    except Exception as e:
        logger.error(f"Blend generation failed: {e}")
        JobStatusService.fail_job(job_id, str(e)[:200])
        raise HTTPException(status_code=500, detail="Generation failed")

    # Save
    raw_bytes = result.get("raw_bytes")
    if raw_bytes:
        ensure_storage_directory()
        ext = ".png" if request.media_type == "image" else ".mp4"
        filename = f"{media_id}{ext}"
        local_path = os.path.join(MEDIA_STORAGE_DIR, filename)
        with open(local_path, "wb") as f:
            f.write(raw_bytes)
        file_size = len(raw_bytes)
    else:
        local_path, file_size = await download_media(media_url, media_id, request.media_type)
        filename = os.path.basename(local_path)

    save_media_metadata(
        db=db, media_id=media_id, media_type=request.media_type,
        filename=filename, local_path=local_path,
        external_url=media_url if media_url.startswith("http") else None,
        prompt=enhanced_prompt, original_prompt=request.prompt or base_prompt,
        file_size_bytes=file_size, source_ad_id=request.ad_ids[0],
        organization_id=ctx.org_id,
    )

    final_url = get_local_media_url(media_id)
    JobStatusService.complete_job(job_id, media_url=final_url, file_size_bytes=file_size)

    return {
        "id": media_id,
        "url": final_url,
        "prompt": enhanced_prompt,
        "source_ad_ids": request.ad_ids,
        "blended_traits": {
            "mood": blended_mood, "subjects": subjects, "has_faces": has_faces,
            "quality": best_quality, "headline": blended_headline, "cta": blended_cta,
        },
        "mode": "blend",
        "status": "complete",
        "job_id": job_id,
    }


# =========================================================================
# POST /montage — Image montage to video
# =========================================================================

@router.post("/montage")
async def create_montage(
    request: MontageRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context),
    _rate_limit: None = Depends(rate_limit(*RateLimitConfig.VIDEO_GENERATION)),
):
    """Create a video montage from uploaded images with optional text slides, logo, and music."""
    from app.services.video_compositor import video_compositor
    import shutil
    import tempfile
    import httpx

    if not video_compositor.is_available():
        raise HTTPException(status_code=503, detail="FFmpeg not available on this server")

    media_id = str(uuid.uuid4())
    job_id = f"montage_{media_id}"
    JobStatusService.create_job(job_id, media_type="video", prompt="Image montage")
    JobStatusService.update_status(job_id, JobStatus.GENERATING, current_step="Decoding images...", progress_percent=5)

    width, height = map(int, request.resolution.split("x"))
    temp_dir = tempfile.mkdtemp(prefix="montage_imgs_")
    temp_files: list[str] = []

    try:
        # 1. Decode user images
        image_paths: list[str] = []
        for i, b64 in enumerate(request.images):
            if "," in b64:
                b64 = b64.split(",", 1)[1]
            raw = base64.b64decode(b64)
            ext = ".jpg" if raw[:3] == b"\xff\xd8\xff" else ".png"
            path = os.path.join(temp_dir, f"img_{i:03d}{ext}")
            with open(path, "wb") as f:
                f.write(raw)
            image_paths.append(path)

        # 2. Text slides
        if request.text_slides:
            JobStatusService.update_status(job_id, JobStatus.GENERATING, current_step="Creating text slides...", progress_percent=15)
            for ts in sorted(request.text_slides, key=lambda t: t.insert_after, reverse=True):
                slide_path = video_compositor.generate_text_slide(
                    text=ts.text, width=width, height=height,
                    bg_colors=tuple(ts.bg_colors[:2]) if len(ts.bg_colors) >= 2 else ("#0f172a", "#1e293b"),
                    text_color=ts.text_color, font_size=ts.font_size, subtitle=ts.subtitle,
                )
                temp_files.append(slide_path)
                idx = min(ts.insert_after + 1, len(image_paths))
                image_paths.insert(idx, slide_path)

        if len(image_paths) < 2:
            raise HTTPException(status_code=400, detail="Need at least 2 slides after text insertion")

        # 3. Create montage video
        JobStatusService.update_status(job_id, JobStatus.GENERATING, current_step="Creating montage video...", progress_percent=25)
        montage_path = await video_compositor.create_montage(
            image_paths=image_paths, duration_per_image=request.duration_per_image,
            transition=request.transition, transition_duration=request.transition_duration,
            width=width, height=height, ken_burns=request.ken_burns,
        )
        if not montage_path:
            JobStatusService.fail_job(job_id, "FFmpeg montage creation failed")
            raise HTTPException(status_code=500, detail="Montage creation failed")
        temp_files.append(montage_path)
        current_video = montage_path

        # 4. Logo overlay
        if request.logo_base64:
            JobStatusService.update_status(job_id, JobStatus.GENERATING, current_step="Adding logo...", progress_percent=60)
            logo_data = request.logo_base64
            if "," in logo_data:
                logo_data = logo_data.split(",", 1)[1]
            logo_bytes = base64.b64decode(logo_data)
            logo_path = os.path.join(temp_dir, "logo.png")
            with open(logo_path, "wb") as f:
                f.write(logo_bytes)
            logo_b64 = base64.b64encode(logo_bytes).decode("utf-8")
            logo_video = await video_compositor.add_logo_only(
                video_path=current_video, logo_base64=logo_b64,
                logo_position=request.logo_position, logo_scale=request.logo_scale, logo_opacity=request.logo_opacity,
            )
            if logo_video:
                temp_files.append(logo_video)
                current_video = logo_video

        # 5. Background music
        if request.music_prompt:
            JobStatusService.update_status(job_id, JobStatus.GENERATING, current_step="Generating background music...", progress_percent=70)
            try:
                video_dur = await video_compositor.get_video_duration(current_video) or 15
                music_result = await freepik_ai_service.generate_music(
                    prompt=request.music_prompt, duration_seconds=min(int(video_dur) + 2, 30),
                )
                if music_result and music_result.get("url"):
                    music_path = os.path.join(temp_dir, "music.mp3")
                    async with httpx.AsyncClient(timeout=60) as client:
                        resp = await client.get(music_result["url"])
                        resp.raise_for_status()
                        with open(music_path, "wb") as f:
                            f.write(resp.content)
                    merged = await video_compositor.merge_audio(current_video, music_path)
                    if merged:
                        temp_files.append(merged)
                        current_video = merged
            except Exception as e:
                logger.warning(f"Music generation failed (non-fatal): {e}")

        # 6. Save final video
        JobStatusService.update_status(job_id, JobStatus.DOWNLOADING, current_step="Saving video...", progress_percent=90)
        ensure_storage_directory()
        dest = os.path.join(MEDIA_STORAGE_DIR, f"{media_id}.mp4")
        shutil.copy2(current_video, dest)
        file_size = os.path.getsize(dest)

        save_media_metadata(
            db=db, media_id=media_id, media_type="video",
            filename=f"{media_id}.mp4", local_path=dest, external_url=None,
            prompt=f"Montage of {len(request.images)} images ({request.transition} transition, {request.duration_per_image}s/slide)",
            original_prompt="Image montage", file_size_bytes=file_size,
            video_length=int(len(image_paths) * request.duration_per_image),
            organization_id=ctx.org_id,
        )

        final_url = get_local_media_url(media_id)
        JobStatusService.complete_job(job_id, media_url=final_url, file_size_bytes=file_size)

        return {
            "id": media_id, "type": "video", "url": final_url, "status": "complete", "job_id": job_id,
            "duration": round(len(image_paths) * request.duration_per_image - (len(image_paths) - 1) * request.transition_duration, 1),
            "created_at": datetime.utcnow().isoformat(),
        }

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Montage endpoint error: {e}")
        JobStatusService.fail_job(job_id, str(e)[:200])
        raise HTTPException(status_code=500, detail=f"Montage creation failed: {str(e)[:200]}")
    finally:
        shutil.rmtree(temp_dir, ignore_errors=True)
        for f in temp_files:
            try:
                if os.path.exists(f):
                    os.remove(f)
            except Exception:
                pass


# =========================================================================
# POST /montage/chat — AI-assisted montage configuration
# =========================================================================

MONTAGE_SYSTEM_PROMPT = """You are a creative video montage assistant. The user has uploaded images and wants you to help configure their video montage.

You can control these settings:
- duration_per_image: 1-10 seconds (default 3)
- transition: fade, fadeblack, fadewhite, dissolve, wipeleft, wiperight, slideright, slideleft, circlecrop, circleopen, radial, smoothleft, smoothright, zoomin
- transition_duration: 0.1-2 seconds (default 0.5)
- resolution: "1080x1920" (portrait), "1920x1080" (landscape), "1080x1080" (square)
- ken_burns: true/false (subtle zoom/pan motion on each image)
- text_slides: Insert text-only slides between images. Each has: text, subtitle (optional), insert_after (0-based image index), bg_colors ([top, bottom] hex), text_color (hex), font_size (24-120)
- logo_position: top-left, top-center, top-right, middle-left, middle-center, middle-right, bottom-left, bottom-center, bottom-right
- music_prompt: Describe the background music style (e.g. "calm piano, hopeful ambient")

ALWAYS respond with valid JSON in this exact format:
{
  "message": "Your friendly response explaining what you'll do",
  "config": {
    "duration_per_image": 3,
    "transition": "fade",
    "transition_duration": 0.5,
    "resolution": "1080x1920",
    "ken_burns": true
  },
  "text_slides": [],
  "add_logo": false,
  "logo_position": "bottom-right",
  "logo_scale": 0.12,
  "music_prompt": null
}

Rules:
- text_slides is an array. Each element: {"text": "...", "subtitle": "...", "insert_after": 0, "bg_colors": ["#0f172a", "#1e293b"], "text_color": "#ffffff", "font_size": 64}
- insert_after is 0-based. 0 means after the first image, etc.
- add_logo is a boolean — set true if the user wants their logo added (the frontend will provide the actual logo image)
- music_prompt is null if no music, or a descriptive string
- Keep messages concise and enthusiastic
- If the user hasn't specified something, use sensible defaults
- If the user says "add text between every slide" or similar, generate appropriate text_slides for each gap
"""


@router.post("/montage/chat")
async def montage_chat(
    request: MontageChatRequest,
    current_user: User = Depends(get_current_user),
    _rate_limit: None = Depends(rate_limit(10, 60)),
):
    """Chat with AI to configure a montage -- returns structured settings."""
    try:
        messages = [{"role": msg.role, "content": msg.content} for msg in request.conversation_history]
        messages.append({"role": "user", "content": request.message})

        system = MONTAGE_SYSTEM_PROMPT
        if request.image_count > 0:
            system += f"\n\nThe user has uploaded {request.image_count} images (indices 0 to {request.image_count - 1})."

        response = anthropic_client.messages.create(
            model="claude-haiku-4-5-20251001",
            max_tokens=1024,
            system=system,
            messages=messages,
        )

        raw = response.content[0].text.strip()

        json_str = raw
        if "```" in json_str:
            json_str = json_str.split("```")[1]
            if json_str.startswith("json"):
                json_str = json_str[4:]
            json_str = json_str.strip()

        parsed = json.loads(json_str)

        return {
            "message": parsed.get("message", ""),
            "config": parsed.get("config", {}),
            "text_slides": parsed.get("text_slides", []),
            "add_logo": parsed.get("add_logo", False),
            "logo_position": parsed.get("logo_position", "bottom-right"),
            "logo_scale": parsed.get("logo_scale", 0.12),
            "music_prompt": parsed.get("music_prompt"),
        }

    except json.JSONDecodeError:
        return {
            "message": raw if 'raw' in locals() else "I had trouble formatting my response. Could you try rephrasing?",
            "config": {},
            "text_slides": [],
            "add_logo": False,
            "logo_position": "bottom-right",
            "logo_scale": 0.12,
            "music_prompt": None,
        }
    except Exception as e:
        logger.error(f"Montage chat error: {e}")
        raise HTTPException(status_code=500, detail=f"Chat failed: {str(e)[:200]}")


# ─── Freepik Stock Image Search ──────────────────────────────────────────────

@router.get("/search/freepik")
async def search_freepik_images(
    q: str,
    page: int = 1,
    per_page: int = 20,
    _user: User = Depends(get_current_user),
):
    """Search Freepik stock image library."""
    from app.integrations.image_api_client import FreepikClient

    if not q.strip():
        raise HTTPException(status_code=400, detail="Search query is required")
    if per_page > 100:
        per_page = 100

    try:
        client = FreepikClient()
        result = await client.search(query=q.strip(), page=page, per_page=per_page)
        return result.to_dict()
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        logger.error(f"Freepik search error: {e}")
        raise HTTPException(status_code=502, detail=f"Freepik search failed: {str(e)[:200]}")


# ─── Canvas Export ────────────────────────────────────────────────────────────

@router.post("/canvas/export")
async def export_canvas(
    request: Request,
    _user: User = Depends(get_current_user),
    ctx: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
):
    """
    Accept a canvas export (PNG data URL from Fabric.js) and save as generated media.
    Body: { "data_url": "data:image/png;base64,...", "prompt": "optional description" }
    """
    body = await request.json()
    data_url: str = body.get("data_url", "")
    prompt: str = body.get("prompt", "Canvas export")
    placement: str = body.get("placement", "feed")
    primary_text: str = body.get("primary_text", "")

    if not data_url.startswith("data:image/"):
        raise HTTPException(status_code=400, detail="Invalid data URL — expected data:image/...")

    try:
        # Decode base64
        header, b64data = data_url.split(",", 1)
        image_bytes = base64.b64decode(b64data)
        ext = "png" if "png" in header else "jpeg"

        # Save to disk
        media_id = str(uuid.uuid4())
        filename = f"{media_id}.{ext}"
        ensure_storage_directory()
        local_path = os.path.join(MEDIA_STORAGE_DIR, filename)
        with open(local_path, "wb") as f:
            f.write(image_bytes)

        # Save metadata
        save_media_metadata(
            db=db,
            media_id=media_id,
            media_type="image",
            filename=filename,
            local_path=local_path,
            external_url="",
            prompt=prompt,
            original_prompt=prompt,
            file_size_bytes=len(image_bytes),
            placement=placement,
            primary_text=primary_text,
            organization_id=str(ctx.org_id),
        )

        return {
            "id": media_id,
            "type": "image",
            "url": f"/media/file/{media_id}",
            "prompt": prompt,
            "status": "complete",
            "placement": placement,
            "primary_text": primary_text,
        }

    except Exception as e:
        logger.error(f"Canvas export failed: {e}")
        raise HTTPException(status_code=500, detail=f"Export failed: {str(e)[:200]}")
