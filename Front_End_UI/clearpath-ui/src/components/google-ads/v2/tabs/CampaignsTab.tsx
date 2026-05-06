import type { PanelProps } from '../shared/panelOptions'
import { CampaignsTable } from '../campaigns/CampaignsTable'
import { ChannelMixDonut } from '../campaigns/ChannelMixDonut'
import { ImpressionShareGaugePanel } from '../overview/ImpressionShareGaugePanel'

export const CampaignsTab = (props: PanelProps) => {
  return (
    <>
      <div className="gads-sec-head">
        <h2>All campaigns</h2>
        <div className="gads-sec-rule" />
        <p>Sortable, searchable, exportable</p>
      </div>
      <CampaignsTable {...props} />

      <div className="gads-sec-head" style={{ marginTop: 28 }}>
        <h2>Spend &amp; auction share</h2>
        <div className="gads-sec-rule" />
      </div>
      <div
        style={{
          display: 'grid',
          gridTemplateColumns: '1fr 1fr',
          gap: 20,
        }}
      >
        <ChannelMixDonut {...props} />
        <ImpressionShareGaugePanel {...props} />
      </div>
    </>
  )
}
