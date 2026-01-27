"""
Website Builder API - Create and deploy Next.js websites

Features:
- CRUD for websites, pages, and assets
- Template-based website creation
- Image search and storage (Freepik, Unsplash)
- LLM-powered code generation
- GitHub + Vercel deployment

Access: ClearPath employees only
"""
import os
import uuid
from datetime import datetime
from typing import List, Optional, Dict, Any

from fastapi import APIRouter, Depends, HTTPException, Query, UploadFile, File
from fastapi.responses import JSONResponse
from loguru import logger
from pydantic import BaseModel, Field
from sqlalchemy import desc
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.security import get_current_clearpath_employee, get_current_organization, OrganizationContext
from app.db.session import get_marketing_db, set_rls_context
from app.models.sqlalchemy_models import User, Website, WebsitePage, WebsiteAsset, WebsiteDeployment
from app.integrations.image_api_client import image_api_client

router = APIRouter(prefix="/websites", tags=["Website Builder"])


# =============================================================================
# TEMPLATES CONFIGURATION
# =============================================================================

TEMPLATES = {
    "blank": {
        "id": "blank",
        "name": "Blank Canvas",
        "description": "Start from scratch with a blank website",
        "pages": [
            {"name": "Home", "path": "/", "sections": [], "show_in_nav": True}
        ],
        "theme_config": {
            "primaryColor": "#84cc16",
            "secondaryColor": "#f59e0b",
            "fontFamily": "Crimson Text",
            "borderRadius": "12px"
        }
    },
    "marketing": {
        "id": "marketing",
        "name": "Marketing Landing Page",
        "description": "Hero, features, testimonials, and CTA - perfect for SaaS or product launches",
        "pages": [
            {
                "name": "Home",
                "path": "/",
                "show_in_nav": True,
                "sections": [
                    {
                        "type": "navbar",
                        "id": "navbar-1",
                        "content": {
                            "logo": "YourBrand",
                            "links": [
                                {"label": "Features", "url": "#features"},
                                {"label": "Testimonials", "url": "#testimonials"},
                                {"label": "Pricing", "url": "#pricing"}
                            ],
                            "ctaText": "Get Started",
                            "ctaLink": "#signup"
                        },
                        "settings": {}
                    },
                    {
                        "type": "hero",
                        "id": "hero-1",
                        "content": {
                            "headline": "Build Something Amazing",
                            "subheadline": "The all-in-one platform that helps you create, launch, and grow your business faster than ever before.",
                            "ctaText": "Start Free Trial",
                            "ctaLink": "#signup",
                            "secondaryCtaText": "Watch Demo",
                            "secondaryCtaLink": "#demo"
                        },
                        "settings": {}
                    },
                    {
                        "type": "features",
                        "id": "features-1",
                        "content": {
                            "title": "Everything You Need",
                            "subtitle": "Powerful features to help you manage and grow your business",
                            "items": [
                                {"title": "Lightning Fast", "description": "Built for speed with optimized performance that keeps your users engaged."},
                                {"title": "Secure by Default", "description": "Enterprise-grade security with encryption and compliance built-in."},
                                {"title": "Easy Integration", "description": "Connect with your favorite tools in just a few clicks."},
                                {"title": "Analytics Dashboard", "description": "Real-time insights to help you make data-driven decisions."},
                                {"title": "24/7 Support", "description": "Our team is always here to help you succeed."},
                                {"title": "Scalable", "description": "Grows with your business from startup to enterprise."}
                            ]
                        },
                        "settings": {"columns": 3}
                    },
                    {
                        "type": "testimonials",
                        "id": "testimonials-1",
                        "content": {
                            "title": "Loved by Teams Worldwide",
                            "subtitle": "See what our customers have to say",
                            "items": [
                                {"quote": "This platform transformed how we work. We've seen a 40% increase in productivity since switching.", "author": "Sarah Johnson", "role": "CEO, TechStart"},
                                {"quote": "The best investment we've made for our business. The ROI was immediate.", "author": "Michael Chen", "role": "Founder, GrowthLab"},
                                {"quote": "Finally, a solution that actually delivers on its promises. Highly recommended!", "author": "Emily Davis", "role": "Director, Innovation Co"}
                            ]
                        },
                        "settings": {}
                    },
                    {
                        "type": "cta",
                        "id": "cta-1",
                        "content": {
                            "headline": "Ready to Transform Your Business?",
                            "subheadline": "Join 10,000+ companies already using our platform. Start your free 14-day trial today.",
                            "ctaText": "Get Started Free",
                            "ctaLink": "#signup"
                        },
                        "settings": {}
                    },
                    {
                        "type": "footer",
                        "id": "footer-1",
                        "content": {
                            "logo": "YourBrand",
                            "copyright": "© 2024 YourBrand. All rights reserved.",
                            "twitter": "https://twitter.com",
                            "linkedin": "https://linkedin.com"
                        },
                        "settings": {}
                    }
                ]
            }
        ],
        "theme_config": {
            "primaryColor": "#84cc16",
            "secondaryColor": "#f59e0b",
            "fontFamily": "Crimson Text",
            "borderRadius": "12px"
        }
    },
    "business": {
        "id": "business",
        "name": "Business/Agency",
        "description": "Professional multi-page site with about, services, team, and contact",
        "pages": [
            {
                "name": "Home",
                "path": "/",
                "show_in_nav": True,
                "sections": [
                    {
                        "type": "navbar",
                        "id": "navbar-1",
                        "content": {
                            "logo": "Agency",
                            "links": [
                                {"label": "Home", "url": "/"},
                                {"label": "About", "url": "/about"},
                                {"label": "Services", "url": "/services"},
                                {"label": "Contact", "url": "/contact"}
                            ],
                            "ctaText": "Get Quote",
                            "ctaLink": "/contact"
                        },
                        "settings": {}
                    },
                    {
                        "type": "hero",
                        "id": "hero-1",
                        "content": {
                            "headline": "We Help Brands Grow",
                            "subheadline": "Award-winning agency delivering creative solutions that drive results for ambitious businesses.",
                            "ctaText": "View Our Work",
                            "ctaLink": "#work"
                        },
                        "settings": {}
                    },
                    {
                        "type": "services",
                        "id": "services-1",
                        "content": {
                            "title": "What We Do",
                            "subtitle": "Comprehensive services tailored to your needs",
                            "items": [
                                {"title": "Brand Strategy", "description": "Define your brand identity and market positioning."},
                                {"title": "Web Design", "description": "Beautiful, responsive websites that convert visitors."},
                                {"title": "Digital Marketing", "description": "Data-driven campaigns that deliver ROI."}
                            ]
                        },
                        "settings": {}
                    },
                    {
                        "type": "cta",
                        "id": "cta-1",
                        "content": {
                            "headline": "Let's Work Together",
                            "subheadline": "Ready to start your project? Get in touch for a free consultation.",
                            "ctaText": "Contact Us",
                            "ctaLink": "/contact"
                        },
                        "settings": {}
                    },
                    {
                        "type": "footer",
                        "id": "footer-1",
                        "content": {
                            "logo": "Agency",
                            "copyright": "© 2024 Agency. All rights reserved.",
                            "linkedin": "https://linkedin.com",
                            "instagram": "https://instagram.com"
                        },
                        "settings": {}
                    }
                ]
            },
            {
                "name": "About",
                "path": "/about",
                "show_in_nav": True,
                "sections": [
                    {
                        "type": "about",
                        "id": "about-1",
                        "content": {
                            "title": "Our Story",
                            "description": "Founded in 2015, we've grown from a small team of passionate designers into a full-service agency trusted by Fortune 500 companies and startups alike.\n\nOur mission is simple: help brands connect with their audiences through thoughtful design and strategic thinking.",
                            "ctaText": "Meet the Team",
                            "ctaLink": "#team"
                        },
                        "settings": {}
                    },
                    {
                        "type": "team",
                        "id": "team-1",
                        "content": {
                            "title": "Meet Our Team",
                            "subtitle": "The talented people behind our success",
                            "members": [
                                {"name": "Alex Rivera", "role": "Founder & CEO", "bio": "15+ years in brand strategy"},
                                {"name": "Jordan Lee", "role": "Creative Director", "bio": "Award-winning designer"},
                                {"name": "Sam Chen", "role": "Head of Marketing", "bio": "Digital marketing expert"},
                                {"name": "Taylor Kim", "role": "Lead Developer", "bio": "Full-stack wizard"}
                            ]
                        },
                        "settings": {}
                    }
                ]
            },
            {
                "name": "Services",
                "path": "/services",
                "show_in_nav": True,
                "sections": [
                    {
                        "type": "services",
                        "id": "services-detail-1",
                        "content": {
                            "title": "Our Services",
                            "subtitle": "End-to-end solutions for your business",
                            "items": [
                                {"title": "Brand Strategy", "description": "Market research, positioning, and brand identity development.", "price": "From $5,000"},
                                {"title": "Web Design & Development", "description": "Custom websites built with modern technologies.", "price": "From $10,000"},
                                {"title": "Digital Marketing", "description": "SEO, PPC, social media, and content marketing.", "price": "From $3,000/mo"},
                                {"title": "UI/UX Design", "description": "User research, wireframing, and interface design.", "price": "From $8,000"},
                                {"title": "Content Creation", "description": "Photography, video, and copywriting services.", "price": "From $2,500"},
                                {"title": "Consulting", "description": "Strategic guidance for digital transformation.", "price": "From $500/hr"}
                            ]
                        },
                        "settings": {}
                    }
                ]
            },
            {
                "name": "Contact",
                "path": "/contact",
                "show_in_nav": True,
                "sections": [
                    {
                        "type": "contact",
                        "id": "contact-1",
                        "content": {
                            "title": "Get In Touch",
                            "subtitle": "Have a project in mind? We'd love to hear from you.",
                            "email": "hello@agency.com",
                            "phone": "+1 (555) 123-4567",
                            "address": "123 Creative St, Suite 100\nNew York, NY 10001"
                        },
                        "settings": {}
                    }
                ]
            }
        ],
        "theme_config": {
            "primaryColor": "#84cc16",
            "secondaryColor": "#f59e0b",
            "fontFamily": "Crimson Text",
            "borderRadius": "12px"
        }
    },
    "portfolio": {
        "id": "portfolio",
        "name": "Portfolio",
        "description": "Showcase your work with a beautiful project gallery",
        "pages": [
            {
                "name": "Home",
                "path": "/",
                "show_in_nav": True,
                "sections": [
                    {
                        "type": "navbar",
                        "id": "navbar-1",
                        "content": {
                            "logo": "John Doe",
                            "links": [
                                {"label": "Work", "url": "#work"},
                                {"label": "About", "url": "/about"},
                                {"label": "Contact", "url": "/contact"}
                            ]
                        },
                        "settings": {}
                    },
                    {
                        "type": "hero",
                        "id": "hero-1",
                        "content": {
                            "headline": "Hi, I'm John",
                            "subheadline": "A product designer creating thoughtful digital experiences. Currently available for freelance projects.",
                            "ctaText": "View My Work",
                            "ctaLink": "#work"
                        },
                        "settings": {}
                    },
                    {
                        "type": "projects",
                        "id": "projects-1",
                        "content": {
                            "title": "Selected Work",
                            "subtitle": "A collection of recent projects",
                            "items": [
                                {"title": "E-Commerce Redesign", "description": "Complete UX overhaul resulting in 45% conversion increase", "tags": ["UX Design", "E-Commerce"]},
                                {"title": "Finance App", "description": "Mobile banking app serving 2M+ users", "tags": ["Mobile", "Fintech"]},
                                {"title": "SaaS Dashboard", "description": "Analytics platform for enterprise clients", "tags": ["Web App", "Data Viz"]},
                                {"title": "Brand Identity", "description": "Complete rebrand for a healthcare startup", "tags": ["Branding", "Healthcare"]}
                            ]
                        },
                        "settings": {"columns": 2}
                    },
                    {
                        "type": "footer",
                        "id": "footer-1",
                        "content": {
                            "copyright": "© 2024 John Doe. All rights reserved.",
                            "twitter": "https://twitter.com",
                            "linkedin": "https://linkedin.com"
                        },
                        "settings": {}
                    }
                ]
            },
            {
                "name": "About",
                "path": "/about",
                "show_in_nav": True,
                "sections": [
                    {
                        "type": "about",
                        "id": "about-1",
                        "content": {
                            "title": "About Me",
                            "description": "I'm a product designer with 8+ years of experience crafting digital products for startups and enterprises.\n\nI believe great design is invisible - it solves problems elegantly while delighting users. My process combines user research, strategic thinking, and meticulous attention to detail.\n\nWhen I'm not designing, you'll find me hiking, reading sci-fi, or experimenting with new coffee brewing methods.",
                            "ctaText": "Download Resume",
                            "ctaLink": "#resume"
                        },
                        "settings": {}
                    }
                ]
            },
            {
                "name": "Contact",
                "path": "/contact",
                "show_in_nav": True,
                "sections": [
                    {
                        "type": "contact",
                        "id": "contact-1",
                        "content": {
                            "title": "Let's Connect",
                            "subtitle": "Have a project in mind or just want to chat? I'd love to hear from you.",
                            "email": "hello@johndoe.design"
                        },
                        "settings": {}
                    }
                ]
            }
        ],
        "theme_config": {
            "primaryColor": "#84cc16",
            "secondaryColor": "#f59e0b",
            "fontFamily": "Crimson Text",
            "borderRadius": "12px"
        }
    },
    "restaurant": {
        "id": "restaurant",
        "name": "Restaurant/Local Business",
        "description": "Menu, hours, location, and gallery for restaurants or local businesses",
        "pages": [
            {
                "name": "Home",
                "path": "/",
                "show_in_nav": True,
                "sections": [
                    {
                        "type": "navbar",
                        "id": "navbar-1",
                        "content": {
                            "logo": "Bella Vista",
                            "links": [
                                {"label": "Menu", "url": "#menu"},
                                {"label": "About", "url": "#about"},
                                {"label": "Gallery", "url": "#gallery"},
                                {"label": "Contact", "url": "#contact"}
                            ],
                            "ctaText": "Reserve Table",
                            "ctaLink": "#reserve"
                        },
                        "settings": {}
                    },
                    {
                        "type": "hero",
                        "id": "hero-1",
                        "content": {
                            "headline": "Authentic Italian Cuisine",
                            "subheadline": "Family recipes passed down through generations, prepared with love since 1985.",
                            "ctaText": "View Menu",
                            "ctaLink": "#menu",
                            "secondaryCtaText": "Make Reservation",
                            "secondaryCtaLink": "#reserve"
                        },
                        "settings": {}
                    },
                    {
                        "type": "about",
                        "id": "about-1",
                        "content": {
                            "title": "Our Story",
                            "description": "Bella Vista was founded by the Rossi family in 1985, bringing authentic Italian flavors from Naples to your neighborhood. Every dish is crafted using traditional recipes and the freshest ingredients, sourced locally whenever possible.\n\nThree generations later, we continue to serve our community with the same passion and dedication that started it all."
                        },
                        "settings": {}
                    },
                    {
                        "type": "menu",
                        "id": "menu-1",
                        "content": {
                            "title": "Our Menu",
                            "subtitle": "Fresh, seasonal ingredients prepared with passion",
                            "categories": [
                                {
                                    "name": "Antipasti",
                                    "items": [
                                        {"name": "Bruschetta", "description": "Grilled bread with fresh tomatoes, garlic, and basil", "price": "$12"},
                                        {"name": "Calamari Fritti", "description": "Crispy fried calamari with marinara", "price": "$16"}
                                    ]
                                },
                                {
                                    "name": "Pasta",
                                    "items": [
                                        {"name": "Spaghetti Carbonara", "description": "Classic Roman pasta with guanciale and egg", "price": "$22"},
                                        {"name": "Lasagna Bolognese", "description": "Layers of fresh pasta with meat ragù", "price": "$24"}
                                    ]
                                },
                                {
                                    "name": "Secondi",
                                    "items": [
                                        {"name": "Osso Buco", "description": "Braised veal shanks with gremolata", "price": "$38"},
                                        {"name": "Branzino", "description": "Whole roasted Mediterranean sea bass", "price": "$36"}
                                    ]
                                }
                            ]
                        },
                        "settings": {}
                    },
                    {
                        "type": "gallery",
                        "id": "gallery-1",
                        "content": {
                            "title": "Gallery",
                            "subtitle": "A glimpse into our restaurant",
                            "images": []
                        },
                        "settings": {}
                    },
                    {
                        "type": "hours",
                        "id": "hours-1",
                        "content": {
                            "title": "Visit Us",
                            "hours": [
                                {"day": "Monday - Thursday", "time": "5:00 PM - 10:00 PM"},
                                {"day": "Friday - Saturday", "time": "5:00 PM - 11:00 PM"},
                                {"day": "Sunday", "time": "4:00 PM - 9:00 PM"}
                            ],
                            "address": "123 Main Street\nNew York, NY 10001",
                            "phone": "(555) 123-4567"
                        },
                        "settings": {}
                    },
                    {
                        "type": "footer",
                        "id": "footer-1",
                        "content": {
                            "logo": "Bella Vista",
                            "copyright": "© 2024 Bella Vista. All rights reserved.",
                            "instagram": "https://instagram.com"
                        },
                        "settings": {}
                    }
                ]
            }
        ],
        "theme_config": {
            "primaryColor": "#84cc16",
            "secondaryColor": "#f59e0b",
            "fontFamily": "Crimson Text",
            "borderRadius": "12px"
        }
    },
    "coming-soon": {
        "id": "coming-soon",
        "name": "Coming Soon",
        "description": "Simple launch page with email capture for upcoming products",
        "pages": [
            {
                "name": "Home",
                "path": "/",
                "show_in_nav": False,
                "sections": [
                    {
                        "type": "coming-soon",
                        "id": "coming-soon-1",
                        "content": {
                            "headline": "Something Big is Coming",
                            "subheadline": "We're building something that will change the way you work. Be the first to know when we launch.",
                            "launchDate": "January 2025",
                            "emailPlaceholder": "Enter your email",
                            "ctaText": "Notify Me"
                        },
                        "settings": {}
                    }
                ]
            }
        ],
        "theme_config": {
            "primaryColor": "#84cc16",
            "secondaryColor": "#f59e0b",
            "fontFamily": "Crimson Text",
            "borderRadius": "12px"
        }
    }
}

# Section categories
SECTION_CATEGORIES = [
    {"id": "essential", "name": "Essential", "order": 1},
    {"id": "content", "name": "Content", "order": 2},
    {"id": "social-proof", "name": "Social Proof", "order": 3},
    {"id": "conversion", "name": "Conversion", "order": 4},
    {"id": "interaction", "name": "Interaction", "order": 5},
    {"id": "media", "name": "Media", "order": 6},
    {"id": "business", "name": "Business", "order": 7},
    {"id": "special", "name": "Special", "order": 8},
]

# Section types available for building (31 total)
SECTION_TYPES = [
    # Essential
    {"type": "hero", "name": "Hero Section", "description": "Large header with headline and CTA", "category": "essential"},
    {"type": "navbar", "name": "Navigation", "description": "Site navigation header", "category": "essential"},
    {"type": "footer", "name": "Footer", "description": "Site footer with links", "category": "essential"},
    {"type": "cta", "name": "Call to Action", "description": "Conversion-focused section", "category": "essential"},
    {"type": "banner", "name": "Banner", "description": "Alert or announcement banner", "category": "essential"},
    # Content
    {"type": "features", "name": "Features Grid", "description": "Grid of feature cards", "category": "content"},
    {"type": "about", "name": "About Section", "description": "Text with optional image", "category": "content"},
    {"type": "services", "name": "Services", "description": "Service offerings grid", "category": "content"},
    {"type": "projects", "name": "Projects/Portfolio", "description": "Project showcase grid", "category": "content"},
    {"type": "stats", "name": "Statistics", "description": "Numbers and counters", "category": "content"},
    {"type": "timeline", "name": "Timeline", "description": "Chronological events display", "category": "content"},
    {"type": "process", "name": "Process/How It Works", "description": "Step-by-step guide", "category": "content"},
    {"type": "blog", "name": "Blog Posts", "description": "Blog post grid or list", "category": "content"},
    # Social Proof
    {"type": "testimonials", "name": "Testimonials", "description": "Customer quotes and reviews", "category": "social-proof"},
    {"type": "team", "name": "Team Section", "description": "Team member cards", "category": "social-proof"},
    {"type": "logos", "name": "Client Logos", "description": "Logo carousel or grid", "category": "social-proof"},
    # Conversion
    {"type": "pricing", "name": "Pricing Tables", "description": "Pricing plans comparison", "category": "conversion"},
    {"type": "newsletter", "name": "Newsletter Signup", "description": "Email subscription form", "category": "conversion"},
    {"type": "comparison", "name": "Feature Comparison", "description": "Compare plans or products", "category": "conversion"},
    {"type": "download", "name": "App Download", "description": "App download CTA section", "category": "conversion"},
    # Interaction
    {"type": "contact", "name": "Contact Section", "description": "Contact form and info", "category": "interaction"},
    {"type": "faq", "name": "FAQ", "description": "Frequently asked questions", "category": "interaction"},
    {"type": "map", "name": "Map", "description": "Google Maps embed", "category": "interaction"},
    # Media
    {"type": "gallery", "name": "Image Gallery", "description": "Photo grid or carousel", "category": "media"},
    {"type": "video", "name": "Video", "description": "Video embed section", "category": "media"},
    {"type": "social-feed", "name": "Social Feed", "description": "Social media feed embed", "category": "media"},
    # Business
    {"type": "menu", "name": "Menu/Pricing", "description": "Menu items or pricing table", "category": "business"},
    {"type": "hours", "name": "Hours & Location", "description": "Business hours and map", "category": "business"},
    # Special
    {"type": "coming-soon", "name": "Coming Soon", "description": "Launch countdown with email capture", "category": "special"},
    {"type": "divider", "name": "Divider", "description": "Visual section separator", "category": "special"},
    {"type": "custom", "name": "Custom Section", "description": "Describe it and AI will generate it", "category": "special"},
]


# =============================================================================
# PYDANTIC MODELS
# =============================================================================

class SectionConfig(BaseModel):
    """Configuration for a page section"""
    type: str
    id: str
    content: Dict[str, Any] = {}
    settings: Dict[str, Any] = {}


class SeoMeta(BaseModel):
    """SEO metadata for a page"""
    title: Optional[str] = None
    description: Optional[str] = None
    og_image: Optional[str] = None


class ThemeConfig(BaseModel):
    """Theme configuration for a website"""
    primaryColor: str = "#84cc16"
    secondaryColor: str = "#f59e0b"
    fontFamily: str = "Inter"
    borderRadius: str = "12px"
    daisyTheme: str = "light"  # DaisyUI theme name

    class Config:
        extra = "allow"  # Allow additional fields for future extensibility


class CreateWebsiteRequest(BaseModel):
    """Request to create a new website"""
    name: str = Field(..., min_length=1, max_length=255)
    description: Optional[str] = None
    template_id: Optional[str] = Field(default="blank", description="Template to use: blank, marketing, business, portfolio, restaurant, coming-soon")


class UpdateWebsiteRequest(BaseModel):
    """Request to update a website"""
    name: Optional[str] = Field(None, min_length=1, max_length=255)
    description: Optional[str] = None
    theme_config: Optional[ThemeConfig] = None
    status: Optional[str] = Field(None, description="draft, published, archived")


class CreatePageRequest(BaseModel):
    """Request to create a new page"""
    name: str = Field(..., min_length=1, max_length=255)
    path: str = Field(..., min_length=1, max_length=255)
    sections: List[SectionConfig] = []
    seo_meta: Optional[SeoMeta] = None
    show_in_nav: bool = True


class UpdatePageRequest(BaseModel):
    """Request to update a page"""
    name: Optional[str] = Field(None, min_length=1, max_length=255)
    path: Optional[str] = Field(None, min_length=1, max_length=255)
    sections: Optional[List[SectionConfig]] = None
    seo_meta: Optional[SeoMeta] = None
    show_in_nav: Optional[bool] = None
    order: Optional[int] = None


class PageResponse(BaseModel):
    """Response model for a page"""
    id: int
    website_id: int
    name: str
    path: str
    order: int
    sections: List[Dict[str, Any]]
    seo_meta: Optional[Dict[str, Any]]
    show_in_nav: bool
    created_at: datetime
    updated_at: Optional[datetime]

    class Config:
        from_attributes = True


class AssetResponse(BaseModel):
    """Response model for an asset"""
    id: int
    website_id: int
    filename: str
    file_path: str
    file_size: Optional[int]
    mime_type: Optional[str]
    source: str
    original_url: Optional[str]
    attribution: Optional[str]
    alt_text: Optional[str]
    width: Optional[int]
    height: Optional[int]
    created_at: datetime

    class Config:
        from_attributes = True


class DeploymentResponse(BaseModel):
    """Response model for a deployment"""
    id: int
    website_id: int
    github_repo: Optional[str]
    github_url: Optional[str]
    vercel_project_id: Optional[str]
    preview_url: Optional[str]
    production_url: Optional[str]
    status: str
    error_message: Optional[str]
    created_at: datetime
    deployed_at: Optional[datetime]

    class Config:
        from_attributes = True


class WebsiteResponse(BaseModel):
    """Response model for a website"""
    id: int
    user_id: int
    name: str
    description: Optional[str]
    template_id: Optional[str]
    theme_config: Optional[Dict[str, Any]]
    domain: Optional[str]
    status: str
    created_at: datetime
    updated_at: Optional[datetime]
    pages: List[PageResponse] = []
    assets: List[AssetResponse] = []
    deployments: List[DeploymentResponse] = []

    class Config:
        from_attributes = True


class WebsiteSummary(BaseModel):
    """Summary of a website (without full details)"""
    id: int
    name: str
    description: Optional[str]
    template_id: Optional[str]
    status: str
    page_count: int
    created_at: datetime
    updated_at: Optional[datetime]
    latest_deployment_url: Optional[str]

    class Config:
        from_attributes = True


class TemplateResponse(BaseModel):
    """Response model for a template"""
    id: str
    name: str
    description: str
    page_count: int
    theme_config: Dict[str, Any]


class SectionTypeResponse(BaseModel):
    """Response model for a section type"""
    type: str
    name: str
    description: str
    category: Optional[str] = None


class SectionCategoryResponse(BaseModel):
    """Response model for a section category"""
    id: str
    name: str
    order: int


# =============================================================================
# HELPER FUNCTIONS
# =============================================================================

def generate_section_id(section_type: str) -> str:
    """Generate a unique ID for a section"""
    return f"{section_type}-{uuid.uuid4().hex[:8]}"


def create_pages_from_template(website: Website, template: dict, db: Session) -> List[WebsitePage]:
    """Create pages from a template definition"""
    pages = []
    for idx, page_def in enumerate(template.get("pages", [])):
        page = WebsitePage(
            website_id=website.id,
            name=page_def["name"],
            path=page_def["path"],
            order=idx,
            sections=page_def.get("sections", []),
            seo_meta={},
            show_in_nav=True
        )
        db.add(page)
        pages.append(page)
    return pages


# =============================================================================
# WEBSITE ENDPOINTS
# =============================================================================

@router.get("/templates", response_model=List[TemplateResponse])
async def list_templates(
    current_user: User = Depends(get_current_clearpath_employee)
):
    """List available website templates"""
    return [
        TemplateResponse(
            id=t["id"],
            name=t["name"],
            description=t["description"],
            page_count=len(t.get("pages", [])),
            theme_config=t.get("theme_config", {})
        )
        for t in TEMPLATES.values()
    ]


@router.get("/section-types", response_model=List[SectionTypeResponse])
async def list_section_types(
    current_user: User = Depends(get_current_clearpath_employee)
):
    """List available section types for building pages"""
    return [SectionTypeResponse(**s) for s in SECTION_TYPES]


@router.get("/section-categories", response_model=List[SectionCategoryResponse])
async def list_section_categories(
    current_user: User = Depends(get_current_clearpath_employee)
):
    """List section categories for organizing the section toolbox"""
    return [SectionCategoryResponse(**c) for c in SECTION_CATEGORIES]


@router.post("", response_model=WebsiteResponse)
async def create_website(
    request: CreateWebsiteRequest,
    org: OrganizationContext = Depends(get_current_organization),
    current_user: User = Depends(get_current_clearpath_employee),
    db: Session = Depends(get_marketing_db)
):
    """
    Create a new website project.

    Use template_id to start from a template, or 'blank' for empty canvas.
    """
    set_rls_context(db, org.organization_id, org.is_platform_superadmin)
    logger.info(f"Creating website '{request.name}' for user {current_user.id}")

    # Get template
    template = TEMPLATES.get(request.template_id or "blank", TEMPLATES["blank"])

    # Create website record
    website = Website(
        user_id=current_user.id,
        name=request.name,
        description=request.description,
        template_id=request.template_id or "blank",
        theme_config=template.get("theme_config", {}),
        status="draft"
    )
    db.add(website)
    db.commit()
    db.refresh(website)

    # Create pages from template
    pages = create_pages_from_template(website, template, db)
    db.commit()

    # Refresh pages to get IDs
    for page in pages:
        db.refresh(page)

    logger.info(f"Website created: ID={website.id}, {len(pages)} pages")

    return WebsiteResponse(
        id=website.id,
        user_id=website.user_id,
        name=website.name,
        description=website.description,
        template_id=website.template_id,
        theme_config=website.theme_config,
        domain=website.domain,
        status=website.status,
        created_at=website.created_at,
        updated_at=website.updated_at,
        pages=[PageResponse(
            id=p.id,
            website_id=p.website_id,
            name=p.name,
            path=p.path,
            order=p.order,
            sections=p.sections or [],
            seo_meta=p.seo_meta,
            show_in_nav=p.show_in_nav,
            created_at=p.created_at,
            updated_at=p.updated_at
        ) for p in pages],
        assets=[],
        deployments=[]
    )


@router.get("", response_model=List[WebsiteSummary])
@router.get("/", response_model=List[WebsiteSummary], include_in_schema=False)
async def list_websites(
    status: Optional[str] = Query(None, description="Filter by status: draft, published, archived"),
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    org: OrganizationContext = Depends(get_current_organization),
    current_user: User = Depends(get_current_clearpath_employee),
    db: Session = Depends(get_marketing_db)
):
    """List all websites for the current user"""
    set_rls_context(db, org.organization_id, org.is_platform_superadmin)
    query = db.query(Website).filter(Website.user_id == current_user.id)

    if status:
        query = query.filter(Website.status == status)

    websites = query.order_by(desc(Website.updated_at)).offset(offset).limit(limit).all()

    results = []
    for w in websites:
        page_count = db.query(WebsitePage).filter(WebsitePage.website_id == w.id).count()
        latest_deployment = db.query(WebsiteDeployment).filter(
            WebsiteDeployment.website_id == w.id,
            WebsiteDeployment.status == "live"
        ).order_by(desc(WebsiteDeployment.deployed_at)).first()

        results.append(WebsiteSummary(
            id=w.id,
            name=w.name,
            description=w.description,
            template_id=w.template_id,
            status=w.status,
            page_count=page_count,
            created_at=w.created_at,
            updated_at=w.updated_at,
            latest_deployment_url=latest_deployment.production_url if latest_deployment else None
        ))

    return results


@router.get("/{website_id}", response_model=WebsiteResponse)
async def get_website(
    website_id: int,
    org: OrganizationContext = Depends(get_current_organization),
    current_user: User = Depends(get_current_clearpath_employee),
    db: Session = Depends(get_marketing_db)
):
    """Get a website with all its pages, assets, and deployments"""
    set_rls_context(db, org.organization_id, org.is_platform_superadmin)
    website = db.query(Website).filter(
        Website.id == website_id,
        Website.user_id == current_user.id
    ).first()

    if not website:
        raise HTTPException(status_code=404, detail="Website not found")

    return WebsiteResponse(
        id=website.id,
        user_id=website.user_id,
        name=website.name,
        description=website.description,
        template_id=website.template_id,
        theme_config=website.theme_config,
        domain=website.domain,
        status=website.status,
        created_at=website.created_at,
        updated_at=website.updated_at,
        pages=[PageResponse(
            id=p.id,
            website_id=p.website_id,
            name=p.name,
            path=p.path,
            order=p.order,
            sections=p.sections or [],
            seo_meta=p.seo_meta,
            show_in_nav=p.show_in_nav,
            created_at=p.created_at,
            updated_at=p.updated_at
        ) for p in website.pages],
        assets=[AssetResponse(
            id=a.id,
            website_id=a.website_id,
            filename=a.filename,
            file_path=a.file_path,
            file_size=a.file_size,
            mime_type=a.mime_type,
            source=a.source,
            original_url=a.original_url,
            attribution=a.attribution,
            alt_text=a.alt_text,
            width=a.width,
            height=a.height,
            created_at=a.created_at
        ) for a in website.assets],
        deployments=[DeploymentResponse(
            id=d.id,
            website_id=d.website_id,
            github_repo=d.github_repo,
            github_url=d.github_url,
            vercel_project_id=d.vercel_project_id,
            preview_url=d.preview_url,
            production_url=d.production_url,
            status=d.status,
            error_message=d.error_message,
            created_at=d.created_at,
            deployed_at=d.deployed_at
        ) for d in website.deployments]
    )


@router.put("/{website_id}", response_model=WebsiteResponse)
async def update_website(
    website_id: int,
    request: UpdateWebsiteRequest,
    org: OrganizationContext = Depends(get_current_organization),
    current_user: User = Depends(get_current_clearpath_employee),
    db: Session = Depends(get_marketing_db)
):
    """Update a website's settings"""
    set_rls_context(db, org.organization_id, org.is_platform_superadmin)
    website = db.query(Website).filter(
        Website.id == website_id,
        Website.user_id == current_user.id
    ).first()

    if not website:
        raise HTTPException(status_code=404, detail="Website not found")

    if request.name is not None:
        website.name = request.name
    if request.description is not None:
        website.description = request.description
    if request.theme_config is not None:
        website.theme_config = request.theme_config.dict()
    if request.status is not None:
        if request.status not in ["draft", "published", "archived"]:
            raise HTTPException(status_code=400, detail="Invalid status")
        website.status = request.status

    website.updated_at = datetime.utcnow()
    db.commit()
    db.refresh(website)

    return await get_website(website_id, current_user, db)


@router.delete("/{website_id}")
async def delete_website(
    website_id: int,
    org: OrganizationContext = Depends(get_current_organization),
    current_user: User = Depends(get_current_clearpath_employee),
    db: Session = Depends(get_marketing_db)
):
    """Delete a website and all its pages, assets, and deployments"""
    set_rls_context(db, org.organization_id, org.is_platform_superadmin)
    website = db.query(Website).filter(
        Website.id == website_id,
        Website.user_id == current_user.id
    ).first()

    if not website:
        raise HTTPException(status_code=404, detail="Website not found")

    # TODO: Clean up local asset files

    db.delete(website)
    db.commit()

    logger.info(f"Website deleted: ID={website_id}")

    return {"message": "Website deleted successfully"}


# =============================================================================
# PAGE ENDPOINTS
# =============================================================================

@router.post("/{website_id}/pages", response_model=PageResponse)
async def create_page(
    website_id: int,
    request: CreatePageRequest,
    org: OrganizationContext = Depends(get_current_organization),
    current_user: User = Depends(get_current_clearpath_employee),
    db: Session = Depends(get_marketing_db)
):
    """Add a new page to a website"""
    set_rls_context(db, org.organization_id, org.is_platform_superadmin)
    website = db.query(Website).filter(
        Website.id == website_id,
        Website.user_id == current_user.id
    ).first()

    if not website:
        raise HTTPException(status_code=404, detail="Website not found")

    # Check for duplicate path
    existing = db.query(WebsitePage).filter(
        WebsitePage.website_id == website_id,
        WebsitePage.path == request.path
    ).first()

    if existing:
        raise HTTPException(status_code=400, detail=f"Page with path '{request.path}' already exists")

    # Get next order
    max_order = db.query(WebsitePage).filter(
        WebsitePage.website_id == website_id
    ).count()

    # Generate IDs for sections if not provided
    sections = []
    for section in request.sections:
        section_dict = section.dict()
        if not section_dict.get("id"):
            section_dict["id"] = generate_section_id(section_dict["type"])
        sections.append(section_dict)

    page = WebsitePage(
        website_id=website_id,
        name=request.name,
        path=request.path,
        order=max_order,
        sections=sections,
        seo_meta=request.seo_meta.dict() if request.seo_meta else {},
        show_in_nav=request.show_in_nav
    )
    db.add(page)
    db.commit()
    db.refresh(page)

    # Update website timestamp
    website.updated_at = datetime.utcnow()
    db.commit()

    return PageResponse(
        id=page.id,
        website_id=page.website_id,
        name=page.name,
        path=page.path,
        order=page.order,
        sections=page.sections or [],
        seo_meta=page.seo_meta,
        show_in_nav=page.show_in_nav,
        created_at=page.created_at,
        updated_at=page.updated_at
    )


@router.put("/{website_id}/pages/{page_id}", response_model=PageResponse)
async def update_page(
    website_id: int,
    page_id: int,
    request: UpdatePageRequest,
    org: OrganizationContext = Depends(get_current_organization),
    current_user: User = Depends(get_current_clearpath_employee),
    db: Session = Depends(get_marketing_db)
):
    """Update a page's content and settings"""
    set_rls_context(db, org.organization_id, org.is_platform_superadmin)
    print(f"[UPDATE_PAGE] Called for website_id={website_id}, page_id={page_id}")
    print(f"[UPDATE_PAGE] request.sections is None: {request.sections is None}")
    if request.sections is not None:
        print(f"[UPDATE_PAGE] Received {len(request.sections)} sections")
        for i, s in enumerate(request.sections):
            print(f"[UPDATE_PAGE]   Section {i}: type={s.type}, content_keys={list(s.content.keys()) if s.content else 'None'}")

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

    if request.name is not None:
        page.name = request.name
    if request.path is not None:
        # Check for duplicate path
        existing = db.query(WebsitePage).filter(
            WebsitePage.website_id == website_id,
            WebsitePage.path == request.path,
            WebsitePage.id != page_id
        ).first()
        if existing:
            raise HTTPException(status_code=400, detail=f"Page with path '{request.path}' already exists")
        page.path = request.path
    if request.sections is not None:
        sections = []
        for section in request.sections:
            section_dict = section.dict()
            if not section_dict.get("id"):
                section_dict["id"] = generate_section_id(section_dict["type"])
            sections.append(section_dict)
        print(f"[SAVE] Saving {len(sections)} sections to page '{page.name}' (id={page.id})")
        for s in sections:
            content_keys = list(s.get('content', {}).keys())
            content_preview = {k: str(v)[:50] + '...' if len(str(v)) > 50 else v for k, v in s.get('content', {}).items() if k in ['headline', 'title', 'logoText', 'buttonText']}
            print(f"[SAVE]   - {s.get('type')}: {content_preview}")
        page.sections = sections
    if request.seo_meta is not None:
        page.seo_meta = request.seo_meta.dict()
    if request.show_in_nav is not None:
        page.show_in_nav = request.show_in_nav
    if request.order is not None:
        page.order = request.order

    page.updated_at = datetime.utcnow()
    website.updated_at = datetime.utcnow()
    db.flush()  # Flush changes to database
    db.commit()  # Commit the transaction
    db.refresh(page)  # Refresh to get latest from DB

    return PageResponse(
        id=page.id,
        website_id=page.website_id,
        name=page.name,
        path=page.path,
        order=page.order,
        sections=page.sections or [],
        seo_meta=page.seo_meta,
        show_in_nav=page.show_in_nav,
        created_at=page.created_at,
        updated_at=page.updated_at
    )


@router.delete("/{website_id}/pages/{page_id}")
async def delete_page(
    website_id: int,
    page_id: int,
    org: OrganizationContext = Depends(get_current_organization),
    current_user: User = Depends(get_current_clearpath_employee),
    db: Session = Depends(get_marketing_db)
):
    """Delete a page from a website"""
    set_rls_context(db, org.organization_id, org.is_platform_superadmin)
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

    db.delete(page)
    website.updated_at = datetime.utcnow()
    db.commit()

    return {"message": "Page deleted successfully"}


@router.post("/{website_id}/pages/reorder")
async def reorder_pages(
    website_id: int,
    page_ids: List[int],
    org: OrganizationContext = Depends(get_current_organization),
    current_user: User = Depends(get_current_clearpath_employee),
    db: Session = Depends(get_marketing_db)
):
    """Reorder pages by providing ordered list of page IDs"""
    set_rls_context(db, org.organization_id, org.is_platform_superadmin)
    website = db.query(Website).filter(
        Website.id == website_id,
        Website.user_id == current_user.id
    ).first()

    if not website:
        raise HTTPException(status_code=404, detail="Website not found")

    for idx, page_id in enumerate(page_ids):
        page = db.query(WebsitePage).filter(
            WebsitePage.id == page_id,
            WebsitePage.website_id == website_id
        ).first()
        if page:
            page.order = idx

    website.updated_at = datetime.utcnow()
    db.commit()

    return {"message": "Pages reordered successfully"}


# =============================================================================
# SECTION HELPERS
# =============================================================================

@router.post("/{website_id}/pages/{page_id}/sections")
async def add_section(
    website_id: int,
    page_id: int,
    section: SectionConfig,
    position: Optional[int] = Query(None, description="Position to insert at (default: end)"),
    org: OrganizationContext = Depends(get_current_organization),
    current_user: User = Depends(get_current_clearpath_employee),
    db: Session = Depends(get_marketing_db)
):
    """Add a section to a page"""
    set_rls_context(db, org.organization_id, org.is_platform_superadmin)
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

    section_dict = section.dict()
    if not section_dict.get("id"):
        section_dict["id"] = generate_section_id(section_dict["type"])

    sections = page.sections or []
    if position is not None and 0 <= position < len(sections):
        sections.insert(position, section_dict)
    else:
        sections.append(section_dict)

    page.sections = sections
    page.updated_at = datetime.utcnow()
    website.updated_at = datetime.utcnow()
    db.commit()

    return {"message": "Section added", "section_id": section_dict["id"]}


@router.delete("/{website_id}/pages/{page_id}/sections/{section_id}")
async def remove_section(
    website_id: int,
    page_id: int,
    section_id: str,
    org: OrganizationContext = Depends(get_current_organization),
    current_user: User = Depends(get_current_clearpath_employee),
    db: Session = Depends(get_marketing_db)
):
    """Remove a section from a page"""
    set_rls_context(db, org.organization_id, org.is_platform_superadmin)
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

    sections = page.sections or []
    page.sections = [s for s in sections if s.get("id") != section_id]
    page.updated_at = datetime.utcnow()
    website.updated_at = datetime.utcnow()
    db.commit()

    return {"message": "Section removed"}


# =============================================================================
# STATS
# =============================================================================

@router.get("/stats/summary")
async def get_website_stats(
    org: OrganizationContext = Depends(get_current_organization),
    current_user: User = Depends(get_current_clearpath_employee),
    db: Session = Depends(get_marketing_db)
):
    """Get summary statistics for the user's websites"""
    set_rls_context(db, org.organization_id, org.is_platform_superadmin)
    total_websites = db.query(Website).filter(Website.user_id == current_user.id).count()
    draft_websites = db.query(Website).filter(
        Website.user_id == current_user.id,
        Website.status == "draft"
    ).count()
    published_websites = db.query(Website).filter(
        Website.user_id == current_user.id,
        Website.status == "published"
    ).count()

    # Count total pages across all websites
    total_pages = db.query(WebsitePage).join(Website).filter(
        Website.user_id == current_user.id
    ).count()

    # Count total assets
    total_assets = db.query(WebsiteAsset).join(Website).filter(
        Website.user_id == current_user.id
    ).count()

    # Count successful deployments
    total_deployments = db.query(WebsiteDeployment).join(Website).filter(
        Website.user_id == current_user.id,
        WebsiteDeployment.status == "live"
    ).count()

    return {
        "total_websites": total_websites,
        "draft_websites": draft_websites,
        "published_websites": published_websites,
        "total_pages": total_pages,
        "total_assets": total_assets,
        "total_deployments": total_deployments
    }


# =============================================================================
# IMAGE SEARCH ENDPOINTS
# =============================================================================

class ImageSearchRequest(BaseModel):
    """Request to search for images"""
    query: str = Field(..., min_length=1, max_length=255)
    source: str = Field(default="unsplash", description="Image source: unsplash or freepik")
    page: int = Field(default=1, ge=1)
    per_page: int = Field(default=20, ge=1, le=50)


class AddImageAssetRequest(BaseModel):
    """Request to add an image as a website asset"""
    url: str = Field(..., description="URL of the image to download")
    source: str = Field(default="url", description="Image source identifier")
    source_id: Optional[str] = Field(None, description="ID from the source (unsplash/freepik)")
    alt_text: Optional[str] = None
    attribution: Optional[str] = None


@router.get("/images/search")
async def search_images(
    query: str = Query(..., min_length=1, max_length=255),
    source: str = Query(default="unsplash", description="Image source: unsplash or freepik"),
    page: int = Query(default=1, ge=1),
    per_page: int = Query(default=20, ge=1, le=50),
    current_user: User = Depends(get_current_clearpath_employee)
):
    """
    Search for images from Unsplash or Freepik.

    Returns thumbnails and full URLs for use in the website builder.
    """
    try:
        result = await image_api_client.search(
            query=query,
            source=source,
            page=page,
            per_page=per_page
        )
        return result.to_dict()
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        logger.error(f"Image search error: {e}")
        raise HTTPException(status_code=500, detail="Image search failed")


@router.post("/{website_id}/assets/from-url", response_model=AssetResponse)
async def add_image_asset_from_url(
    website_id: int,
    request: AddImageAssetRequest,
    org: OrganizationContext = Depends(get_current_organization),
    current_user: User = Depends(get_current_clearpath_employee),
    db: Session = Depends(get_marketing_db)
):
    """
    Download an image from a URL and add it as a website asset.

    Use this to add images from Unsplash/Freepik or any direct URL.
    The image will be downloaded and stored locally.
    """
    set_rls_context(db, org.organization_id, org.is_platform_superadmin)
    website = db.query(Website).filter(
        Website.id == website_id,
        Website.user_id == current_user.id
    ).first()

    if not website:
        raise HTTPException(status_code=404, detail="Website not found")

    try:
        # Download and store the image
        if request.source in ["unsplash", "freepik"] and request.source_id:
            # Download from API (triggers proper attribution tracking)
            file_info = await image_api_client.download_and_store(
                website_id=website_id,
                image_id=request.source_id,
                source=request.source,
                alt_text=request.alt_text,
                attribution=request.attribution
            )
        else:
            # Download from direct URL
            file_info = await image_api_client.download_from_url(
                website_id=website_id,
                url=request.url,
                source=request.source,
                alt_text=request.alt_text,
                attribution=request.attribution
            )

        # Create asset record
        asset = WebsiteAsset(
            website_id=website_id,
            filename=file_info["filename"],
            file_path=file_info["file_path"],
            file_size=file_info.get("file_size"),
            mime_type=file_info.get("mime_type"),
            source=file_info.get("source", request.source),
            original_url=request.url,
            attribution=file_info.get("attribution", request.attribution),
            alt_text=file_info.get("alt_text", request.alt_text)
        )
        db.add(asset)
        db.commit()
        db.refresh(asset)

        logger.info(f"Asset added to website {website_id}: {asset.filename}")

        return AssetResponse(
            id=asset.id,
            website_id=asset.website_id,
            filename=asset.filename,
            file_path=asset.file_path,
            file_size=asset.file_size,
            mime_type=asset.mime_type,
            source=asset.source,
            original_url=asset.original_url,
            attribution=asset.attribution,
            alt_text=asset.alt_text,
            width=asset.width,
            height=asset.height,
            created_at=asset.created_at
        )

    except Exception as e:
        logger.error(f"Failed to add image asset: {e}")
        raise HTTPException(status_code=500, detail=f"Failed to download image: {str(e)}")


@router.post("/{website_id}/assets/upload")
async def upload_image_asset(
    website_id: int,
    file: UploadFile = File(...),
    org: OrganizationContext = Depends(get_current_organization),
    current_user: User = Depends(get_current_clearpath_employee),
    db: Session = Depends(get_marketing_db)
):
    """
    Upload an image file from the user's computer.

    Accepts: PNG, JPG, GIF, WebP (max 10MB)
    Returns: Asset info with file_url for immediate use
    """
    set_rls_context(db, org.organization_id, org.is_platform_superadmin)
    website = db.query(Website).filter(
        Website.id == website_id,
        Website.user_id == current_user.id
    ).first()

    if not website:
        raise HTTPException(status_code=404, detail="Website not found")

    # Validate file type
    allowed_types = ["image/png", "image/jpeg", "image/gif", "image/webp"]
    if file.content_type not in allowed_types:
        raise HTTPException(
            status_code=400,
            detail=f"Invalid file type. Allowed: {', '.join(allowed_types)}"
        )

    # Read file content
    content = await file.read()

    # Validate file size (10MB max)
    if len(content) > 10 * 1024 * 1024:
        raise HTTPException(status_code=400, detail="File too large. Maximum size is 10MB")

    try:
        # Generate unique filename
        file_ext = os.path.splitext(file.filename or "image.png")[1].lower()
        if not file_ext:
            # Determine extension from content type
            ext_map = {
                "image/png": ".png",
                "image/jpeg": ".jpg",
                "image/gif": ".gif",
                "image/webp": ".webp"
            }
            file_ext = ext_map.get(file.content_type, ".png")

        unique_filename = f"{uuid.uuid4().hex}{file_ext}"

        # Create storage directory for this website
        storage_dir = os.path.join(settings.ASSET_STORAGE_PATH, str(website_id))
        os.makedirs(storage_dir, exist_ok=True)

        # Save file
        file_path = os.path.join(storage_dir, unique_filename)
        with open(file_path, "wb") as f:
            f.write(content)

        # Get image dimensions (optional)
        width, height = None, None
        try:
            from PIL import Image
            img = Image.open(file_path)
            width, height = img.size
        except Exception:
            pass  # PIL not required, dimensions are optional

        # Create asset record
        asset = WebsiteAsset(
            website_id=website_id,
            filename=unique_filename,
            file_path=file_path,
            file_size=len(content),
            mime_type=file.content_type,
            source="upload",
            original_url=None,
            attribution=None,
            alt_text=file.filename,
            width=width,
            height=height
        )
        db.add(asset)
        db.commit()
        db.refresh(asset)

        logger.info(f"Image uploaded to website {website_id}: {unique_filename}")

        # Return asset with file_url for immediate use in frontend
        return {
            "id": asset.id,
            "website_id": asset.website_id,
            "filename": asset.filename,
            "file_path": asset.file_path,
            "file_size": asset.file_size,
            "mime_type": asset.mime_type,
            "source": asset.source,
            "original_url": asset.original_url,
            "attribution": asset.attribution,
            "alt_text": asset.alt_text,
            "width": asset.width,
            "height": asset.height,
            "created_at": asset.created_at,
            "file_url": f"/websites/{website_id}/assets/{asset.id}/file"
        }

    except Exception as e:
        logger.error(f"Failed to upload image: {e}")
        raise HTTPException(status_code=500, detail=f"Failed to upload image: {str(e)}")


@router.get("/{website_id}/assets/{asset_id}/file")
async def serve_asset_file(
    website_id: int,
    asset_id: int,
    db: Session = Depends(get_marketing_db)
):
    """
    Serve an uploaded asset file.

    No auth required - assets are public once uploaded.
    """
    from fastapi.responses import FileResponse

    asset = db.query(WebsiteAsset).filter(
        WebsiteAsset.id == asset_id,
        WebsiteAsset.website_id == website_id
    ).first()

    if not asset:
        raise HTTPException(status_code=404, detail="Asset not found")

    if not asset.file_path or not os.path.exists(asset.file_path):
        raise HTTPException(status_code=404, detail="Asset file not found on disk")

    # Don't set filename parameter - it adds Content-Disposition: attachment
    # which prevents the image from displaying inline in <img> tags
    return FileResponse(
        path=asset.file_path,
        media_type=asset.mime_type or "image/png",
    )


@router.get("/{website_id}/assets", response_model=List[AssetResponse])
async def list_assets(
    website_id: int,
    org: OrganizationContext = Depends(get_current_organization),
    current_user: User = Depends(get_current_clearpath_employee),
    db: Session = Depends(get_marketing_db)
):
    """List all assets for a website"""
    set_rls_context(db, org.organization_id, org.is_platform_superadmin)
    website = db.query(Website).filter(
        Website.id == website_id,
        Website.user_id == current_user.id
    ).first()

    if not website:
        raise HTTPException(status_code=404, detail="Website not found")

    return [
        AssetResponse(
            id=a.id,
            website_id=a.website_id,
            filename=a.filename,
            file_path=a.file_path,
            file_size=a.file_size,
            mime_type=a.mime_type,
            source=a.source,
            original_url=a.original_url,
            attribution=a.attribution,
            alt_text=a.alt_text,
            width=a.width,
            height=a.height,
            created_at=a.created_at
        )
        for a in website.assets
    ]


@router.delete("/{website_id}/assets/{asset_id}")
async def delete_asset(
    website_id: int,
    asset_id: int,
    org: OrganizationContext = Depends(get_current_organization),
    current_user: User = Depends(get_current_clearpath_employee),
    db: Session = Depends(get_marketing_db)
):
    """Delete an asset from a website"""
    set_rls_context(db, org.organization_id, org.is_platform_superadmin)
    website = db.query(Website).filter(
        Website.id == website_id,
        Website.user_id == current_user.id
    ).first()

    if not website:
        raise HTTPException(status_code=404, detail="Website not found")

    asset = db.query(WebsiteAsset).filter(
        WebsiteAsset.id == asset_id,
        WebsiteAsset.website_id == website_id
    ).first()

    if not asset:
        raise HTTPException(status_code=404, detail="Asset not found")

    # Delete the file from storage
    try:
        file_path = asset.file_path
        if file_path and os.path.exists(file_path):
            os.remove(file_path)
            logger.info(f"Deleted asset file: {file_path}")
    except Exception as e:
        logger.warning(f"Failed to delete asset file: {e}")

    db.delete(asset)
    db.commit()

    return {"message": "Asset deleted successfully"}


# =============================================================================
# CODE GENERATION ENDPOINTS
# =============================================================================

class GeneratePreviewRequest(BaseModel):
    """Request to generate preview HTML for a section"""
    section_type: str
    content: Dict[str, Any]


class GenerateCodeRequest(BaseModel):
    """Request to generate code for website/page"""
    format: str = Field(default="nextjs", description="Output format: nextjs, html")


@router.post("/{website_id}/pages/{page_id}/preview")
async def generate_page_preview(
    website_id: int,
    page_id: int,
    org: OrganizationContext = Depends(get_current_organization),
    current_user: User = Depends(get_current_clearpath_employee),
    db: Session = Depends(get_marketing_db)
):
    """
    Generate a preview HTML for a page.

    Returns self-contained HTML that can be rendered in an iframe.
    Uses Tailwind CDN and inline styles for portability.
    """
    set_rls_context(db, org.organization_id, org.is_platform_superadmin)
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
    # For MVP, we'll generate a static preview from the section data
    preview_html = _generate_static_preview(page, website.theme_config or {})

    return {"html": preview_html}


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

        /* Animation keyframes */
        @keyframes fadeIn {{ from {{ opacity: 0; }} to {{ opacity: 1; }} }}
        @keyframes slideUp {{ from {{ transform: translateY(20px); opacity: 0; }} to {{ transform: translateY(0); opacity: 1; }} }}
        @keyframes slideDown {{ from {{ transform: translateY(-20px); opacity: 0; }} to {{ transform: translateY(0); opacity: 1; }} }}
        @keyframes slideInLeft {{ from {{ transform: translateX(-20px); opacity: 0; }} to {{ transform: translateX(0); opacity: 1; }} }}
        @keyframes slideInRight {{ from {{ transform: translateX(20px); opacity: 0; }} to {{ transform: translateX(0); opacity: 1; }} }}
        @keyframes scaleIn {{ from {{ transform: scale(0.95); opacity: 0; }} to {{ transform: scale(1); opacity: 1; }} }}
        @keyframes scaleUp {{ from {{ transform: scale(0.8); opacity: 0; }} to {{ transform: scale(1); opacity: 1; }} }}
        @keyframes rotateIn {{ from {{ transform: rotate(-10deg) scale(0.9); opacity: 0; }} to {{ transform: rotate(0deg) scale(1); opacity: 1; }} }}
        @keyframes bounceIn {{ 0% {{ transform: scale(0.3); opacity: 0; }} 50% {{ transform: scale(1.05); }} 70% {{ transform: scale(0.9); }} 100% {{ transform: scale(1); opacity: 1; }} }}
        @keyframes flipIn {{ from {{ transform: perspective(400px) rotateX(-90deg); opacity: 0; }} 40% {{ transform: perspective(400px) rotateX(10deg); }} 70% {{ transform: perspective(400px) rotateX(-5deg); }} to {{ transform: perspective(400px) rotateX(0deg); opacity: 1; }} }}

        .animate-fade-in {{ animation: fadeIn 0.5s ease-out forwards; }}
        .animate-slide-up {{ animation: slideUp 0.5s ease-out forwards; }}
        .animate-slide-down {{ animation: slideDown 0.5s ease-out forwards; }}
        .animate-slide-in-left {{ animation: slideInLeft 0.5s ease-out forwards; }}
        .animate-slide-in-right {{ animation: slideInRight 0.5s ease-out forwards; }}
        .animate-scale-in {{ animation: scaleIn 0.5s ease-out forwards; }}
        .animate-scale-up {{ animation: scaleUp 0.5s ease-out forwards; }}
        .animate-rotate-in {{ animation: rotateIn 0.5s ease-out forwards; }}
        .animate-bounce-in {{ animation: bounceIn 0.6s ease-out forwards; }}
        .animate-flip-in {{ animation: flipIn 0.6s ease-out forwards; }}

        /* Animation duration modifiers */
        .animate-fast {{ animation-duration: 0.3s !important; }}
        .animate-slow {{ animation-duration: 1s !important; }}

        /* Hover effects */
        .hover-lift {{ transition: transform 0.3s ease, box-shadow 0.3s ease; }}
        .hover-lift:hover {{ transform: translateY(-4px); box-shadow: 0 10px 25px -5px rgba(0, 0, 0, 0.3); }}
        .hover-glow {{ transition: box-shadow 0.3s ease; }}
        .hover-glow:hover {{ box-shadow: 0 0 20px rgba(0, 128, 255, 0.4); }}
        .hover-scale {{ transition: transform 0.3s ease; }}
        .hover-scale:hover {{ transform: scale(1.05); }}
        .hover-tilt {{ transition: transform 0.3s ease; }}
        .hover-tilt:hover {{ transform: perspective(500px) rotateX(5deg) rotateY(5deg); }}

        /* Image filters */
        .filter-grayscale {{ filter: grayscale(100%); }}
        .filter-sepia {{ filter: sepia(100%); }}
        .filter-blur {{ filter: blur(2px); }}
        .filter-brightness {{ filter: brightness(1.2); }}
        .filter-contrast {{ filter: contrast(1.3); }}
        .filter-saturate {{ filter: saturate(1.5); }}

        /* Button gradient variant */
        .btn-gradient {{ background: linear-gradient(135deg, {primary_color}, {secondary_color}); border: none; color: white; }}
        .btn-gradient:hover {{ opacity: 0.9; }}
    </style>
</head>
<body class="bg-base-100 text-base-content min-h-screen">
    {"".join(sections_html) if sections_html else '<div class="flex items-center justify-center h-screen text-base-content/50">Add sections to preview your page</div>'}
</body>
</html>'''


def _render_section_html(section: dict, primary_color: str, secondary_color: str) -> str:
    """Render a section to HTML based on its type.

    Uses light theme to match the visual builder canvas (white backgrounds, dark text).
    """
    section_type = section.get("type", "")
    content = section.get("content", {})
    settings = section.get("settings", {})

    # Get custom background color from settings if set
    custom_bg = settings.get("backgroundColor", "")

    # Get animation class from settings
    animation = settings.get("animation", "none")
    animation_delay = settings.get("animationDelay", 0)
    animation_duration = settings.get("animationDuration", "normal")
    animation_class = f"animate-{animation}" if animation and animation != "none" else ""
    if animation_duration == "fast":
        animation_class += " animate-fast"
    elif animation_duration == "slow":
        animation_class += " animate-slow"
    animation_style = f"animation-delay: {animation_delay}ms;" if animation_delay > 0 else ""

    # Hover effects
    hover_animation = settings.get("hoverAnimation", "none")
    hover_class = f"hover-{hover_animation}" if hover_animation and hover_animation != "none" else ""

    # Shadow and border radius
    shadow = settings.get("shadow", "none")
    shadow_class = f"shadow-{shadow}" if shadow and shadow != "none" else ""
    border_radius = settings.get("borderRadius", "none")
    border_radius_class = f"rounded-{border_radius}" if border_radius and border_radius != "none" else ""

    # Button variant
    button_variant = settings.get("buttonVariant", "default")
    button_variant_classes = {
        "default": "btn btn-secondary",
        "outline": "btn btn-outline btn-secondary",
        "ghost": "btn btn-ghost",
        "link": "btn btn-link",
        "gradient": "btn btn-gradient"
    }
    button_class = button_variant_classes.get(button_variant, "btn btn-secondary")

    # Image filter
    image_filter = settings.get("imageFilter", "none")
    image_filter_class = f"filter-{image_filter}" if image_filter and image_filter != "none" else ""

    # Combine common classes
    common_classes = f"{animation_class} {hover_class} {shadow_class} {border_radius_class}".strip()

    if section_type == "hero":
        # Support both old field names (ctaText) and new ones (buttonText)
        button_text = content.get("buttonText") or content.get("ctaText", "Get Started")
        button_link = content.get("buttonLink") or content.get("ctaLink", "#")
        bg_image = content.get("backgroundImage", "")
        variant = settings.get("variant", "centered")

        # Hero uses primary color by default (DaisyUI), or custom bg
        bg_style = f'style="background-color: {custom_bg}; {animation_style}"' if custom_bg else f'style="{animation_style}"' if animation_style else ''
        bg_class = '' if custom_bg else 'bg-primary'

        # Image overlay support
        image_overlay = settings.get("imageOverlay", "none")
        image_overlay_opacity = settings.get("imageOverlayOpacity", 50) / 100
        overlay_html = ""
        if image_overlay and image_overlay != "none" and bg_image:
            if image_overlay == "dark":
                overlay_html = f'<div class="absolute inset-0 bg-black" style="opacity: {image_overlay_opacity}"></div>'
            elif image_overlay == "light":
                overlay_html = f'<div class="absolute inset-0 bg-white" style="opacity: {image_overlay_opacity}"></div>'
            elif image_overlay == "gradient":
                overlay_html = f'<div class="absolute inset-0 bg-gradient-to-b from-transparent to-black" style="opacity: {image_overlay_opacity}"></div>'

        # Variant: split-left or split-right
        if variant in ("split-left", "split-right"):
            is_left = variant == "split-left"
            return f'''
<section class="flex {'flex-row' if is_left else 'flex-row-reverse'} min-h-[400px] {common_classes}" {f'style="{animation_style}"' if animation_style else ''}>
    <div class="flex-1 flex flex-col justify-center p-8 {bg_class}" {bg_style}>
        <h1 class="text-3xl font-bold text-primary-content mb-4">{content.get("headline", "Your Headline Here")}</h1>
        <p class="text-lg text-primary-content/90 mb-6">{content.get("subheadline", "Add your compelling subheadline here")}</p>
        <a href="{button_link}" class="{button_class} w-fit">{button_text}</a>
    </div>
    <div class="flex-1 relative">
        {f'<img src="{bg_image}" alt="" class="w-full h-full object-cover {image_filter_class}">' if bg_image else '<div class="w-full h-full bg-base-300"></div>'}
        {overlay_html}
    </div>
</section>'''

        # Variant: minimal
        if variant == "minimal":
            return f'''
<section class="py-16 px-8 text-center {'' if custom_bg else 'bg-base-100'} {common_classes}" {bg_style}>
    <h1 class="text-4xl font-bold text-base-content mb-4">{content.get("headline", "Your Headline Here")}</h1>
    <p class="text-xl text-base-content/70 mb-8 max-w-2xl mx-auto">{content.get("subheadline", "Add your compelling subheadline here")}</p>
    <a href="{button_link}" class="{button_class}">{button_text}</a>
</section>'''

        # Variant: fullscreen
        if variant == "fullscreen":
            return f'''
<section class="relative min-h-[500px] flex items-center justify-center rounded-lg overflow-hidden {common_classes}" {f'style="{animation_style}"' if animation_style else ''}>
    {f'<img src="{bg_image}" alt="" class="absolute inset-0 w-full h-full object-cover {image_filter_class}">' if bg_image else ''}
    {overlay_html if bg_image else ''}
    <div class="relative z-10 max-w-4xl mx-auto text-center px-8 {'text-white' if bg_image else ''}">
        <h1 class="text-4xl md:text-5xl font-bold mb-6">{content.get("headline", "Your Headline Here")}</h1>
        <p class="text-xl opacity-90 mb-8 max-w-3xl mx-auto">{content.get("subheadline", "Add your compelling subheadline here")}</p>
        <a href="{button_link}" class="{button_class}">{button_text}</a>
    </div>
</section>'''

        # Default centered variant - only show single button (matches frontend registry)
        return f'''
<section class="relative min-h-[400px] flex items-center justify-center px-6 py-16 rounded-lg overflow-hidden {bg_class} {common_classes}" {bg_style}>
    {f'<img src="{bg_image}" alt="" class="absolute inset-0 w-full h-full object-cover opacity-40 {image_filter_class}">' if bg_image else ''}
    {overlay_html}
    <div class="relative z-10 max-w-4xl mx-auto text-center">
        <h1 class="text-4xl md:text-5xl font-bold mb-4 text-primary-content">
            {content.get("headline", "Your Headline Here")}
        </h1>
        <p class="text-lg md:text-xl text-primary-content/90 mb-6 max-w-2xl mx-auto">
            {content.get("subheadline", "Add your compelling subheadline here")}
        </p>
        <a href="{button_link}" class="{button_class}">
            {button_text}
        </a>
    </div>
</section>'''

    elif section_type == "features":
        # Support both old field names (items) and new ones (features)
        items = content.get("features") or content.get("items", [])
        columns = settings.get("columns", 3)
        grid_cols_map = {1: "grid-cols-1", 2: "grid-cols-2", 3: "grid-cols-3", 4: "grid-cols-4", 5: "grid-cols-5", 6: "grid-cols-6"}
        grid_cols = grid_cols_map.get(columns, "grid-cols-3")
        variant = settings.get("variant", "default")

        # Card variant classes
        card_variant_map = {
            "default": "p-4 bg-base-200 rounded-lg",
            "bordered": "p-4 bg-base-100 rounded-lg border-2 border-base-300",
            "elevated": "p-4 bg-base-100 rounded-lg shadow-lg",
            "glass": "p-4 bg-base-100/50 backdrop-blur rounded-lg border border-base-300/50",
            "compact": "p-3 bg-base-200 rounded",
        }
        card_classes = card_variant_map.get(variant, card_variant_map["default"])

        items_html = "".join([f'''
<div class="{card_classes} text-center">
    <div class="w-10 h-10 bg-primary/20 rounded-full mx-auto mb-3 flex items-center justify-center">
        <div class="w-5 h-5 bg-primary rounded"></div>
    </div>
    <h3 class="font-medium text-base-content">{item.get("title", "Feature")}</h3>
    <p class="text-sm text-base-content/60 mt-1">{item.get("description", "Feature description")}</p>
</div>''' for item in items[:6]])

        section_style = f'style="{animation_style}"' if animation_style else ''

        return f'''
<section class="px-6 py-8 bg-base-100 {common_classes}" {section_style}>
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
        # Support both old field names (items with author/avatar) and new ones (testimonials with name/image)
        items = content.get("testimonials") or content.get("items", [])

        # Use custom bg or default base-200
        bg_style = f'style="background-color: {custom_bg}; {animation_style}"' if custom_bg else f'style="{animation_style}"' if animation_style else ''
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
            {items_html if items_html else '<div class="col-span-2 text-center text-base-content/50">Add testimonials to display here</div>'}
        </div>
    </div>
</section>'''

    elif section_type == "cta":
        # Support both old field names and new ones
        button_text = content.get("buttonText") or content.get("ctaText", "Get Started Now")
        button_link = content.get("buttonLink") or content.get("ctaLink", "#")
        description = content.get("description") or content.get("subheadline", "Join thousands of satisfied customers")

        # CTA uses secondary color by default (DaisyUI), or custom bg
        bg_style = f'style="background-color: {custom_bg}; {animation_style}"' if custom_bg else f'style="{animation_style}"' if animation_style else ''
        bg_class = '' if custom_bg else 'bg-secondary'

        return f'''
<section class="px-6 py-12 text-center rounded-lg {bg_class} {animation_class}" {bg_style}>
    <div class="max-w-4xl mx-auto">
        <h2 class="text-2xl font-bold text-secondary-content mb-2">{content.get("headline", "Ready to Get Started?")}</h2>
        <p class="text-secondary-content/90 mb-6">{description}</p>
        <a href="{button_link}" class="btn btn-primary">
            {button_text}
        </a>
    </div>
</section>'''

    elif section_type == "about":
        # Support both field names: content (new) and description (old)
        about_content = content.get("content") or content.get("description", "Tell your story here...")
        section_style = f'style="{animation_style}"' if animation_style else ''
        return f'''
<section class="px-6 py-8 bg-base-100 {animation_class}" {section_style}>
    <div class="max-w-6xl mx-auto">
        <div class="flex gap-8 items-center">
            <div class="flex-1">
                <h2 class="text-2xl font-bold text-base-content mb-4">{content.get("title", "About Us")}</h2>
                <p class="text-base-content/70 leading-relaxed whitespace-pre-line">{about_content}</p>
                {f'<a href="{content.get("ctaLink", "#")}" class="btn btn-primary mt-4">{content.get("ctaText")}</a>' if content.get("ctaText") else ''}
            </div>
            <div class="w-1/3">
                {f'<img src="{content.get("image")}" alt="" class="aspect-square rounded-lg object-cover">' if content.get("image") else '<div class="aspect-square bg-base-300 rounded-lg"></div>'}
            </div>
        </div>
    </div>
</section>'''

    elif section_type == "team":
        members = content.get("members", [])
        section_style = f'style="{animation_style}"' if animation_style else ''
        members_html = "".join([f'''
<div class="text-center">
    {f'<img src="{member.get("image") or member.get("avatar")}" alt="{member.get("name")}" class="w-24 h-24 rounded-full mx-auto mb-3 object-cover">' if (member.get("image") or member.get("avatar")) else '<div class="w-24 h-24 bg-base-300 rounded-full mx-auto mb-3"></div>'}
    <div class="font-medium text-base-content">{member.get("name", "Team Member")}</div>
    <div class="text-sm text-base-content/60">{member.get("role", "")}</div>
</div>''' for member in members[:4]])

        return f'''
<section class="px-6 py-8 bg-base-100 {common_classes}" {section_style}>
    <div class="max-w-6xl mx-auto">
        <h2 class="text-2xl font-bold text-base-content text-center mb-8">{content.get("title", "Our Team")}</h2>
        <div class="grid grid-cols-3 gap-6">
            {members_html if members_html else '<div class="col-span-3 text-center text-base-content/50">Add team members to display here</div>'}
        </div>
    </div>
</section>'''

    elif section_type == "services":
        # Support both field names: services (new) and items (old)
        items = content.get("services") or content.get("items", [])
        section_style = f'style="{animation_style}"' if animation_style else ''
        variant = settings.get("variant", "default")
        card_variant_map = {
            "default": "card bg-base-100 border border-base-300",
            "bordered": "card bg-base-100 border-2 border-base-300",
            "elevated": "card bg-base-100 shadow-lg",
            "glass": "card bg-base-100/50 backdrop-blur border border-base-300/50",
            "compact": "card bg-base-200",
        }
        card_classes = card_variant_map.get(variant, card_variant_map["default"])

        items_html = "".join([f'''
<div class="{card_classes}">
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
<section class="px-6 py-8 bg-base-100 {common_classes}" {section_style}>
    <div class="max-w-6xl mx-auto">
        <h2 class="text-2xl font-bold text-base-content text-center mb-8">{content.get("title", "Our Services")}</h2>
        <div class="grid grid-cols-3 gap-6">
            {items_html if items_html else '<div class="col-span-3 text-center text-base-content/50">Add services to display here</div>'}
        </div>
    </div>
</section>'''

    elif section_type == "contact":
        show_form = content.get("showForm", True)
        section_style = f'style="{animation_style}"' if animation_style else ''
        return f'''
<section class="px-6 py-8 bg-base-100 {common_classes}" {section_style}>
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

        # Footer uses neutral color by default (DaisyUI), or custom bg
        bg_style = f'style="background-color: {custom_bg}"' if custom_bg else ''
        bg_class = '' if custom_bg else 'bg-neutral text-neutral-content'

        # Get company name from companyName or logo field
        company_name = content.get("companyName") or content.get("logo", "Company")
        tagline = content.get("tagline", "")
        copyright_text = content.get("copyright", f"© {company_name}. All rights reserved.")

        # Social links
        show_social = content.get("showSocial", True) or content.get("twitter") or content.get("linkedin")
        social_html = ""
        if show_social:
            social_html = '<div class="flex gap-3">'
            if content.get("twitter"):
                social_html += f'<a href="{content.get("twitter")}" class="btn btn-circle btn-ghost btn-sm"><svg class="w-4 h-4" fill="currentColor" viewBox="0 0 24 24"><path d="M18.244 2.25h3.308l-7.227 8.26 8.502 11.24H16.17l-5.214-6.817L4.99 21.75H1.68l7.73-8.835L1.254 2.25H8.08l4.713 6.231zm-1.161 17.52h1.833L7.084 4.126H5.117z"/></svg></a>'
            if content.get("linkedin"):
                social_html += f'<a href="{content.get("linkedin")}" class="btn btn-circle btn-ghost btn-sm"><svg class="w-4 h-4" fill="currentColor" viewBox="0 0 24 24"><path d="M20.447 20.452h-3.554v-5.569c0-1.328-.027-3.037-1.852-3.037-1.853 0-2.136 1.445-2.136 2.939v5.667H9.351V9h3.414v1.561h.046c.477-.9 1.637-1.85 3.37-1.85 3.601 0 4.267 2.37 4.267 5.455v6.286zM5.337 7.433c-1.144 0-2.063-.926-2.063-2.065 0-1.138.92-2.063 2.063-2.063 1.14 0 2.064.925 2.064 2.063 0 1.139-.925 2.065-2.064 2.065zm1.782 13.019H3.555V9h3.564v11.452zM22.225 0H1.771C.792 0 0 .774 0 1.729v20.542C0 23.227.792 24 1.771 24h20.451C23.2 24 24 23.227 24 22.271V1.729C24 .774 23.2 0 22.222 0h.003z"/></svg></a>'
            if not content.get("twitter") and not content.get("linkedin"):
                social_html += '<div class="w-8 h-8 bg-neutral-focus rounded-full"></div><div class="w-8 h-8 bg-neutral-focus rounded-full"></div><div class="w-8 h-8 bg-neutral-focus rounded-full"></div>'
            social_html += '</div>'

        return f'''
<footer class="footer px-6 py-8 {bg_class}" {bg_style}>
    <div class="max-w-6xl mx-auto w-full">
        <div class="flex justify-between items-start w-full">
            <div>
                <div class="text-xl font-bold">{company_name}</div>
                {f'<div class="opacity-70 mt-1">{tagline}</div>' if tagline else ''}
            </div>
            <div class="flex gap-6">
                {links_html}
            </div>
            {social_html}
        </div>
        <div class="mt-8 pt-6 border-t border-base-content/20 text-sm opacity-60 text-center w-full">
            {copyright_text}
        </div>
    </div>
</footer>'''

    elif section_type == "navbar":
        links = content.get("links", [])

        # Handle logo - can be either text or image URL
        logo = content.get("logo", "")
        logo_text = content.get("logoText", "Brand")

        # Check if logo is a URL (image)
        is_logo_url = logo and (logo.startswith("http://") or logo.startswith("https://") or logo.startswith("/"))

        # Check for custom background color
        has_custom_bg = bool(custom_bg)

        links_html = "".join([f'<li><a href="{link.get("url", "#")}" class="text-base-content/70 hover:text-base-content">{link.get("label", "Link")}</a></li>' for link in links])

        if is_logo_url:
            logo_html = f'<img src="{logo}" alt="{logo_text}" class="h-8 object-contain">'
        else:
            logo_html = f'<span class="text-xl font-bold text-base-content">{logo_text or logo or "Brand"}</span>'

        # Background styling
        bg_style = f'style="background-color: {custom_bg}"' if has_custom_bg else ''
        bg_class = '' if has_custom_bg else 'bg-base-100'

        return f'''
<div class="navbar {bg_class} shadow-sm" {bg_style}>
    <div class="navbar-start">
        {logo_html}
    </div>
    <div class="navbar-center flex">
        <ul class="menu menu-horizontal px-1">
            {links_html}
        </ul>
    </div>
    <div class="navbar-end">
        {f'<a href="{content.get("ctaLink", "#")}" class="btn btn-primary btn-sm">{content.get("ctaText")}</a>' if content.get("ctaText") or content.get("showCta") else ''}
    </div>
</div>'''

    elif section_type == "projects":
        items = content.get("projects") or content.get("items", [])
        section_style = f'style="{animation_style}"' if animation_style else ''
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
<section class="px-6 py-8 bg-base-100 {common_classes}" {section_style}>
    <div class="max-w-6xl mx-auto">
        <h2 class="text-2xl font-bold text-base-content text-center mb-8">{content.get("title", "Our Projects")}</h2>
        <div class="grid grid-cols-3 gap-4">
            {items_html if items_html else ''.join(['<div class="aspect-video bg-base-300 rounded-lg"></div>' for _ in range(3)])}
        </div>
    </div>
</section>'''

    elif section_type == "gallery":
        images = content.get("images", [])
        section_style = f'style="{animation_style}"' if animation_style else ''
        # Handle both array of strings and array of objects
        images_html = ""
        for i, img in enumerate(images[:6]):
            if isinstance(img, str) and img:
                images_html += f'<img src="{img}" alt="Gallery {i+1}" class="aspect-square rounded-lg object-cover">'
            elif isinstance(img, dict) and img.get("url"):
                images_html += f'<img src="{img.get("url")}" alt="{img.get("alt", f"Gallery {i+1}")}" class="aspect-square rounded-lg object-cover">'
            else:
                images_html += '<div class="aspect-square bg-base-300 rounded-lg"></div>'

        return f'''
<section class="px-6 py-8 bg-base-100 {common_classes}" {section_style}>
    <div class="max-w-6xl mx-auto">
        <h2 class="text-2xl font-bold text-base-content text-center mb-8">{content.get("title", "Gallery")}</h2>
        <div class="grid grid-cols-3 gap-2">
            {images_html if images_html else ''.join(['<div class="aspect-square bg-base-300 rounded-lg"></div>' for _ in range(6)])}
        </div>
    </div>
</section>'''

    elif section_type == "faq":
        items = content.get("items") or content.get("questions", [])
        section_style = f'style="{animation_style}"' if animation_style else ''
        items_html = "".join([f'''
<div class="collapse collapse-arrow bg-base-200">
    <input type="radio" name="faq-accordion" {'checked="checked"' if i == 0 else ''}>
    <div class="collapse-title font-medium text-base-content">{item.get("question", "Question?")}</div>
    <div class="collapse-content text-base-content/70">
        <p>{item.get("answer", "Answer goes here...")}</p>
    </div>
</div>''' for i, item in enumerate(items[:6])])

        return f'''
<section class="px-6 py-8 bg-base-100 {common_classes}" {section_style}>
    <div class="max-w-2xl mx-auto">
        <h2 class="text-2xl font-bold text-base-content text-center mb-8">{content.get("title", "Frequently Asked Questions")}</h2>
        <div class="space-y-2">
            {items_html if items_html else '<div class="text-center text-base-content/50">Add FAQ items to display here</div>'}
        </div>
    </div>
</section>'''

    elif section_type == "coming-soon":
        # Coming-soon uses lime gradient like builder
        bg_style = f'style="background-color: {custom_bg}"' if custom_bg else ''
        bg_class = '' if custom_bg else 'bg-gradient-to-br from-lime-500 to-amber-500'

        return f'''
<section class="min-h-[400px] flex items-center justify-center px-6 py-16 rounded-lg {bg_class}" {bg_style}>
    <div class="max-w-2xl mx-auto text-center">
        <h1 class="text-4xl md:text-5xl font-bold mb-4 text-white">
            {content.get("headline", "Coming Soon")}
        </h1>
        <p class="text-lg text-white/90 mb-6">{content.get("description", content.get("subheadline", "We're working on something amazing. Stay tuned!"))}</p>
        {f'<p class="text-lg text-white font-semibold mb-6">{content.get("launchDate")}</p>' if content.get("launchDate") else ''}
        {f"""<div class="flex flex-col sm:flex-row gap-3 max-w-md mx-auto">
            <div class="flex-1 h-12 bg-white/20 rounded-lg"></div>
            <div class="h-12 px-6 bg-white text-gray-900 rounded-lg flex items-center justify-center font-medium">Notify Me</div>
        </div>""" if content.get("showEmailCapture", True) else ""}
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

    # Default/unknown section type
    return f'''
<section class="px-6 py-8 bg-gray-100">
    <div class="max-w-4xl mx-auto text-center">
        <p class="text-gray-500">Unknown section type: {section_type}</p>
    </div>
</section>'''


@router.get("/{website_id}/preview")
async def get_website_preview(
    website_id: int,
    token: Optional[str] = None,
    db: Session = Depends(get_marketing_db)
):
    """
    Generate a full website preview with navigation between pages.

    Returns HTML with all pages embedded and a navigation system.
    This is for local preview before deploying to GitHub/Vercel.

    Supports token via query param for opening in new browser tab.
    """
    from fastapi.responses import HTMLResponse
    from app.core.security import decode_access_token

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
        print(f"[PREVIEW] Page '{page.name}' (id={page.id}) has {len(page.sections or [])} sections")
        for section in (page.sections or []):
            content = section.get('content', {})
            content_preview = {k: str(v)[:50] + '...' if len(str(v)) > 50 else v for k, v in content.items() if k in ['headline', 'title', 'logoText', 'buttonText', 'logo']}
            print(f"[PREVIEW]   - {section.get('type')}: {content_preview}")
            section_html = _render_section_html(section, primary_color, secondary_color)
            sections_html.append(section_html)

        pages_data.append({
            "id": page.id,
            "name": page.name,
            "path": page.path,
            "show_in_nav": page.show_in_nav,
            "html": "\n".join(sections_html)
        })

    # Build pages container HTML - just render each page's sections directly
    # The navbar section in the page will handle navigation styling
    pages_html = "\n".join([
        f'<div id="page-{p["path"].replace("/", "-")}" class="page-content" style="display: none;">{p["html"]}</div>'
        for p in pages_data
    ])

    # Full preview HTML with navigation
    first_page_path = pages_data[0]["path"] if pages_data else "/"

    preview_html = f'''<!DOCTYPE html>
<html lang="en" data-theme="{daisy_theme}">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>{website.name} - Preview</title>
    <!-- Tailwind + DaisyUI via CDN (combined build) -->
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

        /* Animation keyframes */
        @keyframes fadeIn {{ from {{ opacity: 0; }} to {{ opacity: 1; }} }}
        @keyframes slideUp {{ from {{ transform: translateY(20px); opacity: 0; }} to {{ transform: translateY(0); opacity: 1; }} }}
        @keyframes slideDown {{ from {{ transform: translateY(-20px); opacity: 0; }} to {{ transform: translateY(0); opacity: 1; }} }}
        @keyframes slideInLeft {{ from {{ transform: translateX(-20px); opacity: 0; }} to {{ transform: translateX(0); opacity: 1; }} }}
        @keyframes slideInRight {{ from {{ transform: translateX(20px); opacity: 0; }} to {{ transform: translateX(0); opacity: 1; }} }}
        @keyframes scaleIn {{ from {{ transform: scale(0.95); opacity: 0; }} to {{ transform: scale(1); opacity: 1; }} }}

        .animate-fade-in {{ animation: fadeIn 0.5s ease-out forwards; }}
        .animate-slide-up {{ animation: slideUp 0.5s ease-out forwards; }}
        .animate-slide-down {{ animation: slideDown 0.5s ease-out forwards; }}
        .animate-slide-in-left {{ animation: slideInLeft 0.5s ease-out forwards; }}
        .animate-slide-in-right {{ animation: slideInRight 0.5s ease-out forwards; }}
        .animate-scale-in {{ animation: scaleIn 0.5s ease-out forwards; }}

        /* Hover effects */
        .hover-lift {{ transition: transform 0.3s ease, box-shadow 0.3s ease; }}
        .hover-lift:hover {{ transform: translateY(-4px); box-shadow: 0 10px 25px -5px rgba(0, 0, 0, 0.3); }}
    </style>
</head>
<body class="bg-base-100 text-base-content min-h-screen">
    <!-- Preview Banner (minimal) -->
    <div class="fixed top-0 left-0 right-0 z-50 bg-gradient-to-r from-[{primary_color}] to-[{secondary_color}] text-black py-1 px-4 text-center text-xs font-medium">
        Preview Mode - {website.name}
    </div>

    <!-- Page Content -->
    <main class="pt-6">
        {pages_html}
    </main>

    <script>
        function showPage(path) {{
            // Hide all pages
            document.querySelectorAll('.page-content').forEach(el => el.style.display = 'none');
            // Show selected page
            const pageId = 'page-' + path.replace('/', '-');
            const pageEl = document.getElementById(pageId);
            if (pageEl) pageEl.style.display = 'block';
            // Update nav active state
            document.querySelectorAll('.nav-link').forEach(el => el.classList.remove('active'));
            document.querySelector('.nav-link[data-page="' + path + '"]')?.classList.add('active');
            // Scroll to top
            window.scrollTo(0, 0);
        }}
        // Show first page on load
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


@router.post("/{website_id}/generate")
async def generate_website_code(
    website_id: int,
    org: OrganizationContext = Depends(get_current_organization),
    current_user: User = Depends(get_current_clearpath_employee),
    db: Session = Depends(get_marketing_db)
):
    """
    Generate the full Next.js project code for a website.

    Returns a ZIP file with all project files ready for deployment.
    """
    set_rls_context(db, org.organization_id, org.is_platform_superadmin)
    from fastapi.responses import StreamingResponse
    import zipfile
    import io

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


def _generate_nextjs_project(website: Website) -> Dict[str, str]:
    """Generate all files for a Next.js project."""
    theme = website.theme_config or {}
    primary_color = theme.get("primaryColor", "#84cc16")
    secondary_color = theme.get("secondaryColor", "#f59e0b")

    files = {}

    # package.json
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

    # tailwind.config.ts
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

    # postcss.config.js
    files["postcss.config.js"] = '''module.exports = {
  plugins: {
    tailwindcss: {},
    autoprefixer: {},
  },
}'''

    # tsconfig.json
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

    # next.config.js
    files["next.config.js"] = '''/** @type {import('next').NextConfig} */
const nextConfig = {
  images: {
    remotePatterns: [
      { protocol: 'https', hostname: '**' }
    ]
  }
}

module.exports = nextConfig'''

    # app/globals.css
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

    # app/layout.tsx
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
            # Convert /about to app/about/page.tsx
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
    # For now, return the HTML preview as JSX-compatible code
    html = _render_section_html(section, primary_color, secondary_color)

    # Basic HTML to JSX conversion
    jsx = html.replace('class=', 'className=')
    jsx = jsx.replace('for=', 'htmlFor=')
    jsx = jsx.replace('<!DOCTYPE html>', '')
    jsx = jsx.replace('<html lang="en">', '')
    jsx = jsx.replace('</html>', '')
    jsx = jsx.replace('<head>', '')
    jsx = jsx.replace('</head>', '')
    jsx = jsx.replace('<body>', '')
    jsx = jsx.replace('</body>', '')

    return f"      {jsx.strip()}"


# =============================================================================
# DEPLOYMENT ENDPOINTS
# =============================================================================

class DeployRequest(BaseModel):
    """Request to deploy a website"""
    repo_name: Optional[str] = Field(None, description="Custom repo name (defaults to website name)")
    private: bool = Field(default=True, description="Make the repo private")


class DeploymentResponse(BaseModel):
    """Deployment response"""
    id: int
    website_id: int
    github_repo: Optional[str]
    vercel_project_id: Optional[str]
    status: str
    preview_url: Optional[str]
    production_url: Optional[str]
    build_logs: Optional[str]
    deployed_at: Optional[datetime]
    created_at: datetime


@router.post("/{website_id}/deploy", response_model=DeploymentResponse)
async def deploy_website(
    website_id: int,
    request: DeployRequest = None,
    org: OrganizationContext = Depends(get_current_organization),
    current_user: User = Depends(get_current_clearpath_employee),
    db: Session = Depends(get_marketing_db)
):
    """
    Deploy a website to GitHub + Vercel.

    Process:
    1. Generate Next.js project files
    2. Create GitHub repository (if needed)
    3. Push code to GitHub
    4. Create/link Vercel project
    5. Deployment triggers automatically on push

    Returns deployment details with preview URL.
    """
    set_rls_context(db, org.organization_id, org.is_platform_superadmin)
    from app.integrations.github_client import github_client
    from app.integrations.vercel_client import vercel_client

    website = db.query(Website).filter(
        Website.id == website_id,
        Website.user_id == current_user.id
    ).first()

    if not website:
        raise HTTPException(status_code=404, detail="Website not found")

    # Check for required tokens
    if not settings.GITHUB_TOKEN:
        raise HTTPException(status_code=500, detail="GitHub token not configured")
    if not settings.VERCEL_TOKEN:
        raise HTTPException(status_code=500, detail="Vercel token not configured")

    # Generate repo name
    repo_name = request.repo_name if request and request.repo_name else website.name.lower().replace(' ', '-')
    repo_name = ''.join(c if c.isalnum() or c == '-' else '-' for c in repo_name)

    # Create deployment record
    deployment = WebsiteDeployment(
        website_id=website_id,
        status="pending",
        github_repo=repo_name,
    )
    db.add(deployment)
    db.commit()
    db.refresh(deployment)

    try:
        # Step 1: Generate project files
        logger.info(f"Generating project files for website {website_id}")
        project_files = _generate_nextjs_project(website)

        # Step 2: Create GitHub repo
        logger.info(f"Creating GitHub repo: {repo_name}")
        deployment.status = "creating_repo"
        db.commit()

        github_repo = await github_client.create_repo(
            name=repo_name,
            description=website.description or f"Website built with ClearPath",
            private=request.private if request else True,
            auto_init=False,
        )

        deployment.github_repo = github_repo.full_name
        db.commit()

        # Step 3: Push code to GitHub
        logger.info(f"Pushing code to {github_repo.full_name}")
        deployment.status = "pushing_code"
        db.commit()

        commit = await github_client.push_files(
            repo_name=repo_name,
            files=project_files,
            commit_message="Initial deployment from ClearPath Website Builder",
            branch="main",
        )

        logger.info(f"Code pushed: {commit.sha}")

        # Step 4: Create Vercel project
        logger.info(f"Creating Vercel project for {github_repo.full_name}")
        deployment.status = "creating_vercel_project"
        db.commit()

        vercel_project = await vercel_client.create_project(
            name=repo_name,
            github_repo=github_repo.full_name,
            framework="nextjs",
        )

        deployment.vercel_project_id = vercel_project.id
        db.commit()

        # Step 5: Wait for deployment to complete (Vercel auto-deploys on push)
        logger.info(f"Waiting for Vercel deployment...")
        deployment.status = "building"
        db.commit()

        # Give Vercel a moment to pick up the push
        import asyncio
        await asyncio.sleep(5)

        # Get the latest deployment
        latest = await vercel_client.get_latest_deployment(vercel_project.id)

        if latest:
            try:
                # Wait for it to complete (with shorter timeout for initial check)
                final_deployment = await vercel_client.wait_for_deployment(
                    latest.id,
                    timeout_seconds=180,
                    poll_interval=5,
                )

                deployment.status = "live"
                deployment.preview_url = final_deployment.url
                deployment.production_url = final_deployment.alias_urls[0] if final_deployment.alias_urls else final_deployment.url
                deployment.deployed_at = datetime.now()

            except TimeoutError:
                # Deployment is still building but we can return
                deployment.status = "building"
                deployment.preview_url = latest.url

            except ValueError as e:
                deployment.status = "failed"
                deployment.build_logs = str(e)
        else:
            # No deployment found yet, might still be queued
            deployment.status = "pending"

        # Update website status
        if deployment.status == "live":
            website.status = "published"

        db.commit()
        db.refresh(deployment)

        logger.info(f"Deployment complete: {deployment.preview_url}")

        return DeploymentResponse(
            id=deployment.id,
            website_id=deployment.website_id,
            github_repo=deployment.github_repo,
            vercel_project_id=deployment.vercel_project_id,
            status=deployment.status,
            preview_url=deployment.preview_url,
            production_url=deployment.production_url,
            build_logs=deployment.build_logs,
            deployed_at=deployment.deployed_at,
            created_at=deployment.created_at,
        )

    except Exception as e:
        logger.error(f"Deployment failed: {e}")
        deployment.status = "failed"
        deployment.build_logs = str(e)
        db.commit()
        raise HTTPException(status_code=500, detail=f"Deployment failed: {str(e)}")


@router.get("/{website_id}/deployments", response_model=List[DeploymentResponse])
async def list_deployments(
    website_id: int,
    org: OrganizationContext = Depends(get_current_organization),
    current_user: User = Depends(get_current_clearpath_employee),
    db: Session = Depends(get_marketing_db)
):
    """List all deployments for a website."""
    set_rls_context(db, org.organization_id, org.is_platform_superadmin)
    website = db.query(Website).filter(
        Website.id == website_id,
        Website.user_id == current_user.id
    ).first()

    if not website:
        raise HTTPException(status_code=404, detail="Website not found")

    return [
        DeploymentResponse(
            id=d.id,
            website_id=d.website_id,
            github_repo=d.github_repo,
            vercel_project_id=d.vercel_project_id,
            status=d.status,
            preview_url=d.preview_url,
            production_url=d.production_url,
            build_logs=d.build_logs,
            deployed_at=d.deployed_at,
            created_at=d.created_at,
        )
        for d in website.deployments
    ]


@router.get("/deployments/{deployment_id}/status", response_model=DeploymentResponse)
async def get_deployment_status(
    deployment_id: int,
    org: OrganizationContext = Depends(get_current_organization),
    current_user: User = Depends(get_current_clearpath_employee),
    db: Session = Depends(get_marketing_db)
):
    """Get the current status of a deployment."""
    set_rls_context(db, org.organization_id, org.is_platform_superadmin)
    from app.integrations.vercel_client import vercel_client

    deployment = db.query(WebsiteDeployment).join(Website).filter(
        WebsiteDeployment.id == deployment_id,
        Website.user_id == current_user.id
    ).first()

    if not deployment:
        raise HTTPException(status_code=404, detail="Deployment not found")

    # If still building, check Vercel for updates
    if deployment.status == "building" and deployment.vercel_project_id:
        try:
            latest = await vercel_client.get_latest_deployment(deployment.vercel_project_id)
            if latest:
                if latest.state == "READY":
                    deployment.status = "live"
                    deployment.preview_url = latest.url
                    deployment.production_url = latest.alias_urls[0] if latest.alias_urls else latest.url
                    deployment.deployed_at = datetime.now()
                    db.commit()
                elif latest.state == "ERROR":
                    deployment.status = "failed"
                    db.commit()
        except Exception as e:
            logger.warning(f"Failed to check Vercel status: {e}")

    return DeploymentResponse(
        id=deployment.id,
        website_id=deployment.website_id,
        github_repo=deployment.github_repo,
        vercel_project_id=deployment.vercel_project_id,
        status=deployment.status,
        preview_url=deployment.preview_url,
        production_url=deployment.production_url,
        build_logs=deployment.build_logs,
        deployed_at=deployment.deployed_at,
        created_at=deployment.created_at,
    )
