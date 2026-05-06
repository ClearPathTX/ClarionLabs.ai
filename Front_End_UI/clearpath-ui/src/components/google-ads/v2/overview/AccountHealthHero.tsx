import { useEffect, useState } from 'react'
import { Sparkles } from 'lucide-react'
import { googleAdsDashboardApi } from '../../../../services/googleAdsDashboardApi'
import { useGA4Status } from '../shared/useGA4Status'
import type { PanelProps } from '../shared/panelOptions'

export const AccountHealthHero = (scope: PanelProps) => {
  const [optScore, setOptScore] = useState<{ optimization_score: number; campaign_count: number } | null>(
    null,
  )
  const ga4 = useGA4Status()

  useEffect(() => {
    let cancelled = false
    googleAdsDashboardApi
      .getOptimizationScore({ customer_id: scope.customerId || undefined })
      .then(s => {
        if (!cancelled) setOptScore(s)
      })
      .catch(() => {
        if (!cancelled) setOptScore(null)
      })
    return () => {
      cancelled = true
    }
  }, [scope.customerId, scope.refreshNonce])

  const score = optScore?.optimization_score ?? 0
  const campaigns = optScore?.campaign_count ?? 0
  const scoreLabel = score >= 80 ? 'Excellent' : score >= 60 ? 'Healthy' : score >= 40 ? 'Needs attention' : 'At risk'

  return (
    <div className="gads-hero">
      <div className="gads-hero-left">
        <div className="gads-hero-icon">
          <Sparkles size={26} />
        </div>
        <div>
          <div className="gads-hero-eyebrow">Google Ads · Account health</div>
          <div className="gads-hero-title">{scoreLabel}</div>
          <div className="gads-hero-sub">
            Optimization score <b>{score.toFixed(0)}/100</b>
            {campaigns > 0 && <> across <b>{campaigns}</b> active campaigns</>}
            {ga4.connected ? (
              <> · GA4 connected</>
            ) : (
              <> · GA4 not connected</>
            )}
          </div>
        </div>
      </div>
    </div>
  )
}
