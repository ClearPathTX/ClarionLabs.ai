import { AdSetsSummaryStrip } from '../adsets/AdSetsSummaryStrip'
import { BudgetPacingWatchlist } from '../adsets/BudgetPacingWatchlist'
import { FatigueWatchlist } from '../adsets/FatigueWatchlist'
import { FrequencyHeatmapPanel } from '../adsets/FrequencyHeatmapPanel'
import { AdSetsManagerTable } from '../adsets/AdSetsManagerTable'
import { DeviceOSBreakdownPanel } from '../breakdowns'
import type { MetaScope } from '../scope'

interface AdSetsTabProps {
  scope: MetaScope
  refreshNonce?: number
}

export const AdSetsTab = ({ scope, refreshNonce }: AdSetsTabProps) => {
  return (
    <>
      <AdSetsSummaryStrip scope={scope} refreshNonce={refreshNonce} />

      <div className="ma-sec-head">
        <h2>Budget pacing watchlist</h2>
        <div className="ma-sec-rule" />
        <p>ABO ad sets at risk · over-pacing, under-pacing, or near runway</p>
      </div>
      <BudgetPacingWatchlist scope={scope} refreshNonce={refreshNonce} />

      <div className="ma-sec-head" style={{ marginTop: 28 }}>
        <h2>Fatigue &amp; saturation watchlist</h2>
        <div className="ma-sec-rule" />
        <p>Rising frequency · falling CTR</p>
      </div>
      <FatigueWatchlist scope={scope} refreshNonce={refreshNonce} />

      <div className="ma-sec-head" style={{ marginTop: 28 }}>
        <h2>Frequency heatmap</h2>
        <div className="ma-sec-rule" />
        <p>10 days × top ad sets · target &lt; 3.0</p>
      </div>
      <FrequencyHeatmapPanel scope={scope} refreshNonce={refreshNonce} />

      <div className="ma-sec-head" style={{ marginTop: 28 }}>
        <h2>All ad sets</h2>
        <div className="ma-sec-rule" />
        <p>Ranked by spend</p>
      </div>
      <AdSetsManagerTable scope={scope} refreshNonce={refreshNonce} />

      {/* === Workstream C breakdowns === */}
      <DeviceOSBreakdownPanel scope={scope} refreshNonce={refreshNonce} />
    </>
  )
}
