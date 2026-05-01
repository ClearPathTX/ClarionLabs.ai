/**
 * Contextual follow-up chip generator.
 *
 * Pure keyword analysis on the assistant's response + the prior user query.
 * Returns up to 3 unique suggested follow-ups. No backend call.
 *
 * Ported verbatim from legacy `pages/Analyst.tsx` `generateFollowUpSuggestions`
 * (Phase 0 Track A — credibility restoration). Adapted to TS strict mode.
 */
export function generateFollowUpChips(content: string, prevQuery: string): string[] {
  const c = content.toLowerCase()
  const q = prevQuery.toLowerCase()
  const suggestions: string[] = []

  const hasKeywords = c.includes('keyword') || c.includes('search term')
  const hasSpend = c.includes('spend') || c.includes('cost') || c.includes('budget')
  const hasCampaigns = c.includes('campaign')
  const hasCalls = c.includes(' call') || c.includes('admission')
  const hasConversions =
    c.includes('conversion') || c.includes(' cpa') || c.includes('cost per conversion')
  const hasMeta =
    c.includes('meta') ||
    c.includes('facebook') ||
    c.includes('instagram') ||
    (c.includes('lead') && !c.includes('keyword'))
  const hasGoogle = c.includes('google ads') || c.includes('impression') || c.includes(' ctr')
  const hasZeroConv = c.includes('zero') || c.includes('wast') || c.includes('no conversion')

  if (hasKeywords && hasZeroConv) {
    if (!q.includes('pause')) suggestions.push('Which of these should I pause immediately?')
    if (!q.includes('budget') && !q.includes('reallocate'))
      suggestions.push('Where should I reallocate this wasted spend?')
    if (!q.includes('broad') && !q.includes('match type'))
      suggestions.push('Should I switch these to exact match instead?')
  } else if (hasKeywords) {
    if (!q.includes('top') && !q.includes('best'))
      suggestions.push('Which keywords have the highest conversion rate?')
    if (!q.includes('zero') && !q.includes('wast'))
      suggestions.push('Which keywords have zero conversions this month?')
    if (!q.includes('quality score') && !q.includes('qs'))
      suggestions.push('Show me Quality Score breakdown by keyword')
  }

  if (hasSpend && hasCampaigns && !hasKeywords) {
    if (!q.includes('compare') && !q.includes('last month') && !q.includes('previous')) {
      suggestions.push('How does this compare to last month?')
    }
    if (!q.includes('efficient') && !q.includes('best campaign')) {
      suggestions.push('Which campaign is the most cost-efficient?')
    }
    if (!q.includes('week') && !q.includes('trend') && !q.includes('day')) {
      suggestions.push('Show me week-over-week spend trends')
    }
  }

  if (hasCalls && !hasKeywords) {
    if (!q.includes('admission') && !q.includes('admit')) {
      suggestions.push("What's the admission rate from these calls?")
    }
    if (!q.includes('campaign') || q.includes('call')) {
      suggestions.push('Which campaigns are driving the most calls?')
    }
    if (!q.includes('duration') && !q.includes('length')) {
      suggestions.push('What is the average call duration this month?')
    }
  }

  if (hasConversions && !hasKeywords && !hasCalls) {
    if (!q.includes('keyword'))
      suggestions.push('Which keywords are driving these conversions?')
    if (!q.includes('trend') && !q.includes('over time'))
      suggestions.push('Show me the conversion trend over the last 30 days')
  }

  if (hasMeta && !hasGoogle) {
    if (!q.includes('creative') && !q.includes(' ad ') && !q.includes('image')) {
      suggestions.push('Which Meta creatives are driving the most leads?')
    }
    if (!q.includes('demographic') && !q.includes('age') && !q.includes('gender')) {
      suggestions.push('Show me demographic breakdown for these ads')
    }
    if (!q.includes('compare') && !q.includes('google')) {
      suggestions.push('How does Meta CPL compare to Google?')
    }
  }

  if (hasGoogle && hasMeta) {
    if (!q.includes('better') && !q.includes('which platform')) {
      suggestions.push('Which platform has the better cost per lead?')
    }
  }

  // Universal fallback: time comparison (always useful if no better options)
  if (suggestions.length < 2 && !q.includes('compare') && !q.includes('previous')) {
    suggestions.push('Compare this to the previous period')
  }
  if (
    suggestions.length < 2 &&
    hasCampaigns &&
    !q.includes('scale') &&
    !q.includes('increase budget')
  ) {
    suggestions.push('Which campaigns should I scale up?')
  }

  return [...new Set(suggestions)].slice(0, 3)
}
