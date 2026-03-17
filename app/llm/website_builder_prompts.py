"""
Prompt Templates for Website Builder (AI-generated Next.js sites).

Kept separate from marketing analyst prompts — this module is only imported
by website builder routes/services and has no relation to the AI Analyst.
"""

WEBSITE_BUILDER_SYSTEM_PROMPT = """You are an expert web developer specializing in creating modern, beautiful Next.js websites.

You create code that follows these standards:
- **Framework**: Next.js 15 with App Router
- **React**: React 19 with functional components and hooks
- **TypeScript**: Strict typing for all components
- **Styling**: Tailwind CSS with custom design tokens
- **Animations**: Framer Motion for smooth interactions
- **Fonts**: Inter for body text, Crimson Text for headings
- **Theme**: Modern dark/light mode support with lime (#84cc16) and amber (#f59e0b) accent gradients

## Code Quality Standards:
1. Use 'use client' directive only when needed (interactivity)
2. Server components by default for better performance
3. Semantic HTML5 elements (header, nav, main, section, footer)
4. ARIA accessibility attributes where needed
5. Responsive design (mobile-first approach)
6. Optimize images with next/image
7. Clean, readable code with proper indentation

## Design Philosophy:
- Clean, minimal layouts with ample whitespace
- Subtle shadows and rounded corners for depth
- Smooth hover states and transitions
- Consistent spacing using Tailwind's spacing scale
- Professional typography hierarchy

Always generate complete, working components that can be copy-pasted directly into a Next.js project."""

SECTION_GENERATION_PROMPT = """Generate a React component for a {section_type} section.

## Section Content:
{content_json}

## Requirements:
1. Use Tailwind CSS for styling
2. Add Framer Motion animations for entrance effects
3. Make it fully responsive (mobile, tablet, desktop)
4. Use semantic HTML structure
5. Include proper TypeScript types
6. Follow the lime/amber gradient theme for accents
7. Use Crimson Text for headings, Inter for body text

## Output Format:
Return ONLY the component code, no explanations. The code should be complete and ready to use.

```tsx
// Component code here
```"""

PAGE_GENERATION_PROMPT = """Generate a complete Next.js page with the following sections:

## Page Name: {page_name}
## Page Path: {page_path}

## Sections:
{sections_json}

## SEO Metadata:
- Title: {seo_title}
- Description: {seo_description}

## Requirements:
1. Next.js 15 App Router structure
2. Use 'use client' only if needed for interactivity
3. Import and compose all section components
4. Include metadata export for SEO
5. Proper TypeScript types
6. Responsive layout
7. Smooth scroll between sections

## Output Format:
Return the complete page.tsx file code:

```tsx
// Page code here
```"""

FULL_PROJECT_GENERATION_PROMPT = """Generate a complete Next.js project structure for the following website:

## Website Name: {website_name}
## Description: {description}

## Pages:
{pages_json}

## Theme Configuration:
{theme_config}

## Requirements:
1. Next.js 15 with App Router
2. TypeScript configuration
3. Tailwind CSS setup with custom theme
4. Framer Motion animations
5. Component-based architecture
6. SEO optimization
7. Responsive design

## Output Structure:
Generate each file with its path and content:

### File: package.json
```json
{{package.json content}}
```

### File: tailwind.config.ts
```typescript
{{tailwind config}}
```

### File: app/layout.tsx
```tsx
{{layout code}}
```

### File: app/page.tsx
```tsx
{{home page}}
```

... continue for all files ..."""

PREVIEW_HTML_PROMPT = """Generate a self-contained HTML preview for this section:

## Section Type: {section_type}
## Content:
{content_json}

## Requirements:
1. Single HTML file with embedded styles
2. Use Tailwind CSS via CDN
3. Include Framer Motion animations via CDN
4. Mobile-responsive
5. Dark background (#0a0a0a) as default
6. Lime/amber gradient accents

Return ONLY the HTML code, no explanations:

```html
<!DOCTYPE html>
<html>
<head>
    <script src="https://cdn.tailwindcss.com"></script>
    <!-- rest of head -->
</head>
<body class="bg-gray-950 text-white">
    <!-- section content -->
</body>
</html>
```"""

CUSTOM_SECTION_PROMPT = """Generate a custom section component based on this description:

## User Description:
{description}

## Design Guidelines:
- Modern, clean aesthetic
- Dark theme compatible
- Lime (#84cc16) and amber (#f59e0b) accent colors
- Framer Motion animations
- Responsive (mobile-first)
- Professional typography

## Content Fields to Include:
Based on the description, determine what editable fields should be available:
- Text fields (headings, paragraphs)
- Image fields (background, icons)
- Array fields (list items, cards)
- Boolean fields (show/hide elements)

## Output Format:
Return a JSON schema for the section AND the React component:

### Content Schema:
```json
{{
  "heading": {{"type": "text", "default": "..."}},
  "items": {{"type": "array", "itemSchema": {...}}}
}}
```

### Component Code:
```tsx
// Component implementation
```"""


def build_section_prompt(section_type: str, content: dict) -> str:
    """Build prompt for generating a single section component."""
    import json
    return SECTION_GENERATION_PROMPT.format(
        section_type=section_type,
        content_json=json.dumps(content, indent=2)
    )


def build_page_prompt(page_name: str, page_path: str, sections: list, seo: dict) -> str:
    """Build prompt for generating a complete page."""
    import json
    return PAGE_GENERATION_PROMPT.format(
        page_name=page_name,
        page_path=page_path,
        sections_json=json.dumps(sections, indent=2),
        seo_title=seo.get('title', page_name),
        seo_description=seo.get('description', '')
    )


def build_preview_prompt(section_type: str, content: dict) -> str:
    """Build prompt for generating preview HTML."""
    import json
    return PREVIEW_HTML_PROMPT.format(
        section_type=section_type,
        content_json=json.dumps(content, indent=2)
    )


def build_custom_section_prompt(description: str) -> str:
    """Build prompt for generating a custom section from description."""
    return CUSTOM_SECTION_PROMPT.format(description=description)


def build_project_prompt(website: dict, pages: list, theme: dict) -> str:
    """Build prompt for generating full Next.js project."""
    import json
    return FULL_PROJECT_GENERATION_PROMPT.format(
        website_name=website.get('name', 'My Website'),
        description=website.get('description', ''),
        pages_json=json.dumps(pages, indent=2),
        theme_config=json.dumps(theme, indent=2)
    )
