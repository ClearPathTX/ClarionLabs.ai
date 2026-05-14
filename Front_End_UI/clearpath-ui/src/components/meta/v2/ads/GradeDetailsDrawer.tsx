import { useEffect, useState } from 'react'
import { ArrowDown, ArrowUp } from 'lucide-react'
import {
  metaAdsApi,
  type AdGradeDetail,
  type AdGradeLetter,
  type MetaAd,
} from '../../../../services/metaAdsApi'
import { MADrawer } from '../primitives'
import { GradePill } from './GradePill'

interface Props {
  open: boolean
  onClose: () => void
  ad: MetaAd | null
  accountId?: string
}

const fmtCurrency = (n: number): string =>
  n >= 10_000
    ? `$${(n / 1000).toFixed(1)}K`
    : `$${n.toLocaleString(undefined, { maximumFractionDigits: 2 })}`

const fmtSignedPct = (n: number | null | undefined): string => {
  if (n == null) return '—'
  const sign = n > 0 ? '+' : ''
  return `${sign}${n.toFixed(1)}%`
}

const Section = ({ title, children }: { title: string; children: React.ReactNode }) => (
  <div style={{ marginBottom: 22 }}>
    <div
      style={{
        fontSize: 11,
        fontWeight: 600,
        letterSpacing: '0.08em',
        textTransform: 'uppercase',
        color: 'var(--ink-mute, #8b95a5)',
        marginBottom: 10,
      }}
    >
      {title}
    </div>
    {children}
  </div>
)

const BulletList = ({ items }: { items: string[] }) => {
  if (items.length === 0) {
    return (
      <div style={{ fontSize: 12.5, color: 'var(--ink-mute)' }}>None.</div>
    )
  }
  return (
    <ul
      style={{
        margin: 0,
        paddingLeft: 18,
        fontSize: 12.5,
        color: 'var(--ink, #e6edf3)',
        lineHeight: 1.5,
      }}
    >
      {items.map((s, i) => (
        <li key={i} style={{ marginBottom: 4 }}>
          {s}
        </li>
      ))}
    </ul>
  )
}

export const GradeDetailsDrawer = ({ open, onClose, ad, accountId }: Props) => {
  const [detail, setDetail] = useState<AdGradeDetail | null>(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    if (!open || !ad || !accountId) return
    let cancelled = false
    setLoading(true)
    setError(null)
    setDetail(null)
    metaAdsApi
      .getAdGradeDetail(ad.ad_id, accountId)
      .then(d => {
        if (!cancelled) setDetail(d)
      })
      .catch(err => {
        if (cancelled) return
        console.error('getAdGradeDetail failed', err)
        // 404 = ad exists in the grid but hasn't been graded yet. Show a
        // friendly empty state rather than a red error banner.
        const msg =
          err?.message?.includes('404')
            ? 'This ad has not been graded yet — grading runs nightly.'
            : 'Could not load grade details.'
        setError(msg)
      })
      .finally(() => {
        if (!cancelled) setLoading(false)
      })
    return () => {
      cancelled = true
    }
  }, [open, ad, accountId])

  return (
    <MADrawer
      open={open}
      onClose={onClose}
      title={ad ? ad.ad_name : 'Grade details'}
      subtitle={ad?.campaign_name}
    >
      {loading && (
        <div style={{ color: 'var(--ink-mute)', fontSize: 13 }}>
          Loading grade…
        </div>
      )}
      {error && !loading && (
        <div style={{ color: 'var(--ink-mute)', fontSize: 13, lineHeight: 1.5 }}>
          {error}
        </div>
      )}
      {!loading && !error && detail && (
        <DrawerBody detail={detail} />
      )}
    </MADrawer>
  )
}

const DrawerBody = ({ detail }: { detail: AdGradeDetail }) => {
  const g = detail.grade
  const score = g.overall_score
  const visScore = g.visual_score
  const perfScore = g.performance_score
  return (
    <div>
      {/* Header — grade letter + scores */}
      <div
        style={{
          display: 'flex',
          alignItems: 'center',
          gap: 14,
          padding: 14,
          background: 'var(--surface-2, rgba(30,58,95,0.18))',
          border: '1px solid var(--hairline, rgba(30,58,95,0.3))',
          borderRadius: 'var(--r-md, 10px)',
          marginBottom: 22,
        }}
      >
        <GradePill grade={g.overall_grade as AdGradeLetter} score={score} size="default" />
        <div style={{ flex: 1, minWidth: 0 }}>
          <div style={{ fontSize: 22, fontWeight: 700, color: 'var(--ink, #e6edf3)' }}>
            {score != null ? `${score.toFixed(0)} / 100` : '—'}
          </div>
          <div style={{ fontSize: 11, color: 'var(--ink-mute)', marginTop: 2 }}>
            Visual {visScore != null ? visScore.toFixed(0) : '—'}{' · '}
            Performance {perfScore != null ? perfScore.toFixed(0) : '—'}
          </div>
        </div>
      </div>

      {/* Performance row */}
      <Section title="Performance">
        <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr 1fr', gap: 10 }}>
          <Metric
            label="CTR"
            value={g.current_ctr != null ? `${g.current_ctr.toFixed(2)}%` : '—'}
            delta={fmtSignedPct(g.ctr_vs_avg)}
            deltaPositive={(g.ctr_vs_avg ?? 0) >= 0}
          />
          <Metric
            label="CPL"
            value={g.current_cpl != null && g.current_cpl > 0 ? fmtCurrency(g.current_cpl) : '—'}
            delta={fmtSignedPct(g.cpl_vs_avg)}
            // Lower CPL is good → negative delta is positive
            deltaPositive={(g.cpl_vs_avg ?? 0) <= 0}
          />
          <Metric
            label="Spend"
            value={g.current_spend != null && g.current_spend > 0 ? fmtCurrency(g.current_spend) : '—'}
            delta={
              g.current_leads != null
                ? `${g.current_leads} lead${g.current_leads === 1 ? '' : 's'}`
                : '—'
            }
            deltaPositive
          />
        </div>
      </Section>

      <Section title="Why this grade">
        {detail.strengths.length > 0 && (
          <>
            <SubLabel>Strengths</SubLabel>
            <BulletList items={detail.strengths} />
          </>
        )}
        {detail.weaknesses.length > 0 && (
          <div style={{ marginTop: 12 }}>
            <SubLabel>Weaknesses</SubLabel>
            <BulletList items={detail.weaknesses} />
          </div>
        )}
        {detail.recommendations.length > 0 && (
          <div style={{ marginTop: 12 }}>
            <SubLabel>Recommendations</SubLabel>
            <BulletList items={detail.recommendations} />
          </div>
        )}
        {detail.strengths.length === 0 &&
          detail.weaknesses.length === 0 &&
          detail.recommendations.length === 0 && (
            <div style={{ fontSize: 12.5, color: 'var(--ink-mute)' }}>
              No narrative grading notes recorded for this ad.
            </div>
          )}
      </Section>

      {detail.visual_features && (
        <Section title="Visual features">
          <FeatureGrid features={detail.visual_features} />
        </Section>
      )}

      <Section title="Account-wide winning patterns">
        {!detail.account_patterns.has_sufficient_data ? (
          <div
            style={{
              fontSize: 12.5,
              color: 'var(--ink-mute)',
              lineHeight: 1.5,
            }}
          >
            Not enough graded ads on this account yet — patterns appear once
            roughly 10 graded ads accumulate per visual feature.
          </div>
        ) : (
          <>
            <SubLabel>Top lifts</SubLabel>
            <PatternList rows={detail.account_patterns.top} direction="up" />
            {detail.account_patterns.bottom.length > 0 && (
              <div style={{ marginTop: 12 }}>
                <SubLabel>Bottom drags</SubLabel>
                <PatternList rows={detail.account_patterns.bottom} direction="down" />
              </div>
            )}
          </>
        )}
      </Section>
    </div>
  )
}

const SubLabel = ({ children }: { children: React.ReactNode }) => (
  <div
    style={{
      fontSize: 10.5,
      color: 'var(--ink-mute)',
      marginBottom: 6,
      textTransform: 'uppercase',
      letterSpacing: '0.06em',
    }}
  >
    {children}
  </div>
)

const Metric = ({
  label,
  value,
  delta,
  deltaPositive,
}: {
  label: string
  value: string
  delta: string
  deltaPositive: boolean
}) => (
  <div
    style={{
      padding: 10,
      background: 'var(--surface-2, rgba(30,58,95,0.12))',
      border: '1px solid var(--hairline, rgba(30,58,95,0.3))',
      borderRadius: 'var(--r-md, 8px)',
    }}
  >
    <div style={{ fontSize: 10, color: 'var(--ink-mute)', marginBottom: 4 }}>{label}</div>
    <div style={{ fontSize: 15, fontWeight: 600, color: 'var(--ink, #e6edf3)' }}>{value}</div>
    <div
      style={{
        fontSize: 10.5,
        marginTop: 3,
        color: delta === '—' ? 'var(--ink-mute)' : deltaPositive ? '#9ccc65' : '#ff8a8a',
      }}
    >
      {delta}
    </div>
  </div>
)

const FeatureGrid = ({ features }: { features: NonNullable<AdGradeDetail['visual_features']> }) => {
  const rows: Array<[string, string]> = []
  if (features.has_faces) rows.push(['Faces', `${features.face_count || 1}`])
  else rows.push(['Faces', 'none'])
  if (features.mood) rows.push(['Mood', features.mood])
  if (features.image_quality) rows.push(['Quality', features.image_quality])
  if (features.text_amount) rows.push(['Text amount', features.text_amount])
  if (features.text_readability) rows.push(['Text readability', features.text_readability])
  if (features.layout_type) rows.push(['Layout', features.layout_type])
  if (features.color_temperature) rows.push(['Color temp', features.color_temperature])
  if (features.brightness) rows.push(['Brightness', features.brightness])
  if (features.has_logo) rows.push(['Logo', 'present'])
  if (features.main_subject) rows.push(['Main subject', features.main_subject])
  if (features.scene_type) rows.push(['Scene', features.scene_type])
  return (
    <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 6 }}>
      {rows.map(([label, val]) => (
        <div
          key={label}
          style={{
            display: 'flex',
            justifyContent: 'space-between',
            padding: '6px 8px',
            background: 'var(--surface-2, rgba(30,58,95,0.12))',
            border: '1px solid var(--hairline, rgba(30,58,95,0.25))',
            borderRadius: 6,
            fontSize: 11.5,
          }}
        >
          <span style={{ color: 'var(--ink-mute)' }}>{label}</span>
          <span style={{ color: 'var(--ink, #e6edf3)', fontWeight: 500 }}>{val}</span>
        </div>
      ))}
    </div>
  )
}

const PatternList = ({
  rows,
  direction,
}: {
  rows: AdGradeDetail['account_patterns']['top']
  direction: 'up' | 'down'
}) => {
  if (rows.length === 0) {
    return <div style={{ fontSize: 12, color: 'var(--ink-mute)' }}>None.</div>
  }
  const Icon = direction === 'up' ? ArrowUp : ArrowDown
  const color = direction === 'up' ? '#9ccc65' : '#ff8a8a'
  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
      {rows.map((p, i) => (
        <div
          key={`${p.pattern_type}-${p.pattern_name}-${i}`}
          style={{
            display: 'flex',
            alignItems: 'center',
            gap: 10,
            padding: 8,
            background: 'var(--surface-2, rgba(30,58,95,0.12))',
            border: '1px solid var(--hairline, rgba(30,58,95,0.25))',
            borderRadius: 6,
          }}
        >
          <Icon size={14} color={color} />
          <div style={{ flex: 1, minWidth: 0 }}>
            <div
              style={{
                fontSize: 12.5,
                color: 'var(--ink, #e6edf3)',
                fontWeight: 500,
              }}
            >
              {p.pattern_name}
              <span style={{ color: 'var(--ink-mute)', fontWeight: 400, marginLeft: 6 }}>
                · {p.pattern_type}
              </span>
            </div>
            {p.insight_text && (
              <div style={{ fontSize: 10.5, color: 'var(--ink-mute)', marginTop: 2 }}>
                {p.insight_text}
              </div>
            )}
          </div>
          <div
            style={{
              minWidth: 56,
              textAlign: 'right',
              fontSize: 12,
              fontWeight: 600,
              color,
            }}
          >
            {fmtSignedPct(p.lift_percentage)}
          </div>
        </div>
      ))}
    </div>
  )
}
