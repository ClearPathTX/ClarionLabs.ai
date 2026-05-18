import { useEffect, useMemo, useState } from 'react'
import { ChevronDown, ChevronRight, Lightbulb, ShieldX } from 'lucide-react'
import {
  googleAdsDashboardApi,
  type KeywordRecommendation,
  type NegativeKeywordRecommendation,
} from '../../../../services/googleAdsDashboardApi'
import type { PanelProps } from '../shared/panelOptions'
import { fmtCurrency } from '../shared/format'
import { KeywordRecommendationsPanel } from './KeywordRecommendationsPanel'

interface Props extends PanelProps {
  /** Optional callback fired when the hero finishes loading rec data, so the
   *  unified search-terms table below can highlight which rows are recs. */
  onRecsLoaded?: (recsByTerm: RecsByTermMap) => void
}

/** Map from search_term (lowercased) to a kind marker.
 *  Used by SearchTermsTable to render a chip on rows that are also recs. */
export type RecsByTermMap = Map<string, 'opportunity' | 'negative'>

const buildRecsByTerm = (
  pos: KeywordRecommendation[],
  neg: NegativeKeywordRecommendation[],
): RecsByTermMap => {
  const map: RecsByTermMap = new Map()
  for (const r of pos) map.set(r.search_term.toLowerCase(), 'opportunity')
  for (const r of neg) map.set(r.search_term.toLowerCase(), 'negative')
  return map
}

/**
 * "What should I do this week" hero: a KPI summary plus two collapsible
 * action cards. The cards reuse the existing KeywordRecommendationsPanel
 * for the expanded view so dismiss/restore + copy/csv all keep working.
 */
export const RecsHeroBand = ({ onRecsLoaded, ...scope }: Props) => {
  const [posRows, setPosRows] = useState<KeywordRecommendation[]>([])
  const [negRows, setNegRows] = useState<NegativeKeywordRecommendation[]>([])
  const [loading, setLoading] = useState(true)
  const [openCard, setOpenCard] = useState<'opps' | 'neg' | null>(null)

  useEffect(() => {
    let cancelled = false
    setLoading(true)
    const opts = {
      customer_id: scope.customerId || undefined,
      campaign_id: scope.campaignId || undefined,
    }
    Promise.all([
      googleAdsDashboardApi.getSearchTermRecommendations(opts, 'pending'),
      googleAdsDashboardApi.getSearchTermNegativeRecommendations(opts, 'pending'),
    ])
      .then(([pos, neg]) => {
        if (cancelled) return
        setPosRows(pos)
        setNegRows(neg)
        onRecsLoaded?.(buildRecsByTerm(pos, neg))
      })
      .catch(err => {
        if (!cancelled) console.warn('RecsHeroBand load failed', err)
      })
      .finally(() => {
        if (!cancelled) setLoading(false)
      })
    return () => {
      cancelled = true
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [scope.customerId, scope.campaignId, scope.refreshNonce])

  const oppTotal = useMemo(
    () => posRows.reduce((s, r) => s + (r.estimated_monthly_impact || 0), 0),
    [posRows],
  )
  const negTotal = useMemo(
    () => negRows.reduce((s, r) => s + (r.estimated_monthly_savings || 0), 0),
    [negRows],
  )

  // Zero-state — nothing to do this week. Skip the hero entirely so the
  // user goes straight to the explorer without a noisy empty banner.
  if (!loading && posRows.length === 0 && negRows.length === 0) {
    return null
  }

  return (
    <div style={{ marginBottom: 28 }}>
      <div className="gads-sec-head">
        <h2>What to do this week</h2>
        <div className="gads-sec-rule" />
        <p>Clarion's prescriptive recommendations</p>
      </div>

      {/* KPI summary band */}
      <div
        className="gads-panel"
        style={{
          display: 'flex',
          gap: 16,
          padding: '14px 18px',
          marginBottom: 14,
        }}
      >
        <SummaryStat
          label="Opportunities"
          value={loading ? '—' : `${posRows.length}`}
          sub={posRows.length > 0 ? `+${fmtCurrency(oppTotal)}/mo potential` : 'none'}
          color="var(--ok)"
        />
        <div style={{ width: 1, background: 'var(--hairline)' }} />
        <SummaryStat
          label="Wasted spend"
          value={loading ? '—' : `${negRows.length}`}
          sub={negRows.length > 0 ? `+${fmtCurrency(negTotal)}/mo savings` : 'none'}
          color="var(--warn)"
        />
      </div>

      {/* Two collapsible action cards — only rendered when their list has rows */}
      {posRows.length > 0 && (
        <ActionCard
          icon={<Lightbulb size={16} />}
          accent="var(--ok)"
          accentSoft="var(--ok-soft)"
          title={`${posRows.length} keyword opportunit${posRows.length === 1 ? 'y' : 'ies'}`}
          preview={posRows[0]
            ? `Top: "${posRows[0].search_term}" · +${fmtCurrency(posRows[0].estimated_monthly_impact || 0)}/mo`
            : ''}
          open={openCard === 'opps'}
          onToggle={() => setOpenCard(openCard === 'opps' ? null : 'opps')}
        >
          <KeywordRecommendationsPanel variant="positive" {...scope} />
        </ActionCard>
      )}
      {negRows.length > 0 && (
        <ActionCard
          icon={<ShieldX size={16} />}
          accent="var(--warn)"
          accentSoft="var(--warn-soft)"
          title={`${negRows.length} term${negRows.length === 1 ? '' : 's'} to block`}
          preview={negRows[0]
            ? `Top risk: "${negRows[0].search_term}" · +${fmtCurrency(negRows[0].estimated_monthly_savings || 0)}/mo`
            : ''}
          open={openCard === 'neg'}
          onToggle={() => setOpenCard(openCard === 'neg' ? null : 'neg')}
        >
          <KeywordRecommendationsPanel variant="negative" {...scope} />
        </ActionCard>
      )}
    </div>
  )
}

const SummaryStat = ({
  label,
  value,
  sub,
  color,
}: {
  label: string
  value: string
  sub: string
  color: string
}) => (
  <div style={{ flex: 1, minWidth: 0 }}>
    <div
      style={{
        fontSize: 10,
        letterSpacing: '0.08em',
        textTransform: 'uppercase',
        color: 'var(--ink-mute)',
        marginBottom: 4,
      }}
    >
      {label}
    </div>
    <div
      style={{
        display: 'flex',
        alignItems: 'baseline',
        gap: 10,
      }}
    >
      <div style={{ fontSize: 28, fontWeight: 700, color, lineHeight: 1 }}>{value}</div>
      <div style={{ fontSize: 12, color: 'var(--ink-soft, #b8c1cc)' }}>{sub}</div>
    </div>
  </div>
)

const ActionCard = ({
  icon,
  accent,
  accentSoft,
  title,
  preview,
  open,
  onToggle,
  children,
}: {
  icon: React.ReactNode
  accent: string
  accentSoft: string
  title: string
  preview: string
  open: boolean
  onToggle: () => void
  children: React.ReactNode
}) => (
  <div
    className="gads-panel"
    style={{
      marginBottom: 10,
      padding: 0,
      overflow: 'hidden',
      borderColor: open ? accent : undefined,
      transition: 'border-color 150ms',
    }}
  >
    <button
      type="button"
      onClick={onToggle}
      style={{
        display: 'flex',
        alignItems: 'center',
        gap: 12,
        padding: '12px 18px',
        width: '100%',
        background: 'transparent',
        border: 'none',
        cursor: 'pointer',
        textAlign: 'left',
      }}
    >
      <div
        style={{
          width: 30,
          height: 30,
          borderRadius: 8,
          background: accentSoft,
          color: accent,
          display: 'grid',
          placeItems: 'center',
          flexShrink: 0,
        }}
      >
        {icon}
      </div>
      <div style={{ flex: 1, minWidth: 0 }}>
        <div
          style={{
            fontSize: 14,
            fontWeight: 600,
            color: 'var(--ink, #e6edf3)',
          }}
        >
          {title}
        </div>
        <div
          style={{
            fontSize: 11.5,
            color: 'var(--ink-mute)',
            whiteSpace: 'nowrap',
            overflow: 'hidden',
            textOverflow: 'ellipsis',
            marginTop: 2,
          }}
        >
          {preview}
        </div>
      </div>
      {open ? <ChevronDown size={16} /> : <ChevronRight size={16} />}
    </button>
    {open && (
      <div
        style={{
          borderTop: '1px solid var(--hairline)',
          background: 'var(--surface-2, rgba(30,58,95,0.06))',
        }}
      >
        {children}
      </div>
    )}
  </div>
)
