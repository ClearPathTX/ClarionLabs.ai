/* global React */
/* Command Center · Mission Control — data layer (iter 2)
 * Three weather states: single-alert (default), calm, multi-alert.
 * 9 modules total to fill the 3×3 grid and match "9 sources" footer.
 *
 * Iteration 2 additions:
 *   - Each module carries a persistent `idColor` token (used by the icon tile)
 *   - Calm state showcases all three no-data patterns:
 *       SynthReport  → secondary-signal (no primary metric, queue stats only)
 *       Business Profile → onboarding/connect (not yet wired)
 *       Sync Monitor → compact half-height card
 */

const MC_USER = { name: 'Kevin', initials: 'KR' };
const MC_CONTEXT = {
  weekday: 'Monday',
  timeLabel: 'afternoon',
  clockISO: '2026-04-27T14:53:00',
  clientCount: 3,
  sourceCount: 6,           // Command Center surfaces 6 priority modules
  totalModules: 22,         // Modules launcher carries the full surface area
  window: 'last 7 days vs prior 7',
};

/* ===== Sparkline shapes ===== */
const SPARKS = {
  metaSpike: [18,18,19,20,21,22,23,25,27,28,28,29,28,28,29,30,31,30,29,30,31,30,29,30],
  metaCalm:  [19.0,18.8,18.7,18.9,19.1,19.3,19.5,19.6,19.4,19.2,19.0,18.9,19.0,19.1,19.2,19.3,19.2,19.1,19.0,18.9,18.8,18.9,19.0,19.1],
  gadsCalm:  [148,150,149,147,146,145,144,143,142,142,143,144,143,142,141,140,141,142,141,142,143,142,141,142],
  gadsAlert: [142,143,145,148,152,156,160,164,168,170,172,174,176,178,180,182,184,186,188,190,192,194,196,198],
  ga4Calm:   [3200,3300,3400,3500,3600,3700,3800,3900,3950,4000,4050,4100,4150,4200,4218,4150,4100,4050,4000,3950,3900,3850,3800,3750],
  ga4Up:     [3200,3300,3400,3500,3600,3750,3900,4050,4200,4350,4500,4650,4800,4950,5100,5050,5000,4950,4900,4850,4800,4750,4700,4680],
  crmUp:     [30,31,33,34,35,36,38,39,40,41,42,43,44,45,46,46,47,46,47,47,47,47,47,47],
  crmCalm:   [42,43,43,44,44,45,45,46,46,47,47,47,47,46,47,47,47,47,47,47,47,47,47,47],
  ctmWarn:   [120,130,140,148,155,162,168,172,176,178,180,181,182,183,184,184,184,184,184,184,184,184,184,184],
  ctmCalm:   [110,115,120,125,130,135,140,145,150,155,160,165,170,175,180,182,184,184,184,184,184,184,184,184],
  ctmAlert:  [80,90,100,110,120,130,140,148,155,160,162,158,150,140,128,118,110,104,98,92,88,86,84,82],
  benCalm:   [28,30,31,32,33,34,35,36,37,38,39,40,40,41,41,41,41,41,41,41,41,41,41,41],
  benAlert:  [38,39,40,41,42,40,38,35,32,30,28,26,24,22,20,19,18,17,16,15,15,14,14,14],
  synthCalm: [4,4,5,5,5,5,5,5,5,5,6,6,6,6,6,6,6,6,6,6,6,6,6,6],
  /* Sync at 99.9% uptime: nearly flat with one or two faint dips. Shape is the story. */
  syncCalm:  [99.95,99.95,99.95,99.95,99.95,99.95,99.95,99.95,99.93,99.95,99.95,99.95,99.95,99.95,99.95,99.95,99.95,99.95,99.92,99.95,99.95,99.95,99.95,99.95],
  gbpCalm:   [840,860,890,910,930,940,960,970,980,990,1000,1010,1020,1030,1040,1050,1055,1060,1062,1064,1066,1068,1070,1072],
  flat:      [50,50,51,50,49,50,51,51,50,50,51,50,50,49,50,51,50,50,51,50,50,49,50,50],
};

/* ===== Trajectory chart ===== */
const TRAJECTORIES = {
  meta: {
    title: 'Meta CPM trajectory',
    sub: 'Last 24 hours · cost per mille across all Meta accounts',
    rangeOptions: ['24h','7d','30d'],
    yLabels: ['$10','$15','$20','$25','$30'],
    yMin: 8, yMax: 32,
    nowIndex: 23, spikeIndex: 17,
    baseline: [18.4,18.1,17.9,18.0,18.2,18.5,18.7,19.1,19.4,19.6,19.8,20.0,20.1,20.0,19.9,19.8,19.7,19.6,19.5,19.4,19.2,19.0,18.8,18.6],
    actual:   [18.6,18.3,18.1,18.4,18.6,19.0,19.5,20.1,20.6,21.0,21.4,21.9,22.5,23.1,23.8,24.6,25.7,28.4,27.8,27.1,26.8,27.4,28.1,28.4],
    spike: { tag: '⚠ Anomaly · 17:00', msg: 'Meta CPM jumped to <b>$28.40</b> — <b>+40%</b> vs trailing 7d. Brand video creative entered fatigue.' },
    deltaPct: '+40.1%', overspend: '$1,840',
  },
  pipeline: {
    title: 'Pipeline · admits trajectory',
    sub: 'Last 14 days · qualified leads → admits across 3 facilities',
    rangeOptions: ['14d','30d','QTD'],
    yLabels: ['0','5','10','15','20'],
    yMin: 0, yMax: 22,
    nowIndex: 23, spikeIndex: -1,
    baseline: [9,9,10,10,10,11,11,11,12,12,12,12,12,13,13,13,13,13,13,13,13,13,13,13],
    actual:   [10,10,11,11,12,12,13,13,14,14,15,15,15,16,16,16,17,17,17,17,18,18,18,18],
    spike: null,
    deltaPct: '+18.4%', overspend: null, foretell: 'Friday will close near <b>22 admits</b> if pace holds',
  },
  leads: {
    title: 'Open leads trajectory',
    sub: 'Last 14 days · qualified leads in pipeline across 3 facilities',
    rangeOptions: ['14d','30d','QTD'],
    yLabels: ['20','30','40','50','60'],
    yMin: 18, yMax: 62,
    nowIndex: 23, spikeIndex: -1,
    baseline: [32,32,33,33,34,34,35,35,36,36,37,37,38,38,38,39,39,39,40,40,40,40,40,40],
    actual:   [33,34,35,37,38,39,40,41,42,43,44,45,45,46,46,47,47,47,47,47,47,47,47,47],
    spike: null,
    deltaPct: '+9.3%', overspend: null, foretell: 'Friday will exit near <b>50 open leads</b> if pace holds',
  },
  cpl: {
    title: 'Blended CPL trajectory',
    sub: 'Last 14 days · cost per qualified lead across paid sources',
    rangeOptions: ['14d','30d','QTD'],
    yLabels: ['$120','$135','$150','$165','$180'],
    yMin: 115, yMax: 185,
    nowIndex: 23, spikeIndex: -1,
    baseline: [152,151,150,150,149,148,148,147,146,145,145,144,144,143,143,142,142,141,141,140,140,139,139,138],
    actual:   [148,147,146,145,144,143,143,142,141,141,140,140,139,139,139,138,138,138,138,138,138,138,138,138],
    spike: null,
    deltaPct: '−6.0%', overspend: null, foretell: 'Holding <b>$138 CPL</b> · room to scale Search by $400/day',
  },
  calls: {
    title: 'Inbound calls trajectory',
    sub: 'Last 24 hours · all 3 facilities · routed + answered',
    rangeOptions: ['24h','7d','30d'],
    yLabels: ['0','60','120','180','240'],
    yMin: 0, yMax: 240,
    nowIndex: 23, spikeIndex: -1,
    baseline: [0,0,0,2,4,8,18,38,62,86,108,128,144,160,172,184,194,200,204,208,210,210,210,210],
    actual:   [0,0,0,3,5,10,22,42,68,92,116,138,156,172,184,194,202,206,209,210,211,212,212,212],
    spike: null,
    deltaPct: '+3.8%', overspend: null, foretell: 'Pacing <b>+8 calls vs avg</b> · all hours covered',
  },
  multi: {
    title: 'Anomaly index · all sources',
    sub: 'Last 24 hours · weighted variance across 9 connectors',
    rangeOptions: ['24h','7d','30d'],
    yLabels: ['0','25','50','75','100'],
    yMin: 0, yMax: 100,
    nowIndex: 23, spikeIndex: 22,
    baseline: [12,12,11,11,12,13,14,15,16,17,18,18,19,19,20,21,22,22,21,20,20,21,21,21],
    actual:   [14,15,18,22,28,34,40,46,52,58,62,66,70,68,65,68,72,78,82,86,88,92,96,94],
    spike: { tag: '⚠ Index · 96', msg: 'Three concurrent anomalies — <b>Meta CPM</b>, <b>Call routing</b>, <b>B.E.N. eligibility</b>. Compound risk elevated.' },
    deltaPct: '+312%', overspend: '3 active',
  },
};

/* ===== Insight stacks per state ===== */
const INSIGHTS = {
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
      actions: [{ label: 'Investigate', icon: 'search', primary: true }],
    },
    {
      tone: 'alert', icon: 'phone-off', tag: '#2 · Voice', time: 'Detected 42m ago',
      text: '<b>Call routing failing</b> for Brookhaven — 31 calls dropped to busy in 3h. Twilio failover not engaged.',
      actions: [{ label: 'Open routing', icon: 'phone-call', primary: true }],
    },
    {
      tone: 'alert', icon: 'shield-alert', tag: '#3 · Verify', time: 'Detected 8m ago',
      text: '<b>B.E.N. eligibility queue</b> stalled at 23 unverified — payor API returning 5xx since 14:31. Admits at risk.',
      actions: [{ label: 'See queue', icon: 'list', primary: true }],
    },
  ],
};

/* ===== Module identity registry =====
 * Identity is persistent — it never changes regardless of status.
 * `kind: 'data'` modules show telemetry (metric + sparkline);
 * `kind: 'tool'` modules launch into a workspace (subtitle + verb CTA). */
const MOD_BASES = {
  // ── DATA & ANALYTICS ──
  meta:  { id: 'meta',  kind: 'data', name: 'Meta Ads',         cat: 'PAID · Facebook + Instagram', icon: 'aperture',     idColor: 'var(--mod-meta)',  desc: 'Spend, CPM, ROAS across all Meta accounts.' },
  gads:  { id: 'gads',  kind: 'data', name: 'Google Ads',       cat: 'PAID · Search + PMax',        icon: 'search',        idColor: 'var(--mod-gads)',  desc: 'Search, PMax, and brand campaigns at a glance.' },
  ga4:   { id: 'ga4',   kind: 'data', name: 'Google Analytics', cat: 'WEB · Sessions + Goals',      icon: 'bar-chart-3',   idColor: 'var(--mod-ga4)',   desc: 'Sessions, conversions, and traffic source breakdown.' },
  crm:   { id: 'crm',   kind: 'data', name: 'Charm CRM',        cat: 'PIPELINE · Leads + Admits',   icon: 'users',         idColor: 'var(--mod-crm)',   desc: 'Lead-to-admit pipeline with stage and rep velocity.' },
  ctm:   { id: 'ctm',   kind: 'data', name: 'Call Tracking',    cat: 'VOICE · Inbound + Routing',   icon: 'phone-call',    idColor: 'var(--mod-ctm)',   desc: 'Every inbound call: source, routing, and outcome.' },
  ben:   { id: 'ben',   kind: 'data', name: 'B.E.N.',           cat: 'VERIFY · Eligibility',        icon: 'shield-check',  idColor: 'var(--mod-ben)',   desc: 'Real-time benefits & eligibility verification.' },
  synth: { id: 'synth', kind: 'data', name: 'SynthReport',      cat: 'CONTENT · Generated',         icon: 'file-text',     idColor: 'var(--mod-synth)', desc: 'Auto-generated client briefs and weekly reports.' },
  sync:  { id: 'sync',  kind: 'data', name: 'Sync Monitor',     cat: 'INFRA · Connectors',          icon: 'activity',      idColor: 'var(--mod-sync)',  desc: 'Live health of every connector and pipeline.' },
  db:    { id: 'db',    kind: 'data', name: 'Database',         cat: 'INFRA · Storage + Queries',   icon: 'database',      idColor: 'var(--mod-db)',    desc: 'Warehouse health, query volume, and storage usage.' },

  // ── CONTENT & MARKETING ──
  blog:  { id: 'blog',  kind: 'tool', name: 'Blog Writer',      cat: 'CONTENT · Generation',        icon: 'pen-tool',      idColor: 'var(--mod-blog)',  desc: 'AI-assisted long-form blog and article writer.' },
  gadsSitelinks: { id: 'gadsSitelinks', kind: 'tool', name: 'Sitelinks Generator', cat: 'CONTENT · Google Ads', icon: 'link', idColor: 'var(--mod-gads)', desc: 'Generate compliant sitelinks and ad extensions in seconds.' },
  prosp: { id: 'prosp', kind: 'tool', name: 'Prospector',       cat: 'OUTREACH · Research',         icon: 'search',        idColor: 'var(--mod-prosp)', desc: 'Find decision-makers and enrich contact records.' },
  media: { id: 'media', kind: 'tool', name: 'Media Generator',  cat: 'CREATIVE · Image + Video',    icon: 'image-plus',    idColor: 'var(--mod-media)', desc: 'Brand-safe creative generation for ads and social.' },

  // ── WORKFLOW / PRODUCTIVITY ──
  tasks: { id: 'tasks', kind: 'tool', name: 'Tasks',            cat: 'WORK · Assignments',           icon: 'check-square',  idColor: 'var(--mod-tasks)', desc: 'Today’s assigned work, deadlines, and follow-ups.' },
  msg:   { id: 'msg',   kind: 'tool', name: 'Messages',         cat: 'COMMS · Internal',             icon: 'message-square',idColor: 'var(--mod-msg)',   desc: 'Team chat, threads, and ±Clarion mentions.' },
  sites: { id: 'sites', kind: 'tool', name: 'Sites',            cat: 'WEB · Build + Publish',        icon: 'globe',         idColor: 'var(--mod-sites)', desc: 'Build and publish landing pages and microsites.' },
  dial:  { id: 'dial',  kind: 'tool', name: 'Power Dialer',     cat: 'OUTREACH · Voice',             icon: 'phone-outgoing',idColor: 'var(--mod-dial)',  desc: 'Queue-driven outbound calling with scripts.' },
  coach: { id: 'coach', kind: 'tool', name: 'Live Call Coach',  cat: 'VOICE · Real-time AI',         icon: 'headphones',    idColor: 'var(--mod-coach)', desc: 'AI prompts and objection handling during live calls.' },
  sms:   { id: 'sms',   kind: 'tool', name: 'SMS Inbox',        cat: 'COMMS · Text',                 icon: 'message-circle',idColor: 'var(--mod-sms)',   desc: 'Two-way SMS with leads and patients.' },
  fb:    { id: 'fb',    kind: 'tool', name: 'Messenger Inbox',  cat: 'COMMS · Meta',                 icon: 'send',          idColor: 'var(--mod-fb)',    desc: 'Facebook and Instagram DMs in one queue.' },
  rep:   { id: 'rep',   kind: 'tool', name: 'Rep Monitor',      cat: 'OPS · Performance',            icon: 'gauge',         idColor: 'var(--mod-rep)',   desc: 'Live performance dashboards for every rep.' },
  act:   { id: 'act',   kind: 'tool', name: 'Activity',         cat: 'OPS · Audit',                  icon: 'list',          idColor: 'var(--mod-act)',   desc: 'Audit trail of every action across the org.' },
  gbp:   { id: 'gbp',   kind: 'data', name: 'Business Profile', cat: 'LOCAL · GBP · Reviews',       icon: 'map-pin',       idColor: 'var(--mod-gbp)',   desc: 'Google Business Profile views, reviews, local rank.' },
};

/* ===== Modules per state ===== */
/* Command Center shows ONLY 6 priority modules: Meta, GAds, CRM, CTM, B.E.N., Sync
   The full launcher (Modules page) shows all 22 across 3 categories. */
function makeModules(state) {
  const M = MOD_BASES;

  if (state === 'single') {
    return [
      /* Meta is FEATURED above — module card is status-only */
      { ...M.meta, state: 'alert', featured: true, linkedToBrief: true,
        briefRef: "today's briefing",
        metric: '28.40', metricPrefix: '$', unit: 'CPM',
        delta: '+40.1%', deltaDir: 'bad-up', deltaIcon: 'arrow-up-right',
        windowLabel: 'last 24h', foot: 'Investigation in progress',
        action: 'Open in trajectory' },
      { ...M.gads, state: 'healthy',
        metric: '142', metricPrefix: '$', unit: 'CPL',
        delta: '−3.2%', deltaDir: 'good-down', deltaIcon: 'arrow-down-right',
        windowLabel: 'vs trailing 7d', foot: '8 campaigns', action: 'Open',
        spark: SPARKS.gadsCalm },
      { ...M.crm, state: 'healthy',
        metric: '47', metricPrefix: '', unit: 'open leads',
        delta: '+12 new', deltaDir: 'good-up', deltaIcon: 'arrow-up-right',
        windowLabel: 'today', foot: '7 admits this wk', action: 'Open' },
      { ...M.ctm, state: 'warning',
        metric: '184', metricPrefix: '', unit: 'calls today',
        delta: '14 missed', deltaDir: 'bad-up', deltaIcon: 'phone-off',
        windowLabel: 'after 6pm', foot: '9.1% voicemail rate', action: 'Inspect' },
      { ...M.ben, state: 'healthy',
        metric: '41', metricPrefix: '', unit: 'VOBs · 24h',
        delta: '+9 vs avg', deltaDir: 'good-up', deltaIcon: 'arrow-up-right',
        windowLabel: 'today', foot: '92% in-network', action: 'Open' },
      { ...M.sync, state: 'healthy',
        metric: '99.8', metricPrefix: '', unit: '% uptime',
        delta: 'all green', deltaDir: 'flat', deltaIcon: 'check',
        windowLabel: '7 days', foot: '9/9 sources live', action: 'Status',
        spark: SPARKS.syncCalm },
    ];
  }

  if (state === 'calm') {
    return [
      { ...M.meta, state: 'healthy',
        metric: '19.10', metricPrefix: '$', unit: 'CPM',
        delta: '−2.1%', deltaDir: 'good-down', deltaIcon: 'arrow-down-right',
        windowLabel: 'vs trailing 7d', foot: '14 campaigns · steady', action: 'Open',
        spark: SPARKS.metaCalm },
      { ...M.gads, state: 'healthy',
        metric: '138', metricPrefix: '$', unit: 'CPL',
        delta: '−6.0%', deltaDir: 'good-down', deltaIcon: 'arrow-down-right',
        windowLabel: 'vs trailing 7d', foot: '8 campaigns', action: 'Open',
        spark: SPARKS.gadsCalm },
      /* Pipeline is FEATURED in calm state hero — Charm CRM is the linked module. */
      { ...M.crm, state: 'healthy', featured: true, linkedToBrief: true,
        briefRef: "today's briefing",
        metric: '47', metricPrefix: '', unit: 'open leads',
        delta: '+18.4%', deltaDir: 'good-up', deltaIcon: 'arrow-up-right',
        windowLabel: 'this week', foot: '14 admits this wk', action: 'Open trajectory' },
      { ...M.ctm, state: 'healthy',
        metric: '212', metricPrefix: '', unit: 'calls today',
        delta: '+8 vs avg', deltaDir: 'good-up', deltaIcon: 'arrow-up-right',
        windowLabel: 'all hours covered', foot: '0 missed today', action: 'Open' },
      { ...M.ben, state: 'healthy',
        metric: '46', metricPrefix: '', unit: 'VOBs · 24h',
        delta: '+12 vs avg', deltaDir: 'good-up', deltaIcon: 'arrow-up-right',
        windowLabel: 'today', foot: '94% in-network', action: 'Open' },
      { ...M.sync, state: 'healthy',
        metric: '99.9', metricPrefix: '', unit: '% uptime',
        delta: 'all green', deltaDir: 'flat', deltaIcon: 'check',
        windowLabel: '7 days', foot: '9/9 sources live', action: 'Status',
        spark: SPARKS.syncCalm },
    ];
  }

  /* multi-alert */
  return [
    { ...M.meta, state: 'alert', featured: true, linkedToBrief: true,
      briefRef: 'anomaly #1',
      metric: '28.40', metricPrefix: '$', unit: 'CPM',
      delta: '+40.1%', deltaDir: 'bad-up', deltaIcon: 'arrow-up-right',
      windowLabel: 'last 24h', foot: '',
      action: 'Open' },
    { ...M.ctm, state: 'alert', featured: true, linkedToBrief: true,
      briefRef: 'anomaly #2',
      metric: '31', metricPrefix: '', unit: 'calls dropped',
      delta: '3h window', deltaDir: 'bad-up', deltaIcon: 'phone-off',
      windowLabel: 'Brookhaven · 3h', foot: '',
      action: 'Open' },
    { ...M.ben, state: 'alert', featured: true, linkedToBrief: true,
      briefRef: 'anomaly #3',
      metric: '23', metricPrefix: '', unit: 'unverified',
      delta: 'queue stalled', deltaDir: 'bad-up', deltaIcon: 'shield-alert',
      windowLabel: 'since 14:31', foot: '',
      action: 'Open' },
    { ...M.gads, state: 'healthy',
      metric: '142', metricPrefix: '$', unit: 'CPL',
      delta: '−3.2%', deltaDir: 'good-down', deltaIcon: 'arrow-down-right',
      windowLabel: 'vs trailing 7d', foot: '8 campaigns', action: 'Open',
      spark: SPARKS.gadsCalm },
    { ...M.crm, state: 'healthy',
      metric: '47', metricPrefix: '', unit: 'open leads',
      delta: '+12 new', deltaDir: 'good-up', deltaIcon: 'arrow-up-right',
      windowLabel: 'today', foot: '7 admits this wk', action: 'Open' },
    { ...M.sync, state: 'warning',
      metric: '99.4', metricPrefix: '', unit: '% uptime',
      delta: '1 degraded', deltaDir: 'bad-down', deltaIcon: 'arrow-down-right',
      windowLabel: 'BEN payor API', foot: '8/9 sources live', action: 'Status',
      spark: [99.95,99.95,99.94,99.94,99.93,99.92,99.90,99.85,99.78,99.72,99.65,99.58,99.52,99.48,99.45,99.42,99.40,99.38,99.36,99.38,99.40,99.42,99.44,99.45] },
  ];
}

/* ===== Hero copy per state ===== */
const HERO_COPY = {
  single: {
    eyebrow: "Today's brief · Monday",
    line1: 'Good afternoon, Kevin.',
    line2: 'One thing needs you',
    pulse: true,
    pills: [
      { icon: 'trending-up', label: 'Why is Meta CPM up?' },
      { icon: 'phone-call',  label: "Show today's calls" },
      { icon: 'users',       label: 'Pipeline by stage' },
      { icon: 'file-text',   label: 'Build weekly report' },
    ],
    trajectoryKey: 'meta',
    briefKey: 'single', briefSub: '3 detected · last 7 days',
  },
  calm: {
    eyebrow: "Today's brief · Monday",
    line1: 'Good afternoon, Kevin.',
    line2: "Everything's holding.",
    pulse: false,
    pills: [
      { icon: 'send',       label: 'Brief the team' },
      { icon: 'file-text',  label: 'Generate Friday report' },
      { icon: 'trending-up',label: 'Show pipeline trend' },
      { icon: 'target',     label: 'Where can we scale?' },
    ],
    trajectoryKey: 'pipeline',
    briefKey: 'calm', briefSub: 'Forward-looking · this week',
  },
  multi: {
    eyebrow: "Today's brief · Monday",
    line1: 'Good afternoon, Kevin.',
    line2: 'Three things need you',
    pulse: true,
    pills: [
      { icon: 'list',        label: 'Triage all 3' },
      { icon: 'bell',        label: 'Page on-call' },
      { icon: 'phone-call',  label: 'Open routing' },
      { icon: 'pause',       label: 'Pause Meta spend' },
    ],
    trajectoryKey: 'multi',
    briefKey: 'multi', briefSub: '3 active · ranked by impact',
  },
};

/* ===== Multi-metric strip — chart switcher state =====
 * Each entry can become the main TrajectoryChart. Sparklines are normalized
 * thumbnails for the strip. The "main" one is whichever the user clicked
 * most recently (defaults to copy.trajectoryKey for the current weather). */
const METRIC_STRIP = {
  calm: [
    { key: 'pipeline', label: 'ADMITS',  value: '18',     unit: 'this wk', deltaPct: '+18.4%', trend: 'up',
      spark: [10,11,11,12,12,13,13,14,14,15,15,15,16,16,16,17,17,17,17,18,18,18,18] },
    { key: 'leads',    label: 'LEADS',   value: '47',     unit: 'open',    deltaPct: '+9.3%',  trend: 'up',
      spark: SPARKS.crmCalm },
    { key: 'cpl',      label: 'CPL',     value: '$138',   unit: 'blended', deltaPct: '−6.0%',  trend: 'down-good',
      spark: SPARKS.gadsCalm },
    { key: 'calls',    label: 'CALLS',   value: '212',    unit: 'today',   deltaPct: '+3.8%',  trend: 'up',
      spark: SPARKS.ctmCalm },
    { key: 'cpm',      label: 'META CPM',value: '$19.10', unit: 'today',   deltaPct: '−2.1%',  trend: 'down-good',
      spark: SPARKS.metaCalm },
  ],
  single: [
    { key: 'meta',     label: 'META CPM',value: '$28.40', unit: 'now',     deltaPct: '+40.1%', trend: 'up-bad',
      spark: SPARKS.metaSpike },
    { key: 'pipeline', label: 'ADMITS',  value: '18',     unit: 'this wk', deltaPct: '+18.4%', trend: 'up',
      spark: [10,11,11,12,12,13,13,14,14,15,15,15,16,16,16,17,17,17,17,18,18,18,18] },
    { key: 'cpl',      label: 'CPL',     value: '$142',   unit: 'blended', deltaPct: '−3.2%',  trend: 'down-good',
      spark: SPARKS.gadsCalm },
    { key: 'calls',    label: 'CALLS',   value: '184',    unit: 'today',   deltaPct: '14 missed', trend: 'flat-bad',
      spark: SPARKS.ctmWarn },
    { key: 'leads',    label: 'LEADS',   value: '47',     unit: 'open',    deltaPct: '+12 new', trend: 'up',
      spark: SPARKS.crmCalm },
  ],
  multi: [
    { key: 'multi',    label: 'ANOMALY', value: '96',     unit: 'index',   deltaPct: '+312%',  trend: 'up-bad',
      spark: [14,18,22,28,34,40,46,52,58,62,66,70,68,65,68,72,78,82,86,88,92,96,94] },
    { key: 'meta',     label: 'META CPM',value: '$28.40', unit: 'now',     deltaPct: '+40.1%', trend: 'up-bad',
      spark: SPARKS.metaSpike },
    { key: 'calls',    label: 'CALLS',   value: '31',     unit: 'dropped', deltaPct: '3h',     trend: 'flat-bad',
      spark: SPARKS.ctmAlert },
    { key: 'ben',      label: 'VOBs',    value: '23',     unit: 'unverified', deltaPct: 'stalled', trend: 'flat-bad',
      spark: SPARKS.benAlert },
    { key: 'pipeline', label: 'ADMITS',  value: '18',     unit: 'this wk', deltaPct: '+18.4%', trend: 'up',
      spark: [10,11,11,12,12,13,13,14,14,15,15,15,16,16,16,17,17,17,17,18,18,18,18] },
  ],
};

/* ===== Clarion Surface — featured insight + chips =====
 * Clarion-as-colleague: most recent meaningful question Kevin (or another
 * lead) asked, paraphrased with its answer. Voice is observational +
 * specific + business-impact-aware. Chips are obvious follow-ups. */
const CLARION_SURFACE = {
  calm: {
    statusLabel: 'Working · 9 sources observed',
    statusTone: 'ok',
    askedAt: '9:14 AM',
    askedBy: 'Kevin',
    question: 'Why is Brookhaven outperforming?',
    answer: "Brookhaven's Google Search CPL dropped <b>18%</b> after sitelinks deployed last Tuesday. <b>\"Inpatient detox near me\"</b> is now their #2 lead source — outranking branded queries for the first time. The pattern suggests the sitelinks experiment should extend to <b>Cypress House</b>; same audience profile, projected <b>+6 admits/month</b>.",
    chips: [
      { label: 'Show me the Cypress House scenario', icon: 'sparkles' },
      { label: 'Compare to last quarter',            icon: 'trending-up' },
      { label: 'Draft the experiment plan',          icon: 'file-text' },
    ],
  },
  single: {
    statusLabel: 'Investigating · Meta CPM',
    statusTone: 'crit',
    askedAt: '2:36 PM',
    askedBy: 'Kevin',
    question: 'What changed on Meta in the last hour?',
    answer: 'Brand-Video creative crossed the fatigue threshold around <b>2:18 PM</b> — frequency hit <b>4.3</b> on the top-spending ad set and CTR dropped from 1.8% to 0.9% in 90 minutes. CPM followed: <b>$19 → $28.40</b>. The fatigue pattern matches the Feb 14 incident; we recovered then by rotating to the carousel set within 2h.',
    chips: [
      { label: 'Pause Brand-Video and rotate carousels', icon: 'pause' },
      { label: 'Show the Feb 14 recovery',                icon: 'history' },
      { label: 'Calculate budget impact if held',         icon: 'calculator' },
    ],
  },
  multi: {
    statusLabel: 'Triaging · 3 active',
    statusTone: 'crit',
    askedAt: '2:48 PM',
    askedBy: 'Kevin',
    question: 'Are these three connected?',
    answer: 'No common cause. <b>Meta CPM</b> is creative fatigue — auction-side, started 2:18 PM. <b>Call routing</b> is a Twilio carrier issue isolated to the Brookhaven number, started 2:11 PM. <b>B.E.N.</b> is the payor API returning 5xx on Anthem only since 2:31 PM. Order of impact: routing > Meta > B.E.N. — routing is actively losing leads right now.',
    chips: [
      { label: 'Engage Twilio failover first',  icon: 'phone-call' },
      { label: 'Pause Meta Brand-Video',         icon: 'pause' },
      { label: 'Show the B.E.N. retry plan',     icon: 'shield-check' },
    ],
  },
};

/* ===== Today's Movement — chronological factual feed ===== */
const MOVEMENT_FEED = {
  calm: [
    { time: '9:14 AM',  cat: 'PIPELINE', text: 'Brookhaven crossed monthly admit goal — <b>16 of 15</b>',           tag: 'Brookhaven' },
    { time: '9:42 AM',  cat: 'SPEND',    text: 'Google Search CPL settled to <b>$138</b> after morning auction',      tag: 'Google Ads' },
    { time: '10:02 AM', cat: 'SYNC',     text: 'Cypress House overnight sync completed in <b>47s</b>',                tag: 'Cypress House' },
    { time: '10:48 AM', cat: 'VOICE',    text: 'Twilio failover drill on staging — clean pass',                       tag: 'Brookhaven' },
    { time: '11:32 AM', cat: 'SPEND',    text: 'Meta CPM normalized to <b>$19.10</b> after morning spike',            tag: 'Meta Ads' },
    { time: '12:01 PM', cat: 'PIPELINE', text: '<b>+5 qualified leads</b> added to queue · all 3 facilities',         tag: '' },
    { time: '1:14 PM',  cat: 'VERIFY',   text: 'B.E.N. processed <b>46 VOBs</b> · 94% in-network',                    tag: 'B.E.N.' },
    { time: '2:01 PM',  cat: 'VOICE',    text: 'Call routing failover tested clean · all 3 facilities',               tag: '' },
    { time: '2:36 PM',  cat: 'RHYTHM',   text: 'Clarion surfaced Brookhaven outperformance pattern',                  tag: 'Clarion' },
    { time: '3:12 PM',  cat: 'SYNC',     text: 'All <b>9 sources</b> reporting · last sync 14s ago',                  tag: '' },
    { time: '3:45 PM',  cat: 'RHYTHM',   text: 'Friday brief draft saved · <b>38m time saved</b> vs manual',          tag: '' },
    { time: '4:28 PM',  cat: 'SPEND',    text: 'Combined CPL holding at <b>$138</b> · 6% under target',               tag: '' },
  ],
  single: [
    { time: '9:14 AM',  cat: 'PIPELINE', text: 'Brookhaven crossed monthly admit goal — <b>16 of 15</b>',             tag: 'Brookhaven' },
    { time: '10:02 AM', cat: 'SYNC',     text: 'Cypress House overnight sync completed in <b>47s</b>',                tag: 'Cypress House' },
    { time: '11:14 AM', cat: 'VOICE',    text: 'Inbound call volume tracking <b>+8%</b> vs trailing 7d',              tag: '' },
    { time: '1:32 PM',  cat: 'VERIFY',   text: 'B.E.N. processed <b>34 VOBs</b> · 91% in-network',                    tag: 'B.E.N.' },
    { time: '2:18 PM',  cat: 'SPEND',    text: 'Meta Brand-Video frequency crossed <b>4.0</b> threshold',             tag: 'Meta Ads' },
    { time: '2:36 PM',  cat: 'SPEND',    text: '<b>⚠ Meta CPM jumped to $28.40</b> · creative fatigue',                tag: 'Meta Ads' },
    { time: '2:38 PM',  cat: 'RHYTHM',   text: 'Clarion opened investigation thread',                                 tag: 'Clarion' },
    { time: '2:51 PM',  cat: 'VOICE',    text: '<b>14 calls</b> rolled to voicemail after-hours yesterday',           tag: '' },
    { time: '3:12 PM',  cat: 'PIPELINE', text: '<b>+3 leads</b> added to Brookhaven queue',                           tag: 'Brookhaven' },
    { time: '3:45 PM',  cat: 'RHYTHM',   text: 'Friday brief draft saved · <b>38m time saved</b>',                    tag: '' },
  ],
  multi: [
    { time: '11:14 AM', cat: 'VOICE',    text: 'Inbound call volume normal · all routes clean',                       tag: '' },
    { time: '12:01 PM', cat: 'PIPELINE', text: '<b>+5 leads</b> added to queue · all 3 facilities',                   tag: '' },
    { time: '2:11 PM',  cat: 'VOICE',    text: '<b>⚠ Brookhaven number</b> Twilio carrier returning busy',             tag: 'Brookhaven' },
    { time: '2:18 PM',  cat: 'SPEND',    text: 'Meta Brand-Video frequency crossed <b>4.0</b> threshold',             tag: 'Meta Ads' },
    { time: '2:31 PM',  cat: 'VERIFY',   text: '<b>⚠ B.E.N. payor API</b> returning 5xx on Anthem',                    tag: 'B.E.N.' },
    { time: '2:36 PM',  cat: 'SPEND',    text: '<b>⚠ Meta CPM jumped to $28.40</b> · creative fatigue',                tag: 'Meta Ads' },
    { time: '2:42 PM',  cat: 'RHYTHM',   text: 'Clarion opened triage queue · 3 anomalies linked',                    tag: 'Clarion' },
    { time: '2:48 PM',  cat: 'RHYTHM',   text: 'Clarion confirmed: no common cause across the three',                tag: 'Clarion' },
    { time: '2:51 PM',  cat: 'SYNC',     text: 'Sync Monitor flagged <b>1 of 9</b> degraded · BEN payor',             tag: '' },
  ],
};

/* ===== Clarion's Recommended Actions — verdicts, ranked by impact ===== */
const RECOMMENDED = {
  calm: [
    { rank: 1, title: 'Extend sitelinks experiment to Cypress House',
      reason: "Brookhaven's CPL dropped <b>18%</b> after sitelinks deployed. Same audience profile, projected <b>+6 admits/month</b> if pattern holds.",
      impact: '~$24K monthly upside', impactIcon: 'trending-up',
      primary: { label: 'Draft proposal', icon: 'file-text' } },
    { rank: 2, title: 'Reallocate $400/day from Meta to Google Search',
      reason: "Combined CPL is <b>$138</b> — 6% under target. Room to scale Search without breaching the cap.",
      impact: '~+9 leads / week', impactIcon: 'users',
      primary: { label: 'See scale plan', icon: 'arrow-right' } },
    { rank: 3, title: 'Schedule Twilio failover drill before Friday',
      reason: 'Last failover test was <b>47 days ago</b>. Best practice is 30. No incident risk currently elevated.',
      impact: 'Risk reduction', impactIcon: 'shield-check',
      primary: { label: 'Schedule drill', icon: 'calendar' } },
    { rank: 4, title: 'Generate the Friday brief now',
      reason: 'Draft is queued and last week saved <b>38 min</b>. Pipeline trend is the headline.',
      impact: '~38 min saved', impactIcon: 'clock',
      primary: { label: 'Generate draft', icon: 'sparkles' } },
  ],
  single: [
    { rank: 1, title: 'Pause Meta Brand-Video and rotate to carousels',
      reason: 'Frequency at <b>4.3</b>, CTR halved in 90 min. Feb 14 pattern recovered in 2h after rotation.',
      impact: 'Stop ~$1,840 overspend', impactIcon: 'pause',
      primary: { label: 'Pause + rotate', icon: 'pause' } },
    { rank: 2, title: 'Engage Twilio failover for after-hours coverage',
      reason: '<b>14 calls/day</b> rolling to voicemail after 6pm. <b>9.1%</b> lost-lead rate — 6 days running.',
      impact: '~+8 leads / week', impactIcon: 'phone-call',
      primary: { label: 'Open routing', icon: 'arrow-right' } },
    { rank: 3, title: 'Reallocate $600/day from Meta to Google Search',
      reason: 'Search CPL steady at <b>$142</b> with headroom on three campaigns. Yields <b>~4 admits</b>.',
      impact: '~$16K monthly upside', impactIcon: 'trending-up',
      primary: { label: 'See plan', icon: 'arrow-right' } },
  ],
  multi: [
    { rank: 1, title: 'Engage Twilio failover for Brookhaven number',
      reason: 'Carrier-side busy signals since 2:11 PM. Currently losing inbound — every minute is a lost lead.',
      impact: 'Stop active lead bleed', impactIcon: 'phone-call',
      primary: { label: 'Engage failover', icon: 'phone-call' } },
    { rank: 2, title: 'Pause Meta Brand-Video and rotate carousels',
      reason: 'Creative fatigue confirmed. Projected <b>$1,840</b> overspend if held to midnight.',
      impact: 'Stop ~$1,840 overspend', impactIcon: 'pause',
      primary: { label: 'Pause + rotate', icon: 'pause' } },
    { rank: 3, title: 'Switch B.E.N. to Anthem manual queue until API stabilizes',
      reason: '<b>23 VOBs</b> stalled, payor API 5xx since 2:31 PM. Manual queue clears in <b>~12 min</b>.',
      impact: 'Unblock 23 admits', impactIcon: 'shield-check',
      primary: { label: 'Switch queue', icon: 'arrow-right' } },
  ],
};

window.MC_DATA = {
  user: MC_USER,
  context: MC_CONTEXT,
  trajectories: TRAJECTORIES,
  insights: INSIGHTS,
  heroCopy: HERO_COPY,
  metricStrip: METRIC_STRIP,
  clarionSurface: CLARION_SURFACE,
  movementFeed: MOVEMENT_FEED,
  recommended: RECOMMENDED,
  makeModules,
  /* For the Modules launcher page — module bases are referenced by id. */
  MOD_BASES,
  /* Action verbs in tool-card footers, by module id. */
  TOOL_VERBS: {
    blog:          { label: 'Write',    icon: 'pen-tool' },
    gadsSitelinks: { label: 'Generate', icon: 'sparkles' },
    prosp:         { label: 'Search',   icon: 'search' },
    media:         { label: 'Create',   icon: 'image-plus' },
    sites:         { label: 'Build',    icon: 'hammer' },
    dial:          { label: 'Launch',   icon: 'play' },
    coach:         { label: 'Listen',   icon: 'headphones' },
    tasks:         { label: 'Open',     icon: 'arrow-right' },
    msg:           { label: 'Open',     icon: 'arrow-right' },
    sms:           { label: 'Open',     icon: 'arrow-right' },
    fb:            { label: 'Open',     icon: 'arrow-right' },
    rep:           { label: 'Monitor',  icon: 'gauge' },
    act:           { label: 'View',     icon: 'list' },
  },
  SPARKS,
  LAUNCHER_CATEGORIES: [
    {
      id: 'data',
      eyebrow: 'Data & Analytics',
      title: 'Telemetry & sources',
      sub: 'Live data flowing in from every connected platform.',
      countLabel: '9 sources',
      statusTone: 'ok',
      statusLabel: 'All healthy',
      modules: [
        /* Sparkline kept only on Meta, GAds, and Sync — shape tells the story.
         * The rest get a slightly more spacious layout in lieu of decoration. */
        { id: 'ga4',   state: 'healthy', metric: '4,218', metricPrefix: '',  unit: 'sessions today', delta: '+8.4%',     deltaDir: 'good-up',   deltaIcon: 'arrow-up-right',   foot: '3 sites · live',       action: 'Open' },
        { id: 'crm',   state: 'healthy', metric: '47',    metricPrefix: '',  unit: 'open leads',     delta: '+12 new',   deltaDir: 'good-up',   deltaIcon: 'arrow-up-right',   foot: '7 admits this wk',     action: 'Open' },
        { id: 'db',    state: 'healthy', metric: '184',   metricPrefix: '',  unit: 'ms p95 query',   delta: '−8%',       deltaDir: 'good-down', deltaIcon: 'arrow-down-right', foot: '2.4tb · healthy',      action: 'Open' },
        { id: 'meta',  state: 'healthy', metric: '19.10', metricPrefix: '$', unit: 'CPM',            delta: '−2.1%',     deltaDir: 'good-down', deltaIcon: 'arrow-down-right', foot: '14 campaigns · steady',action: 'Open',   spark: 'metaCalm' },
        { id: 'gads',  state: 'healthy', metric: '138',   metricPrefix: '$', unit: 'CPL',            delta: '−6.0%',     deltaDir: 'good-down', deltaIcon: 'arrow-down-right', foot: '8 campaigns',          action: 'Open',   spark: 'gadsCalm' },
        { id: 'ctm',   state: 'healthy', metric: '212',   metricPrefix: '',  unit: 'calls today',    delta: '+8 vs avg', deltaDir: 'good-up',   deltaIcon: 'arrow-up-right',   foot: '0 missed today',       action: 'Open' },
        { id: 'synth', state: 'healthy', variant: 'secondary', title: 'Idle — next run scheduled', secondaryStats: [{label:'Last run',value:'2 min ago'},{label:'Processed',value:'47 today'},{label:'In queue',value:'6'},{label:'Next',value:'Fri 5:00pm'}], action: 'Open' },
        { id: 'sync',  state: 'healthy', metric: '99.9',  metricPrefix: '',  unit: '% uptime',       delta: 'all green', deltaDir: 'flat',      deltaIcon: 'check',            foot: '9/9 sources live',     action: 'Status', spark: 'syncCalm' },
        { id: 'ben',   state: 'healthy', metric: '46',    metricPrefix: '',  unit: 'VOBs · 24h',     delta: '+12 vs avg',deltaDir: 'good-up',   deltaIcon: 'arrow-up-right',   foot: '94% in-network',       action: 'Open' },
      ],
    },
    {
      id: 'content',
      eyebrow: 'Content & Marketing',
      title: 'Creation studios',
      sub: 'AI-assisted tools for everything you publish.',
      countLabel: '4 tools',
      statusTone: 'ok',
      statusLabel: 'All ready',
      modules: [
        { id: 'blog',          state: 'healthy', meta: [{ label: 'Drafts', value: '3' },         { label: 'Published this wk', value: '2' }] },
        { id: 'gadsSitelinks', state: 'healthy', meta: [{ label: 'Generated', value: '12' },     { label: 'Pending review',    value: '4' }] },
        { id: 'prosp',         state: 'healthy', meta: [{ label: 'Saved searches', value: '7' },{ label: 'Contacts',         value: '1,284' }] },
        { id: 'media',         state: 'healthy', meta: [{ label: 'Renders today', value: '18' },{ label: 'Brand-locked',     value: 'on' }] },
      ],
    },
    {
      id: 'workflow',
      eyebrow: 'Workflow / Productivity',
      title: 'Operational tools',
      sub: 'The day-to-day surfaces your team lives in.',
      countLabel: '9 tools',
      statusTone: 'warn',
      statusLabel: '2 attention',
      modules: [
        { id: 'tasks', state: 'warning', meta: [{ label: 'Due today', value: '14' },     { label: 'Overdue',     value: '3' }] },
        { id: 'msg',   state: 'healthy', meta: [{ label: 'Unread',    value: '7' },      { label: '@mentions',   value: '2' }] },
        { id: 'sms',   state: 'warning', meta: [{ label: 'Unanswered',value: '6' },      { label: 'In queue',    value: '23' }] },
        { id: 'fb',    state: 'healthy', meta: [{ label: 'Unread',    value: '3' },      { label: 'In queue',    value: '11' }] },
        { id: 'sites', state: 'healthy', meta: [{ label: 'Published', value: '8' },      { label: 'Draft',       value: '2' }] },
        { id: 'dial',  state: 'healthy', meta: [{ label: 'Queue',     value: '142' },    { label: 'Connect rate',value: '34%' }] },
        { id: 'coach', state: 'healthy', meta: [{ label: 'Live now',  value: '2' },      { label: 'Today',       value: '38' }] },
        { id: 'rep',   state: 'healthy', meta: [{ label: 'Reps',      value: '12' },     { label: 'On shift',    value: '8' }] },
        { id: 'act',   state: 'healthy', meta: [{ label: 'Events 24h',value: '4,218' },  { label: 'Flagged',     value: '0' }] },
      ],
    },
  ],
};
