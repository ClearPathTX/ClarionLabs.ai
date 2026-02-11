"""
Website Builder Code Generation API - Preview and Next.js project generation

Endpoints and functions for generating:
- Live HTML preview of pages
- Full Next.js project export (ZIP)
- Individual section HTML rendering
"""
import io
import zipfile
from typing import Dict, Optional

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import HTMLResponse, StreamingResponse
from loguru import logger
from sqlalchemy.orm import Session

from app.core.security import get_current_clearpath_employee, decode_access_token
from app.db.session import get_db
from app.models.sqlalchemy_models import User, Website, WebsitePage
from app.core.tenant import TenantContext, get_tenant_context, org_query, apply_org_filter

router = APIRouter(tags=["Website Builder - Code Generation"])


# =============================================================================
# PREVIEW ENDPOINTS
# =============================================================================

@router.post("/{website_id}/pages/{page_id}/preview")
async def generate_page_preview(
    website_id: int,
    page_id: int,
    current_user: User = Depends(get_current_clearpath_employee),
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context)
):
    """
    Generate a preview HTML for a page.

    Returns self-contained HTML that can be rendered in an iframe.
    Uses Tailwind CDN and inline styles for portability.
    """
    website = db.query(Website).filter(
        Website.id == website_id,
        Website.user_id == current_user.id
    ).first()

    if not website:
        raise HTTPException(status_code=404, detail="Website not found")

    page = db.query(WebsitePage).filter(
        WebsitePage.id == page_id,
        WebsitePage.website_id == website_id
    ).first()

    if not page:
        raise HTTPException(status_code=404, detail="Page not found")

    # Build the preview HTML without LLM for now (faster, more predictable)
    preview_html = _generate_static_preview(page, website.theme_config or {})

    return {"html": preview_html}


@router.get("/{website_id}/preview")
async def get_website_preview(
    website_id: int,
    token: Optional[str] = None,
    db: Session = Depends(get_db)
):
    """
    Generate a full website preview with navigation between pages.

    Returns HTML with all pages embedded and a navigation system.
    This is for local preview before deploying to GitHub/Vercel.

    Supports token via query param for opening in new browser tab.
    """
    # Get user from token query param (for new tab preview)
    user = None
    if token:
        try:
            payload = decode_access_token(token)
            user_id = payload.get("sub")
            if user_id:
                user = db.query(User).filter(User.id == user_id).first()
        except Exception:
            pass

    if not user:
        raise HTTPException(status_code=401, detail="Authentication required. Please include token parameter.")

    # Check role
    allowed_roles = ['clearpath_employee', 'admin']
    if hasattr(user, 'role') and user.role not in allowed_roles:
        raise HTTPException(status_code=403, detail="ClearPath employee access required")

    # Expire all objects in session to force fresh read from database
    db.expire_all()

    website = db.query(Website).filter(
        Website.id == website_id,
        Website.user_id == user.id
    ).first()

    if not website:
        raise HTTPException(status_code=404, detail="Website not found")

    # Force refresh to get latest data
    db.refresh(website)

    pages = db.query(WebsitePage).filter(
        WebsitePage.website_id == website_id
    ).order_by(WebsitePage.order).all()

    # Force refresh each page to get latest sections
    for page in pages:
        db.refresh(page)

    if not pages:
        raise HTTPException(status_code=404, detail="No pages found")

    theme_config = website.theme_config or {}
    primary_color = theme_config.get("primaryColor", "#84cc16")
    secondary_color = theme_config.get("secondaryColor", "#f59e0b")
    daisy_theme = theme_config.get("daisyTheme", "light")

    # Generate HTML for each page
    pages_data = []
    for page in pages:
        sections_html = []
        for section in (page.sections or []):
            section_html = _render_section_html(section, primary_color, secondary_color)
            sections_html.append(section_html)

        pages_data.append({
            "id": page.id,
            "name": page.name,
            "path": page.path,
            "show_in_nav": page.show_in_nav,
            "html": "\n".join(sections_html)
        })

    # Build pages container HTML
    pages_html = "\n".join([
        f'<div id="page-{p["path"].replace("/", "-")}" class="page-content" style="display: none;">{p["html"]}</div>'
        for p in pages_data
    ])

    first_page_path = pages_data[0]["path"] if pages_data else "/"

    preview_html = f'''<!DOCTYPE html>
<html lang="en" data-theme="{daisy_theme}">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>{website.name} - Preview</title>
    <link href="https://cdn.jsdelivr.net/npm/daisyui@4.12.14/dist/full.min.css" rel="stylesheet" type="text/css" />
    <script src="https://cdn.tailwindcss.com"></script>
    <link href="https://fonts.googleapis.com/css2?family=Crimson+Text:wght@400;600;700&family=Inter:wght@400;500;600;700&display=swap" rel="stylesheet">
    <style>
        body {{ font-family: 'Inter', sans-serif; }}
        h1, h2, h3, h4, h5, h6 {{ font-family: 'Crimson Text', serif; }}
        .nav-link.active {{
            background: linear-gradient(135deg, {primary_color}20, {secondary_color}20);
            color: {primary_color};
        }}
        @keyframes fadeIn {{ from {{ opacity: 0; }} to {{ opacity: 1; }} }}
        @keyframes slideUp {{ from {{ transform: translateY(20px); opacity: 0; }} to {{ transform: translateY(0); opacity: 1; }} }}
        .animate-fade-in {{ animation: fadeIn 0.5s ease-out forwards; }}
        .animate-slide-up {{ animation: slideUp 0.5s ease-out forwards; }}
        .hover-lift {{ transition: transform 0.3s ease, box-shadow 0.3s ease; }}
        .hover-lift:hover {{ transform: translateY(-4px); box-shadow: 0 10px 25px -5px rgba(0, 0, 0, 0.3); }}
    </style>
</head>
<body class="bg-base-100 text-base-content min-h-screen">
    <div class="fixed top-0 left-0 right-0 z-50 bg-gradient-to-r from-[{primary_color}] to-[{secondary_color}] text-black py-1 px-4 text-center text-xs font-medium">
        Preview Mode - {website.name}
    </div>
    <main class="pt-6">
        {pages_html}
    </main>
    <script>
        function showPage(path) {{
            document.querySelectorAll('.page-content').forEach(el => el.style.display = 'none');
            const pageId = 'page-' + path.replace('/', '-');
            const pageEl = document.getElementById(pageId);
            if (pageEl) pageEl.style.display = 'block';
            document.querySelectorAll('.nav-link').forEach(el => el.classList.remove('active'));
            document.querySelector('.nav-link[data-page="' + path + '"]')?.classList.add('active');
            window.scrollTo(0, 0);
        }}
        showPage('{first_page_path}');
    </script>
</body>
</html>'''

    return HTMLResponse(
        content=preview_html,
        headers={
            "Cache-Control": "no-cache, no-store, must-revalidate",
            "Pragma": "no-cache",
            "Expires": "0"
        }
    )


# =============================================================================
# CODE GENERATION ENDPOINTS
# =============================================================================

@router.post("/{website_id}/generate")
async def generate_website_code(
    website_id: int,
    current_user: User = Depends(get_current_clearpath_employee),
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context)
):
    """
    Generate the full Next.js project code for a website.

    Returns a ZIP file with all project files ready for deployment.
    """
    website = db.query(Website).filter(
        Website.id == website_id,
        Website.user_id == current_user.id
    ).first()

    if not website:
        raise HTTPException(status_code=404, detail="Website not found")

    # Generate project files
    project_files = _generate_nextjs_project(website)

    # Create ZIP file in memory
    zip_buffer = io.BytesIO()
    with zipfile.ZipFile(zip_buffer, 'w', zipfile.ZIP_DEFLATED) as zip_file:
        for file_path, content in project_files.items():
            zip_file.writestr(file_path, content)

    zip_buffer.seek(0)

    return StreamingResponse(
        zip_buffer,
        media_type="application/zip",
        headers={
            "Content-Disposition": f"attachment; filename={website.name.lower().replace(' ', '-')}-website.zip"
        }
    )


# =============================================================================
# PREVIEW HTML GENERATION
# =============================================================================

def _generate_static_preview(page: WebsitePage, theme_config: dict) -> str:
    """Generate static preview HTML from page sections (no LLM)."""
    primary_color = theme_config.get("primaryColor", "#84cc16")
    secondary_color = theme_config.get("secondaryColor", "#f59e0b")
    daisy_theme = theme_config.get("daisyTheme", "light")

    sections_html = []
    for section in (page.sections or []):
        section_html = _render_section_html(section, primary_color, secondary_color)
        sections_html.append(section_html)

    return f'''<!DOCTYPE html>
<html lang="en" data-theme="{daisy_theme}">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>{page.name}</title>
    <script src="https://cdn.tailwindcss.com"></script>
    <link href="https://cdn.jsdelivr.net/npm/daisyui@5/dist/full.min.css" rel="stylesheet">
    <link href="https://fonts.googleapis.com/css2?family=Crimson+Text:wght@400;600;700&family=Inter:wght@400;500;600;700&display=swap" rel="stylesheet">
    <script>
        tailwind.config = {{
            theme: {{
                extend: {{
                    colors: {{
                        primary: '{primary_color}',
                        secondary: '{secondary_color}'
                    }},
                    fontFamily: {{
                        heading: ['Crimson Text', 'serif'],
                        body: ['Inter', 'sans-serif']
                    }}
                }}
            }}
        }}
    </script>
    <style>
        body {{ font-family: 'Inter', sans-serif; }}
        h1, h2, h3, h4, h5, h6 {{ font-family: 'Crimson Text', serif; }}
        @keyframes fadeIn {{ from {{ opacity: 0; }} to {{ opacity: 1; }} }}
        @keyframes slideUp {{ from {{ transform: translateY(20px); opacity: 0; }} to {{ transform: translateY(0); opacity: 1; }} }}
        .animate-fade-in {{ animation: fadeIn 0.5s ease-out forwards; }}
        .animate-slide-up {{ animation: slideUp 0.5s ease-out forwards; }}
        .hover-lift {{ transition: transform 0.3s ease, box-shadow 0.3s ease; }}
        .hover-lift:hover {{ transform: translateY(-4px); box-shadow: 0 10px 25px -5px rgba(0, 0, 0, 0.3); }}
        .btn-gradient {{ background: linear-gradient(135deg, {primary_color}, {secondary_color}); border: none; color: white; }}
        .btn-gradient:hover {{ opacity: 0.9; }}
    </style>
</head>
<body class="bg-base-100 text-base-content min-h-screen">
    {"".join(sections_html) if sections_html else '<div class="flex items-center justify-center h-screen text-base-content/50">Add sections to preview your page</div>'}
</body>
</html>'''


def _render_section_html(section: dict, primary_color: str, secondary_color: str) -> str:
    """Render a section to HTML based on its type."""
    section_type = section.get("type", "")
    content = section.get("content", {})
    settings = section.get("settings", {})

    custom_bg = settings.get("backgroundColor", "")
    animation = settings.get("animation", "none")
    animation_class = f"animate-{animation}" if animation and animation != "none" else ""

    button_variant = settings.get("buttonVariant", "default")
    button_classes = {
        "default": "btn btn-secondary",
        "outline": "btn btn-outline btn-secondary",
        "ghost": "btn btn-ghost",
        "link": "btn btn-link",
        "gradient": "btn btn-gradient"
    }
    button_class = button_classes.get(button_variant, "btn btn-secondary")

    if section_type == "hero":
        button_text = content.get("buttonText") or content.get("ctaText", "Get Started")
        button_link = content.get("buttonLink") or content.get("ctaLink", "#")
        bg_image = content.get("backgroundImage", "")
        bg_style = f'style="background-color: {custom_bg}"' if custom_bg else ''
        bg_class = '' if custom_bg else 'bg-primary'

        return f'''
<section class="relative min-h-[400px] flex items-center justify-center px-6 py-16 rounded-lg overflow-hidden {bg_class} {animation_class}" {bg_style}>
    {f'<img src="{bg_image}" alt="" class="absolute inset-0 w-full h-full object-cover opacity-40">' if bg_image else ''}
    <div class="relative z-10 max-w-4xl mx-auto text-center">
        <h1 class="text-4xl md:text-5xl font-bold mb-4 text-primary-content">{content.get("headline", "Your Headline Here")}</h1>
        <p class="text-lg md:text-xl text-primary-content/90 mb-6 max-w-2xl mx-auto">{content.get("subheadline", "Add your compelling subheadline here")}</p>
        <a href="{button_link}" class="{button_class}">{button_text}</a>
    </div>
</section>'''

    elif section_type == "features":
        items = content.get("features") or content.get("items", [])
        columns = settings.get("columns", 3)
        grid_cols = f"grid-cols-{columns}"

        items_html = "".join([f'''
<div class="p-4 bg-base-200 rounded-lg text-center">
    <div class="w-10 h-10 bg-primary/20 rounded-full mx-auto mb-3 flex items-center justify-center">
        <div class="w-5 h-5 bg-primary rounded"></div>
    </div>
    <h3 class="font-medium text-base-content">{item.get("title", "Feature")}</h3>
    <p class="text-sm text-base-content/60 mt-1">{item.get("description", "Feature description")}</p>
</div>''' for item in items[:6]])

        return f'''
<section class="px-6 py-8 bg-base-100 {animation_class}">
    <div class="max-w-6xl mx-auto">
        <div class="text-center mb-8">
            <h2 class="text-2xl font-bold text-base-content">{content.get("title", "Features")}</h2>
            <p class="text-base-content/70 mt-2">{content.get("subtitle", "")}</p>
        </div>
        <div class="grid {grid_cols} gap-6">
            {items_html if items_html else '<div class="col-span-3 text-center text-base-content/50">Add features to display here</div>'}
        </div>
    </div>
</section>'''

    elif section_type == "testimonials":
        items = content.get("testimonials") or content.get("items", [])
        bg_style = f'style="background-color: {custom_bg}"' if custom_bg else ''
        bg_class = '' if custom_bg else 'bg-base-200'

        items_html = "".join([f'''
<div class="card bg-base-100 shadow-sm">
    <div class="card-body">
        <p class="text-base-content/70 italic mb-4">"{item.get("quote", "Great product!")}"</p>
        <div class="flex items-center gap-3">
            {f'<img src="{item.get("image") or item.get("avatar")}" alt="" class="w-10 h-10 rounded-full object-cover">' if (item.get("image") or item.get("avatar")) else '<div class="w-10 h-10 bg-base-300 rounded-full"></div>'}
            <div>
                <div class="font-medium text-base-content">{item.get("name") or item.get("author", "Customer")}</div>
                <div class="text-sm text-base-content/60">{item.get("role", "")}</div>
            </div>
        </div>
    </div>
</div>''' for item in items[:3]])

        return f'''
<section class="px-6 py-8 {bg_class} {animation_class}" {bg_style}>
    <div class="max-w-6xl mx-auto">
        <h2 class="text-2xl font-bold text-base-content text-center mb-8">{content.get("title", "Testimonials")}</h2>
        <div class="grid grid-cols-1 md:grid-cols-2 gap-6">
            {items_html if items_html else '<div class="col-span-2 text-center text-base-content/50">Add testimonials</div>'}
        </div>
    </div>
</section>'''

    elif section_type == "cta":
        button_text = content.get("buttonText") or content.get("ctaText", "Get Started Now")
        button_link = content.get("buttonLink") or content.get("ctaLink", "#")
        description = content.get("description") or content.get("subheadline", "Join thousands of satisfied customers")
        bg_style = f'style="background-color: {custom_bg}"' if custom_bg else ''
        bg_class = '' if custom_bg else 'bg-secondary'

        return f'''
<section class="px-6 py-12 text-center rounded-lg {bg_class} {animation_class}" {bg_style}>
    <div class="max-w-4xl mx-auto">
        <h2 class="text-2xl font-bold text-secondary-content mb-2">{content.get("headline", "Ready to Get Started?")}</h2>
        <p class="text-secondary-content/90 mb-6">{description}</p>
        <a href="{button_link}" class="btn btn-primary">{button_text}</a>
    </div>
</section>'''

    elif section_type == "about":
        about_content = content.get("content") or content.get("description", "Tell your story here...")
        return f'''
<section class="px-6 py-8 bg-base-100 {animation_class}">
    <div class="max-w-6xl mx-auto">
        <div class="flex gap-8 items-center">
            <div class="flex-1">
                <h2 class="text-2xl font-bold text-base-content mb-4">{content.get("title", "About Us")}</h2>
                <p class="text-base-content/70 leading-relaxed whitespace-pre-line">{about_content}</p>
            </div>
            <div class="w-1/3">
                {f'<img src="{content.get("image")}" alt="" class="aspect-square rounded-lg object-cover">' if content.get("image") else '<div class="aspect-square bg-base-300 rounded-lg"></div>'}
            </div>
        </div>
    </div>
</section>'''

    elif section_type == "team":
        members = content.get("members", [])
        members_html = "".join([f'''
<div class="text-center">
    {f'<img src="{member.get("image") or member.get("avatar")}" alt="{member.get("name")}" class="w-24 h-24 rounded-full mx-auto mb-3 object-cover">' if (member.get("image") or member.get("avatar")) else '<div class="w-24 h-24 bg-base-300 rounded-full mx-auto mb-3"></div>'}
    <div class="font-medium text-base-content">{member.get("name", "Team Member")}</div>
    <div class="text-sm text-base-content/60">{member.get("role", "")}</div>
</div>''' for member in members[:4]])

        return f'''
<section class="px-6 py-8 bg-base-100 {animation_class}">
    <div class="max-w-6xl mx-auto">
        <h2 class="text-2xl font-bold text-base-content text-center mb-8">{content.get("title", "Our Team")}</h2>
        <div class="grid grid-cols-3 gap-6">
            {members_html if members_html else '<div class="col-span-3 text-center text-base-content/50">Add team members</div>'}
        </div>
    </div>
</section>'''

    elif section_type == "services":
        items = content.get("services") or content.get("items", [])
        items_html = "".join([f'''
<div class="card bg-base-100 border border-base-300">
    <div class="card-body">
        <div class="w-12 h-12 bg-primary/20 rounded-lg mb-4 flex items-center justify-center">
            <div class="w-6 h-6 bg-primary rounded"></div>
        </div>
        <h3 class="font-medium text-base-content mb-2">{item.get("name") or item.get("title", "Service")}</h3>
        <p class="text-sm text-base-content/60">{item.get("description", "Service description")}</p>
        {f'<p class="text-lg font-bold text-primary mt-4">{item.get("price")}</p>' if item.get("price") else ''}
    </div>
</div>''' for item in items[:6]])

        return f'''
<section class="px-6 py-8 bg-base-100 {animation_class}">
    <div class="max-w-6xl mx-auto">
        <h2 class="text-2xl font-bold text-base-content text-center mb-8">{content.get("title", "Our Services")}</h2>
        <div class="grid grid-cols-3 gap-6">
            {items_html if items_html else '<div class="col-span-3 text-center text-base-content/50">Add services</div>'}
        </div>
    </div>
</section>'''

    elif section_type == "contact":
        show_form = content.get("showForm", True)
        return f'''
<section class="px-6 py-8 bg-base-100 {animation_class}">
    <div class="max-w-4xl mx-auto">
        <h2 class="text-2xl font-bold text-base-content text-center mb-8">{content.get("title", "Contact Us")}</h2>
        <div class="grid grid-cols-2 gap-8">
            <div class="space-y-4">
                <div>
                    <div class="text-sm text-base-content/60">Email</div>
                    <div class="text-base-content">{content.get("email", "hello@example.com")}</div>
                </div>
                <div>
                    <div class="text-sm text-base-content/60">Phone</div>
                    <div class="text-base-content">{content.get("phone", "(555) 123-4567")}</div>
                </div>
                <div>
                    <div class="text-sm text-base-content/60">Address</div>
                    <div class="text-base-content">{content.get("address", "123 Business St")}</div>
                </div>
            </div>
            {f"""<div class="space-y-3">
                <input type="text" placeholder="Name" class="input input-bordered w-full">
                <input type="email" placeholder="Email" class="input input-bordered w-full">
                <textarea placeholder="Message" class="textarea textarea-bordered w-full h-24"></textarea>
                <button class="{button_class} w-full">Send Message</button>
            </div>""" if show_form else ""}
        </div>
    </div>
</section>'''

    elif section_type == "footer":
        links = content.get("links", [])
        links_html = "".join([f'<a href="{link.get("url", "#")}" class="link link-hover opacity-70 hover:opacity-100">{link.get("label", "Link")}</a>' for link in links])
        bg_style = f'style="background-color: {custom_bg}"' if custom_bg else ''
        bg_class = '' if custom_bg else 'bg-neutral text-neutral-content'
        company_name = content.get("companyName") or content.get("logo", "Company")
        copyright_text = content.get("copyright", f"© {company_name}. All rights reserved.")

        return f'''
<footer class="footer px-6 py-8 {bg_class}" {bg_style}>
    <div class="max-w-6xl mx-auto w-full">
        <div class="flex justify-between items-start w-full">
            <div class="text-xl font-bold">{company_name}</div>
            <div class="flex gap-6">{links_html}</div>
        </div>
        <div class="mt-8 pt-6 border-t border-base-content/20 text-sm opacity-60 text-center w-full">{copyright_text}</div>
    </div>
</footer>'''

    elif section_type == "navbar":
        links = content.get("links", [])
        logo = content.get("logo", "")
        logo_text = content.get("logoText", "Brand")
        is_logo_url = logo and (logo.startswith("http://") or logo.startswith("https://") or logo.startswith("/"))

        links_html = "".join([f'<li><a href="{link.get("url", "#")}" class="text-base-content/70 hover:text-base-content">{link.get("label", "Link")}</a></li>' for link in links])

        if is_logo_url:
            logo_html = f'<img src="{logo}" alt="{logo_text}" class="h-8 object-contain">'
        else:
            logo_html = f'<span class="text-xl font-bold text-base-content">{logo_text or logo or "Brand"}</span>'

        bg_style = f'style="background-color: {custom_bg}"' if custom_bg else ''
        bg_class = '' if custom_bg else 'bg-base-100'

        return f'''
<div class="navbar {bg_class} shadow-sm" {bg_style}>
    <div class="navbar-start">{logo_html}</div>
    <div class="navbar-center flex">
        <ul class="menu menu-horizontal px-1">{links_html}</ul>
    </div>
    <div class="navbar-end">
        {f'<a href="{content.get("ctaLink", "#")}" class="btn btn-primary btn-sm">{content.get("ctaText")}</a>' if content.get("ctaText") else ''}
    </div>
</div>'''

    elif section_type == "projects":
        items = content.get("projects") or content.get("items", [])
        items_html = ""
        for item in items[:6]:
            img = item.get("image", "")
            img_html = f'<img src="{img}" alt="{item.get("name", "Project")}" class="aspect-video object-cover">' if img else '<div class="aspect-video bg-base-300"></div>'
            items_html += f'''
<div class="group relative overflow-hidden rounded-lg">
    {img_html}
    <div class="absolute inset-0 bg-neutral/80 opacity-0 group-hover:opacity-100 transition-opacity flex items-center justify-center">
        <div class="text-neutral-content text-center">
            <div class="font-medium">{item.get("name", item.get("title", "Project"))}</div>
            <div class="text-sm text-neutral-content/70">{item.get("category", item.get("description", ""))}</div>
        </div>
    </div>
</div>'''

        return f'''
<section class="px-6 py-8 bg-base-100 {animation_class}">
    <div class="max-w-6xl mx-auto">
        <h2 class="text-2xl font-bold text-base-content text-center mb-8">{content.get("title", "Our Projects")}</h2>
        <div class="grid grid-cols-3 gap-4">
            {items_html if items_html else ''.join(['<div class="aspect-video bg-base-300 rounded-lg"></div>' for _ in range(3)])}
        </div>
    </div>
</section>'''

    elif section_type == "gallery":
        images = content.get("images", [])
        images_html = ""
        for i, img in enumerate(images[:6]):
            if isinstance(img, str) and img:
                images_html += f'<img src="{img}" alt="Gallery {i+1}" class="aspect-square rounded-lg object-cover">'
            elif isinstance(img, dict) and img.get("url"):
                images_html += f'<img src="{img.get("url")}" alt="{img.get("alt", f"Gallery {i+1}")}" class="aspect-square rounded-lg object-cover">'
            else:
                images_html += '<div class="aspect-square bg-base-300 rounded-lg"></div>'

        return f'''
<section class="px-6 py-8 bg-base-100 {animation_class}">
    <div class="max-w-6xl mx-auto">
        <h2 class="text-2xl font-bold text-base-content text-center mb-8">{content.get("title", "Gallery")}</h2>
        <div class="grid grid-cols-3 gap-2">
            {images_html if images_html else ''.join(['<div class="aspect-square bg-base-300 rounded-lg"></div>' for _ in range(6)])}
        </div>
    </div>
</section>'''

    elif section_type == "faq":
        items = content.get("items") or content.get("questions", [])
        items_html = "".join([f'''
<div class="collapse collapse-arrow bg-base-200">
    <input type="radio" name="faq-accordion" {'checked="checked"' if i == 0 else ''}>
    <div class="collapse-title font-medium text-base-content">{item.get("question", "Question?")}</div>
    <div class="collapse-content text-base-content/70">
        <p>{item.get("answer", "Answer goes here...")}</p>
    </div>
</div>''' for i, item in enumerate(items[:6])])

        return f'''
<section class="px-6 py-8 bg-base-100 {animation_class}">
    <div class="max-w-2xl mx-auto">
        <h2 class="text-2xl font-bold text-base-content text-center mb-8">{content.get("title", "Frequently Asked Questions")}</h2>
        <div class="space-y-2">
            {items_html if items_html else '<div class="text-center text-base-content/50">Add FAQ items</div>'}
        </div>
    </div>
</section>'''

    elif section_type == "coming-soon":
        bg_style = f'style="background-color: {custom_bg}"' if custom_bg else ''
        bg_class = '' if custom_bg else 'bg-gradient-to-br from-lime-500 to-amber-500'

        return f'''
<section class="min-h-[400px] flex items-center justify-center px-6 py-16 rounded-lg {bg_class}" {bg_style}>
    <div class="max-w-2xl mx-auto text-center">
        <h1 class="text-4xl md:text-5xl font-bold mb-4 text-white">{content.get("headline", "Coming Soon")}</h1>
        <p class="text-lg text-white/90 mb-6">{content.get("description", content.get("subheadline", "We're working on something amazing. Stay tuned!"))}</p>
        {f'<p class="text-lg text-white font-semibold mb-6">{content.get("launchDate")}</p>' if content.get("launchDate") else ''}
    </div>
</section>'''

    elif section_type == "custom":
        return f'''
<section class="px-6 py-8 bg-white">
    <div class="max-w-4xl mx-auto text-center">
        <h2 class="text-2xl font-bold text-gray-900 mb-4">{content.get("title", "Custom Section")}</h2>
        <p class="text-gray-600">{content.get("content", "Add your custom content here...")}</p>
    </div>
</section>'''

    return f'''
<section class="px-6 py-8 bg-gray-100">
    <div class="max-w-4xl mx-auto text-center">
        <p class="text-gray-500">Unknown section type: {section_type}</p>
    </div>
</section>'''


# =============================================================================
# NEXT.JS PROJECT GENERATION
# =============================================================================

def _generate_nextjs_project(website: Website) -> Dict[str, str]:
    """Generate all files for a Next.js project."""
    theme = website.theme_config or {}
    primary_color = theme.get("primaryColor", "#84cc16")
    secondary_color = theme.get("secondaryColor", "#f59e0b")

    files = {}

    files["package.json"] = '''{
  "name": "''' + website.name.lower().replace(' ', '-') + '''",
  "version": "0.1.0",
  "private": true,
  "scripts": {
    "dev": "next dev",
    "build": "next build",
    "start": "next start",
    "lint": "next lint"
  },
  "dependencies": {
    "next": "^14.0.0",
    "react": "^18.2.0",
    "react-dom": "^18.2.0",
    "framer-motion": "^10.16.0"
  },
  "devDependencies": {
    "@types/node": "^20.8.0",
    "@types/react": "^18.2.0",
    "@types/react-dom": "^18.2.0",
    "autoprefixer": "^10.4.0",
    "postcss": "^8.4.0",
    "tailwindcss": "^3.3.0",
    "typescript": "^5.2.0"
  }
}'''

    files["tailwind.config.ts"] = f'''import type {{ Config }} from 'tailwindcss'

const config: Config = {{
  content: [
    './src/**/*.{{js,ts,jsx,tsx,mdx}}',
    './app/**/*.{{js,ts,jsx,tsx,mdx}}',
  ],
  theme: {{
    extend: {{
      colors: {{
        primary: '{primary_color}',
        secondary: '{secondary_color}',
      }},
      fontFamily: {{
        heading: ['Crimson Text', 'serif'],
        body: ['Inter', 'sans-serif'],
      }},
    }},
  }},
  plugins: [],
}}
export default config'''

    files["postcss.config.js"] = '''module.exports = {
  plugins: {
    tailwindcss: {},
    autoprefixer: {},
  },
}'''

    files["tsconfig.json"] = '''{
  "compilerOptions": {
    "target": "es5",
    "lib": ["dom", "dom.iterable", "esnext"],
    "allowJs": true,
    "skipLibCheck": true,
    "strict": true,
    "forceConsistentCasingInFileNames": true,
    "noEmit": true,
    "esModuleInterop": true,
    "module": "esnext",
    "moduleResolution": "bundler",
    "resolveJsonModule": true,
    "isolatedModules": true,
    "jsx": "preserve",
    "incremental": true,
    "plugins": [{"name": "next"}],
    "paths": {"@/*": ["./src/*"]}
  },
  "include": ["next-env.d.ts", "**/*.ts", "**/*.tsx", ".next/types/**/*.ts"],
  "exclude": ["node_modules"]
}'''

    files["next.config.js"] = '''/** @type {import('next').NextConfig} */
const nextConfig = {
  images: {
    remotePatterns: [
      { protocol: 'https', hostname: '**' }
    ]
  }
}

module.exports = nextConfig'''

    files["app/globals.css"] = '''@tailwind base;
@tailwind components;
@tailwind utilities;

@import url('https://fonts.googleapis.com/css2?family=Crimson+Text:wght@400;600;700&family=Inter:wght@400;500;600;700&display=swap');

body {
  font-family: 'Inter', sans-serif;
}

h1, h2, h3, h4, h5, h6 {
  font-family: 'Crimson Text', serif;
}'''

    files["app/layout.tsx"] = f'''import type {{ Metadata }} from 'next'
import './globals.css'

export const metadata: Metadata = {{
  title: '{website.name}',
  description: '{website.description or ""}',
}}

export default function RootLayout({{
  children,
}}: {{
  children: React.ReactNode
}}) {{
  return (
    <html lang="en">
      <body className="bg-gray-950 text-white min-h-screen">
        {{children}}
      </body>
    </html>
  )
}}'''

    # Generate pages
    for page in website.pages:
        page_path = page.path or "/"
        if page_path == "/":
            file_path = "app/page.tsx"
        else:
            clean_path = page_path.strip("/")
            file_path = f"app/{clean_path}/page.tsx"

        files[file_path] = _generate_page_component(page, website)

    return files


def _generate_page_component(page: WebsitePage, website: Website) -> str:
    """Generate a Next.js page component from page data."""
    theme = website.theme_config or {}
    primary_color = theme.get("primaryColor", "#84cc16")
    secondary_color = theme.get("secondaryColor", "#f59e0b")

    sections_code = []
    for section in (page.sections or []):
        section_code = _generate_section_component(section, primary_color, secondary_color)
        sections_code.append(section_code)

    seo = page.seo_meta or {}

    return f'''import type {{ Metadata }} from 'next'

export const metadata: Metadata = {{
  title: '{seo.get("title", page.name)} | {website.name}',
  description: '{seo.get("description", "")}',
}}

export default function {page.name.replace(" ", "").replace("-", "")}Page() {{
  return (
    <main>
      {chr(10).join(sections_code) if sections_code else "      {/* Add sections */}"}
    </main>
  )
}}'''


def _generate_section_component(section: dict, primary_color: str, secondary_color: str) -> str:
    """Generate TSX code for a section (simplified inline version)."""
    html = _render_section_html(section, primary_color, secondary_color)
    jsx = html.replace('class=', 'className=')
    jsx = jsx.replace('for=', 'htmlFor=')
    return f"      {jsx.strip()}"
