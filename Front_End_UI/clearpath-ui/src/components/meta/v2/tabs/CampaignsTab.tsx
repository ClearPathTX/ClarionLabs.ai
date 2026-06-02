import { useState } from 'react'
import { CampaignsSummaryStrip } from '../campaigns/CampaignsSummaryStrip'
import { CampaignsManagerTable } from '../campaigns/CampaignsManagerTable'
import { CampaignDeepDive } from '../campaigns/CampaignDeepDive'
import type { MetaScope } from '../scope'
import type { MetaCampaign } from '../../../../services/metaAdsApi'

interface CampaignsTabProps {
  scope: MetaScope
  refreshNonce?: number
}

export const CampaignsTab = ({ scope, refreshNonce }: CampaignsTabProps) => {
  const [focused, setFocused] = useState<MetaCampaign | null>(null)

  return (
    <>
      <CampaignsSummaryStrip scope={scope} refreshNonce={refreshNonce} />
      <CampaignsManagerTable
        scope={scope}
        refreshNonce={refreshNonce}
        onSelectCampaign={setFocused}
      />
      <CampaignDeepDive scope={scope} refreshNonce={refreshNonce} campaign={focused} />
    </>
  )
}
