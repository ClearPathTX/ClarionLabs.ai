#!/usr/bin/env python3
"""
Test script to verify overlay controls are working correctly.
Tests the image compositor directly without going through the full API.
"""

import asyncio
import sys
import os

# Add the app directory to the path
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from app.services.image_compositor import image_compositor


async def test_overlay_controls():
    """Test the image compositor with various settings."""

    # Create a local test image instead of using a URL
    from PIL import Image
    import base64
    from io import BytesIO

    # Create a 1024x1024 blue gradient test image
    test_image = Image.new('RGB', (1024, 1024), color=(74, 144, 217))
    for y in range(1024):
        for x in range(1024):
            r = int(74 + (x / 1024) * 50)
            g = int(144 - (y / 1024) * 30)
            b = int(217 - (x / 1024) * 30)
            test_image.putpixel((x, y), (r, g, b))

    # Convert to base64 data URL
    buffer = BytesIO()
    test_image.save(buffer, format='PNG')
    buffer.seek(0)
    image_base64 = base64.b64encode(buffer.getvalue()).decode('utf-8')
    test_image_url = f"data:image/png;base64,{image_base64}"

    print("=" * 60)
    print("Testing Image Compositor with Custom Settings")
    print("=" * 60)

    # Test 1: Custom font sizes
    print("\nTest 1: Custom font sizes (headline=96, cta=60)")
    try:
        result = await image_compositor.composite_image(
            image_url=test_image_url,
            headline_text="Big Headline",
            cta_text="Big Button",
            headline_font_size=96,
            cta_font_size=60,
            font_family="default",
        )
        print(f"  ✓ Success! Output size: {len(result)} bytes")
        # Save to file for inspection
        with open("/tmp/test_overlay_fontsize.png", "wb") as f:
            f.write(result)
        print("  ✓ Saved to /tmp/test_overlay_fontsize.png")
    except Exception as e:
        print(f"  ✗ Failed: {e}")

    # Test 2: Custom CTA button color and padding
    print("\nTest 2: Custom CTA button color (#FF5733) and padding (35)")
    try:
        result = await image_compositor.composite_image(
            image_url=test_image_url,
            headline_text="Test Headline",
            cta_text="Custom Button",
            cta_bg_color="#FF5733",
            cta_padding=35,
        )
        print(f"  ✓ Success! Output size: {len(result)} bytes")
        with open("/tmp/test_overlay_ctacolor.png", "wb") as f:
            f.write(result)
        print("  ✓ Saved to /tmp/test_overlay_ctacolor.png")
    except Exception as e:
        print(f"  ✗ Failed: {e}")

    # Test 3: Logo positioning (bottom-left)
    print("\nTest 3: Logo position (bottom-left)")
    # Create a simple base64 logo (1x1 red pixel PNG)
    import base64
    # Minimal 8x8 red PNG
    red_png = b'\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x08\x00\x00\x00\x08\x08\x02\x00\x00\x00Km)\xdc\x00\x00\x00\x1dIDATx\x9cc\xfc\xcf\xc0\xf0\x1f\x03\x03C\x03\x03\x03\x83\x91\x81\xe1\xff\xff\xff\x03\x00\x1e\xf6\x03\xfe\xd3\xf1\x9d\x11\x00\x00\x00\x00IEND\xaeB`\x82'
    logo_base64 = base64.b64encode(red_png).decode('utf-8')
    try:
        result = await image_compositor.composite_image(
            image_url=test_image_url,
            headline_text="Test with Logo",
            logo_base64=logo_base64,
            logo_position="bottom-left",
            logo_max_height=100,
        )
        print(f"  ✓ Success! Output size: {len(result)} bytes")
        with open("/tmp/test_overlay_logopos.png", "wb") as f:
            f.write(result)
        print("  ✓ Saved to /tmp/test_overlay_logopos.png")
    except Exception as e:
        print(f"  ✗ Failed: {e}")

    # Test 4: All custom settings combined
    print("\nTest 4: All custom settings combined")
    try:
        result = await image_compositor.composite_image(
            image_url=test_image_url,
            headline_text="Complete Test",
            cta_text="Purple Button",
            logo_base64=logo_base64,
            headline_font_size=80,
            cta_font_size=50,
            font_family="inter",  # Test custom font
            cta_bg_color="#9333EA",  # Purple
            cta_padding=30,
            logo_position="top-left",
            logo_max_height=80,
            text_shadow=True,
            text_outline=False,
        )
        print(f"  ✓ Success! Output size: {len(result)} bytes")
        with open("/tmp/test_overlay_combined.png", "wb") as f:
            f.write(result)
        print("  ✓ Saved to /tmp/test_overlay_combined.png")
    except Exception as e:
        print(f"  ✗ Failed: {e}")

    print("\n" + "=" * 60)
    print("Tests complete! Check /tmp/test_overlay_*.png files")
    print("=" * 60)


if __name__ == "__main__":
    asyncio.run(test_overlay_controls())
