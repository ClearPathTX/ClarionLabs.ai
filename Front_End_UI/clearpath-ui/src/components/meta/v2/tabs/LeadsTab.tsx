import { useState } from 'react'
import { LeadsSummaryStrip } from '../leads/LeadsSummaryStrip'
import { LeadsSourceAttribution } from '../leads/LeadsSourceAttribution'
import { LeadsListKanban } from '../leads/LeadsListKanban'

interface LeadsTabProps {
  accountId?: string
  days: number
  refreshNonce?: number
}

export interface SelectedCampaign {
  campaign_id: string
  campaign_name: string
}

export const LeadsTab = ({ accountId, days, refreshNonce }: LeadsTabProps) => {
  const [selectedCampaign, setSelectedCampaign] = useState<SelectedCampaign | null>(null)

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
          selectedCampaignId={selectedCampaign?.campaign_id ?? null}
          onSelectCampaign={setSelectedCampaign}
        />
      </div>

      <LeadsListKanban
        refreshNonce={refreshNonce}
        selectedCampaign={selectedCampaign}
        onClearCampaign={() => setSelectedCampaign(null)}
      />
    </>
  )
}
