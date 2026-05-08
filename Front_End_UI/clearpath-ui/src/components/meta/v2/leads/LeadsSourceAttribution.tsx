import { useEffect, useMemo, useState } from 'react'
import {
  metaDashboardV2Api,
  type LeadSourceRow,
} from '../../../../services/metaDashboardV2Api'
import type { SelectedCampaign } from '../tabs/LeadsTab'

interface Props {
  accountId?: string
  days: number
  refreshNonce?: number
  selectedCampaignId: string | null
  onSelectCampaign: (selection: SelectedCampaign | null) => void
}

const fmtPct = (numer: number, denom: number): string => {
  if (!denom) return '—'
  return `${((numer / denom) * 100).toFixed(0)}%`
}

export const LeadsSourceAttribution = ({
  accountId,
  days,
  refreshNonce,
  selectedCampaignId,
  onSelectCampaign,
}: Props) => {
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
        limit: 10,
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

  const handleRowClick = (row: LeadSourceRow) => {
    if (selectedCampaignId === row.campaign_id) {
      onSelectCampaign(null)
    } else {
      onSelectCampaign({ campaign_id: row.campaign_id, campaign_name: row.source })
    }
  }

  return (
    <div className="ma-panel ma-srcattr">
      <div className="ma-panel-head">
        <div>
          <h3>Source attribution</h3>
          <p>Click a campaign to filter the list below</p>
        </div>
        <span className="ma-pill ma-pill-info">Meta</span>
      </div>

      {loading && (
        <div style={{ padding: '24px 0', color: 'var(--ink-mute)', fontSize: 13 }}>
          Loading…
        </div>
      )}
      {error && !loading && (
        <div style={{ padding: '24px 0', color: 'var(--crit)', fontSize: 13 }}>
          {error}
        </div>
      )}
      {!loading && !error && rows.length === 0 && (
        <div style={{ padding: '24px 0', color: 'var(--ink-mute)', fontSize: 13 }}>
          No attributed leads in this window.
        </div>
      )}

      {!loading && rows.length > 0 && (
        <>
          <div className="ma-srcattr-head">
            <span>Campaign</span>
            <span>Leads → Qualified → Admitted</span>
            <span>Leads</span>
            <span>Qual.</span>
            <span>Adm.</span>
            <span>CPL</span>
          </div>

          <div className="ma-srcattr-body">
            {rows.map(s => {
              const isActive = selectedCampaignId === s.campaign_id
              const leadPct = (s.leads / maxLeads) * 100
              const qualifiedPct = (s.qualified / maxLeads) * 100
              const admittedPct = (s.admitted / maxLeads) * 100
              const tooltip =
                `Q-rate: ${fmtPct(s.qualified, s.leads)} · ` +
                `Admit-rate: ${fmtPct(s.admitted, s.qualified)}`
              return (
                <button
                  key={s.campaign_id}
                  type="button"
                  className={`ma-srcattr-row ${isActive ? 'is-active' : ''}`}
                  onClick={() => handleRowClick(s)}
                  title={tooltip}
                  aria-pressed={isActive}
                >
                  <span className="ma-srcattr-source" title={s.source}>
                    {s.source}
                  </span>
                  <div className="ma-srcattr-bar">
                    <div
                      className="ma-srcattr-fill leads"
                      style={{ width: `${leadPct}%` }}
                    />
                    <div
                      className="ma-srcattr-fill qualified"
                      style={{ width: `${qualifiedPct}%` }}
                    />
                    <div
                      className="ma-srcattr-fill admitted"
                      style={{ width: `${admittedPct}%` }}
                    />
                  </div>
                  <span className="ma-mono ma-srcattr-num">{s.leads}</span>
                  <span className="ma-mono ma-srcattr-num">{s.qualified}</span>
                  <span className="ma-mono ma-srcattr-num is-admitted">
                    {s.admitted}
                  </span>
                  <span className="ma-mono ma-srcattr-cpl">
                    {s.cpl > 0 ? `$${s.cpl.toFixed(0)}` : '—'}
                  </span>
                </button>
              )
            })}
          </div>
        </>
      )}

      <div className="ma-srcattr-legend">
        <span>
          <span className="ma-srcattr-swatch leads" />
          All leads
        </span>
        <span>
          <span className="ma-srcattr-swatch qualified" />
          Qualified
        </span>
        <span>
          <span className="ma-srcattr-swatch admitted" />
          Admitted
        </span>
      </div>
    </div>
  )
}
