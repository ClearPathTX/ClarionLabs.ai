import { AdsTopRow } from '../ads/AdsTopRow'
import { CreativeLibraryGrid } from '../ads/CreativeLibraryGrid'

interface AdsTabProps {
  accountId?: string
  days: number
  refreshNonce?: number
}

export const AdsTab = ({ accountId, days, refreshNonce }: AdsTabProps) => {
  const common = { accountId, days, refreshNonce }
  return (
    <>
      <AdsTopRow {...common} />
      <CreativeLibraryGrid {...common} />
    </>
  )
}
