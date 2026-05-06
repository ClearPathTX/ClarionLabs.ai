import type { PanelProps } from '../shared/panelOptions'
import { AccountHealthHero } from '../overview/AccountHealthHero'
import { ExecutiveKPIGrid } from '../overview/ExecutiveKPIGrid'
import { PerformanceChart } from '../overview/PerformanceChart'
import { ImpressionShareGaugePanel } from '../overview/ImpressionShareGaugePanel'
import { TopCampaignsTable } from '../overview/TopCampaignsTable'
import { GA4SessionsVsClicksPanel } from '../overview/GA4SessionsVsClicksPanel'

export const OverviewTab = (props: PanelProps) => {
  return (
    <>
      <AccountHealthHero {...props} />

      <div className="gads-sec-head" style={{ marginTop: 8 }}>
        <h2>Executive snapshot</h2>
        <div className="gads-sec-rule" />
        <p>vs. prior window</p>
      </div>
      <ExecutiveKPIGrid {...props} />

      <div
        style={{
          display: 'grid',
          gridTemplateColumns: '2fr 1fr',
          gap: 20,
          marginBottom: 28,
        }}
      >
        <PerformanceChart {...props} />
        <ImpressionShareGaugePanel {...props} />
      </div>

      <div className="gads-sec-head">
        <h2>Top campaigns</h2>
        <div className="gads-sec-rule" />
        <p>Ranked by spend · top 5</p>
      </div>
      <TopCampaignsTable {...props} />

      <div className="gads-sec-head" style={{ marginTop: 28 }}>
        <h2>Tracking health</h2>
        <div className="gads-sec-rule" />
        <p>GA4 sessions vs Google Ads clicks</p>
      </div>
      <GA4SessionsVsClicksPanel {...props} />
    </>
  )
}
