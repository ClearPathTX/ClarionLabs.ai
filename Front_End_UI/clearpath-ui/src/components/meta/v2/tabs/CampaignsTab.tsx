import { useState } from 'react'
import { CampaignsSummaryStrip } from '../campaigns/CampaignsSummaryStrip'
import { CampaignsManagerTable } from '../campaigns/CampaignsManagerTable'
import { CampaignDeepDive } from '../campaigns/CampaignDeepDive'
import type { MetaCampaign } from '../../../../services/metaAdsApi'

interface CampaignsTabProps {
  accountId?: string
  days: number
  /** Placement filter from the URL — forwarded into every drill-down call. */
  placement?: string
  /** Device filter from the URL — forwarded into every drill-down call. */
  device?: string
  refreshNonce?: number
}

export const CampaignsTab = ({
  accountId,
  days,
  placement,
  device,
  refreshNonce,
}: CampaignsTabProps) => {
  const [focused, setFocused] = useState<MetaCampaign | null>(null)
  const commonProps = { accountId, days, refreshNonce }

  return (
    <>
      <CampaignsSummaryStrip {...commonProps} />
      <CampaignsManagerTable
        {...commonProps}
        placement={placement}
        device={device}
        onSelectCampaign={setFocused}
      />
      <CampaignDeepDive {...commonProps} campaign={focused} />
    </>
  )
}
