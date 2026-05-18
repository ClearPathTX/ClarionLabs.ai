import { SolutionPage, type SolutionContent } from './SolutionPage'

/* ============================================================
 * /solutions/admissions-teams — pitch to admissions directors.
 * ------------------------------------------------------------
 * Content adapted from the admissions-side column of
 * DualAudience.tsx, with the anonymized customer quote stripped.
 * ============================================================ */
const content: SolutionContent = {
  num: '02',
  kicker: 'For admissions',
  role: 'Directors of Admissions',
  headline: 'A team that already knows',
  headlineEm: 'what to do next.',
  lede:
    'Pulse reads your account overnight; recommended actions land before the morning huddle. Reps inherit the context the marketing team built — with the citation back to the row that justified the call.',
  payoffs: [
    {
      title: 'Insights paired with actions',
      body: 'Not "here are the numbers." A specific action, with the expected impact, and an "Ask Clarion" handle if a rep wants to dig.',
    },
    {
      title: 'VOB-aware lead routing',
      body: 'Routes leads to the right rep based on payer mix, facility, level of care, and time of day — not a static round-robin.',
    },
    {
      title: 'Salesforce sync',
      body: 'Bi-directional. The Salesforce queue your team already runs stays the queue your team runs. Clarion populates it.',
    },
    {
      title: 'Outcome attribution',
      body: 'Every admission traces back to the ad that started the conversation. Cost per admit is a number, not a guess.',
    },
  ],
  workflow: [
    {
      num: '01',
      when: 'Tuesday 7:55 a.m.',
      body: 'Reps open Pulse before the huddle. Three lead-routing recommendations, two follow-up nudges, one Salesforce-cleanup item.',
    },
    {
      num: '02',
      when: 'Mid-morning',
      body: 'A high-intent inbound call from a Google search routes to the rep with bandwidth and the right payer specialty — not the next person in queue.',
    },
    {
      num: '03',
      when: 'End of week',
      body: 'Marketing sees admit conversions per channel. Admissions sees which ads brought their best closures. Same dataset, two seats at the table.',
    },
  ],
  crossLink: {
    label: 'See the marketing-team pitch',
    to: '/solutions/marketing-teams',
  },
}

export const SolutionAdmissionsTeams = () => <SolutionPage content={content} />
export default SolutionAdmissionsTeams
