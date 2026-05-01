import { useState } from 'react'
import { CampaignsSummaryStrip } from '../campaigns/CampaignsSummaryStrip'
import { CampaignsManagerTable } from '../campaigns/CampaignsManagerTable'
import { CampaignDeepDive } from '../campaigns/CampaignDeepDive'
import type { MetaCampaign } from '../../../../services/metaAdsApi'

interface CampaignsTabProps {
  accountId?: string
  days: number
  refreshNonce?: number
}

export const CampaignsTab = ({ accountId, days, refreshNonce }: CampaignsTabProps) => {
  const [focused, setFocused] = useState<MetaCampaign | null>(null)
  const commonProps = { accountId, days, refreshNonce }

  return (
    <>
      <CampaignsSummaryStrip {...commonProps} />
      <CampaignsManagerTable {...commonProps} onSelectCampaign={setFocused} />
      <CampaignDeepDive {...commonProps} campaign={focused} />
    </>
  )
}
