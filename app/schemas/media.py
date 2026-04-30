from pydantic import BaseModel, Field, field_validator
from typing import List, Optional, Dict, Literal
import re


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
    headline_font_size: int = Field(100, ge=24, le=150, description="Headline font size in pixels (24-150)")
    cta_font_size: int = Field(60, ge=16, le=100, description="CTA font size in pixels (16-100)")
    font_family: Literal["default", "inter", "roboto", "montserrat", "playfair"] = Field(
        "default", description="Font family for text overlays"
    )
    text_shadow: bool = Field(True, description="Enable text shadow effect")
    text_outline: bool = Field(False, description="Enable text outline effect")
    text_outline_color: str = Field("#000000", description="Text outline color (hex)")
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
    placement: Optional[Literal["feed", "stories_reels", "right_column", "carousel"]] = Field(
        "feed", description="Meta ad placement (feed, stories_reels, right_column, carousel)"
    )
    primary_text: Optional[str] = Field(None, description="Primary text / body copy that appears above the ad in Feed")
    image_size: Optional[Literal[
        "1024x1024",
        "1536x1024",
        "1024x1536",
        "1024x1792",
        "1792x1024",
        "auto"
    ]] = Field(None, description="Image dimensions — auto-resolved from placement if not set")
    model: Optional[str] = Field(
        None,
        description="AI model to use. Images: 'gpt-image' (default), 'mystic', 'flux-2-pro', 'flux-2-turbo', 'hyperflux'. "
                    "Videos: 'veo' (default), 'wan-t2v', 'wan-i2v'."
    )
    source_ad_id: Optional[str] = Field(None, description="Meta ad ID this creative is inspired by (for lineage tracking)")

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

    @field_validator('primary_text')
    @classmethod
    def validate_primary_text(cls, v: Optional[str]) -> Optional[str]:
        """Validate primary text / body copy length"""
        if v and len(v) > 500:
            raise ValueError("primary_text must be less than 500 characters")
        return v

    @field_validator('logo_base64')
    @classmethod
    def validate_logo_base64(cls, v: Optional[str]) -> Optional[str]:
        """Validate base64 logo size (max 2MB)"""
        if v:
            max_base64_size = 2 * 1024 * 1024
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


class GeneratedMediaResponse(BaseModel):
    """Response model for generated media"""
    id: str
    type: str
    url: str
    prompt: str
    status: str
    error: Optional[str] = None
    created_at: str
    job_id: Optional[str] = None
    placement: Optional[str] = None
    primary_text: Optional[str] = None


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
    generated_media: Optional[GeneratedMediaResponse] = None
    suggested_settings: Optional[Dict] = None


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


class UpscaleRequest(BaseModel):
    image_url: str = Field(..., description="URL of the image to upscale (can be /media/file/<id>)")
    scale_factor: Literal["2x", "4x", "8x", "16x"] = Field("2x", description="Upscale multiplier")


class RelightRequest(BaseModel):
    image_url: str = Field(..., description="URL of the image to relight")
    prompt: str = Field(..., description="Lighting description, e.g. 'warm golden hour sunset lighting'")


class StyleTransferRequest(BaseModel):
    image_url: str = Field(..., description="URL of the image to restyle")
    reference_image_url: str = Field(..., description="URL of the style reference image")


class MusicRequest(BaseModel):
    prompt: str = Field(..., description="Music description, e.g. 'uplifting corporate background, hopeful piano'")
    duration_seconds: int = Field(15, ge=5, le=60, description="Duration in seconds (5–60)")


class SoundEffectRequest(BaseModel):
    text: str = Field(..., description="Sound effect description, e.g. 'phone ringing in an office'")
    duration_seconds: float = Field(5.0, ge=1.0, le=30.0, description="Duration in seconds (1–30)")


class GenerateLikeRequest(BaseModel):
    """Generate a new creative inspired by a top-performing ad."""
    account_id: str = Field(..., description="Meta ad account ID")
    ad_id: str = Field(..., description="Ad ID of the top performer to base generation on")
    mode: Literal["inspired", "style_transfer"] = Field(
        "inspired",
        description="'inspired' = AI-enhanced prompt from winner's patterns. "
                    "'style_transfer' = generate new image then apply winner's visual style."
    )
    prompt: Optional[str] = Field(
        None,
        description="Optional prompt override. If omitted, auto-generates from the winning ad's copy + patterns."
    )
    media_type: str = Field("image", description="'image' or 'video'")
    model: Optional[str] = Field(None, description="AI model override (same as /generate)")


class GenerateBlendRequest(BaseModel):
    """Generate a new creative by blending traits from 2-3 top performers."""
    account_id: str = Field(..., description="Meta ad account ID")
    ad_ids: List[str] = Field(..., min_length=2, max_length=3, description="2-3 ad IDs to blend")
    prompt: Optional[str] = Field(None, description="Optional prompt override")
    media_type: str = Field("image")
    model: Optional[str] = Field(None)


class TextSlide(BaseModel):
    """A text-only slide to insert between images."""
    text: str = Field(..., description="Main text")
    subtitle: Optional[str] = Field(None, description="Smaller subtitle below main text")
    insert_after: int = Field(..., ge=0, description="Insert after this image index (0-based)")
    bg_colors: List[str] = Field(["#0f172a", "#1e293b"], description="Gradient colors [top, bottom]")
    text_color: str = Field("#ffffff")
    font_size: int = Field(64, ge=24, le=120)


class MontageRequest(BaseModel):
    """Request to create a video montage from multiple images."""
    images: List[str] = Field(..., min_length=2, max_length=20, description="Base64-encoded images (PNG/JPG)")
    duration_per_image: float = Field(3.0, ge=1.0, le=10.0, description="Seconds each image is shown")
    transition: str = Field("fade", description="Transition effect between images")
    transition_duration: float = Field(0.5, ge=0.1, le=2.0, description="Transition duration in seconds")
    resolution: str = Field("1080x1920", description="Output resolution WxH (e.g. 1080x1920 portrait, 1920x1080 landscape)")
    ken_burns: bool = Field(True, description="Apply subtle zoom/pan motion to each image")
    text_slides: Optional[List[TextSlide]] = Field(None, description="Text-only slides to insert between images")
    logo_base64: Optional[str] = Field(None, description="Logo image as base64 to overlay on the video")
    logo_position: str = Field("bottom-right", description="Logo position (9-point grid)")
    logo_scale: float = Field(0.12, ge=0.05, le=0.5, description="Logo size as fraction of video width")
    logo_opacity: float = Field(1.0, ge=0.2, le=1.0, description="Logo opacity (0.2-1.0)")
    music_prompt: Optional[str] = Field(None, description="Prompt for AI background music generation")

    @field_validator("resolution")
    @classmethod
    def validate_resolution(cls, v: str) -> str:
        if not re.match(r"^\d{3,4}x\d{3,4}$", v):
            raise ValueError("Resolution must be WxH, e.g. 1920x1080")
        w, h = map(int, v.split("x"))
        if w > 3840 or h > 3840:
            raise ValueError("Maximum dimension is 3840")
        return v


class MontageChatMessage(BaseModel):
    role: str = Field(..., description="'user' or 'assistant'")
    content: str


class MontageChatRequest(BaseModel):
    message: str = Field(..., description="User's message")
    conversation_history: List[MontageChatMessage] = Field(default_factory=list)
    image_count: int = Field(0, ge=0, description="Number of images the user has uploaded")
