import { SolutionPage, type SolutionContent } from './SolutionPage'

/* ============================================================
 * /solutions/marketing-teams — pitch to marketing directors.
 * ------------------------------------------------------------
 * Content adapted from the marketing-side column of
 * DualAudience.tsx, with the anonymized customer quote stripped
 * (per the site-wide rule against unbacked claims).
 * ============================================================ */
const content: SolutionContent = {
  num: '01',
  kicker: 'For marketing',
  role: 'Marketing Directors & CMOs',
  headline: 'The reconciliation tax,',
  headlineEm: 'finally paid off.',
  lede:
    'Spend, conversions, and attribution stitched across every paid channel. The weekly performance read writes itself. The bid-and-budget grind belongs to the model, not your Sunday night.',
  payoffs: [
    {
      title: 'Per-tenant ML',
      body: 'Anomaly detection and conversion-likelihood models trained on your account, not industry benchmarks. The signal is yours.',
    },
    {
      title: 'Cross-platform attribution',
      body: 'Google + Meta tracked through to admission. Knows which ad touched the call that closed.',
    },
    {
      title: 'SynthReport on schedule',
      body: 'Stakeholder-ready monthly report, written by Clarion. Captions, citations, PDF export.',
    },
    {
      title: 'Anomaly alerts',
      body: 'Spend collapse, lead-quality drift, conversion-rate breaks — surfaced before the standup, with the recommended action attached.',
    },
  ],
  workflow: [
    {
      num: '01',
      when: 'Monday 8:45 a.m.',
      body: 'Open Pulse. Four insights, four actions, two minutes to read. The standup becomes "anything to add?"',
    },
    {
      num: '02',
      when: 'Thursday mid-day',
      body: 'Anomaly fires on a Google search-term cluster. Clarion proposes a negative-keyword update and the cost impact if you skip it.',
    },
    {
      num: '03',
      when: 'First of the month',
      body: 'SynthReport lands in your inbox. PDF, branded, with the funnel transitions and the captioned KPI deltas. Forward to the board.',
    },
  ],
  crossLink: {
    label: 'See the admissions-team pitch',
    to: '/solutions/admissions-teams',
  },
}

export const SolutionMarketingTeams = () => <SolutionPage content={content} />
export default SolutionMarketingTeams
