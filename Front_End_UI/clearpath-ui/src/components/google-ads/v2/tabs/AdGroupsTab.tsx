import type { PanelProps } from '../shared/panelOptions'
import { AdGroupsTable } from '../ad-groups/AdGroupsTable'
import { DeviceSplitPanel } from '../ad-groups/DeviceSplitPanel'
import { DayDeviceHeatmap } from '../ad-groups/DayDeviceHeatmap'

export const AdGroupsTab = (props: PanelProps) => {
  return (
    <>
      <div className="gads-sec-head">
        <h2>When &amp; where ads deliver</h2>
        <div className="gads-sec-rule" />
        <p>Day-of-week × device patterns</p>
      </div>
      <div
        style={{
          display: 'grid',
          gridTemplateColumns: '1fr 1fr',
          gap: 20,
          marginBottom: 28,
        }}
      >
        <DeviceSplitPanel {...props} />
        <DayDeviceHeatmap {...props} />
      </div>

      <div className="gads-sec-head">
        <h2>Ad groups</h2>
        <div className="gads-sec-rule" />
        <p>Filter by campaign above to narrow scope</p>
      </div>
      <AdGroupsTable {...props} />
    </>
  )
}
