import type { PanelProps } from '../shared/panelOptions'
import { ConversionActionsTable } from '../conversions/ConversionActionsTable'
import { ChannelMixDonut } from '../campaigns/ChannelMixDonut'
import { LostBudgetEstimator } from '../conversions/LostBudgetEstimator'

export const ConversionsTab = (props: PanelProps) => {
  return (
    <>
      <div className="gads-sec-head">
        <h2>Conversion actions</h2>
        <div className="gads-sec-rule" />
      </div>

      <div
        style={{
          display: 'grid',
          gridTemplateColumns: '2fr 1fr',
          gap: 20,
          marginBottom: 28,
        }}
      >
        <ConversionActionsTable {...props} />
        <ChannelMixDonut {...props} />
      </div>

      <div className="gads-sec-head">
        <h2>Revenue left on the table</h2>
        <div className="gads-sec-rule" />
        <p>Estimated impact of impression-share losses</p>
      </div>
      <LostBudgetEstimator {...props} />
    </>
  )
}
