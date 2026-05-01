import { LeadsSummaryStrip } from '../leads/LeadsSummaryStrip'
import { LeadsSourceAttribution } from '../leads/LeadsSourceAttribution'
import { LeadsListKanban } from '../leads/LeadsListKanban'

interface LeadsTabProps {
  accountId?: string
  days: number
  refreshNonce?: number
}

export const LeadsTab = ({ accountId, days, refreshNonce }: LeadsTabProps) => {
  return (
    <>
      <LeadsSummaryStrip days={days} refreshNonce={refreshNonce} />

      <div
        style={{
          display: 'grid',
          gridTemplateColumns: '1fr',
          gap: 20,
          marginBottom: 28,
        }}
      >
        <LeadsSourceAttribution
          accountId={accountId}
          days={days}
          refreshNonce={refreshNonce}
        />
      </div>

      <LeadsListKanban refreshNonce={refreshNonce} />
    </>
  )
}
