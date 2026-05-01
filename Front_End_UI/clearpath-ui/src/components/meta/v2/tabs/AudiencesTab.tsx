import { AudiencesSummaryStrip } from '../audiences/AudiencesSummaryStrip'
import { AgeGenderPyramid } from '../audiences/AgeGenderPyramid'
import { TopGeographies } from '../audiences/TopGeographies'

interface AudiencesTabProps {
  accountId?: string
  days: number
  refreshNonce?: number
}

export const AudiencesTab = ({ accountId, days, refreshNonce }: AudiencesTabProps) => {
  const common = { accountId, days, refreshNonce }
  return (
    <>
      <AudiencesSummaryStrip {...common} />
      <div
        style={{
          display: 'grid',
          gridTemplateColumns: '1fr 1fr',
          gap: 20,
          marginBottom: 24,
        }}
      >
        <AgeGenderPyramid {...common} />
        <TopGeographies {...common} />
      </div>
    </>
  )
}
