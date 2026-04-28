/* global React */
/* Command Center · Mission Control — data layer
 * Three weather states: single-alert (default), calm, multi-alert.
 * 9 modules total to fill the 3×3 grid and match "9 sources" footer. */

const MC_USER = { name: 'Kevin', initials: 'KR' };
const MC_CONTEXT = {
  weekday: 'Monday',
  timeLabel: 'afternoon',
  clockISO: '2026-04-27T14:53:00',
  clientCount: 3,
  sourceCount: 9,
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
  /* Sync: 99.8% uptime → near-flat with one tiny dip. */
  syncCalm:  [99.95,99.95,99.95,99.94,99.94,99.93,99.93,99.92,99.91,99.90,99.88,99.85,99.82,99.79,99.78,99.80,99.83,99.86,99.89,99.91,99.92,99.93,99.94,99.95],
  /* GBP — Google Business Profile (the 9th module). */
  gbpCalm:   [840,860,890,910,930,940,960,970,980,990,1000,1010,1020,1030,1040,1050,1055,1060,1062,1064,1066,1068,1070,1072],
  /* Generic flat-ish */
  flat:      [50,50,51,50,49,50,51,51,50,50,51,50,50,49,50,51,50,50,51,50,50,49,50,50],
};

/* ===== Trajectory chart (only relevant when alert state is active) ===== */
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
  /* Calm-state trajectory: pipeline trending up — forward-looking story */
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
  /* Multi-alert trajectory — composite anomaly score; three peaks */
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
  /* Single-alert: the existing trio (one alert + one warn + one win) */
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
  /* Calm state: forward-looking — opportunity, rhythm, forecast.
   * No alert tones. Tone = win / win / rhythm. */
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
  /* Multi-alert: three concurrent fires, each with action. */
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

/* ===== Modules per state =====
 * Each state defines all 9 module cards.
 * The `featured` flag means "the hero/trajectory already owns this story" —
 * the module card switches to STATUS-ONLY mode (no sparkline, no detail rows). */
function makeModules(state) {
  const meta = {
    id: 'meta', name: 'Meta Ads', cat: 'PAID · Facebook + Instagram', icon: 'aperture',
  };
  const gads = { id: 'gads', name: 'Google Ads', cat: 'PAID · Search + PMax', icon: 'search' };
  const ga4  = { id: 'ga4',  name: 'Google Analytics', cat: 'WEB · Sessions + Goals', icon: 'bar-chart-3' };
  const crm  = { id: 'crm',  name: 'Charm CRM', cat: 'PIPELINE · Leads + Admits', icon: 'users' };
  const ctm  = { id: 'ctm',  name: 'Call Tracking', cat: 'VOICE · Inbound + Routing', icon: 'phone-call' };
  const ben  = { id: 'ben',  name: 'B.E.N.', cat: 'VERIFY · Eligibility', icon: 'shield-check' };
  const synth= { id: 'synth',name: 'SynthReport', cat: 'CONTENT · Generated', icon: 'file-text' };
  /* New 9th module — Google Business Profile (matches "9 sources") */
  const gbp  = { id: 'gbp',  name: 'Business Profile', cat: 'LOCAL · GBP · Reviews', icon: 'map-pin' };
  const sync = { id: 'sync', name: 'Sync Monitor', cat: 'INFRA · Connectors', icon: 'activity' };

  if (state === 'single') {
    return [
      /* Meta is FEATURED above — module card is status-only (no spark, no detail) */
      { ...meta, state: 'alert', featured: true,
        metric: '28.40', metricPrefix: '$', unit: 'CPM',
        delta: '+40.1%', deltaDir: 'bad-up', deltaIcon: 'arrow-up-right',
        windowLabel: 'see hero', foot: 'Investigation in progress',
        action: 'Open in trajectory' },
      { ...gads, state: 'healthy',
        metric: '142', metricPrefix: '$', unit: 'CPL',
        delta: '−3.2%', deltaDir: 'good-down', deltaIcon: 'arrow-down-right',
        windowLabel: 'vs trailing 7d', foot: '8 campaigns', action: 'Open',
        spark: SPARKS.gadsCalm },
      { ...ga4, state: 'healthy',
        metric: '4,218', metricPrefix: '', unit: 'sessions today',
        delta: '+8.4%', deltaDir: 'good-up', deltaIcon: 'arrow-up-right',
        windowLabel: 'vs same time last wk', foot: '3 sites · live', action: 'Open',
        spark: SPARKS.ga4Calm },
      { ...crm, state: 'healthy',
        metric: '47', metricPrefix: '', unit: 'open leads',
        delta: '+12 new', deltaDir: 'good-up', deltaIcon: 'arrow-up-right',
        windowLabel: 'today', foot: '7 admits this wk', action: 'Open',
        spark: SPARKS.crmUp },
      { ...ctm, state: 'warning',
        metric: '184', metricPrefix: '', unit: 'calls today',
        delta: '14 missed', deltaDir: 'bad-up', deltaIcon: 'phone-off',
        windowLabel: 'after 6pm', foot: '9.1% voicemail rate', action: 'Inspect',
        spark: SPARKS.ctmWarn },
      { ...ben, state: 'healthy',
        metric: '41', metricPrefix: '', unit: 'VOBs · 24h',
        delta: '+9 vs avg', deltaDir: 'good-up', deltaIcon: 'arrow-up-right',
        windowLabel: 'today', foot: '92% in-network', action: 'Open',
        spark: SPARKS.benCalm },
      { ...synth, state: 'healthy',
        metric: '6', metricPrefix: '', unit: 'reports queued',
        delta: 'on schedule', deltaDir: 'flat', deltaIcon: 'check',
        windowLabel: 'this week', foot: 'Next: Mon 8:00am', action: 'Open',
        spark: SPARKS.synthCalm },
      { ...gbp, state: 'healthy',
        metric: '1,072', metricPrefix: '', unit: 'profile views · 7d',
        delta: '+22%', deltaDir: 'good-up', deltaIcon: 'arrow-up-right',
        windowLabel: '3 locations', foot: '4.7★ avg · 2 new reviews', action: 'Open',
        spark: SPARKS.gbpCalm },
      { ...sync, state: 'healthy',
        metric: '99.8', metricPrefix: '', unit: '% uptime',
        delta: 'all green', deltaDir: 'flat', deltaIcon: 'check',
        windowLabel: '7 days', foot: '9/9 sources live', action: 'Status',
        spark: SPARKS.syncCalm },
    ];
  }

  if (state === 'calm') {
    return [
      { ...meta, state: 'healthy',
        metric: '19.10', metricPrefix: '$', unit: 'CPM',
        delta: '−2.1%', deltaDir: 'good-down', deltaIcon: 'arrow-down-right',
        windowLabel: 'vs trailing 7d', foot: '14 campaigns · steady', action: 'Open',
        spark: SPARKS.metaCalm },
      { ...gads, state: 'healthy',
        metric: '138', metricPrefix: '$', unit: 'CPL',
        delta: '−6.0%', deltaDir: 'good-down', deltaIcon: 'arrow-down-right',
        windowLabel: 'vs trailing 7d', foot: '8 campaigns', action: 'Open',
        spark: SPARKS.gadsCalm },
      /* Pipeline is FEATURED in calm state hero */
      { ...crm, state: 'healthy', featured: true,
        metric: '47', metricPrefix: '', unit: 'open leads',
        delta: '+18.4%', deltaDir: 'good-up', deltaIcon: 'arrow-up-right',
        windowLabel: 'see hero', foot: '14 admits this wk', action: 'Open in trajectory' },
      { ...ga4, state: 'healthy',
        metric: '5,094', metricPrefix: '', unit: 'sessions today',
        delta: '+14.2%', deltaDir: 'good-up', deltaIcon: 'arrow-up-right',
        windowLabel: 'vs last wk', foot: '3 sites · live', action: 'Open',
        spark: SPARKS.ga4Up },
      { ...ctm, state: 'healthy',
        metric: '212', metricPrefix: '', unit: 'calls today',
        delta: '+8 vs avg', deltaDir: 'good-up', deltaIcon: 'arrow-up-right',
        windowLabel: 'all hours covered', foot: '0 missed today', action: 'Open',
        spark: SPARKS.ctmCalm },
      { ...ben, state: 'healthy',
        metric: '46', metricPrefix: '', unit: 'VOBs · 24h',
        delta: '+12 vs avg', deltaDir: 'good-up', deltaIcon: 'arrow-up-right',
        windowLabel: 'today', foot: '94% in-network', action: 'Open',
        spark: SPARKS.benCalm },
      { ...synth, state: 'healthy',
        metric: '6', metricPrefix: '', unit: 'reports queued',
        delta: 'on schedule', deltaDir: 'flat', deltaIcon: 'check',
        windowLabel: 'this week', foot: 'Friday brief in 2h', action: 'Generate',
        spark: SPARKS.synthCalm },
      { ...gbp, state: 'healthy',
        metric: '1,072', metricPrefix: '', unit: 'profile views · 7d',
        delta: '+22%', deltaDir: 'good-up', deltaIcon: 'arrow-up-right',
        windowLabel: '3 locations', foot: '4.7★ · 2 new reviews', action: 'Open',
        spark: SPARKS.gbpCalm },
      { ...sync, state: 'healthy',
        metric: '99.9', metricPrefix: '', unit: '% uptime',
        delta: 'all green', deltaDir: 'flat', deltaIcon: 'check',
        windowLabel: '7 days', foot: '9/9 sources live', action: 'Status',
        spark: SPARKS.syncCalm },
    ];
  }

  /* multi-alert */
  return [
    /* Three featured alerts — status only on cards */
    { ...meta, state: 'alert', featured: true,
      metric: '28.40', metricPrefix: '$', unit: 'CPM',
      delta: '+40.1%', deltaDir: 'bad-up', deltaIcon: 'arrow-up-right',
      windowLabel: 'see #1 above', foot: 'Investigation queued',
      action: 'Open' },
    { ...ctm, state: 'alert', featured: true,
      metric: '31', metricPrefix: '', unit: 'calls dropped',
      delta: '3h window', deltaDir: 'bad-up', deltaIcon: 'phone-off',
      windowLabel: 'see #2 above', foot: 'Twilio failover · off',
      action: 'Open' },
    { ...ben, state: 'alert', featured: true,
      metric: '23', metricPrefix: '', unit: 'unverified',
      delta: 'queue stalled', deltaDir: 'bad-up', deltaIcon: 'shield-alert',
      windowLabel: 'see #3 above', foot: 'Payor API · 5xx since 14:31',
      action: 'Open' },
    /* Healthy below */
    { ...gads, state: 'healthy',
      metric: '142', metricPrefix: '$', unit: 'CPL',
      delta: '−3.2%', deltaDir: 'good-down', deltaIcon: 'arrow-down-right',
      windowLabel: 'vs trailing 7d', foot: '8 campaigns', action: 'Open',
      spark: SPARKS.gadsCalm },
    { ...ga4, state: 'healthy',
      metric: '4,218', metricPrefix: '', unit: 'sessions today',
      delta: '+8.4%', deltaDir: 'good-up', deltaIcon: 'arrow-up-right',
      windowLabel: 'vs last wk', foot: '3 sites · live', action: 'Open',
      spark: SPARKS.ga4Calm },
    { ...crm, state: 'healthy',
      metric: '47', metricPrefix: '', unit: 'open leads',
      delta: '+12 new', deltaDir: 'good-up', deltaIcon: 'arrow-up-right',
      windowLabel: 'today', foot: '7 admits this wk', action: 'Open',
      spark: SPARKS.crmUp },
    { ...synth, state: 'healthy',
      metric: '6', metricPrefix: '', unit: 'reports queued',
      delta: 'on schedule', deltaDir: 'flat', deltaIcon: 'check',
      windowLabel: 'this week', foot: 'Next: Mon 8:00am', action: 'Open',
      spark: SPARKS.synthCalm },
    { ...gbp, state: 'healthy',
      metric: '1,072', metricPrefix: '', unit: 'profile views · 7d',
      delta: '+22%', deltaDir: 'good-up', deltaIcon: 'arrow-up-right',
      windowLabel: '3 locations', foot: '4.7★ · 2 new reviews', action: 'Open',
      spark: SPARKS.gbpCalm },
    { ...sync, state: 'warning',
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

window.MC_DATA = {
  user: MC_USER,
  context: MC_CONTEXT,
  trajectories: TRAJECTORIES,
  insights: INSIGHTS,
  heroCopy: HERO_COPY,
  makeModules,
};
