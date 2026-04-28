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
export type InsightTone = 'alert' | 'warn' | 'win' | 'rhythm';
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

export interface InsightAction {
  label: string;
  icon: string;
  primary?: boolean;
}

export interface Insight {
  tone: InsightTone;
  icon: string;
  tag: string;
  time: string;
  /** Pre-rendered HTML — rendered via dangerouslySetInnerHTML. */
  text: string;
  actions: InsightAction[];
}

export interface Trajectory {
  title: string;
  sub: string;
  rangeOptions: string[];
  yLabels: string[];
  yMin: number;
  yMax: number;
  nowIndex: number;
  spikeIndex: number;
  baseline: number[];
  actual: number[];
  spike: { tag: string; msg: string } | null;
  deltaPct: string;
  overspend?: string | null;
  foretell?: string | null;
}

export interface HeroPill {
  icon: string;
  label: string;
}

export interface HeroCopy {
  eyebrow: string;
  line1: string;
  line2: string;
  pulse: boolean;
  pills: HeroPill[];
  trajectoryKey: 'meta' | 'pipeline' | 'multi';
  briefKey: Weather;
  briefSub: string;
}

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
 * Trajectory chart shapes — keyed by hero state
 * ============================================================ */
export const TRAJECTORIES: Record<HeroCopy['trajectoryKey'], Trajectory> = {
  meta: {
    title: 'Meta CPM trajectory',
    sub: 'Last 24 hours · cost per mille across all Meta accounts',
    rangeOptions: ['24h', '7d', '30d'],
    yLabels: ['$10', '$15', '$20', '$25', '$30'],
    yMin: 8,
    yMax: 32,
    nowIndex: 23,
    spikeIndex: 17,
    baseline: [18.4, 18.1, 17.9, 18.0, 18.2, 18.5, 18.7, 19.1, 19.4, 19.6, 19.8, 20.0, 20.1, 20.0, 19.9, 19.8, 19.7, 19.6, 19.5, 19.4, 19.2, 19.0, 18.8, 18.6],
    actual: [18.6, 18.3, 18.1, 18.4, 18.6, 19.0, 19.5, 20.1, 20.6, 21.0, 21.4, 21.9, 22.5, 23.1, 23.8, 24.6, 25.7, 28.4, 27.8, 27.1, 26.8, 27.4, 28.1, 28.4],
    spike: { tag: '⚠ Anomaly · 17:00', msg: 'Meta CPM jumped to <b>$28.40</b> — <b>+40%</b> vs trailing 7d. Brand video creative entered fatigue.' },
    deltaPct: '+40.1%',
    overspend: '$1,840',
  },
  pipeline: {
    title: 'Pipeline · admits trajectory',
    sub: 'Last 14 days · qualified leads → admits across 3 facilities',
    rangeOptions: ['14d', '30d', 'QTD'],
    yLabels: ['0', '5', '10', '15', '20'],
    yMin: 0,
    yMax: 22,
    nowIndex: 23,
    spikeIndex: -1,
    baseline: [9, 9, 10, 10, 10, 11, 11, 11, 12, 12, 12, 12, 12, 13, 13, 13, 13, 13, 13, 13, 13, 13, 13, 13],
    actual: [10, 10, 11, 11, 12, 12, 13, 13, 14, 14, 15, 15, 15, 16, 16, 16, 17, 17, 17, 17, 18, 18, 18, 18],
    spike: null,
    deltaPct: '+18.4%',
    overspend: null,
    foretell: 'Friday will close near <b>22 admits</b> if pace holds',
  },
  multi: {
    title: 'Anomaly index · all sources',
    sub: 'Last 24 hours · weighted variance across 9 connectors',
    rangeOptions: ['24h', '7d', '30d'],
    yLabels: ['0', '25', '50', '75', '100'],
    yMin: 0,
    yMax: 100,
    nowIndex: 23,
    spikeIndex: 22,
    baseline: [12, 12, 11, 11, 12, 13, 14, 15, 16, 17, 18, 18, 19, 19, 20, 21, 22, 22, 21, 20, 20, 21, 21, 21],
    actual: [14, 15, 18, 22, 28, 34, 40, 46, 52, 58, 62, 66, 70, 68, 65, 68, 72, 78, 82, 86, 88, 92, 96, 94],
    spike: { tag: '⚠ Index · 96', msg: 'Three concurrent anomalies — <b>Meta CPM</b>, <b>Call routing</b>, <b>B.E.N. eligibility</b>. Compound risk elevated.' },
    deltaPct: '+312%',
    overspend: '3 active',
  },
};

/* ============================================================
 * Insight stacks — keyed by weather state
 * ============================================================ */
export const INSIGHTS: Record<Weather, Insight[]> = {
  single: [
    {
      tone: 'alert', icon: 'trending-up', tag: 'Spend', time: 'Detected 18 min ago',
      text: 'Meta CPM has climbed <b>+40% in 24h</b>, driven by Brand-Video creative fatigue. Estimated <b>$1,840</b> overspend if held until midnight.',
      actions: [{ label: 'Investigate', icon: 'search', primary: true }, { label: 'Pause creative', icon: 'pause' }],
    },
    {
      tone: 'warn', icon: 'phone-off', tag: 'Voice', time: 'Pattern · 6 days',
      text: 'On average <b>14 inbound calls</b> hit voicemail after 6pm — a <b>9.1% lost-lead</b> rate. Coverage extension or Twilio reroute available.',
      actions: [{ label: 'See call log', icon: 'list', primary: true }, { label: 'Dismiss', icon: 'x' }],
    },
    {
      tone: 'win', icon: 'sparkles', tag: 'Opportunity', time: '4h forecast',
      text: 'Google Search CPL is steady at <b>$142</b> with headroom on three campaigns. Shifting <b>$600/day</b> from Meta could yield <b>~4 admits</b>.',
      actions: [{ label: 'See plan', icon: 'arrow-right', primary: true }, { label: 'Snooze', icon: 'clock' }],
    },
  ],
  calm: [
    {
      tone: 'win', icon: 'trending-up', tag: 'Pipeline', time: '14d trend',
      text: 'Qualified leads are tracking <b>+18.4%</b> vs last week. <b>Brookhaven</b> is leading; <b>Cypress House</b> just crossed its monthly admits goal.',
      actions: [{ label: 'Brief the team', icon: 'send', primary: true }, { label: 'Snapshot', icon: 'camera' }],
    },
    {
      tone: 'win', icon: 'target', tag: 'Spend', time: 'Today',
      text: 'Combined CPL is <b>$138</b> — 6% under target. Room to scale Google Search by <b>$400/day</b> without breaching the cap.',
      actions: [{ label: 'See scale plan', icon: 'arrow-right', primary: true }, { label: 'Hold steady', icon: 'pause' }],
    },
    {
      tone: 'rhythm', icon: 'clock', tag: 'Rhythm', time: 'Due in 2h',
      text: '<b>Friday brief</b> for Brookhaven and Cypress House is due at <b>5:00pm CT</b>. Last week\'s draft saved you 38 minutes — generate this one?',
      actions: [{ label: 'Generate draft', icon: 'file-text', primary: true }, { label: 'Snooze', icon: 'clock' }],
    },
  ],
  multi: [
    {
      tone: 'alert', icon: 'trending-up', tag: '#1 · Spend', time: 'Detected 18m ago',
      text: '<b>Meta CPM +40%</b> in 24h. Brand-Video creative fatigued. <b>$1,840</b> projected overspend tonight.',
      actions: [{ label: 'Investigate', icon: 'search', primary: true }, { label: 'Pause creative', icon: 'pause' }],
    },
    {
      tone: 'alert', icon: 'phone-off', tag: '#2 · Voice', time: 'Detected 42m ago',
      text: '<b>Call routing failing</b> for Brookhaven — 31 calls dropped to busy in 3h. Twilio failover not engaged.',
      actions: [{ label: 'Open routing', icon: 'phone-call', primary: true }, { label: 'Page on-call', icon: 'bell' }],
    },
    {
      tone: 'alert', icon: 'shield-alert', tag: '#3 · Verify', time: 'Detected 8m ago',
      text: '<b>B.E.N. eligibility queue</b> stalled at 23 unverified — payor API returning 5xx since 14:31. Admits at risk.',
      actions: [{ label: 'See queue', icon: 'list', primary: true }, { label: 'Retry batch', icon: 'refresh-cw' }],
    },
  ],
};

/* ============================================================
 * Hero copy per weather state
 * ============================================================ */
export const HERO_COPY: Record<Weather, HeroCopy> = {
  single: {
    eyebrow: "Today's brief · Monday",
    line1: 'Good afternoon, Kevin.',
    line2: 'One thing needs you',
    pulse: true,
    pills: [
      { icon: 'trending-up', label: 'Why is Meta CPM up?' },
      { icon: 'phone-call', label: "Show today's calls" },
      { icon: 'users', label: 'Pipeline by stage' },
      { icon: 'file-text', label: 'Build weekly report' },
    ],
    trajectoryKey: 'meta',
    briefKey: 'single',
    briefSub: '3 detected · last 7 days',
  },
  calm: {
    eyebrow: "Today's brief",
    line1: 'Good afternoon, Kevin.',
    line2: "Everything's holding.",
    pulse: false,
    pills: [
      { icon: 'send', label: 'Brief the team' },
      { icon: 'file-text', label: 'Generate Friday report' },
      { icon: 'trending-up', label: 'Show pipeline trend' },
      { icon: 'target', label: 'Where can we scale?' },
    ],
    trajectoryKey: 'pipeline',
    briefKey: 'calm',
    briefSub: 'Forward-looking · this week',
  },
  multi: {
    eyebrow: "Today's brief · Monday",
    line1: 'Good afternoon, Kevin.',
    line2: 'Three things need you',
    pulse: true,
    pills: [
      { icon: 'list', label: 'Triage all 3' },
      { icon: 'bell', label: 'Page on-call' },
      { icon: 'phone-call', label: 'Open routing' },
      { icon: 'pause', label: 'Pause Meta spend' },
    ],
    trajectoryKey: 'multi',
    briefKey: 'multi',
    briefSub: '3 active · ranked by impact',
  },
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
