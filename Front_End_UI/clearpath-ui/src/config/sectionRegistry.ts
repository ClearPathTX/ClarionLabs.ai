/**
 * Section Registry - Single Source of Truth
 *
 * This file defines ALL section types, their variants, default content,
 * editable fields, and category assignments. Components should import
 * from here instead of hardcoding section definitions.
 */

// ============================================================================
// TYPE DEFINITIONS
// ============================================================================

export interface VariantDefinition {
  id: string;
  name: string;
  description?: string;
}

export interface FieldDefinition {
  key: string;
  type: 'text' | 'textarea' | 'checkbox' | 'image' | 'array' | 'imageArray' | 'select' | 'color' | 'number' | 'url';
  label: string;
  placeholder?: string;
  description?: string;
  itemFields?: FieldDefinition[]; // For array types
  options?: { value: string; label: string }[]; // For select type
}

export interface StyleOptionConfig {
  hasVariant: boolean;
  hasColumns: boolean;
  hasImageControls: boolean;
  hasButtonStyle: boolean;
}

export interface SectionDefinition {
  type: string;
  name: string;
  description: string;
  category: string;
  icon: string; // Lucide icon name
  variants: VariantDefinition[];
  defaultContent: Record<string, any>;
  fields: FieldDefinition[];
  styleOptions: StyleOptionConfig;
  isPro?: boolean;
}

export interface CategoryDefinition {
  id: string;
  name: string;
  order: number;
  icon?: string;
}

// ============================================================================
// CATEGORY DEFINITIONS
// ============================================================================

export const CATEGORY_DEFINITIONS: CategoryDefinition[] = [
  { id: 'essential', name: 'Essential', order: 1 },
  { id: 'content', name: 'Content', order: 2 },
  { id: 'social-proof', name: 'Social Proof', order: 3 },
  { id: 'conversion', name: 'Conversion', order: 4 },
  { id: 'interaction', name: 'Interaction', order: 5 },
  { id: 'media', name: 'Media', order: 6 },
  { id: 'business', name: 'Business', order: 7 },
  { id: 'special', name: 'Special', order: 8 },
];

// ============================================================================
// SECTION DEFINITIONS
// ============================================================================

export const SECTION_DEFINITIONS: SectionDefinition[] = [
  // ---------------------------------------------------------------------------
  // ESSENTIAL SECTIONS
  // ---------------------------------------------------------------------------
  {
    type: 'hero',
    name: 'Hero Section',
    description: 'Large header with headline and CTA',
    category: 'essential',
    icon: 'Layout',
    variants: [
      { id: 'centered', name: 'Centered' },
      { id: 'split-left', name: 'Split Left' },
      { id: 'split-right', name: 'Split Right' },
      { id: 'fullscreen', name: 'Fullscreen' },
      { id: 'minimal', name: 'Minimal' },
      { id: 'video-background', name: 'Video Background' },
      { id: 'slider', name: 'Slider/Carousel' },
      { id: 'animated', name: 'Animated' },
    ],
    defaultContent: {
      headline: 'Welcome to Your Website',
      subheadline: 'Create something amazing with our professional design',
      buttonText: 'Get Started',
      buttonLink: '#contact',
      backgroundImage: '',
      videoUrl: '',
    },
    fields: [
      { key: 'headline', type: 'text', label: 'Headline' },
      { key: 'subheadline', type: 'textarea', label: 'Subheadline' },
      { key: 'buttonText', type: 'text', label: 'Button Text' },
      { key: 'buttonLink', type: 'text', label: 'Button Link' },
      { key: 'backgroundImage', type: 'image', label: 'Background Image' },
      { key: 'videoUrl', type: 'url', label: 'Video URL (for video variant)' },
    ],
    styleOptions: {
      hasVariant: true,
      hasColumns: false,
      hasImageControls: true,
      hasButtonStyle: true,
    },
  },
  {
    type: 'navbar',
    name: 'Navigation',
    description: 'Site navigation header',
    category: 'essential',
    icon: 'Navigation',
    variants: [
      { id: 'default', name: 'Default' },
      { id: 'centered', name: 'Centered' },
      { id: 'floating', name: 'Floating' },
      { id: 'transparent', name: 'Transparent' },
      { id: 'minimal', name: 'Minimal' },
    ],
    defaultContent: {
      logo: '',
      logoText: 'Your Brand',
      links: [
        { label: 'Home', url: '/' },
        { label: 'About', url: '/about' },
        { label: 'Services', url: '/services' },
        { label: 'Contact', url: '/contact' },
      ],
      showCta: true,
      ctaText: 'Get Started',
    },
    fields: [
      { key: 'logoText', type: 'text', label: 'Logo Text' },
      { key: 'logo', type: 'image', label: 'Logo Image' },
      { key: 'showCta', type: 'checkbox', label: 'Show CTA Button' },
      { key: 'ctaText', type: 'text', label: 'CTA Button Text' },
      {
        key: 'links', type: 'array', label: 'Navigation Links', itemFields: [
          { key: 'label', type: 'text', label: 'Label' },
          { key: 'url', type: 'text', label: 'URL' },
        ]
      },
    ],
    styleOptions: {
      hasVariant: true,
      hasColumns: false,
      hasImageControls: false,
      hasButtonStyle: false,
    },
  },
  {
    type: 'footer',
    name: 'Footer',
    description: 'Site footer with links and info',
    category: 'essential',
    icon: 'ChevronDown',
    variants: [
      { id: 'default', name: 'Default' },
      { id: 'centered', name: 'Centered' },
      { id: 'multi-column', name: 'Multi-Column' },
      { id: 'minimal', name: 'Minimal' },
    ],
    defaultContent: {
      companyName: 'Your Company',
      tagline: 'Building amazing experiences',
      links: [
        { label: 'About', url: '/about' },
        { label: 'Services', url: '/services' },
        { label: 'Contact', url: '/contact' },
      ],
      showSocial: true,
    },
    fields: [
      { key: 'companyName', type: 'text', label: 'Company Name' },
      { key: 'tagline', type: 'text', label: 'Tagline' },
      { key: 'showSocial', type: 'checkbox', label: 'Show Social Links' },
      {
        key: 'links', type: 'array', label: 'Footer Links', itemFields: [
          { key: 'label', type: 'text', label: 'Label' },
          { key: 'url', type: 'text', label: 'URL' },
        ]
      },
    ],
    styleOptions: {
      hasVariant: true,
      hasColumns: false,
      hasImageControls: false,
      hasButtonStyle: false,
    },
  },
  {
    type: 'cta',
    name: 'Call to Action',
    description: 'Conversion-focused section',
    category: 'essential',
    icon: 'MousePointerClick',
    variants: [
      { id: 'default', name: 'Default' },
      { id: 'centered', name: 'Centered' },
      { id: 'split', name: 'Split with Image' },
      { id: 'banner', name: 'Banner Style' },
    ],
    defaultContent: {
      headline: 'Ready to Get Started?',
      description: 'Join thousands of satisfied customers today.',
      buttonText: 'Start Now',
      buttonLink: '#contact',
    },
    fields: [
      { key: 'headline', type: 'text', label: 'Headline' },
      { key: 'description', type: 'textarea', label: 'Description' },
      { key: 'buttonText', type: 'text', label: 'Button Text' },
      { key: 'buttonLink', type: 'text', label: 'Button Link' },
    ],
    styleOptions: {
      hasVariant: true,
      hasColumns: false,
      hasImageControls: false,
      hasButtonStyle: true,
    },
  },
  {
    type: 'banner',
    name: 'Banner',
    description: 'Alert or announcement banner',
    category: 'essential',
    icon: 'Bell',
    variants: [
      { id: 'top', name: 'Top Banner' },
      { id: 'floating', name: 'Floating' },
      { id: 'inline', name: 'Inline' },
      { id: 'sticky', name: 'Sticky' },
    ],
    defaultContent: {
      text: 'Special offer! Get 20% off your first order.',
      linkText: 'Learn More',
      linkUrl: '#',
      dismissible: true,
      type: 'info', // info, success, warning, error
    },
    fields: [
      { key: 'text', type: 'text', label: 'Banner Text' },
      { key: 'linkText', type: 'text', label: 'Link Text' },
      { key: 'linkUrl', type: 'text', label: 'Link URL' },
      { key: 'dismissible', type: 'checkbox', label: 'Can be dismissed' },
      {
        key: 'type', type: 'select', label: 'Banner Type', options: [
          { value: 'info', label: 'Info' },
          { value: 'success', label: 'Success' },
          { value: 'warning', label: 'Warning' },
          { value: 'error', label: 'Error' },
        ]
      },
    ],
    styleOptions: {
      hasVariant: true,
      hasColumns: false,
      hasImageControls: false,
      hasButtonStyle: false,
    },
  },

  // ---------------------------------------------------------------------------
  // CONTENT SECTIONS
  // ---------------------------------------------------------------------------
  {
    type: 'features',
    name: 'Features Grid',
    description: 'Grid of feature cards',
    category: 'content',
    icon: 'Grid3X3',
    variants: [
      { id: 'grid', name: 'Grid' },
      { id: 'list', name: 'List' },
      { id: 'carousel', name: 'Carousel' },
      { id: 'masonry', name: 'Masonry' },
      { id: 'alternating', name: 'Alternating' },
      { id: 'icon-top', name: 'Icon Top' },
      { id: 'icon-left', name: 'Icon Left' },
    ],
    defaultContent: {
      title: 'Our Features',
      subtitle: 'What makes us different',
      features: [
        { title: 'Fast', description: 'Lightning quick performance', icon: 'zap' },
        { title: 'Secure', description: 'Enterprise-grade security', icon: 'shield' },
        { title: 'Scalable', description: 'Grows with your business', icon: 'trending-up' },
      ],
    },
    fields: [
      { key: 'title', type: 'text', label: 'Section Title' },
      { key: 'subtitle', type: 'text', label: 'Subtitle' },
      {
        key: 'features', type: 'array', label: 'Features', itemFields: [
          { key: 'title', type: 'text', label: 'Title' },
          { key: 'description', type: 'textarea', label: 'Description' },
          { key: 'icon', type: 'text', label: 'Icon Name' },
        ]
      },
    ],
    styleOptions: {
      hasVariant: true,
      hasColumns: true,
      hasImageControls: false,
      hasButtonStyle: false,
    },
  },
  {
    type: 'about',
    name: 'About Section',
    description: 'Text with optional image',
    category: 'content',
    icon: 'Users',
    variants: [
      { id: 'default', name: 'Default' },
      { id: 'image-left', name: 'Image Left' },
      { id: 'image-right', name: 'Image Right' },
      { id: 'full-width', name: 'Full Width' },
    ],
    defaultContent: {
      title: 'About Us',
      content: 'We are a team of passionate individuals dedicated to delivering excellence.',
      image: '',
    },
    fields: [
      { key: 'title', type: 'text', label: 'Title' },
      { key: 'content', type: 'textarea', label: 'Content' },
      { key: 'image', type: 'image', label: 'Image' },
    ],
    styleOptions: {
      hasVariant: true,
      hasColumns: false,
      hasImageControls: true,
      hasButtonStyle: false,
    },
  },
  {
    type: 'services',
    name: 'Services',
    description: 'Service offerings grid',
    category: 'content',
    icon: 'Briefcase',
    variants: [
      { id: 'grid', name: 'Grid' },
      { id: 'list', name: 'List' },
      { id: 'cards', name: 'Cards' },
      { id: 'icons', name: 'Icon Focus' },
    ],
    defaultContent: {
      title: 'Our Services',
      services: [
        { name: 'Service 1', description: 'Description of service', icon: 'star' },
        { name: 'Service 2', description: 'Description of service', icon: 'heart' },
        { name: 'Service 3', description: 'Description of service', icon: 'zap' },
      ],
    },
    fields: [
      { key: 'title', type: 'text', label: 'Section Title' },
      {
        key: 'services', type: 'array', label: 'Services', itemFields: [
          { key: 'name', type: 'text', label: 'Name' },
          { key: 'description', type: 'textarea', label: 'Description' },
          { key: 'icon', type: 'text', label: 'Icon Name' },
        ]
      },
    ],
    styleOptions: {
      hasVariant: true,
      hasColumns: true,
      hasImageControls: false,
      hasButtonStyle: false,
    },
  },
  {
    type: 'projects',
    name: 'Projects/Portfolio',
    description: 'Project showcase grid',
    category: 'content',
    icon: 'Grid3X3',
    variants: [
      { id: 'grid', name: 'Grid' },
      { id: 'masonry', name: 'Masonry' },
      { id: 'carousel', name: 'Carousel' },
      { id: 'filterable', name: 'Filterable' },
    ],
    defaultContent: {
      title: 'Our Projects',
      projects: [
        { name: 'Project 1', category: 'Web Design', image: '' },
        { name: 'Project 2', category: 'Development', image: '' },
        { name: 'Project 3', category: 'Branding', image: '' },
      ],
    },
    fields: [
      { key: 'title', type: 'text', label: 'Section Title' },
      {
        key: 'projects', type: 'array', label: 'Projects', itemFields: [
          { key: 'name', type: 'text', label: 'Name' },
          { key: 'category', type: 'text', label: 'Category' },
          { key: 'image', type: 'image', label: 'Image' },
          { key: 'link', type: 'text', label: 'Link URL' },
        ]
      },
    ],
    styleOptions: {
      hasVariant: true,
      hasColumns: true,
      hasImageControls: true,
      hasButtonStyle: false,
    },
  },
  {
    type: 'stats',
    name: 'Statistics',
    description: 'Numbers and metrics display',
    category: 'content',
    icon: 'BarChart3',
    variants: [
      { id: 'grid', name: 'Grid' },
      { id: 'inline', name: 'Inline' },
      { id: 'animated', name: 'Animated Counter' },
      { id: 'cards', name: 'Cards' },
    ],
    defaultContent: {
      title: 'By the Numbers',
      stats: [
        { value: '10K+', label: 'Happy Customers' },
        { value: '99%', label: 'Satisfaction Rate' },
        { value: '24/7', label: 'Support' },
        { value: '50+', label: 'Team Members' },
      ],
    },
    fields: [
      { key: 'title', type: 'text', label: 'Section Title' },
      {
        key: 'stats', type: 'array', label: 'Statistics', itemFields: [
          { key: 'value', type: 'text', label: 'Value' },
          { key: 'label', type: 'text', label: 'Label' },
          { key: 'icon', type: 'text', label: 'Icon (optional)' },
        ]
      },
    ],
    styleOptions: {
      hasVariant: true,
      hasColumns: true,
      hasImageControls: false,
      hasButtonStyle: false,
    },
  },
  {
    type: 'timeline',
    name: 'Timeline',
    description: 'Chronological history or process',
    category: 'content',
    icon: 'GitBranch',
    variants: [
      { id: 'vertical', name: 'Vertical' },
      { id: 'horizontal', name: 'Horizontal' },
      { id: 'alternating', name: 'Alternating' },
      { id: 'minimal', name: 'Minimal' },
    ],
    defaultContent: {
      title: 'Our Journey',
      events: [
        { year: '2020', title: 'Founded', description: 'Company was established' },
        { year: '2021', title: 'Growth', description: 'Expanded to 10 employees' },
        { year: '2022', title: 'Milestone', description: 'Reached 1000 customers' },
        { year: '2023', title: 'Today', description: 'Continuing to innovate' },
      ],
    },
    fields: [
      { key: 'title', type: 'text', label: 'Section Title' },
      {
        key: 'events', type: 'array', label: 'Timeline Events', itemFields: [
          { key: 'year', type: 'text', label: 'Year/Date' },
          { key: 'title', type: 'text', label: 'Title' },
          { key: 'description', type: 'textarea', label: 'Description' },
          { key: 'image', type: 'image', label: 'Image (optional)' },
        ]
      },
    ],
    styleOptions: {
      hasVariant: true,
      hasColumns: false,
      hasImageControls: false,
      hasButtonStyle: false,
    },
  },
  {
    type: 'process',
    name: 'Process/How It Works',
    description: 'Step-by-step process flow',
    category: 'content',
    icon: 'ListOrdered',
    variants: [
      { id: 'numbered', name: 'Numbered Steps' },
      { id: 'icons', name: 'Icon Steps' },
      { id: 'timeline', name: 'Timeline Style' },
      { id: 'cards', name: 'Cards' },
    ],
    defaultContent: {
      title: 'How It Works',
      subtitle: 'Simple steps to get started',
      steps: [
        { title: 'Step 1', description: 'Sign up for an account', icon: 'user-plus' },
        { title: 'Step 2', description: 'Configure your settings', icon: 'settings' },
        { title: 'Step 3', description: 'Start using the platform', icon: 'rocket' },
      ],
    },
    fields: [
      { key: 'title', type: 'text', label: 'Section Title' },
      { key: 'subtitle', type: 'text', label: 'Subtitle' },
      {
        key: 'steps', type: 'array', label: 'Steps', itemFields: [
          { key: 'title', type: 'text', label: 'Title' },
          { key: 'description', type: 'textarea', label: 'Description' },
          { key: 'icon', type: 'text', label: 'Icon Name' },
        ]
      },
    ],
    styleOptions: {
      hasVariant: true,
      hasColumns: true,
      hasImageControls: false,
      hasButtonStyle: false,
    },
  },
  {
    type: 'blog',
    name: 'Blog Posts',
    description: 'Blog post grid or list',
    category: 'content',
    icon: 'FileText',
    variants: [
      { id: 'grid', name: 'Grid' },
      { id: 'list', name: 'List' },
      { id: 'featured', name: 'Featured Post' },
      { id: 'masonry', name: 'Masonry' },
    ],
    defaultContent: {
      title: 'Latest Posts',
      subtitle: 'Stay updated with our blog',
      posts: [
        { title: 'Blog Post Title', excerpt: 'Brief excerpt of the blog post...', image: '', date: '2024-01-15', author: 'Author Name' },
        { title: 'Another Post', excerpt: 'Another brief excerpt...', image: '', date: '2024-01-10', author: 'Author Name' },
        { title: 'Third Post', excerpt: 'Yet another excerpt...', image: '', date: '2024-01-05', author: 'Author Name' },
      ],
    },
    fields: [
      { key: 'title', type: 'text', label: 'Section Title' },
      { key: 'subtitle', type: 'text', label: 'Subtitle' },
      {
        key: 'posts', type: 'array', label: 'Blog Posts', itemFields: [
          { key: 'title', type: 'text', label: 'Title' },
          { key: 'excerpt', type: 'textarea', label: 'Excerpt' },
          { key: 'image', type: 'image', label: 'Featured Image' },
          { key: 'date', type: 'text', label: 'Date' },
          { key: 'author', type: 'text', label: 'Author' },
          { key: 'link', type: 'text', label: 'Link URL' },
        ]
      },
    ],
    styleOptions: {
      hasVariant: true,
      hasColumns: true,
      hasImageControls: true,
      hasButtonStyle: false,
    },
  },

  // ---------------------------------------------------------------------------
  // SOCIAL PROOF SECTIONS
  // ---------------------------------------------------------------------------
  {
    type: 'testimonials',
    name: 'Testimonials',
    description: 'Customer quotes and reviews',
    category: 'social-proof',
    icon: 'MessageSquare',
    variants: [
      { id: 'cards', name: 'Cards' },
      { id: 'carousel', name: 'Carousel' },
      { id: 'single', name: 'Single Large' },
      { id: 'masonry', name: 'Masonry' },
      { id: 'video', name: 'Video Testimonials' },
    ],
    defaultContent: {
      title: 'What Our Clients Say',
      testimonials: [
        { name: 'John Doe', role: 'CEO', quote: 'Amazing service!', image: '' },
        { name: 'Jane Smith', role: 'Designer', quote: 'Highly recommended!', image: '' },
      ],
    },
    fields: [
      { key: 'title', type: 'text', label: 'Section Title' },
      {
        key: 'testimonials', type: 'array', label: 'Testimonials', itemFields: [
          { key: 'name', type: 'text', label: 'Name' },
          { key: 'role', type: 'text', label: 'Role' },
          { key: 'quote', type: 'textarea', label: 'Quote' },
          { key: 'image', type: 'image', label: 'Photo' },
          { key: 'rating', type: 'number', label: 'Rating (1-5)' },
        ]
      },
    ],
    styleOptions: {
      hasVariant: true,
      hasColumns: true,
      hasImageControls: true,
      hasButtonStyle: false,
    },
  },
  {
    type: 'team',
    name: 'Team Section',
    description: 'Team member cards',
    category: 'social-proof',
    icon: 'Users',
    variants: [
      { id: 'grid', name: 'Grid' },
      { id: 'carousel', name: 'Carousel' },
      { id: 'list', name: 'List' },
      { id: 'cards', name: 'Cards with Social' },
    ],
    defaultContent: {
      title: 'Meet Our Team',
      members: [
        { name: 'Team Member', role: 'Position', image: '', bio: '' },
        { name: 'Team Member', role: 'Position', image: '', bio: '' },
        { name: 'Team Member', role: 'Position', image: '', bio: '' },
      ],
    },
    fields: [
      { key: 'title', type: 'text', label: 'Section Title' },
      {
        key: 'members', type: 'array', label: 'Team Members', itemFields: [
          { key: 'name', type: 'text', label: 'Name' },
          { key: 'role', type: 'text', label: 'Role' },
          { key: 'image', type: 'image', label: 'Photo' },
          { key: 'bio', type: 'textarea', label: 'Bio' },
          { key: 'linkedin', type: 'text', label: 'LinkedIn URL' },
          { key: 'twitter', type: 'text', label: 'Twitter URL' },
        ]
      },
    ],
    styleOptions: {
      hasVariant: true,
      hasColumns: true,
      hasImageControls: true,
      hasButtonStyle: false,
    },
  },
  {
    type: 'logos',
    name: 'Client Logos',
    description: 'Partner or client logo display',
    category: 'social-proof',
    icon: 'Award',
    variants: [
      { id: 'grid', name: 'Grid' },
      { id: 'carousel', name: 'Carousel' },
      { id: 'marquee', name: 'Marquee (Scrolling)' },
      { id: 'stacked', name: 'Stacked' },
    ],
    defaultContent: {
      title: 'Trusted By',
      subtitle: 'Companies that use our platform',
      logos: [
        { name: 'Company 1', image: '' },
        { name: 'Company 2', image: '' },
        { name: 'Company 3', image: '' },
        { name: 'Company 4', image: '' },
        { name: 'Company 5', image: '' },
      ],
    },
    fields: [
      { key: 'title', type: 'text', label: 'Section Title' },
      { key: 'subtitle', type: 'text', label: 'Subtitle' },
      {
        key: 'logos', type: 'array', label: 'Logos', itemFields: [
          { key: 'name', type: 'text', label: 'Company Name' },
          { key: 'image', type: 'image', label: 'Logo Image' },
          { key: 'link', type: 'text', label: 'Link URL (optional)' },
        ]
      },
    ],
    styleOptions: {
      hasVariant: true,
      hasColumns: true,
      hasImageControls: false,
      hasButtonStyle: false,
    },
  },

  // ---------------------------------------------------------------------------
  // CONVERSION SECTIONS
  // ---------------------------------------------------------------------------
  {
    type: 'pricing',
    name: 'Pricing Table',
    description: 'Pricing plans comparison',
    category: 'conversion',
    icon: 'DollarSign',
    variants: [
      { id: 'simple', name: 'Simple Cards' },
      { id: 'featured', name: 'Featured Highlight' },
      { id: 'toggle', name: 'Monthly/Yearly Toggle' },
      { id: 'comparison', name: 'Feature Comparison' },
    ],
    defaultContent: {
      title: 'Choose Your Plan',
      subtitle: 'Select the perfect plan for your needs',
      billingToggle: false,
      plans: [
        {
          name: 'Starter',
          price: '$9',
          period: '/mo',
          description: 'Perfect for individuals',
          features: ['5 Projects', 'Basic Support', '1GB Storage'],
          highlighted: false,
          buttonText: 'Get Started',
        },
        {
          name: 'Pro',
          price: '$29',
          period: '/mo',
          description: 'Best for growing teams',
          features: ['Unlimited Projects', 'Priority Support', '10GB Storage', 'Advanced Analytics'],
          highlighted: true,
          buttonText: 'Start Free Trial',
        },
        {
          name: 'Enterprise',
          price: '$99',
          period: '/mo',
          description: 'For large organizations',
          features: ['Everything in Pro', 'Dedicated Support', 'Unlimited Storage', 'Custom Integrations'],
          highlighted: false,
          buttonText: 'Contact Sales',
        },
      ],
    },
    fields: [
      { key: 'title', type: 'text', label: 'Section Title' },
      { key: 'subtitle', type: 'text', label: 'Subtitle' },
      { key: 'billingToggle', type: 'checkbox', label: 'Show Monthly/Yearly Toggle' },
      {
        key: 'plans', type: 'array', label: 'Pricing Plans', itemFields: [
          { key: 'name', type: 'text', label: 'Plan Name' },
          { key: 'price', type: 'text', label: 'Price' },
          { key: 'period', type: 'text', label: 'Period' },
          { key: 'description', type: 'text', label: 'Description' },
          { key: 'features', type: 'textarea', label: 'Features (one per line)' },
          { key: 'highlighted', type: 'checkbox', label: 'Highlight This Plan' },
          { key: 'buttonText', type: 'text', label: 'Button Text' },
        ]
      },
    ],
    styleOptions: {
      hasVariant: true,
      hasColumns: true,
      hasImageControls: false,
      hasButtonStyle: true,
    },
  },
  {
    type: 'newsletter',
    name: 'Newsletter',
    description: 'Email signup section',
    category: 'conversion',
    icon: 'Mail',
    variants: [
      { id: 'inline', name: 'Inline' },
      { id: 'card', name: 'Card' },
      { id: 'split', name: 'Split with Image' },
      { id: 'minimal', name: 'Minimal' },
    ],
    defaultContent: {
      title: 'Subscribe to Our Newsletter',
      description: 'Get the latest updates and news delivered to your inbox.',
      buttonText: 'Subscribe',
      placeholder: 'Enter your email',
      privacyText: 'We respect your privacy.',
    },
    fields: [
      { key: 'title', type: 'text', label: 'Title' },
      { key: 'description', type: 'textarea', label: 'Description' },
      { key: 'buttonText', type: 'text', label: 'Button Text' },
      { key: 'placeholder', type: 'text', label: 'Email Placeholder' },
      { key: 'privacyText', type: 'text', label: 'Privacy Text' },
      { key: 'image', type: 'image', label: 'Image (for split variant)' },
    ],
    styleOptions: {
      hasVariant: true,
      hasColumns: false,
      hasImageControls: true,
      hasButtonStyle: true,
    },
  },
  {
    type: 'comparison',
    name: 'Comparison Table',
    description: 'Feature comparison grid',
    category: 'conversion',
    icon: 'Table',
    variants: [
      { id: 'table', name: 'Table' },
      { id: 'cards', name: 'Side-by-Side Cards' },
      { id: 'slider', name: 'Slider' },
      { id: 'toggle', name: 'Toggle View' },
    ],
    defaultContent: {
      title: 'Compare Plans',
      subtitle: 'See which plan is right for you',
      features: [
        { name: 'Feature 1', values: [true, true, true] },
        { name: 'Feature 2', values: [false, true, true] },
        { name: 'Feature 3', values: [false, false, true] },
      ],
      columns: ['Basic', 'Pro', 'Enterprise'],
    },
    fields: [
      { key: 'title', type: 'text', label: 'Section Title' },
      { key: 'subtitle', type: 'text', label: 'Subtitle' },
      { key: 'columns', type: 'textarea', label: 'Column Names (one per line)' },
      {
        key: 'features', type: 'array', label: 'Features', itemFields: [
          { key: 'name', type: 'text', label: 'Feature Name' },
          { key: 'values', type: 'textarea', label: 'Values (yes/no for each column)' },
        ]
      },
    ],
    styleOptions: {
      hasVariant: true,
      hasColumns: false,
      hasImageControls: false,
      hasButtonStyle: false,
    },
  },
  {
    type: 'download',
    name: 'App Download',
    description: 'App store download CTA',
    category: 'conversion',
    icon: 'Download',
    variants: [
      { id: 'centered', name: 'Centered' },
      { id: 'split', name: 'Split with Screenshot' },
      { id: 'floating', name: 'Floating Phone' },
      { id: 'minimal', name: 'Minimal' },
    ],
    defaultContent: {
      title: 'Download Our App',
      description: 'Available on iOS and Android',
      appStoreUrl: '#',
      playStoreUrl: '#',
      screenshot: '',
    },
    fields: [
      { key: 'title', type: 'text', label: 'Title' },
      { key: 'description', type: 'textarea', label: 'Description' },
      { key: 'appStoreUrl', type: 'text', label: 'App Store URL' },
      { key: 'playStoreUrl', type: 'text', label: 'Play Store URL' },
      { key: 'screenshot', type: 'image', label: 'App Screenshot' },
    ],
    styleOptions: {
      hasVariant: true,
      hasColumns: false,
      hasImageControls: true,
      hasButtonStyle: false,
    },
  },

  // ---------------------------------------------------------------------------
  // INTERACTION SECTIONS
  // ---------------------------------------------------------------------------
  {
    type: 'contact',
    name: 'Contact Section',
    description: 'Contact form and info',
    category: 'interaction',
    icon: 'Phone',
    variants: [
      { id: 'default', name: 'Default' },
      { id: 'split', name: 'Split Layout' },
      { id: 'card', name: 'Card Style' },
      { id: 'minimal', name: 'Minimal' },
    ],
    defaultContent: {
      title: 'Contact Us',
      email: 'hello@example.com',
      phone: '(555) 123-4567',
      address: '123 Business St, City, State 12345',
      showForm: true,
    },
    fields: [
      { key: 'title', type: 'text', label: 'Section Title' },
      { key: 'email', type: 'text', label: 'Email' },
      { key: 'phone', type: 'text', label: 'Phone' },
      { key: 'address', type: 'textarea', label: 'Address' },
      { key: 'showForm', type: 'checkbox', label: 'Show Contact Form' },
    ],
    styleOptions: {
      hasVariant: true,
      hasColumns: false,
      hasImageControls: false,
      hasButtonStyle: true,
    },
  },
  {
    type: 'faq',
    name: 'FAQ',
    description: 'Frequently asked questions',
    category: 'interaction',
    icon: 'HelpCircle',
    variants: [
      { id: 'accordion', name: 'Accordion' },
      { id: 'grid', name: 'Grid' },
      { id: 'tabs', name: 'Tabbed Categories' },
      { id: 'search', name: 'Searchable' },
    ],
    defaultContent: {
      title: 'Frequently Asked Questions',
      questions: [
        { question: 'What services do you offer?', answer: 'We offer a wide range of services...' },
        { question: 'How can I contact you?', answer: 'You can reach us via email or phone...' },
      ],
    },
    fields: [
      { key: 'title', type: 'text', label: 'Section Title' },
      {
        key: 'questions', type: 'array', label: 'Questions', itemFields: [
          { key: 'question', type: 'text', label: 'Question' },
          { key: 'answer', type: 'textarea', label: 'Answer' },
          { key: 'category', type: 'text', label: 'Category (optional)' },
        ]
      },
    ],
    styleOptions: {
      hasVariant: true,
      hasColumns: false,
      hasImageControls: false,
      hasButtonStyle: false,
    },
  },
  {
    type: 'map',
    name: 'Map',
    description: 'Location map embed',
    category: 'interaction',
    icon: 'MapPin',
    variants: [
      { id: 'embedded', name: 'Embedded Map' },
      { id: 'full-width', name: 'Full Width' },
      { id: 'with-info', name: 'With Info Card' },
      { id: 'multi-location', name: 'Multiple Locations' },
    ],
    defaultContent: {
      title: 'Find Us',
      address: '123 Business St, City, State 12345',
      embedUrl: '',
      locations: [
        { name: 'Headquarters', address: '123 Business St, City, State 12345' },
      ],
    },
    fields: [
      { key: 'title', type: 'text', label: 'Section Title' },
      { key: 'address', type: 'textarea', label: 'Address' },
      { key: 'embedUrl', type: 'url', label: 'Google Maps Embed URL', placeholder: 'Paste Google Maps embed URL' },
      {
        key: 'locations', type: 'array', label: 'Locations (for multi-location)', itemFields: [
          { key: 'name', type: 'text', label: 'Location Name' },
          { key: 'address', type: 'text', label: 'Address' },
          { key: 'phone', type: 'text', label: 'Phone' },
        ]
      },
    ],
    styleOptions: {
      hasVariant: true,
      hasColumns: false,
      hasImageControls: false,
      hasButtonStyle: false,
    },
  },

  // ---------------------------------------------------------------------------
  // MEDIA SECTIONS
  // ---------------------------------------------------------------------------
  {
    type: 'gallery',
    name: 'Image Gallery',
    description: 'Photo grid or carousel',
    category: 'media',
    icon: 'ImageIcon',
    variants: [
      { id: 'grid', name: 'Grid' },
      { id: 'masonry', name: 'Masonry' },
      { id: 'carousel', name: 'Carousel' },
      { id: 'lightbox', name: 'Lightbox Grid' },
    ],
    defaultContent: {
      title: 'Gallery',
      images: ['', '', '', '', '', ''],
    },
    fields: [
      { key: 'title', type: 'text', label: 'Section Title' },
      { key: 'images', type: 'imageArray', label: 'Images' },
    ],
    styleOptions: {
      hasVariant: true,
      hasColumns: true,
      hasImageControls: true,
      hasButtonStyle: false,
    },
  },
  {
    type: 'video',
    name: 'Video Section',
    description: 'Video embed or background',
    category: 'media',
    icon: 'Video',
    variants: [
      { id: 'embedded', name: 'Embedded Player' },
      { id: 'background', name: 'Background Video' },
      { id: 'grid', name: 'Video Grid' },
      { id: 'lightbox', name: 'Lightbox/Modal' },
    ],
    defaultContent: {
      title: 'Watch Our Story',
      description: 'Learn more about what we do',
      videoUrl: '',
      thumbnail: '',
    },
    fields: [
      { key: 'title', type: 'text', label: 'Section Title' },
      { key: 'description', type: 'textarea', label: 'Description' },
      { key: 'videoUrl', type: 'url', label: 'Video URL (YouTube, Vimeo, or direct)', placeholder: 'https://youtube.com/watch?v=...' },
      { key: 'thumbnail', type: 'image', label: 'Thumbnail Image' },
    ],
    styleOptions: {
      hasVariant: true,
      hasColumns: false,
      hasImageControls: true,
      hasButtonStyle: false,
    },
  },
  {
    type: 'social-feed',
    name: 'Social Feed',
    description: 'Social media feed embed',
    category: 'media',
    icon: 'Share2',
    variants: [
      { id: 'instagram', name: 'Instagram Grid' },
      { id: 'twitter', name: 'Twitter Feed' },
      { id: 'mixed', name: 'Mixed Feed' },
      { id: 'grid', name: 'Generic Grid' },
    ],
    defaultContent: {
      title: 'Follow Us',
      subtitle: '@yourusername',
      platform: 'instagram',
      embedCode: '',
      posts: [
        { image: '', link: '' },
        { image: '', link: '' },
        { image: '', link: '' },
        { image: '', link: '' },
        { image: '', link: '' },
        { image: '', link: '' },
      ],
    },
    fields: [
      { key: 'title', type: 'text', label: 'Section Title' },
      { key: 'subtitle', type: 'text', label: 'Username/Handle' },
      {
        key: 'platform', type: 'select', label: 'Platform', options: [
          { value: 'instagram', label: 'Instagram' },
          { value: 'twitter', label: 'Twitter/X' },
          { value: 'facebook', label: 'Facebook' },
          { value: 'linkedin', label: 'LinkedIn' },
        ]
      },
      { key: 'embedCode', type: 'textarea', label: 'Embed Code (optional)' },
      {
        key: 'posts', type: 'array', label: 'Posts (manual)', itemFields: [
          { key: 'image', type: 'image', label: 'Image' },
          { key: 'link', type: 'text', label: 'Link' },
        ]
      },
    ],
    styleOptions: {
      hasVariant: true,
      hasColumns: true,
      hasImageControls: false,
      hasButtonStyle: false,
    },
  },

  // ---------------------------------------------------------------------------
  // BUSINESS SECTIONS
  // ---------------------------------------------------------------------------
  {
    type: 'menu',
    name: 'Menu/Pricing List',
    description: 'Menu items or service pricing',
    category: 'business',
    icon: 'UtensilsCrossed',
    variants: [
      { id: 'default', name: 'Default' },
      { id: 'cards', name: 'Cards' },
      { id: 'images', name: 'With Images' },
      { id: 'tabbed', name: 'Tabbed Categories' },
    ],
    defaultContent: {
      title: 'Our Menu',
      categories: [
        {
          name: 'Appetizers',
          items: [{ name: 'Item 1', price: '$9.99', description: 'Delicious appetizer' }],
        },
        {
          name: 'Main Courses',
          items: [{ name: 'Item 2', price: '$19.99', description: 'Signature dish' }],
        },
      ],
    },
    fields: [
      { key: 'title', type: 'text', label: 'Section Title' },
      {
        key: 'categories', type: 'array', label: 'Menu Categories', itemFields: [
          { key: 'name', type: 'text', label: 'Category Name' },
          {
            key: 'items', type: 'array', label: 'Items', itemFields: [
              { key: 'name', type: 'text', label: 'Item Name' },
              { key: 'price', type: 'text', label: 'Price' },
              { key: 'description', type: 'text', label: 'Description' },
              { key: 'image', type: 'image', label: 'Image' },
            ]
          },
        ]
      },
    ],
    styleOptions: {
      hasVariant: true,
      hasColumns: false,
      hasImageControls: false,
      hasButtonStyle: false,
    },
  },
  {
    type: 'hours',
    name: 'Hours & Location',
    description: 'Business hours and map',
    category: 'business',
    icon: 'Clock',
    variants: [
      { id: 'default', name: 'Default' },
      { id: 'card', name: 'Card Style' },
      { id: 'split', name: 'Split with Map' },
      { id: 'minimal', name: 'Minimal' },
    ],
    defaultContent: {
      title: 'Hours & Location',
      hours: [
        { day: 'Monday - Friday', time: '9:00 AM - 6:00 PM' },
        { day: 'Saturday', time: '10:00 AM - 4:00 PM' },
        { day: 'Sunday', time: 'Closed' },
      ],
      address: '123 Business St, City, State 12345',
      showMap: true,
    },
    fields: [
      { key: 'title', type: 'text', label: 'Section Title' },
      { key: 'address', type: 'textarea', label: 'Address' },
      { key: 'showMap', type: 'checkbox', label: 'Show Map' },
      {
        key: 'hours', type: 'array', label: 'Business Hours', itemFields: [
          { key: 'day', type: 'text', label: 'Day(s)' },
          { key: 'time', type: 'text', label: 'Hours' },
        ]
      },
    ],
    styleOptions: {
      hasVariant: true,
      hasColumns: false,
      hasImageControls: false,
      hasButtonStyle: false,
    },
  },

  // ---------------------------------------------------------------------------
  // SPECIAL SECTIONS
  // ---------------------------------------------------------------------------
  {
    type: 'coming-soon',
    name: 'Coming Soon',
    description: 'Launch countdown with email capture',
    category: 'special',
    icon: 'Hourglass',
    variants: [
      { id: 'default', name: 'Default' },
      { id: 'fullscreen', name: 'Fullscreen' },
      { id: 'minimal', name: 'Minimal' },
      { id: 'animated', name: 'Animated' },
    ],
    defaultContent: {
      headline: 'Coming Soon',
      description: 'We are working on something amazing. Stay tuned!',
      showCountdown: true,
      launchDate: '',
      showEmailCapture: true,
    },
    fields: [
      { key: 'headline', type: 'text', label: 'Headline' },
      { key: 'description', type: 'textarea', label: 'Description' },
      { key: 'showCountdown', type: 'checkbox', label: 'Show Countdown' },
      { key: 'launchDate', type: 'text', label: 'Launch Date (YYYY-MM-DD)' },
      { key: 'showEmailCapture', type: 'checkbox', label: 'Show Email Signup' },
    ],
    styleOptions: {
      hasVariant: true,
      hasColumns: false,
      hasImageControls: false,
      hasButtonStyle: true,
    },
  },
  {
    type: 'divider',
    name: 'Divider',
    description: 'Visual section separator',
    category: 'special',
    icon: 'Minus',
    variants: [
      { id: 'line', name: 'Simple Line' },
      { id: 'wave', name: 'Wave' },
      { id: 'angle', name: 'Angled' },
      { id: 'gradient', name: 'Gradient' },
      { id: 'dots', name: 'Dotted' },
    ],
    defaultContent: {
      style: 'line',
      height: 'medium',
    },
    fields: [
      {
        key: 'style', type: 'select', label: 'Style', options: [
          { value: 'line', label: 'Simple Line' },
          { value: 'wave', label: 'Wave' },
          { value: 'angle', label: 'Angled' },
          { value: 'gradient', label: 'Gradient' },
          { value: 'dots', label: 'Dotted' },
        ]
      },
      {
        key: 'height', type: 'select', label: 'Height', options: [
          { value: 'small', label: 'Small' },
          { value: 'medium', label: 'Medium' },
          { value: 'large', label: 'Large' },
        ]
      },
    ],
    styleOptions: {
      hasVariant: true,
      hasColumns: false,
      hasImageControls: false,
      hasButtonStyle: false,
    },
  },
  {
    type: 'custom',
    name: 'Custom Section',
    description: 'Describe it and AI will generate it',
    category: 'special',
    icon: 'Code',
    variants: [
      { id: 'default', name: 'Default' },
    ],
    defaultContent: {
      html: '<div class="p-8 text-center">Custom section content</div>',
    },
    fields: [
      { key: 'html', type: 'textarea', label: 'Custom HTML/React Code' },
    ],
    styleOptions: {
      hasVariant: false,
      hasColumns: false,
      hasImageControls: false,
      hasButtonStyle: false,
    },
  },
];

// ============================================================================
// HELPER FUNCTIONS
// ============================================================================

/**
 * Get a section definition by type
 */
export const getSectionDefinition = (type: string): SectionDefinition | undefined => {
  return SECTION_DEFINITIONS.find(s => s.type === type);
};

/**
 * Get all sections for a category
 */
export const getSectionsByCategory = (categoryId: string): SectionDefinition[] => {
  return SECTION_DEFINITIONS.filter(s => s.category === categoryId);
};

/**
 * Get default content for a section type
 */
export const getDefaultContent = (type: string): Record<string, any> => {
  const section = getSectionDefinition(type);
  return section?.defaultContent ? { ...section.defaultContent } : {};
};

/**
 * Get fields for a section type
 */
export const getSectionFields = (type: string): FieldDefinition[] => {
  const section = getSectionDefinition(type);
  return section?.fields || [];
};

/**
 * Get available variants for a section type
 */
export const getSectionVariants = (type: string): VariantDefinition[] => {
  const section = getSectionDefinition(type);
  return section?.variants || [];
};

/**
 * Get sections grouped by category
 */
export const getSectionsGroupedByCategory = () => {
  return CATEGORY_DEFINITIONS.map(category => ({
    ...category,
    sections: getSectionsByCategory(category.id),
  })).filter(cat => cat.sections.length > 0);
};

/**
 * Get all section types as an array of strings
 */
export const getAllSectionTypes = (): string[] => {
  return SECTION_DEFINITIONS.map(s => s.type);
};
