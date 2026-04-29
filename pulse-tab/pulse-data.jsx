/* global window */
/* Pulse tab data — weekly synth insights/actions per source + daily briefings */

const PULSE_SOURCES = [
  { key: 'gads',  label: 'Google Ads',       short: 'GOOGLE',   color: 'var(--mod-gads)' },
  { key: 'meta',  label: 'Meta Ads',         short: 'META',     color: 'var(--mod-meta)' },
  { key: 'leads', label: 'Salesforce Leads', short: 'PIPELINE', color: 'var(--mod-crm)'  },
  { key: 'opps',  label: 'Salesforce Opps',  short: 'OPPS',     color: 'var(--mod-ben)'  },
];

/* horizon = '30d' | '7d' */
function makePulseInsights(source, horizon, empty) {
  if (empty) return { insights: [], actions: [], generatedAgo: null };

  // Default rich set (Google Ads · 30d) — used in the loaded mock.
  if (source === 'gads' && horizon === '30d') {
    return {
      generatedAgo: '4h',
      insights: [
        {
          tone: 'alert', tag: 'P1', tagLabel: 'P1', source: 'GOOGLE',
          title: 'Lead-to-VOB rate at 1.4% — severe funnel collapse',
          body: "Of 3,103 leads generated, only 43 reached Pending VOB status — a 1.4% conversion rate. That means 98.6% of leads are dropping off before any insurance verification occurs, representing a massive qualification or follow-up failure. Immediate review of the intake and outreach process is required.",
        },
        {
          tone: 'alert', tag: 'CRITICAL', tagLabel: 'CRITICAL', source: 'GOOGLE',
          title: 'Zero opportunities created despite 14 admissions',
          body: "The opportunity funnel shows 0 records at every stage — no Pending VOB, no Viable, no Pitched, no Admitted — yet the lead funnel shows 14 admissions. This suggests a CRM data integrity issue where admitted patients are not being tracked through the opportunity pipeline at all. Revenue forecasting and attribution are unreliable until this is resolved.",
        },
        {
          tone: 'warn', tag: 'WATCH', tagLabel: 'WATCH', source: 'GOOGLE',
          title: 'CPL stabilized at $142 across 8 active campaigns',
          body: "Blended CPL has held within ±3% of $142 for 26 of the last 30 days — the tightest variance window of the quarter. Search-term reports show three branded queries now outranking generic terms for the first time, suggesting brand recall from the April Meta flight is bleeding into Search.",
        },
        {
          tone: 'win', tag: 'OPP', tagLabel: 'OPPORTUNITY', source: 'GOOGLE',
          title: 'Sitelinks experiment: 18% CPL drop on Brookhaven',
          body: "After sitelinks deployed April 14, Brookhaven's Search CPL fell from $164 to $134 — an 18% improvement against a flat-to-rising baseline. \"Inpatient detox near me\" became their #2 lead source, outranking branded queries for the first time this quarter.",
        },
        {
          tone: 'rhythm', tag: 'TREND', tagLabel: 'TREND', source: 'GOOGLE',
          title: 'Search volume up 12% on \"detox near me\" cluster',
          body: "Aggregate impression volume across the 14 detox-intent keywords grew 12% MoM. We are still capturing 84% of available impressions, but the shoulder of the trend suggests a $400/day budget extension would not breach the cap.",
        },
        {
          tone: 'win', tag: 'OK', tagLabel: 'STABLE', source: 'GOOGLE',
          title: 'Quality Score average held at 8.2',
          body: "Account-wide QS averaged 8.2 over the last 30 days, unchanged from the prior 30. No campaigns dropped below 6. Negative-keyword hygiene from the March audit is holding.",
        },
      ],
      actions: [
        {
          tone: 'alert', tag: 'P1', tagLabel: 'P1', urgency: 'IMMEDIATE',
          title: 'Audit and fix the CPT5 lead owner bucket',
          body: "Determine if 2,308 assigned leads are being contacted, and if not, immediately redistribute them to active human reps with a speed-to-call target under 5 minutes.",
          impact: "Activating even 5% of the dormant CPT5 leads could yield 115+ additional contacts and materially increase VOB submissions and admissions.",
        },
        {
          tone: 'alert', tag: 'P1', tagLabel: 'P1', urgency: 'IMMEDIATE',
          title: 'Diagnose why 98.6% of leads are not reaching Pending VOB',
          body: "Review the intake workflow for missing steps, unreturned calls, or routing failures between lead creation and VOB initiation.",
          impact: "Even doubling the lead-to-VOB rate from 1.4% to 2.8% on current volume would yield 87 VOBs vs the current 43 — roughly 2× the qualified-lead pipeline at zero added spend.",
        },
        {
          tone: 'warn', tag: 'P2', tagLabel: 'P2', urgency: 'THIS WEEK',
          title: 'Extend sitelinks experiment to Cypress House',
          body: "Brookhaven's CPL dropped 18% after sitelinks deployed. Same audience profile, same care continuum. Replicate the structure across Cypress House campaigns.",
          impact: "If pattern holds, projected 14–18% CPL improvement on Cypress House's $4,800/wk Search spend — roughly $720/wk recovered or +6 admits/month at constant budget.",
        },
        {
          tone: 'warn', tag: 'P2', tagLabel: 'P2', urgency: 'THIS WEEK',
          title: 'Reallocate $400/day from Meta to Google Search',
          body: "Combined CPL is $138 — 6% under target. Search has impression-share headroom on three campaigns. Meta is showing creative fatigue (see Meta Ads tab).",
          impact: "Modeled outcome: ~9 additional qualified leads per week with no net spend increase, while Meta cools through its rotation cycle.",
        },
        {
          tone: 'rhythm', tag: 'P3', tagLabel: 'P3', urgency: 'NEXT 14 DAYS',
          title: 'Build a CRM-to-Ads conversion-data round trip',
          body: "Push opportunity-stage events back to Google Ads as offline conversions so Smart Bidding optimizes against pipeline value, not lead-form fills.",
          impact: "Industry comp: 9–22% improvement in qualified-lead CPA within 60 days of offline conversion ingestion at >100 events/week threshold.",
        },
        {
          tone: 'rhythm', tag: 'P3', tagLabel: 'P3', urgency: 'NEXT 14 DAYS',
          title: 'Negative-keyword sweep on detox-cluster impression spillover',
          body: "Search-term report shows 8.2% of impressions on the detox cluster are matching to non-clinical queries (sauna detox, juice cleanse). Add as exact negatives at the campaign level.",
          impact: "Removes ~$340/wk in non-converting spend; expected blended CPL improvement of ~2.5%.",
        },
      ],
    };
  }

  // Google Ads · 7d
  if (source === 'gads' && horizon === '7d') {
    return {
      generatedAgo: '6h',
      insights: [
        {
          tone: 'warn', tag: 'WATCH', tagLabel: 'WATCH', source: 'GOOGLE',
          title: 'CPL trending up 4.1% across the last 7 days',
          body: "Blended CPL moved from $138 to $144 over the week. Auction CPC explains roughly half; the rest is conversion-rate softness on three Brookhaven adgroups whose landing-page form layout changed Tuesday.",
        },
        {
          tone: 'win', tag: 'OPP', tagLabel: 'OPPORTUNITY', source: 'GOOGLE',
          title: 'Branded query CTR jumped to 14.8%',
          body: "Branded CTR climbed from 11.2% to 14.8% week-over-week. The April Meta brand-video flight is bleeding into Search — extending the brand sitelinks to non-brand campaigns is the obvious next test.",
        },
        {
          tone: 'rhythm', tag: 'TREND', tagLabel: 'TREND', source: 'GOOGLE',
          title: 'Impression share on detox cluster: 84% (no change)',
          body: "Aggregate impression share held flat at 84% on the 14-keyword detox cluster. Lost-IS-budget is 11%, lost-IS-rank is 5%. Budget is the binding constraint.",
        },
      ],
      actions: [
        {
          tone: 'warn', tag: 'P1', tagLabel: 'P1', urgency: 'TODAY',
          title: 'Audit Brookhaven landing-page form change',
          body: "Tuesday's form-layout change correlates with a 12% conversion-rate drop on three adgroups. Roll back or A/B test against the previous layout.",
          impact: "Restoring prior CR would recover an estimated $2,100 in weekly spend efficiency and bring blended CPL back to $138.",
        },
        {
          tone: 'warn', tag: 'P2', tagLabel: 'P2', urgency: 'THIS WEEK',
          title: 'Lift the daily budget on detox cluster by $400',
          body: "Lost-IS-budget at 11% means we are leaving impressions on the table at the current cap. Raise daily budget; monitor CPL for 72h.",
          impact: "Modeled +18 incremental qualified leads/week at projected blended CPL of $146 — within tolerance.",
        },
      ],
    };
  }

  // Meta Ads · 30d
  if (source === 'meta' && horizon === '30d') {
    return {
      generatedAgo: '4h',
      insights: [
        {
          tone: 'alert', tag: 'P1', tagLabel: 'P1', source: 'META',
          title: 'Brand-Video creative crossed the fatigue threshold twice this month',
          body: "Frequency hit 4.3 on the top-spending ad set on April 14 and again on April 27. CPM spiked +28% and +40% respectively, costing an estimated $4,200 in overspend before manual rotation. The fatigue cycle on this creative is now ~13 days — half what it was in Q1.",
        },
        {
          tone: 'warn', tag: 'WATCH', tagLabel: 'WATCH', source: 'META',
          title: 'CPM up 11.4% MoM with spend roughly flat',
          body: "Meta spend stayed within $200 of last month's $58,400 total, but CPM rose from $19.10 to $21.30 average. Impressions fell 9.7% as a result. Auction-side competition is tightening; creative refresh is overdue.",
        },
        {
          tone: 'win', tag: 'OPP', tagLabel: 'OPPORTUNITY', source: 'META',
          title: 'Carousel set outperformed Brand-Video on CPL by 22%',
          body: "Across 11 days where both ran, the carousel ad set delivered leads at $118 CPL vs Brand-Video's $151. Two creators in the carousel are doing most of the work; treatment isolation suggests the rest of the carousel could be cut.",
        },
      ],
      actions: [
        {
          tone: 'alert', tag: 'P1', tagLabel: 'P1', urgency: 'THIS WEEK',
          title: 'Brief and ship two new Brand-Video variants by Friday',
          body: "Current creative will hit fatigue again ~May 10. Production lead time is 8–10 days. Greenlighting now keeps rotation continuous.",
          impact: "Avoids the projected ~$2,000 overspend from the next fatigue spike; maintains CPM in the $19–21 band.",
        },
        {
          tone: 'warn', tag: 'P2', tagLabel: 'P2', urgency: 'THIS WEEK',
          title: 'Shift 30% of Brand-Video budget to Carousel',
          body: "Carousel is delivering at $118 CPL with budget headroom. Brand-Video is delivering at $151 and fatiguing.",
          impact: "Modeled +14 leads/week at no added spend; Brand-Video gets the breathing room it needs to extend rotation.",
        },
        {
          tone: 'rhythm', tag: 'P3', tagLabel: 'P3', urgency: 'NEXT 14 DAYS',
          title: 'Add Advantage+ shopping campaign as backstop',
          body: "Advantage+ would absorb fatigue spikes by routing budget to whichever creative is winning at any given moment. Test budget of $200/day for 14 days.",
          impact: "Best-case: +7% blended ROAS with smoother CPM. Worst-case: a $2,800 learning expense over 14 days.",
        },
      ],
    };
  }

  // Meta · 7d
  if (source === 'meta' && horizon === '7d') {
    return {
      generatedAgo: '5h',
      insights: [
        {
          tone: 'alert', tag: 'P1', tagLabel: 'P1', source: 'META',
          title: 'CPM spiked to $28.40 on Wednesday — creative fatigue confirmed',
          body: "Brand-Video frequency reached 4.3 around 2:18 PM Wednesday. CTR halved within 90 minutes; CPM moved from $19 to $28.40. Manual rotation engaged at 4:12 PM.",
        },
        {
          tone: 'warn', tag: 'WATCH', tagLabel: 'WATCH', source: 'META',
          title: 'Spend down 8.6% week-over-week, impressions down 11.5%',
          body: "ClearPath spent $51,846 vs $58,914 the prior week. CPM rose from $25.68 to $26.64 (+$0.96). Impressions fell from 2,294,615 to 2,027,037 (-11.6%) — the reduced budget is buying less reach.",
        },
      ],
      actions: [
        {
          tone: 'alert', tag: 'P1', tagLabel: 'P1', urgency: 'TODAY',
          title: 'Lock the Wednesday rotation in as default',
          body: "The carousel set Wednesday's rotation moved spend toward is delivering at $118 CPL today. Promote it from \"emergency rotation\" to \"primary set\" with budget weight.",
          impact: "Maintains the ~$33 CPL improvement vs Brand-Video; buys 4–6 days of headroom on the next creative refresh.",
        },
      ],
    };
  }

  // Salesforce Leads · 30d
  if (source === 'leads' && horizon === '30d') {
    return {
      generatedAgo: '5h',
      insights: [
        {
          tone: 'alert', tag: 'P1', tagLabel: 'P1', source: 'PIPELINE',
          title: '$175K in pipeline value stalled past 14-day SLA',
          body: "12 leads carrying $175K in projected admit value have been sitting in the \"Contacted — Awaiting Response\" stage for 14+ days. Standard SLA is 7. The Brookhaven owner queue accounts for 9 of the 12.",
        },
        {
          tone: 'warn', tag: 'WATCH', tagLabel: 'WATCH', source: 'PIPELINE',
          title: '638 leads with zero VOB initiation',
          body: "Of 4,210 leads created in the last 30 days, 638 (15.2%) have no VOB attempt logged. Lead-quality scoring shows 41% of those scored \"Highly Qualified\" — a meaningful fraction is being abandoned, not legitimately disqualified.",
        },
        {
          tone: 'win', tag: 'OPP', tagLabel: 'OPPORTUNITY', source: 'PIPELINE',
          title: 'Speed-to-contact under 5min correlates with 3.2× admit rate',
          body: "Leads contacted within 5 minutes admitted at 8.4% vs 2.6% for leads contacted in 5–60 minutes. The drop is monotonic past 5 minutes; every additional 10-minute delay shaves ~12% off admit probability.",
        },
      ],
      actions: [
        {
          tone: 'alert', tag: 'P1', tagLabel: 'P1', urgency: 'IMMEDIATE',
          title: 'Re-route the stalled $175K Brookhaven queue today',
          body: "Pull the 9 stalled leads off their current owners and assign to the Cypress House overflow team for outreach within 24 hours.",
          impact: "Recovering even 30% of stalled pipeline at historical close rates yields ~$52K in admit revenue this quarter.",
        },
        {
          tone: 'warn', tag: 'P2', tagLabel: 'P2', urgency: 'THIS WEEK',
          title: 'Enforce 5-minute speed-to-contact via routing rule',
          body: "Add a Salesforce flow that escalates any lead untouched at 6 minutes to a backup queue with paging.",
          impact: "If the median speed-to-contact moves from 23 minutes to 5, modeled admit-rate lift is +1.8 percentage points — roughly +14 admits/month.",
        },
      ],
    };
  }

  // Salesforce Leads · 7d
  if (source === 'leads' && horizon === '7d') {
    return {
      generatedAgo: '6h',
      insights: [
        {
          tone: 'warn', tag: 'WATCH', tagLabel: 'WATCH', source: 'PIPELINE',
          title: 'Lead volume up 9% — owner capacity flat',
          body: "Inbound leads grew from 814 to 887 week-over-week. Owner capacity is unchanged. Median speed-to-contact crept from 18 to 26 minutes.",
        },
        {
          tone: 'win', tag: 'OPP', tagLabel: 'OPPORTUNITY', source: 'PIPELINE',
          title: 'VOB submission rate held at 32% in a higher-volume week',
          body: "Despite the +9% volume, the share of leads making it to VOB held flat at 32%. The funnel scaled cleanly this week.",
        },
      ],
      actions: [
        {
          tone: 'warn', tag: 'P1', tagLabel: 'P1', urgency: 'TODAY',
          title: 'Add 2 floats to the Brookhaven queue through end-of-week',
          body: "Speed-to-contact is degrading with volume. Two temporary float owners restore the 5-minute SLA while the volume bump persists.",
          impact: "Holds admit-rate at last week's 7.9%; without the float, modeled drop is to 6.4%.",
        },
      ],
    };
  }

  // Salesforce Opps — empty by default for the empty-state mock
  if (source === 'opps') {
    return { insights: [], actions: [], generatedAgo: null };
  }

  return { insights: [], actions: [], generatedAgo: null };
}

/* Three daily briefings — one per channel.
 * Variants:
 *  - 'loaded'   : Meta watch · Google calm · Calls watch (matches the mock screenshots)
 *  - 'gads-empty' : the Google Ads brief is empty; Meta and Calls behave as loaded
 */
function makeBriefings(variant) {
  const meta = {
    source: 'META',  channel: 'Meta Ads',  color: 'var(--mod-meta)',
    state: 'watch',
    headline: "CPM climbed 3.7% to $26.64 while spend and impressions both declined.",
    body: "Over the last 7 days, ClearPath Solutions spent $51,846 on Meta Ads — down $5,068 (-8.6%) from $58,914 the prior week — yet CPM rose from $25.68 to $26.64, a $0.96 increase. Impressions fell from 2,294,615 to 2,027,037 (-11.6%), meaning the reduced budget is buying even less reach than the spend drop alone would explain. If CPM continues to rise while budget holds steady or increases, cost-per-lead efficiency is likely to follow downward.",
  };

  const gadsCalm = {
    source: 'GOOGLE',  channel: 'Google Ads',  color: 'var(--mod-gads)',
    state: 'ok',
    headline: "All four campaign clusters held within ±2% of last week's CPL.",
    body: "Search spend held at $14,210 ($14,386 prior). CPL averaged $142 vs $144 the week before — a 1.4% improvement driven entirely by the Brookhaven detox cluster. Branded CTR ticked up to 14.8% as the April Meta flight continued to lift recall. No campaign tripped its budget cap; lost-IS-budget remains at 11%.",
  };

  const gadsEmpty = {
    source: 'GOOGLE',  channel: 'Google Ads',  color: 'var(--mod-gads)',
    state: 'empty',
    headline: null,
    body: null,
    emptyEyebrow: "GOOGLE ADS · NO BRIEF TODAY",
    emptyTitle: "No fresh briefing today.",
    emptyExplain: "The overnight synth ran clean — nothing crossed an alert band, nothing crossed a trend band worth a paragraph. Next read posts tomorrow at 6:00 AM CT.",
  };

  const calls = {
    source: 'CALLS',  channel: 'Call Tracking',  color: 'var(--mod-ctm)',
    state: 'watch',
    headline: "Inbound call volume dropped 321 calls (-8.2%) vs the prior 7-day period.",
    body: "ClearPath received 3,583 calls over the last 7 days compared to 3,904 in the prior period, an 8.2% decline of 321 calls. Missed calls remain at 0 in both windows, so the drop is not an answering issue. Average handle time of 1:07.8 seconds is relatively short, which may suggest callers are not reaching the right destination or are self-disqualifying quickly. The trend warrants monitoring to determine whether this reflects a seasonal dip, paid-media pull-back, or early signal of a larger volume erosion.",
  };

  if (variant === 'gads-empty') {
    return [meta, gadsEmpty, calls];
  }
  return [meta, gadsCalm, calls];
}

window.PULSE_DATA = {
  sources: PULSE_SOURCES,
  makeInsights: makePulseInsights,
  makeBriefings,
};
