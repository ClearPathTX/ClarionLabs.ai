import { useEffect, useMemo, useState } from 'react'
import { Sparkles } from 'lucide-react'
import { MADrawer, useDrillState } from '../primitives'
import {
  metaAdsApi,
  type DemographicPerformance,
  type DMAPerformance,
  type StatePerformance,
} from '../../../../services/metaAdsApi'

/**
 * Unified audience-detail drawer.
 *
 * Reads `?drill=state:CA` / `?drill=dma:LosAngelesCA` / `?drill=interest:Yoga`
 * from useDrillState and renders the matching audience kind's details.
 * Replaces the inline side-panel pattern that used to live in
 * USStateChoropleth so drill UX is consistent across the Audiences tab.
 */
interface Props {
  accountId?: string
  days: number
  placement?: string
  device?: string
  refreshNonce?: number
}

const fmtCompact = (n: number): string =>
  n >= 1_000_000
    ? `${(n / 1_000_000).toFixed(1)}M`
    : n >= 10_000
      ? `${(n / 1000).toFixed(0)}K`
      : n.toLocaleString(undefined, { maximumFractionDigits: 0 })

const fmtCurrency = (n: number): string => `$${fmtCompact(n)}`

const Stat = ({ label, value, accent }: { label: string; value: string; accent?: boolean }) => (
  <div>
    <div
      style={{
        fontSize: 10.5,
        letterSpacing: '0.12em',
        textTransform: 'uppercase',
        color: 'var(--ink-mute)',
        fontWeight: 600,
      }}
    >
      {label}
    </div>
    <div
      style={{
        fontFamily: 'var(--f-mono)',
        fontSize: 22,
        color: accent ? 'var(--accent)' : 'var(--ink)',
        fontWeight: 600,
        marginTop: 4,
      }}
    >
      {value}
    </div>
  </div>
)

export const AudienceDetailDrawer = ({
  accountId,
  days,
  placement,
  device,
  refreshNonce,
}: Props) => {
  const drill = useDrillState()
  const target = drill.drawer
  const open = !!target && (target.kind === 'state' || target.kind === 'dma' || target.kind === 'interest')

  const [stateRow, setStateRow] = useState<StatePerformance | null>(null)
  const [dmaRow, setDmaRow] = useState<DMAPerformance | null>(null)
  const [interestRow, setInterestRow] = useState<DemographicPerformance | null>(null)
  const [loading, setLoading] = useState(false)

  const opts = useMemo(
    () =>
      ({
        account_id: accountId || undefined,
        days,
        ...(placement && placement !== 'all' ? { placement } : {}),
        ...(device && device !== 'all' ? { device } : {}),
      }) as Parameters<typeof metaAdsApi.getStatePerformance>[0],
    [accountId, days, placement, device],
  )

  useEffect(() => {
    if (!open || !target) return
    let cancelled = false
    setLoading(true)
    setStateRow(null)
    setDmaRow(null)
    setInterestRow(null)

    if (target.kind === 'state') {
      metaAdsApi
        .getStatePerformance(opts)
        .then(rows => {
          if (cancelled) return
          setStateRow(rows.find(r => r.state_code === target.id) ?? null)
        })
        .catch(err => {
          if (cancelled) return
          console.error('State detail load failed', err)
        })
        .finally(() => {
          if (!cancelled) setLoading(false)
        })
    } else if (target.kind === 'dma') {
      metaAdsApi
        .getDMAPerformance(opts as Parameters<typeof metaAdsApi.getDMAPerformance>[0])
        .then(rows => {
          if (cancelled) return
          setDmaRow(rows.find(r => r.dma_name === target.id) ?? null)
        })
        .catch(err => {
          if (cancelled) return
          console.error('DMA detail load failed', err)
        })
        .finally(() => {
          if (!cancelled) setLoading(false)
        })
    } else if (target.kind === 'interest') {
      metaAdsApi
        .getPerformanceByInterest(
          opts as Parameters<typeof metaAdsApi.getPerformanceByInterest>[0],
        )
        .then(rows => {
          if (cancelled) return
          setInterestRow(rows.find(r => r.segment === target.id) ?? null)
        })
        .catch(err => {
          if (cancelled) return
          console.error('Interest detail load failed', err)
        })
        .finally(() => {
          if (!cancelled) setLoading(false)
        })
    }

    return () => {
      cancelled = true
    }
  }, [open, target, opts, refreshNonce])

  if (!open || !target) return null

  let title = 'Audience detail'
  let subtitle: string | undefined

  if (target.kind === 'state') {
    title = stateRow?.state_name ?? `State ${target.id}`
    subtitle = `${target.id} · ${days}-day window`
  } else if (target.kind === 'dma') {
    title = dmaRow?.dma_name ?? target.id
    subtitle = `Designated Market Area · ${days}-day window${dmaRow?.is_estimated ? ' · estimated' : ''}`
  } else if (target.kind === 'interest') {
    title = interestRow?.segment ?? target.id
    subtitle = `Interest segment · ${days}-day window`
  }

  return (
    <MADrawer open={open} onClose={() => drill.closeDrawer()} title={title} subtitle={subtitle}>
      {loading && (
        <div style={{ color: 'var(--ink-mute)', fontSize: 13 }}>Loading detail…</div>
      )}

      {!loading && target.kind === 'state' && stateRow && (
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(2, 1fr)', gap: 18 }}>
          <Stat label="Leads" value={fmtCompact(stateRow.leads)} />
          <Stat
            label="CPL"
            value={stateRow.cpl > 0 ? fmtCurrency(stateRow.cpl) : '—'}
            accent={stateRow.cpl > 0}
          />
          <Stat label="Spend" value={fmtCurrency(stateRow.spend)} />
          <Stat label="Impressions" value={fmtCompact(stateRow.impressions)} />
          <Stat label="Lead share" value={`${stateRow.percentage.toFixed(1)}%`} />
        </div>
      )}

      {!loading && target.kind === 'dma' && dmaRow && (
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(2, 1fr)', gap: 18 }}>
          <Stat label="Leads" value={fmtCompact(dmaRow.leads)} />
          <Stat
            label="CPL"
            value={dmaRow.cpl > 0 ? fmtCurrency(dmaRow.cpl) : '—'}
            accent={dmaRow.cpl > 0}
          />
          <Stat label="Spend" value={fmtCurrency(dmaRow.spend)} />
          <Stat label="Impressions" value={fmtCompact(dmaRow.impressions)} />
          <Stat label="DMA code" value={String(dmaRow.dma_code)} />
          <Stat label="Cities covered" value={String(dmaRow.city_count)} />
        </div>
      )}

      {!loading && target.kind === 'interest' && interestRow && (
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(2, 1fr)', gap: 18 }}>
          <Stat label="Leads" value={fmtCompact(interestRow.leads)} />
          <Stat
            label="CPL"
            value={interestRow.cpl > 0 ? fmtCurrency(interestRow.cpl) : '—'}
            accent={interestRow.cpl > 0}
          />
          <Stat label="Spend" value={fmtCurrency(interestRow.spend)} />
          <Stat label="Lead share" value={`${interestRow.percentage.toFixed(1)}%`} />
        </div>
      )}

      {!loading && target.kind === 'state' && !stateRow && (
        <div style={{ color: 'var(--ink-mute)', fontSize: 13 }}>
          No data for this state in the current window.
        </div>
      )}
      {!loading && target.kind === 'dma' && !dmaRow && (
        <div style={{ color: 'var(--ink-mute)', fontSize: 13 }}>
          No data for this DMA in the current window.
        </div>
      )}
      {!loading && target.kind === 'interest' && !interestRow && (
        <div style={{ color: 'var(--ink-mute)', fontSize: 13 }}>
          No data for this interest in the current window.
        </div>
      )}

      <div
        style={{
          marginTop: 24,
          padding: 12,
          background: 'var(--surface-2)',
          border: '1px solid var(--hairline)',
          borderRadius: 'var(--r-md)',
          fontSize: 11.5,
          color: 'var(--ink-soft)',
          display: 'flex',
          gap: 8,
          alignItems: 'flex-start',
          lineHeight: 1.5,
        }}
      >
        <Sparkles size={14} style={{ color: 'var(--accent)', flexShrink: 0, marginTop: 1 }} />
        <span>
          A "campaigns serving this audience" view is on the roadmap. For now,
          this drawer shows aggregate performance for the selected segment.
        </span>
      </div>
    </MADrawer>
  )
}
