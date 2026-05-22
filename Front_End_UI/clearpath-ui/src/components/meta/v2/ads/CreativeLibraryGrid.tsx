import { useEffect, useMemo, useState } from 'react'
import { ArrowRight, ArrowUpDown, Play } from 'lucide-react'
import {
  metaAdsApi,
  type AdGradeLetter,
  type AdGradeRow,
  type MetaAd,
} from '../../../../services/metaAdsApi'
import { MADrawer, useDrillState } from '../primitives'
import { GradePill } from './GradePill'
import { GradeDetailsDrawer } from './GradeDetailsDrawer'

interface Props {
  accountId?: string
  days: number
  /** Placement / device URL filters threaded through to API calls. */
  placement?: string
  device?: string
  refreshNonce?: number
}

type FormatFilter = 'all' | 'video' | 'image' | 'carousel'
type SortKey = 'cpl' | 'leads' | 'spend' | 'grade'

const ALL_GRADES: AdGradeLetter[] = ['A', 'B', 'C', 'D', 'F']
const GRADE_RANK: Record<AdGradeLetter, number> = { A: 5, B: 4, C: 3, D: 2, F: 1 }
/** Sentinel value the grade-filter set uses to represent ads without a grade row.
 *  Producer skips ads that never ran (zero impressions) — they simply have no
 *  ad_grades row, so they appear in the grid without a GradePill.
 *  Toggling this chip filters the grid to ONLY those ungraded ads. */
const UNRATED_CHIP = '—' as const
type GradeChip = AdGradeLetter | typeof UNRATED_CHIP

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

export const CreativeLibraryGrid = ({
  accountId,
  days,
  placement,
  device,
  refreshNonce,
}: Props) => {
  const drill = useDrillState()
  const focusedAdId = drill.focus.ad

  const [ads, setAds] = useState<MetaAd[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [filter, setFilter] = useState<FormatFilter>('all')
  const [sortKey, setSortKey] = useState<SortKey>('cpl')
  // Grade filter is a multi-select set. Empty = show all.
  // Includes UNRATED_CHIP for ads that have no ad_grades row at all.
  const [gradeFilter, setGradeFilter] = useState<Set<GradeChip>>(new Set())

  // Grade lookup keyed by ad_id. Populated by /visual-patterns/account-grades
  // in parallel with /meta/ads/top/leads; grades may load slightly after the
  // grid renders. Ads with no grade row simply render without a pill.
  const [gradesByAdId, setGradesByAdId] = useState<Record<string, AdGradeRow>>({})

  // Reverse-link drawer state — clicking a creative card's footer link opens
  // a drawer listing all other ads that reuse this creative.
  const [drawerOpen, setDrawerOpen] = useState(false)
  const [drawerCreative, setDrawerCreative] = useState<MetaAd | null>(null)
  const [drawerAds, setDrawerAds] = useState<MetaAd[] | null>(null)
  const [drawerLoading, setDrawerLoading] = useState(false)

  // Grade drawer state — clicking the card body opens this drawer with
  // a composite per-ad grade payload (features + account-wide patterns).
  const [gradeDrawerOpen, setGradeDrawerOpen] = useState(false)
  const [gradeDrawerAd, setGradeDrawerAd] = useState<MetaAd | null>(null)

  // When the user navigates here from another tab with `?focus_ad=X`,
  // scroll the matching card into view + outline it once data has loaded.
  useEffect(() => {
    if (!focusedAdId || loading || ads.length === 0) return
    const el = document.querySelector<HTMLDivElement>(
      `div[data-ad-id="${focusedAdId}"]`,
    )
    if (el) el.scrollIntoView({ behavior: 'smooth', block: 'center' })
  }, [focusedAdId, loading, ads.length])

  useEffect(() => {
    let cancelled = false
    setLoading(true)
    setError(null)
    setGradesByAdId({})
    metaAdsApi
      .getAdsWithVisuals(
        {
          account_id: accountId || undefined,
          days,
          placement: placement && placement !== 'all' ? placement : undefined,
          device: device && device !== 'all' ? device : undefined,
        },
        60,
      )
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

    // Fetch grades in parallel — non-blocking. If this fails (new tenant,
    // backend hiccup, etc.) the grid renders without pills. No error UI.
    if (accountId) {
      metaAdsApi
        .getAccountGrades(accountId, { days })
        .then(rows => {
          if (cancelled) return
          const map: Record<string, AdGradeRow> = {}
          for (const r of rows) {
            map[r.ad_id] = r
          }
          setGradesByAdId(map)
        })
        .catch(err => {
          if (!cancelled) console.warn('Ad grades load failed (non-fatal)', err)
        })
    }

    return () => {
      cancelled = true
    }
  }, [accountId, days, placement, device, refreshNonce])

  const openCreativeDrawer = (creative: MetaAd): void => {
    setDrawerCreative(creative)
    setDrawerOpen(true)
    setDrawerAds(null)
    setDrawerLoading(true)
    // Backend `/meta/creative/{creative_id}/ads` returns every ad in this
    // org that points at the same creative. If the creative_id wasn't
    // populated on the source ad (legacy rows), fall back to ad_id which
    // the backend will treat as a 404 and we'll render an empty state.
    const lookupId = creative.creative_id ?? creative.ad_id
    metaAdsApi
      .getAdsByCreative(lookupId, {
        account_id: accountId || undefined,
        days,
        placement: placement && placement !== 'all' ? placement : undefined,
        device: device && device !== 'all' ? device : undefined,
      })
      .then(rows => {
        // Hide the source creative itself from the list.
        const others = rows.filter(r => r.ad_id !== creative.ad_id)
        setDrawerAds(others)
      })
      .catch(err => {
        console.error('getAdsByCreative failed', err)
        setDrawerAds([])
      })
      .finally(() => setDrawerLoading(false))
  }

  // Merge grade onto each ad. Ads without a grade row get `grade` undefined.
  const adsWithGrades: MetaAd[] = useMemo(
    () =>
      ads.map(a => {
        const g = gradesByAdId[a.ad_id]
        if (!g) return a
        return {
          ...a,
          grade: g.overall_grade as AdGradeLetter,
          overall_score: g.overall_score ?? undefined,
        }
      }),
    [ads, gradesByAdId],
  )

  const sorted = useMemo(() => {
    const formatFiltered = adsWithGrades.filter(a => matchesFormat(a, filter))
    const gradeFiltered =
      gradeFilter.size === 0
        ? formatFiltered
        : formatFiltered.filter(a =>
            a.grade
              ? gradeFilter.has(a.grade)
              : gradeFilter.has(UNRATED_CHIP),
          )
    const cmp =
      sortKey === 'cpl'
        ? (a: MetaAd, b: MetaAd) =>
            (a.cpl > 0 ? a.cpl : Number.POSITIVE_INFINITY) -
            (b.cpl > 0 ? b.cpl : Number.POSITIVE_INFINITY)
        : sortKey === 'leads'
          ? (a: MetaAd, b: MetaAd) => b.leads - a.leads
          : sortKey === 'spend'
            ? (a: MetaAd, b: MetaAd) => b.spend - a.spend
            : // sort by grade desc: A first, ungraded last
              (a: MetaAd, b: MetaAd) => {
                const ra = a.grade ? GRADE_RANK[a.grade] : 0
                const rb = b.grade ? GRADE_RANK[b.grade] : 0
                if (ra !== rb) return rb - ra
                // tie-break by overall_score then CPL (lower is better)
                const sa = a.overall_score ?? 0
                const sb = b.overall_score ?? 0
                if (sa !== sb) return sb - sa
                const ca = a.cpl > 0 ? a.cpl : Number.POSITIVE_INFINITY
                const cb = b.cpl > 0 ? b.cpl : Number.POSITIVE_INFINITY
                return ca - cb
              }
    return gradeFiltered.slice().sort(cmp)
  }, [adsWithGrades, filter, gradeFilter, sortKey])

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
            color: 'var(--ink)',
            letterSpacing: '-0.015em',
          }}
        >
          Creative library
        </h2>
        <span style={{ color: 'var(--ink-mute)', fontSize: 12 }}>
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
            setSortKey(s =>
              s === 'cpl'
                ? 'leads'
                : s === 'leads'
                  ? 'spend'
                  : s === 'spend'
                    ? 'grade'
                    : 'cpl',
            )
          }
          title="Cycle sort"
        >
          <ArrowUpDown size={11} />
          Rank:{' '}
          {sortKey === 'cpl'
            ? 'CPL'
            : sortKey === 'leads'
              ? 'Leads'
              : sortKey === 'spend'
                ? 'Spend'
                : 'Grade'}
        </button>
      </div>

      {/* Grade filter chips — multi-select; empty = show all */}
      <div
        style={{
          display: 'flex',
          alignItems: 'center',
          gap: 6,
          marginBottom: 12,
          flexWrap: 'wrap',
        }}
      >
        <span style={{ fontSize: 11, color: 'var(--ink-mute)', letterSpacing: '0.04em' }}>
          GRADE
        </span>
        {ALL_GRADES.map(letter => {
          const on = gradeFilter.has(letter)
          return (
            <button
              key={letter}
              type="button"
              className={`ma-chipbtn ${on ? 'on' : ''}`}
              onClick={() =>
                setGradeFilter(prev => {
                  const next = new Set(prev)
                  if (next.has(letter)) next.delete(letter)
                  else next.add(letter)
                  return next
                })
              }
            >
              {letter}
            </button>
          )
        })}
        <button
          type="button"
          className={`ma-chipbtn ${gradeFilter.has(UNRATED_CHIP) ? 'on' : ''}`}
          title="Ads with no grade row — typically ads that never ran (zero impressions)"
          onClick={() =>
            setGradeFilter(prev => {
              const next = new Set(prev)
              if (next.has(UNRATED_CHIP)) next.delete(UNRATED_CHIP)
              else next.add(UNRATED_CHIP)
              return next
            })
          }
        >
          Unrated
        </button>
        {gradeFilter.size > 0 && (
          <button
            type="button"
            className="ma-chipbtn"
            onClick={() => setGradeFilter(new Set())}
            title="Clear grade filter"
          >
            Clear
          </button>
        )}
      </div>

      {loading && (
        <div className="ma-panel" style={{ padding: 24, color: 'var(--ink-mute)', fontSize: 13 }}>
          Loading creatives…
        </div>
      )}
      {error && !loading && (
        <div className="ma-panel" style={{ padding: 24, color: '#ff8a8a', fontSize: 13 }}>
          {error}
        </div>
      )}
      {!loading && !error && total === 0 && (
        <div className="ma-panel" style={{ padding: 24, color: 'var(--ink-mute)', fontSize: 13 }}>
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
              <div
                key={a.ad_id}
                data-ad-id={a.ad_id}
                className="ma-adcreative"
                role="button"
                tabIndex={0}
                onClick={() => {
                  setGradeDrawerAd(a)
                  setGradeDrawerOpen(true)
                }}
                onKeyDown={e => {
                  if (e.key === 'Enter' || e.key === ' ') {
                    e.preventDefault()
                    setGradeDrawerAd(a)
                    setGradeDrawerOpen(true)
                  }
                }}
                style={{
                  cursor: 'pointer',
                  ...(focusedAdId === a.ad_id
                    ? { outline: '2px solid var(--accent)', outlineOffset: 2 }
                    : {}),
                }}
              >
                <div className="ma-adcreative-media" style={{ position: 'relative' }}>
                  {a.thumbnail_url ? (
                    <img src={a.thumbnail_url} alt="" />
                  ) : (
                    <PlaceholderCreative seed={parseInt(a.ad_id.slice(-4), 36) || rank} />
                  )}
                  {a.grade && (
                    <div
                      style={{
                        position: 'absolute',
                        top: 8,
                        right: 8,
                        zIndex: 2,
                      }}
                    >
                      <GradePill grade={a.grade} score={a.overall_score} />
                    </div>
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
                    style={{ fontSize: 10.5, color: 'var(--ink-mute)', marginBottom: 8 }}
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
                  <button
                    type="button"
                    onClick={e => {
                      // Footer "View ads using this" must NOT also open the
                      // grade drawer (the card root listens for clicks too).
                      e.stopPropagation()
                      openCreativeDrawer(a)
                    }}
                    style={{
                      marginTop: 8,
                      width: '100%',
                      padding: '6px 8px',
                      fontSize: 10.5,
                      color: 'var(--ink-soft, #b8c1cc)',
                      background: 'transparent',
                      border: '1px solid var(--hairline, rgba(30,58,95,0.45))',
                      borderRadius: 'var(--r-md, 6px)',
                      cursor: 'pointer',
                      display: 'inline-flex',
                      alignItems: 'center',
                      justifyContent: 'center',
                      gap: 6,
                      letterSpacing: '0.02em',
                      transition: 'background 120ms ease-out, color 120ms ease-out',
                    }}
                    onMouseEnter={e => {
                      e.currentTarget.style.background =
                        'var(--surface-2, rgba(30,58,95,0.25))'
                      e.currentTarget.style.color = 'var(--ink, #e6edf3)'
                    }}
                    onMouseLeave={e => {
                      e.currentTarget.style.background = 'transparent'
                      e.currentTarget.style.color = 'var(--ink-soft, #b8c1cc)'
                    }}
                  >
                    View ads using this
                    <ArrowRight size={11} />
                  </button>
                </div>
              </div>
            )
          })}
        </div>
      )}

      <MADrawer
        open={drawerOpen}
        onClose={() => setDrawerOpen(false)}
        title={
          drawerCreative
            ? `Ads using "${drawerCreative.ad_name}"`
            : 'Ads using this creative'
        }
        subtitle={drawerCreative ? drawerCreative.campaign_name : undefined}
      >
        {drawerLoading && (
          <div style={{ color: 'var(--ink-mute, #8b95a5)', fontSize: 13 }}>
            Looking up other ads using this creative…
          </div>
        )}
        {!drawerLoading && drawerAds && drawerAds.length === 0 && (
          <div
            style={{
              color: 'var(--ink-mute)',
              fontSize: 13,
              lineHeight: 1.5,
            }}
          >
            No other ads share this creative in the selected window.
          </div>
        )}
        {!drawerLoading && drawerAds && drawerAds.length > 0 && (
          <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
            {drawerAds.map(ad => (
              <div
                key={ad.ad_id}
                style={{
                  display: 'flex',
                  alignItems: 'center',
                  gap: 10,
                  padding: 10,
                  background: 'var(--surface-2, rgba(30,58,95,0.18))',
                  border: '1px solid var(--hairline, rgba(30,58,95,0.3))',
                  borderRadius: 'var(--r-md, 8px)',
                }}
              >
                {ad.thumbnail_url ? (
                  <img
                    src={ad.thumbnail_url}
                    alt=""
                    style={{
                      width: 40,
                      height: 40,
                      borderRadius: 6,
                      objectFit: 'cover',
                    }}
                  />
                ) : (
                  <div
                    style={{
                      width: 40,
                      height: 40,
                      borderRadius: 6,
                      background: 'linear-gradient(135deg,#1e3a5f,#0080ff)',
                      opacity: 0.5,
                    }}
                  />
                )}
                <div style={{ flex: 1, minWidth: 0 }}>
                  <div
                    style={{
                      fontSize: 12.5,
                      color: 'var(--ink, #e6edf3)',
                      whiteSpace: 'nowrap',
                      overflow: 'hidden',
                      textOverflow: 'ellipsis',
                    }}
                  >
                    {ad.ad_name}
                  </div>
                  <div
                    style={{
                      fontSize: 10.5,
                      color: 'var(--ink-mute, #8b95a5)',
                    }}
                  >
                    {ad.campaign_name}
                  </div>
                </div>
                <div style={{ textAlign: 'right' }}>
                  <div
                    className="ma-mono"
                    style={{ fontSize: 12, color: 'var(--ink, #e6edf3)' }}
                  >
                    {ad.cpl > 0 ? fmtCurrency(ad.cpl) : '—'}
                  </div>
                  <div
                    style={{
                      fontSize: 10,
                      color: 'var(--ink-mute, #8b95a5)',
                    }}
                  >
                    {ad.leads} leads · {fmtCurrency(ad.spend)}
                  </div>
                </div>
              </div>
            ))}
          </div>
        )}
      </MADrawer>

      <GradeDetailsDrawer
        open={gradeDrawerOpen}
        onClose={() => setGradeDrawerOpen(false)}
        ad={gradeDrawerAd}
        accountId={accountId}
      />
    </div>
  )
}
