import { ExecutiveKPIGrid } from '../overview/ExecutiveKPIGrid'
import { PerformanceChart } from '../overview/PerformanceChart'
import { BudgetPacingPanel } from '../overview/BudgetPacingPanel'
import { TopCampaignsTable } from '../overview/TopCampaignsTable'
import { AudienceBreakdownPanel } from '../overview/AudienceBreakdownPanel'
import { CreativeLeaderboardPanel } from '../overview/CreativeLeaderboardPanel'
import { LeadsFunnelPanel } from '../overview/LeadsFunnelPanel'
import { InsightsRail } from '../overview/InsightsRail'
import { AccountHealthHero } from '../overview/AccountHealthHero'
import { PlacementBreakdownPanel, TimeOfDayHeatmap } from '../breakdowns'

interface OverviewTabProps {
  accountId?: string
  days: number
  placement?: string
  device?: string
  refreshNonce?: number
}

export const OverviewTab = ({
  accountId,
  days,
  placement,
  device,
  refreshNonce,
}: OverviewTabProps) => {
  const commonProps = { accountId, days, refreshNonce }
  const breakdownProps = { accountId, days, placement, device, refreshNonce }

  return (
    <>
      <AccountHealthHero {...commonProps} />

      <InsightsRail {...commonProps} />

      <div className="ma-sec-head" style={{ marginTop: 36 }}>
        <h2>Executive snapshot</h2>
        <div className="ma-sec-rule" />
        <p>
          {days} days · vs. previous {days} days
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
        <BudgetPacingPanel accountId={accountId} refreshNonce={refreshNonce} />
      </div>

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
        <p>Meta → CRM · last {days} days</p>
      </div>
      <LeadsFunnelPanel {...commonProps} />

      {/* === Workstream C breakdowns === */}
      <div className="ma-sec-head" style={{ marginTop: 36 }}>
        <h2>Placement &amp; timing breakdowns</h2>
        <div className="ma-sec-rule" />
        <p>Where and when ads convert · last {days} days</p>
      </div>
      <PlacementBreakdownPanel {...breakdownProps} />
      <TimeOfDayHeatmap {...breakdownProps} />
    </>
  )
}
