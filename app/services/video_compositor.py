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
        """Download video from URL to local path, or copy if it's already a local file."""
        try:
            # Check if it's a local file path (from Veo base64 save)
            if url and os.path.isfile(url):
                logger.info(f"Copying local video file: {url} -> {output_path}")
                shutil.copy2(url, output_path)
                logger.info(f"Copied video to {output_path} ({os.path.getsize(output_path)} bytes)")
                return True

            # Download from HTTP URL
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
            # Detect file type from data URL prefix
            extension = '.png'  # default
            if logo_base64.startswith('data:'):
                if 'image/jpeg' in logo_base64 or 'image/jpg' in logo_base64:
                    extension = '.jpg'
                elif 'image/webp' in logo_base64:
                    extension = '.webp'
                elif 'image/gif' in logo_base64:
                    extension = '.gif'
                # else keep .png

            # Remove data URL prefix if present
            if ',' in logo_base64:
                logo_base64 = logo_base64.split(',')[1]

            logo_data = base64.b64decode(logo_base64)

            # Create temp file with correct extension
            fd, temp_path = tempfile.mkstemp(suffix=extension)
            with os.fdopen(fd, 'wb') as f:
                f.write(logo_data)

            logger.info(f"Saved logo to temp file: {temp_path} (detected type: {extension})")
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
        logo_scale: float = 0.15,
        logo_opacity: float = 1.0,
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
            logger.info(f"=== COMPOSITE VIDEO START ===")
            logger.info(f"video_url: {video_url}")
            logger.info(f"has_headline: {bool(headline_text)}, has_cta: {bool(cta_text)}, has_logo: {bool(logo_base64)}")
            logger.info(f"logo_position: {logo_position}, logo_max_height: {logo_max_height}")

            logger.info(f"Downloading video from: {video_url[:80]}...")
            if not await self.download_video(video_url, input_video):
                raise Exception("Failed to download source video")

            logger.info(f"Video downloaded successfully to: {input_video}")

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
            logger.info(f"Logo base64 length: {len(logo_base64) if logo_base64 else 0}")
            if logo_base64:
                logo_path = self._save_logo_to_temp(logo_base64)
                if logo_path:
                    logger.info(f"Logo saved to temp file: {logo_path}, exists: {os.path.exists(logo_path)}")
                    logger.info(f"Logo prepared for overlay at position: {logo_position}")
                else:
                    logger.error("Failed to save logo to temp file!")

            # Build FFmpeg command
            filter_complex = ",".join(filters) if filters else None

            cmd = [self.ffmpeg_path, "-y"]

            # Input video
            cmd.extend(["-i", input_video])

            # Input logo if present
            if logo_path and os.path.exists(logo_path):
                cmd.extend(["-i", logo_path])

            # Build filter complex
            logger.info(f"Building filter complex: logo_path={logo_path}, filter_complex={bool(filter_complex)}")
            if logo_path and os.path.exists(logo_path):
                # Get video width for scale calculation
                video_width = await self._get_video_width(input_video)
                if not video_width:
                    video_width = 1920  # Default fallback

                # Calculate target logo width as percentage of video width
                target_logo_width = int(video_width * logo_scale)
                logger.info(f"Video width: {video_width}, Logo scale: {logo_scale}, Target logo width: {target_logo_width}px")

                # Scale logo and overlay, then apply text filters
                logo_pos = self.LOGO_POSITIONS.get(logo_position, self.LOGO_POSITIONS["top-right"])[0]

                # Build logo scale filter with opacity support
                logo_scale_filter = f"[1:v]scale={target_logo_width}:-1"
                if logo_opacity < 1.0:
                    logo_scale_filter += f",format=rgba,colorchannelmixer=aa={logo_opacity}"
                logo_scale_filter += "[logo]"

                logo_filter = f"{logo_scale_filter};[0:v][logo]{logo_pos}[with_logo]"
                logger.info(f"Logo filter: {logo_filter}")

                if filter_complex:
                    # Chain text filters after logo overlay
                    # Text filters use simple filter syntax, so we apply them to [with_logo] stream
                    # Give the final output a label so we can map it properly
                    full_filter = f"{logo_filter};[with_logo]{filter_complex}[final]"
                    cmd.extend(["-filter_complex", full_filter, "-map", "[final]", "-map", "0:a?"])
                    logger.info("Applied logo + text filters")
                else:
                    cmd.extend(["-filter_complex", logo_filter, "-map", "[with_logo]", "-map", "0:a?"])
                    logger.info("Applied logo-only filter")
            elif filter_complex:
                cmd.extend(["-vf", filter_complex])
                logger.info("Applied text-only filters")
            else:
                logger.warning("No filters to apply - video will be passed through unchanged")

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
            logger.info(f"Output file size: {os.path.getsize(output_video)} bytes")

            # Move output to a persistent location
            final_output = tempfile.mktemp(suffix=".mp4", prefix="composited_")
            shutil.move(output_video, final_output)

            logger.info(f"=== COMPOSITE VIDEO COMPLETE: {final_output} ===")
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

    async def trim_video(
        self,
        video_path: str,
        start_seconds: float = 0,
        end_seconds: float = None,
        duration_seconds: float = None,
    ) -> Optional[str]:
        """
        Trim video to a specific segment.

        Args:
            video_path: Path to input video (local file)
            start_seconds: Start time in seconds
            end_seconds: End time in seconds (optional, use duration_seconds instead)
            duration_seconds: Duration from start (optional, use end_seconds instead)

        Returns:
            Path to trimmed video, or None if failed
        """
        if not self.ffmpeg_path:
            logger.warning("FFmpeg not available - cannot trim video")
            return None

        output_path = tempfile.mktemp(suffix=".mp4", prefix="trimmed_")

        cmd = [self.ffmpeg_path, "-y", "-i", video_path]

        # Start time
        if start_seconds > 0:
            cmd.extend(["-ss", str(start_seconds)])

        # End time or duration
        if duration_seconds:
            cmd.extend(["-t", str(duration_seconds)])
        elif end_seconds:
            cmd.extend(["-to", str(end_seconds - start_seconds)])

        # Use copy for speed (no re-encoding)
        cmd.extend(["-c", "copy", output_path])

        try:
            logger.info(f"Trimming video: start={start_seconds}s, duration={duration_seconds or end_seconds}s")

            process = await asyncio.create_subprocess_exec(
                *cmd,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE
            )
            stdout, stderr = await process.communicate()

            if process.returncode != 0:
                logger.error(f"FFmpeg trim failed: {stderr.decode()}")
                return None

            logger.info(f"Video trimmed successfully: {output_path}")
            return output_path

        except Exception as e:
            logger.error(f"Video trimming failed: {e}")
            return None

    async def add_logo_only(
        self,
        video_path: str,
        logo_base64: str,
        logo_position: str = "bottom-right",
        logo_scale: float = 0.15,
        logo_opacity: float = 1.0,
        margin: int = 30,
    ) -> Optional[str]:
        """
        Add logo to video without any text overlays.

        Args:
            video_path: Path to input video (local file)
            logo_base64: Base64-encoded logo image
            logo_position: Position (top-left, top-center, top-right,
                          middle-left, middle-center, middle-right,
                          bottom-left, bottom-center, bottom-right)
            logo_scale: Scale relative to video width (0.1 = 10% of video width)
            logo_opacity: Logo opacity (0.0 to 1.0)
            margin: Margin from edges in pixels

        Returns:
            Path to video with logo, or None if failed
        """
        if not self.ffmpeg_path:
            logger.warning("FFmpeg not available - cannot add logo")
            return None

        logo_path = self._save_logo_to_temp(logo_base64)
        if not logo_path:
            return None

        output_path = tempfile.mktemp(suffix=".mp4", prefix="logo_")

        # Position calculations with custom margin
        position_map = {
            "top-left": f"overlay={margin}:{margin}",
            "top-center": f"overlay=(W-w)/2:{margin}",
            "top-right": f"overlay=W-w-{margin}:{margin}",
            "middle-left": f"overlay={margin}:(H-h)/2",
            "middle-center": f"overlay=(W-w)/2:(H-h)/2",
            "middle-right": f"overlay=W-w-{margin}:(H-h)/2",
            "bottom-left": f"overlay={margin}:H-h-{margin}",
            "bottom-center": f"overlay=(W-w)/2:H-h-{margin}",
            "bottom-right": f"overlay=W-w-{margin}:H-h-{margin}",
        }

        overlay_pos = position_map.get(logo_position, position_map["bottom-right"])

        # Get video dimensions to calculate logo size relative to video width
        video_width = await self._get_video_width(video_path)
        if not video_width:
            video_width = 1920  # Default fallback

        # Calculate target logo width as percentage of video width
        target_logo_width = int(video_width * logo_scale)
        logger.info(f"Video width: {video_width}, Logo scale: {logo_scale}, Target logo width: {target_logo_width}px")

        # Build filter: scale logo to calculated width (maintaining aspect ratio with -1)
        scale_filter = f"[1:v]scale={target_logo_width}:-1"

        if logo_opacity < 1.0:
            scale_filter += f",format=rgba,colorchannelmixer=aa={logo_opacity}"

        scale_filter += "[logo]"

        filter_complex = f"{scale_filter};[0:v][logo]{overlay_pos}"

        cmd = [
            self.ffmpeg_path, "-y",
            "-i", video_path,
            "-i", logo_path,
            "-filter_complex", filter_complex,
            "-c:a", "copy",
            output_path
        ]

        try:
            logger.info(f"Adding logo at {logo_position} with scale={logo_scale}, opacity={logo_opacity}")

            process = await asyncio.create_subprocess_exec(
                *cmd,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE
            )
            stdout, stderr = await process.communicate()

            if process.returncode != 0:
                logger.error(f"FFmpeg logo overlay failed: {stderr.decode()}")
                return None

            logger.info(f"Logo added successfully: {output_path}")
            return output_path

        except Exception as e:
            logger.error(f"Logo overlay failed: {e}")
            return None

        finally:
            if logo_path and os.path.exists(logo_path):
                try:
                    os.remove(logo_path)
                except:
                    pass

    async def _get_video_width(self, video_path: str) -> Optional[int]:
        """Get video width in pixels using ffprobe."""
        if not self.ffmpeg_path:
            return None

        ffprobe = self.ffmpeg_path.replace("ffmpeg", "ffprobe")
        cmd = [
            ffprobe, "-v", "error",
            "-select_streams", "v:0",
            "-show_entries", "stream=width",
            "-of", "default=noprint_wrappers=1:nokey=1",
            video_path
        ]

        try:
            process = await asyncio.create_subprocess_exec(
                *cmd,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE
            )
            stdout, stderr = await process.communicate()

            if process.returncode == 0:
                width = int(stdout.decode().strip())
                logger.info(f"Detected video width: {width}px")
                return width
        except Exception as e:
            logger.error(f"Failed to get video width: {e}")

        return None

    async def get_video_duration(self, video_path: str) -> Optional[float]:
        """Get video duration in seconds."""
        if not self.ffmpeg_path:
            return None

        ffprobe = self.ffmpeg_path.replace("ffmpeg", "ffprobe")
        cmd = [
            ffprobe, "-v", "error",
            "-show_entries", "format=duration",
            "-of", "default=noprint_wrappers=1:nokey=1",
            video_path
        ]

        try:
            process = await asyncio.create_subprocess_exec(
                *cmd,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE
            )
            stdout, stderr = await process.communicate()

            if process.returncode == 0:
                return float(stdout.decode().strip())
        except Exception as e:
            logger.error(f"Failed to get video duration: {e}")

        return None

    # ---- Text Slide Generation (Pillow) ----

    @staticmethod
    def generate_text_slide(
        text: str,
        width: int = 1080,
        height: int = 1920,
        bg_colors: tuple[str, str] = ("#0f172a", "#1e293b"),
        text_color: str = "#ffffff",
        font_size: int = 64,
        subtitle: str | None = None,
    ) -> str:
        """
        Generate an image with centered text on a gradient background.

        Returns path to a temporary PNG file.
        """
        from PIL import Image, ImageDraw, ImageFont
        import math

        img = Image.new("RGB", (width, height))
        draw = ImageDraw.Draw(img)

        # Simple vertical gradient
        c1 = tuple(int(bg_colors[0].lstrip("#")[i:i+2], 16) for i in (0, 2, 4))
        c2 = tuple(int(bg_colors[1].lstrip("#")[i:i+2], 16) for i in (0, 2, 4))
        for y in range(height):
            r = int(c1[0] + (c2[0] - c1[0]) * y / height)
            g = int(c1[1] + (c2[1] - c1[1]) * y / height)
            b = int(c1[2] + (c2[2] - c1[2]) * y / height)
            draw.line([(0, y), (width, y)], fill=(r, g, b))

        # Find a usable font
        font = None
        for path in [
            os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "assets", "fonts", "Inter-Bold.ttf"),
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        ]:
            p = os.path.normpath(path)
            if os.path.exists(p):
                font = ImageFont.truetype(p, font_size)
                break
        if font is None:
            font = ImageFont.load_default()

        # Word-wrap text
        max_w = int(width * 0.8)
        words = text.split()
        lines: list[str] = []
        current = ""
        for w in words:
            test = f"{current} {w}".strip()
            bbox = draw.textbbox((0, 0), test, font=font)
            if bbox[2] - bbox[0] > max_w and current:
                lines.append(current)
                current = w
            else:
                current = test
        if current:
            lines.append(current)

        # Draw centered text
        line_height = font_size * 1.3
        total_h = line_height * len(lines)
        start_y = (height - total_h) / 2

        for i, line in enumerate(lines):
            bbox = draw.textbbox((0, 0), line, font=font)
            tw = bbox[2] - bbox[0]
            x = (width - tw) / 2
            y = start_y + i * line_height
            # Shadow
            draw.text((x + 2, y + 2), line, fill="#00000080", font=font)
            draw.text((x, y), line, fill=text_color, font=font)

        # Optional subtitle
        if subtitle:
            sub_font_size = max(24, font_size // 2)
            sub_font = None
            for path in [
                os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "assets", "fonts", "Inter-Bold.ttf"),
                "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
            ]:
                p = os.path.normpath(path)
                if os.path.exists(p):
                    sub_font = ImageFont.truetype(p, sub_font_size)
                    break
            if sub_font is None:
                sub_font = ImageFont.load_default()
            bbox = draw.textbbox((0, 0), subtitle, font=sub_font)
            sw = bbox[2] - bbox[0]
            draw.text(((width - sw) / 2, start_y + total_h + 30), subtitle, fill="#94a3b8", font=sub_font)

        out_path = tempfile.mktemp(suffix=".png", prefix="text_slide_")
        img.save(out_path, "PNG")
        logger.info(f"Generated text slide: {out_path} ({width}x{height})")
        return out_path

    # ---- Audio merge onto video ----

    async def merge_audio(self, video_path: str, audio_path: str) -> Optional[str]:
        """Merge an audio file onto a video, truncating audio to video length."""
        if not self.ffmpeg_path:
            return None

        output = tempfile.mktemp(suffix=".mp4", prefix="montage_audio_")
        cmd = [
            self.ffmpeg_path, "-y",
            "-i", video_path,
            "-i", audio_path,
            "-c:v", "copy",
            "-c:a", "aac", "-b:a", "128k",
            "-shortest",
            "-movflags", "+faststart",
            output,
        ]
        try:
            process = await asyncio.create_subprocess_exec(
                *cmd, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE
            )
            _, stderr = await process.communicate()
            if process.returncode != 0:
                logger.error(f"Audio merge failed: {stderr.decode()[-500:]}")
                return None
            logger.info(f"Merged audio into montage: {output}")
            return output
        except Exception as e:
            logger.error(f"Audio merge error: {e}")
            return None

    # ---- Image Montage → Video ----

    MONTAGE_TRANSITIONS = [
        "fade", "fadeblack", "fadewhite", "dissolve",
        "wipeleft", "wiperight", "slideright", "slideleft",
        "circlecrop", "circleopen", "radial", "smoothleft",
        "smoothright", "zoomin",
    ]

    async def create_montage(
        self,
        image_paths: list[str],
        duration_per_image: float = 3.0,
        transition: str = "fade",
        transition_duration: float = 0.5,
        width: int = 1080,
        height: int = 1920,
        fps: int = 30,
        ken_burns: bool = True,
    ) -> Optional[str]:
        """
        Create a video montage from a list of local image files.

        Uses FFmpeg zoompan for Ken Burns effect and xfade for transitions.

        Args:
            image_paths: List of local image file paths (min 2).
            duration_per_image: Seconds each image is shown.
            transition: xfade transition name (see MONTAGE_TRANSITIONS).
            transition_duration: Seconds for each transition.
            width/height: Output resolution.
            fps: Frames per second.
            ken_burns: Apply subtle zoom/pan effect per image.

        Returns:
            Path to the output .mp4 file, or None on failure.
        """
        if not self.ffmpeg_path:
            logger.error("FFmpeg not available — cannot create montage")
            return None

        n = len(image_paths)
        if n < 2:
            logger.error("Montage requires at least 2 images")
            return None

        if transition not in self.MONTAGE_TRANSITIONS:
            transition = "fade"

        transition_duration = min(transition_duration, duration_per_image - 0.1)
        frames_per_image = int(fps * duration_per_image)
        output_path = tempfile.mktemp(suffix=".mp4", prefix="montage_")

        try:
            # --- Build FFmpeg command ---
            # Use -loop 1 -t <dur> per image so each becomes a clean static clip.
            # This avoids zoompan entirely — the xfade transitions provide the motion.
            inputs: list[str] = []
            for img in image_paths:
                inputs += ["-loop", "1", "-t", str(duration_per_image), "-i", img]

            # Build filter_complex
            filter_parts: list[str] = []

            for i in range(n):
                # Scale to fit, pad to exact resolution, ensure yuv420p
                base = (
                    f"[{i}:v]scale={width}:{height}:"
                    f"force_original_aspect_ratio=decrease,"
                    f"pad={width}:{height}:-1:-1:color=black,"
                    f"setsar=1,format=yuv420p[v{i}]"
                )

                filter_parts.append(base)

            # Chain xfade transitions
            if n == 1:
                final_label = "v0"
            else:
                cumulative = duration_per_image
                prev_label = "v0"
                for i in range(1, n):
                    offset = round(cumulative - transition_duration, 4)
                    out_label = f"x{i}" if i < n - 1 else "final"
                    filter_parts.append(
                        f"[{prev_label}][v{i}]xfade=transition={transition}:"
                        f"duration={transition_duration}:offset={offset}[{out_label}]"
                    )
                    cumulative += duration_per_image - transition_duration
                    prev_label = out_label
                final_label = "final"

            filter_complex = ";\n".join(filter_parts)

            cmd = [
                self.ffmpeg_path, "-y",
                *inputs,
                "-filter_complex", filter_complex,
                "-map", f"[{final_label}]",
                "-c:v", "libx264", "-preset", "fast", "-crf", "23",
                "-pix_fmt", "yuv420p",
                "-movflags", "+faststart",
                output_path,
            ]

            logger.info(f"Running montage FFmpeg with {n} images, {transition} transitions, {duration_per_image}s/img")
            logger.debug(f"FFmpeg filter_complex:\n{filter_complex}")

            process = await asyncio.create_subprocess_exec(
                *cmd,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
            stdout, stderr = await process.communicate()

            if process.returncode != 0:
                logger.error(f"Montage FFmpeg failed (rc={process.returncode}):\n{stderr.decode()[-2000:]}")
                return None

            if os.path.exists(output_path):
                size = os.path.getsize(output_path)
                logger.info(f"Montage created: {output_path} ({size} bytes)")
                return output_path

            logger.error("Montage output file not found after FFmpeg")
            return None

        except Exception as e:
            logger.error(f"Montage creation failed: {e}")
            if os.path.exists(output_path):
                try:
                    os.remove(output_path)
                except Exception:
                    pass
            return None

    def is_available(self) -> bool:
        """Check if video compositing is available (FFmpeg installed)."""
        return self.ffmpeg_path is not None


# Singleton instance
video_compositor = VideoCompositor()
