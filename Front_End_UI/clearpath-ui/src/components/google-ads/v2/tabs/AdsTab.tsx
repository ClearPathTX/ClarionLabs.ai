import type { PanelProps } from '../shared/panelOptions'
import { AdsTable } from '../ads/AdsTable'
import { AdStrengthDonut } from '../ads/AdStrengthDonut'

export const AdsTab = (props: PanelProps) => {
  return (
    <>
      <div className="gads-sec-head">
        <h2>Ad creative</h2>
        <div className="gads-sec-rule" />
        <p>Strength &amp; performance across all active ads</p>
      </div>

      <div
        style={{
          display: 'grid',
          gridTemplateColumns: '1fr 1fr',
          gap: 20,
          marginBottom: 28,
        }}
      >
        <AdStrengthDonut {...props} />
        <div className="gads-panel" style={{ padding: 0, overflow: 'hidden' }}>
          {/* Problem ads inline summary */}
          <AdsTable {...props} problemOnly />
        </div>
      </div>

      <div className="gads-sec-head">
        <h2>All ads</h2>
        <div className="gads-sec-rule" />
        <p>Sorted by spend</p>
      </div>
      <AdsTable {...props} />
    </>
  )
}
