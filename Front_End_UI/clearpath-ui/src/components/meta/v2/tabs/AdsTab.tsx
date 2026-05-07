import { AdsTopRow } from '../ads/AdsTopRow'
import { CreativeLibraryGrid } from '../ads/CreativeLibraryGrid'
import { VideoRetentionCurve, CopyHeadlinePerformance } from '../breakdowns'

interface AdsTabProps {
  accountId?: string
  days: number
  placement?: string
  device?: string
  refreshNonce?: number
}

export const AdsTab = ({
  accountId,
  days,
  placement,
  device,
  refreshNonce,
}: AdsTabProps) => {
  const common = { accountId, days, refreshNonce }
  const breakdownProps = { accountId, days, placement, device, refreshNonce }
  return (
    <>
      <AdsTopRow {...common} />
      <CreativeLibraryGrid {...common} placement={placement} device={device} />

      {/* === Workstream C breakdowns === */}
      <VideoRetentionCurve {...breakdownProps} />
      <CopyHeadlinePerformance {...breakdownProps} />
    </>
  )
}
