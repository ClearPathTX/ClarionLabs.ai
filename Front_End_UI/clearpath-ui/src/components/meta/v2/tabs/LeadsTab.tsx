import { useState } from 'react'
import type { MetaScope } from '../scope'
import { LeadsSummaryStrip } from '../leads/LeadsSummaryStrip'
import { LeadsSourceAttribution } from '../leads/LeadsSourceAttribution'
import { LeadsListKanban } from '../leads/LeadsListKanban'

interface LeadsTabProps {
  scope: MetaScope
  refreshNonce?: number
}

export interface SelectedCampaign {
  campaign_id: string
  campaign_name: string
}

export const LeadsTab = ({ scope, refreshNonce }: LeadsTabProps) => {
  const [selectedCampaign, setSelectedCampaign] = useState<SelectedCampaign | null>(null)

  return (
    <>
      <LeadsSummaryStrip scope={scope} refreshNonce={refreshNonce} />

      <div
        style={{
          display: 'grid',
          gridTemplateColumns: '1fr',
          gap: 20,
          marginBottom: 28,
        }}
      >
        <LeadsSourceAttribution
          scope={scope}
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
