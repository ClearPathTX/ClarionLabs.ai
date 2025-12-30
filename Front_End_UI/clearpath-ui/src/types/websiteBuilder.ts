/**
 * Website Builder Types
 *
 * Types for the Website Builder feature - create and deploy Next.js websites
 */

// =============================================================================
// SECTION TYPES
// =============================================================================

export interface SectionContent {
  [key: string]: any;
}

// Typography options
export type FontFamily = 'Inter' | 'Roboto' | 'Open Sans' | 'Lato' | 'Montserrat' | 'Poppins' | 'Playfair Display' | 'Merriweather' | 'Source Sans Pro' | 'Raleway';
export type FontSize = 'xs' | 'sm' | 'base' | 'lg' | 'xl' | '2xl' | '3xl' | '4xl';
export type FontWeight = 'normal' | 'medium' | 'semibold' | 'bold';
export type TextAlign = 'left' | 'center' | 'right';
export type LineHeight = 'tight' | 'normal' | 'relaxed' | 'loose';
export type LetterSpacing = 'tighter' | 'tight' | 'normal' | 'wide' | 'wider';

// Layout options
export type MaxWidth = 'sm' | 'md' | 'lg' | 'xl' | '2xl' | 'full';
export type ContentAlign = 'start' | 'center' | 'end';
export type SpacingSize = 'none' | 'xs' | 'sm' | 'md' | 'lg' | 'xl' | '2xl';

// Animation options
export type AnimationType =
  | 'none'
  | 'fade-in'
  | 'slide-up'
  | 'slide-down'
  | 'slide-in-left'
  | 'slide-in-right'
  | 'scale-in'
  | 'scale-up'
  | 'rotate-in'
  | 'bounce-in'
  | 'flip-in';
export type AnimationTrigger = 'load' | 'scroll' | 'hover';
export type AnimationDuration = 'fast' | 'normal' | 'slow';

// Component variants
export type HeroVariant = 'centered' | 'split-left' | 'split-right' | 'fullscreen' | 'minimal' | 'video-background' | 'slider' | 'animated';
export type NavbarVariant = 'default' | 'centered' | 'floating' | 'transparent' | 'minimal';
export type FooterVariant = 'default' | 'centered' | 'multi-column' | 'minimal';
export type CardVariant = 'default' | 'bordered' | 'elevated' | 'glass' | 'compact';
export type ButtonVariant = 'default' | 'outline' | 'ghost' | 'link' | 'gradient';
export type FeaturesVariant = 'grid' | 'list' | 'carousel' | 'masonry' | 'alternating' | 'icon-top' | 'icon-left';
export type PricingVariant = 'simple' | 'featured' | 'toggle' | 'comparison';
export type TestimonialsVariant = 'cards' | 'carousel' | 'single' | 'masonry' | 'video';
export type TimelineVariant = 'vertical' | 'horizontal' | 'alternating' | 'minimal';
export type StatsVariant = 'grid' | 'inline' | 'animated' | 'cards';
export type ProcessVariant = 'numbered' | 'icons' | 'timeline' | 'cards';
export type GalleryVariant = 'grid' | 'masonry' | 'carousel' | 'lightbox';
export type VideoVariant = 'embedded' | 'background' | 'grid' | 'lightbox';
export type DividerVariant = 'line' | 'wave' | 'angle' | 'gradient' | 'dots';

// Image controls
export type ObjectFit = 'cover' | 'contain' | 'fill' | 'none';
export type ObjectPosition = 'center' | 'top' | 'bottom' | 'left' | 'right';
export type ImageFilter = 'none' | 'grayscale' | 'sepia' | 'blur' | 'brightness' | 'contrast' | 'saturate';
export type OverlayType = 'none' | 'dark' | 'light' | 'gradient' | 'color';

export interface SectionSettings {
  // Layout
  columns?: number;
  maxWidth?: MaxWidth;
  contentAlign?: ContentAlign;
  marginTop?: SpacingSize;
  marginBottom?: SpacingSize;
  paddingX?: SpacingSize;
  paddingY?: SpacingSize;

  // Background
  backgroundColor?: string;
  backgroundGradient?: string;
  backgroundPattern?: 'none' | 'dots' | 'grid' | 'diagonal';
  padding?: string; // Legacy

  // Typography
  textColor?: string;
  fontFamily?: FontFamily;
  headingSize?: FontSize;
  bodySize?: FontSize;
  fontWeight?: FontWeight;
  textAlign?: TextAlign;
  lineHeight?: LineHeight;
  letterSpacing?: LetterSpacing;

  // Borders & Shadows
  borderRadius?: 'none' | 'sm' | 'md' | 'lg' | 'xl' | 'full';
  borderWidth?: 'none' | '1' | '2' | '4';
  borderColor?: string;
  shadow?: 'none' | 'sm' | 'md' | 'lg' | 'xl' | '2xl';

  // Animation
  animation?: AnimationType;
  animationTrigger?: AnimationTrigger;
  animationDuration?: AnimationDuration;
  animationDelay?: number;
  hoverAnimation?: 'none' | 'lift' | 'glow' | 'scale' | 'tilt';

  // Component Variants
  variant?: HeroVariant | NavbarVariant | CardVariant;
  buttonVariant?: ButtonVariant;

  // Image Controls
  imageFit?: ObjectFit;
  imagePosition?: ObjectPosition;
  imageFilter?: ImageFilter;
  imageOverlay?: OverlayType;
  imageOverlayColor?: string;
  imageOverlayOpacity?: number;

  [key: string]: any;
}

export interface Section {
  type: SectionType;
  id: string;
  content: SectionContent;
  settings: SectionSettings;
}

// Section types - includes all 31 section types
export type SectionType =
  // Essential
  | 'hero'
  | 'navbar'
  | 'footer'
  | 'cta'
  | 'banner'
  // Content
  | 'features'
  | 'about'
  | 'services'
  | 'projects'
  | 'stats'
  | 'timeline'
  | 'process'
  | 'blog'
  // Social Proof
  | 'testimonials'
  | 'team'
  | 'logos'
  // Conversion
  | 'pricing'
  | 'newsletter'
  | 'comparison'
  | 'download'
  // Interaction
  | 'contact'
  | 'faq'
  | 'map'
  // Media
  | 'gallery'
  | 'video'
  | 'social-feed'
  // Business
  | 'menu'
  | 'hours'
  // Special
  | 'coming-soon'
  | 'divider'
  | 'custom';

export interface SectionTypeInfo {
  type: SectionType;
  name: string;
  description: string;
}

// =============================================================================
// PAGE TYPES
// =============================================================================

export interface SeoMeta {
  title?: string;
  description?: string;
  og_image?: string;
}

export interface WebsitePage {
  id: number;
  website_id: number;
  name: string;
  path: string;
  order: number;
  sections: Section[];
  seo_meta?: SeoMeta;
  show_in_nav: boolean;
  created_at: string;
  updated_at?: string;
}

export interface CreatePageRequest {
  name: string;
  path: string;
  sections?: Section[];
  seo_meta?: SeoMeta;
  show_in_nav?: boolean;
}

export interface UpdatePageRequest {
  name?: string;
  path?: string;
  sections?: Section[];
  seo_meta?: SeoMeta;
  show_in_nav?: boolean;
  order?: number;
}

// =============================================================================
// ASSET TYPES
// =============================================================================

export type AssetSource = 'upload' | 'freepik' | 'unsplash';

export interface WebsiteAsset {
  id: number;
  website_id: number;
  filename: string;
  file_path: string;
  file_size?: number;
  mime_type?: string;
  source: AssetSource;
  original_url?: string;
  attribution?: string;
  alt_text?: string;
  width?: number;
  height?: number;
  created_at: string;
}

// =============================================================================
// DEPLOYMENT TYPES
// =============================================================================

export type DeploymentStatus = 'pending' | 'building' | 'live' | 'failed';

export interface WebsiteDeployment {
  id: number;
  website_id: number;
  github_repo?: string;
  github_url?: string;
  vercel_project_id?: string;
  preview_url?: string;
  production_url?: string;
  status: DeploymentStatus;
  error_message?: string;
  build_logs?: string;
  created_at: string;
  deployed_at?: string;
}

// =============================================================================
// WEBSITE TYPES
// =============================================================================

export type WebsiteStatus = 'draft' | 'published' | 'archived';

// DaisyUI theme names
export type DaisyUITheme =
  | 'light' | 'dark' | 'cupcake' | 'corporate' | 'retro' | 'cyberpunk'
  | 'valentine' | 'aqua' | 'lofi' | 'fantasy' | 'luxury' | 'dracula'
  | 'business' | 'night' | 'coffee' | 'winter' | 'nord' | 'sunset';

export const DAISYUI_THEMES: { id: DaisyUITheme; name: string; category: 'light' | 'dark' | 'colorful' }[] = [
  // Light themes
  { id: 'light', name: 'Light', category: 'light' },
  { id: 'cupcake', name: 'Cupcake', category: 'light' },
  { id: 'corporate', name: 'Corporate', category: 'light' },
  { id: 'lofi', name: 'Lo-Fi', category: 'light' },
  { id: 'fantasy', name: 'Fantasy', category: 'light' },
  { id: 'winter', name: 'Winter', category: 'light' },
  { id: 'nord', name: 'Nord', category: 'light' },
  // Dark themes
  { id: 'dark', name: 'Dark', category: 'dark' },
  { id: 'night', name: 'Night', category: 'dark' },
  { id: 'coffee', name: 'Coffee', category: 'dark' },
  { id: 'dracula', name: 'Dracula', category: 'dark' },
  { id: 'luxury', name: 'Luxury', category: 'dark' },
  { id: 'business', name: 'Business', category: 'dark' },
  // Colorful themes
  { id: 'retro', name: 'Retro', category: 'colorful' },
  { id: 'cyberpunk', name: 'Cyberpunk', category: 'colorful' },
  { id: 'valentine', name: 'Valentine', category: 'colorful' },
  { id: 'aqua', name: 'Aqua', category: 'colorful' },
  { id: 'sunset', name: 'Sunset', category: 'colorful' },
];

export interface ThemeConfig {
  // DaisyUI theme
  daisyTheme?: DaisyUITheme;

  // Global Color Palette
  primaryColor?: string;
  secondaryColor?: string;
  accentColor?: string;
  neutralColor?: string;

  // Global Typography
  fontFamily: string;
  headingFontFamily?: string;
  baseFontSize?: FontSize;
  headingFontWeight?: FontWeight;

  // Global Spacing
  defaultSectionPadding?: SpacingSize;
  defaultContentMaxWidth?: MaxWidth;

  // Global Borders & Shadows
  borderRadius?: 'none' | 'sm' | 'md' | 'lg' | 'xl';
  defaultShadow?: 'none' | 'sm' | 'md' | 'lg';

  // Global Button Styles
  buttonStyle?: ButtonVariant;
  buttonBorderRadius?: 'none' | 'sm' | 'md' | 'lg' | 'full';

  // Global Link Styles
  linkColor?: string;
  linkHoverColor?: string;
  linkUnderline?: boolean;

  // Animations
  enableAnimations?: boolean;
  defaultAnimation?: AnimationType;
}

export interface Website {
  id: number;
  user_id: number;
  name: string;
  description?: string;
  template_id?: string;
  theme_config?: ThemeConfig;
  domain?: string;
  status: WebsiteStatus;
  created_at: string;
  updated_at?: string;
  pages: WebsitePage[];
  assets: WebsiteAsset[];
  deployments: WebsiteDeployment[];
}

export interface WebsiteSummary {
  id: number;
  name: string;
  description?: string;
  template_id?: string;
  status: WebsiteStatus;
  page_count: number;
  created_at: string;
  updated_at?: string;
  latest_deployment_url?: string;
}

export interface CreateWebsiteRequest {
  name: string;
  description?: string;
  template_id?: string;
}

export interface UpdateWebsiteRequest {
  name?: string;
  description?: string;
  theme_config?: ThemeConfig;
  status?: WebsiteStatus;
}

// =============================================================================
// TEMPLATE TYPES
// =============================================================================

export type TemplateId = 'blank' | 'marketing' | 'business' | 'portfolio' | 'restaurant' | 'coming-soon';

export interface Template {
  id: TemplateId;
  name: string;
  description: string;
  page_count: number;
  theme_config: ThemeConfig;
}

// =============================================================================
// STATS TYPES
// =============================================================================

export interface WebsiteStats {
  total_websites: number;
  draft_websites: number;
  published_websites: number;
  total_pages: number;
  total_assets: number;
  total_deployments: number;
}

// =============================================================================
// IMAGE SEARCH TYPES (for Freepik/Unsplash)
// =============================================================================

export interface ImageSearchResult {
  id: string;
  url: string;
  thumbnail_url: string;
  width: number;
  height: number;
  alt_text?: string;
  attribution?: string;
  source: 'freepik' | 'unsplash';
}

export interface ImageSearchResponse {
  results: ImageSearchResult[];
  total: number;
  page: number;
  per_page: number;
}

// =============================================================================
// BUILDER STATE TYPES
// =============================================================================

export interface BuilderState {
  selectedWebsiteId: number | null;
  selectedPageId: number | null;
  selectedSectionId: string | null;
  isPreviewMode: boolean;
  previewDevice: 'desktop' | 'tablet' | 'mobile';
  isDirty: boolean;
  undoStack: Section[][];
  redoStack: Section[][];
}

export interface DragItem {
  type: 'section' | 'existing-section';
  sectionType?: SectionType;
  sectionId?: string;
  index?: number;
}
