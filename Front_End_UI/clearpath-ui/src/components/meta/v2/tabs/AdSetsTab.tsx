import { AdSetsSummaryStrip } from '../adsets/AdSetsSummaryStrip'
import { BudgetPacingWatchlist } from '../adsets/BudgetPacingWatchlist'
import { FatigueWatchlist } from '../adsets/FatigueWatchlist'
import { FrequencyHeatmapPanel } from '../adsets/FrequencyHeatmapPanel'
import { AdSetsManagerTable } from '../adsets/AdSetsManagerTable'
import { DeviceOSBreakdownPanel } from '../breakdowns'

interface AdSetsTabProps {
  accountId?: string
  days: number
  placement?: string
  device?: string
  refreshNonce?: number
}

export const AdSetsTab = ({
  accountId,
  days,
  placement,
  device,
  refreshNonce,
}: AdSetsTabProps) => {
  const common = { accountId, days, refreshNonce }
  const breakdownProps = { accountId, days, placement, device, refreshNonce }
  return (
    <>
      <AdSetsSummaryStrip {...common} />

      <div className="ma-sec-head">
        <h2>Budget pacing watchlist</h2>
        <div className="ma-sec-rule" />
        <p>ABO ad sets at risk · over-pacing, under-pacing, or near runway</p>
      </div>
      <BudgetPacingWatchlist {...common} />

      <div className="ma-sec-head" style={{ marginTop: 28 }}>
        <h2>Fatigue &amp; saturation watchlist</h2>
        <div className="ma-sec-rule" />
        <p>Rising frequency · falling CTR</p>
      </div>
      <FatigueWatchlist {...common} />

      <div className="ma-sec-head" style={{ marginTop: 28 }}>
        <h2>Frequency heatmap</h2>
        <div className="ma-sec-rule" />
        <p>10 days × top ad sets · target &lt; 3.0</p>
      </div>
      <FrequencyHeatmapPanel accountId={accountId} refreshNonce={refreshNonce} />

      <div className="ma-sec-head" style={{ marginTop: 28 }}>
        <h2>All ad sets</h2>
        <div className="ma-sec-rule" />
        <p>Ranked by spend</p>
      </div>
      <AdSetsManagerTable {...common} />

      {/* === Workstream C breakdowns === */}
      <DeviceOSBreakdownPanel {...breakdownProps} />
    </>
  )
}
