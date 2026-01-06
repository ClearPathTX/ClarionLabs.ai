"""
Image Compositor Service

Adds text overlays and logos to generated images using Pillow.
Supports custom fonts, logo positioning, and advanced text styling.
"""

from PIL import Image, ImageDraw, ImageFont, ImageFilter
from io import BytesIO
import httpx
import base64
from typing import Optional, Tuple, Dict
from loguru import logger
import os


class ImageCompositor:
    """Service for compositing text and logos onto images."""

    # Default font settings - sized for 1024x1024 images
    # IMPORTANT: These need to be large for mobile-first Meta ads
    DEFAULT_FONT_SIZE_HEADLINE = 100  # Large headline for readability
    DEFAULT_FONT_SIZE_CTA = 60  # Larger CTA button text
    DEFAULT_PADDING = 50

    # Bundled font families
    FONT_FAMILIES = {
        "default": None,  # Use system font
        "inter": "Inter",
        "roboto": "Roboto",
        "montserrat": "Montserrat",
        "playfair": "PlayfairDisplay",
    }

    # Logo position options (9-point grid)
    LOGO_POSITIONS = [
        "top-left", "top-center", "top-right",
        "middle-left", "middle-center", "middle-right",
        "bottom-left", "bottom-center", "bottom-right"
    ]

    def __init__(self):
        self.fonts_dir = self._get_fonts_dir()
        self.system_font_path = self._get_system_font_path()
        self._font_cache: Dict[str, str] = {}
        self._init_font_cache()

    def _get_fonts_dir(self) -> str:
        """Get path to bundled fonts directory."""
        # Look for fonts relative to this file
        current_dir = os.path.dirname(os.path.abspath(__file__))
        fonts_dir = os.path.join(current_dir, "..", "assets", "fonts")
        return os.path.normpath(fonts_dir)

    def _get_system_font_path(self) -> Optional[str]:
        """Get path to a suitable system font file."""
        # Common font paths on different systems
        font_paths = [
            # Matplotlib bundled fonts (available in Docker containers with matplotlib)
            "/usr/local/lib/python3.11/site-packages/matplotlib/mpl-data/fonts/ttf/DejaVuSans-Bold.ttf",
            "/usr/local/lib/python3.11/site-packages/matplotlib/mpl-data/fonts/ttf/DejaVuSans.ttf",
            # Standard Linux paths
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
            # macOS
            "/System/Library/Fonts/Helvetica.ttc",
            "/System/Library/Fonts/SFNSDisplay.ttf",
            # Windows
            "C:\\Windows\\Fonts\\arial.ttf",
            # Alpine Linux
            "/usr/share/fonts/TTF/DejaVuSans-Bold.ttf",
        ]

        for path in font_paths:
            if os.path.exists(path):
                logger.info(f"Found system font: {path}")
                return path

        logger.warning("No system font found!")
        return None

    def _init_font_cache(self):
        """Initialize cache of available fonts."""
        if os.path.exists(self.fonts_dir):
            for font_id, font_name in self.FONT_FAMILIES.items():
                if font_name is None:
                    continue
                # Look for Bold variant first, then Regular
                for variant in ["Bold", "Regular"]:
                    font_file = f"{font_name}-{variant}.ttf"
                    font_path = os.path.join(self.fonts_dir, font_file)
                    if os.path.exists(font_path):
                        self._font_cache[font_id] = font_path
                        logger.debug(f"Found font: {font_id} -> {font_path}")
                        break

    def _get_font_path_for_family(self, family: str, bold: bool = True) -> Optional[str]:
        """Get the font path for a given family."""
        if family == "default" or family not in self.FONT_FAMILIES:
            return self.system_font_path

        font_name = self.FONT_FAMILIES.get(family)
        if font_name is None:
            return self.system_font_path

        # Try to get from cache first
        if family in self._font_cache:
            return self._font_cache[family]

        # Try to find the font file
        variant = "Bold" if bold else "Regular"
        font_file = f"{font_name}-{variant}.ttf"
        font_path = os.path.join(self.fonts_dir, font_file)

        if os.path.exists(font_path):
            return font_path

        # Fallback to system font
        return self.system_font_path

    def _get_font(self, size: int, family: str = "inter") -> ImageFont.FreeTypeFont:
        """Get a font at the specified size and family."""
        font_path = self._get_font_path_for_family(family)
        logger.info(f"_get_font called: size={size}, family={family}, font_path={font_path}")

        try:
            if font_path:
                font = ImageFont.truetype(font_path, size)
                logger.info(f"Successfully loaded font: {family} at size {size}")
                return font
        except Exception as e:
            logger.warning(f"Could not load font {family}: {e}")

        # Fallback to default font (smaller, but works)
        logger.warning(f"Using fallback default font for size {size}")
        return ImageFont.load_default()

    def _calculate_logo_position(
        self,
        position: str,
        image_width: int,
        image_height: int,
        logo_width: int,
        logo_height: int,
        padding: int = 30
    ) -> Tuple[int, int]:
        """Calculate logo position based on 9-point grid."""
        positions = {
            "top-left": (padding, padding),
            "top-center": ((image_width - logo_width) // 2, padding),
            "top-right": (image_width - logo_width - padding, padding),
            "middle-left": (padding, (image_height - logo_height) // 2),
            "middle-center": ((image_width - logo_width) // 2, (image_height - logo_height) // 2),
            "middle-right": (image_width - logo_width - padding, (image_height - logo_height) // 2),
            "bottom-left": (padding, image_height - logo_height - padding),
            "bottom-center": ((image_width - logo_width) // 2, image_height - logo_height - padding),
            "bottom-right": (image_width - logo_width - padding, image_height - logo_height - padding),
        }
        return positions.get(position, positions["top-right"])

    def _hex_to_rgb(self, hex_color: str) -> Tuple[int, int, int]:
        """Convert hex color to RGB tuple."""
        hex_color = hex_color.lstrip('#')
        return tuple(int(hex_color[i:i+2], 16) for i in (0, 2, 4))

    def _get_text_color(self, background_brightness: float) -> Tuple[int, int, int, int]:
        """Get appropriate text color based on background brightness."""
        # Use white text on dark backgrounds, dark text on light backgrounds
        if background_brightness < 128:
            return (255, 255, 255, 255)  # White
        return (30, 30, 30, 255)  # Dark gray

    def _calculate_background_brightness(self, image: Image.Image, region: Tuple[int, int, int, int]) -> float:
        """Calculate average brightness of a region."""
        try:
            cropped = image.crop(region)
            grayscale = cropped.convert('L')
            histogram = grayscale.histogram()
            pixels = sum(histogram)
            brightness = sum(i * w for i, w in enumerate(histogram)) / pixels if pixels > 0 else 128
            return brightness
        except Exception:
            return 128  # Default to mid-brightness

    def _draw_text_with_outline(
        self,
        draw: ImageDraw.ImageDraw,
        position: Tuple[int, int],
        text: str,
        font: ImageFont.FreeTypeFont,
        fill: Tuple[int, int, int, int],
        outline_color: Tuple[int, int, int, int] = (0, 0, 0, 255),
        outline_width: int = 3
    ):
        """Draw text with an outline for better visibility."""
        x, y = position
        # Draw outline by drawing text multiple times offset in all directions
        for dx in range(-outline_width, outline_width + 1):
            for dy in range(-outline_width, outline_width + 1):
                if dx != 0 or dy != 0:
                    draw.text((x + dx, y + dy), text, font=font, fill=outline_color)
        # Draw main text on top
        draw.text((x, y), text, font=font, fill=fill)

    def _draw_text_with_shadow(
        self,
        draw: ImageDraw.ImageDraw,
        position: Tuple[int, int],
        text: str,
        font: ImageFont.FreeTypeFont,
        fill: Tuple[int, int, int, int],
        shadow_color: Tuple[int, int, int, int] = (0, 0, 0, 200),
        shadow_offset: int = 4,
        shadow_enabled: bool = True
    ):
        """Draw text with a drop shadow for better visibility."""
        x, y = position
        if shadow_enabled:
            # Draw multiple shadow layers for stronger effect
            for offset in range(shadow_offset, 0, -1):
                alpha = int(200 * (offset / shadow_offset))
                draw.text((x + offset, y + offset), text, font=font, fill=(0, 0, 0, alpha))
        # Draw main text
        draw.text((x, y), text, font=font, fill=fill)

    def _draw_text_styled(
        self,
        draw: ImageDraw.ImageDraw,
        position: Tuple[int, int],
        text: str,
        font: ImageFont.FreeTypeFont,
        fill: Tuple[int, int, int, int],
        shadow_enabled: bool = True,
        outline_enabled: bool = False,
        outline_color: str = "#000000"
    ):
        """Draw text with optional shadow and/or outline."""
        if outline_enabled:
            outline_rgb = self._hex_to_rgb(outline_color)
            outline_rgba = (*outline_rgb, 255)
            self._draw_text_with_outline(draw, position, text, font, fill, outline_rgba)
        elif shadow_enabled:
            self._draw_text_with_shadow(draw, position, text, font, fill)
        else:
            draw.text(position, text, font=font, fill=fill)

    def _draw_text_with_background(
        self,
        image: Image.Image,
        draw: ImageDraw.ImageDraw,
        position: Tuple[int, int],
        text: str,
        font: ImageFont.FreeTypeFont,
        text_color: Tuple[int, int, int, int],
        bg_color: Tuple[int, int, int, int],
        padding: int = 15,
        border_radius: int = 10
    ):
        """Draw text with a semi-transparent background box."""
        x, y = position
        bbox = draw.textbbox((x, y), text, font=font)

        # Create background rectangle with padding
        bg_left = bbox[0] - padding
        bg_top = bbox[1] - padding // 2
        bg_right = bbox[2] + padding
        bg_bottom = bbox[3] + padding // 2

        # Draw rounded rectangle background
        draw.rounded_rectangle(
            [bg_left, bg_top, bg_right, bg_bottom],
            radius=border_radius,
            fill=bg_color
        )

        # Draw text
        draw.text((x, y), text, font=font, fill=text_color)

    async def download_image(self, url: str) -> Image.Image:
        """Download an image from URL or decode from data URL and return as PIL Image."""
        # Check if it's a data URL (base64 encoded)
        if url.startswith("data:"):
            logger.info("Loading image from data URL (base64)")
            # Extract base64 data from data URL
            # Format: data:image/png;base64,<base64_data>
            if "," in url:
                base64_data = url.split(",", 1)[1]
                image_data = base64.b64decode(base64_data)
                return Image.open(BytesIO(image_data)).convert('RGBA')
            else:
                raise ValueError("Invalid data URL format")

        # Otherwise download from HTTP URL
        async with httpx.AsyncClient() as client:
            response = await client.get(url, timeout=30.0)
            response.raise_for_status()
            return Image.open(BytesIO(response.content)).convert('RGBA')

    def decode_base64_image(self, base64_data: str) -> Image.Image:
        """Decode a base64 image string to PIL Image."""
        # Remove data URL prefix if present
        if ',' in base64_data:
            base64_data = base64_data.split(',')[1]

        image_data = base64.b64decode(base64_data)
        return Image.open(BytesIO(image_data)).convert('RGBA')

    async def composite_image(
        self,
        image_url: str,
        headline_text: Optional[str] = None,
        cta_text: Optional[str] = None,
        logo_base64: Optional[str] = None,
        text_position: str = "bottom",  # top, center, bottom
        text_alignment: str = "center",  # left, center, right
        primary_color: str = "#06b6d4",  # For CTA background
        accent_color: str = "#22d3ee",
        headline_color: Optional[str] = None,  # Custom headline color (None = auto based on background)
        cta_text_color: str = "#FFFFFF",  # CTA button text color
        # New font options
        headline_font_size: int = 72,
        cta_font_size: int = 42,
        font_family: str = "inter",
        # New text styling options
        text_shadow: bool = True,
        text_outline: bool = False,
        text_outline_color: str = "#000000",
        # CTA button styling
        cta_bg_color: str = "#06b6d4",
        cta_padding: int = 20,
        # New logo positioning
        logo_position: str = "top-right",
        logo_max_height: int = 120
    ) -> bytes:
        """
        Composite text overlays and logo onto an image.

        Args:
            image_url: URL of the base image
            headline_text: Main headline/hook text
            cta_text: Call-to-action button text
            logo_base64: Base64-encoded logo image
            text_position: Vertical position (top, center, bottom)
            text_alignment: Horizontal alignment (left, center, right)
            primary_color: Primary brand color for CTA background
            accent_color: Accent color
            headline_color: Custom headline text color (hex). None = auto-detect based on background
            cta_text_color: CTA button text color (hex)
            headline_font_size: Font size for headline text (24-120px)
            cta_font_size: Font size for CTA text (16-80px)
            font_family: Font family (default, inter, roboto, montserrat, playfair)
            text_shadow: Enable text shadow effect
            text_outline: Enable text outline effect
            text_outline_color: Color for text outline (hex)
            logo_position: Logo position on 9-point grid
            logo_max_height: Maximum logo height in pixels

        Returns:
            PNG image bytes with overlays applied
        """
        # Log all parameters for debugging
        logger.info(f"=== COMPOSITE_IMAGE CALLED ===")
        logger.info(f"headline_text={headline_text}, cta_text={cta_text}")
        logger.info(f"headline_font_size={headline_font_size}, cta_font_size={cta_font_size}")
        logger.info(f"font_family={font_family}")
        logger.info(f"text_shadow={text_shadow}, text_outline={text_outline}")
        logger.info(f"cta_bg_color={cta_bg_color}, cta_padding={cta_padding}")
        logger.info(f"logo_position={logo_position}, logo_max_height={logo_max_height}")
        logger.info(f"has_logo={bool(logo_base64)}")

        # Download base image
        base_image = await self.download_image(image_url)
        width, height = base_image.size

        # Create a copy to work with
        result = base_image.copy()
        draw = ImageDraw.Draw(result, 'RGBA')

        # Calculate vertical position
        if text_position == "top":
            y_start = self.DEFAULT_PADDING
        elif text_position == "center":
            y_start = height // 2 - 60
        else:  # bottom
            y_start = height - self.DEFAULT_PADDING - 150

        # Calculate horizontal position
        if text_alignment == "left":
            x_base = self.DEFAULT_PADDING
        elif text_alignment == "right":
            x_base = width - self.DEFAULT_PADDING
        else:  # center
            x_base = width // 2

        current_y = y_start

        # Add headline text
        if headline_text:
            # Auto-scale font size if text is too wide for the image
            max_text_width = width - (self.DEFAULT_PADDING * 2)  # Leave padding on both sides
            current_font_size = headline_font_size

            headline_font = self._get_font(current_font_size, font_family)
            bbox = draw.textbbox((0, 0), headline_text, font=headline_font)
            text_width = bbox[2] - bbox[0]

            # Scale down font if text is too wide (minimum 40px)
            while text_width > max_text_width and current_font_size > 40:
                current_font_size -= 5
                headline_font = self._get_font(current_font_size, font_family)
                bbox = draw.textbbox((0, 0), headline_text, font=headline_font)
                text_width = bbox[2] - bbox[0]
                logger.info(f"Auto-scaled headline font from {headline_font_size} to {current_font_size}px (width: {text_width})")

            # Calculate x position based on alignment
            if text_alignment == "left":
                text_x = x_base
            elif text_alignment == "right":
                text_x = x_base - text_width
            else:  # center
                text_x = x_base - text_width // 2

            # Determine text color - use custom color if provided, otherwise auto-detect
            if headline_color:
                headline_rgb = self._hex_to_rgb(headline_color)
                text_color = (*headline_rgb, 255)
            else:
                # Auto-detect based on background brightness
                region = (
                    max(0, text_x - 10),
                    max(0, current_y - 10),
                    min(width, text_x + text_width + 10),
                    min(height, current_y + headline_font_size + 10)
                )
                brightness = self._calculate_background_brightness(base_image, region)
                text_color = self._get_text_color(brightness)

            # Draw headline with styling (shadow or outline)
            self._draw_text_styled(
                draw,
                (text_x, current_y),
                headline_text,
                headline_font,
                text_color,
                shadow_enabled=text_shadow,
                outline_enabled=text_outline,
                outline_color=text_outline_color
            )

            current_y += headline_font_size + 20

        # Add CTA button
        if cta_text:
            cta_font = self._get_font(cta_font_size, font_family)

            # Get text size
            bbox = draw.textbbox((0, 0), cta_text, font=cta_font)
            text_width = bbox[2] - bbox[0]

            # Calculate x position
            if text_alignment == "left":
                text_x = x_base
            elif text_alignment == "right":
                text_x = x_base - text_width - 30  # Account for padding
            else:  # center
                text_x = x_base - text_width // 2

            # Draw CTA with colored background (using cta_bg_color instead of primary_color)
            cta_bg_rgb = self._hex_to_rgb(cta_bg_color)
            bg_color = (*cta_bg_rgb, 230)  # Semi-transparent

            # CTA text color (customizable)
            cta_rgb = self._hex_to_rgb(cta_text_color)
            cta_text_rgba = (*cta_rgb, 255)

            self._draw_text_with_background(
                result,
                draw,
                (text_x, current_y),
                cta_text,
                cta_font,
                text_color=cta_text_rgba,
                bg_color=bg_color,
                padding=cta_padding,
                border_radius=8
            )

            current_y += cta_font_size + 40

        # Add logo
        if logo_base64:
            try:
                logger.info(f"Processing logo, base64 length: {len(logo_base64)}")
                logo = self.decode_base64_image(logo_base64)
                logger.info(f"Logo decoded: {logo.size}, mode: {logo.mode}")

                # Resize logo to reasonable size (customizable max height)
                logo_ratio = logo.width / logo.height
                new_height = min(logo.height, logo_max_height)
                new_width = int(new_height * logo_ratio)
                logo = logo.resize((new_width, new_height), Image.Resampling.LANCZOS)
                logger.info(f"Logo resized to: {new_width}x{new_height}")

                # Calculate logo position based on 9-point grid
                logo_x, logo_y = self._calculate_logo_position(
                    logo_position, width, height, new_width, new_height
                )
                logger.info(f"Logo position '{logo_position}' calculated as: ({logo_x}, {logo_y})")

                # Paste logo with alpha channel if available
                if logo.mode == 'RGBA':
                    result.paste(logo, (logo_x, logo_y), logo)
                else:
                    result.paste(logo, (logo_x, logo_y))
                logger.info(f"Logo pasted at position: ({logo_x}, {logo_y})")

            except Exception as e:
                logger.error(f"Failed to add logo: {e}", exc_info=True)

        # Convert to RGB and save as PNG
        if result.mode == 'RGBA':
            # Create white background for transparency
            background = Image.new('RGB', result.size, (255, 255, 255))
            background.paste(result, mask=result.split()[3])
            result = background

        # Save to bytes
        output = BytesIO()
        result.save(output, format='PNG', quality=95)
        output.seek(0)

        return output.getvalue()


# Singleton instance
image_compositor = ImageCompositor()
