/* ============================================================
 * Launcher map — module identity + launcher state
 * ------------------------------------------------------------
 * Modules are doors, not dashboards. Each tile carries:
 *   1. an identity (glyph + name + subtitle + identity color)
 *   2. one of four launcher states
 *   3. (optionally) a status pill for ops/infra signals
 *
 * Identity color is a per-module brand fingerprint and never
 * changes with status. Status semantics live on the pill only.
 *
 * This file is the single source of truth for the mapping.
 * Adjust here, not in component code.
 * ============================================================ */

export type LauncherState = 'default' | 'with-status-line' | 'action' | 'not-connected';

export type LauncherStatus = 'healthy' | 'watch' | 'alert' | 'not-connected';

export type LauncherCategory = 'analytics' | 'content' | 'productivity';

/** Tile width in grid columns (height is always one row). 1x1 is the
 *  default launcher; 2x1 and 3x1 are reserved for telemetry-rich
 *  modules that earn a wider footprint to surface a metric inline.
 *  Cards never grow taller — only wider. */
export type TileSize = '1x1' | '2x1' | '3x1';

/** Metric block rendered inline (right side of the body row) on
 *  wider tiles. Optional — small modules don't need it. */
export interface LauncherMetric {
  /** Display value (e.g. "19.10", "138", "5,094"). String so the
   *  caller controls formatting. */
  value: string;
  /** Optional prefix character (e.g. "$"). Rendered tight against
   *  the value. */
  prefix?: string;
  /** Unit label below the value (e.g. "CPM", "CPL", "sessions"). */
  unit: string;
  /** Delta blurb (e.g. "−2.1%", "+12 new"). Empty string hides it. */
  delta?: string;
  /** Delta direction — drives color and arrow. */
  deltaDir?: 'good-up' | 'good-down' | 'bad-up' | 'bad-down' | 'flat';
  /** Window context (e.g. "vs 7d avg", "today"). */
  window?: string;
}

export interface LauncherIdentity {
  /** Card layout state. */
  state: LauncherState;
  /** Category bucket — drives section grouping. */
  category: LauncherCategory;
  /** Short type label under the module name (e.g. "PAID · Facebook + Instagram"). */
  subtitle: string;
  /** Persistent identity color in #rrggbb. Used for the glyph treatment only —
   *  never the status pill. */
  identityColor: string;
  /** Path to a brand SVG in /public/brand/, or undefined for a lucide glyph. */
  glyphSrc?: string;
  /** Lucide icon name (lowercase-hyphen) — used when glyphSrc is undefined. */
  glyphIcon?: string;

  /** State-A/B status: pill semantic. Default 'healthy'. Demo-driven; will be
   *  wired to real telemetry in a future epic. */
  status?: LauncherStatus;
  /** State-B only: the one supporting line under the title. */
  statusLine?: string;

  /** State-C only: action verb in the footer (WRITE, SEARCH, CREATE, BUILD,
   *  LAUNCH, etc.). */
  actionVerb?: string;

  /** Grid footprint. Defaults to '1x1' — the standard launcher tile.
   *  Wider tiles get to render a metric block inline. Height never grows. */
  tileSize?: TileSize;
  /** Inline metric shown on wider tiles. Ignored on 1x1. */
  metric?: LauncherMetric;

  /** v2.3: when set, the launcher card reads its status dot color and
   *  inline headline metric from the `briefs[briefKey]` slot in the
   *  module-briefs API response. Used by the 3 modules that get a daily
   *  Clarion brief — Meta Ads, Google Ads, CTM Dashboard. */
  briefKey?: 'meta' | 'googleads' | 'ctm';

  /** v2.3: when set, the launcher card reads its inline headline metric
   *  from the `module_metrics[metricKey]` slot in the state-of-business
   *  response. Used by modules without a daily brief but with a worth-
   *  showing supplemental metric — B.E.N., Sync Monitor, CRM. Ignored
   *  when `briefKey` is also set (brief metric wins). */
  metricKey?: 'ben' | 'sync' | 'crm';
}

/* ============================================================
 * Mapping — internal modules
 * ============================================================ */
export const INTERNAL_LAUNCHER_MAP: Record<string, LauncherIdentity> = {
  // ── Analytics & Data ─────────────────────────────────────────
  'meta-dashboard': {
    state: 'default',
    category: 'analytics',
    subtitle: 'Paid · Facebook + Instagram',
    identityColor: '#0866FF',
    glyphSrc: '/brand/meta.svg',
    status: 'healthy',
    briefKey: 'meta',
  },
  'googleads': {
    state: 'default',
    category: 'analytics',
    subtitle: 'Paid · Search + PMax',
    identityColor: '#4285F4',
    glyphSrc: '/brand/google-ads.svg',
    status: 'healthy',
    briefKey: 'googleads',
  },
  'crm': {
    state: 'default',
    category: 'analytics',
    subtitle: 'Charm · Leads + admits',
    identityColor: '#FF4789',
    glyphIcon: 'heart-pulse',
    status: 'healthy',
    metricKey: 'crm',
  },
  'database': {
    state: 'default',
    category: 'analytics',
    subtitle: 'Data · Explorer',
    identityColor: '#5B8DEF',
    glyphIcon: 'database',
    status: 'healthy',
  },
  'ctm-dashboard': {
    state: 'default',
    category: 'analytics',
    subtitle: 'Voice · Inbound tracking',
    identityColor: '#00A99D',
    glyphIcon: 'phone-call',
    status: 'healthy',
    briefKey: 'ctm',
  },
  'synth-report': {
    state: 'default',
    category: 'analytics',
    subtitle: 'Unified performance report',
    identityColor: '#8B5CF6',
    glyphIcon: 'trending-up',
    status: 'healthy',
  },
  'pulse': {
    state: 'default',
    category: 'analytics',
    subtitle: 'Daily briefings · 30d/7d insights',
    identityColor: '#FF4789',
    glyphIcon: 'sparkles',
    status: 'healthy',
  },
  'sync-monitor': {
    state: 'default',
    category: 'analytics',
    subtitle: 'Infra · Connector health',
    identityColor: '#10B981',
    glyphIcon: 'refresh-cw',
    status: 'healthy',
    metricKey: 'sync',
  },

  // ── Content & Marketing ─────────────────────────────────────
  'blogpost': {
    state: 'action',
    category: 'content',
    subtitle: 'AI-assisted blog and article writer',
    identityColor: '#A855F7',
    glyphIcon: 'feather',
    actionVerb: 'Write',
  },
  'prospector': {
    state: 'action',
    category: 'content',
    subtitle: 'Find and qualify business leads',
    identityColor: '#14B8A6',
    glyphIcon: 'target',
    actionVerb: 'Search',
  },
  'media-generator': {
    state: 'action',
    category: 'content',
    subtitle: 'AI ad creatives, video, and image gen',
    identityColor: '#EC4899',
    glyphIcon: 'video',
    actionVerb: 'Create',
  },
  'ads-generator': {
    // AI tool that drafts Google Ads copy. Lives at /googleads (legacy
    // path retained). Action-state tool — no status dot, no metric.
    state: 'action',
    category: 'content',
    subtitle: 'AI-drafted Google Ads copy',
    identityColor: '#F59E0B',
    glyphIcon: 'megaphone',
    actionVerb: 'Draft',
  },

  // ── Workflow / Productivity ─────────────────────────────────
  'ben': {
    state: 'default',
    category: 'productivity',
    subtitle: 'Benefits Eligibility Navigator',
    identityColor: '#10B981',
    glyphIcon: 'shield-check',
    status: 'healthy',
    metricKey: 'ben',
  },
  'tasks': {
    state: 'default',
    category: 'productivity',
    subtitle: 'Team task management',
    identityColor: '#F59E0B',
    glyphIcon: 'check-square',
    status: 'healthy',
  },
  'messages': {
    state: 'default',
    category: 'productivity',
    subtitle: 'Team chat and direct messages',
    identityColor: '#8B5CF6',
    glyphIcon: 'messages-square',
    status: 'healthy',
  },
  'website-builder': {
    state: 'action',
    category: 'productivity',
    subtitle: 'Build and deploy facility websites',
    identityColor: '#65A30D',
    glyphIcon: 'globe',
    actionVerb: 'Build',
  },
  'auto-dialer': {
    state: 'action',
    category: 'productivity',
    subtitle: 'Continuous auto-dial system for reps',
    identityColor: '#EA580C',
    glyphIcon: 'phone-call',
    actionVerb: 'Launch',
  },
  'live-coach': {
    state: 'action',
    category: 'productivity',
    subtitle: 'Real-time AI coaching during calls',
    identityColor: '#06B6D4',
    glyphIcon: 'mic',
    actionVerb: 'Open',
  },
  'sms-inbox': {
    state: 'default',
    category: 'productivity',
    subtitle: 'Two-way lead messaging via SMS',
    identityColor: '#22C55E',
    glyphIcon: 'message-circle',
    status: 'healthy',
  },
  'messenger-inbox': {
    state: 'default',
    category: 'productivity',
    subtitle: 'Facebook Messenger leads and replies',
    identityColor: '#0866FF',
    glyphSrc: '/brand/meta.svg',
    status: 'healthy',
  },
  'rep-monitor': {
    state: 'default',
    category: 'productivity',
    subtitle: 'Live floor · rep statistics',
    identityColor: '#F59E0B',
    glyphIcon: 'headphones',
    status: 'healthy',
  },
  'activity': {
    state: 'default',
    category: 'productivity',
    subtitle: 'User activity and security audit',
    identityColor: '#6366F1',
    glyphIcon: 'shield',
    status: 'healthy',
  },
};

/* ============================================================
 * Mapping — SaaS modules (identity + state mirror their internal
 * twins; ids differ only by the saas- prefix).
 * ============================================================ */
export const SAAS_LAUNCHER_MAP: Record<string, LauncherIdentity> = {
  'saas-meta':      INTERNAL_LAUNCHER_MAP['meta-dashboard'],
  'saas-analytics': INTERNAL_LAUNCHER_MAP['googleads'],
  'saas-crm':       INTERNAL_LAUNCHER_MAP['crm'],
  'saas-ctm':       INTERNAL_LAUNCHER_MAP['ctm-dashboard'],
  'saas-ben':       INTERNAL_LAUNCHER_MAP['ben'],
  'saas-synth':     INTERNAL_LAUNCHER_MAP['synth-report'],
  'saas-pulse':     INTERNAL_LAUNCHER_MAP['pulse'],
  'saas-sync':      INTERNAL_LAUNCHER_MAP['sync-monitor'],
  'saas-messages':  INTERNAL_LAUNCHER_MAP['messages'],
};

/**
 * Look up a module's launcher identity. Returns a safe default for
 * unknown ids so the grid never blanks out — caller should treat
 * undefined glyph as a fallback dot.
 */
export function getLauncherIdentity(id: string): LauncherIdentity {
  return (
    INTERNAL_LAUNCHER_MAP[id] ??
    SAAS_LAUNCHER_MAP[id] ?? {
      state: 'default',
      category: 'productivity',
      subtitle: 'Module',
      identityColor: '#64748B',
      glyphIcon: 'activity',
      status: 'healthy',
    }
  );
}
