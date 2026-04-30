import { useEffect, useMemo, useState } from 'react'
import { ArrowUpDown, Play } from 'lucide-react'
import {
  metaAdsApi,
  type MetaAd,
} from '../../../../services/metaAdsApi'

interface Props {
  accountId?: string
  days: number
  refreshNonce?: number
}

type FormatFilter = 'all' | 'video' | 'image' | 'carousel'
type SortKey = 'cpl' | 'leads' | 'spend'

const PALETTES: Array<[string, string, string]> = [
  ['#1e3a5f', '#0080ff', '#00e6e6'],
  ['#2d1b4e', '#a855f7', '#ec4899'],
  ['#1e4e3a', '#6B9D3E', '#00e6e6'],
  ['#4e2d1b', '#f5c85d', '#ec4899'],
  ['#1e2a4e', '#0080ff', '#a855f7'],
  ['#4e1b2d', '#ff6b6b', '#f5c85d'],
  ['#1b3e4e', '#00e6e6', '#6B9D3E'],
]

const PlaceholderCreative = ({ seed }: { seed: number }) => {
  const [a, b, c] = PALETTES[Math.abs(seed) % PALETTES.length]
  const gid = `cv-${seed}`
  return (
    <svg viewBox="0 0 200 250" preserveAspectRatio="xMidYMid slice">
      <defs>
        <linearGradient id={gid} x1="0" x2="1" y1="0" y2="1">
          <stop offset="0%" stopColor={a} />
          <stop offset="50%" stopColor={b} />
          <stop offset="100%" stopColor={c} />
        </linearGradient>
      </defs>
      <rect width="200" height="250" fill={`url(#${gid})`} />
      <circle
        cx={40 + (seed % 4) * 30}
        cy={60 + (seed % 3) * 20}
        r={30 + (seed % 3) * 8}
        fill="#fff"
        opacity="0.15"
      />
      <circle
        cx={140 - (seed % 3) * 20}
        cy={180 - (seed % 2) * 20}
        r={50}
        fill="#fff"
        opacity="0.08"
      />
      <rect x={30} y={170} width={140} height={8} rx={3} fill="#fff" opacity="0.7" />
      <rect x={30} y={188} width={100} height={5} rx={2} fill="#fff" opacity="0.45" />
    </svg>
  )
}

const fmtCurrency = (n: number): string =>
  n >= 10_000
    ? `$${(n / 1000).toFixed(1)}K`
    : `$${n.toLocaleString(undefined, { maximumFractionDigits: 2 })}`

const matchesFormat = (ad: MetaAd, filter: FormatFilter): boolean => {
  if (filter === 'all') return true
  const mt = ad.media_type ?? 'image'
  return mt === filter
}

const statusOf = (rank: number, total: number): 'top' | 'ok' | 'warn' => {
  if (rank <= Math.max(3, Math.ceil(total * 0.2))) return 'top'
  if (rank > Math.ceil(total * 0.75)) return 'warn'
  return 'ok'
}

export const CreativeLibraryGrid = ({ accountId, days, refreshNonce }: Props) => {
  const [ads, setAds] = useState<MetaAd[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [filter, setFilter] = useState<FormatFilter>('all')
  const [sortKey, setSortKey] = useState<SortKey>('cpl')

  useEffect(() => {
    let cancelled = false
    setLoading(true)
    setError(null)
    metaAdsApi
      .getAdsWithVisuals({ account_id: accountId || undefined, days }, 60)
      .then(r => {
        if (!cancelled) setAds(r)
      })
      .catch(err => {
        if (cancelled) return
        console.error('Ads library load failed', err)
        setError('Could not load creatives')
      })
      .finally(() => {
        if (!cancelled) setLoading(false)
      })
    return () => {
      cancelled = true
    }
  }, [accountId, days, refreshNonce])

  const sorted = useMemo(() => {
    const filtered = ads.filter(a => matchesFormat(a, filter))
    const cmp =
      sortKey === 'cpl'
        ? (a: MetaAd, b: MetaAd) =>
            (a.cpl > 0 ? a.cpl : Number.POSITIVE_INFINITY) -
            (b.cpl > 0 ? b.cpl : Number.POSITIVE_INFINITY)
        : sortKey === 'leads'
          ? (a: MetaAd, b: MetaAd) => b.leads - a.leads
          : (a: MetaAd, b: MetaAd) => b.spend - a.spend
    return filtered.slice().sort(cmp)
  }, [ads, filter, sortKey])

  const total = sorted.length

  return (
    <div>
      <div
        style={{
          display: 'flex',
          alignItems: 'center',
          gap: 10,
          marginBottom: 16,
          flexWrap: 'wrap',
        }}
      >
        <h2
          style={{
            margin: 0,
            fontSize: 22,
            fontWeight: 600,
            color: '#fff',
            letterSpacing: '-0.015em',
          }}
        >
          Creative library
        </h2>
        <span style={{ color: '#8b95a5', fontSize: 12 }}>
          {total} ad{total === 1 ? '' : 's'}
        </span>
        <div style={{ flex: 1 }} />
        <div style={{ display: 'flex', gap: 6 }}>
          {(
            [
              ['all', 'All'],
              ['video', 'Video'],
              ['image', 'Image'],
              ['carousel', 'Carousel'],
            ] as Array<[FormatFilter, string]>
          ).map(([v, l]) => (
            <button
              key={v}
              type="button"
              className={`ma-chipbtn ${filter === v ? 'on' : ''}`}
              onClick={() => setFilter(v)}
            >
              {l}
            </button>
          ))}
        </div>
        <button
          type="button"
          className="ma-chipbtn"
          onClick={() =>
            setSortKey(s => (s === 'cpl' ? 'leads' : s === 'leads' ? 'spend' : 'cpl'))
          }
          title="Cycle sort"
        >
          <ArrowUpDown size={11} />
          Rank: {sortKey === 'cpl' ? 'CPL' : sortKey === 'leads' ? 'Leads' : 'Spend'}
        </button>
      </div>

      {loading && (
        <div className="ma-panel" style={{ padding: 24, color: '#8b95a5', fontSize: 13 }}>
          Loading creatives…
        </div>
      )}
      {error && !loading && (
        <div className="ma-panel" style={{ padding: 24, color: '#ff8a8a', fontSize: 13 }}>
          {error}
        </div>
      )}
      {!loading && !error && total === 0 && (
        <div className="ma-panel" style={{ padding: 24, color: '#8b95a5', fontSize: 13 }}>
          No creatives match the current filter.
        </div>
      )}

      {!loading && !error && total > 0 && (
        <div className="ma-adgrid">
          {sorted.map((a, i) => {
            const rank = i + 1
            const status = statusOf(rank, total)
            const isVideo = a.media_type === 'video'
            const rankColor =
              status === 'top' ? '#9ccc65' : status === 'warn' ? '#f5c85d' : '#b8c1cc'
            const cplColor =
              a.cpl === 0
                ? '#8b95a5'
                : status === 'top'
                  ? '#9ccc65'
                  : status === 'warn'
                    ? '#ff8a8a'
                    : '#fff'
            return (
              <div key={a.ad_id} className="ma-adcreative">
                <div className="ma-adcreative-media">
                  {a.thumbnail_url ? (
                    <img src={a.thumbnail_url} alt="" />
                  ) : (
                    <PlaceholderCreative seed={parseInt(a.ad_id.slice(-4), 36) || rank} />
                  )}
                  <div className="ma-adcreative-badge">
                    <span style={{ color: rankColor }}>#{rank}</span>
                    {a.media_type && (
                      <>
                        {' · '}
                        <span style={{ textTransform: 'uppercase' }}>{a.media_type}</span>
                      </>
                    )}
                  </div>
                  {isVideo && (
                    <div className="ma-adcreative-play">
                      <div>
                        <Play size={18} color="#fff" />
                      </div>
                    </div>
                  )}
                </div>
                <div className="ma-adcreative-body">
                  <div className="ma-adcreative-title" title={a.ad_name}>
                    {a.ad_name}
                  </div>
                  <div
                    style={{ fontSize: 10.5, color: '#8b95a5', marginBottom: 8 }}
                    title={a.campaign_name}
                  >
                    {a.campaign_name}
                  </div>
                  <div className="ma-adcreative-stats">
                    <div className="ma-adcreative-stat">
                      CTR<b>{a.ctr.toFixed(2)}%</b>
                    </div>
                    <div className="ma-adcreative-stat">
                      Leads<b>{a.leads}</b>
                    </div>
                    <div className="ma-adcreative-stat">
                      CPL
                      <b style={{ color: cplColor }}>
                        {a.cpl > 0 ? fmtCurrency(a.cpl) : '—'}
                      </b>
                    </div>
                  </div>
                </div>
              </div>
            )
          })}
        </div>
      )}
    </div>
  )
}
