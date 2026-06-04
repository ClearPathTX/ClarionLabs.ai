import { ExecutiveKPIGrid } from '../overview/ExecutiveKPIGrid'
import { PerformanceChart } from '../overview/PerformanceChart'
import { BudgetPacingPanel } from '../overview/BudgetPacingPanel'
import { TopCampaignsTable } from '../overview/TopCampaignsTable'
import { AudienceBreakdownPanel } from '../overview/AudienceBreakdownPanel'
import { CreativeLeaderboardPanel } from '../overview/CreativeLeaderboardPanel'
import { LeadsFunnelPanel } from '../overview/LeadsFunnelPanel'
import { InsightsRail } from '../overview/InsightsRail'
import { AccountHealthHero } from '../overview/AccountHealthHero'
import { BiggestChangesPanel } from '../overview/BiggestChangesPanel'
import '../../../../styles/meta-changes-tab.css'
import { PlacementBreakdownPanel, TimeOfDayHeatmap } from '../breakdowns'
import { type MetaScope, scopeWindowLabel } from '../scope'

interface OverviewTabProps {
  scope: MetaScope
  refreshNonce?: number
}

export const OverviewTab = ({ scope, refreshNonce }: OverviewTabProps) => {
  const commonProps = { scope, refreshNonce }

  return (
    <>
      <AccountHealthHero {...commonProps} />

      <InsightsRail {...commonProps} />

      <div className="ma-sec-head" style={{ marginTop: 36 }}>
        <h2>Executive snapshot</h2>
        <div className="ma-sec-rule" />
        <p>
          {scopeWindowLabel(scope)} · vs. previous {scopeWindowLabel(scope)}
        </p>
      </div>
      <ExecutiveKPIGrid {...commonProps} />

      <div
        style={{
          display: 'grid',
          gridTemplateColumns: '2fr 1fr',
          gap: 20,
          marginBottom: 28,
        }}
      >
        <PerformanceChart {...commonProps} />
        <BudgetPacingPanel {...commonProps} />
      </div>

      {/* Biggest changes this week — ranked by absolute impact (CPL/leads/spend
          delta in pre/post 7d window). Click a row → Changes tab pre-filtered
          to that day. */}
      <BiggestChangesPanel {...commonProps} />
      <div style={{ height: 28 }} />

      <div className="ma-sec-head">
        <h2>Top campaigns</h2>
        <div className="ma-sec-rule" />
        <p>Ranked by spend · top 5</p>
      </div>
      <TopCampaignsTable {...commonProps} />

      <div
        style={{
          display: 'grid',
          gridTemplateColumns: '1fr 1fr',
          gap: 20,
          margin: '28px 0',
        }}
      >
        <AudienceBreakdownPanel {...commonProps} />
        <CreativeLeaderboardPanel {...commonProps} />
      </div>

      <div className="ma-sec-head">
        <h2>Lead pipeline</h2>
        <div className="ma-sec-rule" />
        <p>Meta → CRM · last {scopeWindowLabel(scope)}</p>
      </div>
      <LeadsFunnelPanel {...commonProps} />

      {/* === Workstream C breakdowns === */}
      <div className="ma-sec-head" style={{ marginTop: 36 }}>
        <h2>Placement &amp; timing breakdowns</h2>
        <div className="ma-sec-rule" />
        <p>Where and when ads convert · last {scopeWindowLabel(scope)}</p>
      </div>
      <PlacementBreakdownPanel {...commonProps} />
      <TimeOfDayHeatmap {...commonProps} />
    </>
  )
}
