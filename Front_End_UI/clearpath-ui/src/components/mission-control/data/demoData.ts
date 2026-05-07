/* ============================================================
 * Mission Control — demo data
 * ------------------------------------------------------------
 * TypeScript port of mission-control/mc-data.jsx.
 *
 * The prototype owned its own user, context, modules, briefing,
 * and trajectory data. In the live app:
 *   - User comes from authApi/saasApi
 *   - Module list comes from src/config/modules.ts
 *   - Clock is a live setInterval
 *   - Trajectory + briefing + hero copy stay as demo data here
 *     until backend endpoints exist (follow-up ticket).
 *
 * `defaultModuleDecorations` adds metric/spark/state/etc to
 * modules by id. `MissionControl.tsx` looks up each visible
 * module's id and merges in the decoration so the prototype
 * visual fidelity is preserved without requiring config changes.
 * ============================================================ */

export type Weather = 'calm' | 'single' | 'multi';
export type ModuleState = 'alert' | 'warning' | 'healthy';
export type DeltaDir = 'good-up' | 'good-down' | 'bad-up' | 'bad-down' | 'flat';
export type ModuleVariant = 'data' | 'action' | 'status';
export type CategoryKey = 'ai' | 'analytics' | 'content' | 'productivity';

export interface ModuleDecoration {
  /** Card variant — drives layout. Defaults to 'data' for back-compat. */
  variant?: ModuleVariant;
  /** Health state — drives card border, dot color, sort order. */
  state: ModuleState;
  /** Mark a card as "story owned by hero/briefing"; renders status-only. */
  featured?: boolean;
  /** Lucide icon name (lowercase-hyphen) used inside the module card. */
  icon: string;
  /** Category label shown under the module name (mono, uppercase). */
  cat: string;
  /** Category key — drives accent color (left stripe + icon tint). */
  categoryKey?: CategoryKey;
  /** Description shown on action cards. Falls back to Module.description. */
  description?: string;
  /** Headline metric (data variant only). */
  metric: string;
  metricPrefix?: string;
  unit: string;
  /** Delta blurb (e.g. "+40.1%", "+12 new", "all green"). */
  delta: string;
  deltaDir: DeltaDir;
  deltaIcon: string;
  windowLabel: string;
  foot: string;
  /** Footer button label ("Open", "Investigate", "Generate", etc.). */
  action: string;
  /** 24-point sparkline series. Omitted on featured + action + status cards. */
  spark?: number[];
}

/* Note: the legacy Insight, Trajectory, HeroCopy, HeroPill, InsightAction
 * interfaces and the matching INSIGHTS / TRAJECTORIES / HERO_COPY data
 * exports were removed when McHero / McTrajectoryChart / McBriefing got
 * scrapped in favor of the data-driven McHeroV2. The Command Center now
 * pulls real signals from /command-center/* endpoints + Celery-prepared
 * tables (clarion_briefs, user_session_deltas, clarion_starters). */

/* ============================================================
 * Sparkline shapes
 * ============================================================ */
export const SPARKS: Record<string, number[]> = {
  metaSpike: [18, 18, 19, 20, 21, 22, 23, 25, 27, 28, 28, 29, 28, 28, 29, 30, 31, 30, 29, 30, 31, 30, 29, 30],
  metaCalm: [19.0, 18.8, 18.7, 18.9, 19.1, 19.3, 19.5, 19.6, 19.4, 19.2, 19.0, 18.9, 19.0, 19.1, 19.2, 19.3, 19.2, 19.1, 19.0, 18.9, 18.8, 18.9, 19.0, 19.1],
  gadsCalm: [148, 150, 149, 147, 146, 145, 144, 143, 142, 142, 143, 144, 143, 142, 141, 140, 141, 142, 141, 142, 143, 142, 141, 142],
  gadsAlert: [142, 143, 145, 148, 152, 156, 160, 164, 168, 170, 172, 174, 176, 178, 180, 182, 184, 186, 188, 190, 192, 194, 196, 198],
  ga4Calm: [3200, 3300, 3400, 3500, 3600, 3700, 3800, 3900, 3950, 4000, 4050, 4100, 4150, 4200, 4218, 4150, 4100, 4050, 4000, 3950, 3900, 3850, 3800, 3750],
  ga4Up: [3200, 3300, 3400, 3500, 3600, 3750, 3900, 4050, 4200, 4350, 4500, 4650, 4800, 4950, 5100, 5050, 5000, 4950, 4900, 4850, 4800, 4750, 4700, 4680],
  crmUp: [30, 31, 33, 34, 35, 36, 38, 39, 40, 41, 42, 43, 44, 45, 46, 46, 47, 46, 47, 47, 47, 47, 47, 47],
  crmCalm: [42, 43, 43, 44, 44, 45, 45, 46, 46, 47, 47, 47, 47, 46, 47, 47, 47, 47, 47, 47, 47, 47, 47, 47],
  ctmWarn: [120, 130, 140, 148, 155, 162, 168, 172, 176, 178, 180, 181, 182, 183, 184, 184, 184, 184, 184, 184, 184, 184, 184, 184],
  ctmCalm: [110, 115, 120, 125, 130, 135, 140, 145, 150, 155, 160, 165, 170, 175, 180, 182, 184, 184, 184, 184, 184, 184, 184, 184],
  ctmAlert: [80, 90, 100, 110, 120, 130, 140, 148, 155, 160, 162, 158, 150, 140, 128, 118, 110, 104, 98, 92, 88, 86, 84, 82],
  benCalm: [28, 30, 31, 32, 33, 34, 35, 36, 37, 38, 39, 40, 40, 41, 41, 41, 41, 41, 41, 41, 41, 41, 41, 41],
  benAlert: [38, 39, 40, 41, 42, 40, 38, 35, 32, 30, 28, 26, 24, 22, 20, 19, 18, 17, 16, 15, 15, 14, 14, 14],
  synthCalm: [4, 4, 5, 5, 5, 5, 5, 5, 5, 5, 6, 6, 6, 6, 6, 6, 6, 6, 6, 6, 6, 6, 6, 6],
  syncCalm: [99.95, 99.95, 99.95, 99.94, 99.94, 99.93, 99.93, 99.92, 99.91, 99.90, 99.88, 99.85, 99.82, 99.79, 99.78, 99.80, 99.83, 99.86, 99.89, 99.91, 99.92, 99.93, 99.94, 99.95],
  gbpCalm: [840, 860, 890, 910, 930, 940, 960, 970, 980, 990, 1000, 1010, 1020, 1030, 1040, 1050, 1055, 1060, 1062, 1064, 1066, 1068, 1070, 1072],
  flat: [50, 50, 51, 50, 49, 50, 51, 51, 50, 50, 51, 50, 50, 49, 50, 51, 50, 50, 51, 50, 50, 49, 50, 50],
};

/* ============================================================
 * Default module decorations
 * ------------------------------------------------------------
 * Looked up by module id in the live config. Live modules whose
 * id doesn't match any decoration render as healthy with no
 * metric (just card chrome + sparkline placeholder).
 *
 * Module id mapping live → mc:
 *   meta-dashboard → meta
 *   googleads / dashboard → gads / ga4
 *   crm → crm
 *   ctm-dashboard → ctm
 *   ben → ben
 *   synth-report → synth
 *   sync-monitor → sync
 *   saas-meta → meta, saas-analytics → gads, saas-crm → crm,
 *   saas-ctm → ctm, saas-synth → synth, saas-sync → sync, saas-analyst → analyst
 * ============================================================ */
/* ============================================================
 * Helpers — keep variant + categoryKey close to the data they
 * decorate. Action variants use Module.description from config
 * (the live MissionControl wrapper layers it in) so this file
 * just needs to know the category color + icon + a CTA label.
 * ============================================================ */
function actionDeco(opts: {
  icon: string;
  cat: string;
  categoryKey: CategoryKey;
  description: string;
  action?: string;
}): ModuleDecoration {
  return {
    variant: 'action',
    state: 'healthy',
    icon: opts.icon,
    cat: opts.cat,
    categoryKey: opts.categoryKey,
    description: opts.description,
    metric: '',
    unit: '',
    delta: '',
    deltaDir: 'flat',
    deltaIcon: 'arrow-right',
    windowLabel: '',
    foot: '',
    action: opts.action ?? 'Open',
  };
}

/* ============================================================
 * Data-variant decorations
 * ============================================================ */
const META_DECORATION: ModuleDecoration = {
  variant: 'data',
  state: 'healthy',
  icon: 'aperture',
  cat: 'PAID · Facebook + Instagram',
  categoryKey: 'analytics',
  metric: '19.10',
  metricPrefix: '$',
  unit: 'CPM',
  delta: '−2.1%',
  deltaDir: 'good-down',
  deltaIcon: 'arrow-down-right',
  windowLabel: 'vs trailing 7d',
  foot: '14 campaigns · steady',
  action: 'Open',
  spark: SPARKS.metaCalm,
};

const GADS_DECORATION: ModuleDecoration = {
  variant: 'data',
  state: 'healthy',
  icon: 'search',
  cat: 'PAID · Search + PMax',
  categoryKey: 'analytics',
  metric: '138',
  metricPrefix: '$',
  unit: 'CPL',
  delta: '−6.0%',
  deltaDir: 'good-down',
  deltaIcon: 'arrow-down-right',
  windowLabel: 'vs trailing 7d',
  foot: '8 campaigns',
  action: 'Open',
  spark: SPARKS.gadsCalm,
};

const GA4_DECORATION: ModuleDecoration = {
  variant: 'data',
  state: 'healthy',
  icon: 'bar-chart-3',
  cat: 'WEB · Sessions + Goals',
  categoryKey: 'analytics',
  metric: '5,094',
  unit: 'sessions today',
  delta: '+14.2%',
  deltaDir: 'good-up',
  deltaIcon: 'arrow-up-right',
  windowLabel: 'vs last wk',
  foot: '3 sites · live',
  action: 'Open',
  spark: SPARKS.ga4Up,
};

const CRM_DECORATION: ModuleDecoration = {
  variant: 'data',
  state: 'healthy',
  icon: 'users',
  cat: 'PIPELINE · Leads + Admits',
  categoryKey: 'analytics',
  metric: '47',
  unit: 'open leads',
  delta: '+12 new',
  deltaDir: 'good-up',
  deltaIcon: 'arrow-up-right',
  windowLabel: 'today',
  foot: '7 admits this wk',
  action: 'Open',
  spark: SPARKS.crmUp,
};

const CTM_DECORATION: ModuleDecoration = {
  variant: 'data',
  state: 'healthy',
  icon: 'phone-call',
  cat: 'VOICE · Inbound + Routing',
  categoryKey: 'analytics',
  metric: '212',
  unit: 'calls today',
  delta: '+8 vs avg',
  deltaDir: 'good-up',
  deltaIcon: 'arrow-up-right',
  windowLabel: 'all hours covered',
  foot: '0 missed today',
  action: 'Open',
  spark: SPARKS.ctmCalm,
};

const BEN_DECORATION: ModuleDecoration = {
  variant: 'data',
  state: 'healthy',
  icon: 'shield-check',
  cat: 'VERIFY · Eligibility',
  categoryKey: 'productivity',
  metric: '46',
  unit: 'VOBs · 24h',
  delta: '+12 vs avg',
  deltaDir: 'good-up',
  deltaIcon: 'arrow-up-right',
  windowLabel: 'today',
  foot: '94% in-network',
  action: 'Open',
  spark: SPARKS.benCalm,
};

const SYNTH_DECORATION: ModuleDecoration = {
  variant: 'data',
  state: 'healthy',
  icon: 'file-text',
  cat: 'CONTENT · Generated',
  categoryKey: 'analytics',
  metric: '6',
  unit: 'reports queued',
  delta: 'on schedule',
  deltaDir: 'flat',
  deltaIcon: 'check',
  windowLabel: 'this week',
  foot: 'Friday brief in 2h',
  action: 'Generate',
  spark: SPARKS.synthCalm,
};

const GBP_DECORATION: ModuleDecoration = {
  variant: 'data',
  state: 'healthy',
  icon: 'map-pin',
  cat: 'LOCAL · GBP · Reviews',
  categoryKey: 'analytics',
  metric: '1,072',
  unit: 'profile views · 7d',
  delta: '+22%',
  deltaDir: 'good-up',
  deltaIcon: 'arrow-up-right',
  windowLabel: '3 locations',
  foot: '4.7★ · 2 new reviews',
  action: 'Open',
  spark: SPARKS.gbpCalm,
};

const SYNC_DECORATION: ModuleDecoration = {
  variant: 'status',
  state: 'healthy',
  icon: 'activity',
  cat: 'INFRA · Connectors',
  categoryKey: 'analytics',
  metric: '99.9',
  unit: '% uptime',
  delta: 'all green',
  deltaDir: 'flat',
  deltaIcon: 'check',
  windowLabel: '7 days',
  foot: '9/9 sources live',
  action: 'Status',
};

const ANALYST_DECORATION: ModuleDecoration = {
  variant: 'data',
  state: 'healthy',
  icon: 'message-square',
  cat: 'AI · CONVERSATIONAL',
  categoryKey: 'ai',
  metric: '24',
  unit: 'questions today',
  delta: '+9 vs avg',
  deltaDir: 'good-up',
  deltaIcon: 'arrow-up-right',
  windowLabel: 'this week',
  foot: 'Always available',
  action: 'Ask',
  spark: SPARKS.flat,
};

const REP_MONITOR_DECORATION: ModuleDecoration = {
  variant: 'data',
  state: 'healthy',
  icon: 'headphones',
  cat: 'OPS · Live Floor',
  categoryKey: 'productivity',
  metric: '8',
  unit: 'reps live',
  delta: 'all engaged',
  deltaDir: 'good-up',
  deltaIcon: 'arrow-up-right',
  windowLabel: 'right now',
  foot: 'Avg handle 4m 22s',
  action: 'Open',
  spark: SPARKS.flat,
};

/* ============================================================
 * Action-variant decorations — tools you use, not numbers
 * ============================================================ */
const DATABASE_DECO = actionDeco({
  icon: 'database',
  cat: 'DATA · Explorer',
  categoryKey: 'analytics',
  description: 'Query and inspect data across all sources.',
  action: 'Query',
});

const ACTIVITY_DECO = actionDeco({
  icon: 'shield',
  cat: 'OPS · Audit',
  categoryKey: 'productivity',
  description: 'User activity and security audit log.',
  action: 'Open',
});

const BLOG_DECO = actionDeco({
  icon: 'feather',
  cat: 'CONTENT · Long-form',
  categoryKey: 'content',
  description: 'AI-assisted blog and article writer.',
  action: 'Write',
});

const PROSPECTOR_DECO = actionDeco({
  icon: 'target',
  cat: 'CONTENT · Lead-gen',
  categoryKey: 'content',
  description: 'Find and qualify business leads.',
  action: 'Search',
});

const MEDIA_GEN_DECO = actionDeco({
  icon: 'video',
  cat: 'CONTENT · Creative',
  categoryKey: 'content',
  description: 'AI-powered ad creatives, video, and image gen.',
  action: 'Create',
});

const TASKS_DECO = actionDeco({
  icon: 'check-square',
  cat: 'WORK · Tasks',
  categoryKey: 'productivity',
  description: 'Team task management and assignments.',
  action: 'Open',
});

const MESSAGES_DECO = actionDeco({
  icon: 'messages-square',
  cat: 'WORK · Team chat',
  categoryKey: 'productivity',
  description: 'Internal team chat and direct messages.',
  action: 'Open',
});

const SITES_DECO = actionDeco({
  icon: 'globe',
  cat: 'BUILD · Sites',
  categoryKey: 'productivity',
  description: 'Build and deploy facility websites.',
  action: 'Build',
});

const DIALER_DECO = actionDeco({
  icon: 'phone-call',
  cat: 'VOICE · Outbound',
  categoryKey: 'productivity',
  description: 'Continuous auto-dial system for reps.',
  action: 'Launch',
});

const COACH_DECO = actionDeco({
  icon: 'mic',
  cat: 'VOICE · Live coaching',
  categoryKey: 'productivity',
  description: 'Real-time AI coaching during calls.',
  action: 'Open',
});

const SMS_INBOX_DECO = actionDeco({
  icon: 'message-circle',
  cat: 'INBOX · SMS',
  categoryKey: 'productivity',
  description: 'Two-way lead messaging via SMS.',
  action: 'Open',
});

const MESSENGER_INBOX_DECO = actionDeco({
  icon: 'send',
  cat: 'INBOX · Messenger',
  categoryKey: 'productivity',
  description: 'Facebook Messenger leads and replies.',
  action: 'Open',
});

/**
 * Look up a decoration for any module id used by either internal
 * or SaaS module configs. Returns undefined for ids we have no
 * decoration for — caller should render a healthy fallback.
 */
export const defaultModuleDecorations: Record<string, ModuleDecoration> = {
  // Internal — Analytics & Data (data variant)
  'meta-dashboard': META_DECORATION,
  'googleads': GADS_DECORATION, // moved into Analytics; renders as a data card
  'crm': CRM_DECORATION,
  'ctm-dashboard': CTM_DECORATION,
  'synth-report': SYNTH_DECORATION,
  // Internal — Analytics & Data (action / status variants)
  'database': DATABASE_DECO,
  'sync-monitor': SYNC_DECORATION,
  // Internal — Productivity (data + action)
  'ben': BEN_DECORATION,
  'rep-monitor': REP_MONITOR_DECORATION,
  'activity': ACTIVITY_DECO,
  // Internal — Content
  'blogpost': BLOG_DECO,
  'prospector': PROSPECTOR_DECO,
  'media-generator': MEDIA_GEN_DECO,
  // Internal — Productivity (action variants)
  'tasks': TASKS_DECO,
  'messages': MESSAGES_DECO,
  'website-builder': SITES_DECO,
  'auto-dialer': DIALER_DECO,
  'live-coach': COACH_DECO,
  'sms-inbox': SMS_INBOX_DECO,
  'messenger-inbox': MESSENGER_INBOX_DECO,
  // Internal — AI (kept for direct navigation; not in any visible category)
  'analyst': ANALYST_DECORATION,

  // SaaS config ids
  'saas-meta': META_DECORATION,
  'saas-analytics': GADS_DECORATION,
  'saas-crm': CRM_DECORATION,
  'saas-ctm': CTM_DECORATION,
  'saas-ben': BEN_DECORATION,
  'saas-synth': SYNTH_DECORATION,
  'saas-sync': SYNC_DECORATION,
  'saas-messages': MESSAGES_DECO,
  'saas-analyst': ANALYST_DECORATION,

  // Generic catch-all keys (used by demo data outside the live config)
  'meta': META_DECORATION,
  'gads': GADS_DECORATION,
  'ga4': GA4_DECORATION,
  'ctm': CTM_DECORATION,
  'synth': SYNTH_DECORATION,
  'sync': SYNC_DECORATION,
  'gbp': GBP_DECORATION,
};

/**
 * Healthy fallback for modules we don't have a tailored decoration for
 * (e.g., website-builder, prospector, blogpost, tasks, messages, etc.).
 * Caller injects the live module's icon name + cat label.
 */
export function makeFallbackDecoration(opts: {
  iconName: string;
  cat?: string;
  unit?: string;
  categoryKey?: CategoryKey;
  variant?: ModuleVariant;
  description?: string;
  action?: string;
}): ModuleDecoration {
  // Infer variant from category if not explicit: content/productivity → action.
  const variant: ModuleVariant =
    opts.variant ??
    (opts.categoryKey === 'content' || opts.categoryKey === 'productivity'
      ? 'action'
      : 'data');

  if (variant === 'action') {
    return {
      variant: 'action',
      state: 'healthy',
      icon: opts.iconName,
      cat: opts.cat || 'MODULE',
      categoryKey: opts.categoryKey,
      description: opts.description,
      metric: '',
      unit: '',
      delta: '',
      deltaDir: 'flat',
      deltaIcon: 'arrow-right',
      windowLabel: '',
      foot: '',
      action: opts.action ?? 'Open',
    };
  }

  return {
    variant,
    state: 'healthy',
    icon: opts.iconName,
    cat: opts.cat || 'MODULE',
    categoryKey: opts.categoryKey,
    metric: '—',
    unit: opts.unit || 'ready',
    delta: 'all green',
    deltaDir: 'flat',
    deltaIcon: 'check',
    windowLabel: 'available',
    foot: 'No incidents',
    action: opts.action ?? 'Open',
    spark: variant === 'status' ? undefined : SPARKS.flat,
  };
}
