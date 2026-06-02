import { AdsTopRow } from '../ads/AdsTopRow'
import { CreativeLibraryGrid } from '../ads/CreativeLibraryGrid'
import { VideoRetentionCurve, CopyHeadlinePerformance } from '../breakdowns'
import type { MetaScope } from '../scope'

interface AdsTabProps {
  scope: MetaScope
  refreshNonce?: number
}

export const AdsTab = ({ scope, refreshNonce }: AdsTabProps) => {
  return (
    <>
      <AdsTopRow scope={scope} refreshNonce={refreshNonce} />
      <CreativeLibraryGrid scope={scope} refreshNonce={refreshNonce} />

      {/* === Workstream C breakdowns === */}
      <VideoRetentionCurve scope={scope} refreshNonce={refreshNonce} />
      <CopyHeadlinePerformance scope={scope} refreshNonce={refreshNonce} />
    </>
  )
}
