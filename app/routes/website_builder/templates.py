"""
Website Builder Templates Configuration

Contains all template definitions, section types, and categories
for the Website Builder feature.
"""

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


# =============================================================================
# SECTION CATEGORIES
# =============================================================================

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


# =============================================================================
# SECTION TYPES (31 total)
# =============================================================================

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
