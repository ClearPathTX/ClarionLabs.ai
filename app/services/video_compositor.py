"""
Video Compositor Service

Adds text overlays and logos to generated videos using FFmpeg.
Supports custom fonts, logo positioning, and text animations.
"""

import subprocess
import os
import tempfile
import shutil
from typing import Optional, Tuple
from loguru import logger
import base64
import httpx
import asyncio


class VideoCompositor:
    """Service for compositing text and logos onto videos using FFmpeg."""

    # Font settings
    DEFAULT_FONT_SIZE_HEADLINE = 48
    DEFAULT_FONT_SIZE_CTA = 32
    DEFAULT_PADDING = 40

    # Logo position options (9-point grid)
    LOGO_POSITIONS = {
        "top-left": ("overlay=30:30",),
        "top-center": ("overlay=(W-w)/2:30",),
        "top-right": ("overlay=W-w-30:30",),
        "middle-left": ("overlay=30:(H-h)/2",),
        "middle-center": ("overlay=(W-w)/2:(H-h)/2",),
        "middle-right": ("overlay=W-w-30:(H-h)/2",),
        "bottom-left": ("overlay=30:H-h-30",),
        "bottom-center": ("overlay=(W-w)/2:H-h-30",),
        "bottom-right": ("overlay=W-w-30:H-h-30",),
    }

    # Text position calculations for FFmpeg drawtext
    # Note: For bottom position, we leave extra room for CTA below headline
    TEXT_POSITIONS = {
        "top": {"y": "50"},
        "center": {"y": "(h-text_h)/2-40"},  # Offset up to leave room for CTA
        "bottom": {"y": "h-text_h-180"},  # Leave room for CTA below (was -100)
    }

    TEXT_ALIGNMENTS = {
        "left": {"x": "50"},
        "center": {"x": "(w-text_w)/2"},
        "right": {"x": "w-text_w-50"},
    }

    def __init__(self):
        self.ffmpeg_path = self._find_ffmpeg()
        self.fonts_dir = self._get_fonts_dir()

    def _find_ffmpeg(self) -> Optional[str]:
        """Find FFmpeg binary path."""
        # Check common paths
        paths = [
            "/usr/bin/ffmpeg",
            "/usr/local/bin/ffmpeg",
            "/opt/homebrew/bin/ffmpeg",  # macOS Homebrew ARM
            "ffmpeg",  # System PATH
        ]

        for path in paths:
            if shutil.which(path):
                logger.info(f"Found FFmpeg at: {path}")
                return path

        logger.warning("FFmpeg not found - video overlays will be disabled")
        return None

    def _get_fonts_dir(self) -> str:
        """Get path to bundled fonts directory."""
        current_dir = os.path.dirname(os.path.abspath(__file__))
        fonts_dir = os.path.join(current_dir, "..", "assets", "fonts")
        return os.path.normpath(fonts_dir)

    def _get_font_path(self, family: str = "default") -> str:
        """Get font path for FFmpeg."""
        font_map = {
            "inter": "Inter-Bold.ttf",
            "roboto": "Roboto-Bold.ttf",
            "montserrat": "Montserrat-Bold.ttf",
            "playfair": "PlayfairDisplay-Bold.ttf",
        }

        if family in font_map:
            font_path = os.path.join(self.fonts_dir, font_map[family])
            if os.path.exists(font_path):
                return font_path

        # Fallback to system fonts
        system_fonts = [
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
            "/System/Library/Fonts/Helvetica.ttc",
            "/usr/share/fonts/TTF/DejaVuSans-Bold.ttf",
        ]
        for font in system_fonts:
            if os.path.exists(font):
                return font

        return ""  # FFmpeg will use default

    def _escape_text(self, text: str) -> str:
        """Escape text for FFmpeg drawtext filter."""
        # Escape special characters for FFmpeg
        text = text.replace("\\", "\\\\")
        text = text.replace("'", "'\\''")
        text = text.replace(":", "\\:")
        text = text.replace("[", "\\[")
        text = text.replace("]", "\\]")
        return text

    def _hex_to_ffmpeg_color(self, hex_color: str) -> str:
        """Convert hex color to FFmpeg format (0xRRGGBB or with alpha)."""
        hex_color = hex_color.lstrip('#')
        if len(hex_color) == 6:
            return f"0x{hex_color}"
        elif len(hex_color) == 8:
            # RGBA -> FFmpeg expects ARGB for some filters
            return f"0x{hex_color}"
        return "0xFFFFFF"

    async def download_video(self, url: str, output_path: str) -> bool:
        """Download video from URL to local path."""
        try:
            async with httpx.AsyncClient(timeout=120.0) as client:
                response = await client.get(url)
                response.raise_for_status()
                with open(output_path, 'wb') as f:
                    f.write(response.content)
                logger.info(f"Downloaded video to {output_path} ({len(response.content)} bytes)")
                return True
        except Exception as e:
            logger.error(f"Failed to download video: {e}")
            return False

    def _save_logo_to_temp(self, logo_base64: str) -> Optional[str]:
        """Save base64 logo to temporary file."""
        try:
            # Remove data URL prefix if present
            if ',' in logo_base64:
                logo_base64 = logo_base64.split(',')[1]

            logo_data = base64.b64decode(logo_base64)

            # Create temp file
            fd, temp_path = tempfile.mkstemp(suffix='.png')
            with os.fdopen(fd, 'wb') as f:
                f.write(logo_data)

            logger.info(f"Saved logo to temp file: {temp_path}")
            return temp_path
        except Exception as e:
            logger.error(f"Failed to save logo: {e}")
            return None

    def _build_drawtext_filter(
        self,
        text: str,
        position: str = "bottom",
        alignment: str = "center",
        font_size: int = 48,
        font_family: str = "default",
        text_color: str = "#FFFFFF",
        shadow: bool = True,
        outline: bool = False,
        outline_color: str = "#000000",
        bg_color: Optional[str] = None,
        fade_in: float = 0.5,
    ) -> str:
        """Build FFmpeg drawtext filter string."""
        escaped_text = self._escape_text(text)
        font_path = self._get_font_path(font_family)
        color = self._hex_to_ffmpeg_color(text_color)

        # Position calculations
        y_pos = self.TEXT_POSITIONS.get(position, self.TEXT_POSITIONS["bottom"])["y"]
        x_pos = self.TEXT_ALIGNMENTS.get(alignment, self.TEXT_ALIGNMENTS["center"])["x"]

        # Build filter
        parts = [
            f"drawtext=text='{escaped_text}'",
            f"x={x_pos}",
            f"y={y_pos}",
            f"fontsize={font_size}",
            f"fontcolor={color}",
        ]

        if font_path:
            parts.append(f"fontfile='{font_path}'")

        # Shadow effect
        if shadow:
            parts.append("shadowcolor=0x000000@0.7")
            parts.append("shadowx=3")
            parts.append("shadowy=3")

        # Outline/border effect
        if outline:
            outline_c = self._hex_to_ffmpeg_color(outline_color)
            parts.append(f"bordercolor={outline_c}")
            parts.append("borderw=2")

        # Background box
        if bg_color:
            bg_c = self._hex_to_ffmpeg_color(bg_color)
            parts.append(f"box=1")
            parts.append(f"boxcolor={bg_c}@0.7")
            parts.append("boxborderw=10")

        # Fade in animation
        if fade_in > 0:
            parts.append(f"alpha='if(lt(t,{fade_in}),t/{fade_in},1)'")

        return ":".join(parts)

    def _build_cta_filter(
        self,
        text: str,
        text_position: str = "bottom",
        alignment: str = "center",
        headline_font_size: int = 48,
        cta_font_size: int = 32,
        font_family: str = "default",
        text_color: str = "#FFFFFF",
        bg_color: str = "#06b6d4",
    ) -> str:
        """
        Build FFmpeg drawtext filter for CTA button, positioned below the headline.

        Uses proper FFmpeg expressions for dynamic positioning based on text position.
        """
        escaped_text = self._escape_text(text)
        font_path = self._get_font_path(font_family)
        color = self._hex_to_ffmpeg_color(text_color)
        bg_c = self._hex_to_ffmpeg_color(bg_color)

        # X position (same as headline)
        x_pos = self.TEXT_ALIGNMENTS.get(alignment, self.TEXT_ALIGNMENTS["center"])["x"]

        # Calculate CTA Y position based on headline position
        # CTA appears below headline with proper spacing
        spacing = headline_font_size + 40  # Gap between headline and CTA

        if text_position == "top":
            # Headline at y=50, CTA below it
            y_pos = f"50+{spacing}"
        elif text_position == "center":
            # Headline at center offset up, CTA below it
            y_pos = f"(h-text_h)/2-40+{spacing}"
        else:  # bottom
            # Headline leaves room for CTA, CTA goes at actual bottom
            y_pos = f"h-text_h-80"

        # Build filter
        parts = [
            f"drawtext=text='{escaped_text}'",
            f"x={x_pos}",
            f"y={y_pos}",
            f"fontsize={cta_font_size}",
            f"fontcolor={color}",
        ]

        if font_path:
            parts.append(f"fontfile='{font_path}'")

        # CTA button background
        parts.append("box=1")
        parts.append(f"boxcolor={bg_c}@0.85")
        parts.append("boxborderw=15")  # Padding around text

        # Fade in animation (slightly delayed from headline)
        parts.append("alpha='if(lt(t,0.7),t/0.7,1)'")

        return ":".join(parts)

    async def composite_video(
        self,
        video_url: str,
        headline_text: Optional[str] = None,
        cta_text: Optional[str] = None,
        logo_base64: Optional[str] = None,
        text_position: str = "bottom",
        text_alignment: str = "center",
        headline_color: str = "#FFFFFF",
        cta_text_color: str = "#FFFFFF",
        headline_font_size: int = 48,
        cta_font_size: int = 32,
        font_family: str = "default",
        text_shadow: bool = True,
        text_outline: bool = False,
        text_outline_color: str = "#000000",
        cta_bg_color: str = "#06b6d4",
        logo_position: str = "top-right",
        logo_max_height: int = 80,
    ) -> Optional[str]:
        """
        Composite text overlays and logo onto a video.

        Args:
            video_url: URL of the source video
            headline_text: Main headline text
            cta_text: Call-to-action text
            logo_base64: Base64-encoded logo image
            text_position: Vertical position (top, center, bottom)
            text_alignment: Horizontal alignment (left, center, right)
            headline_color: Headline text color (hex)
            cta_text_color: CTA text color (hex)
            headline_font_size: Font size for headline
            cta_font_size: Font size for CTA
            font_family: Font family name
            text_shadow: Enable text shadow
            text_outline: Enable text outline
            text_outline_color: Outline color (hex)
            cta_bg_color: CTA button background color (hex)
            logo_position: Logo position on 9-point grid
            logo_max_height: Maximum logo height in pixels

        Returns:
            Path to the composited video file, or None if failed
        """
        if not self.ffmpeg_path:
            logger.warning("FFmpeg not available - skipping video overlay")
            return None

        # Create temp directory for working files
        temp_dir = tempfile.mkdtemp(prefix="video_composite_")
        input_video = os.path.join(temp_dir, "input.mp4")
        output_video = os.path.join(temp_dir, "output.mp4")
        logo_path = None

        try:
            # Download source video
            logger.info(f"Downloading video from: {video_url[:80]}...")
            if not await self.download_video(video_url, input_video):
                raise Exception("Failed to download source video")

            # Build filter chain
            filters = []

            # Add headline text
            if headline_text:
                headline_filter = self._build_drawtext_filter(
                    text=headline_text,
                    position=text_position,
                    alignment=text_alignment,
                    font_size=headline_font_size,
                    font_family=font_family,
                    text_color=headline_color,
                    shadow=text_shadow,
                    outline=text_outline,
                    outline_color=text_outline_color,
                    fade_in=0.5,
                )
                filters.append(headline_filter)

            # Add CTA text (positioned below headline)
            if cta_text:
                cta_filter = self._build_cta_filter(
                    text=cta_text,
                    text_position=text_position,
                    alignment=text_alignment,
                    headline_font_size=headline_font_size,
                    cta_font_size=cta_font_size,
                    font_family=font_family,
                    text_color=cta_text_color,
                    bg_color=cta_bg_color,
                )
                filters.append(cta_filter)

            # Prepare logo for overlay (will be added as second input to FFmpeg)
            if logo_base64:
                logo_path = self._save_logo_to_temp(logo_base64)
                if logo_path:
                    logger.info(f"Logo prepared for overlay at position: {logo_position}")

            # Build FFmpeg command
            filter_complex = ",".join(filters) if filters else None

            cmd = [self.ffmpeg_path, "-y"]

            # Input video
            cmd.extend(["-i", input_video])

            # Input logo if present
            if logo_path and os.path.exists(logo_path):
                cmd.extend(["-i", logo_path])

            # Build filter complex
            if logo_path and os.path.exists(logo_path):
                # Scale logo and overlay, then apply text filters
                logo_pos = self.LOGO_POSITIONS.get(logo_position, self.LOGO_POSITIONS["top-right"])[0]
                logo_filter = f"[1:v]scale=-1:{logo_max_height}[logo];[0:v][logo]{logo_pos}[with_logo]"

                if filter_complex:
                    # Chain text filters after logo overlay
                    # Text filters use simple filter syntax, so we apply them to [with_logo] stream
                    full_filter = f"{logo_filter};[with_logo]{filter_complex}"
                    cmd.extend(["-filter_complex", full_filter, "-map", "0:a?"])
                else:
                    cmd.extend(["-filter_complex", logo_filter, "-map", "[with_logo]", "-map", "0:a?"])
            elif filter_complex:
                cmd.extend(["-vf", filter_complex])

            # Output settings
            cmd.extend([
                "-c:v", "libx264",
                "-preset", "fast",
                "-crf", "23",
                "-c:a", "aac",
                "-b:a", "128k",
                output_video
            ])

            logger.info(f"Running FFmpeg command: {' '.join(cmd)}")

            # Run FFmpeg
            process = await asyncio.create_subprocess_exec(
                *cmd,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE
            )
            stdout, stderr = await process.communicate()

            if process.returncode != 0:
                logger.error(f"FFmpeg failed: {stderr.decode()}")
                raise Exception(f"FFmpeg processing failed: {stderr.decode()[:500]}")

            logger.info(f"Video composited successfully: {output_video}")

            # Move output to a persistent location
            final_output = tempfile.mktemp(suffix=".mp4", prefix="composited_")
            shutil.move(output_video, final_output)

            return final_output

        except Exception as e:
            logger.error(f"Video compositing failed: {e}")
            return None

        finally:
            # Cleanup temp files (except output)
            if logo_path and os.path.exists(logo_path):
                try:
                    os.remove(logo_path)
                except:
                    pass
            if os.path.exists(temp_dir):
                try:
                    shutil.rmtree(temp_dir)
                except:
                    pass

    def is_available(self) -> bool:
        """Check if video compositing is available (FFmpeg installed)."""
        return self.ffmpeg_path is not None


# Singleton instance
video_compositor = VideoCompositor()
