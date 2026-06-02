import { useEffect, useState } from 'react'
import { ArrowRight } from 'lucide-react'
import { useSearchParams } from 'react-router-dom'
import { MACreative, useDrillState } from '../primitives'
import {
  metaAdsApi,
  type MetaAd,
} from '../../../../services/metaAdsApi'
import { type MetaScope, scopeWindowLabel } from '../scope'

interface Props {
  scope: MetaScope
  refreshNonce?: number
}

const fmtCurrency = (n: number): string =>
  n >= 10_000
    ? `$${(n / 1000).toFixed(1)}K`
    : `$${n.toLocaleString(undefined, { maximumFractionDigits: 2 })}`

export const CreativeLeaderboardPanel = ({ scope, refreshNonce }: Props) => {
  const drill = useDrillState()
  const [, setSearchParams] = useSearchParams()
  const [ads, setAds] = useState<MetaAd[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  const goToAdsTab = (adId?: string): void => {
    if (adId) {
      drill.focusOn('ad', adId, { switchTab: 'ads' })
    } else {
      const next = new URLSearchParams(window.location.search)
      next.set('tab', 'ads')
      next.delete('focus_ad')
      setSearchParams(next, { replace: false })
    }
  }

  useEffect(() => {
    let cancelled = false
    setLoading(true)
    setError(null)
    metaAdsApi
      .getTopAdsByEfficiency({ ...scope }, 5)
      .then(a => {
        if (!cancelled) setAds(a)
      })
      .catch(err => {
        if (cancelled) return
        console.error('Meta top-ads load failed', err)
        setError('Could not load creative leaderboard')
      })
      .finally(() => {
        if (!cancelled) setLoading(false)
      })
    return () => {
      cancelled = true
    }
  }, [scope, refreshNonce])

  return (
    <div className="ma-panel">
      <div className="ma-panel-head">
        <div>
          <h3>Top creative</h3>
          <p>By cost per lead · {scopeWindowLabel(scope)}</p>
        </div>
        <button
          className="ma-linkbtn"
          type="button"
          onClick={() => goToAdsTab()}
        >
          View all
          <ArrowRight size={11} />
        </button>
      </div>

      {loading && (
        <div style={{ padding: '24px 0', color: '#8b95a5', fontSize: 13 }}>Loading…</div>
      )}
      {error && !loading && (
        <div style={{ padding: '24px 0', color: '#ff8a8a', fontSize: 13 }}>{error}</div>
      )}
      {!loading && !error && ads.length === 0 && (
        <div style={{ padding: '24px 0', color: '#8b95a5', fontSize: 13 }}>
          No ads with leads in this window.
        </div>
      )}

      {!loading && ads.length > 0 && (
        <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
          {ads.map((c, i) => {
            const rank = i + 1
            const isTopThree = rank <= 3
            const rankClass = isTopThree ? `ma-rank-${rank}` : ''
            return (
              <div
                key={c.ad_id}
                className="ma-ad-card"
                onClick={() => goToAdsTab(c.ad_id)}
                style={{ cursor: 'pointer' }}
                title="Click to drill into this ad on the Ads tab"
              >
                <div className={`ma-rank ${rankClass}`}>{rank}</div>
                <MACreative
                  imageUrl={c.thumbnail_url || null}
                  seed={rank * 2}
                  isVideo={c.media_type === 'video'}
                />
                <div className="ma-ad-card-body">
                  <div className="ma-ad-card-title">{c.ad_name}</div>
                  <div className="ma-ad-card-meta">
                    {c.campaign_name && c.campaign_id ? (
                      <a
                        href="#"
                        onClick={e => {
                          e.preventDefault()
                          e.stopPropagation()
                          drill.focusOn(
                            'campaign',
                            c.campaign_id ?? null,
                            { switchTab: 'campaigns' },
                          )
                        }}
                        style={{
                          color: 'var(--ink-soft)',
                          textDecoration: 'none',
                          borderBottom: '1px dashed var(--hairline-2)',
                        }}
                        title="View this campaign on the Campaigns tab"
                      >
                        {c.campaign_name}
                      </a>
                    ) : (
                      <span>{c.campaign_name}</span>
                    )}
                    {c.media_type && (
                      <>
                        <span>·</span>
                        <span style={{ textTransform: 'capitalize' }}>{c.media_type}</span>
                      </>
                    )}
                  </div>
                </div>
                <div className="ma-ad-card-value">
                  <div className="ma-ad-card-big ma-ad-card-big-cpl">
                    {fmtCurrency(c.cpl)}
                  </div>
                  <div className="ma-ad-card-sub">CTR {c.ctr.toFixed(2)}%</div>
                </div>
              </div>
            )
          })}
        </div>
      )}
    </div>
  )
}
