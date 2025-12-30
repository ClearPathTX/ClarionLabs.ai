/**
 * SectionPreview - Visual preview renderers for each section type
 *
 * These are lightweight HTML representations of what each section will look like.
 * The actual Next.js code generation happens in Phase 4.
 * Uses the section registry for default content.
 */
import type { Section, SectionType, SectionSettings } from '../../types/websiteBuilder'
import { API_URL } from '../../config'
import { getDefaultContent } from '../../config/sectionRegistry'

// Import new preview components
import {
  PricingPreview,
  StatsPreview,
  TimelinePreview,
  VideoPreview,
  MapPreview,
  BlogPreview,
  LogosPreview,
  NewsletterPreview,
  ComparisonPreview,
  ProcessPreview,
  DownloadPreview,
  SocialFeedPreview,
  BannerPreview,
  DividerPreview,
} from './previews'

// Helper to build style classes from settings
const buildStyleClasses = (settings: SectionSettings): string => {
  const classes: string[] = []

  // Text alignment
  if (settings.textAlign) {
    classes.push(`text-${settings.textAlign}`)
  }

  // Animation
  if (settings.animation && settings.animation !== 'none') {
    const animationMap: Record<string, string> = {
      'fade-in': 'animate-fade-in',
      'slide-up': 'animate-slide-up',
      'slide-down': 'animate-slide-down',
      'slide-in-left': 'animate-slide-in-left',
      'slide-in-right': 'animate-slide-in-right',
      'scale-in': 'animate-scale-in',
      'scale-up': 'animate-scale-up',
      'rotate-in': 'animate-rotate-in',
      'bounce-in': 'animate-bounce-in',
      'flip-in': 'animate-flip-in',
    }
    if (animationMap[settings.animation]) {
      classes.push(animationMap[settings.animation])
    }
    // Duration
    if (settings.animationDuration === 'fast') {
      classes.push('animate-fast')
    } else if (settings.animationDuration === 'slow') {
      classes.push('animate-slow')
    }
  }

  // Hover effects
  if (settings.hoverAnimation && settings.hoverAnimation !== 'none') {
    classes.push(`hover-${settings.hoverAnimation}`)
  }

  // Shadow
  if (settings.shadow && settings.shadow !== 'none') {
    classes.push(`shadow-${settings.shadow}`)
  }

  // Border radius
  if (settings.borderRadius && settings.borderRadius !== 'none') {
    classes.push(`rounded-${settings.borderRadius}`)
  }

  return classes.join(' ')
}

// Helper to build inline styles from settings
const buildInlineStyles = (settings: SectionSettings): React.CSSProperties => {
  const style: React.CSSProperties = {}

  if (settings.backgroundColor) {
    style.backgroundColor = settings.backgroundColor
  }
  if (settings.textColor) {
    style.color = settings.textColor
  }
  if (settings.borderWidth && settings.borderWidth !== 'none') {
    style.borderWidth = `${settings.borderWidth}px`
    style.borderStyle = 'solid'
    style.borderColor = settings.borderColor || '#e5e7eb'
  }
  if (settings.animationDelay) {
    style.animationDelay = `${settings.animationDelay}ms`
  }

  // Padding
  const paddingMap: Record<string, string> = {
    none: '0',
    xs: '0.5rem',
    sm: '1rem',
    md: '1.5rem',
    lg: '2rem',
    xl: '3rem',
    '2xl': '4rem',
  }
  if (settings.paddingX) {
    style.paddingLeft = paddingMap[settings.paddingX] || '1.5rem'
    style.paddingRight = paddingMap[settings.paddingX] || '1.5rem'
  }
  if (settings.paddingY) {
    style.paddingTop = paddingMap[settings.paddingY] || '2rem'
    style.paddingBottom = paddingMap[settings.paddingY] || '2rem'
  }

  // Max width
  const maxWidthMap: Record<string, string> = {
    sm: '640px',
    md: '768px',
    lg: '1024px',
    xl: '1280px',
    '2xl': '1536px',
    full: '100%',
  }
  if (settings.maxWidth && settings.maxWidth !== 'full') {
    style.maxWidth = maxWidthMap[settings.maxWidth] || '100%'
    style.marginLeft = 'auto'
    style.marginRight = 'auto'
  }

  return style
}

// Helper to build image styles
const buildImageClasses = (settings: SectionSettings): string => {
  const classes: string[] = []

  // Image filter
  if (settings.imageFilter && settings.imageFilter !== 'none') {
    classes.push(`filter-${settings.imageFilter}`)
  }

  // Image overlay (handled separately in component)

  return classes.join(' ')
}

// Helper to get font family style
const getFontStyle = (fontFamily?: string): React.CSSProperties => {
  if (!fontFamily || fontFamily === 'Inter') return {}
  return { fontFamily: `"${fontFamily}", sans-serif` }
}

interface SectionPreviewProps {
  section: Section
  isSelected: boolean
  onClick: () => void
}

// Get merged content (user content + defaults from registry)
const getMergedContent = (section: Section) => {
  return {
    ...getDefaultContent(section.type),
    ...section.content,
  }
}

// Helper to check if a string is a valid image URL
const isValidImageUrl = (url: string | undefined | null): boolean => {
  if (!url || typeof url !== 'string') return false
  const trimmed = url.trim()
  if (!trimmed) return false
  // Check if it looks like a URL (starts with http, https, /, or data:)
  // Also check for relative paths that look like API endpoints or file paths
  return trimmed.startsWith('http://') ||
         trimmed.startsWith('https://') ||
         trimmed.startsWith('/') ||
         trimmed.startsWith('data:') ||
         trimmed.startsWith('./') ||
         trimmed.startsWith('../') ||
         trimmed.includes('/websites/') ||
         trimmed.match(/\.(jpg|jpeg|png|gif|webp|svg|ico)$/i) !== null
}

// Helper to get full image URL (handles relative API paths)
const getImageUrl = (url: string | undefined | null): string => {
  if (!url || typeof url !== 'string') return ''
  const trimmed = url.trim()
  // If it's a relative path (starts with /), prepend the API URL
  if (trimmed.startsWith('/') && !trimmed.startsWith('//')) {
    return `${API_URL}${trimmed}`
  }
  return trimmed
}

// Individual section preview components
const HeroPreview = ({ content, settings }: { content: any; settings?: any }) => {
  const bgStyle: React.CSSProperties = settings?.backgroundColor
    ? { backgroundColor: settings.backgroundColor }
    : {}
  const hasCustomBg = !!settings?.backgroundColor
  const variant = settings?.variant || 'centered'
  const imageClasses = buildImageClasses(settings || {})

  // Button variant classes
  const buttonVariantMap: Record<string, string> = {
    default: 'btn btn-secondary',
    outline: 'btn btn-outline btn-secondary',
    ghost: 'btn btn-ghost',
    link: 'btn btn-link',
    gradient: 'btn btn-gradient',
  }
  const buttonClasses = buttonVariantMap[settings?.buttonVariant || 'default'] || 'btn btn-secondary'

  // Image overlay
  const getOverlayStyle = (): React.CSSProperties => {
    if (!settings?.imageOverlay || settings.imageOverlay === 'none') return {}
    const opacity = (settings.imageOverlayOpacity || 50) / 100
    switch (settings.imageOverlay) {
      case 'dark': return { backgroundColor: `rgba(0,0,0,${opacity})` }
      case 'light': return { backgroundColor: `rgba(255,255,255,${opacity})` }
      case 'gradient': return { background: `linear-gradient(to bottom, transparent, rgba(0,0,0,${opacity}))` }
      case 'color': return { backgroundColor: settings.imageOverlayColor ? `${settings.imageOverlayColor}${Math.round(opacity * 255).toString(16).padStart(2, '0')}` : `rgba(0,0,0,${opacity})` }
      default: return {}
    }
  }

  // Variant layouts
  if (variant === 'split-left' || variant === 'split-right') {
    const isLeft = variant === 'split-left'
    return (
      <div className={`flex ${isLeft ? 'flex-row' : 'flex-row-reverse'} min-h-[300px]`}>
        <div className={`flex-1 flex flex-col justify-center p-8 ${!hasCustomBg ? 'bg-primary' : ''}`} style={bgStyle}>
          <h1 className="text-3xl font-bold text-primary-content mb-4">{content.headline}</h1>
          <p className="text-lg text-primary-content/90 mb-6">{content.subheadline}</p>
          <button className={buttonClasses}>{content.buttonText}</button>
        </div>
        <div className="flex-1 relative">
          {isValidImageUrl(content.backgroundImage) ? (
            <>
              <img src={getImageUrl(content.backgroundImage)} alt="" className={`w-full h-full object-cover ${imageClasses}`} />
              {settings?.imageOverlay && settings.imageOverlay !== 'none' && (
                <div className="absolute inset-0" style={getOverlayStyle()} />
              )}
            </>
          ) : (
            <div className="w-full h-full bg-base-300" />
          )}
        </div>
      </div>
    )
  }

  if (variant === 'minimal') {
    return (
      <div className={`py-16 px-8 text-center ${!hasCustomBg ? 'bg-base-100' : ''}`} style={bgStyle}>
        <h1 className="text-4xl font-bold text-base-content mb-4">{content.headline}</h1>
        <p className="text-xl text-base-content/70 mb-8 max-w-2xl mx-auto">{content.subheadline}</p>
        <button className={buttonClasses}>{content.buttonText}</button>
      </div>
    )
  }

  if (variant === 'fullscreen') {
    return (
      <div className="relative min-h-[500px] rounded-lg overflow-hidden">
        {isValidImageUrl(content.backgroundImage) && (
          <>
            <img src={getImageUrl(content.backgroundImage)} alt="" className={`absolute inset-0 w-full h-full object-cover ${imageClasses}`} />
            <div className="absolute inset-0" style={getOverlayStyle()} />
          </>
        )}
        <div className={`relative z-10 flex flex-col items-center justify-center min-h-[500px] px-8 text-center ${!isValidImageUrl(content.backgroundImage) && !hasCustomBg ? 'bg-primary' : ''}`} style={!isValidImageUrl(content.backgroundImage) ? bgStyle : {}}>
          <h1 className="text-4xl md:text-5xl font-bold text-white mb-6">{content.headline}</h1>
          <p className="text-xl text-white/90 mb-8 max-w-3xl">{content.subheadline}</p>
          <button className={buttonClasses}>{content.buttonText}</button>
        </div>
      </div>
    )
  }

  // Default centered variant
  return (
    <div
      className={`relative min-h-[300px] rounded-lg overflow-hidden ${!hasCustomBg ? 'bg-primary' : ''}`}
      style={bgStyle}
    >
      {isValidImageUrl(content.backgroundImage) && (
        <>
          <img
            src={getImageUrl(content.backgroundImage)}
            alt=""
            className={`absolute inset-0 w-full h-full object-cover ${imageClasses}`}
            style={{ opacity: 0.4 }}
          />
          {settings?.imageOverlay && settings.imageOverlay !== 'none' && (
            <div className="absolute inset-0" style={getOverlayStyle()} />
          )}
        </>
      )}
      <div className="relative z-10 flex flex-col items-center justify-center min-h-[300px] px-8 text-center">
        <h1 className="text-3xl md:text-4xl font-bold text-primary-content mb-4">
          {content.headline}
        </h1>
        <p className="text-lg text-primary-content/90 mb-6 max-w-2xl">
          {content.subheadline}
        </p>
        <button className={buttonClasses}>
          {content.buttonText}
        </button>
      </div>
    </div>
  )
}

const FeaturesPreview = ({ content, settings }: { content: any; settings?: any }) => {
  const columns = settings?.columns || 3
  const gridColsMap: Record<number, string> = {
    1: 'grid-cols-1',
    2: 'grid-cols-2',
    3: 'grid-cols-3',
    4: 'grid-cols-4',
    5: 'grid-cols-5',
    6: 'grid-cols-6',
  }
  const gridCols = gridColsMap[columns] || 'grid-cols-3'
  const variant = settings?.variant || 'default'

  // Card variant classes
  const cardVariantMap: Record<string, string> = {
    default: 'p-4 bg-base-200 rounded-lg',
    bordered: 'p-4 bg-base-100 rounded-lg border-2 border-base-300',
    elevated: 'p-4 bg-base-100 rounded-lg shadow-lg',
    glass: 'p-4 bg-base-100/50 backdrop-blur rounded-lg border border-base-300/50',
    compact: 'p-3 bg-base-200 rounded',
  }
  const cardClasses = cardVariantMap[variant] || cardVariantMap.default

  return (
    <div className="py-8 px-6 bg-base-100">
      <div className="text-center mb-8">
        <h2 className="text-2xl font-bold text-base-content">{content.title}</h2>
        <p className="text-base-content/70 mt-2">{content.subtitle}</p>
      </div>
      <div className={`grid ${gridCols} gap-6`}>
        {(content.features || content.items || []).map((feature: any, i: number) => (
          <div key={i} className={`${cardClasses} text-center`}>
            <div className="w-10 h-10 bg-primary/20 rounded-full mx-auto mb-3 flex items-center justify-center">
              <div className="w-5 h-5 bg-primary rounded" />
            </div>
            <h3 className="font-medium text-base-content">{feature.title}</h3>
            <p className="text-sm text-base-content/60 mt-1">{feature.description}</p>
          </div>
        ))}
      </div>
    </div>
  )
}

const TestimonialsPreview = ({ content, settings }: { content: any; settings?: any }) => {
  const bgStyle: React.CSSProperties = settings?.backgroundColor
    ? { backgroundColor: settings.backgroundColor }
    : {}

  return (
    <div className={`py-8 px-6 ${!settings?.backgroundColor ? 'bg-base-200' : ''}`} style={bgStyle}>
      <h2 className="text-2xl font-bold text-base-content text-center mb-8">{content.title}</h2>
      <div className="grid grid-cols-2 gap-6">
        {(content.testimonials || []).map((testimonial: any, i: number) => (
          <div key={i} className="card bg-base-100 shadow-sm">
            <div className="card-body">
              <p className="text-base-content/70 italic mb-4">"{testimonial.quote}"</p>
              <div className="flex items-center gap-3">
                {isValidImageUrl(testimonial.image) ? (
                  <img src={getImageUrl(testimonial.image)} alt={testimonial.name} className="w-10 h-10 rounded-full object-cover" />
                ) : (
                  <div className="w-10 h-10 bg-base-300 rounded-full" />
                )}
                <div>
                  <div className="font-medium text-base-content">{testimonial.name}</div>
                  <div className="text-sm text-base-content/60">{testimonial.role}</div>
                </div>
              </div>
            </div>
          </div>
        ))}
      </div>
    </div>
  )
}

const CTAPreview = ({ content, settings }: { content: any; settings?: any }) => {
  const bgStyle: React.CSSProperties = settings?.backgroundColor
    ? { backgroundColor: settings.backgroundColor }
    : {}
  const hasCustomBg = !!settings?.backgroundColor

  return (
    <div
      className={`py-12 px-6 text-center rounded-lg ${!hasCustomBg ? 'bg-secondary' : ''}`}
      style={bgStyle}
    >
      <h2 className="text-2xl font-bold text-secondary-content mb-2">{content.headline}</h2>
      <p className="text-secondary-content/90 mb-6">{content.description}</p>
      <button className="btn btn-primary">
        {content.buttonText}
      </button>
    </div>
  )
}

const AboutPreview = ({ content }: { content: any }) => (
  <div className="py-8 px-6 bg-base-100">
    <div className="flex gap-8 items-center">
      <div className="flex-1">
        <h2 className="text-2xl font-bold text-base-content mb-4">{content.title}</h2>
        <p className="text-base-content/70 leading-relaxed">{content.content}</p>
      </div>
      <div className="w-1/3">
        {isValidImageUrl(content.image) ? (
          <img src={getImageUrl(content.image)} alt={content.title} className="aspect-square rounded-lg object-cover" />
        ) : (
          <div className="aspect-square bg-base-300 rounded-lg" />
        )}
      </div>
    </div>
  </div>
)

const TeamPreview = ({ content }: { content: any }) => (
  <div className="py-8 px-6 bg-base-100">
    <h2 className="text-2xl font-bold text-base-content text-center mb-8">{content.title}</h2>
    <div className="grid grid-cols-3 gap-6">
      {(content.members || []).map((member: any, i: number) => (
        <div key={i} className="text-center">
          {isValidImageUrl(member.image) ? (
            <img src={getImageUrl(member.image)} alt={member.name} className="w-24 h-24 rounded-full mx-auto mb-3 object-cover" />
          ) : (
            <div className="w-24 h-24 bg-base-300 rounded-full mx-auto mb-3" />
          )}
          <div className="font-medium text-base-content">{member.name}</div>
          <div className="text-sm text-base-content/60">{member.role}</div>
        </div>
      ))}
    </div>
  </div>
)

const ServicesPreview = ({ content }: { content: any }) => (
  <div className="py-8 px-6 bg-base-100">
    <h2 className="text-2xl font-bold text-base-content text-center mb-8">{content.title}</h2>
    <div className="grid grid-cols-3 gap-6">
      {(content.services || []).map((service: any, i: number) => (
        <div key={i} className="card bg-base-100 border border-base-300">
          <div className="card-body">
            <div className="w-12 h-12 bg-primary/20 rounded-lg mb-4 flex items-center justify-center">
              <div className="w-6 h-6 bg-primary rounded" />
            </div>
            <h3 className="font-medium text-base-content mb-2">{service.name}</h3>
            <p className="text-sm text-base-content/60">{service.description}</p>
          </div>
        </div>
      ))}
    </div>
  </div>
)

const ProjectsPreview = ({ content }: { content: any }) => (
  <div className="py-8 px-6 bg-base-100">
    <h2 className="text-2xl font-bold text-base-content text-center mb-8">{content.title}</h2>
    <div className="grid grid-cols-3 gap-4">
      {(content.projects || []).map((project: any, i: number) => (
        <div key={i} className="group relative overflow-hidden rounded-lg">
          {isValidImageUrl(project.image) ? (
            <img src={getImageUrl(project.image)} alt={project.name} className="aspect-video object-cover" />
          ) : (
            <div className="aspect-video bg-base-300" />
          )}
          <div className="absolute inset-0 bg-neutral/80 opacity-0 group-hover:opacity-100 transition-opacity flex items-center justify-center">
            <div className="text-neutral-content text-center">
              <div className="font-medium">{project.name}</div>
              <div className="text-sm text-neutral-content/70">{project.category}</div>
            </div>
          </div>
        </div>
      ))}
    </div>
  </div>
)

const GalleryPreview = ({ content }: { content: any }) => (
  <div className="py-8 px-6 bg-base-100">
    <h2 className="text-2xl font-bold text-base-content text-center mb-8">{content.title}</h2>
    <div className="grid grid-cols-3 gap-2">
      {(content.images || []).slice(0, 6).map((image: any, i: number) => (
        isValidImageUrl(image) ? (
          <img key={i} src={getImageUrl(image)} alt={`Gallery ${i + 1}`} className="aspect-square rounded-lg object-cover" />
        ) : (
          <div key={i} className="aspect-square bg-base-300 rounded-lg" />
        )
      ))}
    </div>
  </div>
)

const ContactPreview = ({ content }: { content: any }) => (
  <div className="py-8 px-6 bg-base-100">
    <h2 className="text-2xl font-bold text-base-content text-center mb-8">{content.title}</h2>
    <div className="grid grid-cols-2 gap-8">
      <div className="space-y-4">
        <div>
          <div className="text-sm text-base-content/60">Email</div>
          <div className="text-base-content">{content.email}</div>
        </div>
        <div>
          <div className="text-sm text-base-content/60">Phone</div>
          <div className="text-base-content">{content.phone}</div>
        </div>
        <div>
          <div className="text-sm text-base-content/60">Address</div>
          <div className="text-base-content">{content.address}</div>
        </div>
      </div>
      {content.showForm && (
        <div className="space-y-3">
          <input className="input input-bordered w-full" placeholder="Name" />
          <input className="input input-bordered w-full" placeholder="Email" />
          <textarea className="textarea textarea-bordered w-full h-24" placeholder="Message" />
          <button className="btn btn-primary w-full">Send</button>
        </div>
      )}
    </div>
  </div>
)

const MenuPreview = ({ content }: { content: any }) => (
  <div className="py-8 px-6 bg-base-100">
    <h2 className="text-2xl font-bold text-base-content text-center mb-8">{content.title}</h2>
    <div className="space-y-6">
      {(content.categories || []).map((category: any, i: number) => (
        <div key={i}>
          <h3 className="text-lg font-medium text-base-content mb-3 border-b border-base-300 pb-2">
            {category.name}
          </h3>
          <div className="space-y-2">
            {(category.items || []).map((item: any, j: number) => (
              <div key={j} className="flex justify-between">
                <div>
                  <div className="font-medium text-base-content">{item.name}</div>
                  <div className="text-sm text-base-content/60">{item.description}</div>
                </div>
                <div className="text-primary font-medium">{item.price}</div>
              </div>
            ))}
          </div>
        </div>
      ))}
    </div>
  </div>
)

const HoursPreview = ({ content }: { content: any }) => (
  <div className="py-8 px-6 bg-base-100">
    <h2 className="text-2xl font-bold text-base-content text-center mb-8">{content.title}</h2>
    <div className="grid grid-cols-2 gap-8">
      <div className="space-y-3">
        {(content.hours || []).map((item: any, i: number) => (
          <div key={i} className="flex justify-between">
            <span className="text-base-content/70">{item.day}</span>
            <span className="text-base-content font-medium">{item.time}</span>
          </div>
        ))}
      </div>
      <div>
        <div className="text-base-content/70 mb-2">Address</div>
        <div className="text-base-content">{content.address}</div>
        {content.showMap && (
          <div className="mt-4 h-32 bg-base-300 rounded-lg" />
        )}
      </div>
    </div>
  </div>
)

const FAQPreview = ({ content }: { content: any }) => (
  <div className="py-8 px-6 bg-base-100">
    <h2 className="text-2xl font-bold text-base-content text-center mb-8">{content.title}</h2>
    <div className="space-y-4 max-w-2xl mx-auto">
      {(content.questions || []).map((item: any, i: number) => (
        <div key={i} className="collapse collapse-arrow bg-base-200">
          <input type="radio" name="faq-accordion" defaultChecked={i === 0} />
          <div className="collapse-title font-medium text-base-content">{item.question}</div>
          <div className="collapse-content text-sm text-base-content/70">
            <p>{item.answer}</p>
          </div>
        </div>
      ))}
    </div>
  </div>
)

const FooterPreview = ({ content, settings }: { content: any; settings?: any }) => {
  const bgStyle: React.CSSProperties = settings?.backgroundColor
    ? { backgroundColor: settings.backgroundColor }
    : {}

  return (
    <div className={`py-8 px-6 rounded-lg ${!settings?.backgroundColor ? 'bg-neutral text-neutral-content' : ''}`} style={bgStyle}>
      <div className="flex justify-between items-start">
        <div>
          <div className="text-xl font-bold">{content.companyName}</div>
          <div className="opacity-70 mt-1">{content.tagline}</div>
        </div>
        <div className="flex gap-6">
          {(content.links || []).map((link: any, i: number) => (
            <a key={i} href={link.url} className="opacity-70 hover:opacity-100 text-sm">
              {link.label}
            </a>
          ))}
        </div>
        {content.showSocial && (
          <div className="flex gap-3">
            <div className="w-8 h-8 bg-neutral-focus rounded-full" />
            <div className="w-8 h-8 bg-neutral-focus rounded-full" />
            <div className="w-8 h-8 bg-neutral-focus rounded-full" />
          </div>
        )}
      </div>
      <div className="mt-8 pt-6 border-t border-base-content/20 text-sm opacity-60 text-center">
        © {new Date().getFullYear()} {content.companyName}. All rights reserved.
      </div>
    </div>
  )
}

const NavbarPreview = ({ content, settings }: { content: any; settings?: any }) => {
  const bgStyle: React.CSSProperties = settings?.backgroundColor
    ? { backgroundColor: settings.backgroundColor }
    : {}
  const variant = settings?.variant || 'default'

  // Variant-specific classes
  const variantClasses: Record<string, string> = {
    default: 'navbar shadow-sm rounded-lg bg-base-100',
    centered: 'navbar shadow-sm rounded-lg bg-base-100',
    floating: 'navbar shadow-lg rounded-full bg-base-100 mx-4 mt-2',
    transparent: 'navbar bg-transparent',
    minimal: 'navbar bg-base-100 border-b border-base-300',
  }
  const navClasses = variantClasses[variant] || variantClasses.default

  // Centered variant layout
  if (variant === 'centered') {
    return (
      <div className={settings?.backgroundColor ? '' : navClasses} style={bgStyle}>
        <div className="navbar-start">
          <ul className="menu menu-horizontal px-1">
            {(content.links || []).slice(0, 2).map((link: any, i: number) => (
              <li key={i}><a href={link.url} className="text-base-content/70 hover:text-base-content">{link.label}</a></li>
            ))}
          </ul>
        </div>
        <div className="navbar-center">
          {isValidImageUrl(content.logo) ? (
            <img src={getImageUrl(content.logo)} alt="Logo" className="h-10 object-contain" />
          ) : (
            <div className="text-2xl font-bold text-base-content">{content.logoText || 'Logo'}</div>
          )}
        </div>
        <div className="navbar-end">
          <ul className="menu menu-horizontal px-1">
            {(content.links || []).slice(2).map((link: any, i: number) => (
              <li key={i}><a href={link.url} className="text-base-content/70 hover:text-base-content">{link.label}</a></li>
            ))}
          </ul>
          {content.showCta && (
            <button className="btn btn-primary btn-sm ml-2">{content.ctaText}</button>
          )}
        </div>
      </div>
    )
  }

  // Minimal variant
  if (variant === 'minimal') {
    return (
      <div className={settings?.backgroundColor ? 'navbar border-b border-base-300' : navClasses} style={bgStyle}>
        <div className="flex-1">
          {isValidImageUrl(content.logo) ? (
            <img src={getImageUrl(content.logo)} alt="Logo" className="h-6 object-contain" />
          ) : (
            <div className="text-lg font-medium text-base-content">{content.logoText || 'Logo'}</div>
          )}
        </div>
        <div className="flex-none gap-4">
          {(content.links || []).map((link: any, i: number) => (
            <a key={i} href={link.url} className="text-sm text-base-content/70 hover:text-base-content">{link.label}</a>
          ))}
        </div>
      </div>
    )
  }

  // Default and other variants
  return (
    <div
      className={settings?.backgroundColor ? 'navbar shadow-sm rounded-lg' : navClasses}
      style={bgStyle}
    >
      <div className="navbar-start">
        {isValidImageUrl(content.logo) ? (
          <img src={getImageUrl(content.logo)} alt="Logo" className="h-8 object-contain" />
        ) : (
          <div className="text-xl font-bold text-base-content">{content.logoText || 'Logo'}</div>
        )}
      </div>
      <div className="navbar-center hidden lg:flex">
        <ul className="menu menu-horizontal px-1">
          {(content.links || []).map((link: any, i: number) => (
            <li key={i}><a href={link.url} className="text-base-content/70 hover:text-base-content">{link.label}</a></li>
          ))}
        </ul>
      </div>
      <div className="navbar-end">
        {content.showCta && (
          <button className="btn btn-primary btn-sm">
            {content.ctaText}
          </button>
        )}
      </div>
    </div>
  )
}

const ComingSoonPreview = ({ content, settings }: { content: any; settings?: any }) => {
  const bgStyle: React.CSSProperties = settings?.backgroundColor
    ? { backgroundColor: settings.backgroundColor }
    : {}
  const hasCustomBg = !!settings?.backgroundColor

  return (
    <div
      className={`py-16 px-6 rounded-lg text-center ${!hasCustomBg ? 'bg-neutral text-neutral-content' : ''}`}
      style={bgStyle}
    >
      <h1 className="text-4xl font-bold mb-4">{content.headline}</h1>
      <p className="opacity-70 mb-8 max-w-md mx-auto">{content.description}</p>
      {content.showCountdown && (
        <div className="flex justify-center gap-6 mb-8">
          {['Days', 'Hours', 'Minutes', 'Seconds'].map((label) => (
            <div key={label} className="text-center">
              <div className="text-3xl font-bold bg-base-300 text-base-content rounded-lg px-4 py-3">00</div>
              <div className="text-xs opacity-60 mt-1">{label}</div>
            </div>
          ))}
        </div>
      )}
      {content.showEmailCapture && (
        <div className="join max-w-md mx-auto">
          <input className="input input-bordered join-item flex-1" placeholder="Enter your email" />
          <button className="btn btn-primary join-item">Notify Me</button>
        </div>
      )}
    </div>
  )
}

const CustomPreview = ({ content: _content }: { content: any }) => (
  <div className="py-8 px-6 border-2 border-dashed border-base-300 rounded-lg text-center bg-base-100">
    <div className="text-base-content/60 mb-2">Custom Section</div>
    <div className="text-sm text-base-content/40">
      Custom HTML/React code will be rendered here
    </div>
  </div>
)

// Map section types to preview components (all 31 section types)
const previewComponents: Record<SectionType, React.ComponentType<{ content: any; settings?: any }>> = {
  // Essential
  hero: HeroPreview,
  navbar: NavbarPreview,
  footer: FooterPreview,
  cta: CTAPreview,
  banner: BannerPreview,
  // Content
  features: FeaturesPreview,
  about: AboutPreview,
  services: ServicesPreview,
  projects: ProjectsPreview,
  stats: StatsPreview,
  timeline: TimelinePreview,
  process: ProcessPreview,
  blog: BlogPreview,
  // Social Proof
  testimonials: TestimonialsPreview,
  team: TeamPreview,
  logos: LogosPreview,
  // Conversion
  pricing: PricingPreview,
  newsletter: NewsletterPreview,
  comparison: ComparisonPreview,
  download: DownloadPreview,
  // Interaction
  contact: ContactPreview,
  faq: FAQPreview,
  map: MapPreview,
  // Media
  gallery: GalleryPreview,
  video: VideoPreview,
  'social-feed': SocialFeedPreview,
  // Business
  menu: MenuPreview,
  hours: HoursPreview,
  // Special
  'coming-soon': ComingSoonPreview,
  divider: DividerPreview,
  custom: CustomPreview,
}

export const SectionPreview = ({ section, isSelected, onClick }: SectionPreviewProps) => {
  const PreviewComponent = previewComponents[section.type] || CustomPreview
  const content = getMergedContent(section)
  const settings = section.settings || {}

  // Build classes and styles from settings
  const styleClasses = buildStyleClasses(settings)
  const inlineStyles = buildInlineStyles(settings)
  const fontStyles = getFontStyle(settings.fontFamily)

  // Some sections have their own background, so we need to handle them differently
  const sectionsWithOwnBackground = ['hero', 'cta', 'footer', 'coming-soon', 'testimonials', 'newsletter', 'download', 'banner', 'stats']
  const hasOwnBackground = sectionsWithOwnBackground.includes(section.type)

  // Combine styles
  const combinedStyles: React.CSSProperties = {
    ...(hasOwnBackground ? {} : { backgroundColor: settings.backgroundColor }),
    ...fontStyles,
    ...inlineStyles,
  }

  return (
    <div
      onClick={onClick}
      className={`
        relative cursor-pointer transition-all
        ${isSelected ? 'ring-2 ring-primary' : 'hover:ring-1 hover:ring-primary/30'}
        ${styleClasses}
      `}
      style={combinedStyles}
    >
      <PreviewComponent content={content} settings={settings} />
    </div>
  )
}

// Re-export getDefaultContent from registry for backwards compatibility
export { getDefaultContent } from '../../config/sectionRegistry'

export default SectionPreview
