import { useEffect, useMemo, useState } from 'react'
import { GitMerge } from 'lucide-react'
import {
  metaDashboardV2Api,
  type LeadSourceRow,
} from '../../../../services/metaDashboardV2Api'

interface Props {
  accountId?: string
  days: number
  refreshNonce?: number
}

const COLORS = ['#00e6e6', '#0080ff', '#a855f7', '#f5c85d', '#6B9D3E', '#ec4899', '#7fc0ff']

export const LeadsSourceAttribution = ({ accountId, days, refreshNonce }: Props) => {
  const [rows, setRows] = useState<LeadSourceRow[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    let cancelled = false
    setLoading(true)
    setError(null)
    metaDashboardV2Api
      .getLeadSourceAttribution({
        account_id: accountId || undefined,
        days,
        limit: 7,
      })
      .then(r => {
        if (!cancelled) setRows(r)
      })
      .catch(err => {
        if (cancelled) return
        console.error('Lead source attribution load failed', err)
        setError('Could not load source attribution')
      })
      .finally(() => {
        if (!cancelled) setLoading(false)
      })
    return () => {
      cancelled = true
    }
  }, [accountId, days, refreshNonce])

  const maxLeads = useMemo(
    () => rows.reduce((acc, r) => Math.max(acc, r.leads), 1),
    [rows],
  )

  return (
    <div className="ma-panel">
      <div className="ma-panel-head">
        <div>
          <h3>Source attribution</h3>
          <p>Leads → qualified → admitted</p>
        </div>
        <span className="ma-pill ma-pill-info">
          <GitMerge size={10} />
          Meta + CRM
        </span>
      </div>

      {loading && (
        <div style={{ padding: '24px 0', color: '#8b95a5', fontSize: 13 }}>Loading…</div>
      )}
      {error && !loading && (
        <div style={{ padding: '24px 0', color: '#ff8a8a', fontSize: 13 }}>{error}</div>
      )}
      {!loading && !error && rows.length === 0 && (
        <div style={{ padding: '24px 0', color: '#8b95a5', fontSize: 13 }}>
          No attributed leads in this window.
        </div>
      )}

      {!loading && rows.length > 0 && (
        <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
          {rows.map((s, idx) => {
            const col = COLORS[idx % COLORS.length]
            const leadPct = (s.leads / maxLeads) * 100
            const qualifiedPct = (s.qualified / maxLeads) * 100
            const admittedPct = (s.admitted / maxLeads) * 100
            return (
              <div
                key={s.source}
                style={{
                  display: 'grid',
                  gridTemplateColumns: '160px 1fr auto',
                  gap: 14,
                  alignItems: 'center',
                }}
              >
                <span
                  style={{
                    fontSize: 12,
                    color: '#e6edf3',
                    overflow: 'hidden',
                    textOverflow: 'ellipsis',
                    whiteSpace: 'nowrap',
                  }}
                  title={s.source}
                >
                  {s.source}
                </span>
                <div
                  style={{
                    position: 'relative',
                    height: 24,
                    borderRadius: 6,
                    background: 'rgba(30,58,95,0.3)',
                    overflow: 'hidden',
                  }}
                >
                  <div
                    style={{
                      position: 'absolute',
                      left: 0,
                      top: 0,
                      bottom: 0,
                      width: `${leadPct}%`,
                      background: `linear-gradient(90deg, ${col}33, ${col}66)`,
                    }}
                  />
                  <div
                    style={{
                      position: 'absolute',
                      left: 0,
                      top: 0,
                      bottom: 0,
                      width: `${qualifiedPct}%`,
                      background: `linear-gradient(90deg, ${col}77, ${col})`,
                    }}
                  />
                  <div
                    style={{
                      position: 'absolute',
                      left: 0,
                      top: 0,
                      bottom: 0,
                      width: `${admittedPct}%`,
                      background: col,
                    }}
                  />
                  <div
                    style={{
                      position: 'absolute',
                      right: 8,
                      top: 4,
                      fontSize: 11,
                      color: '#fff',
                      fontFamily: "'JetBrains Mono', monospace",
                    }}
                  >
                    {s.leads} → {s.qualified} → <b>{s.admitted}</b>
                  </div>
                </div>
                <span
                  className="ma-mono"
                  style={{
                    fontSize: 12,
                    color: '#00e6e6',
                    minWidth: 48,
                    textAlign: 'right',
                  }}
                >
                  {s.cpl > 0 ? `$${s.cpl.toFixed(0)}` : '—'}
                </span>
              </div>
            )
          })}
        </div>
      )}

      <div
        style={{
          marginTop: 14,
          display: 'flex',
          gap: 14,
          fontSize: 10.5,
          color: '#8b95a5',
          paddingTop: 10,
          borderTop: '1px solid rgba(30,58,95,0.3)',
        }}
      >
        <span style={{ display: 'inline-flex', alignItems: 'center', gap: 5 }}>
          <span
            style={{
              width: 10,
              height: 10,
              background: 'rgba(0,230,230,0.25)',
              borderRadius: 2,
            }}
          />
          All leads
        </span>
        <span style={{ display: 'inline-flex', alignItems: 'center', gap: 5 }}>
          <span
            style={{
              width: 10,
              height: 10,
              background: 'rgba(0,230,230,0.6)',
              borderRadius: 2,
            }}
          />
          Qualified
        </span>
        <span style={{ display: 'inline-flex', alignItems: 'center', gap: 5 }}>
          <span
            style={{ width: 10, height: 10, background: '#00e6e6', borderRadius: 2 }}
          />
          Admitted
        </span>
      </div>
    </div>
  )
}
