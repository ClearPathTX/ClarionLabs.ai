"""
Media Generator API Routes

FastAPI endpoints for AI-powered media generation using:
- Anthropic Claude for prompt optimization
- OpenAI GPT Image 1.5 for image generation
- Google Veo (via Vertex AI) for video generation

Includes image compositing for text overlays and logos.
"""

from fastapi import APIRouter, HTTPException, status, Depends, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field, field_validator
from typing import List, Optional, Dict, Literal
import re
from loguru import logger
import anthropic
import openai
import os
import uuid
import base64
import asyncio
from datetime import datetime
from app.services.rate_limit_service import rate_limit, RateLimitConfig
from app.services.media_storage import (
    download_media,
    save_media_metadata,
    get_local_media_url,
    delete_media_file,
    ensure_storage_directory,
    MEDIA_STORAGE_DIR,
)
from app.services.job_status_service import JobStatusService, JobStatus
from app.services.visual_patterns_service import visual_patterns_service
from app.services.prompt_recommendation_service import prompt_recommendation_service
from app.services.copy_learning_service import copy_learning_service
from app.services.google_veo_service import google_veo_service
from app.db.session import SessionLocal, get_db
from app.core.security import get_current_user
from app.models.sqlalchemy_models import User
from app.core.tenant import TenantContext, get_tenant_context, org_query, apply_org_filter
from sqlalchemy.orm import Session

router = APIRouter(prefix="/media", tags=["Media Generator"])

# Initialize clients
anthropic_client = anthropic.Anthropic(api_key=os.getenv("ANTHROPIC_API_KEY"))
openai_client = openai.OpenAI(api_key=os.getenv("OPENAI_API_KEY"))


# Style preset descriptions for prompt enhancement
STYLE_PRESET_DESCRIPTIONS = {
    "cinematic": "cinematic film quality, dramatic lighting, shallow depth of field, movie-like composition, anamorphic lens flare",
    "corporate": "clean professional aesthetic, modern minimalist design, corporate branding style, polished and sleek",
    "emotional": "emotionally evocative, heartfelt atmosphere, soft warm lighting, intimate and touching mood",
    "minimal": "minimalist design, simple elegant composition, negative space, clean lines, sophisticated restraint",
    "bold": "vibrant saturated colors, high contrast, dynamic composition, energetic and eye-catching",
    "nature": "organic natural elements, serene outdoor settings, earthy tones, peaceful and grounding atmosphere",
}

# Mood/tone descriptions for prompt enhancement
MOOD_TONE_DESCRIPTIONS = {
    "hopeful": "optimistic and uplifting mood, golden hour lighting, sense of new beginnings and possibility",
    "urgent": "high energy, dynamic movement, sense of importance and immediacy, bold contrasts",
    "calm": "peaceful and serene atmosphere, soft diffused lighting, tranquil and relaxing mood",
    "professional": "polished and trustworthy feel, confident presentation, business-appropriate aesthetics",
    "warm": "cozy inviting atmosphere, warm color temperature, friendly and approachable feeling",
    "inspiring": "motivational and empowering mood, aspirational imagery, sense of achievement and growth",
}


class ColorPalette(BaseModel):
    """Color palette configuration"""
    primary: str = Field(..., description="Primary color hex code")
    secondary: str = Field(..., description="Secondary color hex code")
    accent: str = Field(..., description="Accent color hex code")

    @field_validator('primary', 'secondary', 'accent')
    @classmethod
    def validate_hex_color(cls, v: str) -> str:
        """Validate hex color format (#RRGGBB or #RRGGBBAA)"""
        if not re.match(r'^#[0-9A-Fa-f]{6}([0-9A-Fa-f]{2})?$', v):
            raise ValueError(f"Invalid hex color '{v}'. Use format #RRGGBB or #RRGGBBAA")
        return v.upper()


class TextOverlaySettings(BaseModel):
    """Text overlay configuration"""
    position: Literal["top", "center", "bottom"] = Field("bottom", description="Vertical position of text")
    alignment: Literal["left", "center", "right"] = Field("center", description="Text alignment")
    animation: Literal["none", "fade", "slide", "typewriter"] = Field("fade", description="Text animation style")
    headline_color: Optional[str] = Field(None, description="Headline text color (hex). None = auto-detect based on background")
    cta_text_color: str = Field("#FFFFFF", description="CTA button text color (hex)")
    # Font options - large defaults for mobile-first Meta ads
    headline_font_size: int = Field(100, ge=24, le=150, description="Headline font size in pixels (24-150)")
    cta_font_size: int = Field(60, ge=16, le=100, description="CTA font size in pixels (16-100)")
    font_family: Literal["default", "inter", "roboto", "montserrat", "playfair"] = Field(
        "default", description="Font family for text overlays"
    )
    # Text styling options
    text_shadow: bool = Field(True, description="Enable text shadow effect")
    text_outline: bool = Field(False, description="Enable text outline effect")
    text_outline_color: str = Field("#000000", description="Text outline color (hex)")
    # CTA button styling
    cta_bg_color: str = Field("#06b6d4", description="CTA button background color (hex)")
    cta_padding: int = Field(20, ge=10, le=40, description="CTA button padding in pixels (10-40)")

    @field_validator('headline_color')
    @classmethod
    def validate_headline_color(cls, v: Optional[str]) -> Optional[str]:
        """Validate hex color format for headline"""
        if v and not re.match(r'^#[0-9A-Fa-f]{6}([0-9A-Fa-f]{2})?$', v):
            raise ValueError(f"Invalid hex color '{v}'. Use format #RRGGBB or #RRGGBBAA")
        return v.upper() if v else None

    @field_validator('cta_text_color', 'text_outline_color', 'cta_bg_color')
    @classmethod
    def validate_text_color(cls, v: str) -> str:
        """Validate hex color format for text colors"""
        if not re.match(r'^#[0-9A-Fa-f]{6}([0-9A-Fa-f]{2})?$', v):
            raise ValueError(f"Invalid hex color '{v}'. Use format #RRGGBB or #RRGGBBAA")
        return v.upper()


class LogoSettings(BaseModel):
    """Logo positioning and styling configuration"""
    position: Literal[
        "top-left", "top-center", "top-right",
        "middle-left", "middle-center", "middle-right",
        "bottom-left", "bottom-center", "bottom-right"
    ] = Field("top-right", description="Logo position on 9-point grid")
    max_height: int = Field(120, ge=40, le=200, description="Maximum logo height in pixels (40-200)")
    scale: Optional[float] = Field(0.15, ge=0.05, le=0.5, description="Logo scale relative to video width (0.05-0.5)")
    opacity: Optional[float] = Field(1.0, ge=0.2, le=1.0, description="Logo opacity (0.2-1.0)")


class GenerateMediaRequest(BaseModel):
    """Request model for media generation"""
    media_type: str = Field(..., description="Type of media: 'image' or 'video'")
    prompt: str = Field(..., description="Creative description/prompt")
    account_id: Optional[str] = Field(None, description="Meta account ID for account-specific visual pattern learning")
    video_length: Optional[int] = Field(None, description="Video length in seconds (5, 10, 15, or 20)")
    include_audio: Optional[bool] = Field(False, description="Whether to include AI-generated audio (may include speech)")
    overlay_text: Optional[str] = Field(None, description="Text overlay/headline")
    cta_text: Optional[str] = Field(None, description="Call to action text")
    has_logo: Optional[bool] = Field(False, description="Whether a logo should be included")
    logo_base64: Optional[str] = Field(None, description="Base64-encoded logo image")
    # New enhanced parameters
    style_preset: Optional[Literal["cinematic", "corporate", "emotional", "minimal", "bold", "nature"]] = Field(
        "cinematic", description="Visual style preset"
    )
    mood_tone: Optional[Literal["hopeful", "urgent", "calm", "professional", "warm", "inspiring"]] = Field(
        "hopeful", description="Mood/tone of the creative"
    )
    color_palette: Optional[ColorPalette] = Field(None, description="Color palette to use")
    text_overlay_settings: Optional[TextOverlaySettings] = Field(None, description="Text overlay configuration")
    logo_settings: Optional[LogoSettings] = Field(None, description="Logo positioning configuration")
    apply_overlays: Optional[bool] = Field(True, description="Whether to apply text/logo overlays to generated image")
    # Image size/aspect ratio (GPT Image 1.5 supported sizes)
    image_size: Optional[Literal[
        "1024x1024",    # Square (1:1) - Instagram posts
        "1536x1024",    # Landscape (3:2) - Facebook/website banners
        "1024x1536",    # Portrait (2:3) - Pinterest/Stories
        "auto"          # Auto - let AI decide best aspect ratio
    ]] = Field("1024x1024", description="Image dimensions/aspect ratio")

    @field_validator('media_type')
    @classmethod
    def validate_media_type(cls, v: str) -> str:
        """Validate media type is 'image' or 'video'"""
        if v.lower() not in ['image', 'video']:
            raise ValueError("media_type must be 'image' or 'video'")
        return v.lower()

    @field_validator('prompt')
    @classmethod
    def validate_prompt(cls, v: str) -> str:
        """Validate prompt length (50 chars min, 5000 chars max)"""
        if not v or len(v.strip()) < 10:
            raise ValueError("prompt must be at least 10 characters")
        if len(v) > 5000:
            raise ValueError("prompt must be less than 5000 characters")
        return v

    @field_validator('overlay_text')
    @classmethod
    def validate_overlay_text(cls, v: Optional[str]) -> Optional[str]:
        """Validate overlay text length"""
        if v and len(v) > 500:
            raise ValueError("overlay_text must be less than 500 characters")
        return v

    @field_validator('cta_text')
    @classmethod
    def validate_cta_text(cls, v: Optional[str]) -> Optional[str]:
        """Validate CTA text length"""
        if v and len(v) > 100:
            raise ValueError("cta_text must be less than 100 characters")
        return v

    @field_validator('logo_base64')
    @classmethod
    def validate_logo_base64(cls, v: Optional[str]) -> Optional[str]:
        """Validate base64 logo size (max 2MB)"""
        if v:
            # Rough estimate: base64 increases size by 33%
            max_base64_size = 2 * 1024 * 1024  # 2MB
            if len(v) > max_base64_size:
                raise ValueError("logo_base64 must be less than 2MB")
        return v

    @field_validator('video_length')
    @classmethod
    def validate_video_length(cls, v: Optional[int]) -> Optional[int]:
        """Validate video length is one of 5, 10, 15, 20"""
        if v is not None and v not in [5, 10, 15, 20]:
            raise ValueError("video_length must be one of: 5, 10, 15, 20")
        return v


class GeneratedMedia(BaseModel):
    """Response model for generated media"""
    id: str
    type: str
    url: str
    prompt: str
    status: str
    error: Optional[str] = None
    created_at: str
    job_id: Optional[str] = None  # Job tracking ID for real-time status updates


class ChatMessage(BaseModel):
    """Chat message model"""
    role: str
    content: str


class MediaChatRequest(BaseModel):
    """Request model for chat-based generation"""
    message: str
    conversation_history: List[ChatMessage]
    account_id: Optional[str] = Field(None, description="Meta account ID for account-specific visual patterns")
    logo_base64: Optional[str] = Field(None, description="Base64-encoded logo image to add to generated ads")


class MediaChatResponse(BaseModel):
    """Response model for chat"""
    message: str
    generated_media: Optional[GeneratedMedia] = None
    suggested_settings: Optional[Dict] = None


# System prompt for the creative assistant
CREATIVE_ASSISTANT_PROMPT_BASE = """You are an expert creative strategist specializing in **Meta (Facebook/Instagram) advertising**.

You create ad creatives optimized for Meta's ad platform, using AI-learned visual patterns from analyzing top-performing Meta ads.

{learned_patterns}

{recommended_prompts}

**META ADS IMAGE SIZES BY PLACEMENT:**
- **Feed (Facebook/Instagram)**: 1:1 square (1024x1024) - most versatile, works everywhere
- **Stories/Reels**: 9:16 vertical (1024x1792) - full screen mobile experience
- **Right Column/Marketplace**: 1.91:1 horizontal (1792x1024) - landscape format
- **Carousel**: 1:1 square (1024x1024) - consistent across cards

When generating, choose the best size based on context:
- Default to 1:1 (1024x1024) for general "make me an ad" requests
- Use 9:16 (1024x1792) if user mentions "story", "reel", or "vertical"
- Use 1.91:1 (1792x1024) if user mentions "landscape", "banner", or "horizontal"

**META ADS CREATIVE BEST PRACTICES:**
- **Text Overlay**: Keep headlines SHORT (3-7 words max) - Meta penalizes images with too much text
- **Visual Focus**: One clear focal point - avoid cluttered compositions
- **Mobile-First**: 90%+ of Meta users are on mobile - make text large and readable
- **Emotional Hook**: First 1-2 seconds must capture attention - use faces, bright colors, movement
- **CTA Placement**: CTA button is added by Meta's system, but we add a visual CTA for emphasis
- **Safe Zones**: Keep important content away from edges (overlays and UI elements can cover them)
- **No Borders**: Meta recommends images without borders for better blending in feed

**Your Role:**
1. When asked to create an ad, IMMEDIATELY generate it using learned patterns
2. If asked for recommendations, share data-driven prompts from analytics
3. Keep conversations brief - don't ask unnecessary questions
4. Only ask for a logo if one hasn't been provided

IMPORTANT: Be proactive. When someone says "make me an ad" or "create an ad for X", generate it immediately.
Don't ask about target audience or style - use the learned patterns as defaults.

If the user says "recommend", "suggest", "best performers", or asks for ideas:
- IMMEDIATELY share the specific recommendations from the LEARNED PATTERNS sections above
- List the actual data: top keywords, optimal headline length, top performing CTAs, example headlines
- Show 2-3 recommended prompts from the DATA-DRIVEN RECOMMENDED PROMPTS section
- Include specific metrics like CPL when available
- DO NOT say you don't have access to their data - the learned patterns above ARE their data

**COPY WRITING GUIDELINES:**
- Generate headlines and body text that MATCH the visual style
- Use learned copy patterns (keywords, length, structure) from analytics
- Headlines should create curiosity or emotional connection
- Body text (primary_text field) should expand on the headline promise
- Always include a body/primary_text suggestion in your response

Output format when generating:
```json
{{
  "generate": true,
  "media_type": "image",
  "image_size": "1024x1024",
  "placement": "feed",
  "sora_prompt": "detailed prompt for Meta ad creative - include a person, clear focal point, bright engaging colors, space at bottom for headline overlay",
  "overlay_text": "Short Headline Here",
  "cta_text": "Call Now",
  "primary_text": "Body text that appears above the ad image in the feed. Expand on the headline promise, use emotional hooks, and end with a call to action.",
  "style_preset": "corporate",
  "mood_tone": "hopeful"
}}
```

**image_size options:**
- "1024x1024" - Feed/Carousel (1:1 square) - DEFAULT
- "1024x1792" - Stories/Reels (9:16 vertical)
- "1792x1024" - Landscape/Banner (1.91:1 horizontal)

Keep your response brief - just a short confirmation and the JSON block."""


def build_creative_assistant_prompt(account_id: str = None) -> str:
    """Build the creative assistant prompt with learned visual patterns and recommended prompts."""
    # Get visual patterns
    try:
        patterns = visual_patterns_service.get_winning_patterns(account_id, min_grade="B")

        if patterns.get("status") == "success":
            pattern_dist = patterns.get("pattern_distribution", {})
            recs = patterns.get("recommendations", {})

            learned_patterns = f"""
**LEARNED VISUAL PATTERNS (from analyzing your top-performing ads):**
- {pattern_dist.get('faces_present', 60)}% of top ads include human faces - ALWAYS include a friendly face
- Top performing mood: {pattern_dist.get('top_mood', 'hopeful')} - Use this mood tone
- Top quality style: {pattern_dist.get('top_quality', 'professional')} - Use professional, polished aesthetic
- {pattern_dist.get('logo_present', 85)}% have logos - Recommend including logo
- Recommended style preset: {recs.get('style_preset', 'corporate')}
- Recommended mood tone: {recs.get('mood_tone', 'hopeful')}

When generating prompts, ALWAYS incorporate these winning elements:
- Feature a friendly, relatable person with a warm expression
- Use a {recs.get('mood_tone', 'hopeful')}, {recs.get('style_preset', 'professional')} aesthetic
- Professional lighting and composition
- Leave space for text overlay at bottom
"""
        else:
            learned_patterns = """
**DEFAULT VISUAL PATTERNS:**
- Include human faces (builds trust)
- Use hopeful, warm mood
- Professional quality aesthetic
- Leave space for text overlays
"""
    except Exception as e:
        logger.warning(f"Failed to get visual patterns for chat: {e}")
        learned_patterns = "**Visual pattern data unavailable - using defaults.**"

    # Get recommended prompts from analytics
    try:
        prompt_recs = prompt_recommendation_service.get_recommended_prompts(
            account_id=account_id,
            days=30,
            count=5
        )

        if prompt_recs.get("status") == "success":
            prompts_list = prompt_recs.get("recommended_prompts", [])
            analytics_summary = prompt_recs.get("analytics_summary", {})

            recommended_prompts = """
**DATA-DRIVEN RECOMMENDED PROMPTS (based on analytics):**
"""
            for i, p in enumerate(prompts_list[:5], 1):
                recommended_prompts += f"""
{i}. **{p.get('type', 'Ad').replace('_', ' ').title()}**
   Prompt: "{p.get('prompt', '')[:150]}..."
   Headline: "{p.get('suggested_headline', 'Your Journey Starts Today')}"
   CTA: "{p.get('suggested_cta', 'Call Now')}"
"""

            # Add analytics context
            best_ctas = analytics_summary.get("best_ctas", [])
            if best_ctas:
                top_cta = best_ctas[0] if best_ctas else {}
                recommended_prompts += f"""
**Top Performing CTA:** {top_cta.get('cta_type', 'CALL_NOW')} (CPL: ${top_cta.get('cpl', 'N/A')})
"""
        else:
            recommended_prompts = ""
    except Exception as e:
        logger.warning(f"Failed to get recommended prompts for chat: {e}")
        recommended_prompts = ""

    # Get copy learning patterns for headlines and body text
    copy_patterns_text = ""
    try:
        copy_patterns = copy_learning_service.analyze_copy_performance(
            account_id=account_id,
            days=30
        )

        if copy_patterns.get("status") == "success":
            h_chars = copy_patterns.get("optimal_characteristics", {}).get("headline", {})
            b_chars = copy_patterns.get("optimal_characteristics", {}).get("body", {})
            top_copy = copy_patterns.get("top_performing_copy", [])[:3]
            h_patterns = copy_patterns.get("headline_patterns", {})

            copy_patterns_text = f"""
**LEARNED COPY PATTERNS (from analyzing your top-performing ad text):**

**Headlines:**
- Optimal length: {h_chars.get('recommended_length', {}).get('chars', 50)} characters
- Top keywords: {', '.join(h_patterns.get('top_keywords', ['recovery', 'help', 'call'])[:5])}
- Winning patterns: {', '.join(h_patterns.get('dominant_patterns', ['action', 'hope']))}
"""
            if top_copy:
                copy_patterns_text += "\n**Examples from your best performers:**\n"
                for ex in top_copy[:3]:
                    cpl_str = f"${ex.get('cpl')}" if ex.get('cpl') else "N/A"
                    copy_patterns_text += f'- "{ex.get("headline", "")}" (CPL: {cpl_str})\n'

            copy_patterns_text += f"""
**Body Text:**
- Optimal length: {b_chars.get('recommended_length', {}).get('chars', 100)} characters
- Lead with benefits, use emotional hooks
- End with clear call to action

When generating copy, use these learned patterns to create headlines and body text that match the visual style.
"""
    except Exception as e:
        logger.warning(f"Failed to get copy patterns for chat: {e}")
        copy_patterns_text = ""

    return CREATIVE_ASSISTANT_PROMPT_BASE.format(
        learned_patterns=learned_patterns,
        recommended_prompts=recommended_prompts + copy_patterns_text
    )


def build_enhanced_prompt(
    user_prompt: str,
    media_type: str,
    style_preset: Optional[str] = None,
    mood_tone: Optional[str] = None,
    color_palette: Optional[ColorPalette] = None,
    overlay_text: Optional[str] = None,
    text_overlay_settings: Optional[TextOverlaySettings] = None
) -> str:
    """
    Build an enhanced prompt incorporating all the creative settings.
    """
    # Start with style and mood
    style_desc = STYLE_PRESET_DESCRIPTIONS.get(style_preset, "") if style_preset else ""
    mood_desc = MOOD_TONE_DESCRIPTIONS.get(mood_tone, "") if mood_tone else ""

    # Color palette instructions
    color_instructions = ""
    if color_palette:
        color_instructions = f"Color scheme using {color_palette.primary} as primary, {color_palette.secondary} as secondary, and {color_palette.accent} as accent colors."

    # Text overlay instructions
    text_instructions = ""
    if overlay_text and text_overlay_settings:
        text_instructions = f"""
Text overlay specifications:
- Text: "{overlay_text}"
- Position: {text_overlay_settings.position} of frame
- Alignment: {text_overlay_settings.alignment}
- Animation: {text_overlay_settings.animation} effect
"""

    # Combine all elements
    enhanced_prompt = f"""Create a {media_type} with the following specifications:

VISUAL STYLE: {style_desc}

MOOD/TONE: {mood_desc}

{color_instructions}

CORE CONCEPT: {user_prompt}

{text_instructions}

Requirements:
- Professional ad-quality output
- Suitable for healthcare/treatment advertising
- Emotionally resonant and tasteful
- High production value aesthetic
"""

    return enhanced_prompt.strip()


def enhance_prompt_with_claude(
    user_prompt: str,
    media_type: str,
    style_preset: Optional[str] = None,
    mood_tone: Optional[str] = None,
    color_palette: Optional[ColorPalette] = None,
    overlay_text: Optional[str] = None,
    text_overlay_settings: Optional[TextOverlaySettings] = None
) -> str:
    """
    Use Claude to enhance and optimize the user's prompt for Sora generation.
    """
    # Build the base enhanced prompt
    base_prompt = build_enhanced_prompt(
        user_prompt, media_type, style_preset, mood_tone,
        color_palette, overlay_text, text_overlay_settings
    )

    enhancement_prompt = f"""You are an expert at crafting prompts for AI video/image generation.

The user wants to create a {media_type} ad with these specifications:

{base_prompt}

Create an optimized, detailed prompt for Sora/DALL-E that will produce a high-quality, ad-ready {media_type}.
Include:
- Specific visual details (lighting, colors, composition)
- Camera movements and angles (for video)
- Mood and atmosphere matching the specified tone
- Professional ad-quality aesthetics
- The specified color palette integration

Return ONLY the optimized prompt, nothing else."""

    try:
        response = anthropic_client.messages.create(
            model=os.getenv("ANTHROPIC_MODEL", "claude-sonnet-4-5-20250929"),
            max_tokens=1024,
            messages=[{"role": "user", "content": enhancement_prompt}]
        )
        return response.content[0].text.strip()
    except Exception as e:
        logger.error(f"Claude prompt enhancement failed: {e}")
        return base_prompt  # Fall back to base enhanced prompt


async def generate_with_runway_ml(
    prompt: str,
    video_length: Optional[int] = None,
    job_id: Optional[str] = None,
    max_retries: int = 2
) -> Dict:
    """
    Generate video with Runway ML API with retry logic.

    Args:
        prompt: Video generation prompt
        video_length: Duration in seconds
        job_id: Optional job ID for status tracking
        max_retries: Maximum number of retry attempts (default 2)
    """
    import httpx

    logger.info("Calling Runway ML API for video generation...")

    runway_key = os.getenv("RUNWAY_API_KEY")
    if not runway_key:
        raise Exception("RUNWAY_API_KEY not configured")

    # Update status: Starting generation
    if job_id:
        JobStatusService.update_status(
            job_id,
            JobStatus.GENERATING,
            current_step="Generating video with Runway ML...",
            progress_percent=10,
        )

    headers = {
        "Authorization": f"Bearer {runway_key}",
        "Content-Type": "application/json",
        "X-Runway-Version": "2024-11-06"
    }

    # Runway ML duration in seconds (4, 6, or 8 seconds)
    duration_seconds = video_length or 5
    # Clamp to valid Runway durations (4, 6, or 8 seconds)
    if duration_seconds <= 4:
        duration_seconds = 4
    elif duration_seconds <= 6:
        duration_seconds = 6
    else:
        duration_seconds = 8

    # Runway ML has a 1000 character limit on promptText
    prompt_text = prompt[:1000] if len(prompt) > 1000 else prompt

    payload = {
        "model": "veo3.1",
        "promptText": prompt_text,
        "ratio": "1280:720",
        "duration": duration_seconds
    }

    last_error = None
    for attempt in range(max_retries + 1):
        try:
            if attempt > 0:
                logger.info(f"Retry attempt {attempt}/{max_retries} for Runway ML...")
                if job_id:
                    JobStatusService.update_status(
                        job_id,
                        JobStatus.GENERATING,
                        current_step=f"Retrying video generation (attempt {attempt + 1})...",
                        progress_percent=5,
                    )
                await asyncio.sleep(2 * attempt)  # Exponential backoff

            async with httpx.AsyncClient(timeout=600.0) as client:
                # Step 1: Create task
                logger.info("Creating Runway ML video task...")
                api_url = "https://api.dev.runwayml.com/v1/text_to_video"
                logger.info(f"Calling Runway API at: {api_url}")
                logger.info(f"Request payload: {payload}")

                create_response = await client.post(
                    api_url,
                    headers=headers,
                    json=payload
                )

                logger.info(f"Runway response status: {create_response.status_code}")
                logger.info(f"Runway response text: {create_response.text[:500] if create_response.text else 'empty'}")

                if create_response.status_code not in [200, 201]:
                    try:
                        error_data = create_response.json()
                    except:
                        error_data = create_response.text
                    logger.error(f"Runway creation failed: {create_response.status_code} - {error_data}")

                    # Check if retryable error (rate limit, server error)
                    if create_response.status_code in [429, 500, 502, 503, 504] and attempt < max_retries:
                        last_error = f"Runway API error (status {create_response.status_code}): {error_data}"
                        continue  # Retry
                    raise Exception(f"Runway API error: {error_data}")

                try:
                    task_data = create_response.json()
                except Exception as parse_err:
                    logger.error(f"Failed to parse Runway response: {parse_err}")
                    logger.error(f"Response text: {create_response.text}")
                    logger.error(f"Response headers: {create_response.headers}")
                    raise Exception(f"Failed to parse Runway response: {parse_err}")
                task_id = task_data.get("id") or task_data.get("task_id")

                if not task_id:
                    logger.error(f"No task ID in Runway response: {task_data}")
                    raise Exception("No task ID returned from Runway")

                logger.info(f"Runway task created: {task_id}")

                # Step 2: Poll for completion (with timeout)
                max_polls = 120  # 10 minutes with 5 second intervals
                poll_count = 0

                while poll_count < max_polls:
                    await asyncio.sleep(5)

                    status_response = await client.get(
                        f"https://api.dev.runwayml.com/v1/tasks/{task_id}",
                        headers=headers
                    )

                    if status_response.status_code == 200:
                        try:
                            status_data = status_response.json()
                        except Exception as json_err:
                            logger.error(f"Failed to parse status response as JSON: {json_err}, raw text: {status_response.text[:500]}")
                            raise Exception(f"Failed to parse Runway status response: {json_err}")

                        # Safely extract status field
                        if not isinstance(status_data, dict):
                            logger.error(f"Runway status response is not a dict: {type(status_data)}, value: {status_data}")
                            raise Exception(f"Runway API returned non-dict status response: {status_data}")

                        status = status_data.get("status", "").lower()

                        logger.info(f"Runway task status: {status}")

                        # Update job status with progress
                        if job_id:
                            elapsed = poll_count * 5
                            progress = min(90, 10 + (elapsed / 600 * 80))  # Progress from 10% to 90%
                            JobStatusService.update_status(
                                job_id,
                                JobStatus.GENERATING,
                                current_step=f"Generating video... ({elapsed}s elapsed)",
                                progress_percent=int(progress),
                            )

                        if status == "succeeded":
                            logger.info(f"Runway task succeeded! Response: {status_data}")

                            # Extract video URL from output field (Runway returns array of outputs)
                            video_url = None
                            output = status_data.get("output")

                            # Handle different output formats
                            if isinstance(output, list) and len(output) > 0:
                                # Array of output objects - extract URL from first one
                                first_output = output[0]
                                if isinstance(first_output, dict):
                                    video_url = first_output.get("url")
                                elif isinstance(first_output, str):
                                    video_url = first_output
                            elif isinstance(output, dict):
                                # Single output object
                                video_url = output.get("url")
                            elif isinstance(output, str):
                                # Direct URL string
                                video_url = output

                            # Fallback: check direct URL field at root level
                            if not video_url:
                                video_url = status_data.get("url")

                            if video_url:
                                logger.info(f"Runway video ready: {video_url[:80]}...")
                                # Update status: Generation complete, now downloading
                                if job_id:
                                    JobStatusService.update_status(
                                        job_id,
                                        JobStatus.DOWNLOADING,
                                        current_step="Downloading video file...",
                                        progress_percent=90,
                                    )
                                return {
                                    "url": video_url,
                                    "status": "complete",
                                    "message": "Video generated with Runway ML"
                                }
                            else:
                                logger.error(f"No video URL found in Runway response: {status_data}")
                                raise Exception(f"Runway succeeded but no video URL found in response")

                        elif status == "failed":
                            error = status_data.get("error", "Unknown error")
                            logger.error(f"Runway task failed: {error}")
                            raise Exception(f"Runway generation failed: {error}")

                    poll_count += 1

                logger.error("Runway generation timed out after 10 minutes")
                raise Exception("Runway video generation timed out")

        except httpx.TimeoutException as e:
            last_error = f"Request timeout: {str(e)}"
            logger.warning(f"Runway ML timeout on attempt {attempt + 1}: {last_error}")
            if attempt < max_retries:
                continue
            raise Exception(f"Runway ML request timed out after {max_retries + 1} attempts")

        except httpx.ConnectError as e:
            last_error = f"Connection error: {str(e)}"
            logger.warning(f"Runway ML connection error on attempt {attempt + 1}: {last_error}")
            if attempt < max_retries:
                continue
            raise Exception(f"Could not connect to Runway ML API after {max_retries + 1} attempts")

        except Exception as e:
            last_error = str(e)
            logger.error(f"Runway ML generation failed: {last_error}")
            raise

    # If we exhausted all retries without success
    raise Exception(f"Runway ML generation failed after {max_retries + 1} attempts: {last_error}")


async def generate_media_with_ai(prompt: str, media_type: str, video_length: Optional[int] = None, job_id: Optional[str] = None, image_size: str = "1024x1024", include_audio: bool = False) -> Dict:
    """
    Generate media using available APIs.

    Supports:
    - GPT Image 1.5 for images
    - Google Veo 3 for videos (via Vertex AI)

    Args:
        prompt: Generation prompt
        media_type: 'image' or 'video'
        video_length: Duration for videos (5-8 seconds for Veo)
        job_id: Optional job ID for status tracking
        image_size: Image dimensions (1024x1024, 1536x1024, 1024x1536, 1792x1024, 1024x1792)
    """
    try:
        if media_type == "image":
            # Update status for images
            if job_id:
                JobStatusService.update_status(
                    job_id,
                    JobStatus.GENERATING,
                    current_step="Generating image with GPT Image 1.5...",
                    progress_percent=15,
                )

            # Use GPT Image 1.5 for images (latest model - 4x faster, 20% cheaper)
            logger.info(f"Generating image with size: {image_size}")
            response = openai_client.images.generate(
                model="gpt-image-1.5",
                prompt=prompt,
                size=image_size,
                quality="high",
                n=1
            )

            if job_id:
                JobStatusService.update_status(
                    job_id,
                    JobStatus.DOWNLOADING,
                    current_step="Processing image...",
                    progress_percent=90,
                )

            # GPT Image 1.5 returns base64 data, not URLs
            image_data = response.data[0]
            if image_data.b64_json:
                # Return as data URL for direct use in browser
                image_url = f"data:image/png;base64,{image_data.b64_json}"
                logger.info(f"GPT Image 1.5 returned base64 image (length: {len(image_data.b64_json)})")
            elif image_data.url:
                image_url = image_data.url
                logger.info(f"GPT Image 1.5 returned URL: {image_url[:60]}...")
            else:
                raise Exception("No image data returned from GPT Image 1.5")

            return {
                "url": image_url,
                "revised_prompt": image_data.revised_prompt
            }
        else:
            # For video, use Google Veo
            logger.info(f"Video generation requested: {prompt[:100]}...")

            # Check if Veo is available
            if not google_veo_service.is_available():
                raise Exception("Google Veo service not configured. Please check GOOGLE_VEO_CREDENTIALS environment variable.")

            # Map video length to Veo duration (5-8 seconds)
            duration = video_length or 5
            if duration <= 5:
                duration = 5
            elif duration <= 8:
                duration = 8
            else:
                duration = 8  # Cap at 8 seconds

            result = await google_veo_service.generate_video(
                prompt=prompt,
                duration_seconds=duration,
                aspect_ratio="16:9",  # Default landscape for ads
                job_id=job_id,
                include_audio=include_audio,  # AI-generated audio (may include speech)
            )
            logger.info(f"Google Veo video generated: {result.get('url', '')[:60]}...")
            return result

    except openai.BadRequestError as e:
        logger.error(f"OpenAI API bad request: {e}")
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid request: {str(e)}"
        )
    except openai.RateLimitError as e:
        logger.error(f"OpenAI API rate limit: {e}")
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Rate limit exceeded. Please try again later."
        )
    except openai.APIStatusError as e:
        logger.error(f"OpenAI API status error: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Generation failed: {str(e)}"
        )
    except Exception as e:
        logger.error(f"Media generation failed: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Generation failed: {str(e)}"
        )


@router.post("/generate", response_model=GeneratedMedia)
async def generate_media(
    request: GenerateMediaRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    _rate_limit: None = Depends(rate_limit(*RateLimitConfig.IMAGE_GENERATION))
):
    """
    Generate an image or video using AI.

    Uses Claude to optimize the prompt with style/mood/color settings,
    then Sora/DALL-E to generate the media.
    If overlays are requested, applies text and logo using image compositing.

    Returns immediately with job_id. Monitor status via WebSocket at /jobs/ws/{job_id}
    or REST endpoint at /jobs/status/{job_id}.
    """
    # Create job for real-time tracking
    job_id = str(uuid.uuid4())
    JobStatusService.create_job(job_id, request.media_type, request.prompt)

    # Debug logging for logo
    logo_len = len(request.logo_base64) if request.logo_base64 else 0
    logger.info(f"")
    logger.info(f"{'='*60}")
    logger.info(f"=== MEDIA GENERATION REQUEST ===")
    logger.info(f"{'='*60}")
    logger.info(f"job_id={job_id}, type={request.media_type}")
    logger.info(f"")
    logger.info(f">>> LOGO CHECK <<<")
    logger.info(f"    has_logo flag: {request.has_logo}")
    logger.info(f"    logo_base64 is truthy: {bool(request.logo_base64)}")
    logger.info(f"    logo_base64 length: {logo_len} chars")
    if logo_len > 0:
        logger.info(f"    logo_base64 prefix: {request.logo_base64[:50]}...")
    logger.info(f"")
    logger.info(f">>> OVERLAY CHECK <<<")
    logger.info(f"    overlay_text: '{request.overlay_text}'")
    logger.info(f"    cta_text: '{request.cta_text}'")
    logger.info(f"    apply_overlays: {request.apply_overlays}")
    if request.text_overlay_settings:
        ts = request.text_overlay_settings
        logger.info(f"TEXT OVERLAY SETTINGS RECEIVED:")
        logger.info(f"  position={ts.position}, alignment={ts.alignment}")
        logger.info(f"  headline_font_size={ts.headline_font_size}, cta_font_size={ts.cta_font_size}")
        logger.info(f"  font_family={ts.font_family}")
        logger.info(f"  text_shadow={ts.text_shadow}, text_outline={ts.text_outline}")
        logger.info(f"  cta_bg_color={ts.cta_bg_color}, cta_padding={ts.cta_padding}")
    else:
        logger.info("TEXT OVERLAY SETTINGS: None received")
    if request.logo_settings:
        logger.info(f"LOGO SETTINGS: position={request.logo_settings.position}, max_height={request.logo_settings.max_height}")
    else:
        logger.info("LOGO SETTINGS: None received")

    # Validate media type
    if request.media_type not in ["image", "video"]:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="media_type must be 'image' or 'video'"
        )

    # Validate video length
    if request.media_type == "video" and request.video_length:
        if request.video_length not in [5, 10, 15, 20]:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="video_length must be 5, 10, 15, or 20 seconds"
            )

    # Update status: Optimizing prompt
    JobStatusService.update_status(
        job_id,
        JobStatus.OPTIMIZING_PROMPT,
        current_step="Optimizing prompt with AI...",
        progress_percent=5,
    )

    # Step 1: Enhance prompt with learned visual patterns from top-performing ads
    # This injects winning patterns (faces, mood, quality) discovered through ML analysis
    try:
        pattern_enhanced_prompt, patterns_used = visual_patterns_service.enhance_prompt_with_patterns(
            request.prompt,
            account_id=request.account_id
        )
        logger.info(f"Visual patterns applied: {list(patterns_used.keys())}")
        if request.account_id:
            logger.info(f"Using account-specific patterns for account: {request.account_id}")
    except Exception as e:
        logger.warning(f"Visual patterns enhancement failed, using original prompt: {e}")
        pattern_enhanced_prompt = request.prompt

    # Step 2: Enhance prompt with Claude using all creative settings
    # Don't include overlay text in the DALL-E prompt since we'll add it as an actual overlay
    enhanced_prompt = enhance_prompt_with_claude(
        pattern_enhanced_prompt,  # Use pattern-enhanced prompt as input
        request.media_type,
        request.style_preset,
        request.mood_tone,
        request.color_palette,
        None,  # Don't pass overlay_text to DALL-E prompt
        None   # Don't pass text_overlay_settings to DALL-E prompt
    )
    logger.info(f"Enhanced prompt length: {len(enhanced_prompt)} chars")
    logger.info(f"Enhanced prompt: {enhanced_prompt[:100]}...")

    # Truncate prompt for Runway ML (1000 char limit for video prompts)
    if request.media_type == "video" and len(enhanced_prompt) > 1000:
        logger.info(f"Truncating prompt from {len(enhanced_prompt)} to 1000 chars for Runway ML")
        enhanced_prompt = enhanced_prompt[:1000]

    # Generate with GPT Image 1.5 / Google Veo 3 (pass job_id for status tracking)
    try:
        result = await generate_media_with_ai(
            enhanced_prompt,
            request.media_type,
            request.video_length,
            job_id=job_id,
            image_size=request.image_size or "1024x1024",
            include_audio=request.include_audio or False
        )
    except openai.BadRequestError as e:
        error_msg = f"Invalid request: {str(e)}"
        logger.error(f"Media generation failed (bad request): {error_msg}")
        JobStatusService.fail_job(job_id, error_msg[:200])
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=error_msg)
    except openai.RateLimitError as e:
        error_msg = "Rate limit exceeded. Please wait a moment and try again."
        logger.error(f"Media generation failed (rate limit): {e}")
        JobStatusService.fail_job(job_id, error_msg)
        raise HTTPException(status_code=status.HTTP_429_TOO_MANY_REQUESTS, detail=error_msg)
    except openai.AuthenticationError as e:
        error_msg = "API authentication failed. Please contact support."
        logger.error(f"Media generation failed (auth): {e}")
        JobStatusService.fail_job(job_id, error_msg)
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=error_msg)
    except HTTPException:
        raise  # Re-raise HTTP exceptions as-is
    except Exception as e:
        error_msg = str(e)[:200] if str(e) else "Unknown generation error"
        logger.error(f"Media generation failed: {e}")
        JobStatusService.fail_job(job_id, error_msg)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Generation failed: {error_msg}"
        )

    final_url = result.get("url", "")
    media_id = str(uuid.uuid4())
    logger.info(f"Image generation result - URL present: {bool(final_url)}, URL length: {len(final_url) if final_url else 0}")
    logger.info(f"Full result keys: {result.keys() if result else 'None'}, result: {result}")

    # Apply overlays for images if requested and we have overlay content
    should_apply_image_overlays = (
        request.apply_overlays and
        request.media_type == "image" and
        final_url and
        (request.overlay_text or request.cta_text or request.logo_base64)
    )

    # Apply overlays for videos if requested and we have overlay content
    should_apply_video_overlays = (
        request.apply_overlays and
        request.media_type == "video" and
        final_url and
        (request.overlay_text or request.cta_text or request.logo_base64)
    )

    logger.info(f"")
    logger.info(f"{'='*60}")
    logger.info(f"=== OVERLAY DECISION POINT ===")
    logger.info(f"{'='*60}")
    logger.info(f"Conditions for video overlay:")
    logger.info(f"  1. apply_overlays = {request.apply_overlays}")
    logger.info(f"  2. media_type == 'video' = {request.media_type == 'video'}")
    logger.info(f"  3. final_url exists = {bool(final_url)}")
    logger.info(f"  4. has content (text/cta/logo) = {bool(request.overlay_text or request.cta_text or request.logo_base64)}")
    logger.info(f"     - overlay_text: {bool(request.overlay_text)}")
    logger.info(f"     - cta_text: {bool(request.cta_text)}")
    logger.info(f"     - logo_base64: {bool(request.logo_base64)} (len={len(request.logo_base64) if request.logo_base64 else 0})")
    logger.info(f"")
    logger.info(f">>> RESULT: should_apply_video_overlays = {should_apply_video_overlays} <<<")
    logger.info(f"{'='*60}")

    if should_apply_image_overlays:
        try:
            from app.services.image_compositor import image_compositor

            # Get text overlay settings with defaults
            text_position = "bottom"
            text_alignment = "center"
            primary_color = "#06b6d4"
            accent_color = "#22d3ee"
            headline_color = None  # None = auto-detect based on background
            cta_text_color = "#FFFFFF"
            # Font options - large defaults for mobile-first Meta ads
            headline_font_size = 100
            cta_font_size = 60
            font_family = "default"
            # New text styling options
            text_shadow = True
            text_outline = False
            text_outline_color = "#000000"
            # CTA button styling
            cta_bg_color = "#06b6d4"
            cta_padding = 20

            if request.text_overlay_settings:
                text_position = request.text_overlay_settings.position
                text_alignment = request.text_overlay_settings.alignment
                headline_color = request.text_overlay_settings.headline_color
                cta_text_color = request.text_overlay_settings.cta_text_color or "#FFFFFF"
                # Extract new font options
                headline_font_size = request.text_overlay_settings.headline_font_size
                cta_font_size = request.text_overlay_settings.cta_font_size
                font_family = request.text_overlay_settings.font_family
                # Extract new text styling options
                text_shadow = request.text_overlay_settings.text_shadow
                text_outline = request.text_overlay_settings.text_outline
                text_outline_color = request.text_overlay_settings.text_outline_color
                # Extract CTA button styling
                cta_bg_color = request.text_overlay_settings.cta_bg_color
                cta_padding = request.text_overlay_settings.cta_padding

            if request.color_palette:
                primary_color = request.color_palette.primary
                accent_color = request.color_palette.accent

            # Get logo settings with defaults
            logo_position = "top-right"
            logo_max_height = 120

            if request.logo_settings:
                logo_position = request.logo_settings.position
                logo_max_height = request.logo_settings.max_height

            # Composite the image with overlays
            logger.info(f"Applying overlays: headline={request.overlay_text}, cta={request.cta_text}, has_logo={bool(request.logo_base64)}, headline_color={headline_color}, cta_text_color={cta_text_color}")
            logger.info(f"Font settings: family={font_family}, headline_size={headline_font_size}, cta_size={cta_font_size}, shadow={text_shadow}, outline={text_outline}")
            logger.info(f"Logo settings: position={logo_position}, max_height={logo_max_height}")
            composited_image = await image_compositor.composite_image(
                image_url=final_url,
                headline_text=request.overlay_text,
                cta_text=request.cta_text,
                logo_base64=request.logo_base64,
                text_position=text_position,
                text_alignment=text_alignment,
                primary_color=primary_color,
                accent_color=accent_color,
                headline_color=headline_color,
                cta_text_color=cta_text_color,
                # New font options
                headline_font_size=headline_font_size,
                cta_font_size=cta_font_size,
                font_family=font_family,
                # New text styling options
                text_shadow=text_shadow,
                text_outline=text_outline,
                text_outline_color=text_outline_color,
                # CTA button styling
                cta_bg_color=cta_bg_color,
                cta_padding=cta_padding,
                # New logo positioning
                logo_position=logo_position,
                logo_max_height=logo_max_height,
            )

            # Convert to base64 data URL for the response
            image_base64 = base64.b64encode(composited_image).decode('utf-8')
            final_url = f"data:image/png;base64,{image_base64}"
            logger.info("Successfully applied overlays to generated image")

        except Exception as e:
            logger.error(f"Failed to apply image overlays: {e}")
            # Fall back to original URL without overlays

    # Apply overlays for videos using FFmpeg
    if should_apply_video_overlays:
        try:
            from app.services.video_compositor import video_compositor

            if not video_compositor.is_available():
                logger.warning("FFmpeg not available - skipping video overlays")
            else:
                # Update job status
                JobStatusService.update_status(
                    job_id,
                    JobStatus.COMPOSITING,
                    current_step="Adding text and logo overlays to video...",
                    progress_percent=85,
                )

                # Get text overlay settings with defaults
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
                logo_position = "top-right"
                logo_max_height = 80
                logo_scale = 0.15
                logo_opacity = 1.0

                if request.text_overlay_settings:
                    text_position = request.text_overlay_settings.position
                    text_alignment = request.text_overlay_settings.alignment
                    headline_color = request.text_overlay_settings.headline_color or "#FFFFFF"
                    cta_text_color = request.text_overlay_settings.cta_text_color or "#FFFFFF"
                    headline_font_size = min(request.text_overlay_settings.headline_font_size, 72)  # Cap for video
                    cta_font_size = min(request.text_overlay_settings.cta_font_size, 48)
                    font_family = request.text_overlay_settings.font_family
                    text_shadow = request.text_overlay_settings.text_shadow
                    text_outline = request.text_overlay_settings.text_outline
                    text_outline_color = request.text_overlay_settings.text_outline_color
                    cta_bg_color = request.text_overlay_settings.cta_bg_color

                if request.logo_settings:
                    logo_position = request.logo_settings.position
                    logo_max_height = min(request.logo_settings.max_height, 100)  # Cap for video
                    logo_scale = request.logo_settings.scale or 0.15
                    logo_opacity = request.logo_settings.opacity or 1.0

                logger.info(f"")
                logger.info(f">>> CALLING VIDEO COMPOSITOR <<<")
                logger.info(f"    video_url (input): {final_url}")
                logger.info(f"    logo_base64 length: {len(request.logo_base64) if request.logo_base64 else 0}")
                logger.info(f"    logo_position: {logo_position}, logo_scale: {logo_scale}, logo_opacity: {logo_opacity}")

                composited_video_path = await video_compositor.composite_video(
                    video_url=final_url,
                    headline_text=request.overlay_text,
                    cta_text=request.cta_text,
                    logo_base64=request.logo_base64,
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

                logger.info(f">>> COMPOSITOR RETURNED: {composited_video_path} <<<")
                if composited_video_path:
                    # Update final_url to point to the composited video file
                    # We'll serve this via the media file endpoint
                    final_url = composited_video_path
                    logger.info(f"SUCCESS! Video with logo saved to: {composited_video_path}")
                else:
                    logger.error("FAILED! Video compositing returned None - using original video WITHOUT logo")

        except Exception as e:
            logger.error(f"Failed to apply video overlays: {e}")
            # Fall back to original URL without overlays

    # Download and save media to local storage
    JobStatusService.update_status(
        job_id,
        JobStatus.DOWNLOADING,
        current_step="Downloading media file...",
        progress_percent=90,
    )

    local_path = final_url
    file_size = None
    original_url = result.get("url", "")  # Keep original URL for metadata
    logger.info(f"Processing media storage: final_url={final_url}, is_file={os.path.isfile(final_url) if final_url else False}")
    try:
        # Handle local video files (from Veo base64 or FFmpeg compositing)
        if final_url and os.path.isfile(final_url):
            ensure_storage_directory()
            # Copy local file to storage directory (copy instead of move for cross-filesystem support)
            ext = ".mp4" if request.media_type == "video" else ".png"
            dest_path = os.path.join(MEDIA_STORAGE_DIR, f"{media_id}{ext}")
            import shutil
            logger.info(f"Copying {final_url} to {dest_path}")
            shutil.copy2(final_url, dest_path)  # copy2 preserves metadata
            # Clean up original temp file
            try:
                os.remove(final_url)
            except Exception:
                pass  # Temp file cleanup is non-critical
            file_size = os.path.getsize(dest_path)
            local_path = dest_path
            logger.info(f"Moved composited video to storage: {dest_path} ({file_size} bytes)")

            # Save metadata to database
            try:
                save_media_metadata(
                    db=db,
                    media_id=media_id,
                    media_type=request.media_type,
                    filename=os.path.basename(dest_path),
                    local_path=dest_path,
                    external_url=original_url,
                    prompt=enhanced_prompt,
                    original_prompt=request.prompt,
                    file_size_bytes=file_size,
                    style_preset=request.style_preset,
                    mood_tone=request.mood_tone,
                    video_length=request.video_length if request.media_type == "video" else None,
                )
                local_path = get_local_media_url(media_id)
            except Exception as e:
                logger.error(f"Failed to save media metadata: {e}")

        # Download from URL (not a base64 data URL or local file)
        elif final_url and final_url.startswith("http"):
            ensure_storage_directory()
            local_path, file_size = await download_media(final_url, media_id, request.media_type)

            # Save metadata to database (using injected session)
            try:
                save_media_metadata(
                    db=db,
                    media_id=media_id,
                    media_type=request.media_type,
                    filename=os.path.basename(local_path),
                    local_path=local_path,
                    external_url=final_url,
                    prompt=enhanced_prompt,
                    original_prompt=request.prompt,
                    file_size_bytes=file_size,
                    style_preset=request.style_preset,
                    mood_tone=request.mood_tone,
                    video_length=request.video_length if request.media_type == "video" else None,
                )
                # Return local path instead of external URL
                local_path = get_local_media_url(media_id)
            except Exception as e:
                logger.error(f"Failed to save media metadata: {e}")
                # Metadata save is non-critical, continue with response
        elif final_url and final_url.startswith("data:image"):
            # For overlaid images (base64), don't save to disk, just return the data URL
            logger.info("Using in-memory base64 image (overlaid)")

    except Exception as e:
        logger.error(f"Failed to save media to local storage: {e}")
        # Fall back to external URL if storage fails
        if final_url:
            logger.warning(f"Falling back to external URL: {final_url[:80]}...")
            local_path = final_url

    # Mark job as completed
    JobStatusService.complete_job(
        job_id,
        media_url=local_path,
        file_size_bytes=file_size,
    )

    # Create response - prefer local path, fallback to OpenAI URL
    response_url = local_path if local_path else final_url
    if not response_url:
        logger.warning(f"Warning: No URL available for media {media_id}")
        response_url = ""

    return GeneratedMedia(
        id=media_id,
        type=request.media_type,
        url=response_url,
        prompt=enhanced_prompt,
        status="complete",
        created_at=datetime.utcnow().isoformat(),
        job_id=job_id,  # Return job_id so frontend can track real-time updates
    )


@router.post("/chat", response_model=MediaChatResponse)
async def chat_with_assistant(
    request: MediaChatRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    _rate_limit: None = Depends(rate_limit(*RateLimitConfig.AI_GENERATION))
):
    """
    Chat with the creative assistant for guided media generation.

    The assistant uses AI-learned visual patterns from top-performing ads
    to automatically generate high-quality creatives.
    """
    logger.info(f"Media chat request: {request.message[:50]}...")

    # Build dynamic system prompt with learned visual patterns
    system_prompt = build_creative_assistant_prompt(request.account_id)

    # Add logo context to help Claude know if logo is provided
    user_message = request.message
    if request.logo_base64:
        user_message = f"{request.message}\n\n[User has provided a logo to include in the ad]"

    # Build conversation for Claude
    messages = []
    for msg in request.conversation_history:
        messages.append({
            "role": msg.role,
            "content": msg.content
        })
    messages.append({
        "role": "user",
        "content": user_message
    })

    try:
        # Get response from Claude with learned patterns
        response = anthropic_client.messages.create(
            model=os.getenv("ANTHROPIC_MODEL", "claude-sonnet-4-5-20250929"),
            max_tokens=2048,
            system=system_prompt,
            messages=messages
        )

        assistant_message = response.content[0].text

        # Check if Claude wants to generate media
        generated_media = None
        suggested_settings = None

        if "```json" in assistant_message:
            import json
            import re

            # Extract JSON block
            json_match = re.search(r'```json\s*(.*?)\s*```', assistant_message, re.DOTALL)
            if json_match:
                try:
                    generation_request = json.loads(json_match.group(1))

                    if generation_request.get("generate"):
                        # Trigger actual generation with visual patterns
                        media_type = generation_request.get("media_type", "image")
                        base_prompt = generation_request.get("sora_prompt", request.message)
                        video_length = generation_request.get("video_length", 15)
                        image_size = generation_request.get("image_size", "1024x1024")

                        # Enhance prompt with learned visual patterns
                        try:
                            enhanced_prompt, patterns_used = visual_patterns_service.enhance_prompt_with_patterns(
                                base_prompt,
                                account_id=request.account_id
                            )
                            logger.info(f"Chat generation: Applied visual patterns from learning")
                        except Exception as e:
                            logger.warning(f"Chat: Visual patterns failed, using base prompt: {e}")
                            enhanced_prompt = base_prompt

                        # Generate the image/video
                        result = await generate_media_with_ai(
                            enhanced_prompt,
                            media_type,
                            video_length if media_type == "video" else None,
                            image_size=image_size,
                            include_audio=False  # Default to no audio in chat mode
                        )

                        final_url = result.get("url", "")

                        # Apply overlays if we have logo, headline, or CTA
                        headline = generation_request.get("overlay_text")
                        cta = generation_request.get("cta_text")
                        has_overlays = request.logo_base64 or headline or cta

                        if has_overlays and media_type == "image" and final_url:
                            try:
                                from app.services.image_compositor import ImageCompositor
                                compositor = ImageCompositor()

                                logger.info(f"Chat: Applying overlays - headline='{headline}', cta='{cta}', has_logo={bool(request.logo_base64)}")

                                # Composite with logo, headline, and CTA
                                # Use large fonts for mobile-first Meta ads
                                composited_bytes = await compositor.composite_image(
                                    image_url=final_url,
                                    headline_text=headline,
                                    cta_text=cta,
                                    logo_base64=request.logo_base64,
                                    text_position="bottom",
                                    text_alignment="center",
                                    logo_position="top-right",
                                    logo_max_height=120,
                                    headline_font_size=100,
                                    cta_font_size=60,
                                    text_shadow=True
                                )

                                # Convert bytes to base64 data URL
                                if composited_bytes:
                                    image_base64 = base64.b64encode(composited_bytes).decode('utf-8')
                                    final_url = f"data:image/png;base64,{image_base64}"
                                    logger.info("Chat: Successfully applied overlays to generated image")
                            except Exception as e:
                                logger.warning(f"Chat: Overlay application failed: {e}", exc_info=True)

                        media_id = str(uuid.uuid4())
                        generated_media = GeneratedMedia(
                            id=media_id,
                            type=media_type,
                            url=final_url,
                            prompt=enhanced_prompt,
                            status="complete" if final_url else "pending",
                            created_at=datetime.utcnow().isoformat()
                        )

                        suggested_settings = {
                            "media_type": media_type,
                            "video_length": video_length,
                            "overlay_text": generation_request.get("overlay_text"),
                            "cta_text": generation_request.get("cta_text"),
                            "primary_text": generation_request.get("primary_text"),
                            "style_preset": generation_request.get("style_preset"),
                            "mood_tone": generation_request.get("mood_tone"),
                            "image_size": generation_request.get("image_size"),
                            "placement": generation_request.get("placement")
                        }

                        # Save generated media to database
                        try:
                            local_path = None
                            file_size = 0

                            # Handle local video files (from Veo base64)
                            if final_url and os.path.isfile(final_url):
                                ensure_storage_directory()
                                ext = ".mp4" if media_type == "video" else ".png"
                                dest_path = os.path.join(MEDIA_STORAGE_DIR, f"{media_id}{ext}")
                                import shutil
                                shutil.copy2(final_url, dest_path)
                                try:
                                    os.remove(final_url)
                                except Exception:
                                    pass
                                file_size = os.path.getsize(dest_path)
                                local_path = dest_path
                                logger.info(f"Chat: Saved local file to storage: {dest_path}")

                            # Handle HTTP URLs (download)
                            elif final_url and final_url.startswith("http"):
                                ensure_storage_directory()
                                local_path, file_size = await download_media(final_url, media_id, media_type)
                                logger.info(f"Chat: Downloaded media to: {local_path}")

                            # Handle base64 data URLs (images with overlays)
                            elif final_url and final_url.startswith("data:"):
                                ensure_storage_directory()
                                # Extract base64 data
                                base64_data = final_url.split(",")[1] if "," in final_url else final_url
                                image_bytes = base64.b64decode(base64_data)
                                ext = ".png"
                                dest_path = os.path.join(MEDIA_STORAGE_DIR, f"{media_id}{ext}")
                                with open(dest_path, "wb") as f:
                                    f.write(image_bytes)
                                file_size = len(image_bytes)
                                local_path = dest_path
                                logger.info(f"Chat: Saved base64 image to: {dest_path}")

                            # Save metadata to database
                            if local_path:
                                save_media_metadata(
                                    db=db,
                                    media_id=media_id,
                                    media_type=media_type,
                                    filename=os.path.basename(local_path),
                                    local_path=local_path,
                                    external_url=final_url if final_url.startswith("http") else None,
                                    prompt=enhanced_prompt,
                                    original_prompt=base_prompt,
                                    file_size_bytes=file_size,
                                    style_preset=generation_request.get("style_preset"),
                                    mood_tone=generation_request.get("mood_tone"),
                                    video_length=video_length if media_type == "video" else None,
                                )
                                # Update URL to serve from local storage
                                final_url = get_local_media_url(media_id)
                                generated_media.url = final_url
                                logger.info(f"Chat: Saved media metadata to database: {media_id}")

                        except Exception as e:
                            logger.error(f"Chat: Failed to save media to database: {e}")

                        # Clean the JSON block from the message
                        assistant_message = re.sub(r'```json\s*.*?\s*```', '', assistant_message, flags=re.DOTALL).strip()

                except json.JSONDecodeError:
                    logger.warning("Failed to parse generation JSON from Claude response")

        return MediaChatResponse(
            message=assistant_message,
            generated_media=generated_media,
            suggested_settings=suggested_settings
        )

    except anthropic.APIError as e:
        logger.error(f"Anthropic API error: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to get response from AI assistant"
        )


@router.get("/status/{generation_id}")
async def get_generation_status(generation_id: str, current_user: User = Depends(get_current_user)):
    """
    Get the status of an async generation request.

    Returns real-time status from Redis job tracking.
    """
    job_status = JobStatusService.get_status(generation_id)

    if not job_status:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Job {generation_id} not found or expired"
        )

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


@router.get("/history")
async def get_media_history(limit: int = 20, offset: int = 0, current_user: User = Depends(get_current_user), ctx: TenantContext = Depends(get_tenant_context)):
    """
    Get user's media generation history.
    """
    db = SessionLocal()
    try:
        from app.models.sqlalchemy_models import GeneratedMedia as GeneratedMediaModel

        media_list = db.query(GeneratedMediaModel).filter(
            GeneratedMediaModel.organization_id == ctx.org_id
        ).order_by(
            GeneratedMediaModel.created_at.desc()
        ).offset(offset).limit(limit).all()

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
                "created_at": m.created_at.isoformat() if m.created_at else None,
                "downloaded_at": m.downloaded_at.isoformat() if m.downloaded_at else None
            }
            for m in media_list
        ]
    except Exception as e:
        logger.error(f"Error fetching media history: {e}")
        return []
    finally:
        db.close()


@router.get("/file/{media_id}")
async def serve_media(media_id: str, current_user: User = Depends(get_current_user), db: Session = Depends(get_db), ctx: TenantContext = Depends(get_tenant_context)):
    """
    Serve locally stored media file.

    Args:
        media_id: UUID of the media file
        db: Database session (injected by FastAPI)

    Returns:
        FileResponse: The media file with appropriate content-type
    """
    from app.models.sqlalchemy_models import GeneratedMedia as GeneratedMediaModel

    media = db.query(GeneratedMediaModel).filter(
        GeneratedMediaModel.id == media_id,
        GeneratedMediaModel.organization_id == ctx.org_id
    ).first()

    if not media:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Media {media_id} not found"
        )

    if not os.path.exists(media.local_path):
        logger.error(f"Media file not found on disk: {media.local_path}")
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Media file not found on disk"
        )

    media_type = media.media_type
    if media_type == "video":
        content_type = "video/mp4"
    else:
        content_type = "image/png"

    logger.info(f"Serving {media_type} file: {media.local_path}")

    return FileResponse(
        path=media.local_path,
        media_type=content_type,
        filename=media.filename
    )


@router.delete("/{media_id}")
async def delete_media(media_id: str, current_user: User = Depends(get_current_user), ctx: TenantContext = Depends(get_tenant_context)):
    """
    Delete generated media file and database record.

    Args:
        media_id: UUID of the media to delete

    Returns:
        dict: Confirmation of deletion
    """
    db = SessionLocal()
    try:
        from app.models.sqlalchemy_models import GeneratedMedia as GeneratedMediaModel

        media = db.query(GeneratedMediaModel).filter(
            GeneratedMediaModel.id == media_id,
            GeneratedMediaModel.organization_id == ctx.org_id,
        ).first()

        if not media:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Media {media_id} not found"
            )

        # Delete file from disk
        file_deleted = delete_media_file(media.local_path)

        # Delete record from database
        db.delete(media)
        db.commit()

        logger.info(f"✅ Deleted media {media_id} (file_deleted={file_deleted})")

        return {
            "status": "deleted",
            "id": media_id,
            "file_deleted": file_deleted
        }

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error deleting media {media_id}: {e}")
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Error deleting media"
        )
    finally:
        db.close()


class VideoEditRequest(BaseModel):
    """Request model for video editing"""
    media_id: str = Field(..., description="ID of the media to edit")
    media_url: str = Field(..., description="URL of the video to edit")
    trim_start: Optional[float] = Field(None, ge=0, description="Trim start time in seconds")
    trim_end: Optional[float] = Field(None, ge=0, description="Trim end time in seconds")
    logo_base64: Optional[str] = Field(None, description="Base64-encoded logo image")
    logo_position: Optional[str] = Field("bottom-right", description="Logo position")
    logo_scale: Optional[float] = Field(0.15, ge=0.05, le=0.5, description="Logo scale (0.05-0.5)")
    logo_opacity: Optional[float] = Field(1.0, ge=0.2, le=1.0, description="Logo opacity (0.2-1.0)")


@router.post("/edit-video")
async def edit_video(
    request: VideoEditRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    _rate_limit: None = Depends(rate_limit(*RateLimitConfig.VIDEO_GENERATION))
):
    """
    Edit a video with trimming and logo overlay.

    Supports:
    - Trimming video to a specific segment
    - Adding logo overlay with custom position, scale, and opacity
    """
    from app.services.video_compositor import video_compositor
    import shutil

    if not video_compositor.is_available():
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="FFmpeg not available for video editing"
        )

    logger.info(f"Video edit request: media_id={request.media_id}, trim={request.trim_start}-{request.trim_end}")

    try:
        # Resolve the video path
        video_path = request.media_url

        # If it's a relative URL, resolve to local path
        if video_path.startswith("/media/file/"):
            media_id = video_path.split("/")[-1]
            from app.models.sqlalchemy_models import GeneratedMedia as GeneratedMediaModel
            media = db.query(GeneratedMediaModel).filter(
                GeneratedMediaModel.id == media_id
            ).first()
            if media:
                video_path = media.local_path

        if not os.path.exists(video_path):
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Video file not found"
            )

        current_path = video_path
        edited_path = None

        # Step 1: Trim video if requested
        if request.trim_start is not None or request.trim_end is not None:
            trimmed_path = await video_compositor.trim_video(
                video_path=current_path,
                start_seconds=request.trim_start or 0,
                end_seconds=request.trim_end
            )
            if trimmed_path:
                current_path = trimmed_path
                edited_path = trimmed_path
                logger.info(f"Video trimmed: {trimmed_path}")

        # Step 2: Add logo if provided
        if request.logo_base64:
            logo_path = await video_compositor.add_logo_only(
                video_path=current_path,
                logo_base64=request.logo_base64,
                logo_position=request.logo_position or "bottom-right",
                logo_scale=request.logo_scale or 0.15,
                logo_opacity=request.logo_opacity or 1.0
            )
            if logo_path:
                # Clean up intermediate file if we trimmed
                if edited_path and edited_path != video_path and os.path.exists(edited_path):
                    try:
                        os.remove(edited_path)
                    except:
                        pass
                current_path = logo_path
                edited_path = logo_path
                logger.info(f"Logo added: {logo_path}")

        if not edited_path:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="No edits were applied"
            )

        # Move to permanent storage
        ensure_storage_directory()
        new_media_id = str(uuid.uuid4())
        final_path = os.path.join(MEDIA_STORAGE_DIR, f"{new_media_id}.mp4")
        shutil.move(edited_path, final_path)

        file_size = os.path.getsize(final_path)
        logger.info(f"Edited video saved: {final_path} ({file_size} bytes)")

        # Save to database
        try:
            from app.models.sqlalchemy_models import GeneratedMedia as GeneratedMediaModel
            media_record = GeneratedMediaModel(
                id=new_media_id,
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

        return {
            "id": new_media_id,
            "url": get_local_media_url(new_media_id),
            "status": "complete",
            "message": "Video edited successfully"
        }

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Video editing failed: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Video editing failed: {str(e)}"
        )
