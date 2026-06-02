import { useEffect, useState } from 'react'
import {
  Eye,
  MousePointerClick,
  UserPlus,
  PhoneCall,
  ChevronDown,
  TrendingUp,
} from 'lucide-react'
import {
  metaAdsApi,
  type ConversionFunnel,
} from '../../../../services/metaAdsApi'
import { useDrillState } from '../primitives'
import { LeadsByStatusDrawer } from '../leads/LeadsByStatusDrawer'
import { type MetaScope, scopeWindowLabel } from '../scope'

interface Props {
  scope: MetaScope
  refreshNonce?: number
}

const fmt = (n: number): string => n.toLocaleString(undefined, { maximumFractionDigits: 0 })

// Each step optionally maps to an OrganizationMetaLead status that the
// drawer can filter on. Steps without a status (impressions, clicks) are
// not click-targets — they don't correspond to lead-list rows.
const STEPS = [
  { icon: Eye, label: 'Impressions', color: 'ma-funnel-s1' as const, key: 'impressions' as const, drillStatus: null as string | null },
  {
    icon: MousePointerClick,
    label: 'Link clicks',
    color: 'ma-funnel-s2' as const,
    key: 'clicks' as const,
    drillStatus: null as string | null,
  },
  {
    icon: UserPlus,
    label: 'Lead form submits',
    color: 'ma-funnel-s3' as const,
    key: 'leads' as const,
    drillStatus: 'all' as string | null,
  },
  {
    icon: PhoneCall,
    label: 'Qualified',
    color: 'ma-funnel-s4' as const,
    key: 'vob_verified' as const,
    drillStatus: 'qualified' as string | null,
  },
] as const

export const LeadsFunnelPanel = ({ scope, refreshNonce }: Props) => {
  const drill = useDrillState()
  const [funnel, setFunnel] = useState<ConversionFunnel | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    let cancelled = false
    setLoading(true)
    setError(null)
    metaAdsApi
      .getConversionFunnel({ ...scope })
      .then(f => {
        if (!cancelled) setFunnel(f)
      })
      .catch(err => {
        if (cancelled) return
        console.error('Meta funnel load failed', err)
        setError('Could not load lead pipeline')
      })
      .finally(() => {
        if (!cancelled) setLoading(false)
      })
    return () => {
      cancelled = true
    }
  }, [scope, refreshNonce])

  if (loading) {
    return (
      <div className="ma-panel">
        <div style={{ padding: '24px 0', color: '#8b95a5', fontSize: 13 }}>Loading…</div>
      </div>
    )
  }

  if (error || !funnel) {
    return (
      <div className="ma-panel">
        <div style={{ padding: '24px 0', color: '#ff8a8a', fontSize: 13 }}>
          {error ?? 'No pipeline data for this window.'}
        </div>
      </div>
    )
  }

  // Drop percentages between steps (display-only helpers)
  const values = STEPS.map(s => Number(funnel[s.key]) || 0)
  const drops: string[] = values.slice(0, -1).map((v, i) => {
    const next = values[i + 1]
    if (!v) return '—'
    const pct = ((next - v) / v) * 100
    return `${pct.toFixed(2)}%`
  })

  // Subtitle per step — conversion % into this step
  const subtitles = [
    '100%',
    values[0] > 0 ? `${((values[1] / values[0]) * 100).toFixed(2)}% CTR` : '—',
    values[1] > 0 ? `${((values[2] / values[1]) * 100).toFixed(2)}% form CR` : '—',
    values[2] > 0 ? `${((values[3] / values[2]) * 100).toFixed(1)}% qualified` : '—',
  ]

  // Qualification depth bars on the right. Each bar that maps to an
  // OrganizationMetaLead.status is clickable and opens the
  // LeadsByStatusDrawer filtered to that status.
  //
  // Two data sources at play here:
  //   - `leads` (form submits) come from MetaAdsInsightsDaily — Meta's own
  //     count of lead-form submissions, available without any CRM import.
  //   - `vob_verified` / `admitted` come from OrganizationMetaLead — empty
  //     for accounts whose leads haven't been ingested into the CRM yet.
  // When CRM-side counts are zero but Meta-side submits are not, the
  // un-qualified row would otherwise read "<submits> Un-qualified", which
  // is misleading: those leads aren't disqualified by the CRM, they just
  // aren't *in* the CRM yet. Relabel + dim the row in that case so the
  // user understands the gap is an import issue, not a qualification issue.
  const admitted = Number(funnel.admitted) || 0
  const qualified = Number(funnel.vob_verified) || 0
  const leads = Number(funnel.leads) || 0
  const unqualified = Math.max(0, leads - qualified)
  const crmHasNoData = leads > 0 && qualified === 0 && admitted === 0

  const breakdown: Array<{
    label: string
    value: number
    color: string
    total: number
    drillStatus: string | null
  }> = [
    { label: 'Admitted', value: admitted, color: 'var(--ok)', total: leads, drillStatus: 'promoted' },
    { label: 'Qualified', value: qualified, color: 'var(--accent)', total: leads, drillStatus: 'qualified' },
    { label: 'Lead submitted', value: leads, color: 'var(--accent)', total: leads, drillStatus: 'all' },
    crmHasNoData
      ? {
          label: 'Awaiting CRM import',
          value: unqualified,
          color: 'var(--ink-mute)',
          total: leads,
          // Not clickable — drawer would show 0 rows since CRM doesn't have them.
          drillStatus: null,
        }
      : { label: 'Un-qualified', value: unqualified, color: 'var(--ink-mute)', total: leads, drillStatus: 'new' },
  ]

  return (
    <div className="ma-panel">
      <div style={{ display: 'grid', gridTemplateColumns: '2fr 1fr', gap: 28, alignItems: 'center' }}>
        <div className="ma-funnel">
          {STEPS.map((s, i) => {
            const Icon = s.icon
            // Suppress click-to-drawer for the "Lead form submits" step
            // when the CRM hasn't imported these leads — drawer would be
            // empty. Qualified step stays clickable (it's CRM-sourced).
            const clickable =
              s.drillStatus !== null &&
              !(crmHasNoData && s.key === 'leads')
            return (
              <div key={s.label}>
                <div
                  className={`ma-funnel-step ${s.color}`}
                  role={clickable ? 'button' : undefined}
                  tabIndex={clickable ? 0 : undefined}
                  onClick={
                    clickable
                      ? () =>
                          drill.openDrawer({
                            kind: 'lead-status',
                            status: s.drillStatus as string,
                          })
                      : undefined
                  }
                  onKeyDown={
                    clickable
                      ? e => {
                          if (e.key === 'Enter' || e.key === ' ')
                            drill.openDrawer({
                              kind: 'lead-status',
                              status: s.drillStatus as string,
                            })
                        }
                      : undefined
                  }
                  title={clickable ? `Click to view ${s.label.toLowerCase()}` : undefined}
                  style={{ cursor: clickable ? 'pointer' : 'default' }}
                >
                  <Icon size={15} />
                  <div>
                    <div className="ma-funnel-label">{s.label}</div>
                    <div className="ma-funnel-sub">{subtitles[i]}</div>
                  </div>
                  <div className="ma-funnel-num">{fmt(values[i])}</div>
                </div>
                {i < STEPS.length - 1 && (
                  <div className="ma-funnel-drop">
                    <ChevronDown size={12} />
                    {drops[i]}
                  </div>
                )}
              </div>
            )
          })}
        </div>
        <div>
          <div
            style={{
              fontSize: 11.5,
              color: '#8b95a5',
              letterSpacing: '0.12em',
              textTransform: 'uppercase',
              marginBottom: 10,
            }}
          >
            Qualification mix
          </div>
          <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
            {breakdown.map(r => {
              const pct = r.total > 0 ? (r.value / r.total) * 100 : 0
              const clickable = r.drillStatus !== null && r.value > 0
              return (
                <div
                  key={r.label}
                  role={clickable ? 'button' : undefined}
                  tabIndex={clickable ? 0 : undefined}
                  onClick={
                    clickable
                      ? () =>
                          drill.openDrawer({
                            kind: 'lead-status',
                            status: r.drillStatus as string,
                          })
                      : undefined
                  }
                  onKeyDown={
                    clickable
                      ? e => {
                          if (e.key === 'Enter' || e.key === ' ')
                            drill.openDrawer({
                              kind: 'lead-status',
                              status: r.drillStatus as string,
                            })
                        }
                      : undefined
                  }
                  title={clickable ? `Click to view ${r.label.toLowerCase()} leads` : undefined}
                  style={{
                    display: 'grid',
                    gridTemplateColumns: '110px 1fr 50px',
                    alignItems: 'center',
                    gap: 10,
                    cursor: clickable ? 'pointer' : 'default',
                    padding: '4px 6px',
                    borderRadius: 4,
                    transition: 'background 120ms ease-out',
                  }}
                  onMouseEnter={
                    clickable
                      ? e => {
                          e.currentTarget.style.background = 'var(--surface-2)'
                        }
                      : undefined
                  }
                  onMouseLeave={
                    clickable
                      ? e => {
                          e.currentTarget.style.background = 'transparent'
                        }
                      : undefined
                  }
                >
                  <span style={{ fontSize: 12, color: 'var(--ink)' }}>{r.label}</span>
                  <div
                    style={{
                      height: 10,
                      background: 'var(--surface-2)',
                      border: '1px solid var(--hairline)',
                      borderRadius: 2,
                    }}
                  >
                    <div
                      style={{
                        width: `${Math.min(100, pct)}%`,
                        height: '100%',
                        background: r.color,
                        borderRadius: 2,
                      }}
                    />
                  </div>
                  <span
                    className="ma-mono"
                    style={{ fontSize: 12, color: 'var(--ink)', textAlign: 'right' }}
                  >
                    {fmt(r.value)}
                  </span>
                </div>
              )
            })}
          </div>
          {leads > 0 && qualified > 0 && (
            <div className="ma-win-note">
              <TrendingUp
                size={12}
                style={{
                  display: 'inline',
                  verticalAlign: 'middle',
                  marginRight: 6,
                  color: 'var(--ok)',
                }}
              />
              <span style={{ color: 'var(--ok)', fontWeight: 600 }}>
                {((qualified / leads) * 100).toFixed(1)}% of submitted leads
              </span>{' '}
              are qualified in the last {scopeWindowLabel(scope)}.
            </div>
          )}
          {crmHasNoData && (
            <div
              style={{
                marginTop: 12,
                padding: '8px 10px',
                fontSize: 11,
                lineHeight: 1.5,
                color: 'var(--ink-soft)',
                background: 'var(--surface-2)',
                border: '1px solid var(--hairline)',
                borderRadius: 6,
              }}
            >
              Form submits come from Meta. Qualification mix becomes available
              once leads are imported into the CRM.
            </div>
          )}
        </div>
      </div>

      {/* Drawer rendered here so the funnel panel owns its own drill state.
          Reads the drawer target from useDrillState. */}
      <LeadsByStatusDrawer />
    </div>
  )
}
