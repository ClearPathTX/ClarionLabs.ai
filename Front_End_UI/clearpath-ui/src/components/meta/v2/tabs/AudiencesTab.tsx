import type { MetaScope } from '../scope'
import { AudiencesSummaryStrip } from '../audiences/AudiencesSummaryStrip'
import { AgeGenderPyramid } from '../audiences/AgeGenderPyramid'
import { TopGeographies } from '../audiences/TopGeographies'
import { USStateChoropleth } from '../audiences/USStateChoropleth'
import { DMAPerformancePanel } from '../audiences/DMAPerformancePanel'
import { InterestAffinityPanel } from '../audiences/InterestAffinityPanel'
import { RadiusBandPanel } from '../audiences/RadiusBandPanel'
import { AudienceDetailDrawer } from '../audiences/AudienceDetailDrawer'

interface AudiencesTabProps {
  scope: MetaScope
  refreshNonce?: number
}

export const AudiencesTab = ({ scope, refreshNonce }: AudiencesTabProps) => {
  const common = { scope, refreshNonce }
  return (
    <>
      <AudiencesSummaryStrip {...common} />

      <USStateChoropleth {...common} />

      <div
        style={{
          display: 'grid',
          gridTemplateColumns: '1fr 1fr',
          gap: 20,
          marginBottom: 20,
        }}
      >
        <DMAPerformancePanel {...common} />
        <InterestAffinityPanel {...common} />
      </div>

      <RadiusBandPanel {...common} />

      <div
        style={{
          display: 'grid',
          gridTemplateColumns: '1fr 1fr',
          gap: 20,
          marginTop: 20,
          marginBottom: 24,
        }}
      >
        <AgeGenderPyramid {...common} />
        <TopGeographies {...common} />
      </div>

      {/* Single drawer for state / DMA / interest detail. Reads target
          from useDrillState so any audience panel can call
          drill.openDrawer(...) and the right detail renders. */}
      <AudienceDetailDrawer {...common} />
    </>
  )
}
